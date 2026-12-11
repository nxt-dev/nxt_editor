"""Execute > Save Build State and Load Build State: a build saved part way
through carries on, after loading, from where it stopped. The next build
run, from whichever start point or node, runs in the state loaded, and the
one after that starts fresh again.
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
from nxt.session import Session
from nxt_editor import stage_model

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

NODES = {
    '/first': {'start_point': True,
               'attrs': {'joints': {'value': '[]'}},
               'code': ['self.joints = ["shoulder", "elbow"]',
                        'STAGE.made = {"count": 1}',
                        'global counter',
                        'counter = 5']},
    '/second': {'execute_in': '/first',
                'attrs': {'result': {'value': '0'}},
                'code': ['STAGE.made["count"] += counter',
                         'self.result = STAGE.made["count"]']},
}


class BuildState(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='nxt_editor_build_state_')
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.graph = os.path.join(self.folder, 'rig.nxt')
        with open(self.graph, 'w') as fp:
            json.dump({'version': '1.17', 'alias': 'rig',
                       'nodes': NODES}, fp)
        self.state_path = os.path.join(self.folder, 'rig.nxtstate')
        self.model = self.new_model()

    def new_model(self):
        model = stage_model.StageModel(Session().load_file(self.graph))
        self.addCleanup(model.deleteLater)
        model.comp_layer
        return model

    def run_nodes(self, model, node_paths):
        model.execute_nodes(node_paths)
        while model.is_build_setup():
            app.processEvents()
        return model.current_rt_layer

    def save_after_first(self):
        self.run_nodes(self.model, ['/first'])
        state = self.model.save_build_state(self.state_path)
        self.assertIsNotNone(state)
        self.assertEqual('/first', state.last_node)
        return state

    def test_a_new_session_carries_on_from_a_saved_state(self):
        self.save_after_first()
        # As if nxt were closed and opened again.
        model = self.new_model()
        self.assertIsNotNone(model.load_build_state(self.state_path))
        runtime = self.run_nodes(model, ['/second'])
        self.assertEqual(6, runtime.lookup('/second').result)
        self.assertEqual(['shoulder', 'elbow'],
                         runtime.lookup('/first').joints)

    def test_the_cached_view_shows_the_state_once_loaded(self):
        self.save_after_first()
        model = self.new_model()
        model.load_build_state(self.state_path)
        cached = model.current_rt_layer.cache_layer.lookup('/first')
        self.assertEqual(['shoulder', 'elbow'], cached.joints)

    def test_only_the_next_build_runs_in_the_loaded_state(self):
        self.save_after_first()
        model = self.new_model()
        model.load_build_state(self.state_path)
        self.run_nodes(model, ['/second'])
        # Fresh again: no counter, no STAGE.made.
        with mock.patch.object(stage_model.NxtWarningDialog,
                               'show_message'):
            self.run_nodes(model, ['/second'])
        self.assertIsNone(model.current_rt_layer.cache_layer.lookup(
            '/first'))

    def test_clear_cache_forgets_a_loaded_state(self):
        self.save_after_first()
        model = self.new_model()
        model.load_build_state(self.state_path)
        model.clear_cache()
        self.assertIsNone(model.loaded_build_state)

    def test_nothing_built_is_nothing_to_save(self):
        self.assertFalse(self.model.has_build_state())
        self.assertIsNone(self.model.save_build_state(self.state_path))
        self.assertFalse(os.path.exists(self.state_path))

    def test_a_graph_file_is_not_a_build_state(self):
        self.assertIsNone(self.model.load_build_state(self.graph))
        self.assertIsNone(self.model.loaded_build_state)


if __name__ == '__main__':
    unittest.main()
