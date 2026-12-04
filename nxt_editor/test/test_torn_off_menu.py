"""A menu torn off is a small window that can be dragged and closed.

Qt's Windows 11 style makes every menu frameless for its rounded corners,
and a menu torn off with them, so it had no title bar to drag it by or
close it with.
"""
# Builtin
import sys
import unittest
from unittest import mock

# External
from Qt import QtCore, QtTest, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

# Internal
from nxt_editor import stage_model  # noqa: E402
from nxt_editor.main_window import MainWindow, frame_torn_off_menu  # noqa: E402


def torn_off():
    return [w for w in app.topLevelWidgets() if w.isVisible() and
            w.metaObject().className() == 'QTornOffMenu']


class TornOffMenu(unittest.TestCase):

    def setUp(self):
        self.win = MainWindow()
        self.win.show()
        app.processEvents()

    def tearDown(self):
        for menu in torn_off():
            menu.close()
        with mock.patch.object(stage_model.StageModel,
                               'get_unsaved_changes', return_value=[]):
            self.win.close()
        self.win.deleteLater()
        app.processEvents()

    def tear_off(self, menu):
        menu.showTearOffMenu(QtCore.QPoint(200, 200))
        for _ in range(5):
            app.processEvents()
        menus = torn_off()
        self.assertEqual(1, len(menus))
        return menus[0]

    def test_it_has_a_frame_under_the_windows_11_style(self):
        if 'windows11' not in [k.lower() for k in
                               QtWidgets.QStyleFactory.keys()]:
            self.skipTest('the Windows 11 style is only in Qt on Windows')
        style = QtWidgets.QStyleFactory.create('windows11')
        self.addCleanup(style.deleteLater)
        # The bar's children take its style, the menu torn off too.
        self.win.menu_bar.setStyle(style)
        menu = self.tear_off(self.win.menu_bar.view_menu)
        self.assertFalse(menu.windowFlags() & QtCore.Qt.FramelessWindowHint)
        self.assertFalse(
            menu.testAttribute(QtCore.Qt.WA_TranslucentBackground))
        self.assertTrue(menu.isVisible())

    def test_one_torn_off_with_a_click_from_the_menu_bar_too(self):
        # Torn off by a click, the menu is the window's child, not the bar's.
        bar = self.win.menu_bar
        menu = bar.view_menu
        bar.setActiveAction(menu.menuAction())
        for _ in range(5):
            app.processEvents()
        self.assertTrue(menu.isVisible())
        option = QtWidgets.QStyleOptionMenuItem()
        option.initFrom(menu)
        height = menu.style().pixelMetric(
            QtWidgets.QStyle.PM_MenuTearoffHeight, option, menu)
        frame = menu.style().pixelMetric(
            QtWidgets.QStyle.PM_MenuPanelWidth, option, menu)
        QtTest.QTest.mouseClick(menu, QtCore.Qt.LeftButton,
                                QtCore.Qt.NoModifier,
                                QtCore.QPoint(menu.width() // 2,
                                              frame + height // 2 + 1))
        for _ in range(5):
            app.processEvents()
        menus = torn_off()
        self.assertEqual(1, len(menus))
        self.assertIs(self.win, menus[0].parentWidget())
        menus[0].setWindowFlag(QtCore.Qt.FramelessWindowHint, True)
        menus[0].show()
        app.processEvents()
        # Polished again, as a style does, it gets its frame back.
        app.sendEvent(self.win, QtCore.QChildEvent(
            QtCore.QEvent.ChildPolished, menus[0]))
        for _ in range(5):
            app.processEvents()
        self.assertFalse(
            menus[0].windowFlags() & QtCore.Qt.FramelessWindowHint)

    def test_one_made_frameless_gets_its_frame_back_where_it_was(self):
        menu = self.tear_off(self.win.menu_bar.view_menu)
        menu.setWindowFlag(QtCore.Qt.FramelessWindowHint, True)
        menu.show()
        menu.move(240, 260)
        app.processEvents()
        frame_torn_off_menu(menu)
        app.processEvents()
        self.assertFalse(menu.windowFlags() & QtCore.Qt.FramelessWindowHint)
        self.assertTrue(menu.isVisible())
        # Its frame starts where the menu was, its title bar on top. The
        # test platform's own frame is a couple of pixels.
        moved = menu.frameGeometry().topLeft() - QtCore.QPoint(240, 260)
        self.assertLessEqual(moved.manhattanLength(), 4)


if __name__ == '__main__':
    unittest.main()
