# Built-in
import re
import textwrap
import sys
import logging
from functools import partial

# External
from Qt import QtWidgets
from Qt import QtGui
from Qt import QtCore
try:
    QtCore.QStringListModel
except AttributeError:
    del QtCore
    from PySide6 import QtCore

# Internal
from nxt_editor import sub_graphs, user_dir
from nxt_editor.constants import FONTS
from nxt_editor.dockwidgets.dock_widget_base import DockWidgetBase
from nxt_editor.dockwidgets import attr_editors, code_completion
from nxt_editor.pixmap_button import PixmapButton
from nxt_editor import vector_icons
from nxt_editor.label_edit import LabelEdit
from nxt_editor import colors, theme, typed_keys, LOGGER_NAME
from nxt_editor.decorator_widgets import OpinionDots
from nxt import DATA_STATE, NODE_ERRORS, nxt_path
from nxt.nxt_node import INTERNAL_ATTRS, META_ATTRS
from nxt import tokens
from nxt.stage import determine_nxt_type

# Fixme: Should this be a pref?
HISTORICAL_MAX_CHARS = 50
# How much of a cached value is shown. A node can leave a value millions of
# characters long, and laying that out in a cell, or wrapping it for the
# tooltip, held up the editor for seconds after every build.
CACHED_MAX_CHARS = 2000


def shorten_cached(text):
    """A cached value's text, cut short if it is too long to show."""
    if not text or len(text) <= CACHED_MAX_CHARS:
        return text
    return '{} ... ({:,} characters)'.format(text[:CACHED_MAX_CHARS],
                                            len(text))

logger = logging.getLogger(LOGGER_NAME)


class PropertyEditor(DockWidgetBase):

    PREF_KEY = user_dir.USER_PREF.ATTR_SORTING

    def __init__(self, graph_model=None, title='Property Editor', parent=None,
                 minimum_width=300, minimum_height=350):
        super(PropertyEditor, self).__init__(title=title,
                                             parent=parent,
                                             minimum_width=minimum_width,
                                             minimum_height=minimum_height)

        self.setObjectName('Property Editor')

        # local attributes
        self.main_window = parent
        self.authoring_actions = parent.node_actions
        self._actions = parent.property_manager_actions
        self.comment_actions = parent.node_comment_actions
        self.stage_model = graph_model
        self.node_path = None
        self._resolved = True
        self.locked = False
        self.node_path = ''
        self.node_instance = ''
        self.node_inst_source = ('', '')
        self.inst_layer_colors = []
        self.node_name = ''
        self.node_pos = (0.0, 0.0)
        self.node_comment = ''
        self.node_comment_source = ('', '')
        self.comment_layer_colors = []
        self.node_execute = ''
        self.node_exec_source = ('', '')
        self.exec_layer_colors = []
        self.node_child_order = []
        self.co_layer_colors = []
        self.node_attr_names = []
        self.node_enabled = True
        self.enabled_layer_colors = []
        self.selection = []
        self.user_sort_pref = user_dir.user_prefs.get(self.PREF_KEY)

        # main layout
        self.main = QtWidgets.QWidget(parent=self)
        self.setWidget(self.main)

        self.layout = QtWidgets.QVBoxLayout()
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.main.setLayout(self.layout)

        self.background_frame = QtWidgets.QFrame(self)
        theme.style(self.background_frame, 'background-color: {RAISED}; border-radius: 0px;')
        self.layout.addWidget(self.background_frame)

        # ACTIONS
        self.addActions(self._actions.actions())
        # Inst path
        self.localize_inst_path_action = self._actions.localize_inst_path_action
        self.localize_inst_path_action.triggered.connect(
            self.localize_inst_path)
        self.revert_inst_path_action = self._actions.revert_inst_path_action
        self.revert_inst_path_action.triggered.connect(self.revert_inst_path)
        # Exec path
        self.localize_exec_path_action = self._actions.localize_exec_path_action
        self.localize_exec_path_action.triggered.connect(
            self.localize_exec_path)
        self.revert_exec_path_action = self._actions.revert_exec_path_action
        self.revert_exec_path_action.triggered.connect(self.revert_exec_path)
        # Attrs
        self.add_attr_action = self._actions.add_attr_action
        self.add_attr_action.triggered.connect(self.add_attr)
        self.remove_attr_action = self._actions.remove_attr_action
        self.remove_attr_action.triggered.connect(self.remove_selected_attrs)
        # Copy and paste attributes
        self.copy_attrs_action = self._actions.copy_attrs_action
        self.copy_attrs_action.triggered.connect(self.copy_attrs)
        self.paste_attrs_action = self._actions.paste_attrs_action
        self.paste_attrs_action.triggered.connect(self.paste_attrs)
        # Copy Actions
        self.copy_raw_action = self._actions.copy_raw_action
        copy_raw = partial(self.copy_selected_attrs, DATA_STATE.RAW)
        self.copy_raw_action.triggered.connect(copy_raw)
        self.copy_resolved_action = self._actions.copy_resolved_action
        copy_resolved = partial(self.copy_selected_attrs, DATA_STATE.RESOLVED)
        self.copy_resolved_action.triggered.connect(copy_resolved)
        self.copy_cached_action = self._actions.copy_cached_action
        copy_cached = partial(self.copy_selected_attrs, DATA_STATE.CACHED)
        self.copy_cached_action.triggered.connect(copy_cached)
        # Localize/Revert
        self.localize_attr_action = self._actions.localize_attr_action
        self.localize_attr_action.triggered.connect(self.localize_attrs)
        self.revert_attr_action = self._actions.revert_attr_action
        self.revert_attr_action.triggered.connect(self.revert_attrs)
        ############
        # properties
        ############
        self.properties_frame = QtWidgets.QFrame(self)
        theme.style(self.properties_frame, 'background-color: {RAISED}; border-radius: 0px;')
        self.layout.addWidget(self.properties_frame)

        self.properties_layout = QtWidgets.QVBoxLayout()
        self.properties_layout.setContentsMargins(4, 0, 4, 0)
        self.properties_layout.setSpacing(0)
        self.properties_frame.setLayout(self.properties_layout)

        # name
        self.name_layout = QtWidgets.QHBoxLayout()
        self.name_layout.setContentsMargins(0, 0, 0, 0)
        self.properties_layout.addLayout(self.name_layout)

        self.name_label = LabelEdit(parent=self)
        self.name_label.nameChangeRequested.connect(self.edit_name)
        self.name_layout.addWidget(self.name_label, 0, QtCore.Qt.AlignLeft)

        self.name_edit_button = PixmapButton(
            icon=vector_icons.rename(),
            size=16,
            parent=self,
            resize_signal=self.main_window.font_size_changed)
        self.name_edit_button.pressed.connect(self.name_label.edit_text)
        self.name_layout.addWidget(self.name_edit_button, 0, QtCore.Qt.AlignLeft)

        self.name_layout.addStretch()

        # details
        self.details_layout = QtWidgets.QGridLayout()
        self.details_layout.setContentsMargins(20, 4, 0, 4)
        self.details_layout.setSpacing(2)
        self.properties_layout.addLayout(self.details_layout)

        # path
        self.path_label = QtWidgets.QLabel('Path', parent=self)
        self.details_layout.addWidget(self.path_label, 0, 0)

        self.path_field = QtWidgets.QLineEdit(parent=self)
        self.path_field.setAlignment(QtCore.Qt.AlignVCenter)
        theme.style(self.path_field, 'border-radius: 11px; border: 1px solid transparent; background-color: {RAISED}')
        self.path_field.setAlignment(QtCore.Qt.AlignVCenter)
        self.path_field.setReadOnly(True)
        self.details_layout.addWidget(self.path_field, 0, 1)

        # instance
        self.instance_label = QtWidgets.QLabel('Instance', parent=self)
        self.details_layout.addWidget(self.instance_label, 1, 0)

        self.instance_layout = QtWidgets.QGridLayout()
        self.details_layout.addLayout(self.instance_layout, 1, 1)

        self.instance_field = LineEdit(parent=self)
        self.instance_field.focus_changed.connect(self.focus_instance_field)
        self.instance_field.setAlignment(QtCore.Qt.AlignVCenter)
        self.instance_field.editingFinished.connect(self.edit_instance)
        self.instance_layout.addWidget(self.instance_field, 0, 0)

        self.instance_field_model = QtCore.QStringListModel()
        self.instance_field_completer = node_path_completer(
            self.instance_field_model, self)
        self.instance_field.setCompleter(self.instance_field_completer)
        self.instance_field.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.instance_field.customContextMenuRequested.connect(self.instance_context_menu)

        self.locate_instance_button = PixmapButton(
            icon=vector_icons.svg(
                'locate', hover=vector_icons.BLUE, hover_name='locate_on'),
            size=16,
            parent=self.properties_frame,
            resize_signal=self.main_window.font_size_changed)
        self.locate_instance_button.setToolTip('Locate Instance')
        theme.style(self.locate_instance_button, 'QToolTip {color: white; border: 1px solid {BORDER}}')
        self.locate_instance_button.setFixedWidth(17)
        self.locate_instance_button.setFixedHeight(16)
        self.locate_instance_button.clicked.connect(self.view_instance_node)
        self.instance_layout.addWidget(self.locate_instance_button, 0, 1)
        self.instance_opinions = OpinionDots(self, 'Instance Opinions')
        self.instance_layout.addWidget(self.instance_opinions, 0, 2)
        self.revert_instance_button = PixmapButton(
            icon=vector_icons.revert(),
            size=12,
            parent=self.properties_frame,
            resize_signal=self.main_window.font_size_changed)
        self.revert_instance_button.setToolTip('Revert Instance')
        theme.style(self.revert_instance_button, 'QToolTip {color: white; border: 1px solid {BORDER}}')
        self.revert_instance_button.set_action(self.revert_inst_path_action)
        self.instance_layout.addWidget(self.revert_instance_button, 0, 3)

        # execute in
        self.execute_label = QtWidgets.QLabel('Exec Input', parent=self)
        self.details_layout.addWidget(self.execute_label, 2, 0)

        self.execute_layout = QtWidgets.QGridLayout()
        self.details_layout.addLayout(self.execute_layout, 2, 1)

        self.execute_field = LineEdit(parent=self)
        theme.style(self.execute_field, line_edit_style_factory())
        self.execute_field.setAlignment(QtCore.Qt.AlignVCenter)
        self.execute_field.editingFinished.connect(self.edit_exec_source)
        self.execute_field.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.execute_field.customContextMenuRequested.connect(self.exec_context_menu)
        self.execute_layout.addWidget(self.execute_field, 0, 0)

        self.execute_field_model = QtCore.QStringListModel()
        self.execute_field_completer = node_path_completer(
            self.execute_field_model, self)
        self.execute_field.setCompleter(self.execute_field_completer)
        self.execute_field.focus_changed.connect(self.focus_execute_field)
        self.execute_opinions = OpinionDots(self, 'Execute Opinions')
        self.execute_layout.addWidget(self.execute_opinions, 0, 1)
        self.revert_exec_source_button = PixmapButton(
            icon=vector_icons.revert(),
            size=12,
            parent=self.properties_frame,
            resize_signal=self.main_window.font_size_changed)
        self.revert_exec_source_button.setToolTip('Revert Execute Source')
        theme.style(self.revert_exec_source_button, 'QToolTip {color: white; border: 1px solid {BORDER}}')
        self.revert_exec_source_button.set_action(self.revert_exec_path_action)
        self.execute_layout.addWidget(self.revert_exec_source_button, 0, 2)
        # execute_order
        self.child_order_label = QtWidgets.QLabel('Child Order',
                                                  parent=self)
        self.details_layout.addWidget(self.child_order_label, 3, 0)

        self.child_order_layout = QtWidgets.QGridLayout()
        self.details_layout.addLayout(self.child_order_layout, 3, 1)

        self.child_order_field = LineEdit(parent=self)
        theme.style(self.child_order_field, 'border-radius: 11px; border: 1px solid transparent; background-color: {SUNKEN}')
        self.child_order_field.setFont(FONTS.monospace_font(8))
        self.child_order_field.setAlignment(QtCore.Qt.AlignVCenter)
        self.child_order_field.accept.connect(self.accept_edit_child_order)
        self.child_order_field.cancel.connect(self.cancel_edit_child_order)
        self.child_order_layout.addWidget(self.child_order_field, 0, 0)

        self.child_order_field_model = QtCore.QStringListModel()
        self.child_order_field_completer = QtWidgets.QCompleter()
        theme.style(self.child_order_field_completer.popup(), 'border: 1px solid transparent; background-color: {RAISED}; color: white')
        self.child_order_field_completer.setModel(self.child_order_field_model)
        self.child_order_field.setCompleter(self.child_order_field_completer)
        self.child_order_opinions = OpinionDots(self, 'Child Order Opinions')
        self.child_order_layout.addWidget(self.child_order_opinions, 0, 1)
        self.revert_child_order_button = PixmapButton(
            icon=vector_icons.revert(),
            size=12,
            parent=self.properties_frame,
            resize_signal=self.main_window.font_size_changed)
        self.revert_child_order_button.setToolTip('Revert Child Order')
        theme.style(self.revert_child_order_button, 'QToolTip {color: white; border: 1px solid {BORDER}}')
        self.revert_child_order_button.clicked.connect(self.revert_child_order)
        self.child_order_layout.addWidget(self.revert_child_order_button, 0, 2)

        # position
        self.position_label = QtWidgets.QLabel('Position', parent=self)
        self.details_layout.addWidget(self.position_label, 4, 0)

        self.position_layout = QtWidgets.QHBoxLayout()
        self.details_layout.addLayout(self.position_layout, 4, 1)

        self.positionX_field = NodePositionSpinbox(parent=self)
        self.positionX_field.setAlignment(QtCore.Qt.AlignRight)
        self.positionX_field.setSingleStep(1)
        self.positionX_field.setMaximum(10000)
        self.positionX_field.setMinimum(-10000)
        self.positionX_field.stepChanged.connect(
            partial(self.step_position, 0))
        self.positionX_field.valueTyped.connect(
            partial(self.edit_position, 0))
        self.position_layout.addWidget(self.positionX_field, 0, QtCore.Qt.AlignLeft)

        self.positionY_field = NodePositionSpinbox(parent=self)
        self.positionY_field.setAlignment(QtCore.Qt.AlignRight)
        self.positionY_field.setSingleStep(1)
        self.positionY_field.setMaximum(10000)
        self.positionY_field.setMinimum(-10000)
        self.positionY_field.stepChanged.connect(
            partial(self.step_position, 1))
        self.positionY_field.valueTyped.connect(
            partial(self.edit_position, 1))
        self.position_layout.addWidget(self.positionY_field, 0,
                                       QtCore.Qt.AlignLeft)
        spacer = QtWidgets.QSpacerItem(10, 0, QtWidgets.QSizePolicy.Expanding,
                                       QtWidgets.QSizePolicy.Fixed)
        self.position_layout.addItem(spacer)
        self.enabled_checkbox_label = QtWidgets.QLabel('Enabled: ',
                                                       parent=self)
        self.position_layout.addWidget(self.enabled_checkbox_label, 0,
                                       QtCore.Qt.AlignLeft)
        self.enabled_checkbox = QtWidgets.QCheckBox()
        self.enabled_checkbox.stateChanged.connect(self.toggle_node_enabled)
        self.position_layout.addWidget(self.enabled_checkbox, 0,
                                       QtCore.Qt.AlignLeft)
        self.enabled_opinions = OpinionDots(self, 'Enabled Opinions')
        self.position_layout.addWidget(self.enabled_opinions, 0,
                                       QtCore.Qt.AlignLeft)
        self.revert_enabled_button = PixmapButton(
            icon=vector_icons.revert(),
            size=12,
            parent=self.properties_frame,
            resize_signal=self.main_window.font_size_changed)
        self.revert_enabled_button.setToolTip('Revert Enabled State')
        theme.style(self.revert_enabled_button, 'QToolTip {color: white; border: 1px solid {BORDER}}')
        self.revert_enabled_button.clicked.connect(self.revert_node_enabled)
        self.position_layout.addWidget(self.revert_enabled_button, 0,
                                       QtCore.Qt.AlignLeft)
        # comment
        self.comment_label = QtWidgets.QLabel('Comment')
        self.details_layout.addWidget(self.comment_label, 5, 0)

        self.comment_layout = QtWidgets.QGridLayout()
        self.details_layout.addLayout(self.comment_layout, 5, 1)

        self.comment_field = TextEdit(self, 'Node Comment')
        self.comment_field.addActions(self.comment_actions.actions())
        self.comment_field.setFixedHeight(44)
        self.comment_field.setTabChangesFocus(False)
        self.comment_field.accept.connect(self.accept_edit_comment)
        self.comment_field.cancel.connect(self.cancel_edit_comment)
        self.comment_layout.addWidget(self.comment_field, 0, 0)
        self.comment_opinions = OpinionDots(self, 'Comment Opinions', vertical=True)
        self.comment_layout.addWidget(self.comment_opinions, 0, 1)
        self.revert_comment_button = PixmapButton(
            icon=vector_icons.revert(),
            size=12,
            parent=self.properties_frame,
            resize_signal=self.main_window.font_size_changed)
        self.revert_comment_button.setToolTip('Revert Comment')
        theme.style(self.revert_comment_button, 'QToolTip {color: white; border: 1px solid {BORDER}}')
        self.revert_comment_button.clicked.connect(self.remove_comment)
        self.comment_layout.addWidget(self.revert_comment_button, 0, 2)
        # Comment
        self.accept_comment_action = self.comment_actions.accept_comment_action
        self.accept_comment_action.triggered.connect(self.accept_edit_comment)
        self.cancel_comment_action = self.comment_actions.cancel_comment_action
        self.cancel_comment_action.triggered.connect(self.cancel_edit_comment)
        ##################
        # attributes table
        ##################
        self.attributes_widget = QtWidgets.QWidget(self)
        theme.style(self.attributes_widget, 'background-color: {SUNKEN}')
        self.properties_layout.addWidget(self.attributes_widget, 1)

        self.attributes_layout = QtWidgets.QVBoxLayout()
        self.attributes_layout.setContentsMargins(0, 0, 0, 0)
        self.attributes_layout.setSpacing(0)
        self.attributes_widget.setLayout(self.attributes_layout)

        # filter
        self.attr_filter_layout = QtWidgets.QHBoxLayout()
        self.attr_filter_layout.setContentsMargins(0, 4, 0, 4)
        self.attributes_layout.addLayout(self.attr_filter_layout)
        self.attr_filter_field = QtWidgets.QLineEdit(parent=self)
        self.attr_filter_field.setObjectName('Attribute Filter')
        self.attr_filter_field.setPlaceholderText('Filter attributes')
        self.attr_filter_field.setClearButtonEnabled(True)
        self.attr_filter_field.setToolTip(
            'Show the attributes whose name or value has what you type in '
            'it, ignoring case. * stands for anything and commas separate '
            'more than one.')
        self.attr_filter_field.setFont(theme.font())
        theme.style(self.attr_filter_field, '''
            QLineEdit {
                background-color: {RAISED};
                border: 1px solid transparent;
                border-radius: 11px;
                padding: 2px 8px;
                color: {TEXT};
            }

            QLineEdit:hover {
                border: 1px solid {BORDER_STRONG};
            }

            QLineEdit:focus {
                border: 1px solid {ACCENT};
            }
            ''')
        self.attr_filter_field.textChanged.connect(self.filter_attrs)
        self.attr_filter_layout.addWidget(self.attr_filter_field)

        self.table_view = AttrsTableView(self)
        self.table_view.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table_view.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked)
        self.table_view.setSortingEnabled(True)
        self.table_view.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.table_view.customContextMenuRequested.connect(
            self.custom_context_menu)
        self.attributes_layout.addWidget(self.table_view, 1)

        self.attributes_layout.addStretch()

        # headers
        horizontal_header = self.table_view.horizontalHeader()
        horizontal_header.setSectionsMovable(True)
        horizontal_header.setStretchLastSection(True)
        header_dict = {COLUMNS.name: 'Name',
                       COLUMNS.value: 'Value',
                       COLUMNS.nxt_type: 'Type',
                       COLUMNS.source: 'Source',
                       COLUMNS.locality: 'Locality',
                       COLUMNS.comment: 'Comment'}
        self.header_names = COLUMNS.column_dict_to_list(header_dict)
        self.model = PropertyModel(graph_model=self.stage_model,
                                   node_path=self.node_path,
                                   view=self.table_view,
                                   headers=self.header_names,
                                   parent=self)
        self.model.open_graph.connect(
            lambda path: self.main_window.load_file(path))

        self.proxy_model = AttrFilterProxyModel()
        self.proxy_model.setSourceModel(self.model)

        self.table_view.setModel(self.proxy_model)
        self.table_view.verticalHeader().follow(self.proxy_model)
        self.table_view.selectionModel().selectionChanged.connect(
            self.set_selection)

        # add remove row
        self.property_options_layout = QtWidgets.QHBoxLayout()
        self.property_options_layout.setContentsMargins(10, 4, 10, 10)
        self.property_options_layout.setSpacing(8)
        self.properties_layout.addLayout(self.property_options_layout)
        self.property_options_layout.addStretch(10)


        # Add attr button
        self.add_attr_button = PixmapButton(
            icon=vector_icons.svg('plus', hover=vector_icons.LIGHT),
            size=10,
            parent=self.properties_frame,
            resize_signal=self.main_window.font_size_changed)
        self.add_attr_button.set_action(self.add_attr_action)
        self.property_options_layout.addWidget(self.add_attr_button)
        # Remove attr button
        self.remove_attr_button = PixmapButton(
            icon=vector_icons.svg('minus', hover=vector_icons.LIGHT),
            size=10,
            parent=self.properties_frame,
            resize_signal=self.main_window.font_size_changed)
        self.remove_attr_button.set_action(self.remove_attr_action)
        self.property_options_layout.addWidget(self.remove_attr_button)

        if not self.main_window.in_startup:
            self.update_styles()
            self.display_properties()

    @property
    def view(self):
        return self.main_window.view

    @property
    def resolved(self):
        return self.stage_model.data_state if self.stage_model else True

    def update_resolved(self):
        self.model.set_represented_node(node_path=self.node_path)

    def set_selection(self):
        indexes = [self.proxy_model.mapToSource(p) for p in self.table_view.selectedIndexes()]
        self.model.selected_indexes = indexes

    def set_stage_model(self, stage_model):
        super(PropertyEditor, self).set_stage_model(stage_model=stage_model)
        if self.stage_model:
            self.model.stage_model = self.stage_model
            self.set_represented_node()

    def set_stage_model_connections(self, model, connect):
        self.model_signal_connections = [
            (model.node_focus_changed, self.set_represented_node),
            (model.layer_lock_changed, self.handle_locking),
            (model.nodes_changed, self.handle_nodes_changed),
            (model.attrs_changed, self.handle_attrs_changed),
            (model.data_state_changed, self.update_resolved),
            (model.node_moved, self.handle_node_moved),
            (model.node_graphic_moved, self.handle_node_graphic_moved),
            (model.comp_layer_changed, self.set_represented_node),
            (model.target_layer_changed, self.set_represented_node),
        ]
        super(PropertyEditor, self).set_stage_model_connections(model,
                                                                connect)

    def on_stage_model_destroyed(self):
        super(PropertyEditor, self).on_stage_model_destroyed()
        self.properties_frame.hide()

    def handle_locking(self, *args):
        # TODO: Make it a user pref to lock the property editor when node is locked?
        # self.locked = self.stage_model.target_layer.get_locked()
        if self.locked:
            self.table_view.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        else:
            self.table_view.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked)
        # Read only
        self.name_label.setReadOnly(self.locked)
        self.instance_field.setReadOnly(self.locked)
        self.execute_field.setReadOnly(self.locked)
        self.child_order_field.setReadOnly(self.locked)
        self.positionX_field.setReadOnly(self.locked)
        self.positionY_field.setReadOnly(self.locked)
        self.comment_field.setReadOnly(self.locked)
        # Enable/Disable
        self.revert_instance_button.setEnabled(not self.locked)
        self.revert_exec_source_button.setEnabled(not self.locked)
        self.revert_child_order_button.setEnabled(not self.locked)
        self.enabled_checkbox.setEnabled(not self.locked)
        self.revert_enabled_button.setEnabled(not self.locked)
        self.revert_comment_button.setEnabled(not self.locked)
        self.add_attr_button.setEnabled(not self.locked)
        self.remove_attr_button.setEnabled(not self.locked)
        # Actions
        for action in self.authoring_actions.actions() + self._actions.actions() + self.comment_actions.actions():
            action.setEnabled(not self.locked)

    def handle_nodes_changed(self, nodes):
        if self.node_path in nodes:
            self.set_represented_node()

    def handle_attrs_changed(self, attr_paths):
        for path in attr_paths:
            if self.node_path == nxt_path.node_path_from_attr_path(path):
                self.set_represented_node()
                return

    def handle_node_moved(self, node_path):
        if node_path == self.node_path:
            self.node_pos = self.stage_model.get_node_pos(node_path)
            self.update_properties()

    def handle_node_graphic_moved(self, node_path, pos):
        """Follow the node in the position fields while it is dragged.

        Only the fields change: the move is set, as one undo, when the
        drag ends, and node_moved brings that in as usual.
        """
        if node_path != self.node_path:
            return
        for field, value in ((self.positionX_field, pos[0]),
                             (self.positionY_field, pos[1])):
            if field.hasFocus():
                # Being typed in, so leave what is being typed alone.
                continue
            blocked = field.blockSignals(True)
            field.setValue(int(round(value)))
            field.blockSignals(blocked)

    def set_represented_node(self):
        self.node_path = self.stage_model.node_focus
        if not self.node_path:
            self.clear()
            self.properties_frame.hide()
            return
        self.properties_frame.show()
        if self.user_sort_pref:
            order_str = self.user_sort_pref['order']
            if order_str == 'AscendingOrder':
                order = QtCore.Qt.AscendingOrder
            else:
                order = QtCore.Qt.DescendingOrder
            col = self.user_sort_pref['column']
            if self.model.rowCount(self):
                self.table_view.horizontalHeader().blockSignals(True)
                self.table_view.horizontalHeader().setSortIndicator(col, order)
                self.table_view.horizontalHeader().blockSignals(False)

        self.node_name = nxt_path.node_name_from_node_path(self.node_path)
        if not self.node_name:
            self.clear()
            return
        disp_layer = self.stage_model.comp_layer
        node_path = self.node_path
        # The path fields' completions are filled when they get focus,
        # rather than for every node selected: see update_path_completions.

        # set node data
        if self.stage_model.data_state != DATA_STATE.RAW:
            expand = True
        else:
            expand = False
        self.node_instance = self.stage_model.get_node_instance_path(node_path,
                                                                     disp_layer,
                                                                     expand)
        self.node_inst_source = self.stage_model.get_node_attr_source(node_path,
                                                                      INTERNAL_ATTRS.INSTANCE_PATH,
                                                                      disp_layer)
        inst_layers = self.stage_model.get_layers_with_opinion(self.node_path,
                                                               INTERNAL_ATTRS.INSTANCE_PATH)
        self.inst_layer_colors = self.stage_model.get_layer_colors(inst_layers)
        self.node_pos = self.stage_model.get_node_pos(self.node_path)
        self.node_comment = self.stage_model.get_node_comment(self.node_path,
                                                              disp_layer)
        self.node_comment_source = self.stage_model.get_node_attr_source(node_path,
                                                                         INTERNAL_ATTRS.COMMENT,
                                                                         disp_layer)
        comment_layers = self.stage_model.get_layers_with_opinion(self.node_path,
                                                                  INTERNAL_ATTRS.COMMENT)
        self.comment_layer_colors = self.stage_model.get_layer_colors(comment_layers)
        self.node_execute = self.stage_model.get_node_exec_in(node_path,
                                                              disp_layer)
        self.node_exec_source = self.stage_model.get_node_attr_source(node_path,
                                                                      INTERNAL_ATTRS.EXECUTE_IN,
                                                                      disp_layer)
        exec_layers = self.stage_model.get_layers_with_opinion(self.node_path,
                                                             INTERNAL_ATTRS.EXECUTE_IN)
        self.exec_layer_colors = self.stage_model.get_layer_colors(exec_layers)

        self.node_enabled = self.stage_model.get_node_enabled(self.node_path)
        enabled_layers = self.stage_model.get_layers_with_opinion(self.node_path,
                                                                  INTERNAL_ATTRS.ENABLED)
        self.enabled_layer_colors = self.stage_model.get_layer_colors(enabled_layers)
        self.node_child_order = self.stage_model.get_node_child_order(node_path,
                                                                      disp_layer)
        co_layers = self.stage_model.get_layers_with_opinion(self.node_path,
                                                             INTERNAL_ATTRS.CHILD_ORDER)
        self.co_layer_colors = self.stage_model.get_layer_colors(co_layers)

        # update general
        self.update_name()
        self.update_properties()
        self.update_styles()
        self.display_properties()

        # update attribute model
        self.model.set_represented_node(node_path=self.node_path)
        self.handle_locking()

    def update_path_completions(self):
        """Fill the instance and exec input fields' completers with node
        paths, from the same source as ${/ in the code editor. A node can
        instance any node but itself, and its exec input can be any other
        root node. Called when either field gets focus, so the list is as
        the graph is then and selecting nodes never waits on it."""
        if not self.stage_model or not self.node_path:
            return
        try:
            paths = code_completion.node_paths(self.stage_model)
        except Exception:
            logger.debug('No node paths to complete', exc_info=True)
            return
        others = [path for path in paths if path != self.node_path]
        self.instance_field_model.setStringList(others)
        roots = [path for path in others
                 if nxt_path.get_root_path(path) == path]
        self.execute_field_model.setStringList(roots)

    def focus_execute_field(self, in_focus):
        # Nodes may have come and gone since this node was shown.
        if in_focus:
            self.update_path_completions()

    def view_instance_node(self):
        instance_path = self.instance_field.text()
        if instance_path:
            self.stage_model.select_and_frame(instance_path)

    def focus_instance_field(self, in_focus):
        """Ensures the path is not expanded when the instance field gains
        focus. Listens to the custom focus signal.
        :param in_focus: bool
        :return: None
        """
        expand = not in_focus
        if self.instance_field.has_focus:
            return
        if in_focus:
            # Nodes may have come and gone since this node was shown.
            self.update_path_completions()
            layer = self.stage_model.target_layer
        else:
            layer = self.stage_model.comp_layer
        path = self.stage_model.get_node_instance_path(self.node_path, layer,
                                                       expand=expand)
        if not path:
            layer = self.stage_model.comp_layer
            comp_path = self.stage_model.get_node_instance_path(self.node_path,
                                                                layer,
                                                                expand=expand)
            if comp_path != path:
                path = comp_path
        if in_focus:
            self.instance_field.focus_in_val = path
        else:
            self.instance_field.focus_in_val = ''
        self.instance_field.setText(path)

    def update_properties(self):
        self.name_label.setText(self.node_name)
        self.path_field.setText(self.node_path)
        self.instance_field.setText(self.node_instance)
        self.instance_opinions.layer_colors = self.inst_layer_colors
        self.positionX_field.setValue(self.node_pos[0])
        self.positionY_field.setValue(self.node_pos[1])
        self.comment_field.setText(self.node_comment)
        self.comment_opinions.layer_colors = self.comment_layer_colors
        self.execute_field.setText(self.node_execute)
        self.execute_opinions.layer_colors = self.exec_layer_colors
        old_signal_state = self.enabled_checkbox.blockSignals(True)
        if self.node_enabled:
            check_box_state = QtCore.Qt.Checked
        else:
            check_box_state = QtCore.Qt.Unchecked
        self.enabled_checkbox.setCheckState(check_box_state)
        self.enabled_checkbox.blockSignals(old_signal_state)
        self.enabled_opinions.layer_colors = self.enabled_layer_colors
        self.child_order_field.setText(' '.join(self.node_child_order))
        self.child_order_opinions.layer_colors = self.co_layer_colors

    def update_styles(self):
        if not self.stage_model or not self.node_path:
            return

        # get colors
        tgt_layer_color = self.stage_model.get_layer_color(
            self.stage_model.target_layer) or 'transparent'

        # style position widgets
        top_layer_color = self.stage_model.get_layer_color(
            self.stage_model.top_layer) or 'transparent'
        pos_style = '''
                    QAbstractSpinBox {
                        background-color: {SUNKEN};
                        border: 1px solid transparent;
                        color: {TEXT};
                        padding-top: 2px;
                        padding-bottom: 2px;
                        padding-left: 0px;
                        padding-right: 0px;
                        border-radius: 11px;
                    }

                    QAbstractSpinBox:hover {
                        border: 1px solid %s;
                    }

                    QAbstractSpinBox:focus {
                        border: 2px solid %s;
                    }

                    QAbstractSpinBox:up-button {
                        border-left: 0px solid {BORDER};
                        padding-right: 6px;
                        padding-top: 3px;
                    }

                    QAbstractSpinBox:down-button {
                        border-left: 0px solid {BORDER};
                        padding-right: 6px;
                        padding-bottom: 3px;
                    }
                    ''' % (top_layer_color, top_layer_color)
        theme.style(self.positionX_field, pos_style)
        theme.style(self.positionY_field, pos_style)

        errors = self.stage_model.get_node_error(self.node_path,
                                                 self.stage_model.comp_layer)

        # The fields above the attributes show the layer their value
        # comes from as the rows below do: their text in its color, or,
        # with neutral_text, plain text and a chip of the color.
        # An empty field has no value, so no layer to show.
        fields = ((self.execute_field, NODE_ERRORS.EXEC,
                   self.node_execute and self.node_exec_source[0]),
                  (self.instance_field, NODE_ERRORS.INSTANCE,
                   self.node_instance and self.node_inst_source[0]),
                  (self.child_order_field, NODE_ERRORS.ORPHANS, None),
                  (self.comment_field, None,
                   self.node_comment and self.node_comment_source[0]))
        neutral = neutral_text()
        for field, error, layer in fields:
            background = '{SUNKEN}'
            if error is not None and error in errors:
                background = colors.ERROR.getRgb()
            layer_color = None
            if layer:
                layer_color = self.stage_model.get_layer_color(layer)
            text = '{TEXT}' if neutral else layer_color or '{TEXT}'
            theme.style(field, line_edit_style_factory(
                text, tgt_layer_color, background,
                chip_color=layer_color if neutral else None))

    def display_properties(self):
        # display properties if the node path is valid
        if not self.node_path or not self.stage_model:
            self.properties_frame.hide()
        elif self.properties_frame.isHidden():
            self.properties_frame.show()

        # display properties if the node is a root node
        if self.stage_model:
            is_world = self.node_path == nxt_path.WORLD
            is_top = self.stage_model.is_top_node(self.node_path)
            self.name_label.setEnabled(not is_world)
            self.name_edit_button.setVisible(not is_world)

            self.instance_label.setVisible(not is_world)
            self.instance_field.setVisible(not is_world)
            self.locate_instance_button.setVisible(not is_world)
            self.revert_instance_button.setVisible(not is_world)
            self.instance_opinions.setVisible(not is_world)

            self.execute_field.setVisible(is_top)
            self.execute_label.setVisible(is_top)
            self.revert_exec_source_button.setVisible(is_top)
            self.execute_opinions.setVisible(not is_world)


            self.child_order_label.setVisible(not is_world)
            self.child_order_field.setVisible(not is_world)
            self.revert_child_order_button.setVisible(not is_world)
            self.child_order_opinions.setVisible(not is_world)

            self.position_label.setVisible(is_top)
            self.positionX_field.setVisible(is_top)
            self.positionY_field.setVisible(is_top)

            self.enabled_checkbox.setVisible(not is_world)
            self.enabled_checkbox_label.setVisible(not is_world)
            self.revert_enabled_button.setVisible(not is_world)
            self.enabled_opinions.setVisible(not is_world)

    def edit_name(self, new_name):
        self.stage_model.set_node_name(self.node_path, new_name, self.stage_model.target_layer)
        self.node_name = nxt_path.node_name_from_node_path(self.node_path)
        self.update_name()

    def update_name(self):
        self.name_label.setText(self.node_name)

    def edit_instance(self):
        comp_layer = self.stage_model.comp_layer
        target_layer = self.stage_model.target_layer
        if self.stage_model.node_exists(self.node_path, target_layer):
            lookup_layer = target_layer
        else:
            lookup_layer = comp_layer
        cur_inst_path = self.stage_model.get_node_instance_path(self.node_path,
                                                                lookup_layer,
                                                                expand=False)
        cur_inst_path = str(self.instance_field.focus_in_val)
        instance_path = str(self.instance_field.text())
        if (not cur_inst_path and not instance_path
                or cur_inst_path == instance_path):
            # I want to use .isModified() but the completer doesn't count and
            # a modification, I think it internally uses setText - Lucas 2020
            return
        if instance_path is not None:
            self.stage_model.set_node_instance(self.node_path, instance_path,
                                               target_layer)
        elif cur_inst_path is not None:
            self.stage_model.revert_node_instance(self.node_path, target_layer)
        self.update_styles()
        cur_inst_path = self.stage_model.get_node_instance_path(self.node_path,
                                                                comp_layer,
                                                                expand=False)
        self.instance_field.clearFocus()
        self.instance_field.setText(cur_inst_path)

    def edit_exec_source(self):
        comp_layer = self.stage_model.comp_layer
        target_layer = self.stage_model.target_layer
        cur_exec_path = self.stage_model.get_node_exec_in(self.node_path,
                                                          comp_layer)
        source = str(self.execute_field.text())
        if not cur_exec_path and not source or cur_exec_path == source:
            # I want to use .isModified() but the completer doesn't count and
            # a modification, I think it internally uses setText - Lucas 2020
            return
        self.stage_model.set_node_exec_in(self.node_path, source, target_layer)
        real_exec_path = self.stage_model.get_node_exec_in(self.node_path,
                                                           comp_layer)
        self.execute_field.setText(real_exec_path)
        self.update_styles()

    def remove_exec_source(self):
        self.stage_model.set_node_exec_in(self.node_path, None,
                                          self.stage_model.target_layer)

    def accept_edit_child_order(self):
        child_order = self.child_order_field.text().split()
        if self.stage_model:
            self.stage_model.set_node_child_order(self.node_path, child_order)
            self.node_child_order = self.stage_model.get_node_child_order(self.node_path, self.stage_model.comp_layer)
            self.update_properties()

    def cancel_edit_child_order(self):
        self.child_order_field.clearFocus()
        self.update_properties()

    def revert_child_order(self):
        if self.stage_model:
            self.stage_model.revert_child_order(node_path=self.node_path)

    def toggle_node_enabled(self):
        if self.stage_model:
            button_state = True if self.enabled_checkbox.checkState() == \
                                   QtCore.Qt.Checked else False
            self.stage_model.set_node_enabled(self.node_path, button_state)
            return

    def revert_node_enabled(self):
        if self.stage_model:
            self.stage_model.revert_node_enabled(self.node_path)

    def positioned_nodes(self):
        """The nodes the position fields move: every selected root node,
        and the node shown here whether it is selected or not. Only root
        nodes have a position of their own.

        :rtype: list
        """
        node_paths = [self.node_path]
        for node_path in self.stage_model.get_selected_nodes():
            if node_path not in node_paths:
                node_paths.append(node_path)
        return [path for path in node_paths
                if nxt_path.get_root_path(path) == path]

    def edit_position(self, axis):
        """A value was typed in one of the position fields. Every selected
        node goes to it on that axis and keeps where it is on the other,
        as one undo.

        :param axis: 0 for x, 1 for y
        :type axis: int
        """
        if self.locked:
            return
        if not self.node_path or not self.stage_model.node_exists(self.node_path, self.stage_model.comp_layer):
            self.clear()
            return
        field = (self.positionX_field, self.positionY_field)[axis]
        value = field.value()
        node_positions = {}
        for node_path in self.positioned_nodes():
            pos = list(self.stage_model.get_node_pos(node_path))
            if pos[axis] == value:
                continue
            pos[axis] = value
            node_positions[node_path] = pos
        if node_positions:
            self.stage_model.set_nodes_pos(node_positions)

    def step_position(self, axis, delta):
        """A position field's arrows, arrow keys or the mouse wheel moved
        it by delta. Every selected node moves by the same amount on that
        axis, as one undo, so they keep their places relative to each
        other.

        :param axis: 0 for x, 1 for y
        :type axis: int
        :param delta: how far the field moved
        :type delta: int
        """
        if self.locked:
            return
        if not self.node_path or not self.stage_model.node_exists(self.node_path, self.stage_model.comp_layer):
            self.clear()
            return
        node_positions = {}
        for node_path in self.positioned_nodes():
            pos = list(self.stage_model.get_node_pos(node_path))
            pos[axis] += delta
            node_positions[node_path] = pos
        if node_positions:
            self.stage_model.set_nodes_pos(node_positions)

    def accept_edit_comment(self):
        comment = self.comment_field.toPlainText()
        if self.stage_model:
            if (not comment and not self.node_comment
                    or comment == self.node_comment):
                return
            self.stage_model.set_node_comment(self.node_path, comment, self.stage_model.target_layer)
            self.node_comment = self.stage_model.get_node_comment(self.node_path, self.stage_model.comp_layer)
            self.update_properties()

    def cancel_edit_comment(self):
        self.comment_field.blockSignals(True)
        self.comment_field.clearFocus()
        self.comment_field.blockSignals(False)
        self.update_properties()

    def remove_comment(self):
        if self.stage_model:
            self.stage_model.set_node_comment(node_path=self.node_path,
                                              comment=None,
                                              layer=self.stage_model.target_layer)

    def add_attr(self):
        if self.node_path:
            self.stage_model.add_node_attr(node_path=self.node_path,
                                           layer=self.stage_model.target_layer)

    def filter_attrs(self, text=None):
        """Show only the attributes matching text, see
        AttrFilterProxyModel. The filter stays as other nodes are shown, to
        look at the same attributes on each of them."""
        if text is None:
            text = self.attr_filter_field.text()
        self.proxy_model.set_filter_text(text)

    def show_attr(self, attr_name):
        """Bring the editor forward with the attribute's row selected and
        in view, clearing a filter that hides it."""
        rows = [row for row, data in enumerate(self.model.get_data())
                if data and data[0] == attr_name]
        if not rows:
            return
        source = self.model.index(rows[0], 0)
        index = self.proxy_model.mapFromSource(source)
        if not index.isValid() and self.attr_filter_field.text():
            self.attr_filter_field.clear()
            self.filter_attrs('')
            index = self.proxy_model.mapFromSource(source)
        if not index.isValid():
            return
        self.show()
        self.raise_()
        self.table_view.selectRow(index.row())
        self.table_view.scrollTo(index)

    def get_selected_attr_names(self):
        selection = self.table_view.selectedIndexes()
        attr_names = set()
        for index in selection:
            proxy_index = self.proxy_model.mapToSource(index)
            target_row = proxy_index.row()
            attr_names.add(self.model.get_data()[target_row][0])
        return attr_names

    def remove_selected_attrs(self):
        for attr_name in self.get_selected_attr_names():
            self.stage_model.delete_node_attr(node_path=self.node_path,
                                              attr_name=attr_name)

    def get_selected_attr_names_in_order(self):
        """The selected attributes' names, top to bottom as the table
        shows them.

        :rtype: list
        """
        rows = set()
        for index in self.table_view.selectedIndexes():
            rows.add(index.row())
        names = []
        data = self.model.get_data()
        for row in sorted(rows):
            source_row = self.proxy_model.mapToSource(
                self.proxy_model.index(row, COLUMNS.name)).row()
            try:
                name = data[source_row][COLUMNS.name]
            except IndexError:
                continue
            if name and name not in names:
                names.append(name)
        return names

    def copy_attrs(self):
        """Copy the selected attributes, see StageModel.copy_attrs."""
        if not self.stage_model or not self.node_path:
            return
        attr_names = self.get_selected_attr_names_in_order()
        if attr_names:
            self.stage_model.copy_attrs(self.node_path, attr_names)

    def paste_attrs(self):
        """Paste copied attributes onto the selected nodes, or onto the
        node shown here when none are selected, see
        StageModel.paste_attrs."""
        if not self.stage_model:
            return
        node_paths = self.stage_model.get_selected_nodes()
        if not node_paths and self.node_path:
            node_paths = [self.node_path]
        self.stage_model.paste_attrs(node_paths)

    def copy_selected_attrs(self, data_state):
        attr_names = self.get_selected_attr_names()
        self.stage_model.copy_attrs_val(self.node_path, attr_names, data_state)

    def clear(self):
        # clear data
        self.node_path = str()
        self.node_instance = str()
        self.node_name = str()
        self.node_pos = (float(), float())
        self.node_comment = ''
        self.node_attr_names = list()

        # update general
        self.update_name()
        self.update_properties()
        self.display_properties()

        # update attribute model
        self.model.set_represented_node(node_path=self.node_path)

    def localize_inst_path(self):
        self.instance_field.blockSignals(True)
        self.stage_model.localize_node_instance(self.node_path)
        self.instance_field.blockSignals(False)

    def revert_inst_path(self):
        self.instance_field.blockSignals(True)
        comp_layer = self.stage_model.comp_layer
        cur_inst_path = self.stage_model.get_node_instance_path(self.node_path,
                                                                comp_layer,
                                                                expand=False)
        if cur_inst_path is not None:
            self.stage_model.revert_node_instance(self.node_path)
        self.instance_field.blockSignals(False)

    def localize_exec_path(self):
        self.execute_field.blockSignals(True)
        self.stage_model.localize_node_in_exec_source(self.node_path)
        self.execute_field.blockSignals(False)

    def revert_exec_path(self):
        self.execute_field.blockSignals(True)
        comp_layer = self.stage_model.comp_layer
        cur_inst_path = self.stage_model.get_node_exec_in(self.node_path,
                                                          comp_layer)
        if cur_inst_path:
            self.stage_model.set_node_exec_in(self.node_path, None)
        self.execute_field.blockSignals(False)

    def localize_attrs(self):
        data = self.model._data
        path = self.node_path
        attr_names = list()
        for index in self.model.selected_indexes:
            attr_names.append(data[index.row()][0])
        self.stage_model.localize_node_attrs(path, attr_names)

    def revert_attrs(self):
        data = self.model._data
        path = self.node_path
        attr_names = list()
        for index in self.model.selected_indexes:
            attr_names.append(data[index.row()][0])
        self.stage_model.revert_node_attrs(path, attr_names)

    def custom_context_menu(self, pos):
        index = self.table_view.indexAt(pos)
        if not index.isValid:
            return
        proxy_index = QtCore.QPersistentModelIndex(index)
        index = self.proxy_model.mapToSource(index)
        name = index.sibling(index.row(), COLUMNS.name).data()
        if index.column() != COLUMNS.source:
            try:
                locality = self.model._data[index.row()][COLUMNS.locality]
            except IndexError:
                locality = None
            menu = QtWidgets.QMenu(self)
            menu.addAction(self.add_attr_action)
            # A sub-graph's parameter is not on the node to remove.
            if index.row() != -1 and locality != LOCALITIES.sub_graph:
                menu.addAction(self.remove_attr_action)
                menu.addSeparator()
                menu.addAction(self.localize_attr_action)
                path = self.node_path
                hist_func = self.stage_model.get_historical_opinions
                if locality == LOCALITIES.local and hist_func(path, name):
                    menu.addAction(self.revert_attr_action)
            # The attribute's history, as its source's menu has it and the
            # instance field's menu has the instance's.
            if index.row() != -1 and index.column() == COLUMNS.name:
                menu.addMenu(opinions_menu(menu, self.stage_model,
                                           self.node_path, name))
            menu.addSeparator()
            if index.row() != -1:
                menu.addAction(self.copy_attrs_action)
            if self.stage_model.get_clipboard_attrs():
                menu.addAction(self.paste_attrs_action)
            if index.column() == COLUMNS.value:
                delegate = self.table_view.value_delegate
                if (index.row() != -1 and not self.locked and
                        delegate.has_own_editor(proxy_index)):
                    menu.addSeparator()
                    menu.addAction('Edit as Text',
                                   partial(self.edit_value_as_text,
                                           proxy_index))
                menu.addSeparator()
                menu.addAction(self.copy_raw_action)
                menu.addAction(self.copy_resolved_action)
                menu.addAction(self.copy_cached_action)
        else:
            menu = HistoricalContextMenu(self, self.node_path, name,
                                         self.stage_model)
        menu.popup(QtGui.QCursor.pos())

    def edit_value_as_text(self, index):
        """Edit the value at index, of the table's own model, in a field
        to type in, whatever its type has for an editor. It is how a list
        gets a token in it, or stops being a list."""
        if self.locked or not index.isValid():
            return
        delegate = self.table_view.value_delegate
        delegate.as_text = True
        try:
            self.table_view.edit(QtCore.QModelIndex(index))
        finally:
            delegate.as_text = False

    def reset_action_enabled(self, actions):
        if self.locked:
            return
        for action in actions:
            action.setEnabled(True)

    def instance_context_menu(self):
        self.instance_field.clearFocus()
        l_inst = self.instance_field
        menu = vector_icons.dress_standard_menu(
            QtWidgets.QLineEdit.createStandardContextMenu(l_inst))
        menu.addAction(self.localize_inst_path_action)
        menu.addAction(self._actions.revert_inst_path_action)
        if not l_inst.text():
            self.localize_inst_path_action.setEnabled(False)
        link_to = HistoricalContextMenu.LINKS.SOURCE
        historical_menu = HistoricalContextMenu(self, self.node_path,
                                                INTERNAL_ATTRS.INSTANCE_PATH,
                                                self.stage_model,
                                                truncate_left=True,
                                                link_to=link_to)
        menu.addMenu(historical_menu)

        menu.popup(QtGui.QCursor.pos())
        menu.aboutToHide.connect(partial(self.reset_action_enabled,
                                         menu.actions()))

    def exec_context_menu(self):
        self.execute_field.clearFocus()
        l_exec = self.execute_field
        menu = vector_icons.dress_standard_menu(
            QtWidgets.QLineEdit.createStandardContextMenu(l_exec))
        menu.addAction(self.localize_exec_path_action)
        menu.addAction(self.revert_exec_path_action)
        layer, src_path = self.stage_model.get_node_attr_source(self.node_path,
                                                                INTERNAL_ATTRS.EXECUTE_IN,
                                                                self.stage_model.comp_layer)
        tgt_path = self.stage_model.target_layer.real_path
        exec_is_path_local = (src_path == self.node_path) and (layer == tgt_path)
        self.localize_exec_path_action.setEnabled(not exec_is_path_local and not self.locked)
        self.revert_exec_path_action.setEnabled(exec_is_path_local and not self.locked)
        link_to = HistoricalContextMenu.LINKS.SOURCE
        historical_menu = HistoricalContextMenu(self, self.node_path,
                                                INTERNAL_ATTRS.EXECUTE_IN,
                                                self.stage_model,
                                                truncate_left=True,
                                                link_to=link_to)
        menu.addMenu(historical_menu)
        menu.popup(QtGui.QCursor.pos())
        menu.aboutToHide.connect(partial(self.reset_action_enabled,
                                         menu.actions()))


def refresh_neutral_text(editor):
    """Redraw editor's table and fields after neutral_text, or how values
    are edited, changed."""
    editor.update_styles()
    table = editor.table_view
    table.viewport().update()
    header = table.verticalHeader()
    if hasattr(header, 'refresh_colors'):
        header.refresh_colors()
    header.viewport().update()


# The color of the layer a row's value comes from.
LAYER_COLOR_ROLE = QtCore.Qt.UserRole + 10
# The text a value is edited as by its type, see PropertyModel.typed_text.
TYPED_ROLE = QtCore.Qt.UserRole + 11
# Every node and layer that sets a row's attribute, see
# StageModel.attr_opinions.
OPINIONS_ROLE = QtCore.Qt.UserRole + 12


class PropertyModel(QtCore.QAbstractTableModel):
    """Property Editor model"""
    # A sub-graph's parameter's source was clicked: the graph to open.
    open_graph = QtCore.Signal(str)
    # The roles data answers.
    ROLES = (QtCore.Qt.DisplayRole, QtCore.Qt.EditRole,
             QtCore.Qt.ToolTipRole, QtCore.Qt.BackgroundRole,
             QtCore.Qt.ForegroundRole, QtCore.Qt.FontRole, LAYER_COLOR_ROLE,
             QtCore.Qt.CheckStateRole, TYPED_ROLE, OPINIONS_ROLE)
    SELECT_FLAGS = QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
    EDIT_FLAGS = SELECT_FLAGS | QtCore.Qt.ItemIsEditable
    NO_FLAGS = QtCore.Qt.NoItemFlags

    def __init__(self, parent=None, graph_model=None, node_path=None, view=None, headers=None):
        """Initialize the data structure and get header labels.

        Data Structure
        ##############
        attributes:
            <attributeName>:
                cached_value: <value>
                dirty: <bool>
                type: <value>
                value: <value>
                runtime: <bool>

        :param graph_model:
        :param parent:
        """
        super(PropertyModel, self).__init__()

        # incoming data
        self.parent = parent
        self.stage_model = graph_model
        self.node_path = node_path
        self.view = view
        self.headers = headers

        # local attributes
        self.node_attr_names = []
        self.node_attr_draw_details = {}
        self.attr_data = []
        self.attr_data_resolved = []
        self.attr_data_cached = []
        # {attr name: (type in the graph, type once run)} for attributes
        # running the graph left a different type, in the Cached view.
        self.attr_type_changes = {}
        self.selected_indexes = []
        self.horizontal_header = self.view.horizontalHeader()
        self.state = None
        self.horizontal_header.sortIndicatorChanged.connect(self.save_state)
        self.horizontal_header.sectionResized.connect(self.save_state)
        # set default data
        self._data = [[]]

    @property
    def resolved(self):
        return self.stage_model.data_state

    def set_represented_node(self, node_path=None):
        """Sends node data for selected node to the model.

        :param node_path:
        :return:
        """
        comp_layer = self.stage_model.comp_layer
        stage_model = self.stage_model
        self.node_path = node_path
        if not self.node_path or not stage_model.node_exists(node_path,
                                                             comp_layer):
            self.clear()
            return

        # get attribute model data
        local_attrs = stage_model.get_node_local_attr_names(node_path,
                                                            comp_layer)
        local_attrs = sorted(local_attrs)
        parent_attrs = stage_model.get_node_inherited_attr_names(node_path,
                                                                 comp_layer)
        parent_attrs = sorted(parent_attrs)
        inst_attrs = stage_model.get_node_instanced_attr_names(node_path,
                                                               comp_layer)
        inst_attrs = sorted(inst_attrs)
        self.node_attr_names = []
        for attr_list in (local_attrs, parent_attrs, inst_attrs):
            for attr in attr_list:
                if attr not in self.node_attr_names:
                    self.node_attr_names += [attr]
        cached_attrs = stage_model.get_cached_attr_names(node_path)
        if stage_model.data_state == DATA_STATE.CACHED:
            for attr_name in cached_attrs:
                if attr_name not in self.node_attr_names:
                    self.node_attr_names += [attr_name]
        self.attr_data = []
        self.attr_data_resolved = []
        self.attr_data_cached = []
        self.attr_type_changes = {}
        for attr_name in self.node_attr_names:
            # get cached data
            cached = DATA_STATE.CACHED
            attr_cached = stage_model.get_node_attr_value(self.node_path,
                                                          attr_name,
                                                          data_state=cached,
                                                          as_string=True)
            self.attr_data_cached += [shorten_cached(attr_cached)]
            # get resolved data
            resolved = DATA_STATE.RESOLVED
            resolved_val = stage_model.get_node_attr_value(node_path,
                                                           attr_name,
                                                           comp_layer,
                                                           data_state=resolved)
            self.attr_data_resolved += [resolved_val]

            # Get locality
            if attr_name in local_attrs:
                locality = LOCALITIES.local
            elif attr_name in parent_attrs:
                locality = LOCALITIES.inherited
            elif attr_name in inst_attrs:
                locality = LOCALITIES.instanced
            elif attr_name in cached_attrs:
                locality = LOCALITIES.code
            # get raw data
            raw = DATA_STATE.RAW
            attr_value = stage_model.get_node_attr_value(node_path, attr_name,
                                                         comp_layer,
                                                         data_state=raw,
                                                         as_string=True)
            type_layer = comp_layer
            if (stage_model.data_state == DATA_STATE.CACHED and
                stage_model.current_rt_layer):
                type_layer = stage_model.current_rt_layer.cache_layer
            attr_type = stage_model.get_node_attr_type(node_path, attr_name,
                                                       type_layer)
            # A compute can leave an attribute a different type than the
            # graph gives it, a list where it was a string say. Attributes
            # the compute made itself have no type in the graph to compare.
            if (type_layer is not comp_layer and
                    attr_name in cached_attrs and
                    locality != LOCALITIES.code):
                comp_type = stage_model.get_node_attr_type(node_path,
                                                           attr_name,
                                                           comp_layer)
                if comp_type and attr_type and comp_type != attr_type:
                    self.attr_type_changes[attr_name] = (comp_type,
                                                         attr_type)
            if locality == LOCALITIES.code:
                attr_source = node_path
            else:
                attr_source = stage_model.get_node_attr_source_path(node_path,
                                                                    attr_name,
                                                                    comp_layer)
            attr_comment = stage_model.get_node_attr_comment(node_path,
                                                             attr_name,
                                                             comp_layer)
            # add data row
            row_dict = {COLUMNS.name: attr_name,
                        COLUMNS.value: attr_value,
                        COLUMNS.nxt_type: attr_type,
                        COLUMNS.source: attr_source,
                        COLUMNS.locality: locality,
                        COLUMNS.comment: attr_comment}
            row_data = COLUMNS.column_dict_to_list(row_dict)
            self.attr_data += [row_data]

            # get draw details for this attr
            color = stage_model.get_node_attr_color(node_path, attr_name,
                                                    comp_layer)
            self.node_attr_draw_details[attr_name] = {'color': color}
        self.add_sub_graph_rows()

        # set model data
        self.horizontal_header.sortIndicatorChanged.disconnect(self.save_state)
        self.horizontal_header.sectionResized.disconnect(self.save_state)
        self.beginResetModel()
        self._data = self.attr_data if self.attr_data else [[]]
        self.endResetModel()
        self.horizontal_header.sortIndicatorChanged.connect(self.save_state)
        self.horizontal_header.sectionResized.connect(self.save_state)

        # header settings
        # TODO Why on earth is the model touching the view like this?
        if self.attr_data:
            self.horizontal_header.setSectionResizeMode(COLUMNS.name,
                                                        QtWidgets.QHeaderView.Interactive)
            self.horizontal_header.setSectionResizeMode(COLUMNS.value,
                                                        QtWidgets.QHeaderView.Interactive)
            self.horizontal_header.setSectionResizeMode(COLUMNS.nxt_type,
                                                        QtWidgets.QHeaderView.Fixed)
            self.horizontal_header.setSectionResizeMode(COLUMNS.source,
                                                        QtWidgets.QHeaderView.Interactive)
            self.horizontal_header.setSectionResizeMode(COLUMNS.locality,
                                                        QtWidgets.QHeaderView.Interactive)
            self.horizontal_header.setSectionResizeMode(COLUMNS.comment,
                                                        QtWidgets.QHeaderView.Interactive)
            self.horizontal_header.setSortIndicatorShown(True)

            # column widths
            if self.state:
                if sys.version_info[0] > 2 and isinstance(self.state, str):
                    self.state = bytes(self.state, 'utf-8')
                try:
                    self.horizontal_header.restoreState(self.state)
                except TypeError:
                    logger.error('Corrupted property editor pref!')
                    self.state = ''
            self.view.resizeColumnToContents(COLUMNS.nxt_type)

    def get_data(self):
        return self._data

    def clear(self):
        self.beginResetModel()
        self._data = [[]]
        self.endResetModel()

    def save_state(self):
        self.state = self.horizontal_header.saveState()
        col = self.horizontal_header.sortIndicatorSection()
        order = self.horizontal_header.sortIndicatorOrder().name
        state = {'column': int(col),
                 'order':  str(order)}
        if state == self.parent.user_sort_pref:
            return
        user_dir.user_prefs[self.parent.PREF_KEY] = state
        self.parent.user_sort_pref = state

    def add_sub_graph_rows(self):
        """Rows for the parameters of the graph this node runs, if it is
        a sub-graph node, that it does not set itself: its world node's
        attrs. Setting one's value sets it on the node, to give the graph.
        """
        stage_model = self.stage_model
        graph = sub_graphs.graph_path(stage_model, self.node_path)
        if not graph:
            return
        # Drawn in the color of what names the graph.
        color = stage_model.get_node_attr_color(
            self.node_path, sub_graphs.GRAPH_PATH_ATTR,
            stage_model.comp_layer)
        for name, (value, comment) in sorted(
                sub_graphs.world_attrs(graph).items()):
            if name in self.node_attr_names:
                continue
            self.node_attr_names += [name]
            text = '' if value is None else str(value)
            self.attr_data_cached += ['']
            self.attr_data_resolved += [value]
            row_dict = {COLUMNS.name: name,
                        COLUMNS.value: text,
                        COLUMNS.nxt_type: determine_nxt_type(value),
                        COLUMNS.source: graph,
                        COLUMNS.locality: LOCALITIES.sub_graph,
                        COLUMNS.comment: comment}
            self.attr_data += [COLUMNS.column_dict_to_list(row_dict)]
            self.node_attr_draw_details[name] = {'color': color}

    def is_sub_graph_row(self, row):
        try:
            return (self._data[row][COLUMNS.locality] ==
                    LOCALITIES.sub_graph)
        except IndexError:
            return False

    def setData(self, index, value, role=None):
        if not index.isValid:
            return False

        row = index.row()
        column = index.column()
        if self.is_sub_graph_row(row):
            if role == QtCore.Qt.CheckStateRole and column == COLUMNS.source:
                self.open_graph.emit(self._data[row][COLUMNS.source])
                return True
            # Only its value can be given, as the node's own attr.
            if column != COLUMNS.value:
                return False
        if role == QtCore.Qt.CheckStateRole and column == COLUMNS.value:
            # The check box of a True or False was clicked.
            state = self.bool_state(row)
            if state is None or self.parent.locked:
                return False
            self.stage_model.set_node_attr_value(
                node_path=self.node_path,
                attr_name=str(self._data[row][COLUMNS.name]),
                value=str(not state),
                layer=self.stage_model.target_layer)
            return True
        if value == self.attr_data[row][column] and column != COLUMNS.source:
            return False

        attr_name = str(self._data[row][COLUMNS.name])

        # set attr name
        if role == QtCore.Qt.EditRole and column == COLUMNS.name:
            self.stage_model.rename_node_attr(node_path=self.node_path,
                                              attr_name=attr_name,
                                              new_attr_name=value,
                                              layer=self.stage_model.target_layer)
            return True

        # set attr value
        elif role == QtCore.Qt.EditRole and column == COLUMNS.value:
            if value == self.attr_data[row][column]:
                return False

            self.stage_model.set_node_attr_value(node_path=self.node_path,
                                                 attr_name=attr_name,
                                                 value=value,
                                                 layer=self.stage_model.target_layer)
            return True

        # set attr comment
        elif role == QtCore.Qt.EditRole and column == COLUMNS.comment:
            self.stage_model.node_setattr_comment(self.node_path, attr_name,
                                                  value,
                                                  self.stage_model.target_layer)
            return True
        elif role == QtCore.Qt.CheckStateRole and column == COLUMNS.source:
            self.stage_model.select_and_frame(value)
            return True

        return False

    def data(self, index, role=None):
        # Runs for every role of every cell on each paint, so the roles
        # with nothing here go back first.
        if role is not None and role not in self.ROLES:
            return None
        row = index.row()
        column = index.column()
        cached_state = DATA_STATE.CACHED
        resolved_state = DATA_STATE.RESOLVED
        if role is None:
            return self._data[row][column]
        if role == TYPED_ROLE:
            return self.typed_text(row) if column == COLUMNS.value else None
        if role == QtCore.Qt.CheckStateRole:
            state = None
            if column == COLUMNS.value:
                state = self.bool_state(row)
            if state is None:
                return None
            return QtCore.Qt.Checked if state else QtCore.Qt.Unchecked
        if role == QtCore.Qt.BackgroundRole and column == COLUMNS.value:
            try:
                unresolved_data = self._data[row][column]
            except IndexError:
                unresolved_data = None
            try:
                cached_data = self.attr_data_cached[row]
            except IndexError:
                cached_data = None
            in_cached_state = self.stage_model.data_state == cached_state
            if in_cached_state and not cached_data:
                color = colors.UNCACHED_RED
                return QtGui.QBrush(color, QtCore.Qt.BDiagPattern)
        if role == QtCore.Qt.BackgroundRole and column == COLUMNS.nxt_type:
            if self.type_change(row):
                return QtGui.QBrush(colors.TYPE_CHANGED)
        if role == QtCore.Qt.DisplayRole:
            state = self.stage_model.data_state
            if column == COLUMNS.value and state is resolved_state:
                try:
                    return self.attr_data_resolved[row]
                except IndexError:
                    return None
            elif column == COLUMNS.value and state is cached_state:
                try:
                    unresolved_data = self._data[row][column]
                    cached_data = self.attr_data_cached[row]
                    invalid_cache = unresolved_data and not cached_data
                    if invalid_cache:
                        return unresolved_data
                    else:
                        return cached_data
                except IndexError:
                    return None
            else:
                return self._data[row][column]

        if role == QtCore.Qt.ToolTipRole:
            if column == COLUMNS.value:
                value = '   value : ' + (',\n ' + (' ' * 10)).join(
                    textwrap.wrap(self._data[row][COLUMNS.value], 100))
                resolved_state = 'resolved : ' + (',\n ' + (' ' * 10)).join(
                    textwrap.wrap(str(self.attr_data_resolved[row]), 100))
                cached_state = '  cached : ' + (',\n ' + (' ' * 10)).join(
                    textwrap.wrap(str(self.attr_data_cached[row]), 100))
                return '\n'.join([value, resolved_state, cached_state])
            elif column == COLUMNS.nxt_type:
                change = self.type_change(row)
                if change:
                    return 'was {}, now {}'.format(*change)
            elif column == COLUMNS.source:
                path = self.node_path
                name = index.sibling(index.row(), COLUMNS.name).data()
                historicals = self.stage_model.get_historical_opinions(path,
                                                                       name)
                lines = []
                for historical in historicals:
                    _, source = historical.get(META_ATTRS.SOURCE)
                    val = historical.get(META_ATTRS.VALUE)
                    if len(val) > 50:
                        val = val[:50] + '...'
                    text = source + '.' + name + '\t' + val
                    lines += [text]
                if not historicals:
                    lines = ['No Historical Opinions']
                return '\n'.join(lines)

        if role == OPINIONS_ROLE:
            attr_name = self._data[row][COLUMNS.name]
            try:
                return self.stage_model.attr_opinions(self.node_path,
                                                      attr_name)
            except Exception:
                logger.debug('No opinions of ' + str(attr_name),
                             exc_info=True)
                return []
        if role == LAYER_COLOR_ROLE:
            attr_name = self._data[row][COLUMNS.name]
            return QtGui.QColor(
                self.node_attr_draw_details[attr_name]['color'])

        locality_idx = self._data[row][COLUMNS.locality]
        is_local = locality_idx in (LOCALITIES.local, LOCALITIES.code)
        if (role == QtCore.Qt.ToolTipRole and column == COLUMNS.source and
                locality_idx == LOCALITIES.sub_graph):
            return ('A parameter of the sub-graph {}, which this node does '
                    'not set. Set its value to give it one. Click to open '
                    'the graph.'.format(self._data[row][COLUMNS.source]))
        neutral = neutral_text()
        if role == QtCore.Qt.ForegroundRole:
            if not neutral:
                # The color of the layer the value comes from, exactly as
                # the graph and the Layer Manager show it. Where it comes
                # from is in the Locality column, and instanced values
                # are in italics.
                attr_name = self._data[row][COLUMNS.name]
                return QtGui.QColor(
                    self.node_attr_draw_details[attr_name]['color'])
            # Bright where this node sets the value, softer where it comes
            # from elsewhere, and both read on the dark panel whatever the
            # layer's color. The type's word is always the softer one.
            if is_local and column != COLUMNS.nxt_type:
                return theme.color(theme.TEXT)
            return theme.color(theme.TEXT_DIM)

        if role == QtCore.Qt.FontRole:
            instanced = locality_idx in (LOCALITIES.instanced,
                                         LOCALITIES.sub_graph)
            # A value the node sets itself is bold across its row.
            bold_name = neutral and is_local
            if instanced or bold_name:
                font = FONTS.default_font()
                font.setItalic(instanced)
                if bold_name:
                    font.setWeight(QtGui.QFont.DemiBold)
                return font

        if role == QtCore.Qt.EditRole:
            return self._data[row][column]

    def type_change(self, row):
        """(type in the graph, type once run) when running the graph left
        the row's attribute a different type, shown in the Cached view.

        :rtype: tuple or None
        """
        if self.stage_model.data_state != DATA_STATE.CACHED:
            return None
        try:
            attr_name = self._data[row][COLUMNS.name]
        except IndexError:
            return None
        return self.attr_type_changes.get(attr_name)

    def typed_text(self, row):
        """The text the row's value is edited as by its type: its raw
        text, or what that resolves to when it has tokens, so a value
        taken from another attribute gets the check box, arrows or list
        of what it stands for. A list with tokens in it, such as
        [${a}, 1], is a list as it is, and is edited with them kept.

        :rtype: str or None
        """
        try:
            raw = self._data[row][COLUMNS.value]
        except IndexError:
            return None
        if (not isinstance(raw, str) or tokens.TOKEN_PREFIX not in raw or
                attr_editors.list_value(raw) is not None):
            return raw
        try:
            resolved = self.attr_data_resolved[row]
        except IndexError:
            return raw
        return raw if resolved is None else str(resolved)

    def bool_state(self, row):
        """Whether the row's value is True or False, raw or resolved,
        which gives it a check box to click while values are edited by
        their type.

        :return: the value, or None when it is not a bool or values are
            typed, see attr_editors.by_type
        :rtype: bool or None
        """
        if not attr_editors.by_type():
            return None
        value = self.typed_text(row)
        if not isinstance(value, str):
            return None
        return {'True': True, 'False': False}.get(value.strip())

    def flags(self, index):
        column = index.column()
        if (column in (COLUMNS.name, COLUMNS.comment) and
                self.is_sub_graph_row(index.row())):
            return self.SELECT_FLAGS
        if column in (COLUMNS.name, COLUMNS.value, COLUMNS.comment):
            flags = self.EDIT_FLAGS
            if (column == COLUMNS.value and not self.parent.locked and
                    self.bool_state(index.row()) is not None):
                flags |= QtCore.Qt.ItemIsUserCheckable
            return flags
        if column in (COLUMNS.nxt_type, COLUMNS.source):
            return self.SELECT_FLAGS
        return self.NO_FLAGS

    def headerData(self, section, orientation, role):
        if orientation == QtCore.Qt.Horizontal:
            if role == QtCore.Qt.DisplayRole:
                return self.headers[section]

    def rowCount(self, parent):
        return len(self._data)

    def columnCount(self, parent):
        return len(self._data[0])


def attr_filter_regex(text):
    """What was typed in the attribute filter as a regex, or None when it
    filters nothing. Like the node searches: ignoring case, * stands for
    anything and commas separate terms, any of which can match.

    :rtype: re.Pattern or None
    """
    terms = [term.strip() for term in (text or '').split(',')]
    terms = ['.*'.join(re.escape(part) for part in term.split('*'))
             for term in terms if term.strip('*')]
    if not terms:
        return None
    return re.compile('|'.join(terms), re.IGNORECASE)


class AttrFilterProxyModel(QtCore.QSortFilterProxyModel):
    """Sorts the attribute table and hides the rows the filter field does
    not match. A row matches on its name or on its value as the table
    shows it, raw, resolved or cached."""

    def __init__(self, parent=None):
        super(AttrFilterProxyModel, self).__init__(parent)
        self.filter_regex = None

    def set_filter_text(self, text):
        self.filter_regex = attr_filter_regex(text)
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row, source_parent):
        if self.filter_regex is None:
            return True
        model = self.sourceModel()
        for column in (COLUMNS.name, COLUMNS.value):
            index = model.index(source_row, column, source_parent)
            if not index.isValid():
                continue
            value = model.data(index, QtCore.Qt.DisplayRole)
            if value is not None and self.filter_regex.search(str(value)):
                return True
        return False


class AttrsTableView(QtWidgets.QTableView):
    def __init__(self, parent=None):
        super(AttrsTableView, self).__init__(parent=parent)
        style = '''
                        QTableView {
                            outline: none;
                            border-radius: 11px;
                            border: 1px solid transparent;
                            gridline-color: {BORDER};
                            background-color: {SUNKEN};
                        }

                        QTableView::item {
                            padding: 3px;
                        }

                        QTableView::item:selected:hover {
                            color: {ACCENT};
                        }

                        QTableView:item:selected {
                            background-color: #113343;
                            color: white;
                        }

                        QHeaderView {
                            border-radius: 8px;
                            border: 0px solid transparent;
                        }

                        /* As the editor's own sheet has them, here too
                           where a host draws the rest: its header grey
                           was a light band over the dark rows. */
                        QHeaderView::section {
                            background-color: {RAISED};
                            color: {TEXT};
                            padding: 2px;
                        }

                        QHeaderView::section::horizontal {
                            border-left: 1px solid {GRAPH};
                        }

                        QHeaderView::section::vertical {
                            border-top: 1px solid {GRAPH};
                        }

                        QHeaderView::section::horizontal::first {
                            border-top-left-radius: 6px;
                        }

                        QHeaderView::section::horizontal::last {
                            border-top-right-radius: 6px;
                        }

                        QToolTip {
                            font-family: %s;
                            color: white;
                            border: 1px solid {BORDER}
                        }
                        ''' % (FONTS.MONOSPACE,)
        theme.style(self, style)
        self._parent = parent
        self.node_path_delegate = NodePathBtnDelegate(self)
        self.setItemDelegateForColumn(COLUMNS.source, self.node_path_delegate)
        self.value_delegate = AttrValueDelegate(parent, self)
        self.setItemDelegateForColumn(COLUMNS.value, self.value_delegate)
        self.steady_delegate = SteadyHoverDelegate(self)
        self.setItemDelegate(self.steady_delegate)
        # A comment, however long, is typed where all of it shows.
        self.comment_delegate = GrowingTextDelegate(self)
        self.setItemDelegateForColumn(COLUMNS.comment, self.comment_delegate)
        self.type_delegate = TypeDelegate(self)
        self.setItemDelegateForColumn(COLUMNS.nxt_type, self.type_delegate)
        # The layer each row's value comes from, as a color in the row
        # header, which stays put however far the table is scrolled.
        self.setVerticalHeader(LayerRowHeader(self))
        self.mouse_pressed = False
        self.drag_start_pos = None
        self.setDragEnabled(True)
        self.setMouseTracking(True)
        self.installEventFilter(self)

    def event(self, event):
        # Typing a letter jumps to the attribute starting with it, rather
        # than setting off a window shortcut such as Q, W or E. See
        # typed_keys.
        if typed_keys.wants_typed_key(self, event):
            event.accept()
            return True
        return super(AttrsTableView, self).event(event)

    def mousePressEvent(self, event):
        super(AttrsTableView, self).mousePressEvent(event)
        self.mouse_pressed = self.indexAt(event.pos())
        self.startDrag(event)

    def mouseReleaseEvent(self, event):
        super(AttrsTableView, self).mouseReleaseEvent(event)
        self.mouse_pressed = False
        self.drag_start_pos = None

    def mouseMoveEvent(self, event):
        super(AttrsTableView, self).mouseMoveEvent(event)
        if not self.drag_start_pos or not self.mouse_pressed:
            return
        start_drag_dist = QtWidgets.QApplication.startDragDistance()
        drag_delta = (event.pos() - self.drag_start_pos).manhattanLength()
        if drag_delta >= start_drag_dist:
            drag = QtGui.QDrag(self)
            mime_data = QtCore.QMimeData()
            attr_name = self.get_attr_name()
            if attr_name is None:
                return
            token = tokens.make_token_str(attr_name)
            mime_data.setText(token)
            drag.setMimeData(mime_data)
            drag.exec_()
            self.drag_start_pos = None

    def dragEnterEvent(self, event):
        event.setDropAction(QtCore.Qt.LinkAction)
        event.accept()

    def startDrag(self, event):
        self.drag_start_pos = None
        if not self.mouse_pressed:
            return
        self.drag_start_pos = event.pos()

    def get_attr_name(self):
        if not self.mouse_pressed:
            return
        idx = self.model().index(self.mouse_pressed.row(), COLUMNS.name)
        return self.model().data(idx)


class LayerRowHeader(QtWidgets.QHeaderView):
    """Row headers filled with the color of the layer each row's value
    comes from, with neutral_text on. They do not scroll sideways with
    the table, so the layer shows beside whichever columns are in view."""
    #: As wide as the editor's stylesheet makes a row header, whatever
    #: draws it. A host's style, under the Host application look, made
    #: one with no text two pixels wide, too narrow to show a chip.
    CHIP_WIDTH = 15

    def __init__(self, parent=None):
        super(LayerRowHeader, self).__init__(QtCore.Qt.Vertical, parent)
        # Each row's layer color, read once the table has changed. Asking
        # the model while painting crashed: the header can paint while
        # the table's sorting proxy is part way through being reset.
        self.row_colors = []
        # With stacked_chips, the opinions of each row's attribute, read
        # with its color.
        self.row_opinions = []

        self.table_model = None

    def follow(self, model):
        """Keep the row colors of model, the table's own, once it is set
        up. Not from setModel: Qt sets the header a placeholder model
        while the table is built, and asking that one crashed."""
        self.table_model = model
        for signal in (model.modelReset, model.layoutChanged,
                       model.rowsInserted, model.rowsRemoved,
                       model.dataChanged):
            signal.connect(self.refresh_colors)
        self.refresh_colors()

    def refresh_colors(self, *args):
        model = self.table_model
        colors_ = []
        opinions = []
        stacked = stacked_chips()
        if model is not None:
            for row in range(model.rowCount()):
                index = model.index(row, COLUMNS.name)
                # A table with no columns yet has rows but no indexes, and
                # asking for an invalid index's data crashed.
                valid = index.isValid()
                colors_.append(model.data(index, LAYER_COLOR_ROLE)
                               if valid else None)
                if stacked:
                    opinions.append((model.data(index, OPINIONS_ROLE)
                                     if valid else None) or [])
        self.row_colors = colors_
        self.row_opinions = opinions
        self.viewport().update()

    def stage_model(self):
        """The stage model of the table, through its sorting proxy."""
        model = self.table_model
        source = getattr(model, 'sourceModel', None)
        source = source() if source is not None else model
        return getattr(source, 'stage_model', None)

    def show_opinions(self, row, pos):
        """Show the layers that set row's attribute, at pos on the screen,
        each to click to select and frame its node, see OpinionsPopup."""
        stage_model = self.stage_model()
        if stage_model is None:
            return None
        popup = getattr(self, 'opinions_popup', None)
        if popup is None:
            popup = self.opinions_popup = OpinionsPopup(self)
        popup.show_opinions(stage_model, self.row_opinions[row], pos,
                            self.row_rect(row))
        return popup

    def row_rect(self, row):
        """Where a row's chip is, on the screen."""
        top = self.sectionViewportPosition(row)
        rect = QtCore.QRect(0, top, self.width(), self.sectionSize(row))
        return QtCore.QRect(self.viewport().mapToGlobal(rect.topLeft()),
                            rect.size())

    def stack_colors(self, logical_index):
        """The colors of the layers that set a row's attribute, the one
        its value comes from first, each layer once.

        :rtype: list
        """
        if not 0 <= logical_index < len(self.row_opinions):
            return []
        colors_ = []
        layers = []
        for opinion in self.row_opinions[logical_index]:
            if opinion['layer'] in layers:
                continue
            layers.append(opinion['layer'])
            colors_.append(QtGui.QColor(opinion['color']))
        return colors_

    def viewportEvent(self, event):
        # A stacked chip lists its layers, to click to go to the node.
        if event.type() == QtCore.QEvent.ToolTip and stacked_chips():
            row = self.logicalIndexAt(event.pos())
            if 0 <= row < len(self.row_opinions) and self.row_opinions[row]:
                self.show_opinions(row, event.globalPos())
                return True
        return super(LayerRowHeader, self).viewportEvent(event)

    def sectionSizeFromContents(self, logical_index):
        size = super(LayerRowHeader, self).sectionSizeFromContents(
            logical_index)
        return QtCore.QSize(max(size.width(), self.CHIP_WIDTH),
                            size.height())

    def paintSection(self, painter, rect, logical_index):
        painter.save()
        super(LayerRowHeader, self).paintSection(painter, rect,
                                                 logical_index)
        painter.restore()
        chip = QtCore.QRectF(rect).adjusted(2, 1, -2, -1)
        if stacked_chips():
            # A band for each layer, top down, whatever the text is.
            stack = self.stack_colors(logical_index)
            if stack:
                self.paint_stack(painter, chip, stack)
            return
        if not neutral_text():
            return
        if not 0 <= logical_index < len(self.row_colors):
            return
        color = self.row_colors[logical_index]
        if color is None:
            return
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(chip, 2, 2)
        painter.restore()

    #: How much of a stacked chip each layer under the one a value comes
    #: from takes, a sliver each as a node's title bar has, and the most
    #: they take together. The layer the value comes from has the rest.
    SLIVER_SHARE = 0.15
    SLIVERS_MOST = 0.5
    #: The corners of a stacked chip: small, so a sliver at its bottom is
    #: as wide as the rest.
    STACK_RADIUS = 1.0

    @classmethod
    def band_edges(cls, top, bottom, count, ratio=1.0):
        """Where each band of a stacked chip starts and ends, top down, on
        whole pixels of a screen of device pixel ratio, so the bands meet
        with no gap or overlap however the screen is scaled: the first,
        the layer a value comes from, all but a sliver for each layer
        under it, see SLIVER_SHARE.

        :return: [(top, bottom)], one for each band
        :rtype: list
        """
        def snap(value):
            return round(value * ratio) / ratio
        if count < 2:
            return [(top, bottom)]
        height = bottom - top
        sliver = height * min(cls.SLIVER_SHARE,
                              cls.SLIVERS_MOST / (count - 1))
        # At least a pixel of the screen each, to be seen.
        sliver = max(sliver, 1.0 / ratio)
        cuts = [top] + [bottom - sliver * (count - i)
                        for i in range(1, count)] + [bottom]
        cuts = [snap(cut) for cut in cuts]
        return list(zip(cuts[:-1], cuts[1:]))

    @classmethod
    def paint_stack(cls, painter, chip, colors_):
        """The chip as one smooth pill of bands of colors_, the first at
        the top and the biggest, the rest a sliver each, meeting with no
        gaps. Its sides are on whole pixels of the screen too, so every
        row's chip lines up with the others."""
        device = painter.device()
        ratio = device.devicePixelRatioF() if device is not None else 1.0

        def snap(value):
            return round(value * ratio) / ratio
        chip = QtCore.QRectF(QtCore.QPointF(snap(chip.left()),
                                            snap(chip.top())),
                             QtCore.QPointF(snap(chip.right()),
                                            snap(chip.bottom())))
        pill = QtGui.QPainterPath()
        pill.addRoundedRect(chip, cls.STACK_RADIUS, cls.STACK_RADIUS)
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtCore.Qt.NoPen)
        edges = cls.band_edges(chip.top(), chip.bottom(), len(colors_),
                               ratio)
        for color, (top, bottom) in zip(colors_, edges):
            band = QtGui.QPainterPath()
            band.addRect(QtCore.QRectF(chip.left(), top, chip.width(),
                                       bottom - top))
            painter.setBrush(color)
            # Only the pill's outline is smoothed: where two bands meet is
            # on a pixel's edge, so neither shows through the other.
            painter.drawPath(pill.intersected(band))
        painter.restore()


class OpinionRows(QtWidgets.QWidget):
    """The layers that set an attribute: a row for each, top down, in the
    layer's color, with its layer, node and value in columns as wide as
    their widest entry, so they line up. Clicking a row selects and frames
    its node. The stacked chip's hover list, see OpinionsPopup, and the
    name menu's Layer Overrides, see opinions_menu, are both these rows."""
    ROW_HEIGHT = 24
    PAD_X = 10
    COLUMN_GAP = 18
    #: Characters of a value shown, the rest left out.
    VALUE_CHARS = 60
    #: Whether it draws a border of its own, as a window of its own does;
    #: in a menu the menu's is enough.
    FRAMED = False

    #: A row was clicked: its node, after it was selected and framed.
    chosen = QtCore.Signal(str)

    def __init__(self, parent=None, flags=QtCore.Qt.Widget):
        super(OpinionRows, self).__init__(parent, flags)
        self.setMouseTracking(True)
        self.setFont(theme.font())
        self.rows = []
        self.widths = []
        self.stage_model = None
        self.hover_row = -1
        self.pressed_row = -1

    def set_opinions(self, stage_model, opinions):
        """Fill it with opinions, see StageModel.attr_opinions, and size
        it to them."""
        self.stage_model = stage_model
        rows = []
        for opinion in opinions:
            alias = stage_model.get_layer_alias(opinion['layer']) or ''
            value = opinion['value'] or ''
            if len(value) > self.VALUE_CHARS:
                value = value[:self.VALUE_CHARS] + '...'
            rows.append({'cells': [alias or opinion['layer'],
                                   opinion['node'], value],
                         'node': opinion['node'],
                         'color': QtGui.QColor(opinion['color'])})
        self.rows = rows
        # In the font it is drawn in, which its stylesheet gives it.
        self.ensurePolished()
        metrics = QtGui.QFontMetrics(self.font())
        self.widths = [max(metrics.horizontalAdvance(row['cells'][i])
                           for row in rows) + 2 for i in range(3)]
        width = (sum(self.widths) + self.COLUMN_GAP * 2 + self.PAD_X * 2)
        self.setFixedSize(width, self.ROW_HEIGHT * len(rows) + 2)
        self.hover_row = self.pressed_row = -1
        self.update()

    def sizeHint(self):
        return self.size()

    def row_at(self, pos):
        row = (pos.y() - 1) // self.ROW_HEIGHT
        return row if 0 <= row < len(self.rows) else -1

    def mouseMoveEvent(self, event):
        row = self.row_at(event.pos())
        if row != self.hover_row:
            self.hover_row = row
            self.update()
        self.setCursor(QtCore.Qt.PointingHandCursor if row >= 0
                       else QtCore.Qt.ArrowCursor)

    def leaveEvent(self, event):
        self.hover_row = -1
        self.update()
        super(OpinionRows, self).leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.pressed_row = self.row_at(event.pos())
            self.update()

    def mouseReleaseEvent(self, event):
        row = self.row_at(event.pos())
        pressed, self.pressed_row = self.pressed_row, -1
        if (event.button() == QtCore.Qt.LeftButton and row >= 0 and
                row == pressed):
            self.go_to(row)
        self.update()

    def go_to(self, row):
        """Select and frame a row's node."""
        node = self.rows[row]['node']
        self.chosen.emit(node)
        if self.stage_model is not None:
            self.stage_model.select_and_frame(node)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setFont(self.font())
        painter.fillRect(self.rect(), theme.color(theme.MENU))
        metrics = painter.fontMetrics()
        for i, row in enumerate(self.rows):
            rect = QtCore.QRect(1, 1 + i * self.ROW_HEIGHT,
                                self.width() - 2, self.ROW_HEIGHT)
            color = QtGui.QColor(row['color'])
            # As the Layer Overrides menu's rows: brighter under the mouse.
            if i == self.pressed_row:
                color.setAlpha(110)
            elif i == self.hover_row:
                color.setAlpha(80)
            else:
                color.setAlpha(50)
            painter.fillRect(rect, color)
            x = rect.left() + self.PAD_X
            for column, text in enumerate(row['cells']):
                painter.setPen(theme.color(theme.TEXT) if column else
                               theme.color(theme.TEXT_DIM))
                painter.drawText(
                    QtCore.QRect(x, rect.top(), self.widths[column],
                                 rect.height()),
                    QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                    metrics.elidedText(text, QtCore.Qt.ElideRight,
                                       self.widths[column]))
                x += self.widths[column] + self.COLUMN_GAP
        if self.FRAMED:
            painter.setPen(theme.color(theme.BORDER_STRONG))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()


class OpinionsPopup(OpinionRows):
    """The layers that set an attribute, shown as its stacked chip is
    hovered, see OpinionRows. It stays while the mouse is on it or on the
    chip, goes a moment after it leaves both or a row is clicked, and
    never takes the keyboard."""
    #: How long after the mouse leaves it goes, in milliseconds.
    LINGER = 350
    FRAMED = True

    def __init__(self, parent=None):
        super(OpinionsPopup, self).__init__(
            parent, QtCore.Qt.ToolTip | QtCore.Qt.FramelessWindowHint)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
        # The chip it was shown for, which keeps it open too.
        self.anchor = QtCore.QRect()
        self.watch = QtCore.QTimer(self)
        self.watch.setInterval(100)
        self.watch.timeout.connect(self.check_mouse)
        self.away = QtCore.QElapsedTimer()
        self.chosen.connect(self.hide)

    def show_opinions(self, stage_model, opinions, pos, anchor):
        """Fill it with opinions and show it beside pos, for the chip at
        anchor, on the screen."""
        self.set_opinions(stage_model, opinions)
        self.anchor = QtCore.QRect(anchor)
        # Beside the chip, on the screen it is on.
        point = QtCore.QPoint(pos.x() + 12, pos.y() - self.ROW_HEIGHT // 2)
        screen = QtWidgets.QApplication.screenAt(pos)
        if screen is not None:
            area = screen.availableGeometry()
            point.setX(min(point.x(), area.right() - self.width()))
            point.setY(max(area.top(),
                           min(point.y(), area.bottom() - self.height())))
        self.move(point)
        self.away.invalidate()
        self.show()
        self.raise_()
        self.update()
        self.watch.start()

    def check_mouse(self):
        """Go once the mouse has been off it and its chip a moment."""
        pos = QtGui.QCursor.pos()
        if self.geometry().contains(pos) or self.anchor.contains(pos):
            self.away.invalidate()
            return
        if not self.away.isValid():
            self.away.start()
        elif self.away.elapsed() >= self.LINGER:
            self.hide()

    def hideEvent(self, event):
        self.watch.stop()
        super(OpinionsPopup, self).hideEvent(event)


def opinions_menu(parent, stage_model, node_path, attr_name):
    """The name menu's Layer Overrides: the layers that set an attribute as the
    stacked chip's hover list shows them, see OpinionRows, every layer and
    value with this node's own. Clicking a row closes the menus.

    :rtype: QtWidgets.QMenu
    """
    menu = QtWidgets.QMenu('Layer Overrides', parent)
    menu.setIcon(vector_icons.svg('layer_overrides'))
    rows = OpinionRows(menu)
    rows.set_opinions(stage_model,
                      stage_model.attr_opinions(node_path, attr_name))
    action = QtWidgets.QWidgetAction(menu)
    action.setDefaultWidget(rows)
    menu.addAction(action)

    def close_menus(*args):
        popup = QtWidgets.QApplication.activePopupWidget()
        while popup is not None:
            popup.close()
            popup = QtWidgets.QApplication.activePopupWidget()
    rows.chosen.connect(close_menus)
    return menu


class NodePathBtnDelegate(QtWidgets.QStyledItemDelegate):

    def __init__(self, parent):
        self.parent = parent
        super(NodePathBtnDelegate, self).__init__()

    def paint(self, painter, option, index):
        if neutral_text():
            self.paint_plain(painter, option, index)
            return
        self.initStyleOption(option, index)
        inner_rect = QtCore.QRect().united(option.rect)
        inner_rect = inner_rect.marginsRemoved(QtCore.QMargins(1, 1, 1, 1))
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(option.backgroundBrush)
        color = index.data(role=QtCore.Qt.ForegroundRole)
        painter.setPen(color)
        if option.state & QtWidgets.QStyle.State_MouseOver:
            if self.parent.mouse_pressed == index.column():
                color.setAlpha(110)
            else:
                color.setAlpha(80)
        else:
            color.setAlpha(50)
        painter.fillRect(inner_rect, color)
        color.setAlpha(255)
        painter.drawText(inner_rect, QtCore.Qt.AlignCenter, index.data())

    def paint_plain(self, painter, option, index):
        """The source's path as plain text, in the row's text color. It
        shows it is a button, to jump to the source, only under the
        mouse."""
        self.initStyleOption(option, index)
        inner_rect = QtCore.QRect().united(option.rect)
        inner_rect = inner_rect.marginsRemoved(QtCore.QMargins(1, 1, 1, 1))
        painter.save()
        if option.state & QtWidgets.QStyle.State_MouseOver:
            pressed = self.parent.mouse_pressed == index.column()
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            painter.setBrush(QtGui.QColor(255, 255, 255, 26 if pressed
                                          else 15))
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 31), 1))
            painter.drawRoundedRect(QtCore.QRectF(inner_rect).adjusted(
                0.5, 0.5, -0.5, -0.5), 3, 3)
        text_rect = inner_rect.adjusted(6, 0, -4, 0)
        painter.setFont(option.font)
        painter.setPen(index.data(role=QtCore.Qt.ForegroundRole))
        text = QtGui.QFontMetrics(option.font).elidedText(index.data() or '',
                                             QtCore.Qt.ElideLeft,
                                             text_rect.width())
        painter.drawText(text_rect, QtCore.Qt.AlignVCenter, text)
        painter.restore()

    def editorEvent(self, event, model, option, index):
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return False
        if event.type() != QtCore.QEvent.Type.MouseButtonRelease:
            return False
        model.setData(index, index.data(), role=QtCore.Qt.CheckStateRole)
        return True


COMPLETER_POPUP_STYLE = ('border: 1px solid transparent; '
                         'background-color: {RAISED}; color: {TEXT}')


def node_path_completer(model, parent=None):
    """A completer for a field that takes a node path. It matches anywhere
    in the path, ignoring case, so typing arm finds /rig/arm.

    :param model: QStringListModel of the paths to offer
    :rtype: QtWidgets.QCompleter
    """
    completer = QtWidgets.QCompleter(parent)
    completer.setModel(model)
    completer.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
    completer.setFilterMode(QtCore.Qt.MatchContains)
    completer.setMaxVisibleItems(12)
    popup = completer.popup()
    theme.style(popup, COMPLETER_POPUP_STYLE)
    popup.setFont(theme.font())
    return completer


class TokenCompletion(object):
    """Completes ${ tokens in a field with a QLineEdit's text, setText,
    cursorPosition, setCursorPosition, cursorRect and textEdited, the way
    the code editor does: ${ offers the node's attributes and the token
    prefixes, ${/ every node path, and ${/some/node. that node's
    attributes as whole tokens. Choosing one swaps it in for what was
    typed of it, wherever it is in the value. See TokenLineEdit and
    TokenTextEdit.
    """

    # The token being typed, up to the cursor.
    PREFIX_RE = re.compile(r'\$\{[^{}\s]*$')

    def setup_completion(self, stage_model, node_path):
        self.stage_model = stage_model
        self.node_path = node_path
        self.completer = QtWidgets.QCompleter(self)
        self.completer.setWidget(self)
        self.completer.setModel(QtCore.QStringListModel(self.completer))
        self.completer.setCompletionMode(
            QtWidgets.QCompleter.PopupCompletion)
        self.completer.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        self.completer.setMaxVisibleItems(12)
        popup = self.completer.popup()
        theme.style(popup, COMPLETER_POPUP_STYLE)
        popup.setFont(theme.font())
        self.completer.activated.connect(self.insert_completion)
        self.textEdited.connect(self.update_completions)

    def completion_prefix(self):
        """The ${ token in front of the cursor, or '' outside of one.

        :rtype: str
        """
        text = self.text()[:self.cursorPosition()]
        match = self.PREFIX_RE.search(text)
        return match.group(0) if match else ''

    def completion_words(self, prefix):
        model = self.stage_model
        try:
            if prefix.startswith(tokens.TOKEN_PREFIX + nxt_path.WORLD):
                return code_completion.token_completions(model, prefix)
            return code_completion.token_words(model, self.node_path)
        except Exception:
            logger.debug('No token completions for ' + prefix,
                         exc_info=True)
            return []

    def update_completions(self, *args):
        """Offer what can finish the token being typed, if one is."""
        prefix = self.completion_prefix()
        popup = self.completer.popup()
        if not prefix:
            popup.hide()
            return
        words = sorted(set(self.completion_words(prefix)))
        self.completer.model().setStringList(words)
        self.completer.setCompletionPrefix(prefix)
        count = self.completer.completionCount()
        if not count or (count == 1 and
                         self.completer.currentCompletion() == prefix):
            popup.hide()
            return
        popup.setCurrentIndex(self.completer.completionModel().index(0, 0))
        rect = self.cursorRect()
        rect.setWidth(popup.sizeHintForColumn(0) +
                      popup.verticalScrollBar().sizeHint().width() + 12)
        self.completer.complete(rect)

    def insert_completion(self, completion):
        """Swap the typed part of the token for the chosen completion."""
        prefix = self.completion_prefix()
        pos = self.cursorPosition()
        text = self.text()
        start = pos - len(prefix)
        after = text[pos:]
        # A completed token brings its own closing brace.
        if (completion.endswith(tokens.TOKEN_SUFFIX) and
                after.startswith(tokens.TOKEN_SUFFIX)):
            after = after[len(tokens.TOKEN_SUFFIX):]
        self.setText(text[:start] + completion + after)
        self.setCursorPosition(start + len(completion))
        # Chosen, so the keys are the field's again.
        self.completer.popup().hide()


class TokenLineEdit(TokenCompletion, QtWidgets.QLineEdit):
    """An attribute value typed on one line, completing tokens, see
    TokenCompletion."""

    def __init__(self, stage_model, node_path, parent=None):
        QtWidgets.QLineEdit.__init__(self, parent)
        self.setup_completion(stage_model, node_path)


class TokenTextEdit(TokenCompletion, attr_editors.GrowingTextEdit):
    """An attribute value typed in a field that grows to show all of it,
    see GrowingTextEdit, completing tokens, see TokenCompletion."""

    def __init__(self, stage_model, node_path, parent=None):
        attr_editors.GrowingTextEdit.__init__(self, parent)
        self.setup_completion(stage_model, node_path)

    def keyPressEvent(self, event):
        # What picks a completion is the completer's while it shows them.
        if (self.completer.popup().isVisible() and event.key() in (
                QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter,
                QtCore.Qt.Key_Escape, QtCore.Qt.Key_Tab,
                QtCore.Qt.Key_Backtab)):
            event.ignore()
            return
        attr_editors.GrowingTextEdit.keyPressEvent(self, event)


class SteadyHoverDelegate(QtWidgets.QStyledItemDelegate):
    """A cell drawn the same with the mouse over it as without, on a
    lighter ground. A stylesheet's hover rule can change a cell's padding
    from what the table gives it, and hosts' styles lay hovered cells out
    their own way, so the text moved under the mouse."""

    def paint(self, painter, option, index):
        if option.state & QtWidgets.QStyle.State_MouseOver:
            if not option.state & QtWidgets.QStyle.State_Selected:
                painter.fillRect(option.rect, theme.color(theme.HOVER))
            option = QtWidgets.QStyleOptionViewItem(option)
            option.state &= ~QtWidgets.QStyle.State_MouseOver
        super(SteadyHoverDelegate, self).paint(painter, option, index)


class GrowingTextDelegate(SteadyHoverDelegate):
    """Text is typed in a field that grows to show all of it, see
    attr_editors.GrowingTextEdit, which Return sets."""

    def createEditor(self, parent, option, index):
        return self.growing(attr_editors.GrowingTextEdit(parent))

    def growing(self, editor):
        """Set editor, a GrowingTextEdit, as Return is pressed in it."""
        def finished():
            self.commitData.emit(editor)
            self.closeEditor.emit(
                editor, QtWidgets.QAbstractItemDelegate.SubmitModelCache)
        editor.returnPressed.connect(finished)
        return editor

    def updateEditorGeometry(self, editor, option, index):
        if isinstance(editor, attr_editors.GrowingTextEdit):
            editor.place(option.rect)
            return
        super(GrowingTextDelegate, self).updateEditorGeometry(
            editor, option, index)

    def setEditorData(self, editor, index):
        if isinstance(editor, attr_editors.GrowingTextEdit):
            editor.setText(index.data(QtCore.Qt.EditRole) or '')
            editor.selectAll()
            return
        super(GrowingTextDelegate, self).setEditorData(editor, index)

    def setModelData(self, editor, model, index):
        if isinstance(editor, attr_editors.GrowingTextEdit):
            model.setData(index, editor.text(), QtCore.Qt.EditRole)
            return
        super(GrowingTextDelegate, self).setModelData(editor, model, index)


class TypeDelegate(SteadyHoverDelegate):
    """The type column: a dot in the type's color, then its name, laid
    out here so they never run into each other in any look."""
    DOT_X = 9        # the dot's center, from the cell's left
    DOT_RADIUS = 3.5
    TEXT_X = 18      # where the name starts

    def initStyleOption(self, option, index):
        super(TypeDelegate, self).initStyleOption(option, index)
        # The style draws the cell's ground and selection, the rest is
        # drawn in paint.
        option.text = ''
        option.icon = QtGui.QIcon()
        option.features &= ~QtWidgets.QStyleOptionViewItem.HasDecoration

    def paint(self, painter, option, index):
        super(TypeDelegate, self).paint(painter, option, index)
        attr_type = index.data(QtCore.Qt.DisplayRole) or ''
        rect = QtCore.QRect(option.rect)
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(colors.ATTR_COLORS.get(
            attr_type, QtCore.Qt.gray)))
        painter.drawEllipse(QtCore.QPointF(rect.left() + self.DOT_X,
                                           rect.center().y() + 0.5),
                            self.DOT_RADIUS, self.DOT_RADIUS)
        font = index.data(QtCore.Qt.FontRole) or option.font
        painter.setFont(font)
        if option.state & QtWidgets.QStyle.State_Selected:
            color = QtGui.QColor(QtCore.Qt.white)
        else:
            color = index.data(QtCore.Qt.ForegroundRole)
            color = QtGui.QColor(color.color() if isinstance(
                color, QtGui.QBrush) else color or theme.TEXT)
        painter.setPen(color)
        painter.drawText(rect.adjusted(self.TEXT_X, 0, -3, 0),
                         QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                         attr_type)
        painter.restore()

    def sizeHint(self, option, index):
        size = super(TypeDelegate, self).sizeHint(option, index)
        font = index.data(QtCore.Qt.FontRole) or option.font
        width = (self.TEXT_X + 8 + QtGui.QFontMetrics(font).horizontalAdvance(
            index.data(QtCore.Qt.DisplayRole) or ''))
        return QtCore.QSize(max(size.width(), width), size.height())


class AttrValueDelegate(GrowingTextDelegate):
    """Edits attribute values by their type, see attr_editors: a number
    in a field with arrows to step it and a list or a tuple in a dialog of
    its items. Anything else is typed in a TokenLineEdit, which the number
    field types in too, so tokens and node paths complete in both.

    A number has arrows before it that step it with a click, where a
    True or False has its check box to click, with the same room between
    them and the value's text, so the two line up. With
    attr_editors.by_type off, every value is typed as text.
    """
    #: Between a check box or a number's arrows and the value's text.
    CHECK_GAP = 12
    #: The width of the arrows a number is stepped with.
    ARROWS_WIDTH = 16

    def __init__(self, property_editor, parent=None):
        super(AttrValueDelegate, self).__init__(parent)
        self.property_editor = property_editor
        # Edit the next value as text whatever its type, see
        # PropertyEditor.edit_value_as_text
        self.as_text = False
        self.list_editor = None
        # The arrows' icons, made when first drawn.
        self.arrow_icons = {}
        # Set while Tab or Shift+Tab takes the editing to the next cell.
        self.tabbing = False
        self.closeEditor.connect(self.editor_closing)

    #: Focus leaving a value's field only because its window stopped being
    #: the active one, as a completion list showing or closing does on
    #: macOS, which does not mean the editing is done.
    WINDOW_FOCUS_REASONS = (QtCore.Qt.ActiveWindowFocusReason,
                            QtCore.Qt.PopupFocusReason)

    def eventFilter(self, editor, event):
        completer = getattr(editor, 'completer', None)
        if (completer is not None and
                event.type() == QtCore.QEvent.FocusOut and
                (completer.popup().isVisible() or
                 (event.reason() in self.WINDOW_FOCUS_REASONS and
                  QtWidgets.QApplication.focusWidget() is editor))):
            return False
        return super(AttrValueDelegate, self).eventFilter(editor, event)

    @staticmethod
    def value_type(index):
        """The type the value at index is edited as, raw or resolved,
        see PropertyModel.typed_text, as the Type column names them.

        :rtype: str
        """
        return attr_editors.value_type(index.data(TYPED_ROLE))

    def steps(self, index):
        """Whether the value at index is a number its arrows can step.

        :rtype: bool
        """
        return (attr_editors.by_type() and
                not self.property_editor.locked and
                self.value_type(index) in attr_editors.NUMBER_TYPES and
                attr_editors.text_number(
                    index.data(TYPED_ROLE) or '') is not None)

    @staticmethod
    def check_rect(option):
        """Where a check box is drawn in a cell, whether it has one."""
        opt = QtWidgets.QStyleOptionViewItem(option)
        opt.features |= QtWidgets.QStyleOptionViewItem.HasCheckIndicator
        widget = opt.widget
        style = widget.style() if widget else QtWidgets.QApplication.style()
        return style.subElementRect(
            QtWidgets.QStyle.SE_ItemViewItemCheckIndicator, opt, widget)

    def arrows_rect(self, option):
        """Where a number's arrows are: in the cell's whole height, at
        the left, centered where a check box is."""
        check = self.check_rect(option)
        width = max(check.width(), self.ARROWS_WIDTH)
        return QtCore.QRect(check.center().x() - width // 2 + 1,
                            option.rect.top(), width, option.rect.height())

    def initStyleOption(self, option, index):
        super(AttrValueDelegate, self).initStyleOption(option, index)
        # The text after a check box or a number's arrows is drawn in
        # paint, further from them, and the check box too: a host's style
        # drew its own, Maya's with a shadow beside it.
        checks = QtWidgets.QStyleOptionViewItem.HasCheckIndicator
        if option.features & checks:
            option.text = ''
            option.features &= ~checks
        elif self.steps(index):
            option.text = ''

    def paint(self, painter, option, index):
        hovered = bool(option.state & QtWidgets.QStyle.State_MouseOver)
        super(AttrValueDelegate, self).paint(painter, option, index)
        state = index.data(QtCore.Qt.CheckStateRole)
        if state is not None:
            check = self.check_rect(option)
            enabled = bool(index.flags() & QtCore.Qt.ItemIsUserCheckable)
            self.paint_check(painter, check, state == QtCore.Qt.Checked,
                             hovered and enabled, enabled)
            self.paint_text_after(painter, option, index, check.right())
        elif self.steps(index):
            arrows = self.arrows_rect(option)
            self.paint_arrows(painter, option, arrows, hovered)
            self.paint_text_after(painter, option, index, arrows.right())

    #: The check box's side, and its corners.
    CHECK_SIZE = 14
    CHECK_RADIUS = 3

    @classmethod
    def paint_check(cls, painter, rect, checked, hovered=False,
                    enabled=True):
        """A check box centered in rect, drawn the same in every host: a
        field's ground and border, filled with the accent and a check mark
        when checked."""
        size = min(cls.CHECK_SIZE, rect.width(), rect.height())
        box = QtCore.QRectF(0, 0, size, size)
        box.moveCenter(QtCore.QRectF(rect).center())
        # On whole pixels, so its border is one crisp line.
        box.moveTopLeft(QtCore.QPointF(round(box.left()) + 0.5,
                                       round(box.top()) + 0.5))
        box.setSize(QtCore.QSizeF(size - 1, size - 1))
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        if not enabled:
            painter.setOpacity(0.45)
        if checked:
            fill = theme.color(theme.ACCENT)
            border = fill
        else:
            fill = theme.color(theme.INPUT)
            border = theme.color(theme.TEXT_FAINT if hovered
                                 else theme.BORDER_STRONG)
        painter.setPen(QtGui.QPen(border, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(box, cls.CHECK_RADIUS, cls.CHECK_RADIUS)
        if checked:
            mark = QtGui.QPainterPath()
            mark.moveTo(box.left() + size * 0.24, box.top() + size * 0.52)
            mark.lineTo(box.left() + size * 0.42, box.top() + size * 0.70)
            mark.lineTo(box.left() + size * 0.76, box.top() + size * 0.32)
            pen = QtGui.QPen(theme.color(theme.BASE), max(1.6, size / 8.0))
            pen.setCapStyle(QtCore.Qt.RoundCap)
            pen.setJoinStyle(QtCore.Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawPath(mark)
        painter.restore()

    def toggle(self, model, index):
        """Click a row's check box, as the style's would have."""
        state = index.data(QtCore.Qt.CheckStateRole)
        new = (QtCore.Qt.Unchecked if state == QtCore.Qt.Checked
               else QtCore.Qt.Checked)
        return model.setData(index, new, QtCore.Qt.CheckStateRole)

    def paint_text_after(self, painter, option, index, right):
        """Draw the value's text after what is at the cell's left up to
        right, a check box or a number's arrows."""
        opt = QtWidgets.QStyleOptionViewItem(option)
        QtWidgets.QStyledItemDelegate.initStyleOption(self, opt, index)
        rect = QtCore.QRect(opt.rect)
        rect.setLeft(right + 1 + self.CHECK_GAP)
        rect.setRight(rect.right() - 3)
        if opt.state & QtWidgets.QStyle.State_Selected:
            color = opt.palette.color(QtGui.QPalette.HighlightedText)
        else:
            color = opt.palette.color(QtGui.QPalette.Text)
        painter.save()
        painter.setFont(opt.font)
        painter.setPen(color)
        painter.drawText(
            rect, QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
            QtGui.QFontMetrics(opt.font).elidedText(
                opt.text, QtCore.Qt.ElideRight, rect.width()))
        painter.restore()

    def paint_arrows(self, painter, option, rect, hovered):
        """Up and down arrows in rect, the one under the mouse lit, on a
        ground of their own while the row is."""
        painter.save()
        if hovered:
            ground = QtCore.QRect(rect.left(), rect.top() + 2, rect.width(),
                                  rect.height() - 4)
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(theme.color(theme.RAISED))
            painter.drawRoundedRect(ground, 3, 3)
        mouse = option.widget.mapFromGlobal(QtGui.QCursor.pos()) if (
            option.widget) else QtCore.QPoint(-1, -1)
        half = rect.height() // 2
        for icon_name, top in (('chevron_up', rect.top()),
                               ('chevron_down', rect.top() + half)):
            part = QtCore.QRect(rect.left(), top, rect.width(), half)
            mode = (QtGui.QIcon.Active if part.contains(mouse)
                    else QtGui.QIcon.Normal)
            size = min(10, half)
            icon_rect = QtCore.QRect(0, 0, size, size)
            icon_rect.moveCenter(part.center())
            self.arrow_icon(icon_name).paint(painter, icon_rect,
                                             QtCore.Qt.AlignCenter, mode)
        painter.restore()

    def arrow_icon(self, name):
        if name not in self.arrow_icons:
            self.arrow_icons[name] = vector_icons.svg(
                name, hover=vector_icons.LIGHT)
        return self.arrow_icons[name]

    def editorEvent(self, event, model, option, index):
        mouse_types = (QtCore.QEvent.MouseButtonPress,
                       QtCore.QEvent.MouseButtonDblClick,
                       QtCore.QEvent.MouseButtonRelease)
        if (event.type() in mouse_types and self.steps(index) and
                self.arrows_rect(option).contains(event.pos())):
            if (event.type() == QtCore.QEvent.MouseButtonPress and
                    event.button() == QtCore.Qt.LeftButton):
                rect = self.arrows_rect(option)
                up = event.pos().y() < rect.top() + rect.height() // 2
                self.step(model, index, 1 if up else -1)
            # Taken here, so the cell is not edited or selected too.
            return True
        # The check box drawn here, which the style no longer knows of.
        if (index.data(QtCore.Qt.CheckStateRole) is not None and
                index.flags() & QtCore.Qt.ItemIsUserCheckable and
                index.flags() & QtCore.Qt.ItemIsEnabled):
            if (event.type() in mouse_types and
                    self.check_rect(option).contains(event.pos())):
                if (event.type() == QtCore.QEvent.MouseButtonRelease and
                        event.button() == QtCore.Qt.LeftButton):
                    self.toggle(model, index)
                return True
            if (event.type() == QtCore.QEvent.KeyPress and
                    event.key() in (QtCore.Qt.Key_Space,
                                    QtCore.Qt.Key_Select)):
                self.toggle(model, index)
                return True
        return super(AttrValueDelegate, self).editorEvent(
            event, model, option, index)

    def step(self, model, index, steps):
        """Step the number at index, as one undo.

        :return: whether it was set
        :rtype: bool
        """
        text = index.data(TYPED_ROLE) or ''
        stepped = attr_editors.stepped_text(text, steps)
        if stepped is None:
            return False
        return model.setData(index, stepped, QtCore.Qt.EditRole)

    def editor_closing(self, editor, hint):
        tabbed = (QtWidgets.QAbstractItemDelegate.EditNextItem,
                  QtWidgets.QAbstractItemDelegate.EditPreviousItem)
        if hint in tabbed:
            # The table opens the next cell's editor as this returns.
            self.tabbing = True
            QtCore.QTimer.singleShot(0, self.tabbed)

    def tabbed(self):
        self.tabbing = False

    def has_own_editor(self, index):
        """Whether the value at index is edited in something other than a
        field to type in.

        :rtype: bool
        """
        return (attr_editors.by_type() and
                self.value_type(index) in attr_editors.LIST_TYPES)

    def createEditor(self, parent, option, index):
        editor = self.property_editor
        as_text, self.as_text = self.as_text, False
        # Reached with Tab from the cell before, a list is typed too: a
        # dialog opening while tabbing through cells is nobody's wish.
        as_text = as_text or self.tabbing or not attr_editors.by_type()
        nxt_type = 'raw' if as_text else self.value_type(index)
        # A list from a token is edited as what it resolves to.
        value = index.data(TYPED_ROLE)
        if (nxt_type in attr_editors.LIST_TYPES and
                attr_editors.list_value(value) is None):
            nxt_type = 'raw'
        if nxt_type in attr_editors.LIST_TYPES:
            attr_name = index.sibling(index.row(), COLUMNS.name).data(
                QtCore.Qt.EditRole)
            # Once the table is done with the double click.
            # A value that is only a token is linked to what it gives.
            raw = index.data(QtCore.Qt.EditRole) or ''
            link = raw.strip() if (attr_editors.is_token(raw) and
                                   raw.strip() != value.strip()) else None
            QtCore.QTimer.singleShot(0, partial(self.edit_list, attr_name,
                                                value, link))
            return None
        # A number from a token is typed as its token, which its arrows
        # in the cell step past. Text, however long, is typed in a field
        # that grows to show all of it.
        raw_type = determine_nxt_type(index.data(QtCore.Qt.EditRole))
        if as_text or raw_type not in attr_editors.NUMBER_TYPES:
            return self.growing(TokenTextEdit(
                editor.stage_model, editor.node_path, parent))
        line_edit = TokenLineEdit(editor.stage_model, editor.node_path,
                                  parent)
        number_edit = attr_editors.NumberEdit(parent)
        number_edit.setLineEdit(line_edit)
        return number_edit

    def setEditorData(self, editor, index):
        if isinstance(editor, attr_editors.NumberEdit):
            editor.set_text(index.data(QtCore.Qt.EditRole) or '')
            editor.selectAll()
            return
        super(AttrValueDelegate, self).setEditorData(editor, index)

    def setModelData(self, editor, model, index):
        if isinstance(editor, attr_editors.NumberEdit):
            model.setData(index, editor.text(), QtCore.Qt.EditRole)
            return
        super(AttrValueDelegate, self).setModelData(editor, model, index)

    def view_actions(self):
        """The editor's actions that show values raw, resolved or
        cached, for the list editor to switch the view with too.

        :rtype: list
        """
        display = getattr(self.property_editor.main_window,
                          'display_actions', None)
        if display is None:
            return []
        return [display.raw_action, display.resolve_action,
                display.cached_action]

    def edit_list(self, attr_name, value, link=None):
        """Open the list editor on one of the node's attributes, in place
        of the one that was open, unless that one has changes, which is
        brought to the front instead, for its OK or Cancel.

        :param attr_name: the attribute's name
        :param value: its value, as raw text, or what its token resolves
            to when it is only one
        :param link: that token, see ListEditor
        :rtype: attr_editors.ListEditor
        """
        editor = self.property_editor
        if self.list_editor is not None:
            if self.list_editor.isVisible() and self.list_editor.changed():
                # Its changes are not thrown away unseen.
                self.list_editor.raise_()
                self.list_editor.activateWindow()
                return self.list_editor
            if self.list_editor.isVisible():
                self.list_editor.reject()
            self.list_editor.deleteLater()
        self.list_editor = attr_editors.ListEditor(
            editor.stage_model, editor.node_path, attr_name, value,
            parent=editor,
            line_edit=partial(TokenLineEdit, editor.stage_model,
                              editor.node_path),
            view_actions=self.view_actions(), link=link)
        self.list_editor.show()
        self.list_editor.raise_()
        self.list_editor.activateWindow()
        return self.list_editor


class HistoricalContextMenu(QtWidgets.QMenu):
    class LINKS(object):
        SOURCE = 'source'
        VALUE = 'value'

    def __init__(self, parent, node_path, attr_name, stage_model,
                 title='Historical Values', label_fmt=None,
                 link_to=LINKS.SOURCE, truncate_left=False):
        self.colors = []
        self.mouse_pos = QtCore.QPoint(0, 0)
        self.mouse_pressed = False
        super(HistoricalContextMenu, self).__init__(title=title, parent=parent)
        self.add_historcal_value_actions(node_path, attr_name, stage_model,
                                         truncate_left, link_to, label_fmt)

    def mouseMoveEvent(self, event):
        super(HistoricalContextMenu, self).mouseMoveEvent(event)
        self.mouse_pos = event.pos()

    def mousePressEvent(self, event):
        super(HistoricalContextMenu, self).mousePressEvent(event)
        self.mouse_pressed = True

    def mouseReleaseEvent(self, event):
        super(HistoricalContextMenu, self).mouseReleaseEvent(event)
        self.mouse_pressed = False

    def paintEvent(self, event):
        painter = QtGui.QPainter()
        fm = QtGui.QFontMetrics(self.font())
        painter.begin(self)
        y = 0
        y_txt = fm.height() * .5

        self.rect().setHeight(self.rect().height() + y)
        step = self.rect().height() / len(self.actions())
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        data = []
        x_offset = self.rect().width()
        option = QtWidgets.QStyleOptionButton()
        option.initFrom(self)
        for action in self.actions():
            color = getattr(action, 'color', theme.BASE)
            rect = QtCore.QRect(0, y, self.rect().width(), step)
            x = fm.boundingRect(action.text()).width()
            x_pos = (rect.width() - x) * .5
            if x_pos < x_offset:
                x_offset = x_pos
            item_data = {'rect': rect, 'color': color, 'text': action.text(),
                         'y': y}
            data += [item_data]
            y += step

        for item_data in data:
            color = QtGui.QColor(item_data['color'])
            rect = item_data['rect']
            if rect.contains(self.mouse_pos):
                if self.mouse_pressed:
                    mult = 110
                else:
                    mult = 80
                color.setAlpha(mult)
            else:
                color.setAlpha(50)
            painter.fillRect(rect, color)
            color = QtCore.Qt.white
            painter.setPen(color)
            painter.drawText(x_offset, rect.height() - y_txt +
                             item_data['y'], item_data['text'])

        painter.end()

    def add_historcal_value_actions(self, node_path, attr_name,
                                    stage_model, truncate_left=False,
                                    link_to=LINKS.SOURCE, label_fmt=None):
        """Adds menu actions representing each historical value for the given
        node_path and attr_name. If truncate_left is True the any characters
        over the HISTORICAL_MAX_CHARS limit will be removed from the left of the
        string. Otherwise they will be removed from the right.
        Default text_mode will result in: "/node.attr  123"
        :param node_path: String of node path
        :param attr_name: String of attr name
        :param stage_model: StageModel
        :param link_to: LINKS.SOURCE or LINKS.VALUE tells the stage model
        what data to try and select and focus to
        :param label_fmt: String ready for formatting
            i.e.: '{source}.{attr_name}  {value}'
        Valid format keys are:
                source
                attr_name
                value
        :param truncate_left: bool
        :return: None
        """
        if attr_name != INTERNAL_ATTRS.INSTANCE_PATH:
            historicals = stage_model.get_historical_opinions(node_path,
                                                              attr_name)
        else:
            historicals = stage_model.get_instance_trace(node_path)
        if not historicals:
            action = self.addAction('No Historical Opinions')
            action.setEnabled(False)
        if attr_name in INTERNAL_ATTRS.SAVED:
            attr_name = INTERNAL_ATTRS.as_save_key(attr_name)
        for historical in historicals:
            layer, source = historical.get(META_ATTRS.SOURCE)
            color = stage_model.get_layer_color(layer)
            val = historical.get(META_ATTRS.VALUE) or ''
            char_count = len(val)
            if link_to == self.LINKS.SOURCE:
                link = source
            else:
                link = val
            if char_count > HISTORICAL_MAX_CHARS:
                if truncate_left:
                    val = '...' + val[char_count - HISTORICAL_MAX_CHARS:]
                else:
                    val = val[:HISTORICAL_MAX_CHARS] + '...'
            if label_fmt is None:
                pref_key = user_dir.USER_PREF.HISTORICAL_LABEL_FORMAT
                default_fmt = '{source}.{attr_name}  {value}'
                label_fmt = user_dir.user_prefs.get(pref_key, default_fmt)
            text = label_fmt.format(source=source, attr_name=attr_name,
                                    value=val)
            func = partial(stage_model.select_and_frame, link)
            action = self.addAction(text, func)
            action.color = color


class NodePositionSpinbox(QtWidgets.QSpinBox):
    """A position field, telling a step apart from a typed value.

    stepChanged says how far the arrows, the arrow keys or the wheel moved
    it, so selected nodes can all be offset by that much. valueTyped says
    a value was typed and accepted, with Return or by leaving the field,
    so they can all be put there. Leaving a field nobody typed in says
    nothing, where editingFinished would.
    """
    stepChanged = QtCore.Signal(int)
    valueTyped = QtCore.Signal()

    def __init__(self, parent=None):
        super(NodePositionSpinbox, self).__init__(parent)
        self.typed = False
        self.lineEdit().textEdited.connect(self.on_text_edited)
        self.editingFinished.connect(self.on_editing_finished)

    def on_text_edited(self, *args):
        self.typed = True

    def on_editing_finished(self):
        if not self.typed:
            return
        self.typed = False
        self.valueTyped.emit()

    def stepBy(self, step):
        if self.typed:
            # Stepping from a half typed value: take what was typed first,
            # so the step is from there.
            self.interpretText()
            self.on_editing_finished()
        value = self.value()
        super(NodePositionSpinbox, self).stepBy(step)
        if self.value() != value:
            self.stepChanged.emit(self.value() - value)


class LineEdit(QtWidgets.QLineEdit):
    accept = QtCore.Signal()
    cancel = QtCore.Signal()
    focus_changed = QtCore.Signal(bool)

    def __init__(self, parent=None):
        # Cheat because hasFocus is the parent not the actual line
        self.has_focus = False
        self.focus_in_val = ''
        super(LineEdit, self).__init__(parent)

    def keyPressEvent(self, event):
        # accept edit
        if event.key() in (QtCore.Qt.Key_Enter, QtCore.Qt.Key_Return):
            self.accept.emit()
            self.clearFocus()

        # cancel edit
        elif event.key() == QtCore.Qt.Key_Escape:
            self.cancel.emit()

        # pass
        else:
            return QtWidgets.QLineEdit.keyPressEvent(self, event)

    def focusInEvent(self, event):
        super(LineEdit, self).focusInEvent(event)
        self.focus_changed.emit(True)
        self.has_focus = True

    def focusOutEvent(self, event):
        super(LineEdit, self).focusOutEvent(event)
        self.has_focus = False
        self.focus_changed.emit(False)


class TextEdit(QtWidgets.QTextEdit):

    accept = QtCore.Signal()
    cancel = QtCore.Signal()

    def __init__(self, parent, name):
        super(TextEdit, self).__init__(parent=parent)
        self.layer_colors = []
        self.setObjectName(name)

    def focusOutEvent(self, event):
        super(TextEdit, self).focusOutEvent(event)
        self.accept.emit()


class OverlayWidget(QtWidgets.QWidget):

    def __init__(self, parent=None):
        super(OverlayWidget, self).__init__(parent)
        self._parent = parent
        self.ext_color = QtGui.QColor(62, 62, 62, 190)
        self.base_color = QtGui.QColor(62, 62, 62, 0)
        self.main_color = self.base_color
        self.setWindowFlags(QtCore.Qt.FramelessWindowHint)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.data_state = ''

    def paintEvent(self, event):
        painter = QtGui.QPainter()
        painter.begin(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        # actual_display_state
        self.data_state = DATA_STATE.RAW
        if self.data_state == DATA_STATE.RAW:
            color = QtGui.QColor(100, 0, 0, 200)
            painter.fillRect(self.parent().rect(),
                             QtGui.QBrush(color, QtCore.Qt.BDiagPattern))
        painter.end()

    def update(self):
        self.setGeometry(self.parent().rect())
        super(OverlayWidget, self).update()


_neutral_text = []


def neutral_text():
    """Whether rows are in neutral text, bright where the node sets the
    value and softer where it does not, with their layer shown as a color
    in the row header, rather than in their layer's color.

    Layer colors are dark enough to carry white text, so as text on the
    dark panel the inherited rows, darkened further, are hard to read.
    Off by default, see View > Options > Neutral Property Text, or Preferences > Panels.
    """
    if not _neutral_text:
        _neutral_text.append(bool(user_dir.user_prefs.get(
            user_dir.USER_PREF.NEUTRAL_PROPERTY_TEXT, False)))
    return _neutral_text[0]


_stacked_chips = []


def stacked_chips():
    """Whether each row has a chip with a band for every layer that sets
    its attribute, the one its value comes from at the top, in the row
    header, with the text as neutral_text has it. Off by default, see View
    > Options > Stacked Layer Chips, or Preferences > Panels.
    """
    if not _stacked_chips:
        _stacked_chips.append(bool(user_dir.user_prefs.get(
            user_dir.USER_PREF.STACKED_LAYER_CHIPS, False)))
    return _stacked_chips[0]


def set_stacked_chips(state):
    """Turn stacked_chips on or off, and remember it."""
    state = bool(state)
    del _stacked_chips[:]
    _stacked_chips.append(state)
    user_dir.user_prefs[user_dir.USER_PREF.STACKED_LAYER_CHIPS] = state


def set_neutral_text(state):
    """Turn neutral_text on or off, and remember it."""
    state = bool(state)
    del _neutral_text[:]
    _neutral_text.append(state)
    user_dir.user_prefs[user_dir.USER_PREF.NEUTRAL_PROPERTY_TEXT] = state


class LOCALITIES:
    code = '0.Code'
    local = '1.Local'
    inherited = '2.Parent'
    instanced = '3.Inst'
    # A parameter of the graph a sub-graph node runs that the node does
    # not set, see nxt_editor.sub_graphs
    sub_graph = '4.Graph'


class COLUMNS:
    name = 0
    value = 1
    nxt_type = 2
    source = 3
    locality = 4
    comment = 5

    @classmethod
    def column_dict_to_list(cls, columns_dict):
        """Helper method for sorting row data correctly. This allows for
        easy changes to row data in the future.
        """
        columns = ['', '', '', '', '', '']
        for k, v in columns_dict.items():
            columns[k] = v
        return columns


def line_edit_style_factory(txt_color='{TEXT}', tgt_layer_color='white',
                            bg_color='{SUNKEN}', chip_color=None):
    """Generates a string of a qss style sheet for a line edit. Colors can be
    supplied as strings of color name or hex value. If a color arg receives
    a tuple we assume it is either an rgb or rgba tuple.
    :param txt_color: Color the text of the line edit should be.
    :param tgt_layer_color: The color of the current target layer.
    :param bg_color: The color that will fill the background of the line eidit.
    :param chip_color: a color for a chip along the field's left edge, the
        layer its value comes from, or None for no chip
    :return: string of qss, for theme.style
    """

    def handle_rgb(color_tuple):
        """Assumes the tuple is rgba or rgb (len 4 or 3)"""
        val = ','.join([str(i) for i in color_tuple])
        if len(color_tuple) == 4:
            rgb = 'rgba({})'.format(val)
        else:
            rgb = 'rgb({})'.format(val)
        return rgb
    if isinstance(bg_color, tuple):
        bg_color = handle_rgb(bg_color)
    chip = ''
    if chip_color:
        chip = '; border-left: 5px solid %s' % chip_color
    style = '''
                QTextEdit,
                QLineEdit {
                    border-radius: 11px;
                    border: 1px solid transparent%s;
                    background-color: %s;
                    color: %s
                }

                QTextEdit:hover,
                QLineEdit:hover {
                    border: 1px solid %s%s
                }

                QTextEdit:focus,
                QLineEdit:focus {
                    border: 2px solid %s%s
                }
                ''' % (chip, bg_color, txt_color, tgt_layer_color, chip,
                       tgt_layer_color, chip)
    return style
