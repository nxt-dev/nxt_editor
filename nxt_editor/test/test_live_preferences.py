"""A preference shows the moment it is set, in the editor that is open.

The preference files say when a value changes, and what uses one takes
it again then, rather than when the editor or a graph next opens.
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
from Qt import QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

# Internal
from nxt_editor import node_graphics_item, stage_model, user_dir  # noqa: E402
from nxt_editor.main_window import MainWindow  # noqa: E402

PREF = user_dir.USER_PREF


class PrefFileSays(unittest.TestCase):

    def setUp(self):
        folder = tempfile.mkdtemp(prefix='nxt_prefs_')
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        self.prefs = user_dir.JsonPref(os.path.join(folder, 'prefs.json'))
        self.heard = []
        self.prefs.signals.changed.connect(self.heard.append)

    def test_a_new_value_is_announced(self):
        self.prefs['size'] = 3
        self.assertEqual(['size'], self.heard)

    def test_the_same_value_again_is_not(self):
        self.prefs['size'] = 3
        self.prefs['size'] = 3
        self.assertEqual(['size'], self.heard)

    def test_a_removed_one_is(self):
        self.prefs['size'] = 3
        self.prefs.pop('size')
        self.assertEqual(['size', 'size'], self.heard)


class OpenEditor(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='nxt_live_')
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        graph = os.path.join(self.folder, 'graph.nxt')
        with open(graph, 'w') as handle:
            json.dump({'version': '1.17', 'alias': 'graph',
                       'nodes': {'/node': {}}}, handle)
        self.win = MainWindow(filepath=graph)
        self.win.show()
        app.processEvents()

    def tearDown(self):
        with mock.patch.object(stage_model.StageModel,
                               'get_unsaved_changes', return_value=[]):
            self.win.close()
            app.processEvents()
        self.win.deleteLater()
        app.processEvents()

    def set(self, key, value):
        """Set a preference, and put back what it was after the test."""
        before = user_dir.user_prefs.get(key, None)
        if before is None:
            self.addCleanup(user_dir.user_prefs.pop, key)
        else:
            self.addCleanup(user_dir.user_prefs.__setitem__, key, before)
        user_dir.user_prefs[key] = value
        app.processEvents()

    def test_the_frame_rate_shows_and_hides(self):
        view = self.win.view
        self.set(PREF.FPS, False)
        self.assertFalse(view.fps_label.isVisible())
        self.assertFalse(view.once_sec_timer.isActive())
        self.set(PREF.FPS, True)
        self.assertTrue(view.fps_label.isVisible())
        self.assertTrue(view.once_sec_timer.isActive())

    def test_simple_drawing_takes_the_new_zoom(self):
        self.set(PREF.LOD, 0.75)
        self.assertEqual(0.75, node_graphics_item.MIN_LOD)

    def test_animation_follows_in_the_open_graph(self):
        self.set(PREF.ANIMATION, True)
        self.assertTrue(self.win.view.do_animations)
        self.set(PREF.ANIMATION, False)
        self.assertFalse(self.win.view.do_animations)

    def test_the_layer_indent_follows(self):
        self.set(PREF.LAYER_TABLE, False)
        self.set(PREF.TREE_INDENT, 37)
        tree = self.win.layer_manager.layer_tree
        self.assertEqual(37, tree.indentation())
        self.set(PREF.LAYER_TABLE, True)
        self.assertEqual(0, tree.indentation())


if __name__ == '__main__':
    unittest.main()
