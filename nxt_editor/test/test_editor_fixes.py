"""Toolbar icons, Ctrl+C and panel edges, as a tester found them.

- Changing the font size swapped each toolbar icon for a copy at one size,
  so icons went blurry and lost how they are drawn disabled.
- Ctrl+C in the terminal showed an error and left the editor open.
- The Build View and History View sat at other distances from their
  dock's edges than the other panels.
"""
# Builtin
import signal
import sys
import unittest
from unittest import mock

# External
from Qt import QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

# Internal
import nxt_editor  # noqa: E402
from nxt_editor import main_window, stage_model  # noqa: E402
from nxt_editor.dockwidgets.dock_widget_base import DockWidgetBase  # noqa


class Editor(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.win = main_window.MainWindow()
        cls.win.show()
        app.processEvents()

    @classmethod
    def tearDownClass(cls):
        with mock.patch.object(stage_model.StageModel,
                               'get_unsaved_changes', return_value=[]):
            cls.win.close()
        cls.win.deleteLater()
        app.processEvents()

    def test_toolbar_icons_are_their_own_at_every_size(self):
        bar = self.win.execute_toolbar
        icons = [(a, a.icon().cacheKey()) for a in bar.actions()
                 if not a.icon().isNull()]
        self.assertTrue(icons)
        start = bar.iconSize()
        bar.font_size_changed(2)
        self.assertEqual(start.width() + 2, bar.iconSize().width())
        bar.font_size_changed(-2)
        self.assertEqual(start, bar.iconSize())
        for action, key in icons:
            self.assertEqual(key, action.icon().cacheKey(), action.text())

    def test_build_and_history_views_sit_where_the_others_do(self):
        for dock in (self.win.build_view, self.win.history_view,
                     self.win.outliner, self.win.layer_manager):
            margins = dock.widget().layout().contentsMargins()
            self.assertEqual(
                [DockWidgetBase.MARGIN] * 4,
                [margins.left(), margins.top(), margins.right(),
                 margins.bottom()], dock.windowTitle())


class Interrupt(unittest.TestCase):

    def test_ctrl_c_closes_the_windows_as_their_close_button_does(self):
        window = QtWidgets.QWidget()
        self.addCleanup(window.deleteLater)
        window.show()
        before = nxt_editor.close_on_interrupt(app)
        self.addCleanup(signal.signal, signal.SIGINT, before)
        signal.raise_signal(signal.SIGINT)
        for _ in range(3):
            app.processEvents()
        self.assertFalse(window.isVisible())

    def test_the_error_hook_lets_ctrl_c_through(self):
        try:
            raise KeyboardInterrupt
        except KeyboardInterrupt:
            info = sys.exc_info()
        with mock.patch.object(main_window, 'og_excepthook') as original, \
                mock.patch.object(main_window, 'NxtWarningDialog') as dialog:
            main_window.nxt_execpthook(*info)
        original.assert_called_once()
        dialog.assert_not_called()


if __name__ == '__main__':
    unittest.main()
