"""Which of the Property Editor's columns show.

One preference holds the columns hidden, so a column added later shows
until someone hides it. The preference's chips, see ColumnChips, and the
menu of the table's header, see columns_menu, both set it, and the table
takes it as it changes. Name and Value always show, the table means
nothing without them, so neither offers them.
"""
# External
from Qt import QtCore, QtWidgets

# Internal
from nxt_editor import theme, user_dir

PREF_KEY = user_dir.USER_PREF.PROPERTY_HIDDEN_COLUMNS

#: The columns in the table's order, as COLUMNS names them, with their
#: headers.
COLUMNS = (('name', 'Name'), ('value', 'Value'), ('nxt_type', 'Type'),
           ('source', 'Source'), ('locality', 'Locality'),
           ('comment', 'Comment'))
LABELS = dict(COLUMNS)
#: Shown whatever the preference says, and so not offered.
LOCKED = ('name', 'value')
#: The columns that can be hidden, in the table's order.
OPTIONAL = tuple((key, label) for key, label in COLUMNS
                 if key not in LOCKED)


def hidden_columns():
    """The columns hidden, in the table's order. What cannot be hidden,
    or is no column, is left out.

    :rtype: list
    """
    stored = user_dir.user_prefs.get(PREF_KEY, []) or []
    if not isinstance(stored, (list, tuple)):
        return []
    return [key for key, _label in OPTIONAL if key in stored]


def set_hidden_columns(keys):
    """Hide the columns keys, and show the rest."""
    keys = [key for key, _label in OPTIONAL if key in keys]
    if keys != hidden_columns() or PREF_KEY not in user_dir.user_prefs:
        user_dir.user_prefs[PREF_KEY] = keys


def set_column_hidden(key, hidden):
    """Hide or show the column key."""
    keys = [k for k in hidden_columns() if k != key]
    if hidden:
        keys.append(key)
    set_hidden_columns(keys)


class StayOpenMenu(QtWidgets.QMenu):
    """A menu a check item is toggled in without it closing, so several
    can be toggled at once."""

    def mouseReleaseEvent(self, event):
        action = self.activeAction()
        if (action is not None and action.isEnabled() and
                action.isCheckable()):
            action.trigger()
            return
        super(StayOpenMenu, self).mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        action = self.activeAction()
        if (event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter,
                            QtCore.Qt.Key_Space) and
                action is not None and action.isEnabled() and
                action.isCheckable()):
            action.trigger()
            return
        super(StayOpenMenu, self).keyPressEvent(event)


def columns_menu(parent=None):
    """The table header's menu: a check item for each column that can be
    hidden, and Show All Columns.

    :rtype: QtWidgets.QMenu
    """
    menu = StayOpenMenu(parent)
    title = menu.addAction('Columns')
    title.setEnabled(False)
    menu.addSeparator()
    hidden = hidden_columns()
    items = {}
    for key, label in OPTIONAL:
        action = menu.addAction(label)
        action.setCheckable(True)
        action.setChecked(key not in hidden)
        action.toggled.connect(
            lambda on, k=key: set_column_hidden(k, not on))
        items[key] = action
    menu.addSeparator()
    show_all = menu.addAction('Show All Columns',
                              lambda: set_hidden_columns([]))
    show_all.setEnabled(bool(hidden))

    def follow(key):
        # Set from anywhere, the preferences as well.
        if key != PREF_KEY:
            return
        now = hidden_columns()
        for k, action in items.items():
            blocked = action.blockSignals(True)
            action.setChecked(k not in now)
            action.blockSignals(blocked)
        show_all.setEnabled(bool(now))
    user_dir.user_prefs.signals.changed.connect(follow)
    menu.destroyed.connect(
        lambda *args: _disconnect(user_dir.user_prefs.signals.changed,
                                  follow))
    menu.items = items
    menu.show_all = show_all
    return menu


def _disconnect(signal, slot):
    try:
        signal.disconnect(slot)
    except (RuntimeError, TypeError):
        pass


CHIP_STYLE = '''
QToolButton {
    background: {SUNKEN}; color: {TEXT_DIM};
    border: 1px solid {BORDER}; border-radius: 3px; padding: 0px;
}
QToolButton:hover { background: {HOVER}; }
QToolButton:checked {
    background: {ACCENT_DIM}; color: {TEXT};
    border: 1px solid {ACCENT_STRONG};
}
QToolButton:checked:hover { background: {HOVER}; }
QToolButton:focus { border: 1px solid {ACCENT}; }
'''


class ColumnChips(QtWidgets.QWidget):
    """The preference's editor: a chip for each column that can be hidden,
    two to a row, filled while it shows.
    """
    CHIP_WIDTH = 68
    CHIP_HEIGHT = 22
    PER_ROW = 2

    #: The columns hidden, after a chip was clicked.
    changed = QtCore.Signal(list)

    def __init__(self, parent=None):
        super(ColumnChips, self).__init__(parent)
        layout = QtWidgets.QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(6)
        self.chips = {}
        for i, (key, label) in enumerate(OPTIONAL):
            chip = QtWidgets.QToolButton(self)
            chip.setText(label)
            chip.setCheckable(True)
            chip.setFixedSize(self.CHIP_WIDTH, self.CHIP_HEIGHT)
            chip.setFont(theme.font())
            chip.setFocusPolicy(QtCore.Qt.TabFocus)
            theme.style(chip, CHIP_STYLE)
            chip.setToolTip('Show the {} column'.format(label))
            chip.toggled.connect(self.on_toggled)
            layout.addWidget(chip, i // self.PER_ROW, i % self.PER_ROW)
            self.chips[key] = chip
        self.set_hidden(hidden_columns())

    def hidden(self):
        return [key for key, _label in OPTIONAL
                if not self.chips[key].isChecked()]

    def set_hidden(self, keys):
        for key, chip in self.chips.items():
            blocked = chip.blockSignals(True)
            chip.setChecked(key not in keys)
            chip.blockSignals(blocked)

    def on_toggled(self, *args):
        self.changed.emit(self.hidden())
