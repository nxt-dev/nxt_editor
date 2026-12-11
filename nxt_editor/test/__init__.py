"""Helpers the editor's tests share."""
# Builtin
import contextlib
from unittest import mock

# External
from Qt import QtCore, QtWidgets


def to_screen(widget, point):
    """Where point in widget is on the screen, as a QPointF, for the
    events tests make. Qt 5, as in Maya 2024 and before, maps only a
    QPoint.

    :param point: QPoint or QPointF
    :rtype: QtCore.QPointF
    """
    return QtCore.QPointF(widget.mapToGlobal(
        QtCore.QPointF(point).toPoint()))


def wait(ms):
    """Let events run for ms milliseconds, as QTest.qWait does, which
    PySide2 does not have."""
    timer = QtCore.QElapsedTimer()
    timer.start()
    app = QtWidgets.QApplication.instance()
    while timer.elapsed() < ms:
        app.processEvents(QtCore.QEventLoop.AllEvents, 10)


@contextlib.contextmanager
def menus_shown():
    """Keep the menus made while in it from opening, and list them in the
    order they would have opened.

    Patching QMenu.exec_ itself is not enough: under PySide2 a menu finds
    its own exec_ and opens, and the test waits on it for good. A menu of a
    class of our own finds ours.
    """
    shown = []

    class Menu(QtWidgets.QMenu):

        def exec_(self, *args, **kwargs):
            shown.append(self)

        exec = exec_

    with mock.patch.object(QtWidgets, 'QMenu', Menu):
        yield shown
