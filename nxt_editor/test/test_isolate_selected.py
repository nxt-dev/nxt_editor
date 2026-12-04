"""Isolate Selected shows only the selected nodes and their hierarchy.

It is in the graph's and the Outliner's right click menu, the View menu,
and on I in the graph. The selected nodes stay in sight with the nodes
under them and the parents they are in, which keep them where they are.
The rest of the graph, the lines to it and the backdrops are hidden until
it is chosen again. Only the graph's view changes: no layer is hidden, the
comp is the same, and nothing is saved.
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

# Internal
from nxt_editor import stage_model

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor.main_window import MainWindow  # noqa: E402

GRAPH = {
    'version': '1.17', 'alias': 'isolate',
    'meta_data': {'backdrops': {'bd': {
        'pos': [0, 300], 'size': [400, 200], 'title': 'Around'}}},
    'nodes': {
        '/rig': {},
        '/rig/arm': {'attrs': {'side': {'value': 'L'}}},
        '/rig/arm/hand': {},
        '/rig/leg': {'instance': '/rig/arm'},
        '/other': {'execute_in': '/rig'},
    }}


class IsolateSelected(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='nxt_isolate_')
        path = os.path.join(cls.tmp, 'isolate.nxt')
        with open(path, 'w') as handle:
            json.dump(GRAPH, handle)
        cls.win = MainWindow(filepath=path)
        cls.win.show()
        app.processEvents()
        cls.model = cls.win.model
        cls.view = cls.win.get_current_view()
        cls.action = cls.win.view_actions.isolate_action

    @classmethod
    def tearDownClass(cls):
        unsaved = mock.patch.object(stage_model.StageModel,
                                    'get_unsaved_changes', return_value=[])
        with unsaved:
            cls.win.close()
        cls.win = None
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.model.set_selection(['/rig/arm'])
        app.processEvents()
        self.addCleanup(self.stop)

    def stop(self):
        if self.view.isolating:
            self.action.trigger()
            app.processEvents()

    def shown(self, path):
        return self.view.get_node_graphic(path).isVisible()

    def isolate(self):
        self.action.trigger()
        app.processEvents()

    def test_it_is_on_i_and_in_the_right_click_menu(self):
        self.assertEqual('I', self.action.shortcut().toString())
        self.assertIn(self.action, self.view.actions())
        self.assertIn(self.action, self.view.node_menu('/rig/arm').actions())

    def test_the_selection_and_its_hierarchy_stay_in_sight(self):
        self.isolate()
        self.assertTrue(self.view.isolating)
        self.assertTrue(self.action.isChecked())
        for path in ('/rig', '/rig/arm', '/rig/arm/hand'):
            self.assertTrue(self.shown(path), path)
        for path in ('/rig/leg', '/other'):
            self.assertFalse(self.shown(path), path)
        self.assertFalse(self.view.get_backdrop_graphic('bd').isVisible())
        lines = [line for line in self.view._connection_graphics
                 if '/other' in (line.src_node_path, line.tgt_node_path)]
        self.assertTrue(lines)
        self.assertFalse(any(line.isVisible() for line in lines))

    def test_it_says_nothing_on_the_graph(self):
        self.view.status_label.clear()
        self.isolate()
        self.assertEqual('', self.view.status_label.text())
        self.isolate()
        self.assertEqual('', self.view.status_label.text())

    def test_choosing_it_again_shows_everything(self):
        self.isolate()
        self.isolate()
        self.assertFalse(self.view.isolating)
        self.assertFalse(self.action.isChecked())
        for path in GRAPH['nodes']:
            self.assertTrue(self.shown(path), path)
        self.assertTrue(self.view.get_backdrop_graphic('bd').isVisible())

    def test_only_the_view_changes(self):
        comp = sorted(self.model.comp_layer._nodes_path_as_key)
        self.isolate()
        self.assertEqual(comp, sorted(self.model.comp_layer._nodes_path_as_key))
        self.assertFalse(self.model.hidden_layer_paths())
        self.assertFalse(self.model.hidden_nodes())
        self.assertFalse(self.model.get_unsaved_changes())

    def test_a_node_made_while_isolating_is_shown(self):
        self.isolate()
        made = self.model.add_node(name='made', parent_path='/rig/arm')
        app.processEvents()
        path = made[0] if isinstance(made, (list, tuple)) else made
        self.addCleanup(self.model.undo_stack.undo)
        self.assertTrue(self.shown(path), path)

    def test_nothing_selected_isolates_nothing(self):
        self.model.set_selection([])
        self.isolate()
        self.assertFalse(self.view.isolating)
        self.assertFalse(self.action.isChecked())
        self.assertTrue(self.shown('/other'))


if __name__ == '__main__':
    unittest.main()
