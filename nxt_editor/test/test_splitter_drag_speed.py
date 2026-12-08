"""Dragging the splitters between the panels: the graph keeps its picture
while they move, the panels' models answer only what they draw, and short
Qt enum names are plain lookups.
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
from Qt.QtTest import QTest

# Internal
from nxt_editor import qt_enums, stage_model
from nxt_editor.dockwidgets import layer_manager

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor.main_window import MainWindow  # noqa: E402

GRAPH = {
    'version': '1.17', 'alias': 'drag',
    'nodes': {'/a': {}, '/b': {'execute_in': '/a'}, '/c': {}},
    'meta_data': {'positions': {'/a': [0.0, 0.0], '/b': [400.0, 100.0],
                                '/c': [100.0, 300.0]}},
}


class ShortEnumNames(unittest.TestCase):

    def test_a_short_name_is_on_its_class_as_the_enums_member(self):
        self.assertIs(QtCore.Qt.ItemDataRole.DisplayRole,
                      QtCore.Qt.DisplayRole)
        self.assertIn('DisplayRole', vars(QtCore.Qt))

    def test_a_name_two_enums_share_is_left_alone(self):
        import enum

        class Holder(object):
            class One(enum.Enum):
                SAME = 1
                ONLY = 2

            class Two(enum.Enum):
                SAME = 3

        qt_enums._hoist_class(Holder)
        self.assertIs(Holder.One.ONLY, Holder.ONLY)
        self.assertFalse('SAME' in vars(Holder))

    def test_nothing_a_class_has_is_covered(self):
        import enum

        class Holder(object):
            def ONLY(self):
                return 'method'

            class One(enum.Enum):
                ONLY = 2

        qt_enums._hoist_class(Holder)
        self.assertEqual('method', Holder().ONLY())


class ToggleCells(unittest.TestCase):

    def test_state_comes_from_the_model_or_through_qt(self):
        model = QtGui.QStandardItemModel(1, 1)
        item = QtGui.QStandardItem()
        item.setCheckState(QtCore.Qt.Checked)
        item.setBackground(QtGui.QBrush(QtGui.QColor('#6b9ac2')))
        model.setItem(0, 0, item)
        checked, color = layer_manager.cell_state(model.index(0, 0))
        self.assertTrue(checked)
        self.assertEqual('#6b9ac2', color.name())
        item.setCheckState(QtCore.Qt.Unchecked)
        item.setData(None, QtCore.Qt.BackgroundRole)
        checked, color = layer_manager.cell_state(model.index(0, 0))
        self.assertFalse(checked)
        self.assertTrue(color.isValid())


class HeldFrame(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='nxt_drag_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        path = os.path.join(self.tmp, 'drag.nxt')
        with open(path, 'w') as fp:
            json.dump(GRAPH, fp)
        self.win = MainWindow(filepath=path)
        self.win.resize(1400, 800)
        self.win.show()
        app.processEvents()
        self.view = self.win.view
        self.view.ensure_drawn()
        app.processEvents()

    def tearDown(self):
        self.win.release_held_frame()
        unsaved = mock.patch.object(stage_model.StageModel,
                                    'get_unsaved_changes', return_value=[])
        with unsaved:
            self.win.close()
            app.processEvents()
        self.win.deleteLater()
        app.processEvents()

    def assert_same_picture(self, expected, actual):
        """Pictures the same, or a message saying where they differ. A
        few shades off along a smoothed line is not a difference: the same
        line drawn in two passes can round its edge differently. Something
        left out or wiped is off by far more."""
        self.assertEqual(expected.size(), actual.size())
        if expected == actual:
            return

        def off(x, y):
            a = QtGui.QColor(expected.pixel(x, y))
            b = QtGui.QColor(actual.pixel(x, y))
            return max(abs(a.red() - b.red()), abs(a.green() - b.green()),
                       abs(a.blue() - b.blue())) > 8

        diff = [(x, y) for y in range(expected.height())
                for x in range(expected.width())
                if off(x, y)]
        if not diff:
            return
        xs = [x for x, _ in diff]
        ys = [y for _, y in diff]
        self.fail('%d pixels differ, x %d to %d, y %d to %d of %dx%d' % (
            len(diff), min(xs), max(xs), min(ys), max(ys),
            expected.width(), expected.height()))

    def splitter_point(self):
        """A point on the splitter on the left of the graph."""
        view = self.view
        left = view.mapTo(self.win, QtCore.QPoint(0, 0))
        point = QtCore.QPoint(left.x() - 3,
                              left.y() + view.height() // 2)
        # Out of the graph's dock into the window's own gap.
        while (self.win.childAt(point) is not None and
               point.x() > left.x() - 12):
            point.setX(point.x() - 1)
        return point

    def test_pressing_a_splitter_holds_and_letting_go_releases(self):
        point = self.splitter_point()
        if self.win.childAt(point) is not None:
            self.skipTest('No splitter beside the graph in this layout.')
        QTest.mousePress(self.win, QtCore.Qt.LeftButton,
                         QtCore.Qt.NoModifier, point)
        self.assertTrue(self.view._holding_frame)
        QTest.mouseRelease(self.win, QtCore.Qt.LeftButton,
                           QtCore.Qt.NoModifier, point)
        self.assertFalse(self.view._holding_frame)
        self.assertIsNone(self.view._held_frame)

    def test_pressing_in_a_panel_holds_nothing(self):
        point = self.view.mapTo(self.win, self.view.rect().center())
        QTest.mousePress(self.win, QtCore.Qt.LeftButton,
                         QtCore.Qt.NoModifier, point)
        self.assertFalse(self.view._holding_frame)
        QTest.mouseRelease(self.win, QtCore.Qt.LeftButton,
                           QtCore.Qt.NoModifier, point)

    def test_a_held_frame_looks_as_the_graph_does(self):
        viewport = self.view.viewport()
        drawn = viewport.grab().toImage()
        self.view.hold_frame(True)
        viewport.repaint()
        self.assertIsNotNone(self.view._held_frame)
        held = viewport.grab().toImage()
        self.assert_same_picture(drawn, held)

    def test_a_wider_graph_draws_what_comes_into_view(self):
        viewport = self.view.viewport()
        # /b just off the right edge, /a still in view: the strip has to
        # bring /b in and the held part has to keep /a. Zoomed so both fit
        # however wide the view is.
        view = self.view
        node = view._node_graphics['/b'].sceneBoundingRect()
        other = view._node_graphics['/a'].sceneBoundingRect()
        scale = viewport.width() / (node.left() - other.left() + 40)
        view.resetTransform()
        view.scale(scale, scale)
        shown = view.view_rect()
        step = 30 / scale
        view.centerOn(shown.center() + QtCore.QPointF(
            node.left() - step - shown.right(), 0))
        app.processEvents()
        self.assertFalse(view.view_rect().intersects(node))
        self.assertTrue(view.view_rect().intersects(other))
        self.view.hold_frame(True)
        viewport.repaint()
        self.view.resize(self.view.width() + 80, self.view.height())
        app.processEvents()
        viewport.repaint()
        held = viewport.grab().toImage()
        self.view.hold_frame(False)
        app.processEvents()
        viewport.repaint()
        self.assert_same_picture(viewport.grab().toImage(), held)


if __name__ == '__main__':
    unittest.main()
