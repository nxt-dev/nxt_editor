"""The AI Assistant panel: chat with Claude, OpenAI or Grok about the graph.

Only in the Window menu once the assistant is turned on in
Edit > Preferences > AI Assistant. Every chat is kept, so New Chat does not lose the
last one. The list of chats goes back to any of them, and right clicking
one pins it to the top or deletes it.

The assistant looks at the graph with tools (see ai.tools), and with the
toggles under the message box it may also change the graph and run code.
"""
# Builtin
import functools
import logging
import os
import time

# External
from Qt import QtCore, QtGui, QtWidgets

# Internal
import nxt_editor
from nxt_editor import theme, user_dir
from nxt_editor.ai import (chat_render, chats, claude_code, codex, context,
                           graph_actions, images, providers, tools)
from nxt_editor.ai.memory import Memory
from nxt_editor.ai.workers import ChatThread, SignInCheck, TaskThread
from nxt_editor.dockwidgets.dock_widget_base import DockWidgetBase
from nxt_editor.dockwidgets.output_log import StickToBottom

logger = logging.getLogger(nxt_editor.LOGGER_NAME)

ACCENT = '#4f86d6'
STYLE_TEMPLATE = '''
#aiPanel QLabel#aiMuted { color: #8a8a8a; }
#aiPanel QLabel#aiHeading { color: #8a8a8a; font-weight: bold;
    letter-spacing: 1px; font-size: 11px; }
#aiPanel QPushButton#aiGhost { background: {RAISED}; color: {TEXT};
    border: 1px solid #3c3c3c; border-radius: 5px; padding: 3px 10px; }
#aiPanel QPushButton#aiGhost:hover { background: #343434;
    border-color: #555555; }
#aiPanel QPushButton#aiGhost:pressed { background: {RAISED}; }
#aiPanel QPushButton#aiGhost:disabled { color: #6a6a6a;
    border-color: {BORDER}; }
#aiPanel QListWidget#aiChats { background: {GRAPH};
    border: 1px solid {BORDER}; border-radius: 6px; padding: 3px;
    outline: 0; }
#aiPanel QListWidget#aiChats::item { color: #d0d0d0; padding: 5px 8px;
    border-radius: 4px; margin: 1px 0; }
#aiPanel QListWidget#aiChats::item:hover { background: #2a2a2a; }
#aiPanel QListWidget#aiChats::item:selected { background: #2c3a4c;
    color: #ffffff; }
#aiPanel QListWidget#aiChats::item:disabled { background: transparent;
    color: #7c7c7c; padding: 6px 8px 2px 8px; }
#aiPanel QTextBrowser#aiTranscript { background: #1c1c1c;
    border: 1px solid {BORDER}; border-radius: 6px; padding: 4px; }
#aiPanel QFrame#aiComposer { background: {GRAPH};
    border: 1px solid {BORDER}; border-radius: 8px; }
#aiPanel QPlainTextEdit#aiInput { background: transparent; border: none;
    color: #e6e6e6; }
#aiPanel QPushButton#aiChip { background: {RAISED}; color: {TEXT_DIM};
    border: 1px solid {BORDER}; border-radius: 10px; padding: 0px 9px;
    min-height: 18px; font-size: 11px; }
#aiPanel QPushButton#aiChip:hover { border-color: {BORDER_STRONG};
    color: #c8c8c8; }
#aiPanel QPushButton#aiChip:checked { background: #26344a;
    color: #cfe0ff; border-color: #4a6f9e; }
#aiPanel QPushButton#aiChip[risk="true"]:checked { background: #43301c;
    color: #ffd29c; border-color: #a8763a; }
#aiPanel QPushButton#aiSend { background: ACCENT; color: #ffffff;
    border: none; border-radius: 6px; padding: 4px 16px;
    font-weight: bold; }
#aiPanel QPushButton#aiSend:hover { background: #5d94e3; }
#aiPanel QPushButton#aiSend:disabled { background: #2e3746;
    color: #7a8494; }
#aiPanel QPushButton#aiSend[stop="true"] { background: #b0473f; }
#aiPanel QPushButton#aiSend[stop="true"]:hover { background: #c45850; }
#aiPanel QFrame#aiAsk { background: #2e2716; border: 1px solid #8a6d32;
    border-radius: 8px; }
#aiPanel QFrame#aiAsk QLabel { background: transparent; border: none; }
#aiPanel QLabel#aiAskTitle { color: #f0d9a8; font-weight: bold; }
#aiPanel QLabel#aiAskPath { color: #ffffff; font-family: Consolas,
    'DejaVu Sans Mono', Menlo, monospace; }
'''.replace('ACCENT', ACCENT)


def _button(text, name):
    button = QtWidgets.QPushButton(text)
    button.setObjectName(name)
    button.setCursor(QtCore.Qt.PointingHandCursor)
    return button


class MessageBox(QtWidgets.QPlainTextEdit):
    """The message box. A picture pasted or dropped into it, or a picture
    file, is given to the panel to send rather than typed in."""
    pictures_given = QtCore.Signal(list)

    @staticmethod
    def pictures(source):
        """The pictures in pasted or dropped data, kept to send."""
        kept = []
        if source.hasImage():
            path = images.keep(QtGui.QImage(source.imageData()))
            if path:
                kept.append(path)
        elif source.hasUrls():
            for url in source.urls():
                if url.isLocalFile():
                    path = images.keep(url.toLocalFile())
                    if path:
                        kept.append(path)
        return kept

    def canInsertFromMimeData(self, source):
        if source.hasImage() or source.hasUrls():
            return True
        return super(MessageBox, self).canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        kept = self.pictures(source)
        if kept:
            self.pictures_given.emit(kept)
            return
        super(MessageBox, self).insertFromMimeData(source)


class Later(object):
    """The HTML of a box, as each message is, made once it is wanted, so
    a chat opened makes only what it shows first and the rest as it is
    filled in, see Transcript.fill."""
    __slots__ = ('make', 'made')

    def __init__(self, make):
        self.make = make
        self.made = None

    @property
    def html(self):
        if self.make is not None:
            self.made = self.make()
            self.make = None
        return self.made


def _html(part):
    return part.html if isinstance(part, Later) else part


def _same(chunk, other):
    """Whether two pieces of the chat show the same."""
    return len(chunk) == len(other) and all(
        part is was or _html(part) == _html(was)
        for part, was in zip(chunk, other))


class Transcript(QtWidgets.QTextBrowser):
    """The chat, kept quick however long it gets.

    Each new width wraps all of it again, which takes a long chat a good
    part of a second, so while one is being resized, as by dragging a
    splitter, it keeps its width and wraps once the resizing pauses. A
    short one wraps as it goes.

    Only what changed is put in again, see show_parts, and a chat opened
    shows its newest messages at once and puts the older ones in above
    them a little at a time, see fill.
    """
    #: How long a wrap may take and still follow the resize, in ms.
    LIVE_WRAP = 16
    #: How long the resizing pauses before a long chat wraps, in ms.
    WRAP_DELAY = 150
    #: How long putting in older messages may hold the editor, in ms.
    FILL_SLICE = 25
    #: The view held at the bottom, see fill.
    BOTTOM = 'bottom'

    def __init__(self, parent=None):
        super(Transcript, self).__init__(parent)
        self.setLineWrapMode(QtWidgets.QTextEdit.FixedPixelWidth)
        self.setUndoRedoEnabled(False)
        self.wrap_took = 0.0
        # The HTML to show, in pieces, see show_parts. Those from top on
        # are shown, and starts says where each of those starts.
        self.chunks = []
        self.top = 0
        self.starts = []
        self.wrap_timer = QtCore.QTimer(self)
        self.wrap_timer.setSingleShot(True)
        self.wrap_timer.setInterval(self.WRAP_DELAY)
        self.wrap_timer.timeout.connect(self.wrap)
        self.fill_timer = QtCore.QTimer(self)
        self.fill_timer.setSingleShot(True)
        self.fill_timer.setInterval(0)
        self.fill_timer.timeout.connect(self.fill)
        # Where the view is held while older messages come in above it,
        # see fill: a scroll value, BOTTOM, or None once let go.
        self.hold = None
        self.holding = False
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(self.keep_hold)
        bar.valueChanged.connect(self.let_go)

    def resizeEvent(self, event):
        super(Transcript, self).resizeEvent(event)
        if self.wrap_took <= self.LIVE_WRAP:
            self.wrap()
        else:
            self.wrap_timer.start()

    @property
    def filling(self):
        """Whether older messages are still to be put in."""
        return self.top > 0

    def start_over(self):
        """Empty the chat, so what is shown next, as another chat, is
        filled in from its end, see fill."""
        self.fill_timer.stop()
        self.hold = None
        self.clear()
        self.chunks = []
        self.top = 0
        self.starts = []

    def show_parts(self, parts):
        """Show the chat as parts of HTML, such as its messages, each a
        string or a box as Later. Only the
        parts that changed are put in again, so a reply growing costs
        only itself, and what is read stays where it is. Shown after
        start_over, it is filled in from the end, see fill.

        It is cut only after a box (a table), as each message is one, so
        a piece put in again starts on the empty line a box leaves under
        it. This way the chat looks the same as when shown whole.
        """
        chunks = []
        for part in parts:
            if not chunks or isinstance(chunks[-1][-1], Later) or (
                    chunks[-1][-1].endswith('</table>')):
                chunks.append([])
            chunks[-1].append(part)
        if not (self.chunks and chunks) or len(chunks) < self.top:
            self.start_over()
            self.chunks = chunks
            self.top = len(chunks)
            self.fill()
            return
        # Those not in yet are put in as they are by then.
        shown = min(len(chunks), len(self.chunks))
        changed = [index for index in range(self.top, shown)
                   if not _same(chunks[index], self.chunks[index])]
        if not changed and len(chunks) == len(self.chunks):
            self.chunks = chunks
            return
        cursor = QtGui.QTextCursor(self.document())
        cursor.beginEditBlock()
        if len(self.chunks) > shown:
            self.cut(cursor, self.starts[shown - self.top])
            del self.starts[shown - self.top:]
        for index in changed:
            self.replace(cursor, index - self.top, chunks[index])
        for chunk in chunks[shown:]:
            cursor.movePosition(QtGui.QTextCursor.End)
            self.starts.append(cursor.position())
            self.put(cursor, chunk)
        cursor.endEditBlock()
        self.chunks = chunks

    def cut(self, cursor, start, end=None):
        """Take out the chat from start, to end or its end, leaving the
        empty line under the box before laid out as one."""
        cursor.setPosition(start)
        if end is None:
            cursor.movePosition(QtGui.QTextCursor.End,
                                QtGui.QTextCursor.KeepAnchor)
        else:
            cursor.setPosition(end, QtGui.QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        if cursor.block().length() == 1:
            # The empty line left may have been the first of what was
            # taken out, and still laid out as that.
            cursor.setBlockFormat(self.gap())
            cursor.setBlockCharFormat(QtGui.QTextCharFormat())

    def replace(self, cursor, shown, chunk):
        """Put chunk in place of the one shown at index shown."""
        if shown == len(self.starts) - 1:
            self.cut(cursor, self.starts[shown])
            self.put(cursor, chunk)
            return
        length = self.document().characterCount()
        self.cut(cursor, self.starts[shown], self.starts[shown + 1])
        self.put(cursor, chunk)
        added = self.document().characterCount() - length
        for later in range(shown + 1, len(self.starts)):
            self.starts[later] += added

    @classmethod
    def put(cls, cursor, chunk):
        """Put a piece of the chat in where the cursor is: on an empty
        line, under a box or at the top. Each box in it is put in as a
        frame, which is laid out a third as long as a table."""
        text = ''.join(_html(part) for part in chunk)
        if not text.startswith('<table') and cursor.position():
            # Text after a box starts below its empty line.
            cursor.insertBlock(QtGui.QTextBlockFormat(),
                               QtGui.QTextCharFormat())
        cls.put_parts(cursor, chat_render.boxes(text))

    @classmethod
    def put_parts(cls, cursor, parts):
        for part in parts:
            if isinstance(part, chat_render.Box):
                if cursor.block().length() == 1:
                    cursor.setBlockFormat(cls.gap())
                look = QtGui.QTextFrameFormat()
                look.setBackground(QtGui.QColor(part.background))
                look.setPadding(part.padding)
                look.setTopMargin(part.top)
                look.setBottomMargin(part.bottom)
                look.setBorder(0)
                frame = cursor.insertFrame(look)
                cls.put_parts(cursor, part.parts)
                cursor.setPosition(frame.lastPosition() + 1)
                cursor.setBlockFormat(cls.gap())
            else:
                cls.put_html(cursor, part)

    @staticmethod
    def gap():
        """How the empty line a frame always has before and after it is
        laid out: taking no room, as it does by a table, so the boxes
        are as far apart as their margins say."""
        look = QtGui.QTextBlockFormat()
        fixed = QtGui.QTextBlockFormat.FixedHeight
        # Given as a number, which every Qt takes.
        look.setLineHeight(0.0, int(getattr(fixed, 'value', fixed)))
        return look

    @staticmethod
    def put_html(cursor, text):
        """Put HTML in on the empty line the cursor is on. Its first line
        would join that one, and be laid out as it is, so code would
        wrap and lose its room, unless given how it is laid out first."""
        document = QtGui.QTextDocument()
        document.setHtml(text)
        first = document.firstBlock()
        if first.textList() is None:
            cursor.setBlockFormat(first.blockFormat())
        cursor.insertFragment(QtGui.QTextDocumentFragment(document))

    def fill(self):
        """Put older messages in above those shown, newest first, for
        FILL_SLICE ms at a time, until all are in. What is being read
        stays where it is on screen, or at the bottom if it was there."""
        self.fill_timer.stop()
        start = time.perf_counter()
        document = self.document()
        layout = document.documentLayout()
        bar = self.verticalScrollBar()
        while self.top:
            at_bottom = bar.value() >= bar.maximum()
            cursor = QtGui.QTextCursor(document)
            cursor.beginEditBlock()
            length = document.characterCount()
            top_line = document.begin()
            was_at = layout.blockBoundingRect(top_line).top()
            text_on_top = top_line.length() > 1
            if text_on_top:
                # Text at the top, as the day before a message, is moved
                # down a line, laid out as it was, to leave an empty line
                # under what is put in above it.
                cursor.insertBlock(top_line.blockFormat(),
                                   top_line.charFormat())
                cursor.setPosition(0)
                cursor.setBlockFormat(QtGui.QTextBlockFormat())
                cursor.setBlockCharFormat(QtGui.QTextCharFormat())
            self.top -= 1
            self.put(cursor, self.chunks[self.top])
            under = cursor.position()
            cursor.endEditBlock()
            added = document.characterCount() - length
            self.starts = [0, under][:len(self.starts) + 1] + [
                at + added for at in self.starts[1:]]
            if at_bottom:
                self.hold_at(self.BOTTOM)
            else:
                # What was at the top is lower by what was put in above.
                was_on_top = document.findBlock(under)
                if text_on_top:
                    was_on_top = was_on_top.next()
                moved = layout.blockBoundingRect(was_on_top).top() - was_at
                self.hold_at(bar.value() + int(round(moved)))
            if (time.perf_counter() - start) * 1000 > self.FILL_SLICE:
                break
        if self.top:
            self.fill_timer.start()

    def hold_at(self, value):
        """Keep the view at value, or at the bottom, as the text above
        is laid out, until scrolled."""
        self.hold = value
        self.keep_hold(0, self.verticalScrollBar().maximum())

    def keep_hold(self, _minimum, maximum):
        if self.hold is None:
            return
        self.holding = True
        try:
            self.verticalScrollBar().setValue(
                maximum if self.hold == self.BOTTOM else self.hold)
        finally:
            self.holding = False

    def let_go(self, value):
        """Scrolled by hand, so no longer held."""
        if not self.holding and self.hold is not None:
            bar = self.verticalScrollBar()
            held = bar.maximum() if self.hold == self.BOTTOM else self.hold
            if value != held:
                self.hold = None

    def wrap(self):
        """Wrap the chat to the width it is shown at."""
        self.wrap_timer.stop()
        width = self.viewport().width()
        if width == self.lineWrapColumnOrWidth():
            return
        start = time.perf_counter()
        self.setLineWrapColumnOrWidth(width)
        self.wrap_took = (time.perf_counter() - start) * 1000


def _chip(text, tip):
    """A small toggle, on or off, for what the assistant may do."""
    chip = _button(text, 'aiChip')
    chip.setCheckable(True)
    chip.setToolTip(tip)
    return chip


class AiAssistant(DockWidgetBase):
    #: How often a reply coming in is shown, at most, in ms.
    REPLY_EVERY = 60

    open_settings = QtCore.Signal()
    # A graph file linked in the chat was clicked.
    open_graph = QtCore.Signal(str)
    # An attribute linked in the chat was clicked, by name. Its node is
    # selected first.
    show_attr = QtCore.Signal(str)

    def __init__(self, title='AI Assistant', parent=None, minimum_width=300,
                 store=None, prefs=None, chat_store=None):
        super(AiAssistant, self).__init__(title=title, parent=parent,
                                          minimum_width=minimum_width)
        self.store = store
        if chat_store is None:
            # Given its own prefs (as tests are), it keeps chats in memory.
            chat_store = chats.ChatStore(chats.CHATS_DIR if prefs is None
                                         else None)
        self.chat_store = chat_store
        self.prefs = prefs if prefs is not None else user_dir.user_prefs
        self.messages = []
        # How each message was shown, by id, while a reply comes in.
        self.message_html = {}
        # Pictures to send with the next message, as kept by images.keep.
        self.pending_pictures = []
        self.chat_id = None
        self.chat_created = None
        self.reply = ''
        self.reply_time = None
        # What the tools did in the reply coming, by call.
        self.reply_tools = []
        self.toolbox = None
        self.memory = Memory(self.prefs)
        # Folders the user let the assistant read in this chat only.
        self.chat_folders = set()
        self.access_loop = None
        self.access_answer = tools.DENY
        self.thread = None
        self.speaker = ''
        self.models_threads = []
        # Replies still ending for a chat that was left.
        self.left_threads = []

        self.main_widget = QtWidgets.QWidget(parent=self)
        self.main_widget.setObjectName('aiPanel')
        theme.style(self.main_widget, STYLE_TEMPLATE)
        self.setWidget(self.main_widget)
        layout = QtWidgets.QVBoxLayout(self.main_widget)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        top = QtWidgets.QHBoxLayout()
        top.setSpacing(4)
        self.provider_combo = QtWidgets.QComboBox()
        self.provider_combo.currentIndexChanged.connect(
            self.on_provider_changed)
        top.addWidget(self.provider_combo)
        self.model_combo = QtWidgets.QComboBox()
        self.model_combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.model_combo.setMinimumContentsLength(10)
        self.model_combo.currentTextChanged.connect(self.on_model_changed)
        top.addWidget(self.model_combo, 1)
        self.settings_button = _button('Settings', 'aiGhost')
        self.settings_button.setToolTip('Sign in, API keys and models')
        self.settings_button.clicked.connect(self.open_settings.emit)
        top.addWidget(self.settings_button)
        layout.addLayout(top)

        self.account_label = QtWidgets.QLabel()
        self.sign_in_check = SignInCheck(self)
        self.sign_in_check.known.connect(self.on_sign_ins_known)
        self.account_label.setObjectName('aiMuted')
        self.account_label.setWordWrap(True)
        layout.addWidget(self.account_label)

        self.setup_label = QtWidgets.QLabel()
        self.setup_label.setWordWrap(True)
        self.setup_label.linkActivated.connect(
            lambda _link: self.open_settings.emit())
        layout.addWidget(self.setup_label)

        chats_top = QtWidgets.QWidget()
        chats_layout = QtWidgets.QVBoxLayout(chats_top)
        chats_layout.setContentsMargins(0, 0, 0, 4)
        chats_layout.setSpacing(4)
        chats_header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel('CHATS')
        title.setObjectName('aiHeading')
        chats_header.addWidget(title)
        chats_header.addStretch()
        self.new_button = _button('+  New Chat', 'aiGhost')
        self.new_button.setToolTip('Start a new chat. This one is kept in '
                                   'the list.')
        self.new_button.clicked.connect(self.new_chat)
        chats_header.addWidget(self.new_button)
        chats_layout.addLayout(chats_header)
        self.chat_list = QtWidgets.QListWidget()
        self.chat_list.setObjectName('aiChats')
        self.chat_list.setToolTip('Right click a chat to pin or delete it')
        self.chat_list.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.chat_list.customContextMenuRequested.connect(
            self.chat_menu)
        self.chat_list.itemClicked.connect(self.on_chat_clicked)
        self.chat_list.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarAlwaysOff)
        self.chat_list.setTextElideMode(QtCore.Qt.ElideRight)
        chats_layout.addWidget(self.chat_list)

        self.transcript = Transcript()
        self.transcript.setObjectName('aiTranscript')
        # Every link is followed here, see on_link_clicked.
        self.transcript.setOpenLinks(False)
        self.transcript.anchorClicked.connect(self.on_link_clicked)
        # Stays where it is scrolled while a reply comes in, and follows
        # the reply again once scrolled back to the bottom.
        self.follow = StickToBottom(self.transcript)
        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(6)
        self.splitter.addWidget(chats_top)
        self.splitter.addWidget(self.transcript)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([170, 400])
        layout.addWidget(self.splitter, 1)

        code_row = QtWidgets.QHBoxLayout()
        code_row.setSpacing(4)
        code_row.addStretch()
        self.apply_button = _button('Apply Code', 'aiGhost')
        self.apply_button.setToolTip(
            'Replace the selected node\'s code with the last code block in '
            'the reply. Undo puts it back.')
        self.apply_button.clicked.connect(self.apply_code)
        code_row.addWidget(self.apply_button)
        self.copy_button = _button('Copy Code', 'aiGhost')
        self.copy_button.setToolTip('Copy the last code block in the reply.')
        self.copy_button.clicked.connect(self.copy_code)
        code_row.addWidget(self.copy_button)
        layout.addLayout(code_row)

        # Asks before the assistant reads somewhere new, as Claude Code
        # does.
        self.ask_frame = QtWidgets.QFrame()
        self.ask_frame.setObjectName('aiAsk')
        ask_layout = QtWidgets.QVBoxLayout(self.ask_frame)
        ask_layout.setContentsMargins(10, 8, 10, 8)
        ask_layout.setSpacing(4)
        self.ask_title = QtWidgets.QLabel()
        self.ask_title.setObjectName('aiAskTitle')
        self.ask_title.setWordWrap(True)
        ask_layout.addWidget(self.ask_title)
        self.ask_path = QtWidgets.QLabel()
        self.ask_path.setObjectName('aiAskPath')
        self.ask_path.setWordWrap(True)
        # A link, to look in the folder before answering.
        self.ask_path.setTextInteractionFlags(
            QtCore.Qt.TextBrowserInteraction)
        self.ask_path.setTextFormat(QtCore.Qt.RichText)
        self.ask_path.setOpenExternalLinks(True)
        ask_layout.addWidget(self.ask_path)
        self.ask_reason = QtWidgets.QLabel()
        self.ask_reason.setObjectName('aiMuted')
        self.ask_reason.setTextFormat(QtCore.Qt.PlainText)
        self.ask_reason.setWordWrap(True)
        ask_layout.addWidget(self.ask_reason)
        ask_buttons = QtWidgets.QHBoxLayout()
        ask_buttons.setSpacing(4)
        self.allow_button = _button('Allow', 'aiSend')
        self.allow_button.setToolTip('Let it read this folder in this chat')
        self.allow_button.clicked.connect(
            lambda: self.answer_access(tools.ONCE))
        self.always_button = _button('Always allow', 'aiGhost')
        self.always_button.setToolTip(
            'Let it read this folder in every chat. It is remembered in '
            'Edit > Preferences > AI Assistant > Memory, where you can take it back.')
        self.always_button.clicked.connect(
            lambda: self.answer_access(tools.ALWAYS))
        self.deny_button = _button('Deny', 'aiGhost')
        self.deny_button.clicked.connect(
            lambda: self.answer_access(tools.DENY))
        for button in (self.allow_button, self.always_button,
                       self.deny_button):
            ask_buttons.addWidget(button)
        ask_buttons.addStretch()
        ask_layout.addLayout(ask_buttons)
        self.ask_frame.hide()
        layout.addWidget(self.ask_frame)

        # The message box, with what the assistant may do under it.
        composer = QtWidgets.QFrame()
        composer.setObjectName('aiComposer')
        composer_layout = QtWidgets.QVBoxLayout(composer)
        composer_layout.setContentsMargins(8, 6, 6, 6)
        composer_layout.setSpacing(4)
        # The pictures to send, small, each with a way to take it off.
        self.pictures_row = QtWidgets.QWidget()
        self.pictures_layout = QtWidgets.QHBoxLayout(self.pictures_row)
        self.pictures_layout.setContentsMargins(0, 0, 0, 0)
        self.pictures_layout.setSpacing(4)
        self.pictures_row.hide()
        composer_layout.addWidget(self.pictures_row)
        self.input = MessageBox()
        self.input.setObjectName('aiInput')
        self.input.setPlaceholderText('Ask about the graph, or ask for '
                                      'changes. Paste or drop a picture to '
                                      'show it. Ctrl+Enter sends.')
        self.input.setMaximumHeight(90)
        self.input.installEventFilter(self)
        self.input.pictures_given.connect(self.add_pictures)
        self.chat_list.installEventFilter(self)
        composer_layout.addWidget(self.input)
        options = QtWidgets.QHBoxLayout()
        options.setSpacing(4)
        self.include_check = _chip(
            'Selection', 'Send the selected nodes, their attributes and code '
            'with your message.')
        self.include_check.setChecked(bool(self.prefs.get(
            user_dir.USER_PREF.AI_INCLUDE_SELECTION, True)))
        self.include_check.toggled.connect(self.on_include_toggled)
        self.edit_check = _chip(
            'Edit graph', 'The assistant can make, change and delete nodes, '
            'hierarchies, code, attributes and layers. All the changes in '
            'a reply are one undo step, so Ctrl+Z takes them back.')
        self.edit_check.setChecked(bool(self.prefs.get(
            user_dir.USER_PREF.AI_ALLOW_EDITS, True)))
        self.edit_check.toggled.connect(self.on_edit_toggled)
        self.run_check = _chip(
            'Run code', 'The assistant can run nodes, builds and snippets of '
            'Python in the editor or host (such as Maya) to test its work '
            'and read what they print. Leave off unless you want that.')
        self.run_check.setProperty('risk', True)
        self.run_check.setChecked(bool(self.prefs.get(
            user_dir.USER_PREF.AI_ALLOW_RUNS, False)))
        self.run_check.toggled.connect(self.on_run_toggled)
        for chip in (self.include_check, self.edit_check, self.run_check):
            options.addWidget(chip)
        options.addStretch()
        self.picture_button = _button('Picture', 'aiChip')
        self.picture_button.setToolTip(
            'Send pictures with your message, such as a screenshot of the '
            'graph or an error. You can paste or drop them into the box '
            'too.')
        self.picture_button.clicked.connect(self.choose_pictures)
        options.addWidget(self.picture_button)
        self.send_button = _button('Send', 'aiSend')
        self.send_button.clicked.connect(self.send_or_stop)
        options.addWidget(self.send_button)
        composer_layout.addLayout(options)
        layout.addWidget(composer)

        self.status_label = QtWidgets.QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.render_timer = QtCore.QTimer(self)
        self.render_timer.setSingleShot(True)
        self.render_timer.setInterval(self.REPLY_EVERY)
        self.render_timer.timeout.connect(self.render_reply)
        self.refresh_providers()
        self.refresh_chat_list()
        self.update_buttons()

    # Model connections
    def set_stage_model_connections(self, model, connect):
        self.model_signal_connections = [
            (model.selection_changed, self.on_selection_changed),
        ]
        super(AiAssistant, self).set_stage_model_connections(model, connect)

    def set_stage_model(self, stage_model):
        super(AiAssistant, self).set_stage_model(stage_model)
        self.on_selection_changed()

    def on_selection_changed(self, *_args):
        self.update_buttons()

    def follow_window_graph(self):
        """Work on the graph the window shows. The panel is handed it as
        tabs change, but once it was left with none while a graph was
        open, and every reply said it could not see or edit the graph.
        Asked before each message, so that cannot last.
        """
        window = self.parent()
        current = getattr(window, 'get_current_view', None)
        view = current() if current else None
        model = getattr(view, 'model', None)
        if model is None or model is self.stage_model:
            return
        logger.warning('The AI Assistant had %s, not the open graph. '
                       'It now has the open graph.',
                       'no graph' if self.stage_model is None
                       else 'another graph')
        self.set_stage_model(model)

    # Providers
    def provider(self):
        provider_id = self.provider_combo.currentData()
        return providers.get_provider(provider_id, store=self.store,
                                      prefs=self.prefs)

    def refresh_providers(self):
        """Show what is set up. Called again when the settings change.
        Claude Code and Codex are asked who is signed in off the UI thread
        first, when what they said is not known."""
        if not self.sign_in_check.start():
            self.account_label.setText('Checking who is signed in...')
            return
        current = (self.provider_combo.currentData() or
                   self.prefs.get(user_dir.USER_PREF.AI_PROVIDER))
        self.provider_combo.blockSignals(True)
        self.provider_combo.clear()
        ready = []
        for provider in providers.get_providers(store=self.store,
                                                prefs=self.prefs):
            set_up = provider.status() != 'Not set up.'
            self.provider_combo.addItem(provider.label, provider.id)
            if set_up:
                ready.append(provider.id)
            else:
                index = self.provider_combo.count() - 1
                self.provider_combo.setItemData(
                    index, '{} is not set up'.format(provider.label),
                    QtCore.Qt.ToolTipRole)
        if current not in ready and ready:
            current = ready[0]
        index = self.provider_combo.findData(current)
        self.provider_combo.setCurrentIndex(max(index, 0))
        self.provider_combo.blockSignals(False)
        if ready:
            self.setup_label.hide()
        else:
            self.setup_label.setText(
                'Sign in or add an API key to start. '
                '<a href="settings">Open the AI Assistant settings</a>.')
            self.setup_label.show()
        self.on_provider_changed()

    def on_sign_ins_known(self):
        if not self.busy:
            self.refresh_providers()

    def on_provider_changed(self, *_args):
        provider = self.provider()
        if provider is None:
            return
        status = provider.status()
        self.account_label.setText(status)
        if status == 'Not set up.':
            self.set_models(provider.id, [], 'Not set up')
        else:
            models = provider.cached_models()
            if models is None:
                self.set_models(provider.id, [], 'Loading models...')
                self.load_models(provider)
            else:
                self.set_models(provider.id, models)
        self.update_buttons()

    def load_models(self, provider, refresh=False):
        thread = TaskThread(
            lambda cancelled: provider.models(refresh=refresh), parent=self)
        thread.done.connect(
            lambda models: self.set_models(provider.id, models))
        thread.failed.connect(
            lambda message: self.on_models_failed(provider, message))
        # Kept until it ends; a newer one may start for another provider.
        self.models_threads.append(thread)
        thread.finished.connect(lambda: self.models_threads.remove(thread))
        thread.start()

    def on_models_failed(self, provider, message):
        if provider.id != self.provider_combo.currentData():
            return
        self.set_models(provider.id, [], 'No models')
        self.show_error('Could not get the {} models: {}'.format(
            provider.label, message))

    def set_models(self, provider_id, models, empty_text='No models'):
        """Offer only the models the provider has, with one chosen."""
        if provider_id != self.provider_combo.currentData():
            return
        provider = self.provider()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(models)
        self.model_combo.setPlaceholderText(empty_text)
        chosen = provider.choose_model(models)
        if chosen:
            self.model_combo.setCurrentText(chosen)
        else:
            self.model_combo.setCurrentIndex(-1)
        self.model_combo.setEnabled(bool(models))
        self.model_combo.blockSignals(False)
        if chosen and chosen != provider.model:
            provider.model = chosen
        self.update_buttons()

    def on_model_changed(self, text):
        provider = self.provider()
        if provider is not None and text:
            provider.model = text
        self.update_buttons()

    def on_include_toggled(self, state):
        self.prefs[user_dir.USER_PREF.AI_INCLUDE_SELECTION] = bool(state)

    def on_edit_toggled(self, state):
        self.prefs[user_dir.USER_PREF.AI_ALLOW_EDITS] = bool(state)

    def on_run_toggled(self, state):
        self.prefs[user_dir.USER_PREF.AI_ALLOW_RUNS] = bool(state)

    @property
    def can_edit(self):
        return self.edit_check.isChecked() and self.stage_model is not None

    @property
    def can_run(self):
        return self.run_check.isChecked() and self.stage_model is not None

    # Chat
    @property
    def busy(self):
        return bool(self.thread and self.thread.isRunning())

    def eventFilter(self, widget, event):
        if (widget is self.chat_list and
                event.type() == QtCore.QEvent.KeyPress and
                event.key() == QtCore.Qt.Key_Delete):
            item = self.chat_list.currentItem()
            if item and item.data(QtCore.Qt.UserRole):
                self.delete_chat(item.data(QtCore.Qt.UserRole))
            return True
        if (widget is self.input and
                event.type() == QtCore.QEvent.KeyPress and
                event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) and
                event.modifiers() & QtCore.Qt.ControlModifier):
            self.send_or_stop()
            return True
        return super(AiAssistant, self).eventFilter(widget, event)

    def send_or_stop(self):
        if self.busy:
            self.stop()
        else:
            self.send()

    # Pictures
    def choose_pictures(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, 'Send Pictures', '', images.FILE_FILTER)
        self.add_pictures([kept for kept in map(images.keep, paths)
                           if kept])

    def add_pictures(self, paths):
        """Send these pictures, kept by images.keep, with the next
        message."""
        self.pending_pictures += list(paths)
        self.show_pending_pictures()
        self.update_buttons()

    def remove_picture(self, path):
        if path in self.pending_pictures:
            self.pending_pictures.remove(path)
        self.show_pending_pictures()
        self.update_buttons()

    def show_pending_pictures(self):
        while self.pictures_layout.count():
            item = self.pictures_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for path in self.pending_pictures:
            thumb = QtWidgets.QToolButton()
            thumb.setIcon(QtGui.QIcon(path))
            thumb.setIconSize(QtCore.QSize(48, 48))
            thumb.setAutoRaise(True)
            thumb.setCursor(QtCore.Qt.PointingHandCursor)
            thumb.setToolTip('Sent with your message. Click to take it off.')
            thumb.clicked.connect(functools.partial(self.remove_picture,
                                                    path))
            self.pictures_layout.addWidget(thumb)
        self.pictures_layout.addStretch()
        self.pictures_row.setVisible(bool(self.pending_pictures))

    def send(self, text=None):
        text = (text if text is not None else
                self.input.toPlainText()).strip()
        pictures = list(self.pending_pictures)
        if not (text or pictures) or self.busy:
            return
        self.follow_window_graph()
        provider = self.provider()
        model = self.model_combo.currentText()
        if not model:
            self.show_error('{} has no model to use. Check its sign in in '
                            'the AI Assistant settings.'.format(
                                provider.label))
            return
        # A picture sent on its own still needs words to go with it.
        content = text or 'Look at the attached picture.'
        if self.include_check.isChecked():
            selection = context.describe_selection(self.stage_model)
            if selection:
                content = '{}\n\nThe selected nodes:\n\n{}'.format(
                    content, selection)
        message = {'role': 'user', 'content': content, 'shown': text,
                   'time': time.time()}
        if pictures:
            message['images'] = pictures
        self.messages.append(message)
        # Sending goes to the bottom, to the answer coming.
        self.follow.stuck = True
        self.save_chat()
        self.input.clear()
        self.pending_pictures = []
        self.show_pending_pictures()
        self.reply = ''
        self.reply_time = time.time()
        self.clear_error()
        self.status_label.setText('{} is answering...'.format(
            provider.label))
        sent = [{key: m[key] for key in ('role', 'content', 'images')
                 if key in m} for m in self.messages]
        # Without tools the model is told about the graph, and changes it
        # with a block of actions in its answer.
        fallback = context.system_prompt()
        if self.can_edit:
            fallback += '\n\n' + graph_actions.instructions()
            fallback += '\n\nThe graph as it is now:\n\n{}'.format(
                graph_actions.describe_graph(self.stage_model))
        remembered = self.memory.describe()
        if remembered:
            fallback += '\n\n' + remembered
        self.reply_tools = []
        self.toolbox = tools.Toolbox(self.stage_model,
                                     can_edit=self.can_edit,
                                     can_run=self.can_run, parent=self,
                                     memory=self.memory,
                                     chat_folders=self.chat_folders,
                                     ask_access=self.ask_access)
        self.toolbox.activity.connect(self.on_tool_activity)
        system = context.system_prompt() + '\n\n' + tools.instructions()
        if remembered:
            system += '\n\n' + remembered
        self.speaker = '{} \u00b7 {}'.format(provider.label, model)
        self.thread = ChatThread(provider, sent, system, model, parent=self,
                                 tools=self.toolbox,
                                 fallback_system=fallback)
        self.thread.chunk.connect(self.on_chunk)
        self.thread.failed.connect(self.on_failed)
        self.thread.tools_dropped.connect(self.on_tools_dropped)
        self.thread.finished.connect(self.on_finished)
        self.thread.start()
        self.render()
        self.update_buttons()

    def stop(self):
        if self.thread:
            self.thread.cancel()
        self.answer_access(tools.DENY)

    def on_chunk(self, text):
        self.reply += text
        if not self.render_timer.isActive():
            self.render_timer.start()

    def on_failed(self, message):
        self.show_error(message)

    def on_tool_activity(self, event):
        for i, known in enumerate(self.reply_tools):
            if known['id'] == event['id']:
                self.reply_tools[i] = dict(event)
                break
        else:
            self.reply_tools.append(dict(event))
        if not self.render_timer.isActive():
            self.render_timer.start()

    def on_tools_dropped(self):
        self.reply_tools.append({
            'id': -1, 'name': '', 'kind': tools.READ, 'state': 'note',
            'label': 'This model can not use tools, so it answered without '
                     'them', 'detail': ''})

    # Reading somewhere new
    def ask_access(self, folder, reason):
        """Ask the user to let the assistant read folder. Waits for the
        answer, which is ONCE, ALWAYS or DENY."""
        toolbox = self.toolbox
        if toolbox is None or toolbox.cancelled.is_set():
            return tools.DENY
        provider = self.provider()
        who = provider.label if provider else 'The assistant'
        self.ask_title.setText('{} wants to read files in'.format(who))
        self.ask_path.setText(chat_render.linked(
            folder, chat_render.Links()))
        self.ask_reason.setText(reason or '')
        self.ask_reason.setVisible(bool(reason))
        self.ask_frame.show()
        # The answer is needed here, so bring the panel forward.
        self.show()
        self.raise_()
        self.allow_button.setFocus()
        self.access_answer = tools.DENY
        loop = QtCore.QEventLoop()
        self.access_loop = loop
        # A stopped reply gets no answer.
        watch = QtCore.QTimer()
        watch.timeout.connect(lambda: toolbox.cancelled.is_set() and
                              loop.quit())
        watch.start(100)
        try:
            loop.exec_()
        finally:
            watch.stop()
            self.access_loop = None
            self.ask_frame.hide()
        if toolbox.cancelled.is_set():
            return tools.DENY
        return self.access_answer

    def answer_access(self, answer):
        self.access_answer = answer
        if self.access_loop is not None:
            self.access_loop.quit()

    def end_tools(self):
        """The changes the reply made become one undo step."""
        toolbox, self.toolbox = self.toolbox, None
        if toolbox is not None:
            toolbox.finish()
        return toolbox

    @staticmethod
    def tools_record(events):
        return [{'label': e['label'], 'kind': e['kind'],
                 'state': e['state'], 'detail': e.get('detail', '')}
                for e in events]

    def on_finished(self):
        toolbox = self.end_tools()
        if self.reply or (toolbox and toolbox.done):
            message = {'role': 'assistant', 'content': self.reply,
                       'who': self.speaker,
                       'time': self.reply_time or time.time()}
            if self.reply_tools:
                message['tools'] = self.tools_record(self.reply_tools)
            if toolbox is not None and (toolbox.done or toolbox.failed):
                message['done'] = list(toolbox.done)
                message['failed'] = list(toolbox.failed)
            self.messages.append(message)
            self.apply_changes(message)
        elif self.messages and self.messages[-1]['role'] == 'user':
            # Nothing came back, so let the question be asked again.
            failed = self.messages.pop()
            if not self.input.toPlainText():
                self.input.setPlainText(failed['shown'])
        self.save_chat()
        self.reply = ''
        self.reply_tools = []
        if not self.status_label.property('error'):
            self.status_label.setText('')
        self.render()
        self.update_buttons()

    def show_error(self, message):
        self.status_label.setProperty('error', True)
        theme.style(self.status_label, 'color: {ERROR};')
        self.status_label.setText(message)

    def clear_error(self):
        self.status_label.setProperty('error', False)
        theme.style(self.status_label, '')

    def links(self):
        """What the chat can link to: the open graph's nodes and
        attributes, and files and folders."""
        model = self.stage_model
        if model is None:
            return chat_render.Links()
        return chat_render.Links(
            is_node=lambda path: (model.node_exists(path) or
                                  model.node_is_implied(path)),
            has_attr=lambda path, name: model.node_attr_exists(
                path, name, layer=model.comp_layer))

    def on_link_clicked(self, url):
        """Go where a link in the chat goes: a node or attribute is
        selected and framed, a graph file opens in the editor, anything
        else opens as the system opens it."""
        if url.scheme() == chat_render.NODE_SCHEME:
            self.go_to_node(url.path())
            return
        if url.isLocalFile():
            path = url.toLocalFile()
            if path.lower().endswith('.nxt') and os.path.isfile(path):
                self.open_graph.emit(path)
                return
        QtGui.QDesktopServices.openUrl(url)

    def go_to_node(self, path):
        """Select and frame a node, given as /node or /node.attr, and show
        the attribute if there is one."""
        if self.stage_model is None:
            return
        node, attr = chat_render.node_link(path)
        self.stage_model.select_and_frame(node)
        if attr:
            self.show_attr.emit(attr)

    def render(self, finished_too=True):
        """Show the chat. Only what changed is put in the transcript again,
        so a reply coming in costs the same however long the chat is.
        finished_too=False, as while a reply comes in, takes the messages
        before it as they were last shown."""
        parts = []
        days = []
        links = self.links()
        if finished_too:
            self.message_html.clear()

        def day_line(when):
            # The day, wherever it changes, as chat apps show it.
            if not when:
                return
            day = chat_render.day_name(when)
            if not days or days[-1] != day:
                days.append(day)
                parts.append(chat_render.day_html(when))

        for message in self.messages:
            when = message.get('time')
            day_line(when)
            kept = self.message_html.get(id(message))
            if kept is None or kept[0] is not message:
                kept = (message, Later(functools.partial(
                    self.html_of, message, links)))
                self.message_html[id(message)] = kept
            parts.append(kept[1])
        if self.busy and (self.reply or self.reply_tools):
            # The changes are not shown as they arrive, only what they did.
            shown = self.reply.split('```' + graph_actions.FENCE)[0]
            if shown != self.reply:
                shown += '\n\n*Getting the changes ready...*'
            day_line(self.reply_time)
            parts.append(chat_render.reply_html(
                self.speaker, shown, when=self.reply_time,
                activity=self.tools_record(self.reply_tools), links=links))
        elif self.busy:
            parts.append(chat_render.thinking_html(self.speaker))
        with self.follow.writing():
            self.transcript.show_parts(parts)

    def render_reply(self):
        """Show the reply as it comes in. However long it gets, most of
        the time is left to the rest of the editor, so the reply is shown
        less often once showing it takes a while."""
        start = time.perf_counter()
        self.render(finished_too=False)
        took = (time.perf_counter() - start) * 1000
        self.render_timer.setInterval(
            int(min(max(self.REPLY_EVERY, took * 3), 300)))

    @staticmethod
    def html_of(message, links):
        """How a message in the chat is shown."""
        when = message.get('time')
        if message['role'] == 'user':
            return chat_render.user_html(
                message.get('shown', message['content']), when,
                pictures=message.get('images'), links=links)
        return chat_render.reply_html(
            message.get('who', 'Assistant'),
            graph_actions.without_actions(message['content']),
            chat_render.changes_html(message, links), when,
            activity=message.get('tools'), links=links)

    def apply_changes(self, message):
        """Make the changes a reply asks for, if it may."""
        actions, problems = graph_actions.find_actions(message['content'])
        if not actions and not problems:
            return
        if not self.edit_check.isChecked():
            message['note'] = ('It suggested changes to the graph. Turn '
                               'on "Edit graph" to allow them.')
            return
        if self.stage_model is None:
            message['note'] = 'Open a graph for it to change.'
            return
        done, failed = graph_actions.Applier(self.stage_model).apply(actions)
        failed = problems + failed
        message['done'] = message.get('done', []) + done
        message['failed'] = message.get('failed', []) + failed
        if failed:
            self.show_error('{} of the changes could not be made.'.format(
                len(failed)))

    # Chats
    def save_chat(self):
        """Keep the chat as it is now. A chat is only kept once it has a
        message, and one left with none is removed."""
        if not self.messages:
            if self.chat_id:
                self.chat_store.delete(self.chat_id)
                self.chat_id = None
                self.refresh_chat_list()
            return
        if not self.chat_id:
            self.chat_id = self.chat_store.new_id()
            self.chat_created = time.time()
        self.chat_store.save({'id': self.chat_id, 'messages': self.messages,
                              'created': self.chat_created})
        self.refresh_chat_list()

    def refresh_chat_list(self):
        """Pinned chats first, then the rest, most recent first."""
        listed = self.chat_list
        listed.blockSignals(True)
        listed.clear()
        saved = self.chat_store.list()
        pinned = [c for c in saved if c['pinned']]
        recent = [c for c in saved if not c['pinned']]
        for heading, group in (('Pinned', pinned), ('Recent', recent)):
            if not group:
                continue
            if pinned:
                header = QtWidgets.QListWidgetItem(heading)
                header.setFlags(QtCore.Qt.NoItemFlags)
                font = header.font()
                font.setBold(True)
                header.setFont(font)
                listed.addItem(header)
            for chat in group:
                item = QtWidgets.QListWidgetItem('{}  \u00b7  {}'.format(
                    chat['title'], chat_render.short_when(chat['updated'])))
                item.setData(QtCore.Qt.UserRole, chat['id'])
                item.setData(QtCore.Qt.UserRole + 1, chat['pinned'])
                item.setToolTip('{}\n{} at {}'.format(
                    chat['title'], chat_render.day_name(chat['updated']),
                    chat_render.clock(chat['updated'])))
                listed.addItem(item)
                if chat['id'] == self.chat_id:
                    listed.setCurrentItem(item)
        if not self.chat_id:
            listed.setCurrentItem(None)
            listed.clearSelection()
        listed.blockSignals(False)

    def chat_item(self, chat_id):
        for row in range(self.chat_list.count()):
            item = self.chat_list.item(row)
            if item.data(QtCore.Qt.UserRole) == chat_id:
                return item
        return None

    def chat_menu(self, pos):
        item = self.chat_list.itemAt(pos)
        chat_id = item.data(QtCore.Qt.UserRole) if item else None
        if not chat_id:
            return
        pinned = bool(item.data(QtCore.Qt.UserRole + 1))
        menu = QtWidgets.QMenu(self)
        pin = menu.addAction('Unpin' if pinned else 'Pin')
        pin.triggered.connect(
            lambda *_: self.pin_chat(chat_id, not pinned))
        delete = menu.addAction('Delete')
        delete.triggered.connect(lambda *_: self.delete_chat(chat_id))
        menu.exec_(self.chat_list.viewport().mapToGlobal(pos))

    def pin_chat(self, chat_id, pinned=True):
        self.chat_store.set_pinned(chat_id, pinned)
        self.refresh_chat_list()

    def leave_chat(self):
        """Stop a reply still coming, and keep what came of it in the chat
        it belongs to."""
        thread = self.thread
        self.thread = None
        if not (thread and thread.isRunning()):
            return
        thread.cancel()
        for signal in (thread.chunk, thread.failed, thread.finished):
            try:
                signal.disconnect()
            except (RuntimeError, TypeError):
                pass
        toolbox = self.end_tools()
        if self.reply or self.reply_tools:
            message = {
                'role': 'assistant', 'content': self.reply,
                'who': self.speaker, 'time': self.reply_time or time.time(),
                'note': 'Stopped when you left the chat.'}
            if self.reply_tools:
                message['tools'] = self.tools_record(self.reply_tools)
            if toolbox is not None and (toolbox.done or toolbox.failed):
                message['done'] = list(toolbox.done)
                message['failed'] = list(toolbox.failed)
            self.messages.append(message)
        elif self.messages and self.messages[-1]['role'] == 'user':
            self.messages.pop()
        self.reply = ''
        self.reply_tools = []
        self.save_chat()
        self.left_threads.append(thread)
        thread.finished.connect(
            functools.partial(self.left_threads.remove, thread))

    def show_chat(self, chat_id, messages, created=None):
        if chat_id != self.chat_id:
            self.chat_folders = set()
        self.chat_id = chat_id
        self.chat_created = created
        self.messages = messages
        self.reply = ''
        self.clear_error()
        self.status_label.setText('')
        self.refresh_chat_list()
        # A chat opens at its end, newest messages first.
        self.follow.stuck = True
        self.transcript.start_over()
        self.render()
        self.update_buttons()

    def new_chat(self):
        """Start a new chat. The one before is kept in the list."""
        self.leave_chat()
        self.show_chat(None, [])

    def on_chat_clicked(self, item):
        chat_id = item.data(QtCore.Qt.UserRole)
        if chat_id and chat_id != self.chat_id:
            self.open_chat(chat_id)

    def open_chat(self, chat_id):
        self.leave_chat()
        record = self.chat_store.load(chat_id)
        if record is None:
            self.refresh_chat_list()
            self.show_error('That chat could not be opened.')
            return
        self.show_chat(chat_id, record['messages'], record.get('created'))

    def delete_chat(self, chat_id, confirm=True):
        if confirm:
            record = self.chat_store.load(chat_id) or {}
            answer = QtWidgets.QMessageBox.question(
                self, 'Delete Chat',
                'Delete "{}"? It cannot be brought back.'.format(
                    record.get('title') or 'this chat'))
            if answer != QtWidgets.QMessageBox.Yes:
                return
        if chat_id == self.chat_id:
            self.leave_chat()
            self.chat_store.delete(chat_id)
            self.show_chat(None, [])
        else:
            self.chat_store.delete(chat_id)
            self.refresh_chat_list()

    # Code
    def last_reply(self):
        for message in reversed(self.messages):
            if message['role'] == 'assistant':
                return message['content']
        return ''

    def target_node(self):
        model = self.stage_model
        if not model:
            return None
        selection = list(model.selection or [])
        if len(selection) == 1:
            return selection[0]
        return None

    def apply_code(self):
        code = context.last_code_block(self.last_reply())
        path = self.target_node()
        if code is None or not path:
            return
        self.stage_model.set_node_code_lines(path, code.split('\n'))
        self.clear_error()
        self.status_label.setText('Applied to {}. Undo puts the old code '
                                  'back.'.format(path))

    def copy_code(self):
        code = context.last_code_block(self.last_reply())
        if code is not None:
            QtWidgets.QApplication.clipboard().setText(code)
            self.clear_error()
            self.status_label.setText('Copied.')

    def update_buttons(self):
        busy = self.busy
        has_code = context.last_code_block(self.last_reply()) is not None
        self.send_button.setText('Stop' if busy else 'Send')
        if bool(self.send_button.property('stop')) != busy:
            self.send_button.setProperty('stop', busy)
            self.send_button.style().unpolish(self.send_button)
            self.send_button.style().polish(self.send_button)
        self.send_button.setEnabled(busy or bool(
            self.model_combo.currentText()))
        self.copy_button.setEnabled(has_code and not busy)
        self.copy_button.setVisible(has_code)
        self.apply_button.setVisible(has_code)
        self.apply_button.setEnabled(has_code and not busy and
                                     bool(self.target_node()))
        if not busy and self.status_label.text().endswith('answering...'):
            self.status_label.setText('')

    def showEvent(self, event):
        super(AiAssistant, self).showEvent(event)
        # Pick up a sign in made since, here or in Claude Code.
        claude_code.forget_status(older_than=5)
        codex.forget_status(older_than=5)
        if not self.busy:
            self.refresh_providers()

    def closeEvent(self, event):
        self.stop()
        self.end_tools()
        super(AiAssistant, self).closeEvent(event)
