"""The Property Editor's text stays put under the mouse, and a type's dot
is never under its name.

A stylesheet's hover rule gave a hovered cell other padding than the
table's, so its text moved as the mouse went over it, and each look laid
the type column's dot and name out its own way, the name over the dot in
some. The cells are drawn the same hovered or not, on a lighter ground,
and the type column draws its dot and name itself.
"""
# Builtin
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

# External
from Qt import QtCore, QtGui, QtWidgets

# Internal
from nxt_editor import stage_model
from nxt_editor.dockwidgets.property_editor import (COLUMNS, PropertyEditor,
                                                    TypeDelegate)

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor.main_window import MainWindow  # noqa: E402

GRAPH = {'version': '1.17', 'alias': 'hover', 'color': '#c0392b',
         'nodes': {'/node': {'attrs': {'side': {'value': 'left'}}}}}


class SteadyUnderTheMouse(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='nxt_props_hover_')
        path = os.path.join(cls.tmp, 'hover.nxt')
        with open(path, 'w') as handle:
            json.dump(GRAPH, handle)
        cls.win = MainWindow(filepath=path)
        cls.win.show()
        cls.win.model.set_selection(['/node'])
        app.processEvents()
        cls.view = cls.win.findChild(PropertyEditor).table_view

    @classmethod
    def tearDownClass(cls):
        unsaved = mock.patch.object(stage_model.StageModel,
                                    'get_unsaved_changes', return_value=[])
        with unsaved:
            cls.win.close()
        cls.win = None
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def cell(self, column, hover):
        view = self.view
        index = QtWidgets.QTableView.model(view).index(0, column)
        option = QtWidgets.QStyleOptionViewItem()
        option.initFrom(view)
        option.widget = view
        option.rect = QtCore.QRect(0, 0, view.columnWidth(column),
                                   view.rowHeight(0))
        option.state |= QtWidgets.QStyle.State_Enabled
        if hover:
            option.state |= QtWidgets.QStyle.State_MouseOver
        else:
            option.state &= ~QtWidgets.QStyle.State_MouseOver
        image = QtGui.QImage(option.rect.size(), QtGui.QImage.Format_RGB32)
        image.fill(QtGui.QColor('#000000'))
        painter = QtGui.QPainter(image)
        view.itemDelegateForColumn(column).paint(painter, option, index) \
            if view.itemDelegateForColumn(column) else \
            view.itemDelegate().paint(painter, option, index)
        painter.end()
        return image

    @staticmethod
    def redness(color):
        return color.red() - max(color.green(), color.blue())

    def ink(self, image):
        """Where the layer colored text is: the box around the pixels about
        as red as the text's own color, a shade of its layer's. Only the
        letters' cores count: their soft edges are part ground, so are
        redder on one ground than on another."""
        index = QtWidgets.QTableView.model(self.view).index(0, COLUMNS.name)
        least = 0.65 * self.redness(index.data(QtCore.Qt.ForegroundRole))
        self.assertGreater(least, 50)
        xs, ys = [], []
        for x in range(image.width()):
            for y in range(image.height()):
                color = QtGui.QColor(image.pixel(x, y))
                if self.redness(color) > least:
                    xs.append(x)
                    ys.append(y)
        return min(xs), min(ys), max(xs), max(ys)

    def test_the_text_stays_put_under_the_mouse(self):
        for column in (COLUMNS.name, COLUMNS.value, COLUMNS.nxt_type):
            with self.subTest(column=column):
                self.assertEqual(self.ink(self.cell(column, False)),
                                 self.ink(self.cell(column, True)))

    def test_a_hovered_cell_is_on_a_lighter_ground(self):
        rest = QtGui.QColor(self.cell(COLUMNS.name, False).pixel(1, 1))
        hover = QtGui.QColor(self.cell(COLUMNS.name, True).pixel(1, 1))
        self.assertGreater(hover.lightness(), rest.lightness())

    def test_the_dot_is_clear_of_the_name(self):
        image = self.cell(COLUMNS.nxt_type, False)
        left, _top, _right, _bottom = self.ink(image)
        dot_right = TypeDelegate.DOT_X + TypeDelegate.DOT_RADIUS
        self.assertGreater(left, dot_right + 2)
        # The dot is on the row's middle.
        middle = image.height() // 2
        dot = QtGui.QColor(image.pixel(TypeDelegate.DOT_X, middle))
        self.assertGreater(dot.lightness(), 60)


if __name__ == '__main__':
    unittest.main()
