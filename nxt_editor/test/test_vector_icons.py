"""Toolbar and Build View icons are drawn at the size they are shown.

They were pictures 17 pixels wide, stretched to every size the font size,
a high DPI screen or a host's interface scaling asked for, and went soft.
"""
# Builtin
import os
import sys
import unittest
from unittest import mock

# External
from Qt import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

# Internal
from nxt_editor import stage_model, vector_icons  # noqa: E402
from nxt_editor.main_window import MainWindow, ToolBar  # noqa: E402


#: Qt 5, as in Maya 2024 and before, has no QIcon.pixmap for a scale.
QT5 = QtCore.qVersion().startswith('5')


def scaled(icon, scale, mode=QtGui.QIcon.Normal, state=QtGui.QIcon.Off):
    """icon's pixmap for a 17 by 16 button on a screen of scale. Qt 5
    asks the icon for the screen's pixels itself."""
    if QT5:
        return icon.pixmap(QtCore.QSize(round(17 * scale),
                                        round(16 * scale)), mode, state)
    return icon.pixmap(QtCore.QSize(17, 16), scale, mode, state)


def colors_in(icon, mode=QtGui.QIcon.Normal, state=QtGui.QIcon.Off,
              scale=3.0):
    image = scaled(icon, scale, mode, state).toImage()
    found = set()
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            if color.alpha() == 255:
                found.add(color.name())
    return found


class Drawn(unittest.TestCase):

    @unittest.skipIf(QT5, 'Qt 5 asks for the pixels, not for a scale')
    def test_an_icon_is_drawn_for_the_scale_it_is_shown_at(self):
        icon = vector_icons.svg('add_node', hover=vector_icons.GREEN)
        for scale in (1.0, 1.5, 2.0, 3.0):
            pixmap = icon.pixmap(QtCore.QSize(17, 16), scale)
            self.assertEqual(QtCore.QSize(round(17 * scale),
                                          round(16 * scale)), pixmap.size())
            self.assertEqual(scale, pixmap.devicePixelRatio())
        # Not a picture of one size: there is none to stretch.
        self.assertEqual([], icon.availableSizes())

    def test_the_mark_changes_color_under_the_mouse(self):
        icon = vector_icons.svg('add_node', hover=vector_icons.GREEN)
        self.assertNotIn(vector_icons.GREEN, colors_in(icon))
        hover = colors_in(icon, QtGui.QIcon.Active)
        self.assertIn(vector_icons.GREEN, hover)
        # The node stays grey.
        self.assertIn(vector_icons.GREY, hover)

    def test_a_checked_icon_and_what_a_click_would_make_it(self):
        icon = vector_icons.svg(
            'grid_snap', hover=vector_icons.SNAP_RED_HOVER,
            on=vector_icons.SNAP_RED, on_hover=vector_icons.GREY)
        on = QtGui.QIcon.On
        self.assertIn(vector_icons.SNAP_RED, colors_in(icon, state=on))
        self.assertNotIn(vector_icons.SNAP_RED,
                         colors_in(icon, QtGui.QIcon.Active, on))
        self.assertIn(vector_icons.SNAP_RED_HOVER,
                      colors_in(icon, QtGui.QIcon.Active))

    def test_disabled_it_is_fainter(self):
        icon = vector_icons.svg('add_node')
        image = scaled(icon, 2.0, QtGui.QIcon.Disabled).toImage()
        alphas = set(image.pixelColor(x, y).alpha()
                     for y in range(image.height())
                     for x in range(image.width()))
        self.assertLess(max(alphas), 255)
        self.assertGreater(max(alphas), 0)

    def test_every_drawing_draws(self):
        names = [os.path.splitext(name)[0]
                 for name in os.listdir(vector_icons.SVG_DIR)]
        self.assertTrue(names)
        for name in names:
            self.assertIn(vector_icons.GREY,
                          colors_in(vector_icons.svg(name)) |
                          colors_in(vector_icons.svg(name),
                                    QtGui.QIcon.Active), name)


class NoPictures(unittest.TestCase):

    def test_only_the_unreal_icon_is_a_picture(self):
        resources = os.path.join(os.path.dirname(vector_icons.SVG_DIR),
                                 os.pardir)
        pictures = []
        for folder, _, names in os.walk(resources):
            pictures += [name for name in names if name.endswith('.png')]
        # Unreal takes a plugin's icon only as a 128 pixel picture (see
        # build/make_unreal_plugin.nxt).
        self.assertEqual(['nxt_128.png'], sorted(pictures))


class InTheEditor(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.win = MainWindow()
        cls.win.show()
        app.processEvents()

    @classmethod
    def tearDownClass(cls):
        with mock.patch.object(stage_model.StageModel,
                               'get_unsaved_changes', return_value=[]):
            cls.win.close()
        cls.win.deleteLater()
        app.processEvents()

    def test_every_toolbar_icon_is_drawn(self):
        icons = []
        for bar in self.win.findChildren(ToolBar):
            for action in bar.actions():
                if not action.icon().isNull():
                    icons.append((action.text(), action.icon()))
            for button in bar.findChildren(QtWidgets.QToolButton):
                # Qt's own, such as the arrow for what does not fit.
                if button.objectName().startswith('qt_'):
                    continue
                if not button.icon().isNull():
                    icons.append((button.toolTip(), button.icon()))
        self.assertGreater(len(icons), 30)
        for name, icon in icons:
            self.assertEqual([], icon.availableSizes(), name)

    def test_the_build_views_buttons_are_drawn(self):
        view = self.win.build_view
        for icon in (view.restart_icon, view.find_icon, view.pause_icon,
                     view.play_icon, view.step_button.icon()):
            self.assertEqual([], icon.availableSizes())

    def test_the_panels_small_buttons_are_drawn(self):
        view = self.win.instance_view
        for button in (view.show_button, view.follow_button,
                       view.sync_button):
            self.assertFalse(button.icon().isNull(), button.toolTip())
            self.assertEqual([], button.icon().availableSizes())
        # Sync Selection's link goes gold while on.
        self.assertIn(vector_icons.GOLD, colors_in(
            view.sync_button.icon(), state=QtGui.QIcon.On))

    def test_pause_shows_what_a_click_does(self):
        icon = self.win.execute_actions.pause_resume_exec_action.icon()
        self.assertNotIn(vector_icons.WHITE, colors_in(icon))
        self.assertIn(vector_icons.WHITE,
                      colors_in(icon, QtGui.QIcon.Active))


if __name__ == '__main__':
    unittest.main()
