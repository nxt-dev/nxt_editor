"""The Instance View: a node's instance connections, forwards and back.

It shows what the selected node instances from, back to the first source,
and every node that instances it, and theirs, and nothing else. Follow
Selection shows whichever node is selected, Show Selected shows it on
demand, and Sync Selection selects the nodes picked in it in the graph and
the Outliner too.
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
from nxt_editor import stage_model, user_dir
from nxt_editor.dockwidgets.instance_view import instance_lineage
from nxt_editor.dockwidgets.outliner import PATH_ROLE

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor.main_window import MainWindow  # noqa: E402

GRAPH = {'version': '1.17', 'alias': 'inst', 'nodes': {
    '/base': {}, '/base/child': {},
    '/arm': {'instance': '/base'},
    '/arm_L': {'instance': '/arm'}, '/arm_R': {'instance': '/arm'},
    '/arm_L_twist': {'instance': '/arm_L'},
    '/leg': {'instance': '/base'},
    '/leg/child': {'attrs': {'side': {'value': 'L'}}}, '/loose': {}}}


class InstanceViewCase(unittest.TestCase):

    def setUp(self):
        prefs = (user_dir.USER_PREF.INSTANCE_VIEW_FOLLOW,
                 user_dir.USER_PREF.INSTANCE_VIEW_SYNC)
        saved = {key: (key in user_dir.user_prefs,
                       user_dir.user_prefs.get(key)) for key in prefs}

        def restore():
            for key, (had, value) in saved.items():
                if had:
                    user_dir.user_prefs[key] = value
                elif key in user_dir.user_prefs:
                    user_dir.user_prefs.pop(key)
        self.addCleanup(restore)
        for key in prefs:
            if key in user_dir.user_prefs:
                user_dir.user_prefs.pop(key)
        self.tmp = tempfile.mkdtemp(prefix='nxt_instance_view_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        path = os.path.join(self.tmp, 'inst.nxt')
        with open(path, 'w') as fp:
            json.dump(GRAPH, fp)
        self.win = MainWindow(filepath=path)
        self.win.show()
        app.processEvents()
        self.model = self.win.model
        self.view = self.win.instance_view

    def tearDown(self):
        # Closed, as the editor saves its layout on close and the next
        # window would open with the view showing.
        self.view.hide()
        app.processEvents()
        unsaved = mock.patch.object(stage_model.StageModel,
                                    'get_unsaved_changes', return_value=[])
        with unsaved:
            self.win.close()
            app.processEvents()
        self.win.deleteLater()
        app.processEvents()

    def open_view(self):
        self.view.show()
        app.processEvents()
        self.assertTrue(self.view.isVisible())

    def select(self, paths):
        self.model.set_selection(paths)
        app.processEvents()


class Lineage(InstanceViewCase):

    def test_sources_back_and_instances_forward(self):
        columns, links = instance_lineage(self.model, '/arm')
        self.assertEqual({'/base': -1, '/arm': 0, '/arm_L': 1, '/arm_R': 1,
                          '/arm_L_twist': 2}, dict(columns))
        self.assertEqual(sorted([('/base', '/arm'), ('/arm', '/arm_L'),
                                 ('/arm', '/arm_R'),
                                 ('/arm_L', '/arm_L_twist')]), sorted(links))

    def test_nodes_sharing_a_source_are_not_its_connections(self):
        columns, _ = instance_lineage(self.model, '/arm')
        self.assertNotIn('/leg', columns)
        self.assertNotIn('/loose', columns)

    def test_a_node_with_none_is_shown_alone(self):
        columns, links = instance_lineage(self.model, '/loose')
        self.assertEqual({'/loose': 0}, dict(columns))
        self.assertEqual([], links)


class Showing(InstanceViewCase):

    def test_it_is_off_in_the_default_layout(self):
        # Once shown, the saved layout remembers it like any other dock.
        self.win.reset_layout()
        self.assertFalse(self.view.isVisible())

    def test_it_follows_the_selection(self):
        self.open_view()
        self.select(['/arm'])
        self.assertEqual(['/arm', '/arm_L', '/arm_L_twist', '/arm_R',
                          '/base'], sorted(self.view.items))
        self.select(['/leg'])
        self.assertEqual(['/base', '/leg'], sorted(self.view.items))

    def test_show_selected_when_not_following(self):
        self.open_view()
        self.view.follow_button.setChecked(False)
        self.select(['/arm_R'])
        self.assertEqual([], sorted(self.view.items))
        self.view.show_button.click()
        app.processEvents()
        self.assertEqual(['/arm', '/arm_R', '/base'],
                         sorted(self.view.items))

    def test_the_nodes_carry_their_layer_colors(self):
        self.open_view()
        self.select(['/arm'])
        item = self.view.items['/arm']
        self.assertEqual([self.model.get_layer_color(self.model.top_layer)],
                         item.layer_colors)

    def test_hidden_it_does_no_work(self):
        self.view.hide()
        app.processEvents()
        with mock.patch.object(self.view, 'rebuild') as rebuild:
            self.select(['/arm'])
            app.processEvents()
        rebuild.assert_not_called()
        self.open_view()
        self.assertIn('/arm_L', self.view.items)


class Striped(InstanceViewCase):
    """Proxy nodes, made by an instance with nothing of their own, are
    striped in the graph and the Outliner. An instance, or a node that
    overrides what its instance gives it, looks like any other node."""

    def test_proxies_are_marked_in_the_outliner(self):
        from nxt_editor.dockwidgets.outliner import INSTANCED_ROLE
        rows = self.win.outliner
        rows.show()
        app.processEvents()
        self.assertTrue(rows.items['/arm/child'].data(0, INSTANCED_ROLE))
        for path in ('/arm', '/arm_L_twist', '/leg/child', '/base',
                     '/base/child', '/loose'):
            self.assertFalse(rows.items[path].data(0, INSTANCED_ROLE), path)

    def test_proxies_are_striped_in_the_graph(self):
        view = self.win.view
        self.assertTrue(view.get_node_graphic('/arm/child').is_proxy)
        for path in ('/arm', '/leg/child', '/base/child'):
            self.assertFalse(view.get_node_graphic(path).is_proxy, path)

    def test_the_toolbar_runs_have_icons_and_tooltips(self):
        actions = self.win.execute_actions
        for action in (actions.execute_selected_action,
                       actions.execute_from_action,
                       actions.execute_hierarchy_action):
            self.assertFalse(action.icon().isNull(), action.text())
            self.assertIn(action.text().split()[0], action.toolTip())


class FocusIcon(InstanceViewCase):
    """The node the view is drawn from has a target, and only it."""

    def focused(self):
        return sorted(path for path, item in self.view.items.items()
                      if item.focus)

    def test_the_selected_node_has_it(self):
        self.open_view()
        self.select(['/arm'])
        self.assertEqual(['/arm'], self.focused())
        self.select(['/arm_L'])
        self.assertEqual(['/arm_L'], self.focused())

    def test_show_selected_moves_it(self):
        self.open_view()
        self.view.follow_button.setChecked(False)
        self.select(['/arm'])
        self.view.show_button.click()
        app.processEvents()
        self.assertEqual(['/arm'], self.focused())
        self.select(['/arm_R'])
        self.assertEqual(['/arm'], self.focused())
        self.view.show_button.click()
        app.processEvents()
        self.assertEqual(['/arm_R'], self.focused())

    def test_a_double_click_here_moves_it(self):
        from Qt import QtTest
        self.open_view()
        self.view.follow_button.setChecked(False)
        self.view.set_focus_path('/arm')
        app.processEvents()
        view = self.view.view
        item = self.view.items['/arm_R']
        center = item.mapToScene(item.boundingRect().center())
        QtTest.QTest.mouseDClick(view.viewport(), QtCore.Qt.LeftButton,
                                 QtCore.Qt.NoModifier,
                                 view.mapFromScene(center))
        app.processEvents()
        self.assertEqual('/arm_R', self.view.focus_path)
        self.assertEqual(['/arm_R'], self.focused())
        self.assertIn('drawn from', self.view.items['/arm_R'].toolTip())
        self.assertNotIn('drawn from', self.view.items['/arm'].toolTip())

    def test_the_target_is_drawn(self):
        from nxt_editor.dockwidgets.instance_view import (
            InstanceNodeItem, NODE_WIDTH, NODE_HEIGHT)

        def render(focus):
            item = InstanceNodeItem('/arm', ['#3166e4'], focus=focus)
            image = QtGui.QImage(NODE_WIDTH, NODE_HEIGHT,
                                 QtGui.QImage.Format_ARGB32)
            image.fill(QtCore.Qt.black)
            painter = QtGui.QPainter(image)
            item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
            painter.end()
            return image
        on, off = render(True), render(False)
        # Where the target sits, at the right end of the name.
        x, y = NODE_WIDTH - 17, 6 + 4 + 10
        self.assertNotEqual(on.pixel(x, y), off.pixel(x, y))


class Syncing(InstanceViewCase):

    def pick(self, paths):
        scene = self.view.view.scene()
        scene.clearSelection()
        for path in paths:
            self.view.items[path].setSelected(True)
        app.processEvents()

    def test_off_picking_here_leaves_the_graph_alone(self):
        self.open_view()
        self.select(['/arm'])
        self.pick(['/arm_L'])
        self.assertEqual(['/arm'], self.model.get_selected_nodes())

    def test_on_picking_here_selects_in_the_graph(self):
        self.open_view()
        self.view.sync_button.setChecked(True)
        self.select(['/arm'])
        self.pick(['/arm_L', '/arm_R'])
        self.assertEqual(['/arm_L', '/arm_R'],
                         sorted(self.model.get_selected_nodes()))
        # What is shown stays, rather than following its own selection.
        self.assertEqual('/arm', self.view.focus_path)
        rows = self.win.outliner
        rows.show()
        app.processEvents()
        selected = sorted(item.data(0, PATH_ROLE)
                          for item in rows.tree.selectedItems())
        self.assertEqual(['/arm_L', '/arm_R'], selected)

    def test_picked_nodes_are_framed_and_revealed(self):
        self.open_view()
        rows = self.win.outliner
        rows.show()
        app.processEvents()
        self.view.sync_button.setChecked(True)
        self.select(['/arm'])
        # Hidden in the Outliner: its group closed.
        heading = rows.items['/arm_L_twist'].parent()
        while heading.parent() is not None:
            heading = heading.parent()
        heading.setExpanded(False)
        framed = []
        self.model.frame_items.connect(framed.append)
        self.pick(['/arm_L_twist'])
        self.assertEqual([('/arm_L_twist',)], framed)
        self.assertTrue(heading.isExpanded())

    def test_the_buttons_are_icons_with_tooltips(self):
        for button in (self.view.show_button, self.view.follow_button,
                       self.view.sync_button):
            self.assertEqual('', button.text())
            self.assertFalse(button.icon().isNull())
            self.assertTrue(button.toolTip())

    def test_the_toggles_are_remembered(self):
        self.view.sync_button.setChecked(True)
        self.view.follow_button.setChecked(False)
        self.assertIs(True, user_dir.user_prefs.get(
            user_dir.USER_PREF.INSTANCE_VIEW_SYNC))
        self.assertIs(False, user_dir.user_prefs.get(
            user_dir.USER_PREF.INSTANCE_VIEW_FOLLOW))


class LineMenu(InstanceViewCase):
    """A right click on a line here offers what it does in the graph."""

    def setUp(self):
        super(LineMenu, self).setUp()
        self.open_view()
        self.select(['/arm_L'])

    def link(self, instance):
        return [link for link in self.view.links
                if link.instance_item.node_path == instance][0]

    def menu_texts(self, link):
        return [a.text() for a in self.view.line_menu(link).actions()
                if not a.isSeparator()]

    def trigger(self, link, text):
        menu = self.view.line_menu(link)
        [a for a in menu.actions() if a.text() == text][0].trigger()
        app.processEvents()

    def test_a_click_on_a_line_finds_it(self):
        link = self.link('/arm_L')
        middle = self.view.view.mapFromScene(link.path().pointAtPercent(0.5))
        self.assertIs(link, self.view.view.link_at(middle))

    def test_it_has_break_and_go_to(self):
        self.assertEqual(['Break Connection', 'Go to Source: /arm',
                          'Go to Target: /arm_L'],
                         self.menu_texts(self.link('/arm_L')))

    def test_breaking_removes_the_instance_and_the_view_keeps_up(self):
        self.trigger(self.link('/arm_L_twist'), 'Break Connection')
        self.assertFalse(self.model.get_node_instance_path(
            '/arm_L_twist', self.model.comp_layer))
        self.assertNotIn('/arm_L_twist', self.view.items)
        self.model.undo_stack.undo()
        app.processEvents()
        self.assertIn('/arm_L_twist', self.view.items)

    def test_go_to_selects_the_node(self):
        self.view.follow_button.setChecked(False)
        self.trigger(self.link('/arm_L'), 'Go to Source: /arm')
        self.assertEqual(['/arm'], self.model.selection)


class Framing(InstanceViewCase):
    """Whatever is shown sits in the middle of the view."""

    def assert_centered(self):
        graph = self.view.view
        rect = graph.scene().itemsBoundingRect()
        middle = graph.mapFromScene(rect.center())
        centre = graph.viewport().rect().center()
        self.assertLessEqual(abs(middle.x() - centre.x()), 2)
        self.assertLessEqual(abs(middle.y() - centre.y()), 2)

    def assert_framed(self):
        """As it would be framed now, at the view's size."""
        graph = self.view.view
        shown = graph.transform().m11()
        self.assert_centered()
        graph.frame_all()
        self.assertAlmostEqual(graph.transform().m11(), shown, places=4)

    def test_a_long_lineage_is_centered(self):
        self.open_view()
        self.select(['/arm_L'])
        self.assert_centered()

    def test_a_lone_node_is_centered(self):
        self.open_view()
        self.select(['/loose'])
        self.assert_centered()
        # And after showing a wider one first.
        self.select(['/arm_L_twist'])
        self.select(['/loose'])
        self.assert_centered()

    def test_selected_while_hidden_is_centered_when_shown(self):
        self.view.hide()
        app.processEvents()
        self.select(['/arm_L'])
        # Shown, the dock settles to its size after the view is drawn.
        self.view.show()
        self.win.resize(self.win.width() + 300, self.win.height() + 200)
        app.processEvents()
        self.assertIn('/arm_L_twist', self.view.items)
        self.assert_framed()

    def test_selected_behind_a_tab_is_centered_when_raised(self):
        self.open_view()
        self.select(['/loose'])
        self.win.tabifyDockWidget(self.win.outliner, self.view)
        self.win.outliner.raise_()
        app.processEvents()
        self.select(['/arm_L'])
        self.view.raise_()
        app.processEvents()
        self.assertIn('/arm_L_twist', self.view.items)
        self.assert_framed()

    def test_it_stays_put_once_moved(self):
        # Zoomed by hand, a new size does not frame it again.
        self.open_view()
        self.select(['/arm_L'])
        graph = self.view.view
        graph.wheelEvent(QtGui.QWheelEvent(
            QtCore.QPointF(5, 5), QtCore.QPointF(5, 5), QtCore.QPoint(),
            QtCore.QPoint(0, 120), QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier, QtCore.Qt.NoScrollPhase, False))
        zoom = graph.transform().m11()
        self.win.resize(self.win.width() + 300, self.win.height() + 200)
        app.processEvents()
        self.assertEqual(zoom, graph.transform().m11())


class FrameKeys(InstanceViewCase):
    """The graph's frame keys frame the Instance View while it has focus,
    and leave the graph alone."""

    def setUp(self):
        super(FrameKeys, self).setUp()
        self.open_view()
        self.select(['/arm_L'])
        self.graph = self.view.view
        self.graph.setFocus()
        app.processEvents()
        # Neither key may reach the graph's own framing.
        for name in ('frame_all', 'frame_selection'):
            patcher = mock.patch.object(self.win.view, name)
            self.addCleanup(patcher.stop)
            setattr(self, 'graph_' + name, patcher.start())

    def zoom_in(self):
        self.graph.wheelEvent(QtGui.QWheelEvent(
            QtCore.QPointF(5, 5), QtCore.QPointF(5, 5), QtCore.QPoint(),
            QtCore.QPoint(0, 120), QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier, QtCore.Qt.NoScrollPhase, False))
        self.graph.centerOn(-5000, -5000)

    def press(self, key):
        QTest.keyClick(self.graph, key)
        app.processEvents()

    def middle_of(self, rect):
        return self.graph.mapFromScene(rect.center())

    def assert_in_middle(self, rect):
        middle = self.middle_of(rect)
        centre = self.graph.viewport().rect().center()
        self.assertLessEqual(abs(middle.x() - centre.x()), 2)
        self.assertLessEqual(abs(middle.y() - centre.y()), 2)
        shown = self.graph.mapToScene(
            self.graph.viewport().rect()).boundingRect()
        self.assertTrue(shown.contains(rect))

    def test_a_frames_every_node(self):
        self.zoom_in()
        self.press(QtCore.Qt.Key_A)
        self.assert_in_middle(self.graph.scene().itemsBoundingRect())
        self.graph_frame_all.assert_not_called()

    def test_f_frames_the_nodes_selected_here(self):
        twist = self.view.items['/arm_L_twist']
        self.graph.scene().clearSelection()
        twist.setSelected(True)
        self.zoom_in()
        self.press(QtCore.Qt.Key_F)
        self.assert_in_middle(twist.sceneBoundingRect())
        self.graph_frame_selection.assert_not_called()

    def test_f_with_nothing_selected_frames_every_node(self):
        self.graph.scene().clearSelection()
        self.zoom_in()
        self.press(QtCore.Qt.Key_F)
        self.assert_in_middle(self.graph.scene().itemsBoundingRect())

    def test_a_changed_key_changes_here_too(self):
        action = self.win.view_actions.frame_all_action
        keys = action.shortcuts()
        self.addCleanup(action.setShortcuts, keys)
        action.setShortcut(QtGui.QKeySequence('H'))
        self.zoom_in()
        self.press(QtCore.Qt.Key_A)
        self.assertNotEqual(self.graph.viewport().rect().center(),
                            self.middle_of(
                                self.graph.scene().itemsBoundingRect()))
        self.press(QtCore.Qt.Key_H)
        self.assert_in_middle(self.graph.scene().itemsBoundingRect())


if __name__ == '__main__':
    unittest.main()
