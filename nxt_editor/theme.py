"""The editor's look: its colors, fonts and stylesheet, in one place.

The editor has to look the same standalone and in every host. A host
brings its own style, palette, application stylesheet, fonts and screen
scaling, so nothing here leans on them:

- Colors are ours, and every stylesheet the editor sets is built from
  them. The stylesheet goes on the editor's own windows, never on a
  host's application.
- Fonts are the Roboto faces shipped in resources, registered when the
  first one is asked for, and sized in pixels. A point size turns into a
  different number of pixels on macOS than on Windows, and in a host
  that changes its scaling, where pixels do not.
"""
# Builtin
import math
import os
import re

# External
from Qt import QtCore, QtGui, QtWidgets

# Internal
from nxt_editor.constants import FONTS, points_to_px  # noqa: F401
from nxt_editor.integration import hosts

# -- surfaces, darkest first -----------------------------------------------
GRAPH = '#1d1d1d'        # behind the nodes
BASE = '#242424'         # panels and windows
RAISED = '#2c2c2c'       # title bars, inputs, buttons
INPUT = '#1d1d1d'        # inside a text field, list of choices or editor
# The ground of the Property Editor's fields and attributes, whose text is
# in the layers' colors, and of the Code Editor's code: the panels' own,
# except where a host's panels are a light grey, as Maya's are, and colors
# and code would not read as well on it. There it is the host's darker
# field color, as in the classic look.
SUNKEN = '#242424'
BUTTON = '#2c2c2c'       # a push button
MENU = '#2c2c2c'         # menus, tooltips and the list a choice opens
HOVER = '#353535'        # anything under the mouse
PRESSED = '#3e3e3e'
BORDER = '#333333'
BORDER_STRONG = '#474747'

# -- text --------------------------------------------------------------------
TEXT = '#e6e6e6'
TEXT_DIM = '#a6a6a6'
TEXT_FAINT = '#6e6e6e'

# -- accent, for focus, selection and anything active. Greys, not a hue, so
# the only color on screen is the layers' own -------------------------------
ACCENT = '#909090'
ACCENT_STRONG = '#525252'
ACCENT_DIM = '#3c3c3c'
LINK = '#6fb3ff'          # links in text
ERROR = '#e07070'         # text saying something went wrong

# -- the graph ---------------------------------------------------------------
NODE_BODY = '#2a2a2a'        # a node's attribute rows
NODE_TEXT = '#f2f2f2'
DARK_TEXT = '#141414'          # text on a bright layer color
BRIGHT = 0.3                 # the luminance past which text goes dark
SELECTED = '#ffb547'         # the outline of a selected node
META_MODE = '#c77dff'        # the outline and pill of Meta Data mode
HOVERED = '#ffffff'
GRID_MINOR = (255, 255, 255, 9)
GRID_MAJOR = (255, 255, 255, 20)

RADIUS = 6               # panels, buttons and inputs
NODE_RADIUS = 6

# -- type sizes, in pixels -----------------------------------------------------
TEXT_PX = 13
SMALL_PX = 11
NODE_TITLE_PX = 16
NODE_ATTR_PX = 13

# Every face that ships, so a weight or slant is the real one wherever the
# editor runs instead of whatever the host would make up.
FACES = ('Regular', 'Italic', 'Medium', 'MediumItalic', 'Bold',
         'BoldItalic', 'Light', 'LightItalic')

_registered = []


def register_fonts():
    """Add the shipped Roboto faces to Qt's font database, once."""
    if _registered:
        return
    FONTS.initialize()
    if not FONTS._initialized:
        # No application yet, so there is nothing to add them to.
        return
    for family in ('Roboto', 'RobotoMono', 'Inter'):
        for face in FACES:
            path = ':/fonts/fonts/{0}/{0}-{1}.ttf'.format(family, face)
            QtGui.QFontDatabase.addApplicationFont(path)
    _registered.append(True)


def font(px=TEXT_PX, weight=None, italic=False, mono=False):
    """One of the editor's fonts, sized in pixels.

    :param px: height in pixels
    :param weight: a QFont.Weight, regular when None
    :param italic: slanted
    :param mono: the code font rather than the interface one
    :rtype: QtGui.QFont
    """
    register_fonts()
    app = QtWidgets.QApplication.instance()
    if LOOK == LOOK_HOST and HOST_DRAWS and app is not None and not mono:
        # The host's font, and at the host's size where the editor would
        # use its own standard size: the host's style measures titles and
        # tabs with it, and text of another size no longer fits them.
        result = QtGui.QFont(app.font())
        if int(px) != TEXT_PX:
            result.setPixelSize(int(px))
        if weight is not None:
            result.setWeight(weight)
        result.setItalic(italic)
        return result
    result = QtGui.QFont(FONTS.MONOSPACE if mono else font_family())
    result.setPixelSize(int(px))
    if weight is not None:
        result.setWeight(weight)
    result.setItalic(italic)
    # Hinting changes glyph widths with the platform, which moves where
    # a title gets cut off. Leaving it to the outlines keeps text the same
    # width everywhere.
    result.setHintingPreference(QtGui.QFont.PreferNoHinting)
    return result


def color(value, alpha=None):
    """A QColor from one of the colors here.

    :param value: a hex string, or an (r, g, b, a) tuple
    :param alpha: 0 to 1, replacing the color's own
    :rtype: QtGui.QColor
    """
    if isinstance(value, tuple):
        result = QtGui.QColor(*value)
    else:
        result = QtGui.QColor(value)
    if alpha is not None:
        result.setAlphaF(alpha)
    return result


def luminance(value):
    """How bright a color looks, 0 for black to 1 for white (WCAG)."""
    value = QtGui.QColor(value)

    def channel(c):
        c /= 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return (0.2126 * channel(value.red()) +
            0.7152 * channel(value.green()) +
            0.0722 * channel(value.blue()))


def contrast(a, b):
    """The contrast ratio between two colors, 1 to 21 (WCAG)."""
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


# The layer palette's hues are spread evenly in OKLCH, a color space where
# equal steps look equal, at one lightness and chroma, before each is made
# dark enough for white text, see colors.LAYER_COLORS.
PALETTE_LIGHTNESS = 0.65
PALETTE_CHROMA = 0.15


def _linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gamma(c):
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def to_oklch(value):
    """A color's OKLCH: lightness 0 to 1, chroma, and hue in degrees.

    :rtype: (float, float, float)
    """
    value = QtGui.QColor(value)
    r, g, b = (_linear(c) for c in (value.redF(), value.greenF(),
                                    value.blueF()))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3.0)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3.0)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3.0)
    lightness = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    chroma = math.hypot(a, b_)
    hue = math.degrees(math.atan2(b_, a)) % 360.0
    return lightness, chroma, hue


def _oklch_rgb(lightness, chroma, hue):
    """Linear-free sRGB channels for an OKLCH color, unclipped."""
    a = chroma * math.cos(math.radians(hue))
    b = chroma * math.sin(math.radians(hue))
    l_ = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    r = 4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_
    g = -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_
    b2 = -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_
    return r, g, b2


def from_oklch(lightness, chroma, hue):
    """The sRGB color for an OKLCH one. A chroma the screen can not show at
    that lightness and hue is brought down until it can.

    :rtype: QtGui.QColor
    """
    def fits(c):
        return all(-1e-6 <= v <= 1 + 1e-6 for v in _oklch_rgb(lightness, c,
                                                              hue))
    if not fits(chroma):
        low, high = 0.0, chroma
        for _ in range(24):
            middle = (low + high) / 2.0
            if fits(middle):
                low = middle
            else:
                high = middle
        chroma = low
    channels = [_gamma(min(max(v, 0.0), 1.0))
                for v in _oklch_rgb(lightness, chroma, hue)]
    return QtGui.QColor.fromRgbF(*channels)


# The least contrast a layer's color keeps with the white text on it.
# WCAG's for regular sized text, so the Outliner's names read too.
WHITE_TEXT_CONTRAST = 4.5


def white_text_safe(value):
    """value, as dark as it has to be for white text to read on it.

    A color white text already reads on is kept. A brighter one keeps its
    hue and saturation and is darkened only as far as it takes, so a
    yellow becomes a deep gold rather than a brown.

    :param value: a color, or anything QColor takes
    :rtype: QtGui.QColor
    """
    value = QtGui.QColor(value)
    if contrast(value, NODE_TEXT) >= WHITE_TEXT_CONTRAST:
        return value
    hue, saturation, lightness, alpha = value.getHslF()
    hue = max(hue, 0.0)  # greys have no hue
    low, high = 0.0, lightness
    for _ in range(20):
        middle = (low + high) / 2.0
        test = QtGui.QColor.fromHslF(hue, saturation, middle, alpha)
        if contrast(test, NODE_TEXT) >= WHITE_TEXT_CONTRAST:
            low = middle
        else:
            high = middle
    return QtGui.QColor.fromHslF(hue, saturation, low, alpha)


def readable_text(background):
    """Light or dark text, whichever reads better on a background.

    Layer colors run from deep reds to bright yellows, and white text
    on the bright ones is hard to read. Strict contrast ratios would turn
    mid tones such as orange or teal dark too, where light text still
    reads well and matches the rest, so text only goes dark once a color
    is clearly bright.

    :rtype: QtGui.QColor
    """
    if luminance(background) > BRIGHT:
        return color(DARK_TEXT)
    return color(NODE_TEXT)


# Diagonal stripes across an instanced node, or a layer with unsaved
# changes, so it can be told from one that is not at a glance. A shade of
# the color under them, stepped away from the text on it: darker under
# light text, lighter under dark text. The text then reads on a stripe at
# least as well as on the color itself, and never matches one.
STRIPE_WIDTH = 3.0
STRIPE_GAP = 6.0
STRIPE_STEP = 0.3


def stripe_color(base, text=NODE_TEXT):
    """The stripes' color on base, for text of the given color.

    :rtype: QtGui.QColor
    """
    base = QtGui.QColor(base)
    away = '#000000' if luminance(text) >= luminance(base) else '#ffffff'
    stripe = mix(base, away, STRIPE_STEP)
    stripe.setAlpha(base.alpha())
    return stripe


def paint_stripes(painter, rect, base, text=NODE_TEXT, width=STRIPE_WIDTH,
                  gap=STRIPE_GAP):
    """Diagonal stripes of stripe_color across rect.

    :param painter: QPainter, clipped as wanted by the caller
    :param rect: QRectF to stripe
    :param base: the color under them
    :param text: the color of the text drawn over them
    :param width: how thick each stripe is
    :param gap: the space between them
    """
    rect = QtCore.QRectF(rect)
    stripe = stripe_color(base, text)
    painter.save()
    painter.setClipRect(rect, QtCore.Qt.IntersectClip)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(stripe, width)
    pen.setCapStyle(QtCore.Qt.FlatCap)
    painter.setPen(pen)
    step = width + gap
    height = rect.height()
    x = rect.left() - height
    lines = []
    while x < rect.right() + step:
        lines += [QtCore.QLineF(x, rect.bottom(), x + height, rect.top())]
        x += step
    # In one call: a graph full of instances has thousands of these.
    painter.drawLines(lines)
    painter.restore()


# A tag: a word in a small rounded box beside a name, such as Global or
# Default. Lit, it is filled; unlit, only outlined, for one that could be
# but is not, such as a modifier key not held.
TAG_PAD = 6
TAG_HEIGHT = 18
TAG_RADIUS = 4


def tag_width(text, font, pad=TAG_PAD):
    return QtGui.QFontMetrics(font).horizontalAdvance(text) + pad * 2


def paint_tag(painter, rect, text, font, lit=True, radius=TAG_RADIUS):
    """A tag, with text centered in rect.

    :param rect: QRectF, as wide as tag_width gives
    """
    rect = QtCore.QRectF(rect)
    painter.save()
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    if lit:
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(color(ACCENT_DIM))
    else:
        painter.setPen(QtGui.QPen(color(BORDER_STRONG), 1))
        painter.setBrush(QtCore.Qt.NoBrush)
        rect = rect.adjusted(0.5, 0.5, -0.5, -0.5)
    painter.drawRoundedRect(rect, radius, radius)
    painter.setFont(font)
    painter.setPen(color(TEXT if lit else TEXT_FAINT))
    painter.drawText(rect, QtCore.Qt.AlignCenter, text)
    painter.restore()


def mix(a, b, amount):
    """a, moved towards b by amount (0 to 1).

    :rtype: QtGui.QColor
    """
    a, b = QtGui.QColor(a), QtGui.QColor(b)
    keep = 1.0 - amount
    return QtGui.QColor(int(a.red() * keep + b.red() * amount),
                        int(a.green() * keep + b.green() * amount),
                        int(a.blue() * keep + b.blue() * amount),
                        int(a.alpha() * keep + b.alpha() * amount))


# A color reading on the panel at least this well is bright: there is room
# to fade it, and little to lighten it.
BRIGHT_ON_PANEL = 4.0
STAND_OUT_STEP = 0.4


def color_text(value, stands_out):
    """A layer's color as text on the panel, for a row that stands out or
    one that does not, told apart whatever the color.

    One of the two is the color as it is. A dark color is lightened where
    the text stands out, as fading it could not be read, and a bright one is
    faded where it does not, as it can hardly be lighter.

    :rtype: QtGui.QColor
    """
    bright = contrast(value, BASE) >= BRIGHT_ON_PANEL
    if stands_out and not bright:
        return mix(value, '#ffffff', STAND_OUT_STEP)
    if bright and not stands_out:
        return mix(value, BASE, STAND_OUT_STEP)
    return QtGui.QColor(value)


# The colors the original dark stylesheet, and the styles written
# against it, were built from, and which of the theme's colors each one is
# now. The old sheet used one grey for both raised backgrounds and borders,
# so what a color becomes depends on what it is coloring.
LEGACY = {
    # old color: (as a background, as a border, as text)
    '#1e1e1e': ('GRAPH', 'BORDER', 'TEXT'),
    '#232323': ('BASE', 'GRAPH', 'BASE'),
    '#232629': ('BASE', 'GRAPH', 'BASE'),
    '#262626': ('RAISED', 'BORDER', 'TEXT'),
    '#2b2b2b': ('RAISED', 'BORDER', 'TEXT'),
    '#303030': ('RAISED', 'BORDER', 'TEXT'),
    '#31363b': ('RAISED', 'BORDER', 'TEXT'),
    '#323232': ('RAISED', 'BORDER', 'TEXT'),
    '#333333': ('RAISED', 'BORDER', 'TEXT'),
    '#3a3a3a': ('HOVER', 'BORDER', 'TEXT'),
    '#3e3e3e': ('RAISED', 'BORDER', 'TEXT'),
    '#4c4c4c': ('HOVER', 'BORDER_STRONG', 'TEXT_FAINT'),
    '#4d545b': ('HOVER', 'BORDER_STRONG', 'TEXT_FAINT'),
    '#5a5a5a': ('PRESSED', 'BORDER_STRONG', 'TEXT_FAINT'),
    '#5c5c5c': ('PRESSED', 'BORDER_STRONG', 'TEXT_FAINT'),
    '#606060': ('PRESSED', 'BORDER_STRONG', 'TEXT_FAINT'),
    '#787878': ('PRESSED', 'TEXT_FAINT', 'TEXT_FAINT'),
    '#9a9a9a': ('TEXT_DIM', 'TEXT_DIM', 'TEXT_DIM'),
    '#a9a9a9': ('TEXT_DIM', 'TEXT_DIM', 'TEXT_DIM'),
    '#aaaaaa': ('TEXT_DIM', 'TEXT_DIM', 'TEXT_DIM'),
    '#d4d4d4': ('TEXT', 'TEXT', 'TEXT'),
    '#e0e0e0': ('TEXT', 'TEXT', 'TEXT'),
    '#eff0f1': ('TEXT', 'TEXT', 'TEXT'),
    '#f0f0f0': ('TEXT', 'TEXT', 'TEXT'),
    '#148cd2': ('ACCENT', 'ACCENT', 'ACCENT'),
    '#179ae0': ('ACCENT', 'ACCENT', 'ACCENT'),
    '#1464a0': ('ACCENT_STRONG', 'ACCENT_STRONG', 'ACCENT'),
    '#3375a3': ('ACCENT_STRONG', 'ACCENT_STRONG', 'ACCENT'),
    '#14506e': ('ACCENT_DIM', 'ACCENT_DIM', 'ACCENT'),
    '#18465d': ('ACCENT_DIM', 'ACCENT_DIM', 'ACCENT'),
}
_HEX = re.compile(r'#[0-9a-fA-F]{6}(?![0-9a-fA-F])')
_PROPERTY = re.compile(r'([a-zA-Z-]+)\s*:[^;:{}]*$')


def legacy_token(hex_color, before=''):
    """The theme color's name for one of the old colors, or None.

    :param hex_color: the old color, such as '#3E3E3E'
    :param before: the stylesheet text leading up to it, which says
        whether it is a background, a border or text
    """
    choices = LEGACY.get(hex_color.lower())
    if not choices:
        return None
    match = _PROPERTY.search(before)
    name = match.group(1).lower() if match else ''
    if 'border' in name or name == 'outline' or name == 'gridline-color':
        return choices[1]
    if name == 'color' or name.endswith('-color') and 'background' not in name:
        return choices[2]
    return choices[0]


def restyle(sheet):
    """A stylesheet written for the old colors, in the theme's."""
    if LOOK == LOOK_CLASSIC:
        # The classic look is those colors.
        return sheet

    def swap(match):
        # Only the declaration the color is in says what it colors: the
        # text since the last ;, { or }. The whole sheet before it made
        # this take seconds.
        start = match.start()
        begin = max(sheet.rfind(mark, 0, start) for mark in ';{}') + 1
        token = legacy_token(match.group(0), sheet[begin:start])
        return globals()[token] if token else match.group(0)
    return _HEX.sub(swap, sheet)


def tokens():
    """The names a stylesheet can use as {NAME}, and their values."""
    # A copy: the module's names can change while this reads them, which
    # stops the read with "dictionary changed size during iteration".
    return {name: value for name, value in list(globals().items())
            if name.isupper() and isinstance(value, (str, int))}


def fill(sheet):
    """A stylesheet with each {NAME} replaced by that value from here.

    Braces are a stylesheet's own syntax too, so only a name made of
    capitals and underscores, alone in its braces, is replaced. Some
    names are whole sheets, see _sheet_names.
    """
    values = tokens()
    register_fonts()
    values['FONT_FAMILY'] = font_family()
    for name, make in _sheet_names().items():
        if '{%s}' % name in sheet:
            values[name] = make()
    return re.sub(r'\{([A-Z_]+)\}',
                  lambda m: str(values.get(m.group(1), m.group(0))), sheet)


# Images a stylesheet names, as (shape, width, height, color, line width),
# the color a function, so it is the look's at the time.
# A splitter's grip: three dots in the middle of its handle, upright for a
# handle between side by side panels, lying down for stacked ones. As
# narrow as the handle: Qt fits an image to the handle, and a square one
# would shrink to specks.
# Read only code's stripes: thin lines a step from the panel toward the
# text, far enough apart to read the code through.
_SHEET_IMAGES = {
    'GRIP_V_IMAGE': ('<circle cx="4" cy="6" r="0.6"/>'
                     '<circle cx="4" cy="12" r="0.6"/>'
                     '<circle cx="4" cy="18" r="0.6"/>', 8, 24,
                     lambda: TEXT_FAINT, 2.5),
    'GRIP_H_IMAGE': ('<circle cx="6" cy="4" r="0.6"/>'
                     '<circle cx="12" cy="4" r="0.6"/>'
                     '<circle cx="18" cy="4" r="0.6"/>', 24, 8,
                     lambda: TEXT_FAINT, 2.5),
    'STRIPES_IMAGE': ('<path d="M0 16L16 0M-1 1L1 -1M15 17L17 15"/>',
                      16, 16, lambda: mix(SUNKEN, TEXT, 0.09).name(), 1),
}
# A scroll bar's arrows, see SCROLLBAR_SHEET: dim, and in the text's color
# under the mouse.
_ARROWS = {'UP': 'M3 7.5L6 4.5L9 7.5', 'DOWN': 'M3 4.5L6 7.5L9 4.5',
           'LEFT': 'M7.5 3L4.5 6L7.5 9', 'RIGHT': 'M4.5 3L7.5 6L4.5 9'}
for _direction, _shape in _ARROWS.items():
    _SHEET_IMAGES['ARROW_{}_IMAGE'.format(_direction)] = (
        '<path d="{}"/>'.format(_shape), 12, 12, lambda: TEXT_FAINT, 1.6)
    _SHEET_IMAGES['ARROW_{}_HOVER_IMAGE'.format(_direction)] = (
        '<path d="{}"/>'.format(_shape), 12, 12, lambda: TEXT, 1.6)

# Every scroll bar in the editor, in every look, the host's too: a rounded
# track in the raised color with a rounded handle, and an arrow at each
# end, in a space of its own so it never sits on the handle. Under the
# mouse only colors change, so nothing moves or shrinks.
SCROLLBAR_SHEET = '''
QScrollBar:vertical {
    background: {RAISED};
    width: 14px;
    margin: 14px 2px 14px 2px;
    border: none;
    border-radius: 5px;
}
QScrollBar:horizontal {
    background: {RAISED};
    height: 14px;
    margin: 2px 14px 2px 14px;
    border: none;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: {PRESSED};
    min-height: 24px;
    margin: 0px;
    border: none;
    border-radius: 5px;
}
QScrollBar::handle:horizontal {
    background: {PRESSED};
    min-width: 24px;
    margin: 0px;
    border: none;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover,
QScrollBar::handle:horizontal:hover,
QScrollBar::handle:vertical:pressed,
QScrollBar::handle:horizontal:pressed {
    background: {ACCENT};
    margin: 0px;
    border: none;
}
QScrollBar::sub-line:vertical,
QScrollBar::sub-line:vertical:hover,
QScrollBar::sub-line:vertical:pressed {
    subcontrol-origin: margin;
    subcontrol-position: top;
    width: 12px;
    height: 12px;
    margin: 0px;
    border: none;
    background: none;
}
QScrollBar::add-line:vertical,
QScrollBar::add-line:vertical:hover,
QScrollBar::add-line:vertical:pressed {
    subcontrol-origin: margin;
    subcontrol-position: bottom;
    width: 12px;
    height: 12px;
    margin: 0px;
    border: none;
    background: none;
}
QScrollBar::sub-line:horizontal,
QScrollBar::sub-line:horizontal:hover,
QScrollBar::sub-line:horizontal:pressed {
    subcontrol-origin: margin;
    subcontrol-position: left;
    width: 12px;
    height: 12px;
    margin: 0px;
    border: none;
    background: none;
}
QScrollBar::add-line:horizontal,
QScrollBar::add-line:horizontal:hover,
QScrollBar::add-line:horizontal:pressed {
    subcontrol-origin: margin;
    subcontrol-position: right;
    width: 12px;
    height: 12px;
    margin: 0px;
    border: none;
    background: none;
}
QScrollBar::sub-line:vertical { image: url({ARROW_UP_IMAGE}); }
QScrollBar::sub-line:vertical:hover { image: url({ARROW_UP_HOVER_IMAGE}); }
QScrollBar::add-line:vertical { image: url({ARROW_DOWN_IMAGE}); }
QScrollBar::add-line:vertical:hover { image: url({ARROW_DOWN_HOVER_IMAGE}); }
QScrollBar::sub-line:horizontal { image: url({ARROW_LEFT_IMAGE}); }
QScrollBar::sub-line:horizontal:hover { image: url({ARROW_LEFT_HOVER_IMAGE}); }
QScrollBar::add-line:horizontal { image: url({ARROW_RIGHT_IMAGE}); }
QScrollBar::add-line:horizontal:hover {
    image: url({ARROW_RIGHT_HOVER_IMAGE});
}
QScrollBar::up-arrow, QScrollBar::down-arrow,
QScrollBar::left-arrow, QScrollBar::right-arrow {
    background: none;
    border: none;
    image: none;
}
QScrollBar::add-page, QScrollBar::sub-page {
    background: none;
}
'''


def sheet_image(name):
    """The path of an image from _SHEET_IMAGES in the look's colors, for a
    stylesheet's url(). A stylesheet takes an image only as a file, so
    each is written once per color and shape to a folder of its own in
    the temp folder.

    :rtype: str, with forward slashes, or '' when it cannot be written
    """
    import tempfile
    import zlib
    shape, width, height, color_of, line = _SHEET_IMAGES[name]
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
           'width="{w}" height="{h}" fill="none" stroke="{c}" '
           'stroke-width="{l}" stroke-linecap="round">{s}</svg>').format(
        w=width, h=height, c=color_of(), l=line, s=shape)
    folder = os.path.join(tempfile.gettempdir(), 'nxt_editor', 'qss')
    path = os.path.join(folder, '{}_{:08x}.svg'.format(
        name.lower(), zlib.crc32(svg.encode('utf-8'))))
    if not os.path.isfile(path):
        try:
            if not os.path.isdir(folder):
                os.makedirs(folder)
            with open(path, 'w') as handle:
                handle.write(svg)
        except (IOError, OSError):
            return ''
    return path.replace(os.sep, '/')


def _sheet_names():
    """Names made only for a sheet that uses them: EDITOR_SHEET, the
    editor's own, MODERN_SHAPES, the modern sheet for a workflow's buttons
    and boxes where a host draws the rest of the editor, and nothing under
    any other look, and the images in _SHEET_IMAGES.

    :rtype: dict of name: function of no arguments making the sheet
    """
    import nxt_editor

    def modern_shapes():
        if LOOK == LOOK_HOST and HOST_DRAWS:
            return nxt_editor.modern_shapes()
        return ''
    names = {'EDITOR_SHEET': nxt_editor.stylesheet,
             'MODERN_SHAPES': modern_shapes}
    for image in _SHEET_IMAGES:
        names[image] = lambda image=image: sheet_image(image)
    return names


# The template a widget's stylesheet was filled from, kept on the widget.
STYLE_PROPERTY = 'nxtStyle'


def style(widget, template):
    """Give a widget a stylesheet written with the look's names, such as
    {BASE} and {TEXT}, and keep it on the widget to fill again when the
    look changes, see redress. {EDITOR_SHEET} is the editor's whole sheet.

    Every stylesheet in the look's colors is set this way. One set any
    other way keeps the colors it was set in.

    :param widget: QtWidgets.QWidget
    :param template: the stylesheet, with names where the look's values go
    """
    widget.setProperty(STYLE_PROPERTY, template)
    widget.setStyleSheet(fill(template))


class _LookSignals(QtCore.QObject):
    #: The look changed and the stylesheets set with style() are filled
    #: again. What keeps anything else of the look takes it again.
    changed = QtCore.Signal()


signals = _LookSignals()


def redress(old_family=None):
    """Dress every widget there is in the look in place now: each
    stylesheet set with style() is filled again, the interface font
    follows the look's, and signals.changed goes out for the rest.

    :param old_family: the interface family before the change, which a
        widget given its own font changes from to the look's
    """
    app = QtWidgets.QApplication.instance()
    if app is None:
        return
    family = font_family()
    # Every widget there is, a host's too, so QWidget's own methods are
    # called: a host's widget can have put something else under the same
    # name, such as a font attribute where font() was.
    qwidget = QtWidgets.QWidget
    for widget in app.allWidgets():
        template = qwidget.property(widget, STYLE_PROPERTY)
        if template:
            qwidget.setStyleSheet(widget, fill(template))
        if not (old_family and old_family != family and
                qwidget.testAttribute(widget, QtCore.Qt.WA_SetFont)):
            continue
        font = qwidget.font(widget)
        if font.family() == old_family:
            changed = QtGui.QFont(font)
            changed.setFamily(family)
            qwidget.setFont(widget, changed)
    signals.changed.emit()
    # Asked again: what took the look again can have made new widgets.
    for widget in app.allWidgets():
        # QWidget's own: item views name another update, of one index.
        QtWidgets.QWidget.update(widget)


# Looks ----------------------------------------------------------------------
# Everything above is the modern look. A look is a set of values for the
# names above, put in place as this module loads and again when it is
# changed (take_stored_look), which dresses the open editor in it.
LOOK_MODERN = 'modern'    # nxt's own look, the same in every host
LOOK_CLASSIC = 'classic'  # nxt as it looked before the modern look
LOOK_HOST = 'host'        # the colors, font and widgets of the host
LOOK_NAMES = ((LOOK_MODERN, 'Modern'), (LOOK_CLASSIC, 'Classic'),
              (LOOK_HOST, 'Host application'))
LOOK_PREF = 'look'
LOOK_ENV_VAR = 'NXT_EDITOR_LOOK'
STYLESHEET_PREF = 'look_stylesheet'
STYLESHEET_ENV_VAR = 'NXT_EDITOR_STYLESHEET'
LOOK = LOOK_MODERN
# Whether node titles and attributes are in the code font, 0 or 1.
NODE_MONO = 0
# Under the host look: which host, and whether it draws the editor's
# widgets itself (a Qt host, such as Maya) or the editor draws them in
# the host's colors (Blender and Unreal, which are not Qt applications).
HOST = ''
HOST_DRAWS = 0
# The family the interface is written in under the host look, when it is
# not the host application's own.
HOST_FAMILY = ''

MAYA, BLENDER, UNREAL = hosts.Maya.key, hosts.Blender.key, hosts.Unreal.key
HOSTS = (MAYA, BLENDER, UNREAL)

# The colors of hosts that are not Qt applications, from their default
# themes, for the names above. Blender's are its default theme's, and
# Unreal's its editor's style colors.
HOST_LOOKS = {
    BLENDER: {
        'GRAPH': '#1d1d1d', 'BASE': '#303030', 'RAISED': '#3d3d3d',
        'INPUT': '#1d1d1d', 'BUTTON': '#545454', 'MENU': '#181818',
        'HOVER': '#474747', 'PRESSED': '#656565',
        'BORDER': '#242424', 'BORDER_STRONG': '#3d3d3d',
        'TEXT': '#e6e6e6', 'TEXT_DIM': '#a6a6a6', 'TEXT_FAINT': '#737373',
        'ACCENT': '#4772b3', 'ACCENT_STRONG': '#4772b3',
        'ACCENT_DIM': '#334a6c',
        'NODE_BODY': '#303030', 'SELECTED': '#ed5700',
        'RADIUS': 4, 'NODE_RADIUS': 5,
        'HOST_FAMILY': 'Inter',
    },
    UNREAL: {
        'GRAPH': '#262626', 'BASE': '#242424', 'RAISED': '#2f2f2f',
        'INPUT': '#0f0f0f', 'BUTTON': '#383838', 'MENU': '#242424',
        'HOVER': '#3c3c3c', 'PRESSED': '#575757',
        'BORDER': '#0f0f0f', 'BORDER_STRONG': '#383838',
        'TEXT': '#c0c0c0', 'TEXT_DIM': '#969696', 'TEXT_FAINT': '#606060',
        'ACCENT': '#0070e0', 'ACCENT_STRONG': '#0070e0',
        'ACCENT_DIM': '#40576f',
        'NODE_BODY': '#1a1a1a',
        'RADIUS': 4, 'NODE_RADIUS': 6,
        'HOST_FAMILY': 'Roboto',
    },
}


def running_host():
    """The host the editor is running in, or '' standalone.

    :return: one of HOSTS, or ''
    :rtype: str
    """
    return hosts.current_key()

# The colors of the original dark stylesheet, which the classic look uses
# as it was written, and the sizes nodes were drawn at.
CLASSIC = {
    'GRAPH': '#232323', 'BASE': '#232323', 'RAISED': '#3e3e3e',
    'HOVER': '#4c4c4c', 'PRESSED': '#5a5a5a',
    'BORDER': '#3e3e3e', 'BORDER_STRONG': '#4c4c4c',
    'TEXT': '#f0f0f0', 'TEXT_DIM': '#a9a9a9', 'TEXT_FAINT': '#787878',
    'ACCENT': '#148cd2', 'ACCENT_STRONG': '#1464a0', 'ACCENT_DIM': '#14506e',
    'NODE_BODY': '#2b2b2b', 'NODE_TEXT': '#ffffff', 'SELECTED': '#e8e536',
    'RADIUS': 2, 'NODE_RADIUS': 2, 'NODE_MONO': 1,
    'NODE_TITLE_PX': 19, 'NODE_ATTR_PX': 12,
}


# How far a host look's panels are from its window toward its fields.
HOST_PANEL_STEP = 0.4
# The least contrast a host look's text has on its panels: text to read,
# dimmer text, and the faintest, for what can not be used.
TEXT_CONTRAST = 7.0
TEXT_DIM_CONTRAST = 4.5
TEXT_FAINT_CONTRAST = 3.0


def host_colors():
    """The host's own colors for the names above, from its palette.

    There is a look to take only from a host that is a Qt application
    with a dark interface, such as Maya. Where nxt makes the application
    itself, standalone and in Blender and Unreal, the palette is Qt's
    default and nobody's look. And the graph, the nodes and the log are
    drawn for a dark interface, so they would not read on a light one.

    :return: name: value, empty when there is no host look to take
    :rtype: dict
    """
    app = QtWidgets.QApplication.instance()
    if app is None:
        return {}
    import nxt_editor
    if nxt_editor.owns_qapp():
        return {}
    palette = app.palette()
    role = QtGui.QPalette

    def name(color_role, group=role.Active):
        return palette.color(group, color_role).name()
    window, text = name(role.Window), name(role.WindowText)
    if luminance(window) >= luminance(text):
        return {}
    button, highlight = name(role.Button), name(role.Highlight)
    field = name(role.Base)
    # The editor's panels, a step from the host's window toward its
    # fields. A host's button grey is pitched for buttons, and as the
    # ground of a whole panel its text did not read.
    raised = mix(window, field, HOST_PANEL_STEP).name()
    # The host's text, and dimmer text from it, as light as they need to
    # be to read on every panel.
    grounds = (window, raised, field)
    text = lifted(text, grounds, TEXT_CONTRAST, '#ffffff').name()
    dim = lifted(mix(text, window, 0.3), grounds, TEXT_DIM_CONTRAST,
                 text).name()
    faint = lifted(name(role.WindowText, role.Disabled), grounds,
                   TEXT_FAINT_CONTRAST, text).name()
    return {
        'GRAPH': field, 'BASE': window, 'RAISED': raised, 'SUNKEN': field,
        'BUTTON': button, 'MENU': raised,
        'HOVER': mix(raised, text, 0.12).name(),
        'PRESSED': mix(raised, text, 0.22).name(),
        'BORDER': mix(window, text, 0.14).name(),
        'BORDER_STRONG': mix(window, text, 0.28).name(),
        'TEXT': text, 'TEXT_DIM': dim, 'TEXT_FAINT': faint,
        'ACCENT': highlight,
        'ACCENT_STRONG': mix(highlight, window, 0.35).name(),
        'ACCENT_DIM': mix(highlight, window, 0.6).name(),
        'NODE_BODY': mix(window, field, 0.5).name(),
        'RADIUS': 2, 'NODE_RADIUS': 3,
    }


def text_palette(palette):
    """palette, with its text in the look's text colors.

    Under a host look the host draws the editor's widgets in its own
    palette. Given to the editor's windows, their text is as light as
    the look's, where the host's own greys sat close to its panels.

    :param palette: QtGui.QPalette to start from, such as a window's
    :rtype: QtGui.QPalette
    """
    palette = QtGui.QPalette(palette)
    role = QtGui.QPalette
    for text_role in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(role.Active, text_role, color(TEXT))
        palette.setColor(role.Inactive, text_role, color(TEXT))
        palette.setColor(role.Disabled, text_role, color(TEXT_FAINT))
    palette.setColor(role.PlaceholderText, color(TEXT_FAINT))
    return palette


def font_family():
    """The family the interface is written in: the host's under the host
    look, the editor's own otherwise.

    :rtype: str
    """
    if LOOK == LOOK_HOST and HOST_FAMILY:
        register_fonts()
        return HOST_FAMILY
    app = QtWidgets.QApplication.instance()
    if LOOK == LOOK_HOST and HOST_DRAWS and app is not None:
        return app.font().family()
    return FONTS.DEFAULT_FAMILY


# The little the host look does style, where a host's own drawing of a
# plain Qt widget does not read: Maya draws a dock's title through its row
# of grip dots, and its tabs show nothing under the mouse. A tab is the
# same size in every state, so nothing moves as the mouse goes over it.
HOST_SHEET = '''
QDockWidget::title {
    background: {RAISED};
    padding: 3px 6px;
}
QTabBar::tab {
    background: {BASE};
    color: {TEXT_DIM};
    border: none;
    border-bottom: 2px solid transparent;
    padding: 4px 10px;
}
QTabBar::tab:hover {
    background: {HOVER};
    color: {TEXT};
}
QTabBar::tab:selected {
    background: {RAISED};
    color: {TEXT};
    border-bottom: 2px solid {ACCENT};
}
'''


def lifted(value, backgrounds, least, toward):
    """A color moved toward another until it reads on every background.

    :param value: the color to keep as much of as can be
    :param backgrounds: what it is drawn on
    :param least: the contrast ratio to reach on each
    :param toward: the color to move to, white for light text
    :rtype: QtGui.QColor
    """
    result = QtGui.QColor(value)
    for step in range(1, 21):
        if all(contrast(result, back) >= least for back in backgrounds):
            break
        result = mix(value, toward, step / 20.0)
    return result


_unread_sheets = []


def extra_stylesheet():
    """A stylesheet of the user's or the studio's own, laid over the
    look: the file NXT_EDITOR_STYLESHEET names, or the one in the
    preferences. It can use the theme's names, as {BASE} or {TEXT}.

    :return: the sheet, or an empty string when there is none to read
    :rtype: str
    """
    path = os.environ.get(STYLESHEET_ENV_VAR, '').strip()
    if not path:
        try:
            from nxt_editor import user_dir
            path = (user_dir.user_prefs.get(STYLESHEET_PREF, '') or '')
        except Exception:
            path = ''
    path = os.path.expandvars(os.path.expanduser(path.strip()))
    if not path:
        return ''
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            return fill(handle.read())
    except (IOError, OSError, UnicodeDecodeError) as error:
        if path not in _unread_sheets:
            # Once: the sheet is asked for by every window and dialog.
            _unread_sheets.append(path)
            import logging
            logging.getLogger(__name__).warning(
                'The stylesheet {} was not used: {}'.format(path, error))
        return ''


def stored_look():
    """The look asked for: NXT_EDITOR_LOOK when it names one, which is how
    a pipeline sets it for everyone, then the user's preference.

    :rtype: str
    """
    known = [look for look, _label in LOOK_NAMES]
    asked = os.environ.get(LOOK_ENV_VAR, '').strip().lower()
    if asked in known:
        return asked
    try:
        from nxt_editor import user_dir
        asked = user_dir.user_prefs.get(LOOK_PREF, LOOK_MODERN)
    except Exception:
        # Read while the editor is still loading. Never the reason it
        # does not open.
        asked = LOOK_MODERN
    if isinstance(asked, str):
        asked = asked.strip().lower()
    return asked if asked in known else LOOK_MODERN


def use_look(look):
    """Lay a look's values over the names above.

    Over the modern values: take_stored_look puts those back first. A
    module that keeps values made from these names keeps them up to date
    with follow_look.
    """
    values = {}
    host = ''
    if look == LOOK_CLASSIC:
        values = dict(CLASSIC)
    elif look == LOOK_HOST:
        host = running_host()
        values = dict(HOST_LOOKS.get(host, {}))
        if not values:
            values = host_colors()
            if values:
                values['HOST_DRAWS'] = 1
        if not values:
            # Said once, so the preference is not a riddle.
            import logging
            logging.getLogger(__name__).info(
                'The Host application look is for the editor in Maya, '
                'Blender or Unreal. Using Modern.')
            look, host = LOOK_MODERN, ''
    # Inputs, buttons and menus are what they are in modern, the field and
    # the raised colors, unless the look says otherwise.
    if 'GRAPH' in values:
        values.setdefault('INPUT', values['GRAPH'])
    if 'BASE' in values:
        values.setdefault('SUNKEN', values['BASE'])
    if 'RAISED' in values:
        values.setdefault('BUTTON', values['RAISED'])
        values.setdefault('MENU', values['RAISED'])
    values.setdefault('HOST_DRAWS', 0)
    values.setdefault('HOST_FAMILY', '')
    globals().update(values)
    globals()['LOOK'] = look
    globals()['HOST'] = host


# Functions that rebuild values kept from the names above, by modules that
# keep any: run once as they are registered, and again on a change of look.
_look_followers = []


def follow_look(rebuild):
    """Keep a module's values made from the look up to date.

    :param rebuild: a function of no arguments that makes them again
    :return: the function, so this can be used as a decorator
    """
    _look_followers.append(rebuild)
    rebuild()
    return rebuild


def take_stored_look():
    """Put the look the preferences ask for in place, if it is not there,
    and dress the widgets there are in it.

    Preferences calls this as a look is chosen, and each new editor
    window before it builds anything, for a look a pipeline asks for.

    :return: True when the look changed
    :rtype: bool
    """
    look = stored_look()
    host = running_host() if look == LOOK_HOST else ''
    if (look, host) == (LOOK, HOST) or (look, host) == _last_asked[0]:
        return False
    _last_asked[0] = (look, host)
    before = (LOOK, HOST, BASE, NODE_MONO)
    old_family = font_family()
    # Every look is laid over the modern one, so start from it again.
    globals().update(_MODERN)
    use_look(look)
    for rebuild in _look_followers:
        rebuild()
    changed = (LOOK, HOST, BASE, NODE_MONO) != before
    if changed:
        redress(old_family)
    return changed


# The modern look's values, put back before another look is laid over them.
_MODERN = dict((name, value) for name, value in globals().items()
               if name.isupper() and isinstance(value, (str, int, float)))
use_look(stored_look())
# What was last asked for. The host look falls back to modern where there
# is no host, and asking again would only find the same.
_last_asked = [(stored_look(), running_host() if stored_look() == LOOK_HOST
                else '')]
