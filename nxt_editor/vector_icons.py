"""Icons drawn at the size they are shown, so they are sharp at any size.

A toolbar's icons grow with the editor's font size, and a high DPI screen
or a host that scales its interface asks for two or three times as many
pixels again. A picture made at one size is stretched to all of those and
goes soft. An icon here is drawn again for each size it is asked for: from
an SVG in resources/icons/vector, or by a function that paints it.

Each is drawn on a grid of its own, the toolbar's 17 by 16 unless it
says otherwise; an SVG's is its viewBox. An SVG names its colors {BODY},
{BACK} and {MARK}: BODY is a node, BACK one behind it, and MARK the part
that says what the button does, which changes color under the mouse and
when the button is checked.
"""
# Builtin
import os

# External
from Qt import QtCore, QtGui, QtSvg

GREY = '#a09e9e'
DARK = '#808080'
GREEN = '#49cc54'
RED = '#c62222'
BLUE = '#39aae0'
YELLOW = '#d6b422'
SNAP_RED = '#b33e3e'
# The view toggles: a checked grid or lines toggle, and the white of the
# framing and cache buttons.
BRIGHT_BLUE = '#31c5ff'
WHITE = '#f4f4f4'
SNAP_RED_HOVER = '#ea3434'
# The small buttons in the editors' panels: grey, lighter under the mouse.
LIGHT = '#dddddd'
# Sync Selection's link, while on.
GOLD = '#eabe03'
# The grid an icon is drawn on, unless it says otherwise.
SIZE = QtCore.QSize(17, 16)
# How strongly an icon is drawn while its button can not be used.
DISABLED_OPACITY = 0.4
SVG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       'resources', 'icons', 'vector')


class VectorIconEngine(QtGui.QIconEngine):
    """Draws an icon at whatever size and screen scale it is asked for.

    :param draw: draw(painter, mode, state), painting the icon on size
    :param size: the grid it is drawn on, QtCore.QSizeF
    """

    def __init__(self, draw, size=SIZE):
        super(VectorIconEngine, self).__init__()
        self.draw = draw
        self.size = QtCore.QSizeF(size)

    def paint(self, painter, rect, mode, state):
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        # As big as fits, in the middle, the grid's shape kept.
        grid = self.size
        scale = min(rect.width() / grid.width(),
                    rect.height() / grid.height())
        painter.translate(
            rect.x() + (rect.width() - grid.width() * scale) / 2.0,
            rect.y() + (rect.height() - grid.height() * scale) / 2.0)
        painter.scale(scale, scale)
        if mode == QtGui.QIcon.Disabled:
            painter.setOpacity(painter.opacity() * DISABLED_OPACITY)
            mode = QtGui.QIcon.Normal
        painter.setPen(QtCore.Qt.NoPen)
        self.draw(painter, mode, state)
        painter.restore()

    def scaledPixmap(self, size, mode, state, scale):
        if scale > 1 and _sizes_in_device_pixels():
            size = QtCore.QSize(int(round(size.width() / scale)),
                                int(round(size.height() / scale)))
        pixmap = QtGui.QPixmap(max(1, int(round(size.width() * scale))),
                               max(1, int(round(size.height() * scale))))
        pixmap.fill(QtCore.Qt.transparent)
        pixmap.setDevicePixelRatio(scale)
        painter = QtGui.QPainter(pixmap)
        self.paint(painter, QtCore.QRect(QtCore.QPoint(), size), mode, state)
        painter.end()
        return pixmap

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def clone(self):
        return VectorIconEngine(self.draw, self.size)


class _SizeProbe(QtGui.QIconEngine):
    """Notes the size QIcon asks scaledPixmap for, see
    _sizes_in_device_pixels."""

    def __init__(self, asked):
        super(_SizeProbe, self).__init__()
        self.asked = asked

    def scaledPixmap(self, size, mode, state, scale):
        self.asked.append(size.width())
        return QtGui.QPixmap(1, 1)

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def clone(self):
        return _SizeProbe(self.asked)


_device_pixels = []


def _sizes_in_device_pixels():
    """Whether QIcon gives scaledPixmap its size in the screen's pixels,
    already times the scale, rather than in the icon's own. Qt has done
    both, by version and by platform, so it is asked, once.
    """
    if not _device_pixels:
        asked = []
        QtGui.QIcon(_SizeProbe(asked)).pixmap(QtCore.QSize(10, 10), 2.0)
        _device_pixels.append(bool(asked) and asked[-1] >= 20)
    return _device_pixels[0]


def drawn(draw, size=SIZE):
    """An icon painted by draw(painter, mode, state) on a grid of size.

    :rtype: QtGui.QIcon
    """
    return QtGui.QIcon(VectorIconEngine(draw, size))


def _colors(normal, hover=None, on=None, on_hover=None):
    """{(state, under the mouse): color}, see colored."""
    hover = hover or normal
    on = on or normal
    on_hover = on_hover or (hover if on == normal else on)
    return {(QtGui.QIcon.Off, False): normal,
            (QtGui.QIcon.Off, True): hover,
            (QtGui.QIcon.On, False): on,
            (QtGui.QIcon.On, True): on_hover}


def colored(paint, normal, hover=None, on=None, on_hover=None, size=SIZE):
    """An icon painted by paint(painter, color) on size, in the color for
    how its button is: normal, hover under the mouse, on when checked and
    on_hover when checked and under the mouse. Each falls back to the one
    before it.

    :rtype: QtGui.QIcon
    """
    colors = _colors(normal, hover, on, on_hover)

    def draw(painter, mode, state):
        paint(painter, colors[(state, mode == QtGui.QIcon.Active)])
    return drawn(draw, size)


_templates = {}
_renderers = {}


def _renderer(name, color):
    key = (name, color)
    renderer = _renderers.get(key)
    if renderer is None:
        if name not in _templates:
            with open(os.path.join(SVG_DIR, name + '.svg')) as handle:
                _templates[name] = handle.read()
        svg = (_templates[name].replace('{BODY}', GREY)
               .replace('{BACK}', DARK).replace('{MARK}', color))
        renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode('utf-8')))
        _renderers[key] = renderer
    return renderer


def grid(name):
    """The grid resources/icons/vector/<name>.svg is drawn on, its viewBox.

    :rtype: QtCore.QSizeF
    """
    return _renderer(name, GREY).viewBoxF().size()


def paint_svg(painter, name, color):
    """Paint resources/icons/vector/<name>.svg on its grid, its {MARK} in
    color."""
    size = grid(name)
    _renderer(name, color).render(painter, QtCore.QRectF(
        0, 0, size.width(), size.height()))


def svg(name, normal=GREY, hover=None, on=None, on_hover=None,
        hover_name=None, on_name=None):
    """The icon in resources/icons/vector/<name>.svg, its {MARK} in the
    color for how its button is, see colored.

    :param hover_name: another drawing for under the mouse
    :param on_name: another drawing for while checked
    :rtype: QtGui.QIcon
    """
    colors = _colors(normal, hover, on, on_hover)

    def draw(painter, mode, state):
        hovered = mode == QtGui.QIcon.Active
        shown = name
        if state == QtGui.QIcon.On and on_name:
            shown = on_name
        elif hovered and hover_name:
            shown = hover_name
        paint_svg(painter, shown, colors[(state, hovered)])
    return drawn(draw, grid(name))


def revert():
    """A cross in a circle, red under the mouse: put a value back.

    :rtype: QtGui.QIcon
    """
    return svg('delete', normal=DARK, hover=RED)


def rename():
    """A pencil, lighter under the mouse: rename what it is beside.

    :rtype: QtGui.QIcon
    """
    return svg('pencil', hover=LIGHT)


# The icons of the cut, copy, paste and delete Qt puts in a text field's own
# right click menu, by the names Qt gives those actions. The same drawings
# as the editor's own Cut, Copy and Paste.
STANDARD_MENU_ICONS = {'edit-cut': 'cut_node',
                       'edit-copy': 'copy_node',
                       'edit-paste': 'paste_node',
                       'edit-delete': 'delete'}
_STANDARD_KEYS = {'edit-cut': QtGui.QKeySequence.Cut,
                  'edit-copy': QtGui.QKeySequence.Copy,
                  'edit-paste': QtGui.QKeySequence.Paste}


def standard_action_name(action):
    """The name Qt gives one of a text field's own right click actions.

    Qt 5, as in Maya 2024 and before, leaves a line edit's unnamed, so
    those are known by the shortcut Qt writes after their text, or, for
    Delete, which has none, by the word.

    :rtype: str
    """
    name = action.objectName()
    if name:
        return name
    text = action.text()
    shortcut = text.partition('\t')[2]
    for name, key in _STANDARD_KEYS.items():
        native = QtGui.QKeySequence(key).toString(
            QtGui.QKeySequence.NativeText)
        if shortcut and shortcut == native:
            return name
    if text == QtCore.QCoreApplication.translate('QLineEdit', 'Delete'):
        return 'edit-delete'
    return ''


def dress_standard_menu(menu):
    """Give a text field's own right click menu, from
    createStandardContextMenu, the icons the editor's menus have.

    :return: the menu
    """
    for action in menu.actions():
        name = STANDARD_MENU_ICONS.get(standard_action_name(action))
        if name and action.icon().isNull():
            action.setIcon(svg(name))
    return menu
