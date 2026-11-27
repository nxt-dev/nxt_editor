"""Icons for running a graph, drawn rather than shipped as images.

Execute Graph's is a play triangle, green all the time, and Stop's a red
square; each is brighter under the mouse. They keep their color in every
look and while they can not be used, only fainter, where Qt would draw a
disabled icon grey.

The buttons that run part of the graph have a smaller play with what they
run beside it: one node for the selected nodes, a parent and its children
for a hierarchy, and a node with an arrow down for running on from it.
Grey, with the triangle going green under the mouse.

Ignore Breakpoints' button is drawn here too, a hollow breakpoint with a
line through it.
"""
# Builtin
from functools import partial

# External
from Qt import QtCore, QtGui

GREY = '#a09e9e'
GREEN = '#49cc54'
STOP_RED = '#c62222'
STOP_RED_HOVER = '#ea3434'
# Stop's reds, turned to green.
PLAY_GREEN = '#22c730'
PLAY_GREEN_HOVER = '#34eb43'
NODE = '#c8c6c6'
# The breakpoint buttons' red, and the blue they go under the mouse.
BREAK_RED = '#ec1c24'
BLUE = '#39aae0'
# The size the toolbar's other icons are drawn at, and how many times over
# to draw them, so they are sharp on a high DPI screen too.
SIZE = QtCore.QSize(17, 16)
SCALE = 4
# How strongly an icon that keeps its color is drawn while disabled.
DISABLED_OPACITY = 0.4
# The play triangle: the whole icon for Execute Graph, and the left half
# for a button with what it runs beside it.
PLAY = ((2.5, 0.5), (16.5, 8.0), (2.5, 15.5))
SMALL_PLAY = ((0.5, 2.5), (7.5, 8.0), (0.5, 13.5))


def _play(painter, color, points=SMALL_PLAY):
    painter.setBrush(QtGui.QColor(color))
    painter.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x, y)
                                         for x, y in points]))


def _stop(painter, color):
    painter.setBrush(QtGui.QColor(color))
    painter.drawRect(QtCore.QRectF(1.0, 0.0, 16.0, 16.0))


def _node(painter, x, y, w=7.0, h=3.4):
    painter.setBrush(QtGui.QColor(NODE))
    painter.drawRoundedRect(QtCore.QRectF(x, y, w, h), 1.0, 1.0)


def _selected(painter):
    _node(painter, 9.0, 6.0, 7.5, 4.0)


def _hierarchy(painter):
    _node(painter, 9.0, 2.0, 7.5, 3.2)
    _node(painter, 11.0, 6.6, 5.5, 3.0)
    _node(painter, 11.0, 10.8, 5.5, 3.0)
    # The line down from the parent to its children.
    painter.setPen(QtGui.QPen(QtGui.QColor(NODE), 0.8))
    painter.drawLine(QtCore.QPointF(9.8, 5.2), QtCore.QPointF(9.8, 12.3))
    painter.drawLine(QtCore.QPointF(9.8, 8.1), QtCore.QPointF(11.0, 8.1))
    painter.drawLine(QtCore.QPointF(9.8, 12.3), QtCore.QPointF(11.0, 12.3))
    painter.setPen(QtCore.Qt.NoPen)


def _from(painter):
    _node(painter, 9.0, 1.5, 7.5, 3.6)
    # An arrow down, from the node on through what follows it.
    painter.setPen(QtGui.QPen(QtGui.QColor(NODE), 1.4))
    painter.drawLine(QtCore.QPointF(12.75, 5.8), QtCore.QPointF(12.75, 11.0))
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(QtGui.QColor(NODE))
    painter.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(9.8, 10.2),
                                         QtCore.QPointF(15.7, 10.2),
                                         QtCore.QPointF(12.75, 14.5)]))


def _play_beside(draw, painter, color):
    """The small play in color, and draw's picture of what it runs."""
    _play(painter, color)
    draw(painter)


def _ignore_breaks(painter, line_color):
    # The red square of a breakpoint, hollow as the graph draws it when
    # breakpoints are ignored, with a line through it.
    painter.setPen(QtGui.QPen(QtGui.QColor(BREAK_RED), 2.0))
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.drawRect(QtCore.QRectF(3.5, 3.0, 10.0, 10.0))
    painter.setPen(QtGui.QPen(QtGui.QColor(line_color), 1.6))
    painter.drawLine(QtCore.QPointF(1.5, 14.5), QtCore.QPointF(15.5, 1.5))


def _pixmap(paint, color, opacity=1.0):
    """An icon's picture: paint(painter, color) on SIZE, drawn SCALE times
    over."""
    pixmap = QtGui.QPixmap(SIZE * SCALE)
    pixmap.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.scale(SCALE, SCALE)
    painter.setOpacity(opacity)
    painter.setPen(QtCore.Qt.NoPen)
    paint(painter, color)
    painter.end()
    return pixmap


def _icon(paint, color, hover_color, keep_color=False,
          states=(QtGui.QIcon.Off,)):
    """An icon painted in color, and in hover_color under the mouse.

    :param keep_color: disabled, draw it in color, fainter, rather than
        leave Qt to draw it grey
    :param states: the check states it is the same in
    """
    icon = QtGui.QIcon()
    modes = [(QtGui.QIcon.Normal, _pixmap(paint, color)),
             (QtGui.QIcon.Active, _pixmap(paint, hover_color))]
    if keep_color:
        modes.append((QtGui.QIcon.Disabled,
                      _pixmap(paint, color, DISABLED_OPACITY)))
    for state in states:
        for mode, pixmap in modes:
            icon.addPixmap(pixmap, mode, state)
    return icon


def execute_graph():
    """Play, green as Stop is red.

    :rtype: QtGui.QIcon
    """
    return _icon(partial(_play, points=PLAY), PLAY_GREEN, PLAY_GREEN_HOVER,
                 keep_color=True)


def stop():
    """A red square.

    :rtype: QtGui.QIcon
    """
    return _icon(_stop, STOP_RED, STOP_RED_HOVER, keep_color=True)


def execute_selected():
    """Play, and one node.

    :rtype: QtGui.QIcon
    """
    return _icon(partial(_play_beside, _selected), GREY, GREEN)


def execute_hierarchy():
    """Play, and a parent with its children.

    :rtype: QtGui.QIcon
    """
    return _icon(partial(_play_beside, _hierarchy), GREY, GREEN)


def execute_from():
    """Play, and a node with an arrow on down from it.

    :rtype: QtGui.QIcon
    """
    return _icon(partial(_play_beside, _from), GREY, GREEN)


def ignore_breakpoints():
    """A hollow breakpoint with a line through it, grey and blue under the
    mouse as the other breakpoint buttons are.

    :rtype: QtGui.QIcon
    """
    return _icon(_ignore_breaks, GREY, BLUE,
                 states=(QtGui.QIcon.Off, QtGui.QIcon.On))
