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
from nxt import DATA_STATE
from nxt.stage import determine_nxt_type
from nxt_editor import (colors, theme, typed_keys, user_dir, vector_icons,
                        LOGGER_NAME)
from nxt_editor.dialogs import NxtConfirmDialog, push_button, tool_button
from nxt_editor.integration import hosts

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
#: What starts a token, which is resolved to see what an item stands for.
TOKEN_START = '${'
TOKEN_END = '}'

_by_type = []


def by_type():
    """Whether values are edited by their type: True or False with a check
    box, a number in a field with arrows, a list in the list editor. Off,
    every value is typed as text. On by default, see View > Options >
    Edit Values by Type, or Preferences > Panels.

    :rtype: bool
    """
    if not _by_type:
        _by_type.append(bool(user_dir.user_prefs.get(
            user_dir.USER_PREF.EDIT_VALUES_BY_TYPE, True)))
    return _by_type[0]


def set_by_type(state):
    """Turn by_type on or off, and remember it."""
    state = bool(state)
    del _by_type[:]
    _by_type.append(state)
    user_dir.user_prefs[user_dir.USER_PREF.EDIT_VALUES_BY_TYPE] = state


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
        theme.style(
            self,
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


class GrowingTextEdit(QtWidgets.QTextEdit):
    """A table cell's text being typed, in a field that grows to show all
    of it, as a spreadsheet's does: from the cell, wider as far as the
    table's right edge, then wrapped and taller, over the rows below,
    until it is set. Near the right edge it grows left too, for room to
    wrap in, and near the bottom up. The cell and its row stay as they
    are.

    Return sets it, as in a line edit, and Escape leaves it. It reads and
    is read as a QLineEdit is, with text and setText.
    """
    #: Inside the field, around the text.
    MARGIN = 3
    #: The least width it wraps in, when the text is wider than its cell.
    WRAP_WIDTH = 360

    #: Text was typed, not set: as QLineEdit's textEdited.
    textEdited = QtCore.Signal(str)
    #: Return was pressed: the text is to be set.
    returnPressed = QtCore.Signal()

    def __init__(self, parent=None):
        super(GrowingTextEdit, self).__init__(parent)
        self.setAcceptRichText(False)
        self.setTabChangesFocus(True)
        self.setWordWrapMode(QtGui.QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.document().setDocumentMargin(self.MARGIN)
        theme.style(self, 'QTextEdit { padding: 0px; border-radius: 0px; }')
        #: The cell it was opened on, in its parent, see fit.
        self.cell = None
        # Set while the text is set rather than typed.
        self._setting = False
        self.textChanged.connect(self._changed)

    def text(self):
        return self.toPlainText()

    def setText(self, text):
        self._setting = True
        try:
            self.setPlainText(text)
        finally:
            self._setting = False
        self.fit()

    def cursorPosition(self):
        return self.textCursor().position()

    def setCursorPosition(self, position):
        cursor = self.textCursor()
        cursor.setPosition(min(position, len(self.text())))
        self.setTextCursor(cursor)

    def _changed(self):
        if not self._setting:
            self.textEdited.emit(self.text())
        self.fit()

    def keyPressEvent(self, event):
        if (event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) and
                not event.modifiers() & ~QtCore.Qt.KeypadModifier):
            event.accept()
            self.returnPressed.emit()
            return
        super(GrowingTextEdit, self).keyPressEvent(event)

    def insertFromMimeData(self, source):
        # A value is one line: what is pasted on several is joined.
        if source.hasText():
            self.insertPlainText(' '.join(source.text().split('\n')))
            return
        super(GrowingTextEdit, self).insertFromMimeData(source)

    def place(self, cell):
        """Open on cell, a QRect in the parent, and fit the text."""
        self.cell = QtCore.QRect(cell)
        self.fit()

    def fit(self):
        """As big as the text needs, from the cell, within the parent."""
        cell = self.cell
        parent = self.parentWidget()
        if cell is None or parent is None:
            return
        frame = self.frameWidth() * 2
        # Measured on a copy: the field lays its own out to its width.
        document = self.document().clone(self)
        document.setDefaultFont(self.font())
        # Its whole width on one line, with room for the cursor at the
        # end, as far as the parent goes to the right. A cell near the
        # right edge, the last column's, grows left too, to have room to
        # wrap in.
        document.setTextWidth(-1)
        wanted = int(document.idealWidth()) + frame + 4
        room = max(cell.width(), parent.width() - cell.left(),
                   min(self.WRAP_WIDTH, parent.width()))
        width = min(max(cell.width(), wanted), room)
        left = max(0, min(cell.left(), parent.width() - width))
        document.setTextWidth(width - frame)
        wanted = int(document.size().height()) + frame
        document.deleteLater()
        height = min(max(cell.height(), wanted),
                     max(cell.height(), parent.height()))
        # Down over the rows below, and up when there is no room below.
        top = cell.top()
        if height > cell.height() and top + height > parent.height():
            top = max(0, parent.height() - height)
        self.setGeometry(left, top, width, height)
        self.raise_()
        self.ensureCursorVisible()


class Token(str):
    """A list item that is a token outside of quotes, such as ${count} in
    [${count}, 1]. Its text is put in the value as it is, so the item
    resolves to the type of what the token stands for, as the value of
    an attribute that is only a token does.
    """
    def __repr__(self):
        return str(self)


def token_end(text, start):
    """Where the token starting at start ends, after its closing brace,
    counting the tokens inside it.

    :return: the index after the token, or None when it is not closed
    :rtype: int or None
    """
    depth = 0
    i = start
    while i < len(text):
        if text.startswith(TOKEN_START, i):
            depth += 1
            i += len(TOKEN_START)
            continue
        if text[i] == TOKEN_END:
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    return None


def is_token(text):
    """Whether text is a single token and nothing else.

    :rtype: bool
    """
    text = text.strip()
    return (text.startswith(TOKEN_START) and
            token_end(text, 0) == len(text))


def read_literal(text):
    """literal_eval, reading each token outside of quotes as a Token.

    :raises: one of NOT_LITERAL when text is not a literal
    """
    if TOKEN_START not in text:
        return literal_eval(text)
    tokens = {}
    out = []
    quote = None
    i = 0
    while i < len(text):
        char = text[i]
        if quote:
            if char == '\\':
                out.append(text[i:i + 2])
                i += 2
            elif text.startswith(quote, i):
                out.append(quote)
                i += len(quote)
                quote = None
            else:
                out.append(char)
                i += 1
        elif char in '\'"':
            quote = text[i:i + 3] if text[i:i + 3] in ("'''", '"""') else char
            out.append(quote)
            i += len(quote)
        elif text.startswith(TOKEN_START, i):
            end = token_end(text, i)
            if end is None:
                raise SyntaxError('A token is not closed: ' + text)
            # Read as a string no value holds, put back after.
            stand_in = '\0token {}\0'.format(len(tokens))
            tokens[stand_in] = Token(text[i:end])
            out.append(repr(stand_in))
            i = end
        else:
            out.append(char)
            i += 1
    if not tokens:
        return literal_eval(text)

    def put_back(value):
        if isinstance(value, str):
            return tokens.get(value, value)
        if isinstance(value, list):
            return [put_back(item) for item in value]
        if isinstance(value, tuple):
            return tuple(put_back(item) for item in value)
        if isinstance(value, set):
            return {put_back(item) for item in value}
        if isinstance(value, dict):
            return {put_back(k): put_back(v) for k, v in value.items()}
        return value
    return put_back(literal_eval(''.join(out)))


class Raw(str):
    """A list item that is no value of its own, such as foo or a + b in
    [foo, a + b, 1]: what makes the whole list raw text. It is kept as it
    was typed, and a list holding one is not set, see ListEditor."""
    def __repr__(self):
        return str(self)


#: Where a list's text opens, how it closes, and whether it is a tuple.
LIST_ENDS = {'[': (']', False), '(': (')', True)}
#: What opens a part of an item that its commas are inside of.
OPENERS = {'[': ']', '(': ')', '{': '}'}


def split_list(text):
    """The text of each item of a list or tuple written as text, split on
    its commas, whatever is in the items: [foo, 'a, b', ${x}] gives foo,
    'a, b' and ${x}.

    :return: (item texts, whether it is a tuple), or None when text is not
        one list or tuple in brackets
    :rtype: tuple or None
    """
    text = text.strip()
    if len(text) < 2 or text[0] not in LIST_ENDS:
        return None
    end, is_tuple = LIST_ENDS[text[0]]
    items = []
    closers = [end]
    quote = None
    start = 1
    i = 1
    while i < len(text):
        char = text[i]
        if quote:
            if char == '\\':
                i += 2
                continue
            if text.startswith(quote, i):
                i += len(quote)
                quote = None
                continue
        elif char in '\'"':
            triple = text[i:i + 3]
            quote = triple if triple in ("'''", '"""') else char
            i += len(quote)
            continue
        elif text.startswith(TOKEN_START, i):
            token = token_end(text, i)
            if token is None:
                return None
            i = token
            continue
        elif char in OPENERS:
            closers.append(OPENERS[char])
        elif char in ')]}':
            if char != closers.pop():
                return None
            if not closers:
                # The list's own end, which must be the text's.
                if i != len(text) - 1:
                    return None
                items.append(text[start:i])
                break
        elif char == ',' and len(closers) == 1:
            items.append(text[start:i])
            start = i + 1
        i += 1
    else:
        return None
    items = [item.strip() for item in items]
    # A comma after the last item, as (1,) has, and the empty [].
    if items and not items[-1]:
        items.pop()
    if any(not item for item in items):
        return None
    return items, is_tuple


def list_value(text):
    """The items of a value's text that is a list or tuple, to edit in
    the list editor: one Python reads, with tokens in it or not, or one
    with raw text in it, which becomes Raw items.

    :return: (items, whether it is a tuple), or None when it is none, or a
        list that would not be written back as it is, see editable_list
    :rtype: tuple or None
    """
    if not isinstance(text, str):
        return None
    try:
        value = read_literal(text)
    except NOT_LITERAL:
        value = None
    else:
        if not isinstance(value, (list, tuple)) or not editable_list(text):
            return None
        return list(value), isinstance(value, tuple)
    split = split_list(text)
    if split is None:
        return None
    texts, is_tuple = split
    items = []
    for item in texts:
        try:
            value = Token(item) if is_token(item) else read_literal(item)
            if repr(read_literal(repr(value))) != repr(value):
                value = Raw(item)
        except NOT_LITERAL:
            value = Raw(item)
        items.append(value)
    return items, is_tuple


def value_type(text):
    """The type a value's text reads as, named as the Property Editor's
    Type column names them, but list or tuple for one with tokens or raw
    items in it, which opens in the list editor too.

    :rtype: str
    """
    name = determine_nxt_type(text)
    if name == 'raw':
        found = list_value(text)
        if found is not None:
            return 'tuple' if found[1] else 'list'
    return name


def parse_item(text):
    """The value a list item's text stands for: what it reads as when it
    is a Python literal, such as 5, 0.5 or 'quoted', a Token when it is
    a single token, and the text itself as a string otherwise, so names
    need no quotes.
    """
    if is_token(text):
        return Token(text.strip())
    try:
        return read_literal(text)
    except NOT_LITERAL:
        return text


def editable_list(text):
    """Whether a value's text is a list or tuple that can be written
    back as it is read: not one holding what has no literal of its own,
    such as the infinity 1e999 reads as. Tokens outside quotes in it are
    kept as they are.

    :rtype: bool
    """
    try:
        value = read_literal(text)
        if not isinstance(value, (list, tuple)):
            return False
        return repr(read_literal(repr(value))) == repr(value)
    except NOT_LITERAL:
        return False


def item_text(value):
    """The text a list item's value is shown and edited as, which
    parse_item reads back as the same value. A string is shown without
    quotes unless that would read as something else, such as a string
    that is only a token, which is quoted to tell it from a Token.

    :rtype: str
    """
    if isinstance(value, (Token, Raw)):
        return str(value)
    if isinstance(value, str) and value.strip():
        parsed = parse_item(value)
        if (isinstance(parsed, str) and not isinstance(parsed, Token) and
                parsed == value):
            return value
    return repr(value)


def text_items(text):
    """The items of a list or a tuple written as text.

    :return: the items, or None when text is neither
    :rtype: list or None
    """
    try:
        value = read_literal(text)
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


class ItemDelegate(QtWidgets.QStyledItemDelegate):
    """Draws a list's item as its place in the list, a dot in the color of
    its type, its text as the editor's view shows values, raw, resolved
    or cached, and its type named at the right.
    A raw item, which a list cannot hold, is drawn in the error color.
    Items are typed in the line edit line_edit makes, raw.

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
        kind = self.item_list.item_type(text)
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
        # What it is, every type named as the Type column names them.
        note = self.item_list.missing_note if missing else kind
        right = rect.right() - self.PAD
        raw = kind == 'raw' and not missing
        if note:
            width = QtGui.QFontMetrics(small).horizontalAdvance(note)
            painter.setPen(theme.color(theme.ERROR) if raw and not selected
                           else faint)
            painter.drawText(
                QtCore.QRect(right - width, rect.top(), width, rect.height()),
                QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight, note)
            right -= width + self.PAD
        font = QtGui.QFont(option.font)
        font.setItalic(missing)
        painter.setFont(font)
        if missing or self.item_list.dim:
            color = theme.color(theme.TEXT_DIM)
        elif selected:
            color = QtGui.QColor(QtCore.Qt.white)
        elif raw:
            color = theme.color(theme.ERROR)
        else:
            color = theme.color(theme.TEXT)
        painter.setPen(color)
        text_rect = QtCore.QRect(left + self.TEXT_X, rect.top(),
                                 max(0, right - left - self.TEXT_X),
                                 rect.height())
        # As the editor's view shows values: raw, resolved or cached.
        shown = self.item_list.shown_text(index.row(), text)
        painter.drawText(
            text_rect, QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
            QtGui.QFontMetrics(font).elidedText(
                shown, QtCore.Qt.ElideMiddle, text_rect.width()))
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
        #: What is written beside each of them.
        self.missing_note = 'not in the scene'
        #: What the texts of the items with tokens resolve to, by text.
        self.resolved = {}
        #: The texts of the items that are raw, see Raw.
        self.raw_texts = set()
        #: Whether the items are drawn dimmed, as not typed but what a
        #: token gives, see ListEditor.link.
        self.dim = False
        #: How values are shown, as the editor's view: a DATA_STATE.
        self.view = DATA_STATE.RAW
        #: The text of each item as the last build left it, by row, in the
        #: cached view, or None when there is none for these items.
        self.cached_texts = None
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
        if isinstance(value, Raw):
            self.raw_texts.add(str(value))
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
        present = set()
        if skip_present:
            texts = self.texts()
            # An item is there by what it resolves to as well.
            present.update(texts)
            present.update(item_text(parse_item(self.resolved_text(text)))
                           for text in texts)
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
        self.raw_texts = set(str(value) for value in values
                             if isinstance(value, Raw))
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
        return [Raw(text) if text in self.raw_texts else parse_item(text)
                for text in self.texts() if text.strip()]

    def raw_items(self):
        """The items that are raw, which a list cannot hold, see Raw.

        :rtype: list
        """
        items = [self.item(row) for row in range(self.count())]
        return [item for item in items if item.text() in self.raw_texts]

    def make_raw_strings(self):
        """Make every raw item the string its text is, as a name typed in
        an item is."""
        if self.raw_texts:
            self.raw_texts = set()
            self.viewport().update()

    def item_type(self, text):
        """The type an item's text stands for, see item_type: raw for a
        raw item, and for a token that of what it resolves to.

        :rtype: str
        """
        if text in self.raw_texts:
            return 'raw'
        if not is_token(text):
            return item_type(text)
        resolved = self.resolved.get(text)
        return 'token' if resolved is None else item_type(resolved)

    def shown_text(self, row, text):
        """An item's text as the view shows values: as typed in the raw
        view, resolved in the resolved view, and as the last build left
        it in the cached view, resolved when it has not been built.

        :rtype: str
        """
        if self.view == DATA_STATE.RAW:
            return text
        cached = self.cached_texts
        if (self.view == DATA_STATE.CACHED and cached is not None and
                row < len(cached)):
            return cached[row]
        return self.resolved_text(text)

    def viewportEvent(self, event):
        # An item shown other than as it is typed says how it is typed.
        if event.type() == QtCore.QEvent.ToolTip:
            item = self.itemAt(event.pos())
            if item is not None:
                row = self.row(item)
                text = item.text()
                tip = None
                if text in self.raw_texts:
                    tip = ('Raw: a list cannot hold this as it is. Quote '
                           'it to make it text, or edit it.')
                elif self.shown_text(row, text) != text:
                    tip = 'As typed: ' + text
                elif self.resolved_text(text) != text:
                    tip = 'Resolves to: ' + self.resolved_text(text)
                if tip:
                    QtWidgets.QToolTip.showText(event.globalPos(), tip,
                                                self.viewport())
                    return True
        return super(ItemList, self).viewportEvent(event)

    def resolved_text(self, text):
        """What an item's text resolves to, the text itself when it has
        no tokens or they are not resolved yet.

        :rtype: str
        """
        return self.resolved.get(text, text)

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
    host and added. Items with tokens show what they resolve to, and are
    looked for and selected in the host by it. The whole value is also a
    line of text below the items, to type or paste a value into as it is:
    a list there becomes the items, and anything else, such as a token, is
    set as it was typed. Apply and OK set the attribute on the target
    layer, each time as one undo; nothing is set until then, and closing
    it with changes not applied asks first.
    """

    def __init__(self, stage_model, node_path, attr_name, value,
                 parent=None, line_edit=None, view_actions=(), link=None):
        """
        :param stage_model: StageModel of the graph
        :param node_path: path of the node the attribute is on
        :param attr_name: the attribute's name
        :param value: the attribute's value, as raw text
        :param line_edit: line_edit(parent) giving the QLineEdit an item
            is typed in, to complete tokens in it for one
        :param view_actions: the editor's actions that show values raw,
            resolved or cached, given a button each here, and their keys
        :param link: the token value is what this one resolves to, for a
            value that is only a token, such as ${filelist::*.py}, whose
            items are those it gives
        """
        super(ListEditor, self).__init__(parent)
        self.stage_model = stage_model
        self.node_path = node_path
        self.attr_name = attr_name
        self.is_tuple = False
        self.original = []
        #: The token the value is, when it is only one, see link above.
        self.link = link
        #: The value as it was last set, as text.
        self.applied_text = link or value
        #: The text typed in text_field when it is not a list, which is
        #: what is set then, or None.
        self.typed = None
        # Set while text_field fills the items, see text_edited.
        self.typing = False
        found = list_value(value)
        if found is not None:
            self.original, self.is_tuple = found
        kind = 'tuple' if self.is_tuple else 'list'
        host = hosts.current()
        #: The host to add the selection of, None when there is none.
        self.host = host if host is not None and host.has_selection else None
        host_name = self.host.name if self.host else 'Host'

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
        # The editor's own view actions, so switching here switches the
        # editor too, and either way the items follow.
        self.view_buttons = []
        if view_actions:
            title_row.addSpacing(8)
        for action in view_actions:
            button = tool_button(self, action.icon(), action.toolTip())
            button.setDefaultAction(action)
            title_row.addWidget(button)
            self.view_buttons.append(button)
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
        # Their keys too, Q, W and E, where nothing is being typed.
        self.addActions(list(view_actions))

        # Where the items come from, for a value that is only a token.
        self.link_note = QtWidgets.QLabel(self)
        self.link_note.setTextFormat(QtCore.Qt.PlainText)
        self.link_note.setWordWrap(True)
        self.link_note.setFont(theme.font(theme.SMALL_PX))
        theme.style(self.link_note, 'color: {TEXT_DIM};')
        self.link_note.setVisible(bool(link))
        layout.addWidget(self.link_note)

        self.item_list = ItemList(self, line_edit)
        self.item_list.setObjectName('List Items')
        self.item_list.setToolTip(
            'Double click an item to edit it and drag items to reorder '
            'them.\nNames need no quotes; a number is a number unless it '
            'is quoted.\nRight click for more.')
        self.item_list.set_values(self.original)
        if self.host is not None:
            self.item_list.missing_note = 'not in the {}'.format(
                self.host.scene_word)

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
            vector_icons.svg('chevron_up', hover=vector_icons.LIGHT),
            'Move the selected items up (Alt+Up)',
            lambda: self.item_list.move_selected(-1))
        self.down_button = self.tool(
            vector_icons.svg('chevron_down', hover=vector_icons.LIGHT),
            'Move the selected items down (Alt+Down)',
            lambda: self.item_list.move_selected(1))
        self.reset_button = self.tool(
            vector_icons.svg('reset', hover=vector_icons.LIGHT),
            'Put the list back as the attribute has it', self.reset)
        for button in (self.add_button, self.remove_button, self.up_button,
                       self.down_button):
            tools.addWidget(button)
        # What needs a host to ask for its selection, after a gap: none of
        # it is there on its own, where there is nothing to select.
        self.add_selected_button = self.tool(
            vector_icons.svg('select_add', hover=vector_icons.LIGHT),
            'Add Selected: add what is selected in {}, leaving out what '
            'is already listed'.format(host_name), self.add_selected)
        self.replace_button = self.tool(
            vector_icons.svg('select_replace', hover=vector_icons.LIGHT),
            'Replace with Selected: list what is selected in {} instead '
            'of these items'.format(host_name), self.replace_with_selected)
        self.select_button = self.tool(
            vector_icons.svg('select_in_host', hover=vector_icons.LIGHT),
            'Select in {0}: select the selected items in {0}, or all of '
            'them when none are selected'.format(host_name),
            self.select_items)
        self.host_buttons = (self.add_selected_button, self.replace_button,
                             self.select_button)
        tools.addSpacing(10)
        for button in self.host_buttons:
            tools.addWidget(button)
            button.setVisible(self.host is not None)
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

        # Shown while there are raw items, which the list cannot be set
        # with, and the one click that makes them text.
        self.raw_banner = QtWidgets.QFrame(self)
        self.raw_banner.setObjectName('RawItems')
        theme.style(self.raw_banner,
                    'QFrame#RawItems { border: 1px solid {ERROR}; '
                    'border-radius: 4px; }')
        banner = QtWidgets.QHBoxLayout(self.raw_banner)
        banner.setContentsMargins(8, 6, 6, 6)
        banner.setSpacing(8)
        self.raw_message = QtWidgets.QLabel(self.raw_banner)
        self.raw_message.setTextFormat(QtCore.Qt.PlainText)
        self.raw_message.setWordWrap(True)
        self.raw_message.setFont(theme.font(theme.SMALL_PX))
        theme.style(self.raw_message, 'color: {ERROR}; border: none;')
        banner.addWidget(self.raw_message, 1)
        self.raw_fix_button = push_button(
            self.raw_banner, 'Make Text',
            'Quote the raw items, so each is the text it shows',
            self.make_raw_text)
        banner.addWidget(self.raw_fix_button)
        self.raw_banner.setVisible(False)
        layout.addWidget(self.raw_banner)

        # The whole value as text, typed or pasted as in any other field.
        if line_edit is None:
            self.text_field = QtWidgets.QLineEdit(self)
        else:
            self.text_field = line_edit(self)
        self.text_field.setObjectName('List Text')
        self.text_field.setFont(theme.font())
        self.text_field.setToolTip(
            'The whole value as text. Type or paste a list here and the '
            'items follow;\nanything else, such as a token, is set as it '
            'is typed.')
        self.text_field.textEdited.connect(self.text_edited)
        self.text_field.editingFinished.connect(self.show_text)
        # Typed raw, shown as the view shows values while not typed in.
        self.text_field.installEventFilter(self)
        layout.addWidget(self.text_field)

        self.buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok |
            QtWidgets.QDialogButtonBox.Apply |
            QtWidgets.QDialogButtonBox.Cancel)
        self.apply_button = self.buttons.button(
            QtWidgets.QDialogButtonBox.Apply)
        self.apply_button.setToolTip(
            'Set the attribute and keep this open')
        self.apply_button.setAutoDefault(False)
        # As wide as its text needs while it can be clicked: a style can
        # size a button that starts disabled too narrow for its text.
        self.apply_button.ensurePolished()
        self.apply_button.setMinimumWidth(
            self.apply_button.sizeHint().width())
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
        stage_model.data_state_changed.connect(self.view_changed)
        self.view_changed()
        self.check_host()

    def tool(self, icon, tip, slot):
        return tool_button(self, icon, tip, slot)

    def eventFilter(self, watched, event):
        if watched is self.text_field:
            if event.type() == QtCore.QEvent.FocusIn:
                self.show_text(raw=True)
            elif event.type() == QtCore.QEvent.FocusOut:
                QtCore.QTimer.singleShot(0, self.show_text)
        return super(ListEditor, self).eventFilter(watched, event)

    def view_changed(self, *args):
        """Show the values as the editor's view does, raw, resolved or
        cached, as it is switched here or anywhere else."""
        try:
            view = self.stage_model.data_state
        except RuntimeError:
            # Closed and deleted.
            return
        self.item_list.view = view
        self.update_cached()
        self.item_list.viewport().update()
        self.show_text()
        self.refresh()

    def cached_value(self):
        """The attribute's value as the last build left it, None when
        there is none.
        """
        try:
            return self.stage_model.get_node_attr_value(
                self.node_path, self.attr_name,
                data_state=DATA_STATE.CACHED)
        except Exception:
            logger.debug('No cached ' + self.attr_name, exc_info=True)
            return None

    def cached_matches(self):
        """Whether the items are those the cached value was built from,
        so the cached value is theirs: the list as last applied.

        :rtype: bool
        """
        return (self.typed is None and
                repr(self.item_list.values()) == repr(self.original))

    def linked(self):
        """Whether the items are still those the value's token gives, see
        link.

        :rtype: bool
        """
        return bool(self.link) and self.cached_matches()

    def update_cached(self):
        """Fill in each item's cached text, in the cached view, when the
        build left a list for these items, one for each."""
        item_list = self.item_list
        item_list.cached_texts = None
        if item_list.view != DATA_STATE.CACHED or not self.cached_matches():
            return
        cached = self.cached_value()
        if (isinstance(cached, (list, tuple)) and
                len(cached) == item_list.count()):
            item_list.cached_texts = [item_text(value) for value in cached]

    def raw_items(self):
        """The items the list cannot be set with, blank ones aside."""
        return [item for item in self.item_list.raw_items()
                if item.text().strip()]

    def make_raw_text(self):
        """Make the raw items text, the one fix for them."""
        self.item_list.make_raw_strings()
        self.list_changed()

    def blocked(self):
        """Whether the list cannot be set as it is, for raw items in it,
        which are then selected and shown. The dialog stays open.

        :rtype: bool
        """
        raw = self.raw_items()
        if not raw or self.typed is not None:
            return False
        self.item_list.select_items(raw)
        self.item_list.setFocus()
        self.refresh()
        QtWidgets.QApplication.beep()
        return True

    def event(self, event):
        # Back from the host, where what there is may have changed.
        if event.type() == QtCore.QEvent.WindowActivate:
            self.host_timer.start()
        return super(ListEditor, self).event(event)

    def list_changed(self, *args):
        if self.item_list.batching:
            return
        # What a token stands for decides how it is written, see
        # written_value.
        self.resolve_items()
        if not self.typing:
            # The items were changed, so they are the value again.
            self.typed = None
        self.update_cached()
        self.item_list.viewport().update()
        self.show_text()
        self.host_timer.start()
        self.refresh()

    def show_text(self, raw=False):
        """Put the value as it is now in text_field, as the view shows
        values, or as it is typed while it is typed in, unless what is
        typed there is not a list, which stays as it was typed.

        :param raw: as it is typed, whatever the view
        """
        if self.typed is not None or self.typing:
            return
        text = self.value_text()
        view = self.item_list.view
        if raw or self.text_field.hasFocus() or view == DATA_STATE.RAW:
            # A list that is a token is that token as typed.
            if self.linked():
                text = self.link
        elif (view == DATA_STATE.CACHED and self.cached_matches() and
                self.cached_value() is not None):
            text = repr(self.cached_value())
        elif TOKEN_START in text:
            try:
                text = str(self.stage_model.resolve(self.node_path, text))
            except Exception:
                logger.debug('Could not resolve ' + text, exc_info=True)
        if self.text_field.text() != text:
            self.text_field.setText(text)

    def text_edited(self, text):
        """Fill the items from a list typed or pasted in text_field: one
        with raw items too, which are shown to be fixed."""
        found = list_value(text.strip())
        if found is not None:
            self.typed = None
            values, self.is_tuple = found
            self.typing = True
            try:
                self.item_list.set_values(values)
            finally:
                self.typing = False
        else:
            self.typed = text
        self.refresh()

    def selection_changed(self):
        if not self.item_list.batching:
            self.refresh()

    def check_host(self):
        """Mark the items the host does not have. Only when it has some of
        them: a list with none there is not one of its objects."""
        self.resolve_items()
        # By the name each item stands for, which is what its text
        # resolves to, without the quotes a name such as '5' is shown in.
        names = {}
        for text in self.item_list.texts():
            resolved = self.item_list.resolved_text(text)
            if resolved.strip() and TOKEN_START not in resolved:
                value = parse_item(resolved)
                if isinstance(value, str):
                    names[text] = value
        missing = frozenset()
        if names and self.host is not None:
            existing = set(self.host.existing_names(
                list(dict.fromkeys(names.values()))))
            if existing:
                missing = frozenset(text for text, name in names.items()
                                    if name not in existing)
        if missing != self.item_list.missing:
            self.item_list.missing = missing
            self.item_list.viewport().update()
        self.refresh()

    def resolve_items(self):
        """Work out what the items with tokens resolve to, on the node."""
        resolved = {}
        model = self.stage_model
        for text in self.item_list.texts():
            if TOKEN_START not in text or text in resolved:
                continue
            try:
                value = model.resolve(self.node_path, text)
            except Exception:
                logger.debug('Could not resolve ' + text, exc_info=True)
                continue
            if value is not None and str(value) != text:
                resolved[text] = str(value)
        if resolved != self.item_list.resolved:
            self.item_list.resolved = resolved
            self.item_list.viewport().update()

    def refresh(self):
        """Say how many items there are, and let the buttons be clicked
        that have something to act on."""
        item_list = self.item_list
        count = len([text for text in item_list.texts() if text.strip()])
        rows = item_list.selected_rows()
        parts = ['{} item{}'.format(count, '' if count == 1 else 's')]
        if self.typed is not None:
            parts = ['Not a list: set as typed']
        if rows:
            parts.append('{} selected'.format(len(rows)))
        gone = len([text for text in item_list.texts()
                    if text in item_list.missing])
        if gone:
            parts.append('{} {}'.format(gone, item_list.missing_note))
        if (item_list.view == DATA_STATE.CACHED and
                item_list.cached_texts is None and count):
            parts.append('not built as it is' if self.cached_value()
                         is not None else 'not built yet')
        self.status.setText(', '.join(parts))
        raw = [] if self.typed is not None else self.raw_items()
        if raw:
            names = ', '.join(item.text() for item in raw[:3])
            if len(raw) > 3:
                names += ' and {} more'.format(len(raw) - 3)
            self.raw_message.setText(
                'Raw values are not allowed in a list: {}. Make them '
                'text, or edit each into a value, such as a quoted name, '
                'a number or a token.'.format(names))
        self.raw_banner.setVisible(bool(raw))
        if self.link:
            if self.linked():
                note = ('From {}: these are its items. Changed, they are '
                        'set here in place of it.'.format(self.link))
            else:
                note = ('Set here in place of {}, which these were the '
                        'items of.'.format(self.link))
            self.link_note.setText(note)
        # Typed, a token's items are not: as the view shows them, dimmed.
        dim = self.linked() and item_list.view == DATA_STATE.RAW
        if dim != item_list.dim:
            item_list.dim = dim
            item_list.viewport().update()
        self.remove_button.setEnabled(bool(rows))
        self.up_button.setEnabled(bool(rows) and rows[0] > 0)
        self.down_button.setEnabled(
            bool(rows) and rows[-1] < item_list.count() - 1)
        changed = self.changed()
        self.reset_button.setEnabled(changed)
        self.apply_button.setEnabled(changed)
        self.select_button.setEnabled(bool(count) and self.typed is None)

    def reset(self):
        self.typed = None
        self.item_list.set_values(self.original)
        self.show_text()

    def add_selected(self):
        if self.host is not None:
            self.item_list.add_values(self.host.selected_names(),
                                      skip_present=True)

    def replace_with_selected(self):
        if self.host is not None:
            self.item_list.set_values(self.host.selected_names())

    def select_items(self):
        if self.host is None:
            return
        # By what they resolve to, as the host names them.
        item_list = self.item_list
        texts = item_list.texts(selected=True) or item_list.texts()
        self.host.select_names(
            [str(parse_item(item_list.resolved_text(text)))
             for text in texts if text.strip()])

    def value_text(self):
        """The list as it is now, as the text of an attribute value.

        :rtype: str
        """
        if self.typed is not None:
            return self.typed.strip()
        values = [self.written_value(value)
                  for value in self.item_list.values()]
        return repr(tuple(values) if self.is_tuple else values)

    def written_value(self, value):
        """An item's value as it goes in the attribute's. A Token is put
        in as it is, to stand for the type of what it resolves to, unless
        that is a word such as a name, which would not read as one in a
        list: it is put in quotes then, as a string."""
        if not isinstance(value, Token):
            return value
        resolved = self.item_list.resolved.get(str(value))
        if resolved is None:
            return value
        try:
            read_literal(resolved)
        except NOT_LITERAL:
            return str(value)
        return value

    def changed(self):
        if self.typed is not None:
            return self.typed.strip() != self.applied_text.strip()
        # By their text: 1, 1.0 and True are equal but not the same item.
        return repr(self.item_list.values()) != repr(self.original)

    def accept(self):
        # An item still being typed is taken as it is.
        self.item_list.setFocus()
        if self.changed() and self.blocked():
            return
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
        if self.changed() and self.blocked():
            return
        if self.apply():
            self.applied_text = self.value_text()
            if self.typed is None:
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
