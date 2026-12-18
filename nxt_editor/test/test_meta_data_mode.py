"""Meta Data mode: node positions and collapse states on the target layer.

Off, as it always has been, moving and collapsing nodes writes to the top
layer. On, from beside the Raw, Resolved and Cached buttons or a layer's
menu, it writes to the target layer's own meta data. The Layer Manager
underlines the layers with meta data for the selection, Delete and Remove
Meta Data from Target Layer take a node's meta data off the target layer
and leave the node, and the graph, the Layer Manager and the Outliner are
outlined, with a pill on the graph naming the mode. An edit marks the
layer unsaved either way.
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
from nxt_editor import backdrops, stage_model, theme
from nxt_editor.dockwidgets.layer_manager import LayerModel

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor.main_window import MainWindow  # noqa: E402
from nxt_editor.test import to_screen  # noqa: E402

BASE = {'version': '1.17', 'alias': 'base',
        'meta_data': {'positions': {'/a': [100.0, 100.0]},
                      'backdrops': {'bd_base': {
                          'pos': [0, 300], 'size': [400, 200],
                          'title': 'Base'}}},
        'nodes': {'/a': {}, '/a/child': {}, '/b': {}}}
TOP = {'version': '1.17', 'alias': 'top', 'references': ['base.nxt'],
       'meta_data': {'positions': {'/b': [400.0, 0.0]}},
       'nodes': {'/c': {}}}


class MetaDataMode(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='nxt_meta_mode_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        for name, data in (('base.nxt', BASE), ('top.nxt', TOP)):
            with open(os.path.join(self.tmp, name), 'w') as handle:
                json.dump(data, handle)
        self.win = MainWindow(filepath=os.path.join(self.tmp, 'top.nxt'))
        self.win.show()
        app.processEvents()
        self.model = self.win.model
        self.view = self.win.view
        self.top = self.model.top_layer
        self.base = self.model.stage._sub_layers[1]
        self.action = self.win.display_actions.meta_data_mode_action
        self.addCleanup(self.close)

    def close(self):
        unsaved = mock.patch.object(stage_model.StageModel,
                                    'get_unsaved_changes', return_value=[])
        with unsaved:
            self.win.close()
        self.win.deleteLater()
        app.processEvents()

    def on_base(self):
        self.model.set_target_layer(self.base.real_path)
        self.action.trigger()
        app.processEvents()
        self.assertTrue(self.model.meta_data_mode)

    def test_off_it_is_as_it_was(self):
        self.model.set_target_layer(self.base.real_path)
        self.model.set_nodes_pos({'/a': [5.0, 5.0]})
        self.assertEqual([5.0, 5.0], self.top.positions['/a'])
        self.assertEqual([100.0, 100.0], self.base.positions['/a'])
        self.assertTrue(self.view.meta_outline.isHidden())

    def test_on_a_move_goes_to_the_target_layer_only(self):
        self.on_base()
        self.model.set_nodes_pos({'/a': [7.0, 8.0]})
        self.assertEqual([7.0, 8.0], self.base.positions['/a'])
        self.assertNotIn('/a', self.top.positions)
        self.assertEqual([7.0, 8.0], self.model.get_node_pos('/a'))
        graphic = self.view.get_node_graphic('/a')
        self.assertEqual((7.0, 8.0), (graphic.pos().x(), graphic.pos().y()))
        # Unsaved, whatever the mode: the star and stripes.
        self.assertIn(self.base.real_path, self.model.effected_layers)
        self.model.undo_stack.undo()
        self.assertEqual([100.0, 100.0], self.base.positions['/a'])
        self.assertEqual([100.0, 100.0], self.model.get_node_pos('/a'))

    def test_on_a_stronger_layers_position_still_wins(self):
        self.on_base()
        self.model.set_nodes_pos({'/b': [1.0, 1.0]})
        self.assertEqual([1.0, 1.0], self.base.positions['/b'])
        self.assertEqual([400.0, 0.0], self.model.get_node_pos('/b'))

    def test_on_collapse_goes_to_the_target_layer(self):
        self.on_base()
        self.model.set_node_collapse(['/a'], True)
        self.assertTrue(self.base.collapse['/a'])
        self.assertNotIn('/a', self.top.collapse)
        self.assertTrue(self.model.get_node_collapse('/a'))

    def test_a_double_click_opens_a_node_collapsed_on_a_lower_layer(self):
        # Collapsed on the base layer, the top layer saying nothing: the
        # graph's double click read the top layer, collapsed it again and
        # only opened it on the second double click.
        self.on_base()
        self.model.set_node_collapse(['/a'], True)
        self.action.trigger()
        app.processEvents()
        self.assertFalse(self.model.meta_data_mode)
        self.assertTrue(self.model.get_node_collapse('/a'))
        self.assertNotIn('/a', self.top.collapse)
        self.view.get_node_graphic('/a').collapse_node()
        self.assertFalse(self.model.get_node_collapse('/a'))

    def test_delete_takes_off_meta_data_and_leaves_the_node(self):
        self.on_base()
        self.model.set_node_collapse(['/a'], True)
        self.model.set_selection(['/a'])
        self.win.node_actions.delete_node_action.trigger()
        app.processEvents()
        self.assertTrue(self.model.node_exists('/a'))
        self.assertNotIn('/a', self.base.positions)
        self.assertNotIn('/a', self.base.collapse)
        self.assertEqual([0.0, 0.0], self.model.get_node_pos('/a'))
        self.model.undo_stack.undo()
        self.assertEqual([100.0, 100.0], self.base.positions['/a'])

    def test_remove_is_on_the_node_menu_only_in_the_mode(self):
        remove = self.win.display_actions.remove_meta_data_action
        self.model.set_selection(['/a'])
        self.assertNotIn(remove, self.view.node_menu('/a').actions())
        self.on_base()
        self.assertIn(remove, self.view.node_menu('/a').actions())

    def test_the_underline_is_the_layers_with_meta_data(self):
        layers = LayerModel(self.model)
        self.model.set_selection(['/b'])
        app.processEvents()
        # Off: the layers with the node.
        self.assertEqual([self.base], layers.layers_with_selected)
        self.on_base()
        # On: the layers with a position for it, the top layer's.
        self.assertEqual([self.top], layers.layers_with_selected)
        self.model.set_nodes_pos({'/b': [2.0, 2.0]})
        self.assertEqual([self.top, self.base], layers.layers_with_selected)

    def test_the_graph_and_panels_are_outlined_with_a_pill(self):
        self.on_base()
        self.assertFalse(self.view.meta_outline.isHidden())
        self.assertIn('base', self.view.meta_outline.text)
        for dock in (self.win.layer_manager, self.win.outliner):
            self.assertFalse(dock.meta_outline.isHidden(), dock)
        self.action.trigger()
        app.processEvents()
        self.assertTrue(self.view.meta_outline.isHidden())
        for dock in (self.win.layer_manager, self.win.outliner):
            self.assertTrue(dock.meta_outline.isHidden(), dock)

    def test_backdrops_are_edited_on_the_target_layer(self):
        self.on_base()
        added = self.model.add_backdrop(backdrops.make([0, 0]))
        self.assertIn(added, backdrops.layer_backdrops(self.base))
        self.assertNotIn(added, backdrops.layer_backdrops(self.top))
        self.model.edit_backdrop('bd_base', title='Renamed')
        self.assertEqual('Renamed', backdrops.layer_backdrops(
            self.base)['bd_base']['title'])
        self.assertNotIn('bd_base', backdrops.layer_backdrops(self.top))
        self.assertIn(self.base.real_path, self.model.effected_layers)
        # Deleting takes the target layer's own off.
        self.model.remove_backdrops(['bd_base', added])
        self.assertEqual({}, backdrops.layer_backdrops(self.base))
        self.assertEqual({}, self.model.get_backdrops())

    def test_off_backdrops_are_edited_on_the_top_layer(self):
        self.model.set_target_layer(self.base.real_path)
        self.model.edit_backdrop('bd_base', title='Renamed')
        self.assertEqual('Renamed', backdrops.layer_backdrops(
            self.top)['bd_base']['title'])
        self.assertEqual('Base', backdrops.layer_backdrops(
            self.base)['bd_base']['title'])

    def meta_menu(self, layer):
        tree = self.win.layer_manager.layer_tree
        menu = QtWidgets.QMenu()
        self.addCleanup(menu.deleteLater)
        sub = tree.add_meta_data_menu(menu, layer, self.model, self.win)
        return {action.text(): action for action in sub.actions()}

    def test_a_layers_menu_removes_only_in_meta_data_mode(self):
        tree = self.win.layer_manager.layer_tree
        menu = QtWidgets.QMenu()
        self.addCleanup(menu.deleteLater)
        sub = tree.add_meta_data_menu(menu, self.base, self.model, self.win)
        self.assertFalse(sub.isEnabled())
        self.on_base()
        sub = tree.add_meta_data_menu(menu, self.base, self.model, self.win)
        self.assertTrue(sub.isEnabled())

    def test_a_layers_menu_removes_the_selections_meta_data(self):
        self.on_base()
        self.model.set_node_collapse(['/a'], True, layer=self.base)
        self.model.set_selection(['/a'])
        items = self.meta_menu(self.base)
        self.assertTrue(items['Remove Selected'].isEnabled())
        items['Remove Selected'].trigger()
        self.assertNotIn('/a', self.base.positions)
        self.assertNotIn('/a', self.base.collapse)
        self.assertIn('bd_base', backdrops.layer_backdrops(self.base))
        self.assertTrue(self.model.node_exists('/a'))
        self.model.undo_stack.undo()
        self.assertEqual([100.0, 100.0], self.base.positions['/a'])
        self.assertTrue(self.base.collapse['/a'])

    def test_a_layers_menu_removes_all_its_meta_data_as_one_undo(self):
        self.on_base()
        items = self.meta_menu(self.base)
        self.assertTrue(items['Remove All'].isEnabled())
        items['Remove All'].trigger()
        self.assertEqual({}, self.base.positions)
        self.assertEqual({}, backdrops.layer_backdrops(self.base))
        self.assertEqual([400.0, 0.0], self.top.positions['/b'])
        self.assertIn(self.base.real_path, self.model.effected_layers)
        self.model.undo_stack.undo()
        self.assertEqual([100.0, 100.0], self.base.positions['/a'])
        self.assertIn('bd_base', backdrops.layer_backdrops(self.base))
        # Nothing to take off: greyed out.
        self.model.set_selection(['/c'])
        self.assertFalse(self.meta_menu(self.base)[
            'Remove Selected'].isEnabled())

    def test_a_selected_backdrop_underlines_its_layers(self):
        layers = LayerModel(self.model)
        self.on_base()
        self.model.set_selection([])
        self.view.select_backdrops(['bd_base'])
        app.processEvents()
        self.assertEqual(('bd_base',), self.model.selected_backdrops)
        self.assertEqual([self.base], layers.layers_with_selected)
        # Edited off the mode, the top layer has its own copy too.
        self.action.trigger()
        self.model.edit_backdrop('bd_base', title='On top')
        self.on_base()
        self.view.select_backdrops(['bd_base'])
        app.processEvents()
        self.assertEqual([self.top, self.base], layers.layers_with_selected)

    def test_localize_puts_what_is_shown_on_a_layer(self):
        self.on_base()
        self.model.set_selection(['/b'])
        self.view.select_backdrops([])
        items = self.meta_menu(self.base)
        self.assertTrue(items['Localize Selected'].isEnabled())
        items['Localize Selected'].trigger()
        # The top layer's position, as the graph shows it.
        self.assertEqual([400.0, 0.0], self.base.positions['/b'])
        self.assertIn(self.base.real_path, self.model.effected_layers)
        # Nothing left to localize: greyed out.
        self.assertFalse(self.meta_menu(self.base)[
            'Localize Selected'].isEnabled())
        self.model.undo_stack.undo()
        self.assertNotIn('/b', self.base.positions)

    def test_a_backdrop_moves_to_another_layer(self):
        # Localize it onto the top layer, then remove it from the base.
        self.on_base()
        self.model.set_selection([])
        self.view.select_backdrops(['bd_base'])
        self.meta_menu(self.top)['Localize Selected'].trigger()
        self.meta_menu(self.base)['Remove Selected'].trigger()
        self.assertIn('bd_base', backdrops.layer_backdrops(self.top))
        self.assertNotIn('bd_base', backdrops.layer_backdrops(self.base))
        self.assertEqual('Base', self.model.get_backdrop('bd_base')['title'])

    def test_delete_on_a_backdrop_takes_off_only_the_layers_own(self):
        # The top layer has its own copy of a backdrop a lower layer made.
        # Delete there leaves the backdrop, as the base layer has it.
        self.model.edit_backdrop('bd_base', title='On top')
        self.on_base()
        self.model.set_target_layer(self.top.real_path)
        self.model.set_selection([])
        self.view.select_backdrops(['bd_base'])
        self.win.node_actions.delete_node_action.trigger()
        app.processEvents()
        self.assertNotIn('bd_base', backdrops.layer_backdrops(self.top))
        self.assertEqual('Base', self.model.get_backdrop('bd_base')['title'])
        # Nothing of it left on the target layer: Delete does nothing.
        self.view.select_backdrops(['bd_base'])
        self.win.node_actions.delete_node_action.trigger()
        self.assertEqual('Base', self.model.get_backdrop('bd_base')['title'])
        self.model.undo_stack.undo()
        self.assertEqual('On top', self.model.get_backdrop('bd_base')['title'])

    def enter_graph(self):
        import importlib
        import Qt
        from Qt import QtCore
        # Qt.py does not list QEnterEvent; the binding has it.
        gui = importlib.import_module(Qt.__binding__ + '.QtGui')
        point = QtCore.QPointF(20, 20)
        QtWidgets.QApplication.sendEvent(
            self.view, gui.QEnterEvent(point, point,
                                       to_screen(self.view, point)))
        app.processEvents()

    def test_the_graph_takes_the_keyboard_so_delete_works_again(self):
        # A layer picked in the Layer Manager has the keyboard. Back on the
        # graph, Delete takes the selection's meta data off it at once.
        self.win.activateWindow()
        self.model.set_selection(['/a'])
        self.on_base()
        tree = self.win.layer_manager.layer_tree
        tree.setFocus()
        app.processEvents()
        self.assertTrue(tree.hasFocus())
        self.enter_graph()
        self.assertTrue(self.view.hasFocus())
        self.win.node_actions.delete_node_action.trigger()
        self.assertNotIn('/a', self.base.positions)
        self.assertTrue(self.model.node_exists('/a'))

    def test_not_from_typing_nor_outside_the_mode(self):
        self.win.activateWindow()
        field = self.win.property_editor.comment_field
        self.on_base()
        field.setFocus()
        app.processEvents()
        self.enter_graph()
        self.assertFalse(self.view.hasFocus())
        self.action.trigger()
        tree = self.win.layer_manager.layer_tree
        tree.setFocus()
        app.processEvents()
        self.enter_graph()
        self.assertFalse(self.view.hasFocus())

    def test_it_is_beside_raw_resolved_and_cached_after_a_line(self):
        toolbar = self.win.findChild(QtWidgets.QToolBar, 'Display Tools')
        actions = toolbar.actions()
        cached = self.win.display_actions.cached_action
        between = actions[actions.index(cached) + 1]
        self.assertTrue(between.isSeparator())
        self.assertEqual(actions.index(cached) + 2,
                         actions.index(self.action))

    def test_on_the_button_is_the_outlines_color(self):
        from Qt import QtCore, QtGui
        icon = self.action.icon()
        size = QtCore.QSize(34, 32)
        image = icon.pixmap(size, QtGui.QIcon.Normal,
                            QtGui.QIcon.On).toImage()
        violet = QtGui.QColor(theme.META_MODE)
        found = [QtGui.QColor(image.pixel(x, y))
                 for x in range(image.width())
                 for y in range(image.height())
                 if QtGui.QColor.fromRgba(image.pixel(x, y)).alpha() == 255]
        self.assertIn(violet.name(), {color.name() for color in found})


if __name__ == '__main__':
    unittest.main()
