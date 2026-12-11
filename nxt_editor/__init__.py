# Builtin
import os
import logging
import signal
import sys

# Optional components installed in nxt's own folder, jedi say, made
# importable before anything asks for them. See optional_deps.
from nxt_editor.integration import optional_deps as _optional_deps
try:
    _optional_deps.add_to_path()
except Exception as _error:
    logging.getLogger('nxt.nxt_editor').warning(
        'Could not add the optional components to the path: %s', _error)

# External
import Qt as _Qt
from Qt import QtCompat, QtCore, QtWidgets, QtGui

# Before anything Qt calls back into Python, see pyside_refcount.
from nxt_editor import pyside_refcount as _pyside_refcount
_pyside_refcount.protect_if_needed(_Qt.__binding__)

# Short enum names are quick to look up, see qt_enums.
from nxt_editor import qt_enums as _qt_enums
_qt_enums.hoist(QtCore, QtGui, QtWidgets)

# Internal
import nxt

logger = logging.getLogger('nxt.nxt_editor')

LOGGER_NAME = logger.name

# Set on a QApplication nxt made itself, as opposed to a host's.
OWN_APP_PROPERTY = 'nxt_owns_app'


def owns_qapp():
    """True when the running QApplication is nxt's own, so the editor may
    set application wide state such as the font. False inside a host such
    as Maya, where that state belongs to the host.
    """
    app = QtWidgets.QApplication.instance()
    return bool(app and app.property(OWN_APP_PROPERTY))


def drop_point(event):
    """Where a drag or drop event is, in the widget, as a QPoint. Qt 6
    calls it position(), Qt 5, as in Maya 2024 and before, pos().

    :param event: QDragMoveEvent or QDropEvent
    :rtype: QtCore.QPoint
    """
    if hasattr(event, 'position'):
        return event.position().toPoint()
    return event.pos()


def drop_modifiers(event):
    """The keys held during a drag or drop event. Qt 6 calls it
    modifiers(), Qt 5 keyboardModifiers().

    :param event: QDragMoveEvent or QDropEvent
    :rtype: QtCore.Qt.KeyboardModifiers
    """
    if hasattr(event, 'modifiers'):
        return event.modifiers()
    return event.keyboardModifiers()


class DIRECTIONS:
    UP = 'up'
    DOWN = 'down'
    LEFT = 'left'
    RIGHT = 'right'


class LoggingSignaler(QtCore.QObject):
    """Qt object used to emit logging messages. This object allows us to make
    thread safe visual loggers.
    """
    signal = QtCore.Signal(logging.LogRecord)


class StringSignaler(QtCore.QObject):
    """Qt object used to emit strings. This object allows us to use Qt
    signals in objects that themselves can't be a QObject.
    """
    signal = QtCore.Signal(str)


# The icons, fonts and styles behind the editor's ":" paths. Read from
# resources/ and registered in memory rather than compiled with rcc; see
# qt_resources for why.
from nxt_editor import qt_resources
qt_resources.register()

STYLESHEET = ':styles/styles/dark/dark.qss'
MODERN_STYLESHEET = ':styles/styles/dark/modern.qss'


def stylesheet():
    """The editor's stylesheet, as text.

    The original dark sheet, in the theme's colors, with the modern layer
    after it so the modern one wins where both style something.
    """
    from nxt_editor import theme
    if theme.LOOK == theme.LOOK_HOST and theme.HOST_DRAWS:
        # The host's own widgets, as the host draws them, but for the
        # few places that do not read.
        sheet = theme.fill(theme.HOST_SHEET)
    elif theme.LOOK == theme.LOOK_CLASSIC:
        sheet = _read_resource(STYLESHEET)
    else:
        sheet = (theme.restyle(_read_resource(STYLESHEET)) + '\n' +
                 theme.fill(_read_resource(MODERN_STYLESHEET)))
    # The same scroll bars in every look, see theme.SCROLLBAR_SHEET.
    sheet += '\n' + theme.fill(theme.SCROLLBAR_SHEET)
    extra = theme.extra_stylesheet()
    return sheet + '\n' + extra if extra else sheet


def dress_app():
    """Put the editor's stylesheet on the application, when it is nxt's
    own, and never on a host's."""
    if owns_qapp():
        app = QtWidgets.QApplication.instance()
        sheet = stylesheet()
        if app.styleSheet() != sheet:
            app.setStyleSheet(sheet)


def modern_shapes():
    """The modern stylesheet in the look's colors, for widgets that keep
    their modern shapes in a host that draws the rest of the editor."""
    from nxt_editor import theme
    return theme.fill(_read_resource(MODERN_STYLESHEET))


def _read_resource(path):
    """A text file from the editor's resources.

    str() of the QByteArray Qt reads gives a bytes literal in PySide6,
    "b'...'" with its line breaks escaped, which Qt cannot parse.
    Standalone that went unseen because the application has the sheet
    too, but in a host such as Maya the editor's
    widgets have only their own, so they lost its padding and the workflow
    tools their rounded buttons.
    """
    style_file = QtCore.QFile(path)
    if not style_file.open(QtCore.QFile.ReadOnly):
        return ''
    try:
        return bytes(style_file.readAll()).decode('utf-8')
    finally:
        style_file.close()


def _new_qapp():
    app = QtWidgets.QApplication.instance()
    create_new = False
    if not app:
        app = QtWidgets.QApplication
        app.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
        create_new = True
    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
    app.setEffectEnabled(QtCore.Qt.UI_AnimateCombo, False)
    if create_new:
        app = app(sys.argv)
        # The application is nxt's own, so it can have nxt's font. Never
        # on a host's application (#284).
        app.setProperty(OWN_APP_PROPERTY, True)
    app.setStyleSheet(stylesheet())
    pixmap = QtGui.QPixmap(':icons/icons/nxt.svg')
    app.setWindowIcon(QtGui.QIcon(pixmap))
    return app


def launch_editor(paths=None, start_rpc=False):
    """Launch an instance of the editor. Will attach to existing QApp if found,
    otherwise will create and open one.
    """
    existing = QtWidgets.QApplication.instance()
    if existing:
        app = existing
    else:
        app = _new_qapp()
    from nxt_editor.dialogs import UpgradePrefsDialogue
    UpgradePrefsDialogue.confirm_upgrade_if_possible()
    instance = show_new_editor(paths, start_rpc)
    app.setActiveWindow(instance)
    if not existing:
        before = close_on_interrupt(app)
        try:
            app.exec_()
        finally:
            if before is not None:
                signal.signal(signal.SIGINT, before)
        # Delete the windows while Qt is still running. Left to Python's
        # exit, Qt's objects can go in the wrong order and crash.
        from nxt_editor.main_window import MainWindow
        for window in app.topLevelWidgets():
            if isinstance(window, MainWindow):
                QtCompat.delete(window)
    return instance


def close_on_interrupt(app):
    """Ctrl+C in the terminal closes nxt's own application as its close
    button does, asking about unsaved work first. It raised
    KeyboardInterrupt in whatever ran next, which showed as an error and
    left the editor open. Never for a host's application.

    Python runs a signal handler only between Python calls, and Qt can
    wait for events a long time with none, so a timer wakes it.

    :return: the handler there was before, to put back, or None when
        there is no handling signals here
    """
    def interrupted(signum, frame):
        QtCore.QTimer.singleShot(0, app.closeAllWindows)
    try:
        before = signal.signal(signal.SIGINT, interrupted)
    except ValueError:
        return None  # Not the main thread.
    waker = QtCore.QTimer(app)
    waker.timeout.connect(lambda: None)
    waker.start(250)
    return before


def show_new_editor(paths=None, start_rpc=False):
    path = None
    if paths and isinstance(paths, list):
        path = paths[0]
        paths.pop(0)
    elif isinstance(paths, str):
        path = paths
        paths = []
    else:
        paths = []
    # Deferred import since main window relies on us
    from nxt_editor.main_window import MainWindow
    from nxt_editor import splash
    try:
        instance = MainWindow(filepath=path, start_rpc=start_rpc)
    except BaseException:
        # Nothing will tell the start-up picture the editor is ready.
        splash.abandon()
        raise
    for other_path in paths:
        instance.load_file(other_path)
    instance.show()
    return instance

