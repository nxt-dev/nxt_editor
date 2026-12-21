"""Ctrl and the mouse wheel size the Output Log's font, as the code editor's.

The editor's fonts are sized in pixels, so they look the same in every
host, and Qt's own zoom of a read only text view only sizes a font in
points: in the log it did nothing.
"""
# Builtin
import sys
import unittest
from unittest import mock

# External
from Qt import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

# Internal
from nxt_editor import stage_model  # noqa: E402
from nxt_editor.constants import FONTS, points_to_px  # noqa: E402
from nxt_editor.main_window import MainWindow  # noqa: E402
from nxt_editor.test import to_screen  # noqa: E402


def wheel(widget, turned, modifiers=QtCore.Qt.ControlModifier):
    at = QtCore.QPointF(5, 5)
    event = QtGui.QWheelEvent(at, to_screen(widget, at),
                              QtCore.QPoint(), QtCore.QPoint(0, turned),
                              QtCore.Qt.NoButton, modifiers,
                              QtCore.Qt.NoScrollPhase, False)
    app.sendEvent(widget.viewport(), event)
    app.processEvents()


class LogFontZoom(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.win = MainWindow()
        cls.win.show()
        app.processEvents()
        log = cls.win.output_log
        log.show()
        app.processEvents()
        cls.views = [log.rich_output_textedit, log.raw_output_textedit]
        # The code editor zooms the same way, from the same code.
        cls.zooming = cls.views + [cls.win.code_editor.editor]

    @classmethod
    def tearDownClass(cls):
        with mock.patch.object(stage_model.StageModel,
                               'get_unsaved_changes', return_value=[]):
            cls.win.close()
        cls.win.deleteLater()
        app.processEvents()

    def tearDown(self):
        for view in self.zooming:
            view.reset_font_size()

    def test_ctrl_and_the_wheel_size_each_log_view(self):
        start = points_to_px(FONTS.DEFAULT_SIZE)
        for view in self.zooming:
            self.assertEqual(start, view.font().pixelSize())
            for _ in range(4):
                wheel(view, 120)
            bigger = view.font().pixelSize()
            self.assertGreater(bigger, start)
            for _ in range(8):
                wheel(view, -120)
            self.assertLess(view.font().pixelSize(), start)
            view.reset_font_size()
            self.assertEqual(start, view.font().pixelSize())

    def test_the_wheel_alone_still_scrolls(self):
        view = [v for v in self.views if v.isVisible()][0]
        view.setPlainText('\n'.join(str(i) for i in range(500)))
        app.processEvents()
        bar = view.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(0)
        wheel(view, -120, QtCore.Qt.NoModifier)
        self.assertGreater(bar.value(), 0)
        self.assertEqual(points_to_px(FONTS.DEFAULT_SIZE),
                         view.font().pixelSize())


if __name__ == '__main__':
    unittest.main()
