"""Moving a child up or down changes only what it has to.

The stage sets a child order right in the comp where no instance is part
of it, so it is not built again. Only the nodes it changed are drawn again, and panels
that do not show a child order leave themselves as they were.
"""
# Builtin
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

# External
from Qt import QtWidgets

# Internal
from nxt import nxt_path
from nxt.nxt_node import INTERNAL_ATTRS
from nxt.session import Session
from nxt_editor import stage_model
from nxt_editor.dockwidgets import code_editor
from nxt_editor.main_window import MainWindow
from nxt_editor.test import test_outliner

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

NODES = {
    '/parent': {'child_order': ['a', 'b', 'c']},
    '/parent/a': {'code': ['x = 1']},
    '/parent/b': {'code': ['x = 2']},
    '/parent/c': {'code': ['x = 3']},
    '/other': {'code': ['y = 1']},
    '/source': {'child_order': ['x', 'y']},
    '/source/x': {},
    '/source/y': {},
    '/inst': {'instance': '/source'},
    # A child order naming children that are gone, as graphs keep.
    '/stale': {'child_order': ['a', 'b', 'old', 'older', 'c']},
    '/stale/a': {},
    '/stale/b': {},
    '/stale/c': {},
}


class ChildOrder(unittest.TestCase):

    def setUp(self):
        folder = tempfile.mkdtemp(prefix='nxt_child_order_')
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, 'graph.nxt')
        with open(path, 'w') as fp:
            json.dump({'version': '1.17', 'alias': 'graph',
                       'nodes': NODES}, fp)
        self.model = stage_model.StageModel(Session().load_file(path))
        self.addCleanup(self.model.deleteLater)
        self.model.comp_layer
        # Quick by how long its last comp took, so a stale comp would be
        # built again.
        self.model._comp_seconds = stage_model.QUICK_COMP_SECONDS / 10

    def children(self, path):
        return self.model.get_node_child_order(path)

    def test_it_keeps_the_comp_exact_and_builds_nothing_again(self):
        self.model.set_node_child_order('/parent', ['c', 'a', 'b'])
        self.assertTrue(self.model.comp_is_exact)
        self.assertFalse(self.model.stale_comp_timer.isActive())
        self.assertEqual(self.children('/parent')[:3], ['c', 'a', 'b'])

    def test_undo_and_redo_keep_it_exact(self):
        self.model.set_node_child_order('/parent', ['c', 'a', 'b'])
        self.model.undo()
        self.assertTrue(self.model.comp_is_exact)
        self.assertEqual(self.children('/parent')[:3], ['a', 'b', 'c'])
        self.model.redo()
        self.assertTrue(self.model.comp_is_exact)
        self.assertFalse(self.model.stale_comp_timer.isActive())

    def test_the_comp_change_names_the_nodes_it_changed(self):
        said = []
        self.model.comp_layer_changed.connect(said.append)
        self.model.set_node_child_order('/parent', ['c', 'a', 'b'])
        self.assertTrue(said)
        self.assertIn('/parent', said[-1])
        self.assertNotIn('/other', said[-1])

    def shown(self, path):
        return [nxt_path.node_name_from_node_path(child) for child in
                self.model.get_children(path, ordered=True)]

    def test_each_move_passes_one_child_shown(self):
        self.model.reorder_child_nodes(['/stale/b'], 1)
        self.assertEqual(self.shown('/stale'), ['a', 'c', 'b'])
        self.model.reorder_child_nodes(['/stale/b'], -1)
        self.assertEqual(self.shown('/stale'), ['a', 'b', 'c'])

    def test_the_gone_names_stay_where_they_were(self):
        self.model.reorder_child_nodes(['/stale/b'], 1)
        self.assertEqual(self.children('/stale'),
                         ['a', 'c', 'old', 'older', 'b'])

    def built_again_after(self, path, order):
        self.model.set_node_child_order(path, order)
        self.assertFalse(self.model.comp_is_exact)
        self.assertTrue(self.model.stale_comp_timer.isActive())

    def test_a_node_something_instances_is_built_again(self):
        self.built_again_after('/source', ['y', 'x'])

    def test_an_instance_is_built_again(self):
        self.built_again_after('/inst', ['y', 'x'])

    def test_a_proxy_is_built_again(self):
        self.built_again_after('/inst/x', ['a'])

    def test_other_edits_still_mark_it_for_building_again(self):
        self.model.set_node_code_lines('/parent/a', ['x = 9'])
        self.assertFalse(self.model.comp_is_exact)
        self.assertTrue(self.model.stale_comp_timer.isActive())


class KeepUnseenNames(unittest.TestCase):

    def test_shown_children_take_their_new_order(self):
        self.assertEqual(stage_model.keep_unseen_names(
            ['a', 'gone', 'b', 'c'], ['c', 'a', 'b']),
            ['c', 'gone', 'a', 'b'])

    def test_children_not_named_yet_go_at_the_end(self):
        self.assertEqual(stage_model.keep_unseen_names(
            ['a', 'gone', 'b'], ['b', 'new', 'a']),
            ['b', 'gone', 'new', 'a'])


class OutlinerReordersInPlace(test_outliner.WindowCase):

    def setUp(self):
        super(OutlinerReordersInPlace, self).setUp()
        self.window_action(self.win.app_actions.outliner_action, True)
        self.outliner = self.win.outliner
        self.model = self.win.model

    def rows(self, path):
        item = self.outliner.items[path]
        return [item.child(i).text(0) for i in range(item.childCount())]

    def test_a_moved_child_moves_its_row_and_keeps_the_rest(self):
        rig = self.outliner.items['/build/rig']
        rig.setExpanded(False)
        with mock.patch.object(self.outliner, 'rebuild') as rebuild:
            self.model.reorder_child_nodes(['/build/export'], -1)
            app.processEvents()
        rebuild.assert_not_called()
        self.assertEqual(self.rows('/build'), ['export', 'rig'])
        self.assertIs(self.outliner.items['/build/rig'], rig)
        self.assertFalse(rig.isExpanded())

    def test_a_new_child_builds_the_tree_again(self):
        self.model.add_node(name='extra', parent_path='/build')
        for _ in range(5):
            app.processEvents()
        self.assertIn('extra', self.rows('/build'))


class CodeEditorLeavesItself(unittest.TestCase):

    def editor(self):
        editor = mock.Mock()
        editor.NOT_IN_CODE = code_editor.CodeEditor.NOT_IN_CODE
        return editor

    def attr(self, name):
        return nxt_path.make_attr_path('/parent', name)

    def test_a_child_order_alone_leaves_it(self):
        editor = self.editor()
        code_editor.CodeEditor.on_attrs_changed(
            editor, (self.attr(INTERNAL_ATTRS.CHILD_ORDER),))
        editor.update_editor.assert_not_called()
        editor.set_represented_node.assert_not_called()

    def test_any_other_attribute_shows_the_node_again(self):
        editor = self.editor()
        paths = (self.attr(INTERNAL_ATTRS.CHILD_ORDER), self.attr('v'))
        code_editor.CodeEditor.on_attrs_changed(editor, paths)
        editor.update_editor.assert_called_once_with(paths)
        editor.set_represented_node.assert_called_once_with()


class TargetColorAfterAComp(unittest.TestCase):

    def window(self, color):
        model = types.SimpleNamespace(display_layer='top',
                                      get_layer_color=lambda layer: color)
        window = mock.Mock(model=model)
        window._target_color_shown = (model, '#112233')
        return window

    def test_the_same_color_styles_nothing(self):
        window = self.window('#112233')
        MainWindow.comp_target_color(window, ['/parent'])
        window.update_target_color.assert_not_called()

    def test_a_new_color_styles_the_panels(self):
        window = self.window('#445566')
        MainWindow.comp_target_color(window, ['/parent'])
        window.update_target_color.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
