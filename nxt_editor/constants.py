# Builtin
import os
import json
# External
from Qt import QtCore, QtGui, QtWidgets
# Internal
from nxt.constants import USER_DIR

EDITOR_DIR = os.path.dirname(__file__)
version_file = os.path.join(EDITOR_DIR, 'version.json')


class EDITOR_VERSION(object):
    with open(version_file, 'r', encoding='utf-8') as f:
        version_data = json.load(f)
    api_v_data = version_data['EDITOR']
    MAJOR = api_v_data['MAJOR']
    MINOR = api_v_data['MINOR']
    PATCH = api_v_data['PATCH']
    VERSION_TUPLE = (MAJOR, MINOR, PATCH)
    VERSION_STR = '.'.join(str(v) for v in VERSION_TUPLE)
    VERSION = VERSION_STR


class _FontManager:
    def __init__(self):
        self._initialized = False
        self._font_db = QtGui.QFontDatabase()
        self.DEFAULT_SIZE = 10
        self._default_family = "Sans Serif"
        self._code_family = "Monospace"

    def initialize(self):
        if self._initialized:
            return
        if not QtWidgets.QApplication.instance():
            return
        roboto_id = self._font_db.addApplicationFont(":/fonts/fonts/Roboto/Roboto-Regular.ttf")
        mono_id = self._font_db.addApplicationFont(":/fonts/fonts/RobotoMono/RobotoMono-Regular.ttf")

        if roboto_id != -1:
            self._default_family = self._font_db.applicationFontFamilies(roboto_id)[0]
        if mono_id != -1:
            self._code_family = self._font_db.applicationFontFamilies(mono_id)[0]

        self._initialized = True

    @property
    def DEFAULT_FAMILY(self):
        self.initialize()
        return self._default_family

    @property
    def MONOSPACE(self):
        self.initialize()
        return self._code_family

    def default_font(self, size=None):
        return self._sized(self.DEFAULT_FAMILY, size)

    def monospace_font(self, size=None):
        return self._sized(self.MONOSPACE, size)

    def _sized(self, family, size=None):
        """A font sized in points, made in pixels.

        A point is a different number of pixels on macOS than on Windows,
        and in a host that scales its interface, so the same point size
        did not look the same everywhere. Pixels do.
        """
        font = QtGui.QFont(family)
        font.setPixelSize(points_to_px(size or self.DEFAULT_SIZE))
        return font


def points_to_px(points):
    """Pixels for a size in points, at the 96 dots per inch most screens
    are laid out at."""
    return max(1, int(round(points * 96.0 / 72.0)))


class ZoomedFont(object):
    """Ctrl and the mouse wheel make a text view's font bigger or smaller.

    Mixed in ahead of the Qt class. Qt zooms a read only text view itself,
    but only a font sized in points, and the editor's fonts are sized in
    pixels (see FONTS), so the view sizes its own.
    """
    ZOOM_STEP = 0.5

    def zoom_font(self, size=None):
        """Start the view's monospace font at a size in points."""
        self.font_size = size or FONTS.DEFAULT_SIZE
        self.setFont(FONTS.monospace_font(self.font_size))

    def set_font_size(self, delta=0.0, default=False):
        if default:
            self.font_size = FONTS.DEFAULT_SIZE
        else:
            self.font_size = max(1, self.font_size + delta)
        font = self.font()
        font.setPixelSize(points_to_px(self.font_size))
        self.setFont(font)

    def increase_font_size(self):
        self.set_font_size(delta=self.ZOOM_STEP)

    def decrease_font_size(self):
        self.set_font_size(delta=-self.ZOOM_STEP)

    def reset_font_size(self):
        self.set_font_size(default=True)

    def wheelEvent(self, event):
        if event.modifiers() == QtCore.Qt.ControlModifier:
            turned = event.angleDelta().y()
            if turned > 0:
                self.increase_font_size()
            elif turned < 0:
                self.decrease_font_size()
            event.accept()
            return
        super(ZoomedFont, self).wheelEvent(event)


FONTS = _FontManager()
PREF_DIR_INT = EDITOR_VERSION.MAJOR
PREF_DIR_NAME = 'prefs'
_pref_dir_num = str(PREF_DIR_INT)
PREF_DIR = os.path.join(USER_DIR, PREF_DIR_NAME, _pref_dir_num)

NXT_WEBSITE = 'https://nxt-dev.github.io/'
