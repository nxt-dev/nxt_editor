"""Execute > Batch Build: build a list of graphs one after another.

Each ticked graph is built in a new scene of the host the editor runs in,
and the scene is saved to one folder under the graph's name. It all happens
in the open session, see batch_build, so the host is busy until the batch
is over or stopped between two graphs. On its own, with no host, the
graphs are executed in turn and nothing is saved.

The list, what is ticked and the folder are kept with the preferences.
"""
# Builtin
import logging
import os
import time

# External
from Qt import QtWidgets, QtCore, QtGui

# Internal
from nxt_editor import (batch_build, theme, user_dir, vector_icons,
                        LOGGER_NAME)
from nxt_editor.dialogs import NxtConfirmDialog, push_button, tool_button

logger = logging.getLogger(LOGGER_NAME)

PREF_KEY = 'batch_builder'
GRAPH_COL, RESULT_COL = 0, 1
PATH_ROLE = QtCore.Qt.UserRole + 1
ERROR_ROLE = QtCore.Qt.UserRole + 2
SCENE_ROLE = QtCore.Qt.UserRole + 3
WAITING, RUNNING, BUILT, FAILED = 'waiting', 'running', 'built', 'failed'
GRAPH_FILTER = 'nxt graphs (*.nxt *.nxtb)'
#: A click on Stop this soon after Build is the second half of a double
#: click on Build, and is passed over.
DOUBLE_CLICK_SECONDS = 0.5


def same_file(a, b):
    return (os.path.normcase(os.path.abspath(a)) ==
            os.path.normcase(os.path.abspath(b)))


#: How a build stands, drawn as a dot before its result.
STATE_COLORS = {BUILT: lambda: QtGui.QColor(vector_icons.GREEN),
                FAILED: lambda: theme.color(theme.ERROR),
                RUNNING: lambda: theme.color(theme.ACCENT)}


class GraphDelegate(QtWidgets.QStyledItemDelegate):
    """Rows as tall as the list editor's, and a build's result as a dot in
    the color of how it went, then what happened."""
    ROW_HEIGHT = 24
    DOT_RADIUS = 3.5
    PAD = 8

    def sizeHint(self, option, index):
        size = super(GraphDelegate, self).sizeHint(option, index)
        return QtCore.QSize(size.width(), self.ROW_HEIGHT)

    def initStyleOption(self, option, index):
        super(GraphDelegate, self).initStyleOption(option, index)
        if index.column() == RESULT_COL:
            # The style draws the row's ground, the rest is drawn in paint.
            option.text = ''

    def paint(self, painter, option, index):
        super(GraphDelegate, self).paint(painter, option, index)
        if index.column() != RESULT_COL:
            return
        text = index.data(QtCore.Qt.DisplayRole) or ''
        state = index.data(QtCore.Qt.UserRole)
        rect = QtCore.QRect(option.rect)
        left = rect.left() + self.PAD
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        color = STATE_COLORS.get(state)
        if color is not None:
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(color())
            painter.drawEllipse(QtCore.QPointF(left + self.DOT_RADIUS,
                                               rect.center().y() + 0.5),
                                self.DOT_RADIUS, self.DOT_RADIUS)
        left += int(self.DOT_RADIUS * 2) + self.PAD
        # What went wrong reads in full; what went well can be quieter.
        painter.setPen(theme.color(theme.TEXT_DIM if state in (BUILT, WAITING)
                                   else theme.TEXT))
        painter.setFont(option.font)
        text_rect = QtCore.QRect(left, rect.top(),
                                 max(0, rect.right() - left - self.PAD),
                                 rect.height())
        painter.drawText(text_rect,
                         QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                         option.fontMetrics.elidedText(
                             text, QtCore.Qt.ElideRight, text_rect.width()))
        painter.restore()


class GraphList(QtWidgets.QTreeWidget):
    """The graphs to build. Dragged to reorder, and graph files or folders
    dropped on it from the file browser are added."""
    EMPTY_TEXT = ('No graphs yet.\nAdd graphs or a folder with +, or drop '
                  'graph files or folders here.')
    #: Graph files dropped on the list, and the graphs in dropped folders.
    graphs_dropped = QtCore.Signal(list)

    @staticmethod
    def dropped_graphs(event):
        paths = []
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if os.path.isdir(path):
                paths.extend(batch_build.find_graphs(path))
            elif path.lower().endswith(batch_build.GRAPH_EXTENSIONS):
                paths.append(path)
        return paths

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super(GraphList, self).dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super(GraphList, self).dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.graphs_dropped.emit(self.dropped_graphs(event))
            return
        super(GraphList, self).dropEvent(event)

    def paintEvent(self, event):
        super(GraphList, self).paintEvent(event)
        if self.topLevelItemCount():
            return
        painter = QtGui.QPainter(self.viewport())
        painter.setFont(theme.font())
        painter.setPen(theme.color(theme.TEXT_FAINT))
        painter.drawText(self.viewport().rect().adjusted(16, 16, -16, -16),
                         QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap,
                         self.EMPTY_TEXT)
        painter.end()


class InputGuard(QtCore.QObject):
    """While installed on the application, clicks, keys and the wheel only
    reach one window. Unlike making the window modal, which only takes
    hold as a window is shown, it starts and stops without hiding it."""
    BLOCKED = (QtCore.QEvent.MouseButtonPress,
               QtCore.QEvent.MouseButtonRelease,
               QtCore.QEvent.MouseButtonDblClick, QtCore.QEvent.KeyPress,
               QtCore.QEvent.KeyRelease, QtCore.QEvent.ShortcutOverride,
               QtCore.QEvent.Wheel, QtCore.QEvent.ContextMenu)

    def __init__(self, window):
        super(InputGuard, self).__init__(window)
        self.window = window

    def eventFilter(self, watched, event):
        if (event.type() in self.BLOCKED and
                isinstance(watched, QtWidgets.QWidget) and
                watched.window() is not self.window):
            return True
        return False


class BatchBuilder(QtWidgets.QDialog):
    """A list of graphs to tick, a folder for their scenes, and Build.

    :param host: the hosts.Host to build in, the one the editor runs in
        when not given.
    """

    def __init__(self, parent=None, host=batch_build.CURRENT):
        super(BatchBuilder, self).__init__(parent)
        self.host = host = batch_build.scene_host(host)
        self.running = False
        self.stopping = False
        self.started = 0.0
        # While above 0 the list is being filled or ticked as a whole,
        # and is saved once at the end.
        self.filling = 0
        self.results = []
        self.input_guard = InputGuard(self)
        self.setWindowTitle('Batch Build')
        self.setWindowFlags(self.windowFlags() &
                            ~QtCore.Qt.WindowContextHelpButtonHint)
        self.resize(620, 460)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        if host is None:
            intro = ('Runs each ticked graph in this session, top to bottom. '
                     'In Maya, Blender or Unreal each is also built in a '
                     'new scene or level and saved.')
        else:
            intro = ('Builds each ticked graph in a new {host} {scene} in '
                     "this session, saved under the graph's name. A graph "
                     'that fails does not stop the rest.'.format(
                         host=host.name, scene=host.scene_word))
        self.intro = QtWidgets.QLabel(intro, self)
        self.intro.setTextFormat(QtCore.Qt.PlainText)
        self.intro.setWordWrap(True)
        theme.style(self.intro, 'color: {TEXT_DIM};')
        layout.addWidget(self.intro)

        # The list's own buttons above it, as in the list editor.
        tools = QtWidgets.QHBoxLayout()
        tools.setSpacing(2)
        self.tick_box = QtWidgets.QCheckBox('All', self)
        self.tick_box.setToolTip('Tick or untick every graph')
        self.tick_box.setTristate(True)
        self.tick_box.clicked.connect(self.tick_all)
        tools.addWidget(self.tick_box)
        tools.addSpacing(10)
        self.add_menu = QtWidgets.QMenu(self)
        self.add_graphs_action = self.add_menu.addAction(
            'Add Graphs...', self.browse_graphs)
        self.add_folder_action = self.add_menu.addAction(
            'Add Folder...', self.browse_folder)
        self.add_open_action = self.add_menu.addAction(
            'Add Open Graphs', self.add_open_graphs)
        self.add_button = tool_button(
            self, vector_icons.svg('plus', hover=vector_icons.LIGHT),
            'Add graphs, every graph in a folder, or the graphs open in '
            'the editor. Graph files and folders can be dropped on the '
            'list too.', self.show_add_menu)
        self.remove_button = tool_button(
            self, vector_icons.svg('minus', hover=vector_icons.LIGHT),
            'Take the selected graphs off the list (Del). Their files are '
            'left alone.', self.remove_selected)
        tools.addWidget(self.add_button)
        tools.addWidget(self.remove_button)
        tools.addStretch(1)
        layout.addLayout(tools)

        self.graph_list = GraphList(self)
        self.graph_list.setObjectName('Batch Graphs')
        self.graph_list.setColumnCount(2)
        self.graph_list.setHeaderLabels(['Graph', 'Result'])
        self.graph_list.setRootIsDecorated(False)
        self.graph_list.setUniformRowHeights(True)
        self.graph_list.setItemDelegate(GraphDelegate(self.graph_list))
        self.graph_list.setSelectionMode(
            QtWidgets.QAbstractItemView.ExtendedSelection)
        self.graph_list.setDragDropMode(
            QtWidgets.QAbstractItemView.InternalMove)
        self.graph_list.setFont(theme.font())
        header = self.graph_list.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(GRAPH_COL,
                                    QtWidgets.QHeaderView.Interactive)
        self.graph_list.setColumnWidth(GRAPH_COL, 240)
        self.graph_list.itemChanged.connect(self.on_item_changed)
        # A drag to reorder takes a row out and puts it back in.
        self.graph_list.model().rowsInserted.connect(self.on_rows_changed)
        self.graph_list.itemSelectionChanged.connect(self.refresh)
        self.graph_list.graphs_dropped.connect(self.add_graphs)
        self.graph_list.itemDoubleClicked.connect(self.open_graph)
        self.graph_list.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.graph_list.customContextMenuRequested.connect(self.show_menu)
        self.graph_list.installEventFilter(self)
        layout.addWidget(self.graph_list, 1)

        output_row = QtWidgets.QHBoxLayout()
        output_row.setSpacing(6)
        scenes = (host.scene_word if host else 'scene') + 's'
        self.output_label = QtWidgets.QLabel('Save {} to'.format(scenes),
                                             self)
        output_row.addWidget(self.output_label)
        self.output_edit = QtWidgets.QLineEdit(self)
        if host is not None:
            self.output_edit.setPlaceholderText(host.default_scene_folder())
        if host is None or host.scenes_on_disk:
            where = ('The folder every {} is saved in, made if it is not '
                     'there. ~ and environment variables are expanded.'
                     ''.format(scenes[:-1]))
        else:
            where = ("The folder of the project's content every {} is "
                     'saved in, such as {}.'.format(
                         scenes[:-1], host.default_scene_folder()))
        self.output_edit.setToolTip(
            where + ' One already there under the same name is replaced.')
        self.output_edit.editingFinished.connect(self.save_prefs)
        output_row.addWidget(self.output_edit, 1)
        self.browse_button = self.button('Browse...', 'Pick the folder',
                                         self.browse_output)
        output_row.addWidget(self.browse_button)
        self.open_button = self.button(
            'Show', 'Show the folder in the file browser' if
            host is None or host.scenes_on_disk else
            'Show the folder in the Content Browser', self.open_output)
        output_row.addWidget(self.open_button)
        layout.addLayout(output_row)
        self.output_widgets = (self.output_label, self.output_edit,
                               self.browse_button, self.open_button)
        for widget in self.output_widgets:
            widget.setVisible(host is not None)
        # Unreal's folders are its content's, picked by typing them.
        self.browse_button.setVisible(host is not None and
                                      host.scenes_on_disk)

        self.progress = QtWidgets.QProgressBar(self)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        footer = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel(self)
        self.status.setTextFormat(QtCore.Qt.PlainText)
        theme.style(self.status, 'color: {TEXT_DIM};')
        footer.addWidget(self.status, 1)
        self.build_button = self.button('Build', '', self.build_or_stop)
        self.build_button.setAutoDefault(True)
        self.build_button.setDefault(True)
        footer.addWidget(self.build_button)
        self.close_button = self.button('Close', '', self.close)
        footer.addWidget(self.close_button)
        layout.addLayout(footer)

        self.load_prefs()
        self.refresh()

    def button(self, text, tip, slot):
        return push_button(self, text, tip, slot)

    # The list -------------------------------------------------------------

    def items(self):
        return [self.graph_list.topLevelItem(row)
                for row in range(self.graph_list.topLevelItemCount())]

    def graph_paths(self, ticked=False):
        """The graphs on the list, top to bottom.

        :param ticked: only the ticked ones
        :rtype: list
        """
        return [item.data(GRAPH_COL, PATH_ROLE) for item in self.items()
                if not ticked or
                item.checkState(GRAPH_COL) == QtCore.Qt.Checked]

    def item_of(self, path):
        for item in self.items():
            if same_file(item.data(GRAPH_COL, PATH_ROLE), path):
                return item
        return None

    def add_graphs(self, paths, ticked=True):
        """Add graphs to the end of the list, leaving out the ones already
        on it.

        :return: how many were added
        :rtype: int
        """
        added = 0
        for path in paths:
            path = os.path.abspath(os.path.expanduser(path)).replace(
                os.sep, '/')
            if self.item_of(path) is not None:
                continue
            item = QtWidgets.QTreeWidgetItem(
                [os.path.basename(path), ''])
            item.setData(GRAPH_COL, PATH_ROLE, path)
            item.setToolTip(GRAPH_COL, path)
            # Not a drop target itself, so a drag lands between graphs.
            item.setFlags(QtCore.Qt.ItemIsEnabled |
                          QtCore.Qt.ItemIsSelectable |
                          QtCore.Qt.ItemIsUserCheckable |
                          QtCore.Qt.ItemIsDragEnabled)
            item.setCheckState(GRAPH_COL, QtCore.Qt.Checked if ticked
                               else QtCore.Qt.Unchecked)
            self.filling += 1
            try:
                self.graph_list.addTopLevelItem(item)
            finally:
                self.filling -= 1
            self.mark(item, WAITING)
            added += 1
        if added:
            self.save_prefs()
            self.refresh()
        return added

    def remove_selected(self):
        for item in self.graph_list.selectedItems():
            self.graph_list.takeTopLevelItem(
                self.graph_list.indexOfTopLevelItem(item))
        self.save_prefs()
        self.refresh()

    def tick_all(self):
        ticked = len(self.graph_paths(ticked=True))
        state = (QtCore.Qt.Unchecked if ticked == len(self.items())
                 else QtCore.Qt.Checked)
        self.filling += 1
        try:
            for item in self.items():
                item.setCheckState(GRAPH_COL, state)
        finally:
            self.filling -= 1
        self.save_prefs()
        self.refresh()

    def on_item_changed(self, item, column):
        if column == GRAPH_COL and not self.running and not self.filling:
            self.save_prefs()
            self.refresh()

    def on_rows_changed(self, *args):
        if not self.running and not self.filling:
            self.save_prefs()

    def mark(self, item, state, text='', tip='', scene=None):
        """Show how a graph's build stands in its row, see GraphDelegate.

        :param tip: the whole of what went wrong, for a build that failed
        :param scene: where a build that went well saved its scene
        """
        if state == WAITING and not os.path.isfile(
                item.data(GRAPH_COL, PATH_ROLE)):
            text, tip, state = 'File not found', '', FAILED
        item.setData(RESULT_COL, QtCore.Qt.UserRole, state)
        item.setData(RESULT_COL, ERROR_ROLE, tip if state == FAILED else '')
        item.setData(RESULT_COL, SCENE_ROLE, scene or '')
        item.setText(RESULT_COL, text)
        item.setToolTip(RESULT_COL, tip or scene or text)

    def show_add_menu(self):
        # Below the button. A menu set on a tool button would give it a
        # frame the other small buttons do not have.
        button = self.add_button
        self.add_menu.exec_(button.mapToGlobal(
            QtCore.QPoint(0, button.height())))

    # A graph's own --------------------------------------------------------

    def eventFilter(self, watched, event):
        if (watched is self.graph_list and
                event.type() == QtCore.QEvent.KeyPress and
                event.key() in (QtCore.Qt.Key_Delete,
                                QtCore.Qt.Key_Backspace) and
                not self.running):
            self.remove_selected()
            return True
        return super(BatchBuilder, self).eventFilter(watched, event)

    def open_graph(self, item=None, column=None):
        """Open a graph in the editor, to fix one that failed."""
        item = item or self.graph_list.currentItem()
        window = self.parent()
        path = item.data(GRAPH_COL, PATH_ROLE) if item else None
        if (self.running or not path or not os.path.isfile(path) or
                not hasattr(window, 'load_file')):
            return
        window.load_file(path)

    def menu(self, item):
        """The right click menu of a graph's row.

        :rtype: QtWidgets.QMenu
        """
        menu = QtWidgets.QMenu(self)
        path = item.data(GRAPH_COL, PATH_ROLE)
        error = item.data(RESULT_COL, ERROR_ROLE)
        scene = item.data(RESULT_COL, SCENE_ROLE)
        action = menu.addAction('Open Graph', lambda: self.open_graph(item))
        action.setEnabled(os.path.isfile(path) and
                          hasattr(self.parent(), 'load_file'))
        action = menu.addAction(
            'Copy Error', lambda: QtWidgets.QApplication.clipboard().setText(
                error))
        action.setEnabled(bool(error))
        if self.host is not None:
            action = menu.addAction(
                'Show {}'.format(self.host.scene_word.capitalize()),
                self.open_output)
            action.setEnabled(bool(scene))
        menu.addSeparator()
        action = menu.addAction('Tick Only the Failed', self.tick_failed)
        action.setEnabled(bool(self.failed_items()))
        action = menu.addAction('Remove', self.remove_selected)
        action.setShortcut(QtGui.QKeySequence(QtCore.Qt.Key_Delete))
        action.setShortcutVisibleInContextMenu(True)
        return menu

    def show_menu(self, pos):
        item = self.graph_list.itemAt(pos)
        if item is None or self.running:
            return
        self.menu(item).exec_(self.graph_list.viewport().mapToGlobal(pos))

    def failed_items(self):
        return [item for item in self.items()
                if item.data(RESULT_COL, QtCore.Qt.UserRole) == FAILED]

    def tick_failed(self):
        """Tick the graphs that failed and nothing else, to build only
        those again."""
        failed = self.failed_items()
        self.filling += 1
        try:
            for item in self.items():
                item.setCheckState(GRAPH_COL, QtCore.Qt.Checked
                                   if item in failed else QtCore.Qt.Unchecked)
        finally:
            self.filling -= 1
        self.save_prefs()
        self.refresh()

    # Browsing -------------------------------------------------------------

    def start_folder(self):
        paths = self.graph_paths()
        if paths:
            return os.path.dirname(paths[-1])
        return os.path.expanduser('~')

    def browse_graphs(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, 'Add Graphs', self.start_folder(), GRAPH_FILTER)
        self.add_graphs(paths)

    def browse_folder(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, 'Add Every Graph In', self.start_folder())
        if not folder:
            return
        found = batch_build.find_graphs(folder)
        if not found:
            self.status.setText('No graphs in {}'.format(folder))
            return
        self.add_graphs(found)

    def open_graph_paths(self):
        """The files of the graphs open in the editor."""
        paths = []
        for open_file in getattr(self.parent(), 'open_files', {}).values():
            model = open_file.get('model')
            path = getattr(getattr(model, 'top_layer', None), 'real_path',
                           None)
            if path and os.path.isfile(path):
                paths.append(path)
        return paths

    def add_open_graphs(self):
        paths = self.open_graph_paths()
        if not paths:
            self.status.setText('No graph open in the editor is saved to a '
                                'file.')
            return
        self.add_graphs(paths)

    def output_dir(self):
        """The folder scenes are saved in, as it is typed or the host's
        usual one.

        :rtype: str
        """
        text = self.output_edit.text().strip()
        if not text:
            return self.host.default_scene_folder()
        return self.host.scene_folder(text)

    def output_problem(self):
        """What is wrong with the folder as typed, or '' when scenes can
        be saved to it.

        :rtype: str
        """
        return self.host.scene_folder_problem(self.output_dir())

    def browse_output(self):
        start = self.output_dir()
        while start and not os.path.isdir(start):
            parent = os.path.dirname(start)
            if parent == start:
                break
            start = parent
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, 'Save Scenes To', start)
        if folder:
            self.output_edit.setText(folder.replace(os.sep, '/'))
            self.save_prefs()

    def open_output(self):
        folder = self.output_dir()
        if not self.host.scenes_on_disk:
            try:
                shown = self.host.show_scene_folder(folder)
            except Exception:
                logger.exception('Could not show {}'.format(folder))
                shown = False
            if not shown:
                self.status.setText('Nothing is saved in {} yet.'.format(
                    folder))
            return
        if not os.path.isdir(folder):
            self.status.setText('{} is not there yet.'.format(folder))
            return
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(folder))

    # Preferences ----------------------------------------------------------

    def load_prefs(self):
        kept = user_dir.user_prefs.get(PREF_KEY)
        if not isinstance(kept, dict):
            return
        graphs = kept.get('graphs')
        if isinstance(graphs, list):
            unticked = kept.get('unticked')
            unticked = unticked if isinstance(unticked, list) else []
            self.filling += 1
            try:
                for path in graphs:
                    if isinstance(path, str):
                        self.add_graphs([path], ticked=path not in unticked)
            finally:
                self.filling -= 1
        outputs = kept.get('outputs')
        output = outputs.get(self.host_key()) if isinstance(outputs,
                                                            dict) else None
        if isinstance(output, str):
            self.output_edit.setText(output)

    def save_prefs(self):
        if self.running or self.filling:
            return
        graphs = self.graph_paths()
        ticked = set(self.graph_paths(ticked=True))
        kept = user_dir.user_prefs.get(PREF_KEY)
        outputs = kept.get('outputs') if isinstance(kept, dict) else None
        outputs = dict(outputs) if isinstance(outputs, dict) else {}
        # Each host's own: a folder on disk is no folder of Unreal's.
        outputs[self.host_key()] = self.output_edit.text().strip()
        user_dir.user_prefs[PREF_KEY] = {
            'graphs': graphs,
            'unticked': [path for path in graphs if path not in ticked],
            'outputs': outputs}

    def host_key(self):
        return self.host.key if self.host is not None else 'standalone'

    # Building -------------------------------------------------------------

    def refresh(self):
        """Let the buttons be clicked that have something to act on."""
        paths = self.graph_paths()
        ticked = self.graph_paths(ticked=True)
        busy = self.running
        for widget in (self.add_button, self.output_edit,
                       self.browse_button, self.tick_box, self.graph_list):
            widget.setEnabled(not busy)
        self.remove_button.setEnabled(
            not busy and bool(self.graph_list.selectedItems()))
        self.close_button.setEnabled(not busy)
        if busy:
            self.build_button.setText('Stop')
            self.build_button.setToolTip(
                'Stop once the graph being built is done')
            self.build_button.setEnabled(not self.stopping)
        else:
            self.build_button.setText(
                'Build {}'.format(len(ticked)) if ticked else 'Build')
            self.build_button.setToolTip('Build the ticked graphs, top to '
                                         'bottom')
            self.build_button.setEnabled(bool(ticked))
        self.tick_box.blockSignals(True)
        if not ticked:
            self.tick_box.setCheckState(QtCore.Qt.Unchecked)
        elif len(ticked) == len(paths):
            self.tick_box.setCheckState(QtCore.Qt.Checked)
        else:
            self.tick_box.setCheckState(QtCore.Qt.PartiallyChecked)
        self.tick_box.blockSignals(False)

    def build_or_stop(self):
        if self.running:
            if time.time() - self.started < DOUBLE_CLICK_SECONDS:
                return
            self.stopping = True
            self.status.setText('Stopping after this graph...')
            self.refresh()
        else:
            self.build()

    def may_close_scene(self):
        """Whether the scene open in the host can go: it has nothing
        unsaved, or its user says so.

        :rtype: bool
        """
        host = self.host
        if host is None:
            return True
        try:
            modified = host.scene_modified()
        except Exception:
            logger.exception('Could not ask the host about its scene')
            modified = True
        if not modified:
            return True
        return NxtConfirmDialog.show_message(
            text='The scene open in {} has unsaved changes.'.format(
                host.name),
            info='Each graph is built in a new scene, so the open one is '
                 'closed without being saved.',
            button_text={NxtConfirmDialog.Ok: 'Build Anyway'},
            icon=QtWidgets.QMessageBox.Icon.Warning, parent=self)

    def build(self):
        """Build the ticked graphs, top to bottom.

        :return: a batch_build.Result for each graph that was started
        :rtype: list
        """
        paths = self.graph_paths(ticked=True)
        if not paths or self.running:
            return []
        output = None
        if self.host is not None:
            problem = self.output_problem()
            if problem:
                self.status.setText(problem)
                return []
            output = self.output_dir()
        if not self.may_close_scene():
            return []
        self.save_prefs()
        for item in self.items():
            self.mark(item, WAITING)
        self.running, self.stopping = True, False
        self.started = time.time()
        # Nothing else of the application takes a click or a key until
        # the batch is over: the host is between two scenes, and what is
        # clicked meanwhile would land in one of them.
        app = QtWidgets.QApplication.instance()
        app.installEventFilter(self.input_guard)
        self.progress.setRange(0, len(paths))
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.refresh()

        def before(index, path):
            if self.stopping:
                return False
            item = self.item_of(path)
            self.mark(item, RUNNING, 'Building...')
            self.graph_list.scrollToItem(item)
            self.status.setText('Building {} ({} of {})'.format(
                os.path.basename(path), index + 1, len(paths)))
            self.show_now()

        def after(index, result):
            item = self.item_of(result.graph)
            took = '{:.1f} s'.format(result.seconds)
            if result.built:
                where = os.path.basename(result.scene) if result.scene else ''
                self.mark(item, BUILT,
                          'Built in {}{}'.format(
                              took, ', ' + where if where else ''),
                          scene=result.scene)
            else:
                self.mark(item, FAILED, 'Failed: {}'.format(result.error),
                          result.details)
            self.progress.setValue(index + 1)
            self.show_now()
        try:
            self.results = batch_build.build_graphs(
                paths, output, host=self.host, before=before, after=after)
        finally:
            self.running = False
            self.progress.setVisible(False)
            app.removeEventFilter(self.input_guard)
            self.refresh()
        self.summarize(len(paths), output)
        return self.results

    def show_now(self):
        """Get what changed painted, and Stop clicked, while the session
        is busy building. Input only reaches the dialog meanwhile, see
        InputGuard, so Stop is all there is to click."""
        QtWidgets.QApplication.processEvents()

    def summarize(self, asked, output):
        results = self.results
        built = len([result for result in results if result.built])
        failed = len(results) - built
        parts = ['{} built'.format(built)]
        if failed:
            parts.append('{} failed'.format(failed))
        if len(results) < asked:
            parts.append('{} not started'.format(asked - len(results)))
        text = ', '.join(parts)
        if output and built:
            text += '. Scenes in {}'.format(output)
        if failed:
            text += '. The Output Log has what went wrong.'
        self.status.setText(text)

    def reject(self):
        # Escape and the window's close button, not while building.
        if self.running:
            return
        super(BatchBuilder, self).reject()
