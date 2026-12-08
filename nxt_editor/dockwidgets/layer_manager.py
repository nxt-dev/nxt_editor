# Builtin
import logging
import math

# External
from Qt import QtWidgets
from Qt import QtGui
from Qt import QtCore

# Internal
import nxt_editor
from nxt_editor import theme, user_dir, vector_icons
from nxt_editor.dockwidgets.dock_widget_base import DockWidgetBase
from nxt import nxt_path


logger = logging.getLogger(nxt_editor.LOGGER_NAME)


class LayerManager(DockWidgetBase):
    """Interactive tree view of the layers in the open graph.
    """
    def __init__(self, title='Layer Manager', parent=None):
        super(LayerManager, self).__init__(title=title,
                                           parent=parent,
                                           minimum_width=100)

        self.setObjectName('Layer Manager')
        self.nxt = self.parent().nxt
        self.main_window = parent
        self.addActions(self.main_window.layer_actions.actions())
        # main layout
        self.main = QtWidgets.QWidget(parent=self)
        self.setWidget(self.main)

        self.layout = QtWidgets.QVBoxLayout()
        self.layout.setContentsMargins(*[self.MARGIN] * 4)
        self.layout.setSpacing(0)
        self.main.setLayout(self.layout)

        # tree widget
        self.layer_tree = LayerTreeView(self.main_window.layer_actions)
        self.layout.addWidget(self.layer_tree)
        self.outline_meta_data_mode(self.layer_tree)

    def set_stage_model(self, stage_model):
        super(LayerManager, self).set_stage_model(stage_model=stage_model)
        if not self.stage_model:
            return
        self.layer_tree.setModel(LayerModel(self.stage_model))

    def on_stage_model_destroyed(self):
        super(LayerManager, self).on_stage_model_destroyed()
        self.layer_tree.setModel(None)


class LayerTreeView(QtWidgets.QTreeView):
    SIZE = 25

    def __init__(self, layer_actions):
        """An interactive tree view of layers in a stage.

        :param layer_actions: Layer actions container for the context menu.
        :type layer_actions: NxtActionContainer
        """
        super(LayerTreeView, self).__init__()
        self.actions = layer_actions
        self.alias_delegate = AliasDelegate()
        self.target_delegate = PixMapCheckboxDelegate(
            vector_icons.svg('pencil', normal=vector_icons.LIGHT))
        self.display_delegate = DisplayIconDelegate()
        self.mute_delgate = MuteIconDelegate()
        self.solo_delegate = SoloIconDelegate()
        self.lock_delegate = LockIconDelegate()
        self.visible_delegate = EyeCheckboxDelegate()
        self.setItemDelegateForColumn(LayerModel.ALIAS_COLUMN,
                                      self.alias_delegate)
        self.setItemDelegateForColumn(LayerModel.TARGET_COLUMN,
                                      self.target_delegate)
        self.setItemDelegateForColumn(LayerModel.DISPLAY_COLUMN,
                                      self.display_delegate)
        self.setItemDelegateForColumn(LayerModel.MUTE_COLUMN,
                                      self.mute_delgate)
        self.setItemDelegateForColumn(LayerModel.SOLO_COLUMN,
                                      self.solo_delegate)
        self.setItemDelegateForColumn(LayerModel.LOCK_COLUMN,
                                      self.lock_delegate)
        self.setItemDelegateForColumn(LayerModel.VISIBLE_COLUMN,
                                      self.visible_delegate)
        self.setHeaderHidden(True)
        # The cell under the mouse, for the icons to light up.
        self.hover_index = QtCore.QPersistentModelIndex()
        self.setMouseTracking(True)
        self.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.custom_context_menu)
        self.clicked.connect(self.on_item_clicked)
        self.doubleClicked.connect(self.on_item_dbl_clicked)
        self.refresh_indention()
        user_dir.user_prefs.signals.changed.connect(self.take_preference)

    def setModel(self, model):
        """Sets up headers and expands tree.
        """
        super(LayerTreeView, self).setModel(model)
        header = self.header()
        header.setStretchLastSection(False)
        header.setDefaultSectionSize(LayerTreeView.SIZE)
        header.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        if header.count():
            header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
            self.hideColumn(LayerModel.TARGET_COLUMN)
        self.expandAll()
        if self.model():
            self.model().modelReset.connect(self.expandAll)

    def take_preference(self, key):
        """Lay the layers out again as soon as the indent or the table
        preference changes."""
        if key in (user_dir.USER_PREF.LAYER_TABLE,
                   user_dir.USER_PREF.TREE_INDENT):
            self.refresh_indention()

    def refresh_indention(self):
        table_pref_key = user_dir.USER_PREF.LAYER_TABLE
        indent_pref = user_dir.USER_PREF.TREE_INDENT
        if user_dir.user_prefs.get(table_pref_key, False):
            self.expandAll()
            self.setIndentation(0)
        else:
            self.setIndentation(user_dir.user_prefs.get(indent_pref, 20))

    def arrow_at(self, pos):
        """The index whose expand arrow is at pos in the viewport, or an
        invalid index."""
        index = self.indexAt(pos)
        if not index.isValid():
            return QtCore.QModelIndex()
        index = index.sibling(index.row(), 0)
        if not self.model().hasChildren(index):
            return QtCore.QModelIndex()
        rect = self.visualRect(index)
        if rect.left() - self.indentation() <= pos.x() < rect.left():
            return index
        return QtCore.QModelIndex()

    def set_expanded_below(self, index, expanded):
        """Expand or collapse a layer and every layer under it."""
        model = self.model()
        stack = [index]
        while stack:
            current = stack.pop()
            self.setExpanded(current, expanded)
            for row in range(model.rowCount(current)):
                stack.append(model.index(row, 0, current))

    def mousePressEvent(self, event):
        """Shift clicking a layer's arrow opens or closes everything under
        it too, as it does in the Outliner."""
        if (event.button() == QtCore.Qt.LeftButton and
                event.modifiers() & QtCore.Qt.ShiftModifier):
            index = self.arrow_at(event.pos())
            if index.isValid():
                self.set_expanded_below(index, not self.isExpanded(index))
                event.accept()
                return
        super(LayerTreeView, self).mousePressEvent(event)

    def set_hover_index(self, index):
        if QtCore.QModelIndex(self.hover_index) == index:
            return
        before = QtCore.QModelIndex(self.hover_index)
        self.hover_index = QtCore.QPersistentModelIndex(index)
        for changed in (before, index):
            if changed.isValid():
                self.update(changed)

    def mouseMoveEvent(self, event):
        self.set_hover_index(self.indexAt(event.pos()))
        super(LayerTreeView, self).mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.set_hover_index(QtCore.QModelIndex())
        super(LayerTreeView, self).leaveEvent(event)

    def mouseDoubleClickEvent(self, event):
        # The press already took care of a Shift click on an arrow.
        if (event.modifiers() & QtCore.Qt.ShiftModifier and
                self.arrow_at(event.pos()).isValid()):
            self.mousePressEvent(event)
            return
        super(LayerTreeView, self).mouseDoubleClickEvent(event)

    def on_item_clicked(self, clicked_idx):
        if not clicked_idx.column() == LayerModel.ALIAS_COLUMN:
            return
        if not self.model().stage_model:
            return
        layer = clicked_idx.internalPointer()
        layer_path = self.model().stage_model.get_layer_path(layer)
        if self.model().stage_model.get_layer_locked(layer_path):
            logger.warning('The layer "{}" is locked!'.format(layer.alias))
            self.model().stage_model.request_ding.emit()
            return
        self.model().stage_model.set_target_layer(layer_path)

    def on_item_dbl_clicked(self, clicked_idx):
        if not clicked_idx.column() == LayerModel.ALIAS_COLUMN:
            return
        if not self.model().stage_model:
            return
        layer = clicked_idx.internalPointer()
        layer_path = self.model().stage_model.get_layer_path(layer)
        if self.model().stage_model.get_layer_locked(layer_path):
            return
        self.model().stage_model.set_selection([nxt_path.WORLD])

    def add_meta_data_menu(self, menu, layer, stage_model, window=None):
        """The Meta Data submenu of a layer's menu: take the selected
        nodes' and backdrops' meta data, or all of it, off the layer. Only
        in Meta Data mode: otherwise it is there, greyed out."""
        backdrop_ids = list(stage_model.selected_backdrops)
        nodes = list(stage_model.get_selected_nodes())
        sub = menu.addMenu(vector_icons.svg('meta_data'), 'Meta Data')
        localize = sub.addAction(vector_icons.svg('localize_node'),
                                 'Localize Selected')
        localize.setToolTip('Put what the graph shows of the selected '
                            "nodes' positions and collapse states, and the "
                            'selected backdrops, onto this layer')
        localize.setEnabled(bool(stage_model.localize_count(
            layer, nodes, backdrop_ids)))
        localize.triggered.connect(
            lambda: stage_model.localize_layer_meta_data(layer, nodes,
                                                         backdrop_ids))
        selected = sub.addAction(vector_icons.svg('delete'),
                                 'Remove Selected')
        selected.setToolTip("Take the selected nodes' positions and "
                            'collapse states, and the selected backdrops, '
                            'off this layer')
        selected.setEnabled(bool(stage_model.layer_meta_count(
            layer, nodes, backdrop_ids)))
        selected.triggered.connect(
            lambda: stage_model.clear_layer_meta_data(layer, nodes,
                                                      backdrop_ids))
        everything = sub.addAction(vector_icons.svg('delete'), 'Remove All')
        everything.setToolTip('Take every node position, collapse state '
                              'and backdrop off this layer')
        everything.setEnabled(bool(stage_model.layer_meta_count(layer)))
        everything.triggered.connect(
            lambda: stage_model.clear_layer_meta_data(layer))
        sub.setToolTipsVisible(True)
        sub.setEnabled(stage_model.meta_data_mode)
        return sub

    def custom_context_menu(self, pos):
        """Builds context menu to act upon right clicked layer.
        """
        index = self.indexAt(pos)
        layer = index.internalPointer()
        menu = QtWidgets.QMenu(self)
        if not layer:
            menu.addAction(self.actions.save_all_layers_action)
            menu.popup(QtGui.QCursor.pos())
            return
        stage_model = self.model().stage_model
        # The layer is handed to the shared layer actions as their data,
        # and it must not outlive this menu. Left behind by a menu closed
        # without picking anything, Ctrl+S in another tab saved this layer,
        # over its file, instead of the graph being looked at. A menu hides
        # before the picked action triggers, so the data is cleared once
        # that has had its turn.
        actions = self.actions

        def clear_data():
            for action in actions.actions():
                action.setData(None)

        def forget_layer():
            QtCore.QTimer.singleShot(0, clear_data)
        menu.aboutToHide.connect(forget_layer)

        self.actions.save_layer_action.setData(layer)
        menu.addAction(self.actions.save_layer_action)
        self.actions.save_layer_as_action.setData(layer)
        menu.addAction(self.actions.save_layer_as_action)
        menu.addAction(self.actions.save_all_layers_action)
        if layer != stage_model.top_layer:
            self.actions.open_source_action.setData(layer)
            menu.addAction(self.actions.open_source_action)
            self.actions.remove_layer_action.setData(layer)
            menu.addAction(self.actions.remove_layer_action)
        # Every layer can be reloaded, the top one included: it is a file
        # somebody else can have saved since this one was opened.
        self.actions.reload_source_action.setData(layer)
        menu.addAction(self.actions.reload_source_action)
        # A layer that has never been saved has no file to show. The action
        # is shared with the File menu, so it is enabled again afterwards.
        show_action = self.actions.show_in_file_browser_action
        show_action.setData(layer)
        show_action.setEnabled(bool(layer.real_path))
        menu.aboutToHide.connect(lambda: show_action.setEnabled(True))
        menu.addAction(show_action)
        menu.addSeparator()
        self.actions.change_color_action.setData(layer)
        menu.addAction(self.actions.change_color_action)

        def start_edit_alias():
            alias_idx = self.model().index(index.row(),
                                           LayerModel.ALIAS_COLUMN,
                                           index.parent())
            self.edit(alias_idx)
        menu.addAction(vector_icons.svg('pencil'), 'Edit Alias',
                       start_edit_alias)

        if layer != stage_model.target_layer:
            layer_path = stage_model.get_layer_path(layer)

            def set_target_layer():
                stage_model.set_target_layer(layer_path)
            menu.addAction("Make Target Layer", set_target_layer)

        if layer != stage_model.display_layer:
            def set_disp_layer():
                stage_model.set_display_layer(layer)
            menu.addAction("Make Display Layer", set_disp_layer)

        # On for this layer, made the target, or off again, and taking its
        # meta data off.
        window = getattr(self.actions, 'main_window', None)
        display = getattr(window, 'display_actions', None)
        self.add_meta_data_menu(menu, layer, stage_model, window)
        if display is not None:
            meta = display.meta_data_mode_action
            meta.setChecked(stage_model.meta_data_mode and
                            layer is stage_model.target_layer)
            meta.setData(layer)
            menu.aboutToHide.connect(
                lambda: QtCore.QTimer.singleShot(
                    0, lambda: meta.setData(None)))
            menu.addAction(meta)

        self.actions.solo_layer_action.setData(layer)
        soloed = layer.get_soloed()
        text = 'Un-Solo' if soloed else 'Solo'
        menu.addAction(text, self.actions.solo_layer_action.trigger)

        self.actions.mute_layer_action.setData(layer)
        muted = layer.get_muted()
        text = 'Un-Mute' if muted else 'Mute'
        menu.addAction(text, self.actions.mute_layer_action.trigger)

        hidden = stage_model.get_layer_hidden(layer.real_path)

        def toggle_hidden():
            stage_model.set_layer_hidden(layer.real_path, not hidden)
        menu.addAction('Show In Graph' if hidden else 'Hide In Graph',
                       toggle_hidden)

        menu.addSeparator()
        self.actions.new_layer_above_action.setData(layer)
        menu.addAction(self.actions.new_layer_above_action)
        self.actions.new_layer_below_action.setData(layer)
        menu.addAction(self.actions.new_layer_below_action)
        self.actions.ref_layer_above_action.setData(layer)
        menu.addAction(self.actions.ref_layer_above_action)
        self.actions.ref_layer_below_action.setData(layer)
        menu.addAction(self.actions.ref_layer_below_action)
        menu.addSeparator()
        builtins_menu = QtWidgets.QMenu('Reference Builtin Graph', menu)
        nxt_editor.main_window.populate_builtins_menu(qmenu=builtins_menu,
                                                      main_window=self.actions.main_window)
        menu.addMenu(builtins_menu)
        # Last, with the other things that change what this layer pulls in.
        self.actions.edit_references_action.setData(layer)
        menu.addAction(self.actions.edit_references_action)
        menu.popup(QtGui.QCursor.pos())


class LayerModel(QtCore.QAbstractItemModel):
    ALIAS_COLUMN = 0
    DISPLAY_COLUMN = 1
    TARGET_COLUMN = 2
    MUTE_COLUMN = 3
    SOLO_COLUMN = 4
    LOCK_COLUMN = 5
    VISIBLE_COLUMN = 6
    HAS_SELECTED_COLUMN = 7
    UNSAVED = 8
    # What each toggle column says about itself, off and then on: the
    # tooltip's first line, which is what a click does, the state for a
    # screen reader, and a line on what the toggle means.
    TOGGLE_TEXT = {
        DISPLAY_COLUMN: (
            ('Display from this layer', 'This is the display layer'),
            ('Not the display layer', 'Display layer'),
            'The graph shows the comp of the display layer and the '
            'layers under it.'),
        MUTE_COLUMN: (
            ('Mute layer', 'Unmute layer'),
            ('Not muted', 'Muted'),
            'Muted layers are left out of the comp and builds.'),
        SOLO_COLUMN: (
            ('Solo layer', 'Unsolo layer'),
            ('Not soloed', 'Soloed'),
            'While any layer is soloed, only soloed layers are comped.'),
        LOCK_COLUMN: (
            ('Lock layer', 'Unlock layer'),
            ('Unlocked', 'Locked'),
            'A locked layer cannot be edited or made the target layer.'),
        VISIBLE_COLUMN: (
            ("Hide layer's nodes in the graph",
             "Show layer's nodes in the graph"),
            ('Shown in the graph', 'Hidden in the graph'),
            'A hidden layer still comps and runs, unlike a muted one.'),
    }
    TOGGLE_COLUMNS = (DISPLAY_COLUMN, TARGET_COLUMN, MUTE_COLUMN,
                      SOLO_COLUMN, LOCK_COLUMN, VISIBLE_COLUMN)
    TOGGLE_FLAGS = (QtCore.Qt.ItemIsEnabled |
                    QtCore.Qt.ItemIsUserCheckable)
    EDIT_FLAGS = (QtCore.Qt.ItemIsEnabled |
                  QtCore.Qt.ItemIsEditable)
    # The roles answered past background and display.
    OTHER_ROLES = (QtCore.Qt.ToolTipRole, QtCore.Qt.AccessibleTextRole,
                   QtCore.Qt.AccessibleDescriptionRole, QtCore.Qt.EditRole,
                   QtCore.Qt.CheckStateRole)

    def __init__(self, stage_model):
        super(LayerModel, self).__init__()
        self.stage_model = stage_model
        self.stage_model.layer_mute_changed.connect(self.on_mute_changed)
        self.stage_model.layer_solo_changed.connect(self.on_solo_changed)
        self.stage_model.layer_visibility_changed.connect(
            self.on_visibility_changed)
        self.stage_model.disp_layer_changed.connect(self.on_disp_changed)
        self.stage_model.target_layer_changed.connect(self.on_tgt_changed)
        self.stage_model.layer_color_changed.connect(self.on_color_changed)
        self.stage_model.layer_alias_changed.connect(self.on_alias_changed)
        self.stage_model.layer_added.connect(self.reset)
        self.stage_model.layer_removed.connect(self.reset)
        self.stage_model.layers_restacked.connect(self.reset)
        self.stage_model.selection_changed.connect(self.on_selection_changed)
        # In Meta Data mode the underline is the layers with meta data for
        # the selection, which these change.
        for signal in (self.stage_model.meta_data_mode_changed,
                       self.stage_model.node_moved,
                       self.stage_model.collapse_changed,
                       self.stage_model.backdrop_selection_changed,
                       self.stage_model.backdrops_changed):
            signal.connect(self.on_meta_changed)
        self.stage_model.effected_layers.signal.connect(self.on_command)
        # Layers that indices point at, kept alive for as long as the
        # view may still be holding those indices. See keep().
        self._indexed_layers = {}
        self.layers_with_selected = []
        self.on_selection_changed()

    def keep(self, layer):
        """Hold a reference to a layer an index is about to point at.

        createIndex stores the object as a bare pointer and keeps nothing
        alive. The view holds on to indices, so once a layer is removed
        from the stage and its last reference goes, every index the view
        still has points at freed memory. Painting asks the model for the
        parent of each index, which reads the layer, and the process dies
        in C++ rather than raising anything Python can report.

        Held until the view is told to start over, which is when it lets
        go of the indices these belong to.

        :param layer: layer an index will point at
        :return: the same layer, so this can wrap a call
        """
        if layer is not None:
            self._indexed_layers[id(layer)] = layer
        return layer

    def reset(self):
        self.beginResetModel()
        self.endResetModel()
        # The view has dropped its indices, so nothing points at these any
        # more and holding them would only keep dead layers about.
        self._indexed_layers = {}

    def on_disp_changed(self):
        self.emit_columns_changed([self.DISPLAY_COLUMN])

    def on_tgt_changed(self, new_target):
        self.emit_columns_changed([self.ALIAS_COLUMN, self.TARGET_COLUMN])

    def on_command(self):
        self.emit_columns_changed([self.UNSAVED, self.ALIAS_COLUMN])

    def on_meta_changed(self, *_args):
        if self.stage_model.meta_data_mode or _args and isinstance(
                _args[0], bool):
            self.on_selection_changed()

    def on_selection_changed(self, *_args):
        self.layers_with_selected = []
        selected = self.stage_model.get_selected_nodes()
        if self.stage_model.meta_data_mode:
            # The layers with meta data of their own for the selection,
            # backdrops included.
            self.layers_with_selected = self.stage_model.layers_with_meta(
                selected, self.stage_model.selected_backdrops)
        else:
            for idx in self.get_all_layer_indices():
                for path in selected:
                    layer = idx.internalPointer()
                    if self.stage_model.node_exists(path, layer):
                        self.layers_with_selected += [layer]
                        break
        # intentionally broken into 2 calls, because alias and has selected
        # are on opposite sides of the table, allowing emit columns changed
        # to do process both in a list would inavlidate the entire table.
        self.emit_columns_changed([self.HAS_SELECTED_COLUMN])
        self.emit_columns_changed([self.ALIAS_COLUMN])

    def emit_columns_changed(self, columns):
        """Shortcut to emit dataChanged for every row at the given columns

        :param columns: list of columns indices that changed
        :type columns: list
        """
        min_col = min(columns)
        max_col = max(columns)
        for index in self.get_all_layer_indices():
            top_left = self.createIndex(index.row(), min_col,
                                        self.keep(index.internalPointer()))
            bot_right = self.createIndex(index.row(), max_col,
                                         self.keep(index.internalPointer()))
            self.dataChanged.emit(top_left, bot_right)

    def get_all_layer_indices(self):
        """Returns list of all layer indices
        """
        top_idx = self.get_index_of_layer(self.stage_model.top_layer)
        out = self.descendant_indicies(top_idx)
        return out + [top_idx]

    def descendant_indicies(self, index):
        """Return all model indices which are descendants of given model index

        :param index: parent index
        :type index: QModelIndex
        :return: list of model indices
        :rtype: lists
        """
        layer = index.internalPointer()
        out = []
        if layer is None:
            return out
        i = 0
        for _layer_dict in self.loaded_sub_layers(layer):
            sub_idx = self.index(i, 0, index)
            out += [sub_idx]
            out += self.descendant_indicies(sub_idx)
            i += 1
        return out

    def on_color_changed(self, layer_path):
        layer = self.stage_model.lookup_layer(layer_path)
        layer_index = self.get_index_of_layer(layer)
        top_left = self.createIndex(layer_index.row(), 0)
        bot_right = self.createIndex(layer_index.row(), self.columnCount()-1)
        self.dataChanged.emit(top_left, bot_right)

    def on_alias_changed(self, layer_path):
        layer = self.stage_model.lookup_layer(layer_path)
        layer_index = self.get_index_of_layer(layer)
        idx = self.createIndex(layer_index.row(), self.ALIAS_COLUMN)
        self.dataChanged.emit(idx, idx)

    def on_visibility_changed(self):
        self.emit_columns_changed([self.VISIBLE_COLUMN])

    def on_mute_changed(self, layer_paths):
        for path in layer_paths:
            layer = self.stage_model.lookup_layer(path)
            layer_index = self.get_index_of_layer(layer)
            top_left = self.createIndex(layer_index.row(), self.ALIAS_COLUMN)
            bot_right = self.createIndex(layer_index.row(), self.MUTE_COLUMN)
            self.dataChanged.emit(top_left, bot_right)

    def on_solo_changed(self, layer_paths):
        for path in layer_paths:
            layer = self.stage_model.lookup_layer(path)
            layer_index = self.get_index_of_layer(layer)
            top_left = self.createIndex(layer_index.row(), self.ALIAS_COLUMN)
            bot_right = self.createIndex(layer_index.row(), self.SOLO_COLUMN)
            self.dataChanged.emit(top_left, bot_right)

    @staticmethod
    def loaded_sub_layers(layer):
        """The sub layers of `layer` that actually opened.

        A reference that could not be resolved is kept on the layer with
        nothing behind it, because it is still what the graph asks for and
        may resolve on another machine. There is no layer to put in a row
        for it, and counting it makes a row the rest of this model cannot
        fill: walking it reaches for sub_layers on nothing.

        :param layer: layer whose sub layers are wanted
        :return: the sub layer dicts that have a layer
        :rtype: list
        """
        return [d for d in layer.sub_layers if d.get('layer') is not None]

    def get_index_of_layer(self, layer):
        """Create and return a model index for given `layer`

        :param layer: layer to get model index of
        :type layer: Layer
        :return: Model index of given layer
        :rtype: QModelIndex
        """
        if not layer.parent_layer:
            return self.createIndex(0, 0, self.keep(layer))
        layer_row = LayerModel.find_layer_index_in_parent(layer)
        parent_idx = self.get_index_of_layer(layer.parent_layer)
        return self.index(layer_row, self.ALIAS_COLUMN, parent_idx)

    def index(self, row, column, parent=None):
        """Returns a model index for the layer at the given row/column with
        given parent.
        Part of QAbstractItemModel
        """
        if not parent or not parent.isValid():
            return self.createIndex(row, column,
                                self.keep(self.stage_model.top_layer))
        parent_layer = parent.internalPointer()
        if parent_layer is None:
            return QtCore.QModelIndex()
        try:
            target_dict = self.loaded_sub_layers(parent_layer)[row]
        except IndexError:
            return QtCore.QModelIndex()
        return self.createIndex(row, column,
                                self.keep(target_dict['layer']))

    @staticmethod
    def find_layer_index_in_parent(layer):
        """Returns the index of given `layer` inside it's parent's list of
        sub layers

        :param layer: layer to find index of
        :type layer: Layer
        :return: index of given layer in parent layer, or 0
        :rtype: int
        """
        parent_layer = layer.parent_layer
        if not parent_layer:
            return 0
        i = 0
        for layer_dict in LayerModel.loaded_sub_layers(parent_layer):
            if layer_dict['layer'] == layer:
                return i
            i += 1
        return 0

    def parent(self, child_index):
        """Returns model index that represents the parent of the layer at
        given `child_index`
        Part of QAbstractItemModel
        """
        if not child_index.isValid():
            return QtCore.QModelIndex()
        layer = child_index.internalPointer()
        if not layer:
            return QtCore.QModelIndex()
        parent_layer = layer.parent_layer
        if not parent_layer:
            return QtCore.QModelIndex()
        parent_row = LayerModel.find_layer_index_in_parent(parent_layer)
        return self.createIndex(parent_row, 0, self.keep(parent_layer))

    def rowCount(self, parent=None):
        """Returns count of rows(children) for the model, or parent specified
        by `parent`
        Part of QAbstractItemModel
        """
        if not parent or not parent.isValid():
            return 1
        if parent.column() > 0:
            return 0
        layer = parent.internalPointer()
        if not layer:
            return 0
        return len(self.loaded_sub_layers(layer))

    def columnCount(self, parent=None):
        """Returns number of columns in the model.
        Part of QAbstractItemModel
        """
        return 7

    def data(self, index, role=None):
        """Returns the data continaed at given model index with given role.
        Part of QAbstractItemModel
        """
        layer = index.internalPointer()
        column = index.column()
        if role == QtCore.Qt.BackgroundRole:
            color_hex = self.stage_model.get_layer_color(layer, local=False)
            return QtGui.QBrush(QtGui.QColor(color_hex))
        if role == QtCore.Qt.DisplayRole:
            if column == self.ALIAS_COLUMN:
                return layer.get_alias()
            return
        if role not in self.OTHER_ROLES:
            return
        is_disp = layer == self.stage_model.display_layer
        is_target = layer == self.stage_model.target_layer
        is_locked = layer.get_locked()
        if role in (QtCore.Qt.ToolTipRole, QtCore.Qt.AccessibleTextRole,
                    QtCore.Qt.AccessibleDescriptionRole):
            if column not in self.TOGGLE_TEXT:
                return
            actions, states, meaning = self.TOGGLE_TEXT[column]
            if column == self.DISPLAY_COLUMN:
                on = is_disp
            elif column == self.MUTE_COLUMN:
                on = layer.get_muted()
            elif column == self.SOLO_COLUMN:
                on = layer.get_soloed()
            elif column == self.LOCK_COLUMN:
                on = is_locked
            else:
                on = self.stage_model.get_layer_hidden(layer.real_path)
            on = int(bool(on))
            if role == QtCore.Qt.AccessibleTextRole:
                return states[on]
            return '{}\n{}'.format(actions[on], meaning)
        if role == QtCore.Qt.EditRole:
            if column == self.ALIAS_COLUMN:
                return layer.get_alias()
            if column == self.TARGET_COLUMN:
                return is_target
            if column == self.DISPLAY_COLUMN:
                return is_disp
            if column == self.MUTE_COLUMN:
                return layer.get_muted()
            if column == self.SOLO_COLUMN:
                return layer.get_soloed()
            if column == self.LOCK_COLUMN:
                return is_locked
            if column == self.VISIBLE_COLUMN:
                return not self.stage_model.get_layer_hidden(
                    layer.real_path)
            if column == self.HAS_SELECTED_COLUMN:
                return layer in self.layers_with_selected
            if column == self.UNSAVED:
                return layer.real_path in self.stage_model.effected_layers
            return
        if role == QtCore.Qt.CheckStateRole:
            if column == self.TARGET_COLUMN:
                return QtCore.Qt.Checked if is_target else QtCore.Qt.Unchecked
            if column == self.DISPLAY_COLUMN:
                return QtCore.Qt.Checked if is_disp else QtCore.Qt.Unchecked
            if column == self.MUTE_COLUMN:
                muted = layer.get_muted()
                return QtCore.Qt.Checked if muted else QtCore.Qt.Unchecked
            if column == self.SOLO_COLUMN:
                soloed = layer.get_soloed()
                return QtCore.Qt.Checked if soloed else QtCore.Qt.Unchecked
            if column == self.LOCK_COLUMN:
                return QtCore.Qt.Checked if is_locked else QtCore.Qt.Unchecked
            if column == self.VISIBLE_COLUMN:
                hidden = self.stage_model.get_layer_hidden(layer.real_path)
                return QtCore.Qt.Unchecked if hidden else QtCore.Qt.Checked

    def setData(self, index, value, role=QtCore.Qt.EditRole):
        """Allows editing of layers via qt model interface.
        """
        column = index.column()
        layer = index.internalPointer()
        # TODO: Make the internal pointer a layer path
        layer_path = self.stage_model.get_layer_path(layer)
        if role == QtCore.Qt.EditRole:
            if column != self.ALIAS_COLUMN:
                return False
            self.stage_model.set_layer_alias(value, layer)
            self.dataChanged.emit(index, index)
            return True
        if role == QtCore.Qt.CheckStateRole:
            if column == self.TARGET_COLUMN:
                if not value:
                    return False
                self.stage_model.set_target_layer(layer_path)
                return True
            if column == self.DISPLAY_COLUMN:
                if not value:
                    return False
                self.stage_model.set_display_layer(layer)
                return True
            if column == self.MUTE_COLUMN:
                self.stage_model.mute_toggle_layer(layer)
                return True
            if column == self.SOLO_COLUMN:
                self.stage_model.solo_toggle_layer(layer)
                return True
            if column == self.LOCK_COLUMN:
                self.stage_model.set_layer_locked(layer_path,
                                                  lock=not layer.get_locked())
                return True
            if column == self.VISIBLE_COLUMN:
                # Toggled, like mute, solo and lock. The value a click
                # sends is not to be trusted: the delegate works it out
                # from a style option that was never filled in.
                hidden = self.stage_model.get_layer_hidden(layer.real_path)
                self.stage_model.set_layer_hidden(layer.real_path,
                                                  hidden=not hidden)
                return True
        return False

    def flags(self, index):
        if index.column() in self.TOGGLE_COLUMNS:
            return self.TOGGLE_FLAGS
        return self.EDIT_FLAGS


def cell_state(index):
    """(checked, layer color) of a toggle cell, from the model itself.

    A view paints every cell again each time it is resized, and filling
    in a whole style option asks the model for every role there is, each
    a trip through Qt, to use two of them.

    :rtype: (bool, QtGui.QColor)
    """
    model = index.model()
    state = model.data(index, QtCore.Qt.CheckStateRole)
    # A state that came through Qt is a plain number.
    checked = (state is not None and
               QtCore.Qt.CheckState(state) == QtCore.Qt.Checked)
    background = model.data(index, QtCore.Qt.BackgroundRole)
    if background is None:
        return checked, QtGui.QColor(QtCore.Qt.black)
    return checked, QtGui.QBrush(background).color()


class PixMapCheckboxDelegate(QtWidgets.QStyledItemDelegate):
    def __init__(self, icon):
        """Paints given `icon` as checked and a grey cirlce as unchecked.

        :param icon: icon for checked, drawn for the size it is shown
        :type icon: QtGui.QIcon
        """
        self.icon = icon
        self.height = LayerTreeView.SIZE
        super(PixMapCheckboxDelegate, self).__init__()

    def paint(self, painter, option, index):
        self.initStyleOption(option, index)
        painter.setPen(QtCore.Qt.NoPen)
        if option.checkState == QtCore.Qt.CheckState.Checked:
            painter.setBrush(option.backgroundBrush)
            inner_rect = QtCore.QRect().united(option.rect)
            inner_rect = inner_rect.marginsRemoved(QtCore.QMargins(1, 1, 1, 1))
            painter.drawRoundedRect(inner_rect, 2, 2)
            inner_rect = inner_rect.marginsRemoved(QtCore.QMargins(2, 2, 2, 2))
            self.icon.paint(painter, inner_rect)
        else:
            painter.setBrush(QtCore.Qt.gray)
            center = option.rect.center()
            painter.drawEllipse(center, self.height/8, self.height/8)

    def sizeHint(self, option, index):
        return QtCore.QSize(self.height, self.height)

    def editorEvent(self, event, model, option, index):
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return False
        if event.type() != QtCore.QEvent.Type.MouseButtonRelease:
            return False
        prev_checked = option.checkState == QtCore.Qt.CheckState.Checked
        model.setData(index, not prev_checked, role=QtCore.Qt.CheckStateRole)
        return True


class LetterCheckboxDelegeate(QtWidgets.QStyledItemDelegate):
    def __init__(self, letter):
        """Paints given `letter` as checked and a grey circle as unchecked.

        :param letter: letter to display
        :type letter: str
        """
        self.letter = letter
        self.height = LayerTreeView.SIZE
        super(LetterCheckboxDelegeate, self).__init__()

    def paint(self, painter, option, index):
        checked, color = cell_state(index)
        inner_rect = QtCore.QRect().united(option.rect)
        inner_rect = inner_rect.marginsRemoved(QtCore.QMargins(1, 1, 1, 1))
        # The view hands every cell the same painter, so what is set here
        # must not be left for the next cell to draw with.
        painter.save()
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(color)
        if not checked:
            painter.setPen(QtCore.Qt.gray)
        elif self.hollow(index):
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(color, 1.5))
            painter.drawRoundedRect(QtCore.QRectF(inner_rect).adjusted(
                1, 1, -1, -1), 2, 2)
        else:
            painter.drawRoundedRect(inner_rect, 2, 2)
            painter.setPen(theme.readable_text(color))
        painter.drawText(inner_rect, QtCore.Qt.AlignCenter, self.letter)
        painter.restore()

    def hollow(self, index):
        """Whether a checked box is drawn as an outline in its color, set
        but not in effect, rather than filled."""
        return False

    def sizeHint(self, option, index):
        return QtCore.QSize(self.height, self.height)

    def editorEvent(self, event, model, option, index):
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return False
        if event.type() != QtCore.QEvent.Type.MouseButtonRelease:
            return False
        prev_checked = option.checkState == QtCore.Qt.CheckState.Checked
        model.setData(index, not prev_checked, role=QtCore.Qt.CheckStateRole)
        return True


class IconCheckboxDelegate(QtWidgets.QStyledItemDelegate):
    """Paints a toggle column of the Layer Manager as a drawn icon.

    Every icon is drawn with paths in a box of GLYPH px, so it is the same
    size and as sharp in every host and at every screen scale. A toggle
    that is on sits on a chip of the layer's color, the way it always has,
    and is drawn in whichever text color reads on it. One that is off is a
    dim outline. The cell under the mouse is lifted a little, so it reads
    as something to click.
    """
    GLYPH = 14
    STROKE = 1.5
    RADIUS = 2

    def __init__(self):
        super(IconCheckboxDelegate, self).__init__()
        self.height = LayerTreeView.SIZE
        # See glyph_pixmap.
        self._glyphs = {}

    def is_on(self, checked):
        """Whether the toggle is on, which is what the chip shows."""
        return checked

    def draw_glyph(self, painter, on, color):
        """Draws the icon in a GLYPH px box at the origin. The pen is set
        up and the brush is empty.

        :param on: whether the toggle is on
        :param color: the glyph color, for anything filled
        :type color: QtGui.QColor
        """
        raise NotImplementedError

    def paint(self, painter, option, index):
        checked, fill = cell_state(index)
        on = self.is_on(checked)
        hovered = is_hovered(option, index)
        chip = QtCore.QRectF(option.rect).adjusted(1, 1, -1, -1)
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtCore.Qt.NoPen)
        if on:
            color = theme.readable_text(fill)
            if hovered:
                fill = fill.lighter(115)
            painter.setBrush(fill)
            painter.drawRoundedRect(chip, self.RADIUS, self.RADIUS)
        else:
            color = theme.color(theme.TEXT if hovered else theme.TEXT_FAINT)
            if hovered:
                painter.setBrush(theme.color(theme.HOVER))
                painter.drawRoundedRect(chip, self.RADIUS, self.RADIUS)
        center = chip.center()
        corner = painter.transform().map(QtCore.QPointF(
            center.x() - self.GLYPH / 2.0, center.y() - self.GLYPH / 2.0))
        ratio = painter.device().devicePixelRatioF()
        x, y = corner.x() * ratio, corner.y() * ratio
        pad = 2 * math.ceil(ratio)
        glyph = self.glyph_pixmap(on, color, ratio, x % 1, y % 1, pad)
        painter.resetTransform()
        painter.drawPixmap(QtCore.QPointF((math.floor(x) - pad) / ratio,
                                          (math.floor(y) - pad) / ratio),
                           glyph)
        painter.restore()

    def glyph_pixmap(self, on, color, ratio, x, y, pad):
        """The icon, drawn once for each way it is shown and kept: a view
        paints every cell again each time it is resized.

        :param x: where the icon starts within its first device pixel
        :param y: and down
        :param pad: device pixels of room round the icon's box
        """
        key = (on, color.rgba(), ratio, round(x, 2), round(y, 2))
        glyph = self._glyphs.get(key)
        if glyph is not None:
            return glyph
        if len(self._glyphs) > 64:
            self._glyphs.clear()
        side = math.ceil(self.GLYPH * ratio) + pad * 2 + 1
        glyph = QtGui.QPixmap(side, side)
        glyph.setDevicePixelRatio(ratio)
        glyph.fill(QtCore.Qt.transparent)
        painter = QtGui.QPainter(glyph)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.translate((pad + x) / ratio, (pad + y) / ratio)
        pen = QtGui.QPen(color, self.STROKE)
        pen.setCapStyle(QtCore.Qt.RoundCap)
        pen.setJoinStyle(QtCore.Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.NoBrush)
        self.draw_glyph(painter, on, color)
        painter.end()
        self._glyphs[key] = glyph
        return glyph

    def sizeHint(self, option, index):
        return QtCore.QSize(self.height, self.height)

    def editorEvent(self, event, model, option, index):
        double = event.type() == QtCore.QEvent.Type.MouseButtonDblClick
        if (event.type() != QtCore.QEvent.Type.MouseButtonRelease
                and not double):
            return False
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return False
        prev_checked = option.checkState == QtCore.Qt.CheckState.Checked
        model.setData(index, not prev_checked, role=QtCore.Qt.CheckStateRole)
        # The second click of two quick ones comes as a double click, and
        # the view keeps the release after it to itself, so that click is
        # taken here. Saying it was not handled is what makes the view
        # keep that release: handled, the release would toggle once more.
        return not double


def is_hovered(option, index):
    """Whether the mouse is over this very cell of a LayerTreeView. The
    view's own hover state covers the whole row."""
    hover = getattr(option.widget, 'hover_index', None)
    if hover is None or not hover.isValid():
        return False
    return (hover.row() == index.row() and
            hover.column() == index.column() and
            hover.parent() == index.parent())


def slashed(painter, start, end):
    """Clips what is drawn next to a gap around the line from start to
    end, and returns that line, to be drawn once the clip is gone."""
    line = QtGui.QPainterPath(start)
    line.lineTo(end)
    stroker = QtGui.QPainterPathStroker()
    stroker.setWidth(IconCheckboxDelegate.STROKE * 2)
    stroker.setCapStyle(QtCore.Qt.RoundCap)
    box = QtGui.QPainterPath()
    size = IconCheckboxDelegate.GLYPH
    box.addRect(QtCore.QRectF(-1, -1, size + 2, size + 2))
    painter.setClipPath(box.subtracted(stroker.createStroke(line)))
    return line


class DisplayIconDelegate(IconCheckboxDelegate):
    """A stack of layers. On for the display layer, the one the graph
    shows the comp from."""

    def draw_glyph(self, painter, on, color):
        top = QtGui.QPolygonF([QtCore.QPointF(1.5, 4.75),
                               QtCore.QPointF(7, 1.75),
                               QtCore.QPointF(12.5, 4.75),
                               QtCore.QPointF(7, 7.75)])
        if on:
            painter.setBrush(color)
        painter.drawPolygon(top)
        painter.drawPolyline(QtGui.QPolygonF([
            QtCore.QPointF(1.5, 8.75), QtCore.QPointF(7, 11.75),
            QtCore.QPointF(12.5, 8.75)]))


class MuteIconDelegate(IconCheckboxDelegate):
    """A speaker: sounding while the layer plays its part, crossed out
    when it is muted."""

    def draw_glyph(self, painter, on, color):
        speaker = QtGui.QPolygonF([
            QtCore.QPointF(1.5, 5.25), QtCore.QPointF(3.75, 5.25),
            QtCore.QPointF(7, 2.25), QtCore.QPointF(7, 11.75),
            QtCore.QPointF(3.75, 8.75), QtCore.QPointF(1.5, 8.75)])
        if on:
            painter.setBrush(color)
        painter.drawPolygon(speaker)
        painter.setBrush(QtCore.Qt.NoBrush)
        if on:
            painter.drawLine(QtCore.QPointF(9, 4.75),
                             QtCore.QPointF(13.25, 9.25))
            painter.drawLine(QtCore.QPointF(13.25, 4.75),
                             QtCore.QPointF(9, 9.25))
            return
        for radius in (2.5, 5):
            arc = QtCore.QRectF(7 - radius, 7 - radius, radius * 2,
                                radius * 2)
            painter.drawArc(arc, -50 * 16, 100 * 16)


class SoloIconDelegate(IconCheckboxDelegate):
    """Headphones, with the ear cups filled in when the layer is
    soloed."""

    def draw_glyph(self, painter, on, color):
        band = QtGui.QPainterPath(QtCore.QPointF(2, 9))
        band.lineTo(2, 7)
        band.arcTo(QtCore.QRectF(2, 2, 10, 10), 180, -180)
        band.lineTo(12, 9)
        painter.drawPath(band)
        if on:
            painter.setBrush(color)
        for left in (1.25, 9.25):
            painter.drawRoundedRect(QtCore.QRectF(left, 8.25, 3.5, 4.5),
                                    1, 1)


class LockIconDelegate(IconCheckboxDelegate):
    """A padlock, shut and filled in when the layer is locked, with its
    shackle swung open when it is not."""

    def draw_glyph(self, painter, on, color):
        if on:
            shackle = QtGui.QPainterPath(QtCore.QPointF(4.5, 6.5))
            shackle.lineTo(4.5, 4.5)
            shackle.arcTo(QtCore.QRectF(4.5, 2, 5, 5), 180, -180)
            shackle.lineTo(9.5, 6.5)
        else:
            shackle = QtGui.QPainterPath(QtCore.QPointF(7.5, 6.5))
            shackle.lineTo(7.5, 4)
            shackle.arcTo(QtCore.QRectF(7.5, 1.5, 5, 5), 180, -180)
            shackle.lineTo(12.5, 5)
        painter.drawPath(shackle)
        if on:
            painter.setBrush(color)
        painter.drawRoundedRect(QtCore.QRectF(2.5, 6.5, 9, 6.25), 1.25, 1.25)


class EyeCheckboxDelegate(IconCheckboxDelegate):
    """An eye: open when the layer's nodes are shown in the graph, struck
    through when they are hidden.

    Hiding is only a way of looking at the graph. The layer still comps
    and runs, which is what sets this apart from mute.
    """

    def is_on(self, checked):
        # The column is checked while the nodes show. What is worth
        # pointing out is a layer that is hidden.
        return not checked

    def draw_glyph(self, painter, on, color):
        line = None
        if on:
            line = slashed(painter, QtCore.QPointF(2.5, 11.5),
                           QtCore.QPointF(11.5, 2.5))
        eye = QtGui.QPainterPath(QtCore.QPointF(1, 7))
        eye.quadTo(7, -0.5, 13, 7)
        eye.quadTo(7, 14.5, 1, 7)
        painter.drawPath(eye)
        painter.setBrush(color)
        painter.drawEllipse(QtCore.QPointF(7, 7), 1.9, 1.9)
        if line is not None:
            painter.setClipping(False)
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawPath(line)


class AliasDelegate(QtWidgets.QStyledItemDelegate):
    def __init__(self):
        """Paints alias column of layer manager, paints in several different
        ways based on context gathered from layer model.
        """
        super(AliasDelegate, self).__init__()
        self.muted = False
        self.soloed = False
        self.locked = False
        self.is_tgt = False
        self.has_selected = False
        self.unsaved = False

    # Bolder than an instanced node's, as thick as this panel's stripes
    # always were, so an unsaved layer stands out in a short row.
    STRIPE_WIDTH = 5.5
    STRIPE_GAP = 15.0

    def paint_shape(self, painter, color, rect, ellipse=False):
        """The swatch or the row: filled with the layer's color, and
        striped when the layer has unsaved changes, the stripes as on an
        instanced node. They are stepped away from the text the color
        takes when filling the target row, and drawn so on the swatch too,
        so they look the same whether or not the layer is the target."""
        path = QtGui.QPainterPath()
        rect = QtCore.QRectF(rect)
        if ellipse:
            path.addEllipse(rect)
        else:
            path.addRoundedRect(rect, 2, 2)
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.fillPath(path, color)
        if self.unsaved:
            painter.setClipPath(path)
            theme.paint_stripes(painter, rect, color,
                                theme.readable_text(color),
                                self.STRIPE_WIDTH, self.STRIPE_GAP)
        painter.restore()

    def paint_swatch(self, painter, brush, rect):
        swatch_size = QtCore.QSize(rect.height(), rect.height())
        swatch_rect = QtCore.QRect(rect.topLeft(), swatch_size)
        self.paint_shape(painter, brush.color(), swatch_rect,
                         ellipse=self.soloed)

    def paint_bg(self, painter, bg_brush, rect):
        if self.muted:
            painter.setPen(bg_brush.color())
            pen = painter.pen()
            pen.setWidth(2)
            if not self.is_tgt:
                pen.setStyle(QtCore.Qt.DashLine)
            painter.setPen(pen)
            painter.drawRoundedRect(rect, 2, 2)
        elif self.is_tgt:
            self.paint_shape(painter, bg_brush.color(), rect)

    def text_color(self, background=None):
        """Only the target layer's row is filled with its color. Its text
        is light or dark, whichever reads on that color."""
        if self.is_tgt and not self.muted and background is not None:
            return theme.readable_text(background)
        return QtGui.QColor(QtCore.Qt.white)

    def paint_text(self, painter, text, text_rect, background=None):
        if self.soloed:
            font = painter.font()
            font.setBold(True)
            painter.setFont(font)
        if self.has_selected:
            font = painter.font()
            font.setUnderline(True)
            painter.setFont(font)
        if self.unsaved:
            text += '*'
        painter.setPen(self.text_color(background))
        painter.drawText(text_rect, QtCore.Qt.AlignVCenter, text)

    def paint(self, painter, option, index):
        model = index.model()
        row = index.row()
        parent = index.parent()
        mute_index = model.index(row, LayerModel.MUTE_COLUMN, parent)
        self.muted = model.data(mute_index, role=QtCore.Qt.EditRole)
        solo_index = model.index(row, LayerModel.SOLO_COLUMN, parent)
        self.soloed = model.data(solo_index, role=QtCore.Qt.EditRole)
        lock_index = model.index(row, LayerModel.LOCK_COLUMN, parent)
        self.locked = model.data(lock_index, role=QtCore.Qt.EditRole)
        tgt_index = model.index(row, LayerModel.TARGET_COLUMN, parent)
        self.is_tgt = model.data(tgt_index, role=QtCore.Qt.EditRole)
        sel_idx = model.index(row, LayerModel.HAS_SELECTED_COLUMN, parent)
        self.has_selected = model.data(sel_idx, role=QtCore.Qt.EditRole)
        effected_idx = model.index(row, LayerModel.UNSAVED, parent)
        self.unsaved = model.data(effected_idx, role=QtCore.Qt.EditRole)
        # The name and color, asked for alone, see cell_state.
        text = model.data(index, QtCore.Qt.DisplayRole) or ''
        brush = model.data(index, QtCore.Qt.BackgroundRole)
        inner_rect = QtCore.QRect().united(option.rect)
        inner_rect = inner_rect.marginsRemoved(QtCore.QMargins(1, 1, 1, 1))
        # Swatch
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtCore.Qt.NoBrush)
        self.paint_swatch(painter, brush, inner_rect)
        # BG
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtCore.Qt.NoBrush)
        self.paint_bg(painter, brush, inner_rect)
        # Text
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtCore.Qt.NoBrush)
        text_rect = inner_rect.adjusted(inner_rect.height() + 4, 0, 0, 0)
        pre_text_font = painter.font()
        self.paint_text(painter, text, text_rect, brush.color())
        painter.setFont(pre_text_font)

    def sizeHint(self, option, index):
        known_size = super(AliasDelegate, self).sizeHint(option, index)
        return known_size + QtCore.QSize(known_size.height() + 4, 0)

    def editorEvent(self, event, model, option, index):
        if (event.type() == QtCore.QEvent.Type.MouseButtonDblClick and
            event.modifiers() == QtCore.Qt.ControlModifier):
            return False
        return True
