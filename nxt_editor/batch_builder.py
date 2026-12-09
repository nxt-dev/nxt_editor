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
from nxt_editor.dialogs import NxtConfirmDialog
from nxt_editor.integration import host_scenes

logger = logging.getLogger(LOGGER_NAME)

PREF_KEY = 'batch_builder'
#: Where scenes go until a folder is chosen.
DEFAULT_OUTPUT = os.path.join('~', 'nxt_builds')
GRAPH_COL, RESULT_COL = 0, 1
PATH_ROLE = QtCore.Qt.UserRole + 1
WAITING, RUNNING, BUILT, FAILED = 'waiting', 'running', 'built', 'failed'
GRAPH_FILTER = 'nxt graphs (*.nxt *.nxtb)'
#: A click on Stop this soon after Build is the second half of a double
#: click on Build, and is passed over.
DOUBLE_CLICK_SECONDS = 0.5


def same_file(a, b):
    return (os.path.normcase(os.path.abspath(a)) ==
            os.path.normcase(os.path.abspath(b)))


class BatchBuilder(QtWidgets.QDialog):
    """A list of graphs to tick, a folder for their scenes, and Build.

    :param scenes: the host's scenes, see host_scenes. Those of the host
        the editor runs in when not given.
    """

    def __init__(self, parent=None, scenes=batch_build.HOST):
        super(BatchBuilder, self).__init__(parent)
        if scenes is batch_build.HOST:
            scenes = host_scenes.current()
        self.scenes = scenes
        self.running = False
        self.stopping = False
        self.started = 0.0
        # While above 0 the list is being filled or ticked as a whole,
        # and is saved once at the end.
        self.filling = 0
        self.results = []
        self.setWindowTitle('Batch Build')
        self.setWindowFlags(self.windowFlags() &
                            ~QtCore.Qt.WindowContextHelpButtonHint)
        self.resize(620, 460)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        if scenes is None:
            intro = ('The ticked graphs are executed one after another, in '
                     'this session. There is no host here to save a scene '
                     'from: inside Maya or Blender each graph is built in a '
                     'new scene, and the scene saved.')
        else:
            intro = ('Each ticked graph is built in a new {host} scene, in '
                     'this {host} session, and the scene is saved as the '
                     "graph's name with {ext}. A graph that fails does not "
                     'stop the ones after it.'.format(
                         host=scenes.name, ext=scenes.extension))
        self.intro = QtWidgets.QLabel(intro, self)
        self.intro.setTextFormat(QtCore.Qt.PlainText)
        self.intro.setWordWrap(True)
        theme.style(self.intro, 'color: {TEXT_DIM};')
        layout.addWidget(self.intro)

        self.graph_list = QtWidgets.QTreeWidget(self)
        self.graph_list.setObjectName('Batch Graphs')
        self.graph_list.setColumnCount(2)
        self.graph_list.setHeaderLabels(['Graph', 'Result'])
        self.graph_list.setRootIsDecorated(False)
        self.graph_list.setUniformRowHeights(True)
        self.graph_list.setSelectionMode(
            QtWidgets.QAbstractItemView.ExtendedSelection)
        self.graph_list.setDragDropMode(
            QtWidgets.QAbstractItemView.InternalMove)
        self.graph_list.setFont(theme.font())
        header = self.graph_list.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(GRAPH_COL,
                                    QtWidgets.QHeaderView.Interactive)
        self.graph_list.setColumnWidth(GRAPH_COL, 300)
        self.graph_list.itemChanged.connect(self.on_item_changed)
        # A drag to reorder takes a row out and puts it back in.
        self.graph_list.model().rowsInserted.connect(self.on_rows_changed)
        self.graph_list.itemSelectionChanged.connect(self.refresh)
        layout.addWidget(self.graph_list, 1)

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        self.add_button = self.button(
            'Add Graphs...', 'Pick graphs to add to the list',
            self.browse_graphs)
        self.add_folder_button = self.button(
            'Add Folder...', 'Add every graph in a folder',
            self.browse_folder)
        self.add_open_button = self.button(
            'Add Open Graphs', 'Add the graphs open in the editor that are '
            'saved to a file', self.add_open_graphs)
        self.remove_button = self.button(
            'Remove', 'Take the selected graphs off the list. Their files '
            'are left alone.', self.remove_selected)
        for button in (self.add_button, self.add_folder_button,
                       self.add_open_button):
            row.addWidget(button)
        row.addStretch(1)
        self.tick_box = QtWidgets.QCheckBox('All', self)
        self.tick_box.setToolTip('Tick or untick every graph')
        self.tick_box.setTristate(True)
        self.tick_box.clicked.connect(self.tick_all)
        row.addWidget(self.tick_box)
        row.addWidget(self.remove_button)
        layout.addLayout(row)

        output_row = QtWidgets.QHBoxLayout()
        output_row.setSpacing(6)
        self.output_label = QtWidgets.QLabel('Save scenes to', self)
        output_row.addWidget(self.output_label)
        self.output_edit = QtWidgets.QLineEdit(self)
        self.output_edit.setPlaceholderText(self.default_output())
        self.output_edit.setToolTip(
            'The folder every scene is saved in, made if it is not there. '
            '~ and environment variables are expanded. A scene already '
            'there under the same name is replaced.')
        output_row.addWidget(self.output_edit, 1)
        self.browse_button = self.button('Browse...', 'Pick the folder',
                                         self.browse_output)
        output_row.addWidget(self.browse_button)
        self.open_button = self.button(
            'Open', 'Show the folder in the file browser',
            self.open_output)
        output_row.addWidget(self.open_button)
        layout.addLayout(output_row)
        self.output_widgets = (self.output_label, self.output_edit,
                               self.browse_button, self.open_button)
        for widget in self.output_widgets:
            widget.setVisible(scenes is not None)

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
        button = QtWidgets.QPushButton(text, self)
        button.setToolTip(tip)
        button.setAutoDefault(False)
        button.clicked.connect(slot)
        return button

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

    def mark(self, item, state, text='', tip=''):
        """Show how a graph's build stands in its row."""
        item.setData(RESULT_COL, QtCore.Qt.UserRole, state)
        if not os.path.isfile(item.data(GRAPH_COL, PATH_ROLE)):
            if state == WAITING:
                text, tip = 'File not found', ''
                state = FAILED
        item.setText(RESULT_COL, text)
        item.setToolTip(RESULT_COL, tip or text)
        color = {BUILT: QtGui.QColor(vector_icons.GREEN),
                 FAILED: theme.color(theme.ERROR),
                 RUNNING: theme.color(theme.TEXT)}.get(
                     state, theme.color(theme.TEXT_DIM))
        item.setForeground(RESULT_COL, color)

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

    def default_output(self):
        return os.path.expanduser(DEFAULT_OUTPUT).replace(os.sep, '/')

    def output_dir(self):
        """The folder scenes are saved in, as it is typed or the usual one.

        :rtype: str
        """
        text = self.output_edit.text().strip()
        if not text:
            return self.default_output()
        return os.path.expandvars(os.path.expanduser(text)).replace(
            os.sep, '/')

    def output_problem(self):
        """What is wrong with the folder as typed, or '' when scenes can
        be saved to it. A folder that is not a whole path would land
        wherever the host happens to be working.

        :rtype: str
        """
        folder = self.output_dir()
        if '$' in folder or '%' in folder:
            return ('{} has an environment variable that is not '
                    'set.'.format(folder))
        if not os.path.isabs(folder):
            return ('{} is not a whole path: give the folder from its '
                    'drive or root.'.format(folder))
        if os.path.isfile(folder):
            return '{} is a file, not a folder.'.format(folder)
        return ''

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
        output = kept.get('output')
        if isinstance(output, str):
            self.output_edit.setText(output)

    def save_prefs(self):
        if self.running or self.filling:
            return
        graphs = self.graph_paths()
        ticked = set(self.graph_paths(ticked=True))
        user_dir.user_prefs[PREF_KEY] = {
            'graphs': graphs,
            'unticked': [path for path in graphs if path not in ticked],
            'output': self.output_edit.text().strip()}

    # Building -------------------------------------------------------------

    def refresh(self):
        """Let the buttons be clicked that have something to act on."""
        paths = self.graph_paths()
        ticked = self.graph_paths(ticked=True)
        busy = self.running
        for widget in (self.add_button, self.add_folder_button,
                       self.add_open_button, self.output_edit,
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
        scenes = self.scenes
        if scenes is None:
            return True
        try:
            modified = scenes.modified()
        except Exception:
            logger.exception('Could not ask the host about its scene')
            modified = True
        if not modified:
            return True
        return NxtConfirmDialog.show_message(
            text='The scene open in {} has unsaved changes.'.format(
                scenes.name),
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
        if self.scenes is not None:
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
        was_modal = self.windowModality()
        self.set_modality(QtCore.Qt.ApplicationModal)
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
                          result.scene or '')
            else:
                self.mark(item, FAILED, 'Failed: {}'.format(result.error),
                          result.details)
            self.progress.setValue(index + 1)
            self.show_now()
        try:
            self.results = batch_build.build_graphs(
                paths, output, scenes=self.scenes, before=before, after=after)
        finally:
            self.running = False
            self.progress.setVisible(False)
            self.set_modality(was_modal)
            self.refresh()
        self.summarize(len(paths), output)
        return self.results

    def set_modality(self, modality):
        """Change what the dialog keeps input from. It only takes hold on
        a window as it is shown."""
        if self.windowModality() == modality:
            return
        visible = self.isVisible()
        place = self.geometry()
        if visible:
            self.hide()
        self.setWindowModality(modality)
        if visible:
            self.show()
            self.setGeometry(place)

    def show_now(self):
        """Get what changed painted, and Stop clicked, while the session
        is busy building. The dialog is modal meanwhile, so Stop is all
        there is to click."""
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
