"""Splitters draw no line, only a grip: three faint dots in the middle of
the handle, which fills softly under the mouse.
"""
# Builtin
import os
import sys
import unittest

# External
from Qt import QtGui, QtWidgets

# Internal
import nxt_editor
from nxt_editor import theme

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)


class SplitterGrip(unittest.TestCase):

    def setUp(self):
        theme.use_look(theme.LOOK_MODERN)

    def test_each_grip_is_a_file_in_the_faint_text_color(self):
        sheet = nxt_editor.stylesheet()
        for name in ('GRIP_V_IMAGE', 'GRIP_H_IMAGE'):
            path = theme.sheet_image(name)
            self.assertIn('url(%s)' % path, sheet)
            self.assertTrue(os.path.isfile(path), path)
            with open(path) as handle:
                self.assertIn(theme.TEXT_FAINT, handle.read())

    def test_read_only_codes_stripes_are_faint_in_the_looks_colors(self):
        # Black stripes ran through the code on a host's lighter panel.
        sheet = theme.fill('background-image: url({STRIPES_IMAGE});')
        path = theme.sheet_image('STRIPES_IMAGE')
        self.assertIn(path, sheet)
        with open(path) as handle:
            svg = handle.read()
        stripe = theme.mix(theme.SUNKEN, theme.TEXT, 0.09)
        self.assertIn(stripe.name(), svg)
        self.assertLess(theme.contrast(stripe, theme.SUNKEN), 1.3)

    def test_a_handle_shows_dots_and_no_line(self):
        window = QtWidgets.QWidget()
        self.addCleanup(window.deleteLater)
        window.setStyleSheet(nxt_editor.stylesheet())
        layout = QtWidgets.QHBoxLayout(window)
        splitter = QtWidgets.QSplitter()
        for _ in range(2):
            splitter.addWidget(QtWidgets.QWidget())
        layout.addWidget(splitter)
        window.resize(200, 120)
        window.show()
        app.processEvents()
        handle = splitter.handle(1)
        self.assertEqual(8, handle.width())
        image = handle.grab().toImage()
        middle = image.width() // 2
        column = [image.pixelColor(middle, y).name()
                  for y in range(image.height())]
        faint = QtGui.QColor(theme.TEXT_FAINT)
        dots = [name for name in column
                if QtGui.QColor(name).lightness() > faint.lightness() // 2 +
                QtGui.QColor(theme.BASE).lightness() // 2]
        # Three dots, not a line the whole height.
        self.assertTrue(dots)
        self.assertLess(len(dots), image.height() // 2)


if __name__ == '__main__':
    unittest.main()
