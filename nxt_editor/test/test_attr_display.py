"""Showing nodes' attributes in the graph, with 0 to 3, only redraws the
nodes and moves their lines, and how each attribute looks is worked out
once a node is painted, so a big graph shows them at once.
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
from Qt import QtGui, QtWidgets

# Internal
from nxt_editor import color_range, stage_model, theme

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor.main_window import MainWindow  # noqa: E402

GRAPH = {
    'version': '1.17', 'alias': 'display',
    'nodes': {
        '/first': {'attrs': {'value': {'type': 'raw', 'value': '5'}}},
        '/user': {'attrs': {
            'plain': {'type': 'raw', 'value': '${/first.value}'}}},
        '/far': {'attrs': {'other': {'type': 'raw', 'value': '1'}}},
    },
    'meta_data': {
        'positions': {'/first': [0.0, 0.0], '/user': [800.0, 0.0],
                      '/far': [90000.0, 90000.0]},
    },
}
LINE = ('/first.value', '/user.plain')


class AttrDisplay(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='nxt_attr_display_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        path = os.path.join(self.tmp, 'display.nxt')
        with open(path, 'w') as fp:
            json.dump(GRAPH, fp)
        self.win = MainWindow(filepath=path)
        self.win.resize(1400, 900)
        self.win.show()
        app.processEvents()
        self.view = self.win.view
        self.model = self.view.model
        self.view.ensure_drawn()
        self.view.resetTransform()
        self.view.centerOn(400, 0)
        app.processEvents()

    def tearDown(self):
        unsaved = mock.patch.object(stage_model.StageModel,
                                    'get_unsaved_changes', return_value=[])
        with unsaved:
            self.win.close()
            app.processEvents()
        self.win.deleteLater()
        app.processEvents()

    def line(self):
        for line in self.view._connection_graphics:
            if (line.src_path, line.tgt_path) == LINE:
                return line
        return None

    def test_only_the_display_changes_not_the_nodes(self):
        changed = []
        shown = []
        self.model.nodes_changed.connect(changed.append)
        self.model.attr_display_changed.connect(shown.append)
        self.model.set_attr_display_state(['/first'], 3)
        self.assertEqual([['/first']], shown)
        self.assertEqual([], changed)
        self.assertEqual(['value'],
                         self.view.get_node_graphic('/first').user_attr_names)

    def test_lines_meet_the_plugs_shown_and_hide_with_them(self):
        self.model.set_attr_display_state(['/first', '/user'], 3)
        app.processEvents()
        line = self.line()
        first = self.view.get_node_graphic('/first')
        user = self.view.get_node_graphic('/user')
        self.assertTrue(line.isVisible())
        self.assertEqual(first.get_attr_out_pos('value'), line.src_pos)
        self.assertEqual(user.get_attr_in_pos('plain'), line.tgt_pos)
        self.model.set_attr_display_state(['/first', '/user'], 0)
        app.processEvents()
        self.assertIsNone(first.get_attr_out_pos('value'))
        self.assertFalse(line.isVisible())

    def test_qt_is_told_before_a_node_grows_or_shrinks(self):
        # Or Qt keeps the node's old size, and the picture it keeps of it,
        # and the rows shown are only partly drawn until it is next
        # touched.
        first = self.view.get_node_graphic('/first')
        told = []
        sizes = []

        def prepare():
            told.append(1)
            sizes.append(len(first.user_attr_names))
        first.prepareGeometryChange = prepare
        self.model.set_attr_display_state(['/first'], 3)
        self.model.set_attr_display_state(['/first'], 0)
        # Each time before its rows changed.
        self.assertEqual([0, 1], sizes)

    def test_how_attributes_look_waits_for_the_node_to_be_painted(self):
        self.model.set_attr_display_state(['/first', '/far'], 3)
        far = self.view.get_node_graphic('/far')
        first = self.view.get_node_graphic('/first')
        # On the node itself, as the view may be narrower than the window
        # asked for, after other windows' layouts were saved.
        self.view.centerOn(first)
        self.view.viewport().repaint()
        # In view, painted and worked out. Out of view, not yet.
        self.assertFalse(first._attr_looks_due)
        self.assertIn('bg_color', first._attribute_draw_details['value'])
        self.assertTrue(far._attr_looks_due)
        self.assertIsNotNone(far.get_attr_in_pos('other'))
        self.view.centerOn(far)
        self.view.viewport().repaint()
        self.assertFalse(far._attr_looks_due)


class ShownColors(unittest.TestCase):

    def setUp(self):
        before = color_range.settings()
        self.addCleanup(color_range.set_settings, *before, save=False)

    def test_each_range_shows_its_own_color(self):
        yellow = '#ffee00'
        color_range.set_settings(color_range.SAFE, 0.65, 0.15, save=False)
        self.assertEqual(theme.white_text_safe(yellow).name(),
                         color_range.shown(yellow).name())
        color_range.set_settings(color_range.EVEN, 0.5, 0.1, save=False)
        self.assertEqual(color_range.even_color(yellow, 0.5, 0.1).name(),
                         color_range.shown(yellow).name())

    def test_a_color_given_back_can_be_changed(self):
        color_range.set_settings(color_range.SAFE, 0.65, 0.15, save=False)
        shown = color_range.shown('#ffee00')
        expected = shown.name()
        shown.setNamedColor('#000000')
        self.assertEqual(expected, color_range.shown('#ffee00').name())
        self.assertIsInstance(shown, QtGui.QColor)


if __name__ == '__main__':
    unittest.main()
