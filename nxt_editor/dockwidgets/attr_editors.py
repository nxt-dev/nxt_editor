"""Editors for attribute values, by the type of the value.

A number is edited in a field with arrows to step it, and a list or a
tuple in a dialog listing its items, to add, remove, edit, reorder and
sort them, or to fill it with what is selected in the host. The Property
Editor chooses between them, see its AttrValueDelegate.

A value's type is what its text reads as, so every editor still gives
back text, and the number field takes anything that can be typed: a token
or a word in place of the number is how its type is changed.
"""
# Builtin
import contextlib
import logging
import re
from ast import literal_eval
from decimal import Decimal, InvalidOperation, localcontext

# External
from Qt import QtWidgets
from Qt import QtGui
from Qt import QtCore

# Internal
from nxt_editor import (colors, host_selection, theme, typed_keys,
                        vector_icons, LOGGER_NAME)
from nxt_editor.dialogs import NxtConfirmDialog

logger = logging.getLogger(LOGGER_NAME)

NUMBER_TYPES = ('int', 'float')
LIST_TYPES = ('list', 'tuple')
#: What an arrow adds to a float. Page Up and Down add ten times as much.
FLOAT_STEP = Decimal('0.1')
#: Splits text around the numbers in it, to sort arm_2 before arm_10.
NUMBER_SPLIT = re.compile(r'(\d+)')
#: Raised by literal_eval for text that is not a Python literal.
NOT_LITERAL = (ValueError, SyntaxError, TypeError, MemoryError,
               RecursionError)


def text_number(text):
    """The number text is, to step it.

    :return: an int, a Decimal for a float, or None if it is neither
    :rtype: int or Decimal or None
    """
    text = (text or '').strip()
    try:
        return int(text)
    except ValueError:
        pass
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def stepped_text(text, steps):
    """text with its number moved by a count of steps: by one each for an
    int, by FLOAT_STEP for a float, which keeps the decimals it had.

    :return: the new text, or None when text is not a number
    :rtype: str or None
    """
    number = text_number(text)
    if number is None:
        return None
    if isinstance(number, int):
        return str(number + steps)
    with localcontext() as context:
        # Every digit it has is kept, however many.
        context.prec = max(context.prec, len(text) + 8)
        stepped = format(number + FLOAT_STEP * steps, 'f')
    # Still a float when the decimals are gone.
    return stepped if '.' in stepped else stepped + '.0'


class NumberEdit(QtWidgets.QAbstractSpinBox):
    """A field for a number with arrows to step it, by the arrows, the
    arrow keys, Page Up and Down or the mouse wheel. Anything can be typed
    in it, and it only steps while what is in it is a number.

    Give it the line edit to type in with setLineEdit, to complete tokens
    in it for one.
    """

    def __init__(self, parent=None):
        super(NumberEdit, self).__init__(parent)
        self.setFrame(False)
        self.setAccelerated(True)
        # One frame around the two of them, and room for the text in a
        # table's row: the line edit would bring a frame of its own.
        self.setStyleSheet(
            'QAbstractSpinBox { padding: 0px; border-radius: 0px; } '
            'QAbstractSpinBox QLineEdit { border: none; padding: 0px 3px; '
            'background: transparent; }')

    def text(self):
        return self.lineEdit().text()

    def set_text(self, text):
        self.lineEdit().setText(text)

    def stepEnabled(self):
        if self.isReadOnly() or text_number(self.text()) is None:
            return QtWidgets.QAbstractSpinBox.StepNone
        return (QtWidgets.QAbstractSpinBox.StepUpEnabled |
                QtWidgets.QAbstractSpinBox.StepDownEnabled)

    def stepBy(self, steps):
        stepped = stepped_text(self.text(), steps)
        if stepped is None:
            return
        self.set_text(stepped)
        self.selectAll()


def parse_item(text):
    """The value a list item's text stands for: what it reads as when it
    is a Python literal, such as 5, 0.5 or 'quoted', and the text itself
    as a string when it is not, so names need no quotes.
    """
    try:
        return literal_eval(text)
    except NOT_LITERAL:
        return text


def editable_list(text):
    """Whether a value's text is a list or tuple that can be written
    back as it is read: not one holding what has no literal of its own,
    such as the infinity 1e999 reads as.

    :rtype: bool
    """
    try:
        value = literal_eval(text)
        if not isinstance(value, (list, tuple)):
            return False
        return repr(literal_eval(repr(value))) == repr(value)
    except NOT_LITERAL:
        return False


def item_text(value):
    """The text a list item's value is shown and edited as, which
    parse_item reads back as the same value. A string is shown without
    quotes unless that would read as something else.

    :rtype: str
    """
    if isinstance(value, str) and value.strip():
        parsed = parse_item(value)
        if isinstance(parsed, str) and parsed == value:
            return value
    return repr(value)


def text_items(text):
    """The items of a list or a tuple written as text.

    :return: the items, or None when text is neither
    :rtype: list or None
    """
    try:
        value = literal_eval(text)
    except NOT_LITERAL:
        return None
    if not isinstance(value, (list, tuple)):
        return None
    return list(value)


def pasted_items(text):
    """The items in pasted text: those of a list or a tuple if it is
    one, otherwise one for each line, or for each comma on a single line.

    :rtype: list
    """
    items = text_items(text.strip())
    if items is not None:
        return items
    lines = text.splitlines()
    if len(lines) < 2:
        lines = text.split(',')
    return [parse_item(line.strip()) for line in lines if line.strip()]


def item_type(text):
    """The name of the type a list item's text stands for, as the Property
    Editor names types: 'str', 'int', 'float', 'bool', 'None', 'list'...

    :rtype: str
    """
    name = type(parse_item(text)).__name__
    return 'None' if name == 'NoneType' else name


def _chevron(points):
    def paint(painter, color):
        pen = QtGui.QPen(QtGui.QColor(color), 2.0)
        pen.setCapStyle(QtCore.Qt.RoundCap)
        pen.setJoinStyle(QtCore.Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawPolyline(QtGui.QPolygonF(
            [QtCore.QPointF(x, y) for x, y in points]))
    return vector_icons.colored(paint, vector_icons.GREY,
                                hover=vector_icons.LIGHT)


def up_icon():
    return _chevron(((3.5, 10.5), (8.5, 5.5), (13.5, 10.5)))


def down_icon():
    return _chevron(((3.5, 5.5), (8.5, 10.5), (13.5, 5.5)))


class IconButton(QtWidgets.QAbstractButton):
    """A small button that is an icon, on a lighter ground under the
    mouse, and fainter when there is nothing for it to act on."""
    ICON = 14

    def __init__(self, icon, parent=None):
        super(IconButton, self).__init__(parent)
        self.setIcon(icon)
        self.setFixedSize(26, 24)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setAttribute(QtCore.Qt.WA_Hover)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        hover = self.isEnabled() and (self.underMouse() or self.isDown())
        if hover:
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(theme.color(
                theme.PRESSED if self.isDown() else theme.HOVER))
            painter.drawRoundedRect(QtCore.QRectF(self.rect()), 4, 4)
        if not self.isEnabled():
            mode = QtGui.QIcon.Disabled
        else:
            mode = QtGui.QIcon.Active if hover else QtGui.QIcon.Normal
        rect = QtCore.QRect(0, 0, self.ICON, self.ICON)
        rect.moveCenter(self.rect().center())
        self.icon().paint(painter, rect, QtCore.Qt.AlignCenter, mode)
        painter.end()


class ItemDelegate(QtWidgets.QStyledItemDelegate):
    """Draws a list's item as its place in the list, a dot in the color of
    its type and its text, with the type named at the right when it is
    not a string. Items are typed in the line edit line_edit makes.

    :param line_edit: line_edit(parent) giving a QLineEdit, or None for a
        plain one
    """
    ROW_HEIGHT = 24
    GUTTER = 30      # the item's place, right aligned in it
    DOT_X = 9        # the dot's center, from the gutter
    DOT_RADIUS = 3.5
    TEXT_X = 19      # where the text starts, from the gutter
    PAD = 8

    def __init__(self, item_list, line_edit=None):
        super(ItemDelegate, self).__init__(item_list)
        self.item_list = item_list
        self.line_edit = line_edit

    def initStyleOption(self, option, index):
        super(ItemDelegate, self).initStyleOption(option, index)
        # The style draws the row's ground, the rest is drawn in paint.
        option.text = ''

    def sizeHint(self, option, index):
        size = super(ItemDelegate, self).sizeHint(option, index)
        return QtCore.QSize(size.width(), self.ROW_HEIGHT)

    def paint(self, painter, option, index):
        super(ItemDelegate, self).paint(painter, option, index)
        text = index.data(QtCore.Qt.DisplayRole) or ''
        rect = QtCore.QRect(option.rect)
        selected = bool(option.state & QtWidgets.QStyle.State_Selected)
        missing = text in self.item_list.missing
        kind = item_type(text)
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        small = theme.font(theme.SMALL_PX)
        faint = theme.color(theme.TEXT_DIM if selected else theme.TEXT_FAINT)
        # Its place in the list, counted from 0 as code does.
        painter.setFont(small)
        painter.setPen(faint)
        painter.drawText(
            QtCore.QRect(rect.left(), rect.top(), self.GUTTER - 6,
                         rect.height()),
            QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight, str(index.row()))
        left = rect.left() + self.GUTTER
        dot = QtGui.QColor(colors.ATTR_COLORS.get(kind, QtCore.Qt.gray))
        if missing:
            dot.setAlphaF(0.35)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(dot)
        painter.drawEllipse(QtCore.QPointF(left + self.DOT_X,
                                           rect.center().y() + 0.5),
                            self.DOT_RADIUS, self.DOT_RADIUS)
        # What it is, when its text alone does not say.
        note = 'not in the scene' if missing else (
            '' if kind == 'str' else kind)
        right = rect.right() - self.PAD
        if note:
            width = QtGui.QFontMetrics(small).horizontalAdvance(note)
            painter.setPen(faint)
            painter.drawText(
                QtCore.QRect(right - width, rect.top(), width, rect.height()),
                QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight, note)
            right -= width + self.PAD
        font = QtGui.QFont(option.font)
        font.setItalic(missing)
        painter.setFont(font)
        if missing:
            color = theme.color(theme.TEXT_DIM)
        elif selected:
            color = QtGui.QColor(QtCore.Qt.white)
        else:
            color = theme.color(theme.TEXT)
        painter.setPen(color)
        text_rect = QtCore.QRect(left + self.TEXT_X, rect.top(),
                                 max(0, right - left - self.TEXT_X),
                                 rect.height())
        painter.drawText(
            text_rect, QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
            QtGui.QFontMetrics(font).elidedText(
                text, QtCore.Qt.ElideMiddle, text_rect.width()))
        painter.restore()

    def createEditor(self, parent, option, index):
        if self.line_edit is None:
            editor = QtWidgets.QLineEdit(parent)
        else:
            editor = self.line_edit(parent)
        editor.setFrame(False)
        editor.setFont(option.font)
        return editor

    def updateEditorGeometry(self, editor, option, index):
        # Where the text is drawn, so it does not jump when typing starts.
        rect = QtCore.QRect(option.rect)
        rect.setLeft(rect.left() + self.GUTTER + self.TEXT_X - 4)
        editor.setGeometry(rect)


class ItemList(QtWidgets.QListWidget):
    """The items of a list being edited. They are dragged to reorder,
    Delete removes the selected ones, and Ctrl+C and Ctrl+V copy and paste
    them as lines of text.

    :param line_edit: line_edit(parent) giving the QLineEdit an item is
        typed in, see ItemDelegate
    """
    EMPTY_TEXT = ('No items yet.\nDouble click here to add one, or paste '
                  'a list or lines of text.')

    #: A change of several items is over, see batch.
    batch_done = QtCore.Signal()

    def __init__(self, parent=None, line_edit=None):
        super(ItemList, self).__init__(parent)
        #: The texts of the items the host does not have, drawn dimmed.
        self.missing = frozenset()
        #: Above 0 while several items change as one, see batch.
        self.batching = 0
        # The blank item being typed, see edit_new.
        self.adding = None
        self.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        self.setDefaultDropAction(QtCore.Qt.MoveAction)
        self.setUniformItemSizes(True)
        self.setFont(theme.font())
        self.setItemDelegate(ItemDelegate(self, line_edit))
        self.itemDelegate().closeEditor.connect(self.editor_closed)
        self.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_menu)

    def event(self, event):
        # Its own keys and typed letters, before a host's or the window's
        # shortcuts take them. See typed_keys.
        if event.type() == QtCore.QEvent.ShortcutOverride and (
                self.is_own_key(event) or
                typed_keys.wants_typed_key(self, event)):
            event.accept()
            return True
        return super(ItemList, self).event(event)

    @contextlib.contextmanager
    def batch(self):
        """Several items change as one: whoever listens to the list
        waits for batch_done rather than looking at it after each item,
        which is what makes a list of thousands slow."""
        self.batching += 1
        try:
            yield
        finally:
            self.batching -= 1
            if not self.batching:
                self.batch_done.emit()

    @staticmethod
    def moves(event):
        """-1 or 1 for the keys that move the selected items up or down,
        Alt with an arrow, and 0 for any other key."""
        if event.modifiers() & QtCore.Qt.AltModifier:
            return {QtCore.Qt.Key_Up: -1,
                    QtCore.Qt.Key_Down: 1}.get(event.key(), 0)
        return 0

    @staticmethod
    def duplicates(event):
        return bool(event.key() == QtCore.Qt.Key_D and
                    event.modifiers() & QtCore.Qt.ControlModifier)

    @classmethod
    def is_own_key(cls, event):
        if event.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace,
                           QtCore.Qt.Key_Insert, QtCore.Qt.Key_Return,
                           QtCore.Qt.Key_Enter):
            return True
        if cls.moves(event) or cls.duplicates(event):
            return True
        # Undo and redo too, which are not the list's but would otherwise
        # be the host's, undoing in its scene.
        return (event.matches(QtGui.QKeySequence.Copy) or
                event.matches(QtGui.QKeySequence.Paste) or
                event.matches(QtGui.QKeySequence.SelectAll) or
                event.matches(QtGui.QKeySequence.Undo) or
                event.matches(QtGui.QKeySequence.Redo))

    def keyPressEvent(self, event):
        if self.state() == QtWidgets.QAbstractItemView.EditingState:
            super(ItemList, self).keyPressEvent(event)
        elif event.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.remove_selected()
        elif event.key() == QtCore.Qt.Key_Insert:
            self.edit_new()
        elif event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            # Types in the item, and never reaches the dialog's OK.
            if self.currentItem() is not None:
                self.editItem(self.currentItem())
        elif (event.matches(QtGui.QKeySequence.Undo) or
              event.matches(QtGui.QKeySequence.Redo)):
            pass
        elif self.moves(event):
            self.move_selected(self.moves(event))
        elif self.duplicates(event):
            self.duplicate_selected()
        elif event.matches(QtGui.QKeySequence.Copy):
            self.copy_selected()
        elif event.matches(QtGui.QKeySequence.Paste):
            self.paste()
        else:
            super(ItemList, self).keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        # Below the last item: add one there.
        if (event.button() == QtCore.Qt.LeftButton and
                not self.indexAt(event.pos()).isValid()):
            self.clearSelection()
            self.edit_new()
            return
        super(ItemList, self).mouseDoubleClickEvent(event)

    def paintEvent(self, event):
        super(ItemList, self).paintEvent(event)
        if self.count():
            return
        painter = QtGui.QPainter(self.viewport())
        painter.setFont(theme.font())
        painter.setPen(theme.color(theme.TEXT_FAINT))
        painter.drawText(self.viewport().rect().adjusted(16, 16, -16, -16),
                         QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap,
                         self.EMPTY_TEXT)
        painter.end()

    def menu(self):
        """The right click menu, for what is selected now.

        :rtype: QtWidgets.QMenu
        """
        menu = QtWidgets.QMenu(self)
        some = bool(self.selectedItems())
        several = self.count() > 1

        def add(text, slot, enabled=True, shortcut=None):
            action = menu.addAction(text)
            action.triggered.connect(lambda checked=False: slot())
            action.setEnabled(enabled)
            if shortcut:
                action.setShortcut(QtGui.QKeySequence(shortcut))
                action.setShortcutVisibleInContextMenu(True)
            return action
        add('Add Item', self.edit_new, shortcut='Ins')
        add('Edit', lambda: self.editItem(self.currentItem()),
            self.currentItem() is not None, 'F2')
        add('Duplicate', self.duplicate_selected, some, 'Ctrl+D')
        add('Remove', self.remove_selected, some, 'Del')
        menu.addSeparator()
        add('Move Up', lambda: self.move_selected(-1), some, 'Alt+Up')
        add('Move Down', lambda: self.move_selected(1), some, 'Alt+Down')
        menu.addSeparator()
        add('Sort A to Z', self.sort_items, several)
        add('Reverse', self.reverse_items, several)
        add('Remove Duplicates', self.remove_duplicates, several)
        menu.addSeparator()
        add('Copy', self.copy_selected, some, 'Ctrl+C')
        add('Paste', self.paste, shortcut='Ctrl+V')
        add('Select All', self.selectAll, bool(self.count()), 'Ctrl+A')
        return menu

    def show_menu(self, pos):
        self.menu().exec_(self.viewport().mapToGlobal(pos))

    def add_value(self, value, row=None):
        """Add an item for value, at the end or at a row.

        :rtype: QtWidgets.QListWidgetItem
        """
        item = QtWidgets.QListWidgetItem(item_text(value))
        # Not a drop target itself, so a drag lands between items.
        item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable |
                      QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsDragEnabled)
        if row is None:
            self.addItem(item)
        else:
            self.insertItem(row, item)
        return item

    def add_values(self, values, skip_present=False):
        """Add an item for each value at the end, and select them.

        :param skip_present: leave out the values already listed
        :return: how many were added
        :rtype: int
        """
        present = set(self.texts()) if skip_present else set()
        added = []
        with self.batch():
            for value in values:
                text = item_text(value)
                if text in present:
                    continue
                if skip_present:
                    present.add(text)
                added.append(self.add_value(value))
            self.select_items(added)
        return len(added)

    def select_items(self, items):
        if not items:
            return
        with self.batch():
            self.clearSelection()
            for item in items:
                item.setSelected(True)
            self.setCurrentItem(items[-1],
                                QtCore.QItemSelectionModel.NoUpdate)
        self.scrollToItem(items[-1])

    def set_values(self, values):
        with self.batch():
            self.clear()
            for value in values:
                self.add_value(value)

    def set_texts(self, texts):
        with self.batch():
            self.clear()
            for text in texts:
                self.add_value('').setText(text)

    def texts(self, selected=False):
        """Each item's text, top to bottom.

        :param selected: only the selected items'
        :rtype: list
        """
        items = [self.item(row) for row in range(self.count())]
        return [item.text() for item in items
                if not selected or item.isSelected()]

    def values(self):
        """What each item stands for, top to bottom. Items left blank are
        left out.

        :rtype: list
        """
        return [parse_item(text) for text in self.texts() if text.strip()]

    def selected_rows(self):
        return sorted(self.row(item) for item in self.selectedItems())

    def remove_selected(self):
        rows = self.selected_rows()
        with self.batch():
            if len(rows) == self.count():
                self.clear()
            for row in reversed(rows if self.count() else []):
                self.takeItem(row)
            if rows and self.count():
                self.setCurrentRow(min(rows[0], self.count() - 1))

    def copy_selected(self):
        texts = self.texts(selected=True)
        if texts:
            QtWidgets.QApplication.clipboard().setText('\n'.join(texts))

    def paste(self):
        self.add_values(pasted_items(
            QtWidgets.QApplication.clipboard().text()))

    def duplicate_selected(self):
        """Put a copy of the selected items after the last of them, and
        select the copies."""
        rows = self.selected_rows()
        if not rows:
            return
        texts = [self.item(row).text() for row in rows]
        copies = []
        with self.batch():
            for offset, text in enumerate(texts, 1):
                item = self.add_value('', rows[-1] + offset)
                item.setText(text)
                copies.append(item)
            self.select_items(copies)

    def move_selected(self, offset):
        """Move the selected items one place up, with -1, or down, with 1,
        keeping them selected."""
        rows = self.selected_rows()
        if not rows:
            return
        if offset < 0:
            blocked = rows[0] == 0
        else:
            blocked = rows[-1] == self.count() - 1
            rows.reverse()
        if blocked:
            return
        with self.batch():
            for row in rows:
                item = self.takeItem(row)
                self.insertItem(row + offset, item)
                item.setSelected(True)
            self.setCurrentRow(rows[0] + offset,
                               QtCore.QItemSelectionModel.NoUpdate)
        self.scrollToItem(self.item(rows[0] + offset))

    def sort_items(self):
        """Order the items by their text, capitals aside, numbers in the
        text by their size: arm_2 before arm_10."""
        def key(text):
            return [(0, int(part), '') if part.isdecimal()
                    else (1, 0, part.lower())
                    for part in NUMBER_SPLIT.split(text)]
        self.set_texts(sorted(self.texts(), key=key))

    def reverse_items(self):
        self.set_texts(self.texts()[::-1])

    def remove_duplicates(self):
        """Keep the first of the items that have the same text.

        :return: how many were removed
        :rtype: int
        """
        texts = self.texts()
        kept = list(dict.fromkeys(texts))
        if len(kept) != len(texts):
            self.set_texts(kept)
        return len(texts) - len(kept)

    def edit_new(self):
        """Add a blank item after the selected ones, or at the end, and
        start typing in it. Return on what was typed starts the next one,
        and leaving it blank ends that."""
        rows = self.selected_rows()
        item = self.add_value('', rows[-1] + 1 if rows else None)
        item.setText('')
        self.clearSelection()
        self.setCurrentItem(item)
        self.adding = item
        self.editItem(item)

    def editor_closed(self, editor, hint):
        item, self.adding = self.adding, None
        if item is None or self.row(item) < 0:
            return
        if not item.text().strip():
            self.takeItem(self.row(item))
            return
        if hint == QtWidgets.QAbstractItemDelegate.SubmitModelCache:
            # Return was pressed: on to the next item.
            QtCore.QTimer.singleShot(0, self.edit_new)


class ListEditor(QtWidgets.QDialog):
    """Edits a list or tuple attribute as a list of its items.

    It stays open beside the editor, so objects can be selected in the
    host and added. Apply and OK set the attribute on the target layer,
    each time as one undo; nothing is set until then, and closing it with
    changes not applied asks first.
    """

    def __init__(self, stage_model, node_path, attr_name, value,
                 parent=None, line_edit=None):
        """
        :param stage_model: StageModel of the graph
        :param node_path: path of the node the attribute is on
        :param attr_name: the attribute's name
        :param value: the attribute's value, as raw text
        :param line_edit: line_edit(parent) giving the QLineEdit an item
            is typed in, to complete tokens in it for one
        """
        super(ListEditor, self).__init__(parent)
        self.stage_model = stage_model
        self.node_path = node_path
        self.attr_name = attr_name
        self.is_tuple = False
        self.original = []
        try:
            parsed = literal_eval(value)
        except NOT_LITERAL:
            parsed = []
        if isinstance(parsed, (list, tuple)):
            self.is_tuple = isinstance(parsed, tuple)
            self.original = list(parsed)
        kind = 'tuple' if self.is_tuple else 'list'
        host_name = host_selection.host_name() or 'Host'

        self.setWindowTitle('{}.{}'.format(node_path, attr_name))
        self.setWindowFlags(self.windowFlags() &
                            ~QtCore.Qt.WindowContextHelpButtonHint)
        self.resize(380, 470)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # What is being edited: the attribute, its type, and its node.
        title_row = QtWidgets.QHBoxLayout()
        self.title = QtWidgets.QLabel(attr_name, self)
        self.title.setTextFormat(QtCore.Qt.PlainText)
        self.title.setFont(theme.font(theme.TEXT_PX + 2,
                                      weight=QtGui.QFont.Medium))
        title_row.addWidget(self.title, 1)
        # A long name or path is cut short rather than widening the
        # dialog, and is whole in its tooltip.
        self.title.setToolTip(attr_name)
        self.title.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                 QtWidgets.QSizePolicy.Preferred)
        self.kind = QtWidgets.QLabel(self)
        self.kind.setTextFormat(QtCore.Qt.RichText)
        self.kind.setText('<span style="color:{}">●</span> {}'.format(
            QtGui.QColor(colors.ATTR_COLORS[kind]).name(), kind))
        self.kind.setFont(theme.font(theme.SMALL_PX))
        theme.style(self.kind, 'color: {TEXT_DIM};')
        title_row.addWidget(self.kind)
        self.node = QtWidgets.QLabel(node_path, self)
        self.node.setTextFormat(QtCore.Qt.PlainText)
        self.node.setFont(theme.font(theme.SMALL_PX))
        theme.style(self.node, 'color: {TEXT_DIM};')
        self.node.setToolTip(node_path)
        self.node.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                QtWidgets.QSizePolicy.Preferred)
        header = QtWidgets.QVBoxLayout()
        header.setSpacing(1)
        header.addLayout(title_row)
        header.addWidget(self.node)
        layout.addLayout(header)

        self.item_list = ItemList(self, line_edit)
        self.item_list.setObjectName('List Items')
        self.item_list.setToolTip(
            'Double click an item to edit it and drag items to reorder '
            'them.\nNames need no quotes; a number is a number unless it '
            'is quoted.\nRight click for more.')
        self.item_list.set_values(self.original)

        # The items' own buttons, as icons.
        tools = QtWidgets.QHBoxLayout()
        tools.setSpacing(2)
        self.add_button = self.tool(
            vector_icons.svg('plus', hover=vector_icons.LIGHT),
            'Add an item and type it; Return goes on to the next (Ins)',
            self.item_list.edit_new)
        self.remove_button = self.tool(
            vector_icons.svg('minus', hover=vector_icons.LIGHT),
            'Remove the selected items (Del)',
            self.item_list.remove_selected)
        self.up_button = self.tool(
            up_icon(), 'Move the selected items up (Alt+Up)',
            lambda: self.item_list.move_selected(-1))
        self.down_button = self.tool(
            down_icon(), 'Move the selected items down (Alt+Down)',
            lambda: self.item_list.move_selected(1))
        self.reset_button = self.tool(
            vector_icons.svg('reset', hover=vector_icons.LIGHT),
            'Put the list back as the attribute has it', self.reset)
        for button in (self.add_button, self.remove_button, self.up_button,
                       self.down_button):
            tools.addWidget(button)
        tools.addStretch(1)
        self.status = QtWidgets.QLabel(self)
        self.status.setTextFormat(QtCore.Qt.PlainText)
        self.status.setFont(theme.font(theme.SMALL_PX))
        theme.style(self.status, 'color: {TEXT_DIM};')
        tools.addWidget(self.status)
        tools.addSpacing(6)
        tools.addWidget(self.reset_button)
        layout.addLayout(tools)
        layout.addWidget(self.item_list, 1)

        # What needs a host to ask for its selection.
        self.add_selected_button = self.button(
            'Add Selected',
            'Add what is selected in {}, leaving out what is already '
            'listed'.format(host_name), self.add_selected)
        self.replace_button = self.button(
            'Replace with Selected',
            'List what is selected in {} instead of these '
            'items'.format(host_name), self.replace_with_selected)
        self.select_button = self.button(
            'Select in {}'.format(host_name),
            'Select the selected items in {}, or all of them when none '
            'are selected'.format(host_name), self.select_items)
        host_row = QtWidgets.QHBoxLayout()
        host_row.setSpacing(6)
        self.host_buttons = (self.add_selected_button, self.replace_button,
                             self.select_button)
        host_row.addWidget(self.add_selected_button)
        host_row.addWidget(self.replace_button)
        host_row.addStretch(1)
        host_row.addWidget(self.select_button)
        for button in self.host_buttons:
            button.setVisible(host_selection.available())
        layout.addLayout(host_row)

        self.buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok |
            QtWidgets.QDialogButtonBox.Apply |
            QtWidgets.QDialogButtonBox.Cancel)
        self.apply_button = self.buttons.button(
            QtWidgets.QDialogButtonBox.Apply)
        self.apply_button.setToolTip(
            'Set the attribute and keep this open')
        self.apply_button.setAutoDefault(False)
        self.apply_button.clicked.connect(self.apply_now)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        # What the host has is asked once the list has settled.
        self.host_timer = QtCore.QTimer(self)
        self.host_timer.setSingleShot(True)
        self.host_timer.setInterval(0)
        self.host_timer.timeout.connect(self.check_host)
        model = self.item_list.model()
        for signal in (model.rowsInserted, model.rowsRemoved,
                       model.rowsMoved, model.dataChanged,
                       model.modelReset):
            signal.connect(self.list_changed)
        self.item_list.itemSelectionChanged.connect(self.selection_changed)
        self.item_list.batch_done.connect(self.list_changed)
        self.check_host()

    def tool(self, icon, tip, slot):
        button = IconButton(icon, self)
        button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def button(self, text, tip, slot):
        button = QtWidgets.QPushButton(text, self)
        button.setToolTip(tip)
        button.setAutoDefault(False)
        button.clicked.connect(slot)
        return button

    def event(self, event):
        # Back from the host, where what there is may have changed.
        if event.type() == QtCore.QEvent.WindowActivate:
            self.host_timer.start()
        return super(ListEditor, self).event(event)

    def list_changed(self, *args):
        if self.item_list.batching:
            return
        self.host_timer.start()
        self.refresh()

    def selection_changed(self):
        if not self.item_list.batching:
            self.refresh()

    def check_host(self):
        """Mark the items the host does not have. Only when it has some of
        them: a list with none there is not one of its objects."""
        # By the name each item stands for, which is its text without the
        # quotes a name such as '5' is shown in.
        names = {}
        for text in self.item_list.texts():
            if text.strip() and '${' not in text:
                value = parse_item(text)
                if isinstance(value, str):
                    names[text] = value
        missing = frozenset()
        if names:
            existing = set(host_selection.existing_names(
                list(dict.fromkeys(names.values()))))
            if existing:
                missing = frozenset(text for text, name in names.items()
                                    if name not in existing)
        if missing != self.item_list.missing:
            self.item_list.missing = missing
            self.item_list.viewport().update()
        self.refresh()

    def refresh(self):
        """Say how many items there are, and let the buttons be clicked
        that have something to act on."""
        item_list = self.item_list
        count = len([text for text in item_list.texts() if text.strip()])
        rows = item_list.selected_rows()
        parts = ['{} item{}'.format(count, '' if count == 1 else 's')]
        if rows:
            parts.append('{} selected'.format(len(rows)))
        gone = len([text for text in item_list.texts()
                    if text in item_list.missing])
        if gone:
            parts.append('{} not in the scene'.format(gone))
        self.status.setText(', '.join(parts))
        self.remove_button.setEnabled(bool(rows))
        self.up_button.setEnabled(bool(rows) and rows[0] > 0)
        self.down_button.setEnabled(
            bool(rows) and rows[-1] < item_list.count() - 1)
        changed = self.changed()
        self.reset_button.setEnabled(changed)
        self.apply_button.setEnabled(changed)
        self.select_button.setEnabled(bool(count))

    def reset(self):
        self.item_list.set_values(self.original)

    def add_selected(self):
        self.item_list.add_values(host_selection.selected_names(),
                                  skip_present=True)

    def replace_with_selected(self):
        self.item_list.set_values(host_selection.selected_names())

    def select_items(self):
        texts = (self.item_list.texts(selected=True) or
                 self.item_list.texts())
        host_selection.select_names(
            [str(parse_item(text)) for text in texts if text.strip()])

    def value_text(self):
        """The list as it is now, as the text of an attribute value.

        :rtype: str
        """
        values = self.item_list.values()
        return repr(tuple(values) if self.is_tuple else values)

    def changed(self):
        # By their text: 1, 1.0 and True are equal but not the same item.
        return repr(self.item_list.values()) != repr(self.original)

    def accept(self):
        # An item still being typed is taken as it is.
        self.item_list.setFocus()
        if self.changed() and not self.apply():
            # Nothing to set it on: the list is not thrown away unasked.
            if not self.confirm_discard(
                    text='{} is gone, so its {} cannot be set.'.format(
                        self.node_path, self.attr_name)):
                return
        super(ListEditor, self).accept()

    def reject(self):
        # Cancel, Escape, the window's close button, and another list
        # opening in its place.
        self.item_list.setFocus()
        if self.changed() and not self.confirm_discard():
            return
        super(ListEditor, self).reject()

    def confirm_discard(self, text=None):
        """Ask whether the changes not yet applied can go.

        :rtype: bool
        """
        return NxtConfirmDialog.show_message(
            text=text or 'Discard the changes to {}?'.format(
                self.attr_name),
            info='The list was changed and the attribute has not been '
                 'set to it.',
            button_text={NxtConfirmDialog.Ok: 'Discard',
                         NxtConfirmDialog.Cancel: 'Keep Editing'},
            icon=QtWidgets.QMessageBox.Icon.Warning, parent=self)

    def apply_now(self):
        """Set the attribute and stay open on the list as it is."""
        self.item_list.setFocus()
        if self.apply():
            self.original = self.item_list.values()
        self.refresh()

    def apply(self):
        """Set the attribute to the list, if it changed.

        :return: whether it was set
        :rtype: bool
        """
        if not self.changed():
            return False
        model = self.stage_model
        if not model.node_exists(self.node_path, model.comp_layer):
            logger.warning('{} is gone, its {} was not set.'.format(
                self.node_path, self.attr_name))
            return False
        model.set_node_attr_value(node_path=self.node_path,
                                  attr_name=self.attr_name,
                                  value=self.value_text(),
                                  layer=model.target_layer)
        return True
