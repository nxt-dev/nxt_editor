# Built-in
import os
import sys
import logging
import traceback
from collections import OrderedDict
import webbrowser
from functools import partial
import time
import tempfile

# External
from Qt import QtWidgets
from Qt import QtGui
from Qt import QtCore

# Internal
import nxt_editor
from nxt_editor import (connection_graphics_item, file_browser, theme,
                        typed_keys, user_dir, wires)
from nxt_editor.ai import providers as ai_providers
from nxt.session import Session
from nxt_editor.constants import EDITOR_VERSION, FONTS
from nxt_editor.splash import StartupSplash
from nxt_editor.run_progress import RunProgress
from nxt_editor.stage_view import StageView
from nxt_editor.stage_model import StageModel
from nxt_editor.dockwidgets import (
    DockWidgetBase,
    CodeEditor,
    PropertyEditor,
    LayerManager,
    OutputLog,
    HistoryView,
    WidgetBuilder,
    BuildView,
    FindRepDockWidget,
    AiAssistant,
    Outliner,
    InstanceView,
    VariablesView,
)
from nxt_editor.dockwidgets.output_log import FileTailingThread, QtLogStreamHandler
from nxt_editor.dockwidgets.code_editor import NxtCodeEditor
from nxt_editor.dockwidgets.reference_editor import ReferenceEditor
from nxt import build_state, nxt_log, nxt_io, nxt_layer
from nxt_editor.dialogs import (
    FileChangedMessage,
    MissingReferencesMessage,
    NxtConfirmDialog,
    NxtFileDialog,
    NxtWarningDialog,
    ReloadSourceDialog,
    UnsavedLayersDialogue,
    UnsavedChangesMessage,
)
from nxt_editor import actions, LoggingSignaler
from nxt.constants import (
    API_VERSION,
    GRAPH_VERSION,
    USER_PLUGIN_DIR,
    NXT_DCC_ENV_VAR,
    is_standalone,
)
from nxt.remote.client import NxtClient
import nxt.remote.contexts


logger = logging.getLogger(nxt_editor.LOGGER_NAME)

# How many times the start-up says where it has got to, which is what the
# picture shown meanwhile measures full against.
STARTUP_STAGES = 14


class _NoNewerFileError(Exception):
    """Stands in with an nxt_core too old to open newer files anyway."""


NewerFileError = getattr(nxt_io, 'NewerFileError', _NoNewerFileError)

# Widget classes given the editor's font when the QApplication is nxt's own.
WIDGETS_WITH_FONTS = (
    "QMenuBar",
    "QTabWidget",
    "QMenu",
    "QTableView",
    "QLineEdit",
    "QComboBox",
    "QLabel",
    "QPushButton",
    "QTextEdit",
    "QWidget",
    "QListWidget",
    "QTabelWidget",
    "QTreeWidget",
    "QSpinBox",
    "QDoubleSpinBox",
    "QCheckBox",
)
# Marks a widget inside a host whose font the editor set, and so keeps in
# step with the font size.
FONT_FOLLOWS_WINDOW = 'nxt_font_follows_window'


# Longest host label the window title shows before it is shortened.
HOST_LABEL_MAX = 40

# How long after the editor shows Preferences is built, while it is idle,
# so it opens at once: below 0 never. NXT_PREPARE_PREFERENCES_MS overrides
# it; the tests turn it off, and build Preferences where they need it.
try:
    PREPARE_PREFERENCES_MS = int(
        os.environ.get('NXT_PREPARE_PREFERENCES_MS', 1500))
except ValueError:
    PREPARE_PREFERENCES_MS = 1500

# Room for the pictures the graph keeps of its nodes, in KB. Qt keeps 10MB
# by default, which a graph of a few thousand nodes outgrows, and then every
# repaint draws every node again: 2s a frame at 5,000 nodes. Only ever
# raised, so a host that asked for more keeps it.
NODE_PICTURE_CACHE_KB = 256 * 1024


def make_room_for_node_pictures():
    if QtGui.QPixmapCache.cacheLimit() < NODE_PICTURE_CACHE_KB:
        QtGui.QPixmapCache.setCacheLimit(NODE_PICTURE_CACHE_KB)


def checkout_branch(root=None):
    """The branch of the git checkout the editor runs from, or '' for an
    installed editor or a detached checkout.

    :param root: the checkout's folder, the one above this package when
        not given

    Read from the checkout's HEAD file rather than by running git: in Maya
    the editor opens on the thread that draws, and git branch waited on
    there for output that never ended froze Maya for good.
    """
    if root is None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    git = os.path.join(root, '.git')
    try:
        if os.path.isfile(git):
            # A worktree: .git names the folder its HEAD is in.
            with open(git, encoding='utf-8') as fp:
                line = fp.read().strip()
            if not line.startswith('gitdir:'):
                return ''
            git = os.path.join(root, line[len('gitdir:'):].strip())
        with open(os.path.join(git, 'HEAD'), encoding='utf-8') as fp:
            head = fp.read().strip()
    except (IOError, OSError, UnicodeDecodeError):
        return ''
    prefix = 'ref: refs/heads/'
    return head[len(prefix):] if head.startswith(prefix) else ''


class MainWindow(QtWidgets.QMainWindow):
    """The main window of the nxt UI. Includes the menu bar, tool bar, and dock widgets."""

    tab_changed = QtCore.Signal()
    close_signal = QtCore.Signal()
    new_log_signal = QtCore.Signal(logging.LogRecord)
    font_size_changed = QtCore.Signal(int)

    def __init__(self, filepath=None, parent=None, start_rpc=False):
        """Create NXT window.

        :param parent: parent to attach this UI to.
        :type parent: QtWidgets.QtWidgets.QWidget
        """
        self.in_startup = True
        # First of all, so there is something to look at from the start:
        # dressing the application is a good part of the wait.
        self.splash_screen = StartupSplash(stages=STARTUP_STAGES)
        self.splash_screen.show()
        self.splash_screen.advance("Starting nxt...")
        # A look a pipeline asks for since the last editor opened.
        theme.take_stored_look()
        make_room_for_node_pictures()
        app = QtWidgets.QApplication.instance()
        nxt_editor.dress_app()
        super(MainWindow, self).__init__(parent=parent)
        self.new_log_signal.connect(self.handle_remote_log)
        # The branch of a git checkout the editor runs from, for the title.
        current_branch = checkout_branch()
        if is_standalone():
            context = "standalone"
        else:
            context = os.environ.get(NXT_DCC_ENV_VAR) or ""
        self.host_app = context
        self.host_label = ""
        self._title_versions = (
            " - Editor v{} | Graph v{} | API v{} "
            "(Python {}) {}".format(
                EDITOR_VERSION.VERSION_STR,
                GRAPH_VERSION.VERSION_STR,
                API_VERSION.VERSION_STR,
                ".".join([str(n) for n in sys.version_info[:3]]),
                current_branch,
            )
        )
        self.set_host_label("")
        self.setObjectName("Main Window")
        self.zoom_keys = QtGui.QKeySequence(QtCore.Qt.Key_Alt)
        self.zoom_keys_down = False
        self._held_keys = []
        self._closing = False
        # Files changed on disk already offered for reload, per tab,
        # {model uid: {real_path: disk stamp}}. See check_files_changed_on_disk.
        self._offered_disk_stamps = {}
        self._asking_about_disk = False
        self._was_deactivated = False
        # The graph keeping its picture through a splitter drag.
        self._frame_held_by = None
        # The notice about references a graph could not load, kept so it
        # is not collected while it is up.
        self.missing_references_message = None
        self.last_focused_start = 0  # Start point focus tracker
        # FIXME: Fix with MV signal
        self.last_focused_tab = -1  # Tab tracker for upating the comp layer
        # set app icon
        self.app_icon = QtGui.QIcon(":icons/icons/nxt.svg")
        self.setWindowIcon(self.app_icon)

        theme.style(self, '{EDITOR_SHEET}')
        self.dress_palette()
        self._font_size = FONTS.DEFAULT_SIZE
        self.setFont(theme.font())
        theme.signals.changed.connect(self.take_look)

        # nxt object in charge of loaded graphs
        self.nxt = Session()

        # APPLICATION WIDE ACTIONS
        # TODO: All the actions should be connected to functions in nxt not
        #  view
        self.splash_screen.advance("Setting up hotkeys...")
        self.app_actions = actions.AppActions(self)
        self.addActions(self.app_actions.actions())
        # Ctrl+Z undoes wherever the focus is, see typed_keys.UndoKeys.
        self.undo_keys = typed_keys.UndoKeys(self,
                                             self.app_actions.undo_action,
                                             self.app_actions.redo_action)
        # NODE ACTIONS
        self.node_actions = actions.NodeActions(self)
        # PROPERTY ACTIONS
        self.property_manager_actions = actions.PropertyEditorActions(self)
        # NODE COMMENT ACTIONS
        self.node_comment_actions = actions.NodeCommentActions(self)
        # LAYER ACTIONS
        self.layer_actions = actions.LayerActions(self)
        # ALIGNMENT ACTIONS
        self.alignment_actions = actions.AlignmentActions(self)
        # DISPLAY ACTIONS
        self.display_actions = actions.DisplayActions(self)
        # VIEW ACTIONS
        self.view_actions = actions.StageViewActions(self)
        # EXEC ACTIONS
        self.execute_actions = actions.ExecuteActions(self)
        self.addAction(self.execute_actions.stop_exec_action)
        # CODE EDITOR ACTIONS
        self.code_editor_actions = actions.CodeEditorActions(self)
        # TOOL BARS
        self.authoring_toolbar = NodeAuthoringToolBar(self, self.font_size_changed)
        self.addToolBar(self.authoring_toolbar)
        self.execute_toolbar = ExecuteToolBar(self, self.font_size_changed)
        self.addToolBar(self.execute_toolbar)
        self.display_toolbar = DisplayToolBar(self, self.font_size_changed)
        self.addToolBar(self.display_toolbar)
        self.align_distribute_toolbar = AlignDistributeToolBar(
            self, self.font_size_changed
        )
        self.addToolBar(self.align_distribute_toolbar)
        # TABS WIDGET
        self.open_files_tab_widget = OpenFilesTabWidget(parent=self)
        self.open_files = {}  # TODO: Doesn't this duplicate what Nxt does?
        self.batch_builder = None
        self.previous_view = None
        # graph tabs
        self.open_files_tab_widget.currentChanged.connect(self.on_tab_change)
        self.setCentralWidget(self.open_files_tab_widget)
        if not user_dir.user_prefs.get(user_dir.USER_PREF.SHOW_STAGE_VIEW,
                                       True):
            self.open_files_tab_widget.hide()
        self.splash_screen.advance("Setting up dockwidgets...")
        # Dock Widgets

        self.splash_screen.advance("Property Editor...")
        # property editor
        self.property_editor = PropertyEditor(parent=self)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.property_editor)

        self.splash_screen.advance("Code Editor...")
        # code editor
        self.code_editor = CodeEditor(parent=self)
        self.code_editor.editor.viewport().installEventFilter(self)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.code_editor)

        # Find and Replace
        self.find_rep = FindRepDockWidget(parent=self)
        self.addDockWidget(QtCore.Qt.BottomDockWidgetArea, self.find_rep)
        self.find_rep.hide()
        self.splash_screen.advance("Layer Manager...")
        # layer manager
        self.layer_manager = LayerManager(parent=self)
        self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, self.layer_manager)

        self.splash_screen.advance("History View...")
        # history view
        self.history_view = HistoryView(parent=self)
        self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, self.history_view)

        self.splash_screen.advance("Build View...")
        # build View
        self.build_view = BuildView(parent=self)
        self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, self.build_view)

        self.splash_screen.advance("Output Log...")
        # output log
        self.output_log = OutputLog(parent=self)
        self.output_log.hide()
        self.addDockWidget(QtCore.Qt.BottomDockWidgetArea, self.output_log)

        self.splash_screen.advance("Workflow Tools...")
        # workflow tools
        self.workflow_tools = WidgetBuilder(parent=self)
        self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, self.workflow_tools)

        self.splash_screen.advance("Outliner...")
        # Outliner, opt in from the Window menu.
        self.outliner = Outliner(parent=self)
        self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, self.outliner)
        self.outliner.hide()

        self.splash_screen.advance("Instance View...")
        # Instance View, opt in from the Window menu.
        self.instance_view = InstanceView(parent=self)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.instance_view)
        self.instance_view.hide()

        # Variables, shown when code stops at a line breakpoint.
        self.variables_view = VariablesView(parent=self)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.variables_view)
        self.variables_view.hide()

        self.splash_screen.advance("AI Assistant...")
        # AI assistant, opt in. Made either way so the saved layout has a
        # place for it, but hidden while the assistant is off.
        self.ai_assistant = AiAssistant(parent=self)
        self.ai_assistant.open_settings.connect(self.open_ai_settings)
        self.ai_assistant.open_graph.connect(self.load_file)
        self.ai_assistant.show_attr.connect(self.property_editor.show_attr)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.ai_assistant)
        self.ai_assistant.hide()
        # Pages of Preferences, made the first time they are shown.
        self.ai_settings_dialog = None
        self.optional_components_dialog = None
        self.env_files_page = None
        self.preference_editor = None
        self.jedi_offered = False

        self.setCorner(QtCore.Qt.BottomRightCorner, QtCore.Qt.RightDockWidgetArea)
        self.setCorner(QtCore.Qt.BottomLeftCorner, QtCore.Qt.LeftDockWidgetArea)
        self.setTabPosition(QtCore.Qt.AllDockWidgetAreas, QtWidgets.QTabWidget.North)
        # Qt creates dock tab bars lazily when docks get tabified, so watch
        # for them to support double clicking a tab to float its dock
        for dock in self.findChildren(DockWidgetBase):
            dock.dockLocationChanged.connect(self.install_dock_tab_filters)
            dock.topLevelChanged.connect(self.install_dock_tab_filters)

        # status bar
        self.status_bar = QtWidgets.QStatusBar()
        self.status_bar.setSizeGripEnabled(False)
        self.status_bar.setContentsMargins(4, 4, 4, 4)
        theme.style(self.status_bar,
                    "QStatusBar { color: {TEXT_DIM}; background-color: {BASE};"
                    " border: none; border-top: 1px solid {BORDER}; }"
                    # No frame round each thing in it, the run's progress
                    # and Show Log.
                    " QStatusBar::item { border: none; }")
        self.setStatusBar(self.status_bar)

        # Permanent, so a message shown in the bar never hides it, and
        # stretched, so it starts at the left.
        self.run_progress = RunProgress(self, self.status_bar)
        self.status_bar.addPermanentWidget(self.run_progress, 1)

        self.log_button = QtWidgets.QPushButton("Show Log")
        self.log_button.setMinimumWidth(75)
        theme.style(self.log_button, '{EDITOR_SHEET}')
        self.output_log.visibilityChanged.connect(self.refresh_log_button)
        self.log_button.clicked.connect(self.log_button_clicked)
        self.status_bar.addPermanentWidget(self.log_button)
        self.refresh_log_button()

        self.logger = logging.getLogger("nxt")
        self.status_bar_handler = StatusBarHandler(self.status_bar)
        self.logger.addHandler(self.status_bar_handler)

        self.state_last_hidden = None
        # TODO set and load default geometry
        # TODO determine and create sensible default position and size for the window, perhaps 80% of available screen?
        # print QDesktopWidget.availableGeometry(self)
        self.resize(1600, 800)
        self.resizeDocks(
            [self.property_editor, self.code_editor], [400, 300], QtCore.Qt.Vertical
        )
        # The factory layout, for reset_layout to return to. Taken once the
        # docks have their default sizes, which a snapshot taken any earlier
        # does not have, and before showEvent restores the saved layout.
        self.default_layout_state = self.saveState()

        if filepath:
            self.load_file(filepath=filepath)
        else:
            self.new_tab()
        # menu bar
        # TODO: Depends on dock widgets this should change
        self.menu_bar = MenuBar(self)
        self.setMenuBar(self.menu_bar)
        self.menuBar().setNativeMenuBar(False)
        self._torn_off_framer = TornOffMenuFramer(self, self.menu_bar)
        self.display_actions.resolve_action.setChecked(True)
        # Rpc startup
        self.rpc_log_tail = None
        if start_rpc:
            self.startup_rpc_server(join=False)
        self.splash_screen.advance("Restoring font size...")
        self.restore_font_size()
        # Should this be a signal? Like Startup done, now you can refresh?
        self.splash_screen.finish(self)
        self.in_startup = False
        t = QtCore.QTimer()
        t.setInterval(256)

        def failure_check():
            if self.view:
                self.view.failure_check()
            t.stop()

        t.timeout.connect(failure_check)
        t.start()

        app = QtWidgets.QApplication.instance()
        app.aboutToQuit.connect(self.shutdown_rpc_server)
        # Once the window is up, say if an optional component needs an
        # update. Once a session at most.
        QtCore.QTimer.singleShot(1500, self.show_component_notice)

    # Build states
    def build_state_dir_and_name(self):
        """Where a build state file is offered: beside the graph, named
        after it."""
        model = self.model
        graph = model.top_layer.real_path if model else ''
        if graph:
            folder = os.path.dirname(graph)
            name = os.path.splitext(os.path.basename(graph))[0]
        else:
            folder, name = os.getcwd(), 'build'
        return folder, name + build_state.EXTENSION

    def save_build_state(self):
        """Save what the build has done so far to a file, to carry on
        from later."""
        model = self.model
        if model is None or not model.has_build_state():
            self.view.show_status('Nothing has been built yet to save.')
            return
        folder, name = self.build_state_dir_and_name()
        file_filter = 'nxt build states (*{})'.format(build_state.EXTENSION)
        file_path = QtWidgets.QFileDialog.getSaveFileName(
            self, 'Save Build State', os.path.join(folder, name),
            file_filter)[0]
        if not file_path:
            return
        state = model.save_build_state(file_path)
        if state is None:
            return
        if state.skipped:
            names = ', '.join(where for where, _ in state.skipped[:8])
            if len(state.skipped) > 8:
                names += ' and {} more'.format(len(state.skipped) - 8)
            details = '\n'.join('{}: {}'.format(where, why)
                                for where, why in state.skipped)
            NxtWarningDialog.show_message(
                'Some values could not be saved',
                'The build state is saved without {}. Python could not '
                'save them, Show Details says why. Nodes that use them '
                'may need to run again after loading it.'.format(names),
                details=details)
        else:
            self.view.show_status('Build state saved')

    def load_build_state(self):
        """Restore a saved build state. The next build carries on from
        it."""
        model = self.model
        if model is None:
            return
        folder, _ = self.build_state_dir_and_name()
        file_filter = 'nxt build states (*{})'.format(build_state.EXTENSION)
        file_path = QtWidgets.QFileDialog.getOpenFileName(
            self, 'Load Build State', folder, file_filter)[0]
        if not file_path:
            return
        loaded = model.load_build_state(file_path)
        if loaded is None:
            self.view.show_status('The build state could not be loaded, '
                                  'see the Output Log')
            return
        state, report = loaded
        problems = ([path + ' is no longer in the graph'
                     for path in report.missing_nodes] +
                    ['{} could not be read'.format(where)
                     for where, _ in report.failed])
        if problems:
            NxtWarningDialog.show_message(
                'Part of the build state was left out',
                'Loaded, without: {}. The next build carries on from '
                'it.'.format('; '.join(problems[:8])))
        stopped = state.last_node or 'the start'
        self.view.show_status('Build state loaded, stopped after {}. Run '
                              'from where you want to carry on.'
                              ''.format(stopped), msecs=10000)

    # RPC
    def startup_rpc_server(self, join=True):
        t = StartRPCThread(self)
        t.start()
        if join:
            t.wait()
        else:
            txt = "Waiting on rpc server..."
            txt_len = len(txt)
            self.count = 0

            def tick():
                self.splash_screen.say(txt[: self.count % -txt_len])
                self.count += 1

            timer = QtCore.QTimer()
            timer.setInterval(100)
            timer.timeout.connect(tick)
            t.finished.connect(timer.stop)
            timer.start()
            while not t.isFinished():
                QtWidgets.QApplication.processEvents()

    @staticmethod
    def handle_remote_log(record):
        logger.handle(record)

    def shutdown_rpc_server(self):
        if self.model:
            self.model.processing.emit(True)
        self.safe_stop_rpc_tailing()
        self.nxt.shutdown_rpc_server()
        if self.model:
            self.model.processing.emit(False)
        if not self.rpc_log_tail:
            return
        wait_started = time.time()
        while not self.rpc_log_tail.isFinished():
            QtWidgets.QApplication.processEvents()
            if time.time() - wait_started > 5:
                logger.error("Failed to stop rpc log tail!")
                return
        self.rpc_log_tail = None

    def safe_stop_rpc_tailing(self):
        if not self.rpc_log_tail:
            return
        self.handle_rpc_tailing_signals(False)
        self.rpc_log_tail.requestInterruption()

    def handle_rpc_tailing_signals(self, state):
        if not self.rpc_log_tail:
            return
        raw_write_func = self.output_log._write_raw_output
        rich_write_func = self.output_log.write_rich_output
        if state:
            self.rpc_log_tail.new_text.connect(raw_write_func)
            self.rpc_log_tail.new_text.connect(rich_write_func)
        else:
            self.rpc_log_tail.new_text.disconnect(raw_write_func)
            self.rpc_log_tail.new_text.disconnect(rich_write_func)

    def event(self, event):
        if event.type() == QtCore.QEvent.WindowDeactivate:
            self._held_keys = []
            self.zoom_keys_down = False
            self._was_deactivated = True
        elif (event.type() == QtCore.QEvent.WindowActivate and
              self._was_deactivated):
            # Coming back to the editor is when a file changed by
            # something else, a version control update say, is worth
            # mentioning. Not the first time the window comes up, it has
            # only just read its files. After the event, so the window is
            # up first.
            self._was_deactivated = False
            QtCore.QTimer.singleShot(0, self.check_files_changed_on_disk)
        elif (event.type() == QtCore.QEvent.MouseButtonPress and
              event.button() == QtCore.Qt.LeftButton and
              self.childAt(event.pos()) is None):
            # Nothing but the splitters between the panels is the window's
            # own to press. The graph keeps its picture while they move.
            self.release_held_frame()
            view = self.view
            if view:
                view.hold_frame(True)
                self._frame_held_by = view
        elif event.type() == QtCore.QEvent.MouseButtonRelease:
            self.release_held_frame()
        return super(MainWindow, self).event(event)

    def release_held_frame(self):
        """Let the graph a splitter drag held draw itself again."""
        view = self._frame_held_by
        self._frame_held_by = None
        if view is not None:
            view.hold_frame(False)

    def check_files_changed_on_disk(self):
        """Offer to reload the current graph's layer files that something
        else has changed on disk. Each change is offered once: keeping
        what is here is remembered until the file changes again, and
        saving over it still asks first, see save_layer.

        :return: whether anything was reloaded
        :rtype: bool
        """
        pref_key = user_dir.USER_PREF.CHECK_DISK_CHANGES
        if not user_dir.user_prefs.get(pref_key, True):
            return False
        model = self.model
        if not model or self._asking_about_disk or not self.isVisible():
            return False
        offered = self._offered_disk_stamps.setdefault(model.uid, {})
        changed = []
        for layer_path in model.layer_files_changed_on_disk():
            stamp = model.read_disk_stamp(layer_path)
            if offered.get(layer_path) != stamp:
                offered[layer_path] = stamp
                changed.append(layer_path)
        if not changed:
            return False
        unsaved = [p for p in changed if p in model.effected_layers]
        # The message takes the focus and gives it back, which would ask
        # again before this has been answered.
        self._asking_about_disk = True
        try:
            reload = FileChangedMessage.offer_reload(changed, unsaved,
                                                     parent=self)
        finally:
            self._asking_about_disk = False
        if not reload:
            return False
        self.set_waiting_cursor(True)
        try:
            return model.reload_layers(changed)
        finally:
            self.set_waiting_cursor(False)

    @staticmethod
    def set_waiting_cursor(state=True):
        if state:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        else:
            QtWidgets.QApplication.restoreOverrideCursor()

    def increase_font_size(self):
        self._change_font_size(1)

    def decrease_font_size(self):
        self._change_font_size(-1)

    def _change_font_size(self, delta, absolute=False, save=True):
        if absolute:
            font_size = delta
        else:
            font_size = self._font_size + delta
            self.font_size_changed.emit(delta)
        self._font_size = font_size
        if save:
            user_dir.user_prefs[user_dir.USER_PREF.FONT_SIZE] = font_size
        # The preference counts in points, as it always has. The font is
        # made in pixels, at the size a point is on a 96 dpi screen, so it
        # is that size in every host and on every platform.
        font = theme.font(theme.points_to_px(font_size))
        if nxt_editor.owns_qapp():
            app = QtWidgets.QApplication.instance()
            app.setFont(font)
            for widget in WIDGETS_WITH_FONTS:
                app.setFont(font, widget)
        else:
            # A host's application font is the host's: setting it changes
            # every widget in Maya too (#284, #304). So the font is set on
            # the editor's own widgets instead. They do not all inherit it
            # from the window: menus are windows of their own, and Qt gives
            # classes such as QMenuBar a font from the platform. Widgets
            # that chose their own font keep it.
            self.setFont(font)
            for widget in self.findChildren(QtWidgets.QWidget):
                explicit = widget.testAttribute(QtCore.Qt.WA_SetFont)
                if explicit and not widget.property(FONT_FOLLOWS_WINDOW):
                    continue
                widget.setFont(font)
                widget.setProperty(FONT_FOLLOWS_WINDOW, True)

        new_cb_stylesheet = """
QCheckBox::indicator {
    margin-left: 4px;
    width: %spx;
    height: %spx;
}
                    """ % (
            font_size * 1.5,
            font_size * 1.5,
        )
        # Every checkbox when the application is nxt's own, otherwise the
        # editor's checkboxes and not the host's.
        if nxt_editor.owns_qapp():
            widgets = QtWidgets.QApplication.allWidgets()
        else:
            widgets = self.findChildren(QtWidgets.QCheckBox)
        for widget in widgets:
            if isinstance(widget, QtWidgets.QCheckBox):
                widget.setStyleSheet(new_cb_stylesheet)

    def dress_palette(self):
        """Under a look whose host draws the widgets, the window's palette
        has the look's text colors, which are lighter than a host's own."""
        if theme.LOOK == theme.LOOK_HOST and theme.HOST_DRAWS:
            self.setPalette(theme.text_palette(
                QtWidgets.QApplication.palette(self)))
        elif self.testAttribute(QtCore.Qt.WA_SetPalette):
            # A palette with nothing set in it is the host's again.
            self.setPalette(QtGui.QPalette())

    def take_look(self):
        """Dress the editor in the look just put in place, where its
        stylesheets do not: the application's sheet, the palette and the
        font, which can be another family."""
        nxt_editor.dress_app()
        self.dress_palette()
        self._change_font_size(self._font_size, absolute=True, save=False)

    def restore_font_size(self):
        user_pref_size = user_dir.user_prefs.get(
            user_dir.USER_PREF.FONT_SIZE, FONTS.DEFAULT_SIZE
        )
        if user_pref_size > FONTS.DEFAULT_SIZE:
            self.font_size_changed.emit(user_pref_size - FONTS.DEFAULT_SIZE)
        elif user_pref_size < FONTS.DEFAULT_SIZE:
            self.font_size_changed.emit(FONTS.DEFAULT_SIZE - user_pref_size)
        self._change_font_size(user_pref_size, absolute=True, save=False)

    def reset_font_size(self):
        self._change_font_size(FONTS.DEFAULT_SIZE, absolute=True, save=False)
        user_dir.user_prefs.pop(user_dir.USER_PREF.FONT_SIZE)
        self.font_size_changed.emit(0)

    @staticmethod
    def create_remote_context(
        place_holder_text="",
        interpreter_exe=sys.executable,
        context_graph=None,
        exe_script_args=(),
    ):
        cur_context = nxt.remote.contexts.get_current_context_exe_name()
        pop_up = QtWidgets.QDialog()
        pop_up.setWindowTitle('Create context for "{}"'.format(cur_context))
        v_layout = QtWidgets.QVBoxLayout()
        pop_up.setLayout(v_layout)
        label = QtWidgets.QPlainTextEdit()
        info = (
            "Create remote context for your host "
            "Python interpreter/DCC\n"
            "Type your desired name in the box below "
            "and click create.".format(cur_context)
        )
        label.setPlainText(info)
        label.setReadOnly(True)
        font_metric = QtGui.QFontMetrics(label.document().defaultFont())
        text_size = font_metric.size(QtCore.Qt.TextExpandTabs, info)
        label.setFixedSize(text_size.width() + 50, text_size.height() + 30)
        v_layout.addWidget(label)
        h_layout = QtWidgets.QHBoxLayout()
        v_layout.addLayout(h_layout)
        name = QtWidgets.QLineEdit()
        name.setPlaceholderText(str(place_holder_text))
        name.setText(str(place_holder_text))
        create_button = QtWidgets.QPushButton("Create!")
        h_layout.addWidget(name)
        h_layout.addWidget(create_button)

        def do_create():
            try:
                nxt.create_context(
                    name.text(),
                    interpreter_exe=interpreter_exe,
                    context_graph=context_graph,
                    exe_script_args=exe_script_args,
                )
                pop_up.close()
            except (IOError, NameError) as e:
                info = str(e)
                msg = "Failed to create context!"
                logger.error(info)
                nxt_editor.dialogs.NxtWarningDialog.show_message(msg, info=info)

        create_button.pressed.connect(do_create)
        pop_up.exec_()

    def get_global_actions(self):
        """Get a list of NxtActions with the WindowShortcut context
        :return: List of NxtActions
        """
        global_actions = []
        for action in self.get_all_nxt_actions():
            if action.shortcutContext() == QtCore.Qt.WindowShortcut:
                global_actions += [action]
        return global_actions

    def get_all_nxt_actions(self):
        """Get a list of all NxtActions via the NxtActionContainer objects
        :return: List of NxtActions
        """
        all_actions = []
        all_containers = self.findChildren(actions.NxtActionContainer)
        for container in all_containers:
            all_actions += container.actions()
        return all_actions

    def get_hotkey_map(self):
        """Get a map of NxtAction containers and their actions in an
        ordered dict where each key is a row row for a QAbstractTableModel.
        :return: OrderedDict
        """
        hotkeys = OrderedDict()
        # Action container objects in the order we wish to display them
        action_containers = [
            self.app_actions,
            self.alignment_actions,
            self.display_actions,
            self.view_actions,
            self.layer_actions,
            self.node_actions,
            self.property_manager_actions,
            self.node_comment_actions,
            self.execute_actions,
            self.code_editor_actions,
        ]
        for container in action_containers:
            hotkeys[container.objectName()] = container.get_action_data()
        return hotkeys

    @property
    def view(self):
        return self.get_current_view()

    @property
    def model(self):
        if self.view:
            return self.view.model

    def new_tab(self, initial_stage=None, update=True):
        """Open a new graph view, optionally on a specific initial graph.
        Create necessary model, pass to nxt to connect graph to model,
        create tab for new file.
        :param initial_stage: Graph object to make new view of.
        :type initial_stage: nxt.core.Graph.Graph
        :param update: If true the different views will update
        :type update: bool
        """
        self.set_waiting_cursor(True)
        # get new graph
        if initial_stage:
            stage = initial_stage
        else:
            stage = self.nxt.new_file()
        # create model
        model = StageModel(stage=stage)
        model.processing.connect(self.set_waiting_cursor)
        model.request_ding.connect(self.ding)
        model.build_failed.connect(self.on_build_failed)
        model.layer_alias_changed.connect(partial(self.update_tab_title, model))
        # create view
        view = StageView(model=model, parent=self)
        # setup tab
        tab_index = self.open_files_tab_widget.count()
        self.open_files[model.uid] = {"stage": stage, "model": model, "view": view}
        self.open_files_tab_widget.addTab(view, stage._name)
        # These have to be hooked up whether or not this tab is the one
        # being shown. A file opened during startup is not shown, and
        # used to end up with a model that never told the window its
        # colors had changed, for as long as the session lasted.
        model.layer_color_changed.connect(self.update_target_color)
        model.wires_changed.connect(self.update_curved_action)
        model.target_layer_changed.connect(self.update_target_color)
        model.comp_layer_changed.connect(self.comp_target_color)
        if update:
            self.open_files_tab_widget.setCurrentIndex(tab_index)
            self.layer_manager.set_stage_model(model)
            self.update_target_color()
            self.update()  # TODO: Make this better
        self.set_waiting_cursor(False)

    def on_ignore_breaks_toggled(self, ignored=None):
        """Redraw the breakpoints of every open graph, which are hollow
        while they are ignored. Nodes cache how they look, so each is told.
        """
        for open_file in self.open_files.values():
            model = open_file.get('model')
            if model:
                model.breaks_changed.emit(tuple(model.get_breakpoints()))

    def on_build_failed(self, node_path=None):
        """A node failed and its build stopped. Builds can run long, so
        ding (unless the error sound is off in the Options menu) and, when
        the editor is not the window in front, flash it in the taskbar or
        dock until it is looked at.
        """
        self.ding()
        window = self.window()
        if not window.isActiveWindow():
            QtWidgets.QApplication.alert(window, 0)

    @staticmethod
    def ding():
        if user_dir.user_prefs.get(user_dir.USER_PREF.DING, True):
            QtWidgets.QApplication.instance().beep()

    def center_view(self):
        target_graph_view = self.get_current_view()
        if target_graph_view:
            target_graph_view.frame_opened()

    def load_file(self, filepath=None):
        """Open an NxtFileDialog to allow user to select .nxt file to open.
        Attempt to open resulting choice. If an attempt is made to open a
        file that is already open, we will just focus that  tab.
        :param filepath: path to file on disk
        :type filepath: str

        :return: bool -- whether or not the file was successfully loaded.
        :rtype: bool
        """
        if not filepath:
            # Beside the graph that is open, or with nothing saved open,
            # wherever a graph was last opened from.
            real_path = None
            try:
                real_path = self.model.stage.top_layer.real_path
            except AttributeError:
                pass
            _dir = os.path.dirname(real_path) if real_path else \
                user_dir.last_opened_dir()
            potential_path = NxtFileDialog.system_file_dialog(base_dir=_dir)
            if not potential_path:
                logger.debug("No file selected to load.")
                return
        else:
            potential_path = filepath
        # Try to load the file path via nxt
        self.set_waiting_cursor(True)
        new_stage = None
        try:
            new_stage = self.nxt.load_file(potential_path)
        except NewerFileError as e:
            self.set_waiting_cursor(False)
            if self.confirm_open_newer([(potential_path, e.version)]):
                new_stage = self._load_allowing_newer(potential_path)
        except IOError as e:
            NxtWarningDialog.show_message("Failed to Open", str(e))
        if new_stage and NewerFileError is not _NoNewerFileError:
            # A reference saved by a newer nxt is left out, as one that is
            # not found is. That can be opened anyway too.
            newer = self.newer_references(new_stage)
            if newer:
                self.set_waiting_cursor(False)
                if self.confirm_open_newer(newer):
                    self.nxt.unload_file(new_stage.uid)
                    new_stage = self._load_allowing_newer(potential_path)
        self.set_waiting_cursor(False)
        if new_stage:
            self.new_tab(initial_stage=new_stage, update=not self.in_startup)
            user_dir.editor_cache[user_dir.USER_PREF.LAST_OPEN] = potential_path
            for open_file in self.open_files.values():
                if open_file['stage'] is new_stage:
                    self.notify_missing_references(open_file['model'])

    @staticmethod
    def newer_references(stage):
        """The references of a loaded graph that were left out because a
        newer nxt saved them.

        :return: [(reference, version), ...]
        :rtype: list
        """
        newer = []
        for layer in stage._sub_layers:
            layer_dir = os.path.dirname(layer.real_path or '') or None
            for data in layer.sub_layers:
                if data.get('layer') is not None:
                    continue
                reference = data.get(nxt_layer.SAVE_KEY.FILEPATH)
                try:
                    nxt_io.load_file_data(reference, layer_dir)
                except NewerFileError as e:
                    newer.append((reference, e.version))
                except Exception:
                    # Not found, or broken some other way. Not this.
                    pass
        return newer

    @staticmethod
    def confirm_open_newer(files):
        """Ask whether to open files saved by a newer nxt anyway.

        :param files: [(path, version), ...]
        :rtype: bool
        """
        if len(files) == 1:
            path, version = files[0]
            text = ('"{}" was saved by a newer nxt ({}).'
                    ''.format(os.path.basename(path), version))
        else:
            text = '{} files were saved by a newer nxt ({}).'.format(
                len(files), ', '.join(sorted(set(v for _, v in files))))
        info = ('Open anyway? Anything this version does not understand is '
                'left out, and saving writes the file without it. Updating '
                'nxt is the safe way to open it.')
        button_text = {NxtConfirmDialog.Ok: 'Open Anyway',
                       NxtConfirmDialog.Cancel: 'Cancel'}
        return NxtConfirmDialog.show_message(
            text=text, info=info, button_text=button_text,
            icon=QtWidgets.QMessageBox.Icon.Warning)

    def _load_allowing_newer(self, filepath):
        self.set_waiting_cursor(True)
        try:
            with nxt_io.allow_newer_files():
                return self.nxt.load_file(filepath)
        except IOError as e:
            NxtWarningDialog.show_message("Failed to Open", str(e))
        finally:
            self.set_waiting_cursor(False)
        return None

    def notify_missing_references(self, model):
        """Say which references a graph could not load, with a button to
        fix them in the Reference Editor. Not modal, so it neither holds up
        a script opening graphs nor stops the graph being looked at first.

        :param model: StageModel of the graph just opened
        :return: the notice, or None when nothing was missing
        """
        missing = model.missing_references()
        if not missing:
            return None
        if self.missing_references_message is not None:
            self.missing_references_message.close()
        message = MissingReferencesMessage(missing, parent=self)
        layer = missing[0][0]

        def edit_references():
            self.edit_layer_references(layer, model=model)
        message.edit_requested.connect(edit_references)
        self.missing_references_message = message
        message.show()
        return message

    def save_open_tab(self):
        """Save the file that corresponds to the currently selected tab."""
        self.nxt.save_file(self.get_current_tab_file_path())

    def save_all_layers(self):
        if not self.model:
            return
        for layer in self.model.stage._sub_layers:
            self.save_layer(layer)

    def edit_layer_references(self, layer=None, model=None):
        """Open the reference editor on a layer.

        :param layer: layer to edit, defaults to the one being targeted
        :param model: graph the layer is in, defaults to the current one
        :return: whether the dialog was accepted
        :rtype: bool
        """
        model = model or self.model
        if not model:
            return False
        layer = layer or model.target_layer
        layer_path = getattr(layer, 'real_path', None)
        dialog = ReferenceEditor(model, layer_path=layer_path,
                                 parent=self)
        return bool(dialog.exec_())

    def reload_layer_source(self, layer=None):
        """Re-read a layer, and what it references, from disk.

        :param layer: layer to reload, defaults to the one being targeted
        :return: whether anything was reloaded
        :rtype: bool
        """
        if not self.model:
            return False
        layer = layer or self.model.target_layer
        if layer is None:
            return False
        layers = ReloadSourceDialog.get_layers(self.model, layer, parent=self)
        if not layers:
            return False
        self.set_waiting_cursor(True)
        try:
            return self.model.reload_layers([l.real_path for l in layers])
        finally:
            self.set_waiting_cursor(False)

    def layer_or_target(self, layer=None):
        """The layer to act on: the given one when it belongs to the graph
        being looked at, otherwise that graph's target layer.

        A layer from another tab is never the one meant. Saving one saved
        a new graph over the file of a layer right clicked earlier in
        another tab.
        """
        if not self.model:
            return None
        if layer is not None:
            if any(layer is l for l in self.model.stage._sub_layers):
                return layer
            logger.debug('Ignoring a layer from another graph.')
        return self.model.target_layer

    def save_layer(self, layer=None):
        layer = self.layer_or_target(layer)
        if not layer:
            return
        if not layer.real_path:
            layer_saved = self.save_layer_as(layer, open_in_new_tab=False)
        else:
            if self.model.layer_file_changed_on_disk(layer.real_path):
                choice = FileChangedMessage.before_save(layer.real_path,
                                                        parent=self)
                if choice == FileChangedMessage.RELOAD:
                    self.reload_layer_source(layer)
                    return
                if choice != FileChangedMessage.OVERWRITE:
                    return
            self.set_waiting_cursor(True)
            self.nxt.save_layer(layer)
            layer_saved = True
            user_dir.editor_cache[user_dir.USER_PREF.LAST_OPEN] = layer.real_path
        self.view.update_filepath()
        if layer_saved:
            try:
                self.model.effected_layers.remove(layer.real_path)
            except KeyError:  # Layer may not have been changed
                pass
        self.model.layer_saved.emit(layer.real_path)
        self.set_waiting_cursor(False)

    def save_layer_as(self, layer=None, open_in_new_tab=True):
        """Prompt the user to select a save location for a layer.

        If no layer is specified the target layer is used.

        :param layer: path to prompt for, defaults to target layer.
        :type layer: nxt_layer.SpecLayer, optional
        :param open_in_new_tab: If True, open the layer in a new tab after save
        :type start: str, optional
        :return: True if save was successful, false otherwise.
        :rtype: bool
        """
        layer = self.layer_or_target(layer)
        if not layer:
            return False
        old_real_path = layer.real_path
        old_path = layer.filepath
        if not old_real_path:
            open_in_new_tab = False
            base_dir = os.path.join(user_dir.USER_DIR, layer.get_alias())
        else:
            base_dir = layer.real_path
        caption = 'Save "{}"'.format(layer.get_alias())
        save_path = NxtFileDialog.system_file_dialog(base_dir, "save", caption=caption)
        if not save_path:
            return False
        self.set_waiting_cursor(True)
        # Opened in a new tab, the save is a copy and this tab keeps the
        # original as it was, references included. Otherwise this layer
        # becomes the new file.
        self.nxt.save_layer(layer, filepath=save_path,
                            as_copy=open_in_new_tab)
        user_dir.editor_cache[user_dir.USER_PREF.LAST_OPEN] = save_path
        layer.filepath = old_path
        if open_in_new_tab:
            self.load_file(save_path)
        elif layer is self.model.top_layer:
            tab_idx = self.open_files_tab_widget.currentIndex()
            self.open_files_tab_widget.setTabText(tab_idx, layer.alias)
        tab_idx = self.open_files_tab_widget.currentIndex()
        self.on_tab_change(tab_idx)
        self.set_waiting_cursor(False)
        return True

    def open_source(self, layer):
        if not layer:
            layer = self.model.display_layer
        self.load_file(layer.real_path)

    def show_layer_in_file_browser(self, layer=None):
        """Open the OS file browser on the file a layer is saved in. Defaults
        to the target layer, the one the File menu saves.
        """
        if not self.model:
            return
        if not layer:
            layer = self.model.target_layer
        file_browser.show_in_file_browser(layer.real_path)

    def find_startpoint(self):
        """Cycles through start points"""
        if not self.model:
            return
        start_nodes = self.model.get_start_nodes()
        start_node_len = len(start_nodes)
        if not start_node_len:
            logger.warning("No start nodes found.")
            return
        in_range = self.last_focused_start in range(start_node_len)
        if in_range:
            idx = self.last_focused_start
        else:
            idx = 0
            self.last_focused_start = idx
        self.last_focused_start += 1
        self.model.select_and_frame(start_nodes[idx])

    def undo(self):
        current_view = self.get_current_view()
        if current_view:
            model = current_view.model
            model.undo()

    def redo(self):
        current_view = self.get_current_view()
        if current_view:
            model = current_view.model
            model.redo()

    def refresh_log_button(self):
        if self.output_log.isVisible():
            self.log_button.setText("Hide Log")
        else:
            self.log_button.setText("Show Log")

    def log_button_clicked(self):
        if self.output_log.isVisible():
            self.output_log.hide()
            return
        self.output_log.show()
        self.output_log.raise_()

    def update_tab_title(self, model, layer_changed):
        tab_idx = self.open_files_tab_widget.currentIndex()
        view = self.open_files_tab_widget.widget(tab_idx)
        cur_model = view.model
        if model is not cur_model:
            return
        if layer_changed != model.top_layer.real_path:
            return
        new_title = model.get_layer_alias(layer_changed)
        self.open_files_tab_widget.setTabText(tab_idx, new_title)

    def on_tab_change(self, tab_index):
        """Happens every tab change. Used to keep the dock widgets aware of
        the current graph model.
        """
        view = self.open_files_tab_widget.widget(tab_index)
        if not view:
            return
        if view == self.previous_view:
            return
        self.previous_view = view
        # Each graph is isolated, and in Meta Data mode, on its own.
        self.view_actions.isolate_action.setChecked(
            getattr(view, 'isolating', False))
        self.display_actions.meta_data_mode_action.setChecked(
            view.model.meta_data_mode)
        uid = view.model.uid
        self.last_focused_start = 0
        if uid in self.open_files.keys():
            model = self.open_files[uid]["model"]
            # A graph opened into a background tab has not been composited
            # or drawn yet. Selecting the tab is what asks for that, and
            # it only ever happens once per graph: the dock widgets below
            # are handed a graph that is ready to be described.
            self.set_waiting_cursor(True)
            try:
                view.ensure_drawn()
            finally:
                self.set_waiting_cursor(False)
            layer_path = model.get_layer_path(model.top_layer)
            title = model.get_layer_alias(layer_path)
            self.open_files_tab_widget.setTabText(tab_index, title)
            self.property_editor.set_stage_model(model)
            self.code_editor.set_stage_model(model)
            self.layer_manager.set_stage_model(model)
            self.history_view.set_stage_model(model)
            self.workflow_tools.set_stage_model(model)
            self.build_view.set_stage_model(model)
            self.find_rep.set_stage_model(model)
            self.ai_assistant.set_stage_model(model)
            self.outliner.set_stage_model(model)
            self.instance_view.set_stage_model(model)
            self.variables_view.set_stage_model(model)
            self.output_log.set_stage_model(model)
            self.run_progress.set_stage_model(model)
            self.update_target_color()
            logger.debug("Successfully set up new tab.")
            self.last_focused_tab = tab_index
            self.update_implicit_action()
            self.update_curved_action()
            # The preferred style may have changed in another tab since.
            view.draw_wires()
            view.toggle_grid(
                user_dir.user_prefs.get(user_dir.USER_PREF.SHOW_GRID, True)
            )
            view.toggle_mini_map(
                user_dir.user_prefs.get(user_dir.USER_PREF.SHOW_MINI_MAP,
                                        True)
            )
            model.destroy_cmd_port.connect(self.update_cmd_port_action)
        else:
            logger.critical("Failed to set up new tab.")
        view.setFocus()
        self.tab_changed.emit()

    def get_current_tab_file_path(self):
        """Get the file path of the currently open tab.

        :return: File path of the currently open tab.
        :rtype:str
        """
        if not self.model:
            return
        return self.model.get_layer_path(self.model.stage.top_layer)

    def get_current_tab_model(self):
        """Get the file path of the currently open tab.
        :return: File path of the currently open tab.
        """
        idx = self.open_files_tab_widget.currentIndex()
        widget = self.open_files_tab_widget.widget(idx)
        if widget:
            uid = widget.model.uid
            return self.open_files[uid]["model"]

    def get_current_view(self):
        return self.open_files_tab_widget.currentWidget()

    def update_cmd_port_action(self):
        self.execute_actions.enable_cmd_port_action.blockSignals(True)
        if self.model:
            state = self.model.use_cmd_port
        else:
            state = False
        self.execute_actions.enable_cmd_port_action.setChecked(state)
        self.execute_actions.enable_cmd_port_action.blockSignals(False)

    def update_curved_action(self):
        if not self.model:
            return
        curved = self.model.get_connection_style() == wires.CURVED
        self.view_actions.curved_action.blockSignals(True)
        self.view_actions.curved_action.setChecked(curved)
        self.view_actions.curved_action.blockSignals(False)

    def update_implicit_action(self):
        self.view_actions.implicit_action.blockSignals(True)
        state = connection_graphics_item.lines_shown()
        self.view_actions.implicit_action.setChecked(state)
        self.view_actions.implicit_action.blockSignals(False)

    def comp_target_color(self, *_args):
        """The target color, after a change to the comp. Most leave the
        color as it was, and styling the panels again is slow."""
        if not self.model:
            return
        color = self.model.get_layer_color(self.model.display_layer)
        if (self.model, color) == getattr(self, '_target_color_shown', None):
            return
        self.update_target_color()

    def update_target_color(self):
        if not self.model:
            return
        disp_layer = self.model.display_layer
        color = self.model.get_layer_color(disp_layer)
        self._target_color_shown = (self.model, color)

        # update widgets
        # The target layer's color, as a line under the file tabs.
        self.open_files_tab_widget.setStyleSheet(
            "QTabWidget::pane { border: none; border-top: 2px solid %s; }"
            % color
        )
        self.open_files_tab_widget.update()
        self.code_editor.update_border_color()
        self.property_editor.update_styles()

    def keyPressEvent(self, event):
        key = event.key()
        if key not in self._held_keys:
            self._held_keys.append(key)
        self.zoom_keys_down = False
        match = QtGui.QKeySequence(*self._held_keys).matches(self.zoom_keys)
        if match == QtGui.QKeySequence.SequenceMatch.ExactMatch:
            self.zoom_keys_down = True
        event.accept()

    def keyReleaseEvent(self, event):
        key = event.key()
        if key in self._held_keys:
            self._held_keys.remove(key)
        self.zoom_keys_down = False
        match = QtGui.QKeySequence(*self._held_keys).matches(self.zoom_keys)
        if match == QtGui.QKeySequence.SequenceMatch.ExactMatch:
            self.zoom_keys_down = True

    def eventFilter(self, widget, event):
        # enter editing after update_code_is_local
        if event.type() == QtCore.QEvent.MouseButtonDblClick:
            if isinstance(widget.parent(), NxtCodeEditor):
                self.code_editor.update_code_is_local()
                self.code_editor.enter_editing()
            elif isinstance(widget, QtWidgets.QTabBar):
                return self.float_dock_from_tab(widget, event.pos())

        return False

    def float_dock_from_tab(self, tab_bar, pos):
        """Float the dock widget whose tab sits at `pos` in `tab_bar`.
        :param tab_bar: QTabBar of a dock area owned by this window
        :param pos: QPoint click position local to the tab bar
        :return: True if a dock was floated
        """
        index = tab_bar.tabAt(pos)
        if index == -1:
            return False
        title = tab_bar.tabText(index)
        for dock in self.findChildren(DockWidgetBase):
            if dock.windowTitle() == title:
                dock.setFloating(True)
                dock.raise_()
                return True
        return False

    def install_dock_tab_filters(self, *args):
        """Defer a tick so Qt has (re)built its internal dock tab bars."""
        QtCore.QTimer.singleShot(0, self.scan_dock_tab_bars)

    def scan_dock_tab_bars(self):
        """Filter the dock area tab bars so tab double clicks reach
        eventFilter. Qt creates them lazily when docks get tabified.
        """
        for tab_bar in self.findChildren(QtWidgets.QTabBar):
            if tab_bar.parent() is self:
                tab_bar.installEventFilter(self)

    def show(self):
        """Framing after the window is shown because the frame is based on the window's size."""
        super(MainWindow, self).show()
        self.center_view()
        if self.preference_editor is None and PREPARE_PREFERENCES_MS >= 0:
            QtCore.QTimer.singleShot(PREPARE_PREFERENCES_MS,
                                     self.prepare_preferences)

    def prepare_preferences(self):
        """Build Preferences while the editor is idle, so it opens the moment
        it is asked for."""
        if self.preference_editor is not None:
            return
        from nxt_editor.preference_editor import PreferenceEditor
        dialog = PreferenceEditor(main_window=self)
        # Its window is made now too, which Qt otherwise does as it first
        # shows. Not with winId(), which also gives every child of the
        # editor a native window of its own, and those draw over the
        # boxes the graph opens, such as Find Node.
        dialog.create()
        self.preference_editor = dialog

    def reset_layout(self):
        """Restore all dock widgets and toolbars to the default layout."""
        self.restoreState(self.default_layout_state)
        self.state_last_hidden = None

    def set_stage_view_visible(self, visible):
        """Show or hide the graph, and remember it for next time."""
        self.open_files_tab_widget.setVisible(visible)
        user_dir.user_prefs[user_dir.USER_PREF.SHOW_STAGE_VIEW] = visible

    def open_color_range(self):
        """Window > Layer Color View."""
        from nxt_editor.color_range_dialog import ColorRangeDialog
        dialog = ColorRangeDialog(parent=self,
                                  apply=self.refresh_layer_colors)
        dialog.exec_()
        return dialog

    def refresh_layer_colors(self):
        """Redraw everything shown in a layer's color, after the range
        colors are shown in changed."""
        for open_file in self.open_files.values():
            model = open_file.get('model')
            if model is not None:
                model.layer_color_changed.emit(nxt_layer.LAYERS.TOP)
        self.layer_manager.layer_tree.viewport().update()
        editor = self.property_editor
        if getattr(editor, 'stage_model', None):
            editor.set_represented_node()

    def open_preferences(self, section=None):
        """Edit > Preferences, at a section when one is named. One window,
        kept open beside the editor while you work.

        :param section: the name of a section or page to show
        :return: the Preferences window
        """
        from nxt_editor.preference_editor import PreferenceEditor
        dialog = self.preference_editor
        if dialog is None:
            dialog = PreferenceEditor(main_window=self)
            self.preference_editor = dialog
        if section:
            dialog.go_to_page(section)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def settings_page(self, name, parent):
        """A page of Preferences that is a window of its own elsewhere,
        made the first time Preferences shows it.

        :param name: one of preference_editor.PAGES
        :param parent: the Preferences window
        :rtype: QtWidgets.QWidget
        """
        from nxt_editor import preference_editor as prefs
        if name == prefs.AI_ASSISTANT:
            from nxt_editor.ai.settings_dialog import AiSettingsDialog
            page = AiSettingsDialog(parent=parent)
            page.enabled_changed.connect(self.on_ai_enabled_changed)
            page.settings_changed.connect(
                self.ai_assistant.refresh_providers)
            self.ai_settings_dialog = page
        elif name == prefs.ENV_VARIABLES:
            from nxt_editor import env_dialog
            page = env_dialog.EnvFilesDialog(parent=parent)
            self.env_files_page = page
            # Edits are applied with Apply, and asked about on closing.
            return prefs.embedded(page,
                                  keep=(QtWidgets.QDialogButtonBox.Apply,))
        elif name == prefs.OPTIONAL_COMPONENTS:
            from nxt_editor.optional_components import \
                OptionalComponentsDialog
            # One given to the window already is used, as tests do.
            page = self.optional_components_dialog
            if page is None:
                page = OptionalComponentsDialog(parent=parent)
            else:
                page.setParent(parent)
            page.changed.connect(self.on_optional_component_changed)
            page.close_button.hide()
            # It has a title of its own.
            page.has_title = True
            self.optional_components_dialog = page
        else:
            raise ValueError('No settings page {}'.format(name))
        return prefs.embedded(page)

    def open_env_files(self):
        """Edit > Preferences > Environment Variables."""
        from nxt_editor import env_dialog
        if not env_dialog.available():
            # There is no page for it, see PreferenceEditor.
            return None
        self.open_preferences('Environment Variables')
        return self.env_files_page

    def open_batch_builder(self):
        """Execute > Batch Build. One dialog, brought forward if it is
        already open.

        :rtype: nxt_editor.batch_builder.BatchBuilder
        """
        from nxt_editor import batch_builder
        dialog = self.batch_builder
        if dialog is None:
            dialog = self.batch_builder = batch_builder.BatchBuilder(
                parent=self)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def open_ai_settings(self):
        """Edit > Preferences > AI Assistant."""
        self.open_preferences('AI Assistant')
        return self.ai_settings_dialog

    def open_optional_components(self, focus=None):
        """Edit > Preferences > Optional Components.

        :param focus: the id of a component to point at
        """
        self.open_preferences('Optional Components')
        dialog = self.optional_components_dialog
        if not dialog.busy():
            dialog.refresh()
        if focus:
            dialog.focus(focus)
        return dialog

    def offer_jedi(self):
        """Python Analysis was picked without jedi: ask, the first time a
        session, whether to install it, and after that go straight to the
        dialog."""
        from nxt_editor.integration import optional_deps
        from nxt_editor.optional_components import Hint
        if self.jedi_offered:
            return self.open_optional_components(focus=optional_deps.JEDI.id)
        self.jedi_offered = True
        hint = Hint(parent=self)
        if hint.exec_() != QtWidgets.QDialog.Accepted:
            return None
        dialog = self.open_optional_components(focus=optional_deps.JEDI.id)
        dialog.install(optional_deps.JEDI)
        return dialog

    def on_optional_component_changed(self, component_id):
        """Pick up what was just installed or removed, without a restart."""
        from nxt_editor.dockwidgets import code_completion
        from nxt_editor.integration import optional_deps
        if component_id != optional_deps.JEDI.id:
            return
        code_completion.JEDI.reset()
        self.code_editor_actions.refresh_jedi_action()
        editor = getattr(self, 'code_editor', None)
        if editor is not None:
            editor.editor.invalidate_completion_words()

    def show_component_notice(self):
        from nxt_editor import optional_components
        try:
            return optional_components.show_startup_notice(
                self.status_bar, self.open_optional_components)
        except RuntimeError:
            # The window went before the timer did.
            return None

    def on_ai_enabled_changed(self, enabled):
        if enabled:
            self.ai_assistant.refresh_providers()
            self.ai_assistant.show()
            self.ai_assistant.raise_()
        else:
            self.ai_assistant.close()

    def showEvent(self, event):
        self.install_dock_tab_filters()
        if self.state_last_hidden:
            self.restoreState(self.state_last_hidden)
            super(MainWindow, self).showEvent(event)
            return
        state_key = user_dir.EDITOR_CACHE.WINODW_STATE
        geo_key = user_dir.EDITOR_CACHE.MAIN_WIN_GEO
        saved_state = user_dir.editor_cache.get(state_key)
        if saved_state:
            self.restoreState(QtCore.QByteArray(saved_state))
        saved_geo = user_dir.editor_cache.get(geo_key)
        if saved_geo:
            self.restoreGeometry(QtCore.QByteArray(saved_geo))
        if not ai_providers.is_enabled():
            self.ai_assistant.hide()
        state_key = user_dir.EDITOR_CACHE.NODE_PROPERTY_STATE
        property_state = user_dir.editor_cache.get(state_key)
        if property_state:
            self.property_editor.model.state = property_state
        if self.view:
            self.view.setFocus()
        super(MainWindow, self).showEvent(event)

    def hideEvent(self, event):
        self.state_last_hidden = self.saveState()
        super(MainWindow, self).hideEvent(event)

    def closeEvent(self, event):
        """Check for unsaved work before accepting the event. If the event
        is accepted we also save the state of the UI before closing."""
        if self._closing:
            self._closing = False
            event.ignore()
            return
        dirty_models = []
        for open_file_dict in self.open_files.values():
            unsaved = open_file_dict["model"].get_unsaved_changes()
            if unsaved:
                dirty_models += [open_file_dict["model"]]
        if dirty_models:
            resp = UnsavedLayersDialogue.save_before_exit(dirty_models, self)
            if resp == QtWidgets.QDialog.Rejected:
                event.ignore()
                return
        if not self.close_windows():
            event.ignore()
            return
        event.accept()
        self.shutdown_rpc_server()
        # Window state
        state_key = user_dir.EDITOR_CACHE.WINODW_STATE
        geo_key = user_dir.EDITOR_CACHE.MAIN_WIN_GEO
        user_dir.editor_cache[state_key] = self.saveState()
        user_dir.editor_cache[geo_key] = self.saveGeometry()
        state_key = user_dir.EDITOR_CACHE.NODE_PROPERTY_STATE
        property_state = self.property_editor.model.state
        if property_state:
            user_dir.editor_cache[state_key] = str(property_state)

        nxt_log.stop_session_log(self.nxt.log_file)
        # The nxt logger is process wide; see OutputLog.detach_from_logging.
        self.logger.removeHandler(self.status_bar_handler)
        # Close our dock widgets.
        for child in self.children():
            if isinstance(child, DockWidgetBase):
                child.close()
        # Save closing session
        closing_session = []
        for file_dict in self.open_files.values():
            model = file_dict["model"]
            real_path = model.top_layer.real_path
            if not real_path:
                continue
            closing_session += [str(real_path)]
        if closing_session:
            pref_key = user_dir.EDITOR_CACHE.LAST_CLOSED
            last_sessions = user_dir.editor_cache.get(pref_key, [])
            last_sessions += [closing_session]
            user_dir.editor_cache[pref_key] = last_sessions
        self._closing = True
        self.close_signal.emit()
        super(MainWindow, self).closeEvent(event)

    def close_windows(self):
        """Close the windows the editor opened, Preferences and the like,
        as it closes. In a host the editor's window is kept after it
        closes, and its windows with it, so they would stay up. Floating
        panels are left to the layout, which keeps where they are.

        :return: False when one would not close, Preferences asking about
            unapplied environment variables for example
        """
        for child in self.findChildren(QtWidgets.QWidget):
            if (not child.isWindow() or not child.isVisible() or
                    isinstance(child, QtWidgets.QDockWidget)):
                continue
            child.close()
            if child.isVisible():
                return False
        return True

    def set_host_label(self, text):
        """Say in the title which session of the host this editor belongs
        to, a scene's file name for example. Two sessions of one host each
        have an editor, and their titles are otherwise the same. A host can
        call this whenever the label changes. Long labels are shortened in
        the title, `host_label` keeps the whole text.

        :param text: Short text shown after the host's name, empty for none.
        :type text: str
        """
        self.host_label = (text or "").strip()
        shown = self.host_label
        if len(shown) > HOST_LABEL_MAX:
            # The start says what it is, the end which version and type.
            keep = (HOST_LABEL_MAX - 3) // 2
            shown = shown[:keep] + "..." + shown[-keep:]
        if shown:
            shown = " [{}]".format(shown)
        self.setWindowTitle(
            "nxt {}{}".format(self.host_app, shown) + self._title_versions
        )

    def validate_layers_saved(self, model=None, single_layer=None):
        model = model or self.model
        if single_layer:
            layers = [single_layer]
        else:
            layers = model.stage._sub_layers
        unsaved = model.get_unsaved_changes(layers=layers)
        if unsaved and not single_layer:
            resp = UnsavedLayersDialogue.save_before_exit([model], self)
            if resp == QtWidgets.QDialog.Rejected:
                return False
        elif unsaved and single_layer:
            info = 'Layer "{}" has unsaved changes!'.format(single_layer.alias)
            resp = UnsavedChangesMessage.save_before_close(info=info)
            save = UnsavedChangesMessage.Save
            cancel = UnsavedChangesMessage.Cancel
            if resp == cancel:
                return False
            if resp == save:
                self.save_layer(single_layer)
                return True
        return True


class ToolBar(QtWidgets.QToolBar):

    def __init__(self, parent=None, resize_signal=None):
        super(ToolBar, self).__init__(parent=parent)
        # self.setFixedHeight(32)
        self.default_size = 19
        self.size = self.default_size
        self.setIconSize(QtCore.QSize(self.default_size, self.default_size))
        if resize_signal:
            resize_signal.connect(self.font_size_changed)

    def font_size_changed(self, delta):

        if delta == 0:
            self.size = self.default_size
        else:
            self.size = self.size + delta
        # Qt asks each action's own icon for this size. Its icon is left
        # as it is: a copy at one size was resampled again at the next,
        # blurrier each time, and lost how the icon is drawn disabled.
        self.setIconSize(QtCore.QSize(self.size, self.size))
        self.update()


class NodeAuthoringToolBar(ToolBar):

    def __init__(self, parent=None, resize_signal=None):
        super(NodeAuthoringToolBar, self).__init__(
            parent=parent, resize_signal=resize_signal
        )
        self.setObjectName("Node Authoring")
        self.setWindowTitle("Node Authoring Toolbar")
        self.main_window = parent
        self.node_actions = self.main_window.node_actions
        self.main = QtWidgets.QWidget()
        self.addWidget(self.main)

        self.layout = QtWidgets.QGridLayout()
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.main.setLayout(self.layout)
        # add node
        self.addAction(self.node_actions.add_node_action)
        # delete node
        self.addAction(self.node_actions.delete_node_action)
        self.addSeparator()
        # duplicate node
        self.addAction(self.node_actions.duplicate_node_action)
        # instance node
        self.addAction(self.node_actions.instance_node_action)
        # remove instance node
        self.addAction(self.node_actions.remove_instance_action)
        self.addSeparator()
        # cut node
        self.addAction(self.node_actions.cut_node_action)
        # copy node
        self.addAction(self.node_actions.copy_node_action)
        # paste node
        self.addAction(self.node_actions.paste_node_action)
        self.addSeparator()

        # localize node
        self.addAction(self.node_actions.localize_node_action)
        # revert node
        self.addAction(self.node_actions.revert_node_action)
        self.addSeparator()
        # align, one button with every way in its menu
        alignment = self.main_window.alignment_actions
        self.align_menu = alignment.align_menu(self)
        self.align_button = QtWidgets.QToolButton(self)
        self.align_button.setIcon(self.align_menu.icon())
        self.align_button.setToolTip('Align and distribute the selected '
                                     'nodes and points')
        self.align_button.setMenu(self.align_menu)
        self.align_button.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.align_button.setIconSize(self.iconSize())
        self.iconSizeChanged.connect(self.align_button.setIconSize)
        self.addWidget(self.align_button)
        # select all
        self.addAction(self.node_actions.select_all_action)


class AlignDistributeToolBar(ToolBar):

    def __init__(self, parent=None, resize_signal=None):
        super(AlignDistributeToolBar, self).__init__(
            parent=parent, resize_signal=resize_signal
        )
        self.setObjectName("Alignment Tools")
        self.setWindowTitle("Grid Snap Toolbar")
        self.main_window = parent
        self.addAction(self.main_window.alignment_actions.snap_action)


class ExecuteToolBar(ToolBar):

    def __init__(self, parent=None, resize_signal=None):
        super(ExecuteToolBar, self).__init__(parent=parent, resize_signal=resize_signal)
        self.setObjectName("Execute Tools")
        self.setWindowTitle("Execute Toolbar")
        self.main_window = parent
        self.exec_actions = self.main_window.execute_actions
        self.addActions(
            [
                self.exec_actions.execute_graph_action,
                self.exec_actions.stop_exec_action,
                self.exec_actions.execute_selected_action,
                self.exec_actions.execute_from_action,
                self.exec_actions.execute_hierarchy_action,
            ]
        )
        self.addSeparator()
        self.addActions(
            [
                self.exec_actions.add_start_action,
                self.exec_actions.remove_start_action,
                self.exec_actions.find_start_action,
            ]
        )
        self.addSeparator()
        self.addActions(
            [
                self.exec_actions.add_break_action,
                self.exec_actions.remove_break_action,
                self.exec_actions.clear_breaks_action,
                self.exec_actions.ignore_breaks_action,
            ]
        )


class DisplayToolBar(ToolBar):

    def __init__(self, parent=None, resize_signal=None):
        super(DisplayToolBar, self).__init__(parent=parent, resize_signal=resize_signal)
        self.setObjectName("Display Tools")
        self.setWindowTitle("Display Toolbar")
        self.main_window = parent
        self.view_actions = self.main_window.view_actions
        self.display_actions = self.main_window.display_actions
        self.addAction(self.display_actions.raw_action)
        self.addAction(self.display_actions.resolve_action)
        self.addAction(self.display_actions.cached_action)
        self.addSeparator()
        self.addAction(self.display_actions.meta_data_mode_action)
        self.addSeparator()
        # Connection view
        self.addAction(self.view_actions.grid_action)
        self.lines_menu = self.view_actions.lines_menu(self)
        self.lines_button = QtWidgets.QToolButton(self)
        self.lines_button.setIcon(self.view_actions.lines_icon)
        self.lines_button.setToolTip('Choose which lines are shown')
        self.lines_button.setMenu(self.lines_menu)
        self.lines_button.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.lines_button.setIconSize(self.iconSize())
        self.iconSizeChanged.connect(self.lines_button.setIconSize)
        self.addWidget(self.lines_button)
        self.addSeparator()
        self.addAction(self.view_actions.frame_all_action)
        self.addAction(self.view_actions.frame_selection_action)
        self.bookmarks_menu = self.view_actions.bookmarks_menu(self)
        self.bookmarks_button = QtWidgets.QToolButton(self)
        self.bookmarks_button.setIcon(self.view_actions.bookmarks_icon)
        self.bookmarks_button.setToolTip('Bookmarks: add one, go to one, '
                                         'rename or delete one')
        self.bookmarks_button.setMenu(self.bookmarks_menu)
        self.bookmarks_button.setPopupMode(
            QtWidgets.QToolButton.InstantPopup)
        self.bookmarks_button.setIconSize(self.iconSize())
        self.iconSizeChanged.connect(self.bookmarks_button.setIconSize)
        self.addWidget(self.bookmarks_button)
        self.addSeparator()
        self.addAction(self.view_actions.hide_attrs_action)
        self.addAction(self.view_actions.disp_local_attrs_action)
        self.addAction(self.view_actions.disp_inst_attrs_action)
        self.addAction(self.view_actions.disp_all_attrs_action)


def frame_torn_off_menu(menu):
    """Give a torn off menu the frame of a small tool window back, title bar
    and close button, where a style took it away, keeping it where it is.
    """
    try:
        if not menu.windowFlags() & QtCore.Qt.FramelessWindowHint:
            return
        visible = menu.isVisible()
        at = menu.pos()
        menu.setAttribute(QtCore.Qt.WA_TranslucentBackground, False)
        menu.setWindowFlag(QtCore.Qt.FramelessWindowHint, False)
        if visible:
            menu.move(at)
            menu.show()
    except RuntimeError:
        pass  # closed, and so deleted, before this ran


class TornOffMenuFramer(QtCore.QObject):
    """Watches the widgets a torn off menu can be made a child of, and
    gives each menu torn off its frame back, see frame_torn_off_menu.

    Qt's Windows 11 style makes every menu frameless for its rounded
    corners, the torn off one too, which left it with no title bar to drag
    it by or close it with. Qt makes a menu torn off by a click a child of
    the window, and one torn off in code a child of the menu bar.
    """

    def __init__(self, *watched):
        super(TornOffMenuFramer, self).__init__(watched[0])
        for widget in watched:
            widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.ChildPolished:
            child = event.child()
            if (child.isWidgetType() and
                    child.metaObject().className() == 'QTornOffMenu'):
                # Not while Qt is still showing it.
                QtCore.QTimer.singleShot(
                    0, partial(frame_torn_off_menu, child))
        return False


class MenuBar(QtWidgets.QMenuBar):
    """Menu bar for nxt main window"""

    def __init__(self, parent=None):
        super(MenuBar, self).__init__(parent=parent)
        self.main_window = parent
        self.app_actions = parent.app_actions  # type: actions.AppActions
        self.exec_actions = parent.execute_actions  # type: actions.ExecuteActions
        self.node_actions = parent.node_actions  # type: actions.NodeActions
        self.ce_actions = parent.code_editor_actions  # type: actions.CodeEditorActions
        self.display_actions = parent.display_actions  # type: actions.DisplayActions
        self.view_actions = parent.view_actions  # type: actions.StageViewActions
        self.layer_actions = parent.layer_actions  # type: actions.LayerActions
        # File Menu
        self.file_menu = self.addMenu("File")
        self.file_menu.setTearOffEnabled(True)
        # ACTIONS
        # Something of note:
        # Menu actions with multi key shortcuts are (in general) act like
        # application level shortcuts on OSX. Single key shortcuts however
        # do not work in the same way. There is a workaround for this if Qt
        # never fixes how menus are made and we get complaints from osx users.
        # https://thebreakfastpost.com/2014/06/03/single-key-menu-shortcuts-with-qt5-on-osx/
        # New tab
        self.file_menu.addAction(self.main_window.app_actions.new_graph_action)
        # Open file
        self.file_menu.addAction(self.main_window.app_actions.open_file_action)

        # Recent files
        self.load_recent_menu = RecentFilesMenu(
            action_target=self.main_window.load_file, parent=self.file_menu
        )
        self.file_menu.addMenu(self.load_recent_menu)
        self.file_menu.addAction(self.layer_actions.save_layer_action)
        self.file_menu.addAction(self.layer_actions.save_layer_as_action)
        # Beside saving, because it is the other direction of the same
        # thing: what is on disk and what is in memory, and which wins.
        self.file_menu.addAction(self.layer_actions.reload_source_action)
        self.file_menu.addAction(
            self.layer_actions.show_in_file_browser_action)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.layer_actions.save_all_layers_action)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.layer_actions.new_layer_above_action)
        self.file_menu.addAction(self.layer_actions.new_layer_below_action)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.layer_actions.ref_layer_above_action)
        self.file_menu.addAction(self.layer_actions.ref_layer_below_action)
        self.file_menu.addSeparator()
        self.builtins_menu = QtWidgets.QMenu("Reference Builtin Graph",
                                             self.file_menu)
        self.builtins_menu.aboutToShow.connect(
            partial(
                populate_builtins_menu,
                qmenu=self.builtins_menu,
                main_window=self.main_window,
            )
        )
        self.file_menu.addMenu(self.builtins_menu)
        # Close app
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.main_window.app_actions.close_tab_action)
        self.file_menu.addAction(self.main_window.app_actions.close_action)

        # Edit Menu
        self.edit_menu = self.addMenu("Edit")
        self.edit_menu.setTearOffEnabled(True)

        self.edit_menu.addAction(self.main_window.app_actions.undo_action)
        self.edit_menu.addAction(self.main_window.app_actions.redo_action)
        self.edit_menu.addSeparator()
        self.edit_menu.addAction(self.node_actions.copy_node_action)
        self.edit_menu.addAction(self.node_actions.cut_node_action)
        self.edit_menu.addAction(self.node_actions.paste_node_action)
        self.edit_menu.addAction(self.node_actions.delete_node_action)
        self.edit_menu.addSeparator()
        self.edit_menu.addAction(self.node_actions.select_all_action)
        # Every setting, in one window.
        self.edit_menu.addSeparator()
        self.edit_menu.addAction(self.app_actions.preferences_action)

        # view menu
        self.view_menu = self.addMenu("View")
        self.view_menu.setTearOffEnabled(True)
        self.view_menu.addAction(self.view_actions.frame_selection_action)
        self.view_menu.addAction(self.view_actions.frame_all_action)
        self.view_menu.addAction(self.view_actions.frame_on_open_action)
        self.view_menu.addAction(self.view_actions.isolate_action)
        self.bookmarks_menu = self.view_actions.bookmarks_menu(self.view_menu)
        self.view_menu.addMenu(self.bookmarks_menu)
        self.view_menu.addSeparator()
        self.view_menu.addAction(self.display_actions.raw_action)
        self.view_menu.addAction(self.display_actions.resolve_action)
        self.view_menu.addAction(self.display_actions.cached_action)
        self.view_menu.addAction(self.display_actions.meta_data_mode_action)
        self.view_menu.addSeparator()
        self.view_menu.addMenu(self.view_actions.lines_menu(self.view_menu))
        self.view_menu.addAction(self.view_actions.curved_action)
        self.view_menu.addAction(self.view_actions.grid_action)
        self.view_menu.addAction(self.view_actions.mini_map_action)
        self.view_menu.addAction(self.view_actions.animation_action)
        self.view_menu.addSeparator()
        self.reset_layout_action = self.view_menu.addAction('Reset Layout')
        self.reset_layout_action.triggered.connect(
            self.main_window.reset_layout)
        self.view_opt_menu = self.view_menu.addMenu("Options")
        self.view_opt_menu.setTearOffEnabled(True)
        self.view_opt_menu.addAction(self.view_actions.tooltip_action)
        self.view_opt_menu.addAction(
            self.view_actions.neutral_property_text_action)
        self.view_opt_menu.addAction(
            self.view_actions.stacked_layer_chips_action)
        self.view_opt_menu.addAction(
            self.view_actions.values_by_type_action)
        self.view_opt_menu.addAction(self.layer_actions.lay_manger_table_action)
        self.view_opt_menu.addAction(self.ce_actions.overlay_message_action)
        self.view_opt_menu.addAction(self.ce_actions.show_data_state_action)
        self.view_opt_menu.addAction(self.app_actions.increase_font_size_action)
        self.view_opt_menu.addAction(self.app_actions.decrease_font_size_action)
        self.view_opt_menu.addAction(self.app_actions.reset_font_size_action)
        self.app_actions.increase_font_size_action.triggered.connect(
            self.main_window.increase_font_size
        )
        self.app_actions.decrease_font_size_action.triggered.connect(
            self.main_window.decrease_font_size
        )
        self.app_actions.reset_font_size_action.triggered.connect(
            self.main_window.reset_font_size
        )

        # graph menu
        self.graph_menu = self.addMenu("Graph")
        self.graph_menu.setTearOffEnabled(True)
        self.graph_menu.addAction(self.node_actions.add_node_action)
        self.graph_menu.addAction(
            self.main_window.alignment_actions.layout_action)

        # execute menu
        self.execute_menu = self.addMenu("Execute")
        self.execute_menu.setTearOffEnabled(True)
        self.execute_menu.addAction(self.exec_actions.execute_from_action)
        self.execute_menu.addAction(self.exec_actions.execute_selected_action)
        self.execute_menu.addAction(self.exec_actions.execute_hierarchy_action)
        self.execute_menu.addAction(self.exec_actions.execute_graph_action)
        self.execute_menu.addSeparator()
        self.execute_menu.addAction(self.exec_actions.step_build_action)
        self.execute_menu.addAction(self.exec_actions.step_into_action)
        self.execute_menu.addAction(self.exec_actions.step_out_action)
        self.execute_menu.addSeparator()
        self.execute_menu.addAction(self.exec_actions.ignore_breaks_action)
        self.execute_menu.addAction(self.exec_actions.clear_breaks_action)
        self.execute_menu.addAction(self.exec_actions.clear_skips_action)
        self.execute_menu.addSeparator()
        self.execute_menu.addAction(
            self.exec_actions.save_build_state_action)
        self.execute_menu.addAction(
            self.exec_actions.load_build_state_action)
        self.execute_menu.addSeparator()
        self.execute_menu.addAction(self.exec_actions.clear_cache_action)
        self.execute_menu.addAction(self.exec_actions.wt_recomp_action)
        self.execute_menu.addSeparator()
        self.execute_menu.addAction(self.exec_actions.batch_build_action)
        # Populate action data for window actions
        self.app_actions.layer_manager_action.setData(parent.layer_manager)
        self.app_actions.property_editor_action.setData(parent.property_editor)
        self.app_actions.code_editor_action.setData(parent.code_editor)
        self.app_actions.history_view_action.setData(parent.history_view)
        self.app_actions.build_view_action.setData(parent.build_view)
        self.app_actions.output_log_action.setData(parent.output_log)
        self.app_actions.stage_view_action.setData(
            parent.open_files_tab_widget)
        self.app_actions.outliner_action.setData(parent.outliner)
        self.app_actions.instance_view_action.setData(parent.instance_view)
        self.app_actions.variables_view_action.setData(parent.variables_view)
        self.app_actions.workflow_tools_action.setData(parent.workflow_tools)
        self.app_actions.ai_assistant_action.setData(parent.ai_assistant)

        # window menu
        self.window_menu = self.addMenu("Window")
        self.window_menu.aboutToShow.connect(self.populate_window_menu)
        self.window_menu.triggered.connect(self.window_action_triggered)
        self.window_menu_actions = [
            self.app_actions.stage_view_action,
            self.app_actions.outliner_action,
            self.app_actions.instance_view_action,
            self.app_actions.variables_view_action,
            self.app_actions.layer_manager_action,
            self.app_actions.property_editor_action,
            self.app_actions.code_editor_action,
            self.app_actions.history_view_action,
            self.app_actions.build_view_action,
            self.app_actions.output_log_action,
            self.app_actions.workflow_tools_action,
            self.app_actions.ai_assistant_action,
        ]
        # Windows that are not panels: shown, not toggled.
        self.window_tool_actions = [
            self.app_actions.color_range_action,
            self.app_actions.hotkey_editor_action,
        ]
        self.populate_window_menu()
        # Remote Menu
        self.remote_menu = self.addMenu("Remote")
        remote_context_action = self.remote_menu.addAction("Create Remote " "Context")
        remote_context_func = self.main_window.create_remote_context
        remote_context_action.triggered.connect(remote_context_func)
        if not is_standalone():
            remote_context_action.setEnabled(False)
        self.remote_menu.addSeparator()
        self.remote_menu.addAction(self.exec_actions.enable_cmd_port_action)
        self.remote_menu.addSeparator()
        self.remote_menu.addAction(self.exec_actions.startup_rpc_action)
        self.remote_menu.addAction(self.exec_actions.shutdown_rpc_action)
        # Help Menu
        self.help_menu = self.addMenu("Help")
        self.help_menu.setTearOffEnabled(True)
        logs_dir_action = self.help_menu.addAction("Open Logs Dir")
        logs_dir_action.triggered.connect(self.open_logs_dir)
        prefs_dir_action = self.help_menu.addAction("Open Prefs Dir")
        prefs_dir_action.triggered.connect(self.open_prefs_dir)
        config_dir_action = self.help_menu.addAction("Open Plugins Dir")
        config_dir_action.triggered.connect(self.open_plugins_dir)
        self.help_menu.addSeparator()
        self.help_menu.addAction(self.main_window.app_actions.docs_action)
        github_action = self.help_menu.addAction("GitHub")
        url = "https://github.com/nxt-dev/nxt_editor"
        github_action.triggered.connect(partial(webbrowser.open_new, url))
        self.help_menu.addSeparator()
        # Secret Menu
        self.secret_menu = self.help_menu.addMenu("Developer Options")
        self.secret_menu.setTearOffEnabled(True)
        test_log_action = self.secret_menu.addAction("test logging")
        test_log_action.triggered.connect(self.__test_all_logging)
        print_action = self.secret_menu.addAction("test print")
        print_action.triggered.connect(self.__test_print)
        critical_action = self.secret_menu.addAction("test remove layer")
        critical_action.triggered.connect(self.__test_rm_layer)
        uncaught_exception = self.secret_menu.addAction("uncaught exception")
        uncaught_exception.triggered.connect(self.__force_uncaught_exception)
        compile_selection = self.secret_menu.addAction("compile selection")
        compile_selection.triggered.connect(self.__compile_node_code)
        save_cache = self.secret_menu.addAction("save cached")
        save_cache.triggered.connect(self.__save_cache_layer)
        load_cache = self.secret_menu.addAction("load cached")
        load_cache.triggered.connect(self.__load_cache_layer)
        rpc_ping = self.secret_menu.addAction("rpc ping")
        rpc_ping.triggered.connect(self.__rpc_ping)
        force_kill_rpc = self.secret_menu.addAction("force kill rpc")
        force_kill_rpc.triggered.connect(self.__force_kill_rpc)
        # Debugger function
        test_graph_action = self.secret_menu.addAction("Debugger")
        test_graph_action.triggered.connect(self.__debug)
        # Force redraw
        force_redraw_action = self.secret_menu.addAction("Force Redraw")
        force_redraw_action.triggered.connect(self.__force_redraw)
        # Force rebuild stage
        force_build_stage_action = self.secret_menu.addAction("Force Update")
        force_build_stage_action.triggered.connect(self.__force_build_stage)
        self.help_menu.addSeparator()
        about_action = self.help_menu.addAction("About")
        about_action.triggered.connect(self.about_message)

    def eventFilter(self, widget, event):
        if event.type() == QtCore.QEvent.Type.ShortcutOverride:
            return True
        return False

    def populate_window_menu(self):
        self.window_menu.clear()
        for action in self.window_menu_actions:
            if (action is self.app_actions.ai_assistant_action and
                    not ai_providers.is_enabled()):
                continue
            widget = action.data()
            action.setChecked(widget.isVisible())
            self.window_menu.addAction(action)
        self.window_menu.addSeparator()
        for action in self.window_tool_actions:
            self.window_menu.addAction(action)
        self.window_menu.addSeparator()
        current = self.main_window.get_current_view()
        for file_dict in self.main_window.open_files.values():
            widget = file_dict["view"]
            name = file_dict["model"].top_layer.get_alias()
            if widget is current:
                # The graph being viewed stands out, without a check box.
                name = u'▸ ' + name
            new_action = self.window_menu.addAction(name)
            new_action.setData(widget)
            if widget is current:
                font = new_action.font()
                font.setBold(True)
                new_action.setFont(font)

    def window_action_triggered(self, action=None):
        if not action:
            # Sometimes Qt sends us this signal with no action.
            return
        if action is self.app_actions.stage_view_action:
            self.main_window.set_stage_view_visible(action.isChecked())
            return
        if action in self.window_tool_actions:
            # They open their window when triggered.
            return
        widget = action.data()
        tab_index = self.main_window.open_files_tab_widget.indexOf(widget)
        if tab_index != -1:
            self.main_window.open_files_tab_widget.setCurrentIndex(tab_index)
            return
        if action.isChecked():
            widget.show()
            widget.raise_()
        else:
            widget.close()

    @staticmethod
    def open_prefs_dir():
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(user_dir.PREF_DIR))

    @staticmethod
    def open_plugins_dir():
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(USER_PLUGIN_DIR))

    @staticmethod
    def open_logs_dir():
        try:
            log_dir = nxt_log.LOG_DIR
        except AttributeError:
            # Guess the log dir if nxt core is old.
            log_dir = os.path.join(tempfile.gettempdir(), "nxt_logs")
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(log_dir))

    def about_message(self):
        text = (
            "nxt {} \n"
            "graph v{}\n"
            "api v{}\n"
            "editor v{}\n"
            "Copyright (c) 2015-2020 "
            "The nxt Authors"
        ).format(
            self.main_window.host_app,
            GRAPH_VERSION.VERSION_STR,
            API_VERSION.VERSION_STR,
            EDITOR_VERSION.VERSION_STR,
        )
        message_box = QtWidgets.QMessageBox()
        message_box.setWindowTitle(
            "About nxt " "({})".format(EDITOR_VERSION.VERSION_STR)
        )
        message_box.setText(text)
        message_box.setStandardButtons(message_box.StandardButton.Close)
        message_box.setIcon(message_box.Icon.Information)
        message_box.exec_()

    def __test_print(self):
        """prints a simple message for output log debug"""
        print("Test print please ignore")

    def __test_all_logging(self):
        done = []
        for level_num in logging._levelNames:
            if not isinstance(level_num, int):
                level_num = logging.getLevelName(level_num)
            if level_num in done:
                continue
            done += [level_num]
            logger.log(
                level_num,
                "Testing logger level " "{}".format(logging.getLevelName(level_num)),
            )

    def __test_rm_layer(self):
        nxt_object = self.parent().nxt
        stage_key = nxt_object._loaded_files.keys()[0]
        stage = nxt_object._loaded_files[stage_key]
        stage.remove_sublayer(1)
        model = self.parent().model
        model.update_comp_layer()

    def __force_build_stage(self):
        self.main_window.model.update_comp_layer(rebuild=True)

    def __force_redraw(self):
        view = self.parent().view
        view.update_view()

    def __force_uncaught_exception(self):
        print(foo)

    def __compile_node_code(self):
        """Test the compile of a node's compute and if it works in the console
        :return:
        """
        path = self.main_window.model.selection[0]
        comp_layer = self.main_window.model.comp_layer
        rt_layer = self.main_window.model.stage.setup_runtime_layer(comp_layer)
        rt_node = rt_layer.lookup(path)
        from runtime import GraphError, Console
        import nxt.stage as _stage

        g = {
            "__stage__": self.main_window.model.stage,
            "STAGE": rt_layer,
            "w": _stage.w,
        }
        func = self.main_window.model.stage.get_node_code(rt_node, rt_layer)
        console = Console(g, node_path=path)
        g["func"] = func
        g["self"] = rt_node
        try:
            console.runcode(func)
        except GraphError:
            pass

    def __debug(self):
        model = self.main_window.model
        stage = model.stage
        target_layer = model.target_layer
        comp_layer = model.comp_layer
        nxt_object = self.parent().nxt
        stages = []
        layers = []
        for k in nxt_object._loaded_files.keys():
            stages.append(nxt_object._loaded_files[k])
        for stage in stages:
            stage.debug = True
            for l in stage._sub_layers:
                layers.append(l)
        return

    def __load_cache_layer(self):
        filt = "nxt files (*.nxt)"
        file_path = QtWidgets.QFileDialog.getOpenFileName(filter=filt)[0]
        if not file_path:
            return
        layer_data = nxt_io.load_file_data(file_path)
        model = self.main_window.model
        cache_layer = nxt_layer.CacheLayer.load_from_layer_data(layer_data)
        if not model.current_rt_layer:
            model.current_rt_layer = nxt_layer.CompLayer()
        model.current_rt_layer.cache_layer = cache_layer

    def __save_cache_layer(self):
        curr_rt = self.main_window.model.current_rt_layer
        if not curr_rt:
            logger.info("No cache data to save")
            return
        filt = "nxt files (*.nxt)"
        file_path = QtWidgets.QFileDialog.getSaveFileName(filter=filt)[0]
        if not file_path:
            return
        curr_rt.cache_layer.save(file_path)

    def __rpc_ping(self):
        proxy = NxtClient()
        proxy.is_alive()

    def __force_kill_rpc(self):
        proxy = NxtClient()
        proxy.kill()


class NewGraphButton(QtWidgets.QToolButton):
    """The plus after the open graphs' tabs, which makes a new graph.

    It paints itself from the theme rather than taking a style, so it is
    the same in every host, and it stays clear of the tab widget's
    stylesheet, which the layer color replaces whole.
    """
    SIZE = 22
    GLYPH = 10
    STROKE = 1.5
    RADIUS = 4

    def __init__(self, action, parent=None):
        super(NewGraphButton, self).__init__(parent=parent)
        self.action = action
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setAccessibleName('New Graph')
        self.setAttribute(QtCore.Qt.WA_Hover)
        self.setEnabled(action.isEnabled())
        action.changed.connect(self.follow_action)

    def follow_action(self):
        self.setEnabled(self.action.isEnabled())

    def tooltip_text(self):
        """The tooltip, with the shortcut the action has right now."""
        keys = self.action.shortcut().toString(
            QtGui.QKeySequence.NativeText)
        return 'New Graph ({})'.format(keys) if keys else 'New Graph'

    def event(self, event):
        if event.type() == QtCore.QEvent.ToolTip:
            # Read as it is about to show, so a rebound key is right.
            self.setToolTip(self.tooltip_text())
        return super(NewGraphButton, self).event(event)

    def mousePressEvent(self, event):
        # Only the left button makes a graph. The others are taken here so
        # they do nothing, rather than reaching the tabs behind.
        if event.button() != QtCore.Qt.LeftButton:
            event.accept()
            return
        super(NewGraphButton, self).mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() != QtCore.Qt.LeftButton:
            event.accept()
            return
        super(NewGraphButton, self).mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        # Not a double click on the bar behind it.
        event.accept()
        if event.button() == QtCore.Qt.LeftButton:
            super(NewGraphButton, self).mouseDoubleClickEvent(event)

    def enterEvent(self, event):
        super(NewGraphButton, self).enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super(NewGraphButton, self).leaveEvent(event)
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        down = self.isDown()
        hovered = self.isEnabled() and self.underMouse()
        if down or hovered:
            painter.setPen(QtGui.QPen(theme.color(theme.BORDER), 1))
            painter.setBrush(theme.color(theme.PRESSED if down
                                         else theme.HOVER))
            painter.drawRoundedRect(
                QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
                self.RADIUS, self.RADIUS)
        if not self.isEnabled():
            ink = theme.TEXT_FAINT
        elif down or hovered:
            ink = theme.TEXT
        else:
            ink = theme.TEXT_DIM
        pen = QtGui.QPen(theme.color(ink), self.STROKE)
        pen.setCapStyle(QtCore.Qt.RoundCap)
        painter.setPen(pen)
        center = QtCore.QRectF(self.rect()).center()
        half = self.GLYPH / 2.0
        painter.drawLine(QtCore.QPointF(center.x() - half, center.y()),
                         QtCore.QPointF(center.x() + half, center.y()))
        painter.drawLine(QtCore.QPointF(center.x(), center.y() - half),
                         QtCore.QPointF(center.x(), center.y() + half))
        painter.end()


class LinkLabel(QtWidgets.QWidget):
    """Text that runs an action when clicked, with the action's shortcut
    after it. It paints itself from the theme, so a host's link color never
    shows.
    """
    GAP = 8

    def __init__(self, text, action, parent=None):
        super(LinkLabel, self).__init__(parent=parent)
        self.text = text
        self.action = action
        self.setAttribute(QtCore.Qt.WA_Hover)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setAccessibleName(text)
        self.setSizePolicy(QtWidgets.QSizePolicy.Fixed,
                           QtWidgets.QSizePolicy.Fixed)
        self.text_font = theme.font(theme.TEXT_PX)

    def shortcut_text(self):
        """The action's shortcut as it is now, or an empty string."""
        return self.action.shortcut().toString(QtGui.QKeySequence.NativeText)

    def sizeHint(self):
        metrics = QtGui.QFontMetrics(self.text_font)
        width = metrics.horizontalAdvance(self.text)
        keys = self.shortcut_text()
        if keys:
            width += self.GAP + metrics.horizontalAdvance(keys)
        return QtCore.QSize(width + 2, metrics.height() + 6)

    def showEvent(self, event):
        # The shortcut may have been rebound since this last showed.
        self.updateGeometry()
        super(LinkLabel, self).showEvent(event)

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def mouseReleaseEvent(self, event):
        if (event.button() == QtCore.Qt.LeftButton and
                self.rect().contains(event.pos())):
            self.action.trigger()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        hovered = self.underMouse()
        font = QtGui.QFont(self.text_font)
        font.setUnderline(hovered)
        painter.setFont(font)
        painter.setPen(theme.color(theme.TEXT if hovered else theme.TEXT_DIM))
        align = QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter
        painter.drawText(self.rect(), align, self.text)
        keys = self.shortcut_text()
        if keys:
            metrics = QtGui.QFontMetrics(self.text_font)
            left = metrics.horizontalAdvance(self.text) + self.GAP
            painter.setFont(self.text_font)
            painter.setPen(theme.color(theme.TEXT_FAINT))
            painter.drawText(self.rect().adjusted(left, 0, 0, 0), align, keys)
        painter.end()


class EmptyGraphsHint(QtWidgets.QWidget):
    """What shows where the graph goes when no graph is open."""

    def __init__(self, app_actions, parent=None):
        super(EmptyGraphsHint, self).__init__(parent=parent)
        self.new_link = LinkLabel('New Graph', app_actions.new_graph_action,
                                  parent=self)
        self.open_link = LinkLabel('Open...', app_actions.open_file_action,
                                   parent=self)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(2)
        layout.addStretch()
        layout.addWidget(self.new_link, 0, QtCore.Qt.AlignHCenter)
        layout.addWidget(self.open_link, 0, QtCore.Qt.AlignHCenter)
        layout.addStretch()


class ButtonCorner(QtWidgets.QWidget):
    """Empty room at the end of a tab bar, kept for a button laid over it.
    Clicks go through to the tab widget behind."""

    def __init__(self, width, parent=None):
        super(ButtonCorner, self).__init__(parent=parent)
        self.room = width
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)

    def sizeHint(self):
        return QtCore.QSize(self.room, 1)


class OpenFilesTabBar(QtWidgets.QTabBar):
    """The open graphs' tabs. They say when their layout changes, and keep
    their height with no tabs, so the new graph button has a bar to sit in.
    """
    layout_changed = QtCore.Signal()
    empty_double_clicked = QtCore.Signal()

    def __init__(self, parent=None):
        super(OpenFilesTabBar, self).__init__(parent=parent)
        self._tab_height = 0

    def sizeHint(self):
        hint = super(OpenFilesTabBar, self).sizeHint()
        if self.count():
            self._tab_height = hint.height()
            return hint
        return QtCore.QSize(0, self.empty_height())

    def minimumSizeHint(self):
        if self.count():
            return super(OpenFilesTabBar, self).minimumSizeHint()
        return QtCore.QSize(0, self.empty_height())

    def empty_height(self):
        """The height of the bar while it had tabs, or of one tab."""
        if not self._tab_height:
            option = QtWidgets.QStyleOptionTab()
            option.initFrom(self)
            option.shape = self.shape()
            option.text = 'untitled'
            metrics = self.fontMetrics()
            contents = QtCore.QSize(metrics.horizontalAdvance(option.text),
                                    metrics.height())
            size = self.style().sizeFromContents(
                QtWidgets.QStyle.CT_TabBarTab, option, contents, self)
            return size.height()
        return self._tab_height

    def tabLayoutChange(self):
        super(OpenFilesTabBar, self).tabLayoutChange()
        self.layout_changed.emit()

    def resizeEvent(self, event):
        super(OpenFilesTabBar, self).resizeEvent(event)
        self.layout_changed.emit()

    def moveEvent(self, event):
        super(OpenFilesTabBar, self).moveEvent(event)
        self.layout_changed.emit()

    def mouseDoubleClickEvent(self, event):
        if (event.button() == QtCore.Qt.LeftButton and
                self.tabAt(event.pos()) == -1):
            self.empty_double_clicked.emit()
            return
        super(OpenFilesTabBar, self).mouseDoubleClickEvent(event)


class OpenFilesTabWidget(QtWidgets.QTabWidget):
    #: Between the last tab and the new graph button, and past the button.
    BUTTON_GAP = 4

    def __init__(self, parent=None):
        super(OpenFilesTabWidget, self).__init__(parent=parent)
        self.main_window = parent
        bar = OpenFilesTabBar(self)
        self.setTabBar(bar)
        self.setTabsClosable(True)
        self.setMovable(True)
        # Arrows in every style, so tabs that do not fit scroll the same
        # way everywhere.
        bar.setUsesScrollButtons(True)
        self.tabCloseRequested.connect(self.close_tab)
        app_actions = self.main_window.app_actions
        self.new_graph_button = NewGraphButton(app_actions.new_graph_action,
                                               parent=self)
        self.new_graph_button.clicked.connect(self.new_graph)
        # Holds the bar's far end for the button when it and the tabs do
        # not fit, which puts the scroll arrows to its left.
        self.button_corner = ButtonCorner(
            NewGraphButton.SIZE + 2 * self.BUTTON_GAP, parent=self)
        self.button_corner.hide()
        self.empty_hint = EmptyGraphsHint(app_actions, parent=self)
        self._placing = False
        bar.layout_changed.connect(self.place_new_graph_button)
        bar.tabMoved.connect(self.place_new_graph_button)
        bar.empty_double_clicked.connect(self.new_graph)
        self.place_new_graph_button()

    def new_graph(self):
        """Make a new graph as File > New Graph does, and give its view the
        keyboard."""
        action = self.main_window.app_actions.new_graph_action
        if not action.isEnabled():
            return
        action.trigger()
        view = self.currentWidget()
        if view is not None:
            view.setFocus()

    def overflowing(self):
        """Whether the button is pinned to the end of the bar."""
        corner = self.cornerWidget(QtCore.Qt.TopRightCorner)
        return corner is self.button_corner

    def place_new_graph_button(self):
        """Put the new graph button after the last tab, or at the end of
        the bar when they do not both fit."""
        if self._placing:
            return
        self._placing = True
        try:
            self._place_new_graph_button()
        finally:
            self._placing = False

    def _place_new_graph_button(self):
        bar = self.tabBar()
        size = NewGraphButton.SIZE
        gap = self.BUTTON_GAP
        count = bar.count()
        tabs_width = bar.sizeHint().width() if count else 0
        fits = bar.x() + tabs_width + gap + size + gap <= self.width()
        if fits == self.overflowing():
            self.setCornerWidget(None if fits else self.button_corner,
                                 QtCore.Qt.TopRightCorner)
            self.button_corner.setVisible(not fits)
        # A tab that is not current is drawn lower, which puts the middle of
        # its text a pixel below the middle of the bar.
        y = bar.y() + bar.height() // 2 + 1 - size // 2
        if not fits:
            x = self.width() - gap - size
        elif count:
            x = bar.x() + bar.tabRect(count - 1).right() + 1 + gap
        else:
            x = bar.x() + gap
        self.new_graph_button.move(x, y)
        self.new_graph_button.raise_()
        self.empty_hint.setVisible(not count)
        if not count:
            top = bar.geometry().bottom() + 1
            self.empty_hint.setGeometry(0, top, self.width(),
                                        max(0, self.height() - top))
            self.empty_hint.raise_()

    def tabInserted(self, index):
        super(OpenFilesTabWidget, self).tabInserted(index)
        self.place_new_graph_button()

    def tabRemoved(self, index):
        super(OpenFilesTabWidget, self).tabRemoved(index)
        self.place_new_graph_button()

    def resizeEvent(self, event):
        super(OpenFilesTabWidget, self).resizeEvent(event)
        self.place_new_graph_button()

    def showEvent(self, event):
        super(OpenFilesTabWidget, self).showEvent(event)
        self.place_new_graph_button()

    def mouseDoubleClickEvent(self, event):
        # The bar is only as wide as its tabs. The space after them, still
        # in the bar's band, is this widget's.
        bar = self.tabBar().geometry()
        pos = event.pos()
        if (event.button() == QtCore.Qt.LeftButton and
                pos.y() <= bar.bottom() and pos.x() >= bar.left()):
            self.new_graph()
            return
        super(OpenFilesTabWidget, self).mouseDoubleClickEvent(event)

    def close_tab(self, index):
        model = self.widget(index).model
        safe_to_close = self.main_window.validate_layers_saved(model=model)
        if not safe_to_close:
            self.main_window.set_waiting_cursor(False)
            return
        self.main_window.set_waiting_cursor(True)
        self.widget(index).clear()
        uid = self.widget(index).model.uid
        self.parent().nxt.unload_file(uid)
        tab_data = self.parent().open_files.pop(uid)
        model = tab_data["model"]
        view = tab_data["view"]
        view.deleteLater()
        model.deleteLater()
        self.removeTab(index)
        self.main_window.tab_changed.emit()
        real_path = model.top_layer.real_path
        if not real_path:
            self.main_window.set_waiting_cursor(False)
            return
        pref_key = user_dir.EDITOR_CACHE.LAST_CLOSED
        last_sessions = user_dir.editor_cache.get(pref_key, [])
        last_sessions += [[str(real_path)]]
        user_dir.editor_cache[pref_key] = last_sessions
        self.main_window.set_waiting_cursor(False)


class RecentFilesMenu(QtWidgets.QMenu):
    def __init__(self, action_target=None, parent=None):
        # A menu with no parent is not styled by the editor's style
        # sheet, and in a host looks like the host's menus instead.
        super(RecentFilesMenu, self).__init__("Open Recent", parent)
        self.aboutToShow.connect(self.refresh_list)
        self.action_target = action_target
        self.triggered.connect(self.recent_selected)

    def refresh_list(self):
        self.clear()
        recents = user_dir.editor_cache.get(user_dir.USER_PREF.RECENT_FILES, [])
        if not recents:
            action = self.addAction("No recents found")
            action.setEnabled(False)
        for file_path in recents:
            self.addAction(str(file_path))

    def recent_selected(self, action):
        self.action_target(action.text())


class StatusBarHandler(logging.Handler):
    def __init__(self, output_log=None):
        logging.Handler.__init__(self, level=logging.DEBUG)
        self.output_template = '{level} | {module}: "{message}"'
        self.output_log = output_log
        self.signaller = LoggingSignaler()
        self.signaller.signal.connect(self.update)

    def emit(self, record):
        return
        self.signaller.signal.emit(record)

    def update(self, record):
        out_message = self.output_template.format(
            level=record.levelname, module=record.module, message=record.getMessage()
        )
        if self.output_log:
            self.output_log.showMessage(out_message)


class StartRPCThread(QtCore.QThread):
    def __init__(self, main_window):
        super(StartRPCThread, self).__init__()
        self.main_window = main_window

    def run(self):
        if self.main_window.model:
            self.main_window.model.processing.emit(True)
        # We setup the log file here so we're tailing it _before_ we start
        # the server up.
        rpc_log = nxt_io.generate_temp_file(suffix=".nxtlog")
        # Setup rpc server log tail
        self.main_window.safe_stop_rpc_tailing()
        self.main_window.rpc_log_tail = FileTailingThread(rpc_log)
        self.main_window.handle_rpc_tailing_signals(True)
        self.main_window.rpc_log_tail.start()
        sh = QtLogStreamHandler.get_handler(self.main_window.new_log_signal)
        try:
            self.main_window.nxt._start_rpc_server(
                custom_stdout=True,
                rpc_log_filepath=rpc_log,
                socket_log=True,
                stream_handler=sh,
            )
        except OSError:
            logger.warning(
                "Failed to start/connect to rpc server. Please try "
                "starting the rpc server via the UI"
            )
            if self.main_window.model:
                self.main_window.model.processing.emit(False)
            return
        remote_rpc_log_file_path = None
        if not self.main_window.nxt.rpc_server:
            proxy = NxtClient()
            try:
                remote_rpc_log_file_path = proxy.get_log_location()
            except:
                logger.warning("Failed to tail remote rpc server log!")
        if remote_rpc_log_file_path:
            self.main_window.rpc_log_tail.watch_path = remote_rpc_log_file_path
            # Picks up from the end, in bytes, as the tail counts them.
            self.main_window.rpc_log_tail.last_read_pos = os.path.getsize(
                remote_rpc_log_file_path)
        if self.main_window.model:
            self.main_window.model.processing.emit(False)


def populate_builtins_menu(qmenu, main_window, layer=None):
    """Populates a QMenu object with actions for referencing each builtin layer.
    :param qmenu: QMenu object to be filled with actions
    :param main_window: nxt MainWindow
    :param layer: Optional layer to reference builtin layer under, if none is
    supplied the target layer is used.
    :return: QMenu
    """
    qmenu.clear()
    stage_model = main_window.model
    if not stage_model:
        enable = False
        idx = -1
    else:
        enable = True
        layer = layer or stage_model.target_layer
        idx = layer.layer_idx() + 1

    for file_name in os.listdir(nxt_io.BUILTIN_GRAPHS_DIR):
        if not file_name.endswith(".nxt"):
            continue
        new_action = qmenu.addAction(file_name)
        path = "${var}/{file_name}".format(
            var=nxt_io.BUILTIN_GRAPHS_ENV_VAR, file_name=file_name
        )
        if enable:
            new_action.triggered.connect(
                partial(stage_model.reference_layer, path, idx)
            )
        new_action.setEnabled(enable)
    return qmenu


def nxt_execpthook(typ, value, tb):
    # have to make sure tb is not None, because it will cause an infinite loop if it is
    if not tb:
        return og_excepthook(typ, value, tb)
    # Ctrl+C asks to stop, it is not an error to report.
    if issubclass(typ, KeyboardInterrupt):
        return og_excepthook(typ, value, tb)
    # have to make sure the exception is actually from nxt
    if "nxt" not in tb.tb_frame.f_code.co_filename:
        return og_excepthook(typ, value, tb)
    # The dialog is modal, so it needs someone to answer it. With no editor
    # on screen -- a host running graphs in batch, or after the editor has
    # closed, since this hook outlives it -- it would wait forever, and the
    # process with it.
    if not _editor_on_screen():
        return og_excepthook(typ, value, tb)
    logger.error("NXT encountered an Uncaught exception!")
    traceback.print_tb(tb)
    message = (
        "Please copy the error details and send to an nxt "
        "developer.\n"
        "Save your work immediately."
    )
    # TODO: Get the last few lines from the session log and put them here
    details = "".join(traceback.format_exception(typ, value, tb))
    logger.exception(details)
    stylesheet = nxt_editor.stylesheet()
    dialog = NxtWarningDialog("Uncaught Exception!", message, details)
    dialog.setStyleSheet(stylesheet)
    dialog.exec_()


def _editor_on_screen():
    app = QtWidgets.QApplication.instance()
    if app is None or app.platformName() in ('offscreen', 'minimal'):
        return False
    return any(isinstance(w, MainWindow) and w.isVisible()
               for w in app.topLevelWidgets())


def catch_exceptions():
    debugger_attached = "pydevd" in sys.modules
    return not debugger_attached


if sys.excepthook is not nxt_execpthook:
    og_excepthook = sys.excepthook

if catch_exceptions():
    sys.excepthook = nxt_execpthook
