"""Variables: the values a node's code can see where it is stopped at a
line breakpoint.

The function's own names when stopped in one, and the graph's: its global
variables, STAGE and self. Open any of them to look inside, and type an
expression to see its value there. It shows itself when the code stops.
See nxt.debugger.
"""
# Builtin
import logging
import reprlib

# External
from Qt import QtCore, QtWidgets

# Internal
import nxt_editor
from nxt import debugger
from nxt_editor import theme
from nxt_editor.constants import FONTS
from nxt_editor.dockwidgets.dock_widget_base import DockWidgetBase

logger = logging.getLogger(nxt_editor.LOGGER_NAME)

NAME, TYPE, VALUE = range(3)
# Kept on an item that can be opened: where its value is in
# VariablesView.values. The value itself is not given to Qt, which would
# turn a dict into one of its own.
VALUE_ROLE = QtCore.Qt.UserRole + 1
EMPTY = 'Values show here while a node\'s code is stopped at a line ' \
        'breakpoint. Click a line number in the Code Editor to set one.'

_repr = reprlib.Repr()
_repr.maxstring = 200
_repr.maxother = 200
_repr.maxlist = _repr.maxtuple = _repr.maxset = _repr.maxdict = 10


def short_repr(value):
    try:
        return _repr.repr(value)
    except Exception as err:  # A value's own repr can raise anything.
        return '<repr failed: {}>'.format(err)


class VariablesView(DockWidgetBase):

    def __init__(self, parent=None):
        super(VariablesView, self).__init__(title='Variables', parent=parent,
                                            minimum_width=250)
        self.setObjectName('Variables')
        main = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(main)
        layout.setContentsMargins(self.MARGIN, self.MARGIN, self.MARGIN,
                                  self.MARGIN)
        layout.setSpacing(self.MARGIN)
        self.setWidget(main)
        self.values = []

        self.where_label = QtWidgets.QLabel(EMPTY)
        self.where_label.setWordWrap(True)
        theme.style(self.where_label, 'color: {TEXT_DIM};')
        layout.addWidget(self.where_label)

        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(['Name', 'Type', 'Value'])
        self.tree.setFont(FONTS.monospace_font(9))
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(True)
        self.tree.itemExpanded.connect(self.fill)
        layout.addWidget(self.tree, 1)

        self.expression = QtWidgets.QLineEdit()
        self.expression.setPlaceholderText('Evaluate where the code is '
                                           'stopped, then Enter')
        self.expression.setFont(FONTS.monospace_font(9))
        self.expression.returnPressed.connect(self.evaluate)
        layout.addWidget(self.expression)
        self.show_paused()

    def set_stage_model_connections(self, model, connect):
        self.model_signal_connections = [
            (model.line_paused, self.on_line_paused),
        ]
        super(VariablesView, self).set_stage_model_connections(model,
                                                               connect)

    def set_stage_model(self, stage_model):
        super(VariablesView, self).set_stage_model(stage_model)
        self.show_paused()

    def on_stage_model_destroyed(self):
        super(VariablesView, self).on_stage_model_destroyed()
        self.stage_model = None
        self.show_paused()

    @property
    def paused(self):
        return self.stage_model and self.stage_model.paused_at

    def on_line_paused(self, node_path, line):
        if node_path and self.isHidden():
            self.show()
            self.raise_()
        self.show_paused()

    def show_paused(self):
        """Show the values where the code is stopped, or that it is not."""
        self.tree.clear()
        self.values = []
        paused = self.paused
        self.expression.setEnabled(bool(paused))
        if not paused:
            self.where_label.setText(EMPTY)
            return
        self.where_label.setText('Stopped at line {} of {}'.format(
            paused.line, paused.node_path))
        for section, names in paused.variables():
            top = QtWidgets.QTreeWidgetItem([section, '', ''])
            first = top.font(NAME)
            first.setBold(True)
            top.setFont(NAME, first)
            self.tree.addTopLevelItem(top)
            for name, value in sorted(names.items()):
                top.addChild(self.value_item(name, value))
            top.setExpanded(True)
        self.tree.resizeColumnToContents(NAME)

    def value_item(self, name, value):
        item = QtWidgets.QTreeWidgetItem(
            [name, type(value).__name__, short_repr(value)])
        item.setToolTip(VALUE, short_repr(value))
        if debugger.members(value, limit=1):
            item.setData(NAME, VALUE_ROLE, len(self.values))
            self.values.append(value)
            # Filled when opened, see fill.
            item.setChildIndicatorPolicy(
                QtWidgets.QTreeWidgetItem.ShowIndicator)
        return item

    def fill(self, item):
        """What is inside a value, the first time it is opened."""
        if item.childCount() or item.data(NAME, VALUE_ROLE) is None:
            return
        value = self.values[item.data(NAME, VALUE_ROLE)]
        for name, value in debugger.members(value):
            item.addChild(self.value_item(name, value))
        if not item.childCount():
            item.setChildIndicatorPolicy(
                QtWidgets.QTreeWidgetItem.DontShowIndicator)

    def evaluate(self):
        paused = self.paused
        text = self.expression.text().strip()
        if not (paused and text):
            return
        try:
            value = paused.evaluate(text)
        except Exception as err:  # Whatever the expression raises.
            item = QtWidgets.QTreeWidgetItem(
                [text, type(err).__name__, str(err)])
        else:
            item = self.value_item(text, value)
        self.tree.insertTopLevelItem(0, item)
        self.tree.setCurrentItem(item)
