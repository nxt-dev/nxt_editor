"""Letting a list take the letters typed into it before window shortcuts.

Typing in a table or tree jumps to the row starting with what was typed.
Several window wide shortcuts are plain letters, though: Q, W and E switch
between the Raw, Resolved and Cached views, from anywhere in the window.
Qt offers a key to the shortcuts before the widget with focus, so typing
"wei" into the Property Editor's attribute table to find "weight" switched
to the Resolved view instead.

Before a shortcut fires, Qt asks the widget with focus whether it wants
the key itself, with a ShortcutOverride event. Line edits and text edits
say yes to the keys that type, which is why typing in them never set off a
shortcut. Lists do not, so wants_typed_key says yes for them.

Shortcuts that belong to the list itself, or to the panel it is in, still
win: they were put there for while it has focus.
"""
# External
from Qt import QtCore, QtGui, QtWidgets

#: Holding any of these makes a key a shortcut rather than typing.
SHORTCUT_MODIFIERS = (QtCore.Qt.ControlModifier | QtCore.Qt.AltModifier |
                      QtCore.Qt.MetaModifier)


def is_typing(event):
    """Whether a key event types a character: a printable one, with no
    Ctrl, Alt or Meta held. Shift is fine, it types capitals.

    :param event: QKeyEvent
    :rtype: bool
    """
    if event.modifiers() & SHORTCUT_MODIFIERS:
        return False
    text = event.text()
    return bool(text) and text.isprintable()


def key_sequence(event):
    """The key event as a QKeySequence, to compare with shortcuts.

    :param event: QKeyEvent
    :rtype: QtGui.QKeySequence
    """
    try:
        return QtGui.QKeySequence(event.keyCombination())
    except AttributeError:
        # Qt 5 has no key combinations, a key and modifiers OR together.
        return QtGui.QKeySequence(int(event.modifiers()) | event.key())


def has_own_shortcut(widget, event):
    """Whether one of widget's own actions, or one of the panels it is
    in, is set off by the key. Those are meant for while it has focus.

    :param widget: QWidget with focus
    :param event: QKeyEvent
    :rtype: bool
    """
    return own_action(widget, event) is not None


def own_action(widget, event):
    """The action of widget's own, or of a panel it is in, that the key
    sets off, or None.

    :param widget: QWidget with focus
    :param event: QKeyEvent
    :rtype: QtWidgets.QAction or None
    """
    sequence = key_sequence(event)
    owner = widget
    while owner is not None:
        for action in owner.actions():
            if not action.isEnabled():
                continue
            context = action.shortcutContext()
            if owner is not widget and context == QtCore.Qt.WidgetShortcut:
                # Only for while that one widget has focus.
                continue
            if context not in (QtCore.Qt.WidgetShortcut,
                               QtCore.Qt.WidgetWithChildrenShortcut):
                continue
            for shortcut in action.shortcuts():
                if (shortcut.matches(sequence) ==
                        QtGui.QKeySequence.ExactMatch):
                    return action
        if owner.isWindow():
            break
        owner = owner.parentWidget()
    return None


def sets_off(actions, event):
    """Whether the key is the shortcut of one of actions.

    :param actions: QActions
    :param event: QKeyEvent
    :rtype: bool
    """
    sequence = key_sequence(event)
    for action in actions:
        if not action.isEnabled():
            continue
        for shortcut in action.shortcuts():
            if shortcut.matches(sequence) == QtGui.QKeySequence.ExactMatch:
                return True
    return False


def keep_from_window(widget, event, window_actions):
    """Keep a key from the window's shortcuts while typing goes on in
    widget, such as the code editor: Ctrl+S or Delete there edit the text,
    not the graph. Call it from the widget's event(), and return True when
    it does. The actions stay enabled, so their menu entries can still be
    clicked while typing.

    Qt asks the widget with focus for a key before a shortcut fires, with
    a ShortcutOverride event, and a window shortcut's key is claimed. It
    then comes to the widget as a key press, and a key that types is
    typed. Where the widget, or a panel it is in, has its own shortcut on
    the same key, with Ctrl or Alt, such as the code
    editor's Ctrl+= for its font, that one is set off: with both live Qt
    would set off neither.

    :param widget: QWidget with focus
    :param event: any QEvent
    :param window_actions: the window's shortcuts that typing should not
        set off
    :return: whether the event was taken
    :rtype: bool
    """
    kind = event.type()
    if kind not in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress):
        return False
    if not sets_off(window_actions, event):
        return False
    if kind == QtCore.QEvent.ShortcutOverride:
        event.accept()
        return True
    if is_typing(event):
        # A letter types, whatever is bound to it, such as Q, W and E
        # for the Raw, Resolved and Cached views.
        return False
    action = own_action(widget, event)
    if action is None:
        return False
    action.trigger()
    return True


def wants_typed_key(widget, event):
    """Whether widget should keep a key from the window's shortcuts. Call
    it from a widget's event() with the ShortcutOverride event, and accept
    the event when it says yes.

    :param widget: QWidget with focus
    :param event: QKeyEvent, a ShortcutOverride
    :rtype: bool
    """
    if event.type() != QtCore.QEvent.ShortcutOverride:
        return False
    return is_typing(event) and not has_own_shortcut(widget, event)


def text_can(widget, redo=False):
    """Whether widget, being typed in, has an undo of its own to do, or a
    redo when redo.

    :param widget: QWidget with focus
    :rtype: bool
    """
    if isinstance(widget, (QtWidgets.QComboBox, QtWidgets.QAbstractSpinBox)):
        widget = widget.findChild(QtWidgets.QLineEdit)
    if isinstance(widget, QtWidgets.QLineEdit):
        if widget.isReadOnly():
            return False
        return widget.isRedoAvailable() if redo else widget.isUndoAvailable()
    if isinstance(widget, (QtWidgets.QPlainTextEdit, QtWidgets.QTextEdit)):
        if widget.isReadOnly():
            return False
        document = widget.document()
        return (document.isRedoAvailable() if redo
                else document.isUndoAvailable())
    return False


class UndoKeys(QtCore.QObject):
    """Ctrl+Z undoes, whatever in the window has focus.

    A text box claims the undo keys while it has focus, so they undo its
    typing, even when there is none to undo: having clicked into the code
    editor, Ctrl+Z did nothing to a breakpoint just set until the focus
    was taken out of it. Here a widget in the window keeps the keys only
    while it has something of its own to undo or redo. Otherwise the
    window's Undo and Redo have them.

    Each widget is watched from when it first has focus, rather than every
    event in the application, which in a host is all of the host's too.
    """

    def __init__(self, window, undo_action, redo_action):
        super(UndoKeys, self).__init__(window)
        self.window = window
        self.undo_action = undo_action
        self.redo_action = redo_action
        app = QtWidgets.QApplication.instance()
        app.focusChanged.connect(self.on_focus_changed)

    def in_window(self, widget):
        """Whether widget is in the window, a floating panel of it too."""
        while widget is not None:
            if widget is self.window:
                return True
            widget = widget.parentWidget()
        return False

    def on_focus_changed(self, _old, new):
        if new is not None and self.in_window(new):
            new.removeEventFilter(self)
            new.installEventFilter(self)

    def eventFilter(self, widget, event):
        if event.type() != QtCore.QEvent.ShortcutOverride:
            return False
        if sets_off([self.undo_action], event):
            redo = False
        elif sets_off([self.redo_action], event):
            redo = True
        else:
            return False
        if has_own_shortcut(widget, event) or text_can(widget, redo):
            return False
        # Taken without being accepted, so the window's shortcut fires.
        return True
