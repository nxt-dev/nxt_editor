"""Line breakpoints in the code editor: click a line number and the node's
code stops there when it runs. The build's own controls carry on from
there: Play to the next breakpoint, Step a line, Stop.

Run both as standalone runs a node, on a thread of its own, and as a host
does, on the main thread.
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
from nxt import nxt_path
from nxt_editor import user_dir
from nxt_editor.dockwidgets import outliner as outliner_module
from nxt_editor.stage_model import LINE_BREAKS, LINE_SKIPS

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

# Imported after the application exists, because building the main window
# touches widgets.
from nxt_editor.main_window import MainWindow  # noqa: E402

FIRST = '/first'
SECOND = '/second'
# Not in the build: its code calls HOOK part way through, as code that lets
# the UI update would, see test_a_breakpoint_set_in_the_node_running_counts.
HOOKED = '/hooked'
HOOK_CODE = ['STAGE.ran.append(1)',
             "__import__('{}', fromlist=['HOOK']).HOOK()".format(__name__),
             'STAGE.ran.append(2)',
             'STAGE.ran.append(3)']


def HOOK():
    pass
CODE = ['STAGE.ran.append(1)',
        'value = 10',
        'STAGE.ran.append(value)',
        'STAGE.ran.append(3)']


class GraphWindow(unittest.TestCase):
    """The editor, open on a graph of two nodes."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='nxt_editor_line_breaks_')
        cls.graph = os.path.join(cls.folder, 'breaks.nxt').replace(os.sep,
                                                                  '/')
        with open(cls.graph, 'w') as fp:
            json.dump({'version': '1.17', 'alias': 'breaks',
                       'nodes': {'/': {'code': ['STAGE.ran = []']},
                                 FIRST: {'start_point': True, 'code': CODE},
                                 SECOND: {'execute_in': FIRST,
                                          'code': ['STAGE.ran.append(4)']},
                                 HOOKED: {'code': HOOK_CODE}}},
                      fp)
        cls.win = MainWindow(filepath=cls.graph)
        cls.win.resize(1200, 800)
        cls.win.show()
        cls.ce = cls.win.code_editor
        cls.editor = cls.ce.editor
        cls.model = cls.ce.stage_model
        cls.model.set_selection([FIRST])
        cls.win.resizeDocks([cls.ce], [400], QtCore.Qt.Vertical)
        app.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.model.undo_stack.clear()
        cls.win.close()
        # Gone before Python goes, so nothing is left for Qt to take down
        # in the wrong order at exit.
        cls.win.deleteLater()
        app.processEvents()
        cls.win = None
        shutil.rmtree(cls.folder, True)

    def setUp(self):
        self.model.clear_code_points()
        self.model.undo_stack.clear()
        self.addCleanup(self.forget)
        # A test that stopped in another node left the editor on it.
        self.model.set_selection([FIRST])
        self.model.node_focus = FIRST
        app.processEvents()

    def forget(self):
        path = self.model.top_layer.real_path
        for prefs in (user_dir.line_skippoints, user_dir.line_breakpoints):
            if path in prefs:
                prefs.pop(path)


class LineBreakpoints(GraphWindow):
    standalone = True

    def setUp(self):
        super(LineBreakpoints, self).setUp()
        self.model.is_standalone = self.standalone
        self.addCleanup(self.finish)

    def finish(self):
        if self.model.executing:
            self.model.stop_build()
            self.model.resume_build()

    def run_build(self, *controls, **kwargs):
        """Run the build. Each time the code stops at a line, what it shows
        is kept in self.stops and the next control is pressed, as a button
        would be. Returns once the build is done, or waits before a node.

        :param start: what starts it, the build run whole if not given
        """
        start = kwargs.get('start') or (
            lambda: self.model.execute_nodes([FIRST, SECOND]))
        controls = list(controls)
        self.stops = []

        def paused(node_path, line):
            if not node_path:
                return
            self.stops.append((node_path, line, list(self.ran()),
                               self.editor.paused_row,
                               self.model.build_paused))
            if self.on_stop:
                self.on_stop(self.model.paused_at)
            control = controls.pop(0) if controls else self.model.stop_build
            QtCore.QTimer.singleShot(0, control)

        self.model.line_paused.connect(paused)
        try:
            start()
        finally:
            self.model.line_paused.disconnect(paused)
        app.processEvents()

    on_stop = None

    def ran(self):
        runtime = self.model.current_rt_layer
        world = runtime and runtime.lookup(nxt_path.WORLD)
        return getattr(world, 'ran', None)

    def row_y(self, row):
        block = self.editor.document().findBlockByNumber(row)
        geometry = self.editor.blockBoundingGeometry(block).translated(
            self.editor.contentOffset())
        return int(geometry.center().y())

    def test_clicking_a_line_number_puts_a_breakpoint_on_it(self):
        bar = self.editor.number_bar
        QTest.mouseClick(bar, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
                         QtCore.QPoint(4, self.row_y(2)))
        self.assertEqual([3], self.model.get_code_points(LINE_BREAKS,
                                                         FIRST))
        self.assertEqual({2}, self.editor.line_break_rows)

    def test_it_stops_at_the_line_and_shows_it(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [3])
        self.values = []
        self.on_stop = lambda paused: self.values.append(
            dict(paused.variables())['Graph']['value'])
        self.run_build(self.model.resume_build)
        # Stopped before line 3 ran, showing its row, the build paused.
        self.assertEqual([(FIRST, 3, [1], 2, True)], self.stops)
        self.assertEqual([10], self.values)

    def test_variables_shows_the_values_there(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [3])
        view = self.win.variables_view
        view.hide()
        seen = {}

        def look(paused):
            seen['shown'] = view.isVisible()
            seen['where'] = view.where_label.text()
            graph = view.tree.topLevelItem(0)
            values = {graph.child(i).text(0): graph.child(i)
                      for i in range(graph.childCount())}
            seen['value'] = values['value'].text(2)
            stage = values['STAGE']
            stage.setExpanded(True)
            seen['in STAGE'] = [stage.child(i).text(0)
                                for i in range(stage.childCount())]
            view.expression.setText('value * 2')
            view.evaluate()
            seen['evaluated'] = view.tree.topLevelItem(0).text(2)

        self.on_stop = look
        self.run_build(self.model.resume_build)
        self.assertTrue(seen['shown'])
        self.assertEqual('Stopped at line 3 of /first', seen['where'])
        self.assertEqual('10', seen['value'])
        self.assertIn('ran', seen['in STAGE'])
        self.assertEqual('20', seen['evaluated'])
        # Once the build goes on there is nothing to show.
        self.assertEqual(0, view.tree.topLevelItemCount())

    def test_play_carries_on_to_the_end(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [3])
        self.run_build(self.model.resume_build)
        self.assertFalse(self.model.executing)
        self.assertEqual([1, 10, 3, 4], self.ran())
        self.assertIsNone(self.editor.paused_row)

    def test_step_past_the_last_line_waits_before_the_next_node(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [3])
        self.run_build(self.model.step_build, self.model.step_build)
        self.assertEqual([(FIRST, 3), (FIRST, 4)],
                         [stop[:2] for stop in self.stops])
        self.assertIsNone(self.model.paused_at)
        self.assertTrue(self.model.executing)
        self.assertTrue(self.model.build_paused)
        self.assertEqual([1, 10, 3], self.ran())
        # Step now goes a node at a time.
        self.run_build(start=self.model.step_build)
        self.assertEqual([], self.stops)
        self.assertEqual([1, 10, 3, 4], self.ran())
        self.assertFalse(self.model.executing)

    def test_stepping_nodes_stops_at_a_breakpoint_in_one(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [4])
        self.model.set_code_points(LINE_BREAKS, SECOND, [1])
        self.run_build(self.model.step_build)
        self.run_build(self.model.resume_build, start=self.model.step_build)
        self.assertEqual([(SECOND, 1)], [stop[:2] for stop in self.stops])
        self.assertFalse(self.model.executing)
        self.assertEqual([1, 10, 3, 4], self.ran())

    def test_play_in_a_node_step_ran_runs_to_the_end(self):
        # Play once is enough, not once more after the node.
        self.model.set_code_points(LINE_BREAKS, FIRST, [2])
        self.model.setup_build([FIRST, SECOND])
        self.run_build(self.win.build_view.pause_resume_pressed,
                       start=self.model.step_build)
        self.assertEqual([2], [stop[1] for stop in self.stops])
        self.assertFalse(self.model.executing)
        self.assertEqual([1, 10, 3, 4], self.ran())

    def test_step_out_of_a_node_waits_before_the_next(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [2])
        self.run_build(self.model.step_out)
        self.assertEqual([(FIRST, 2)], [stop[:2] for stop in self.stops])
        self.assertTrue(self.model.executing)
        self.assertTrue(self.model.build_paused)
        self.assertEqual([1, 10, 3], self.ran())
        self.run_build(start=self.model.resume_build)
        self.assertEqual([], self.stops)
        self.assertEqual([1, 10, 3, 4], self.ran())

    def test_step_into_a_node_stops_at_its_first_line(self):
        # Stepping the build a node at a time, Step Into goes into the
        # next node's code.
        self.model.setup_build([FIRST, SECOND])
        self.stops = []
        controls = [self.model.resume_build]

        def paused(node_path, line):
            if node_path:
                self.stops.append((node_path, line))
                QtCore.QTimer.singleShot(0, controls.pop(0))
        self.model.line_paused.connect(paused)
        self.addCleanup(self.model.line_paused.disconnect, paused)
        self.model.step_into()
        self.assertEqual([(FIRST, 1)], self.stops)
        # Play there runs the build on to the end.
        self.assertEqual([1, 10, 3, 4], self.ran())
        self.assertFalse(self.model.executing)

    def step_into_first(self):
        """Step Into the build's first node, from the Build View."""
        self.win.build_view.step_into_pressed()

    def test_step_in_then_out_waits_to_step_nodes_again(self):
        self.run_build(self.model.step_build, self.model.step_out,
                       start=self.step_into_first)
        self.assertEqual([(FIRST, 1), (FIRST, 2)],
                         [stop[:2] for stop in self.stops])
        # Out of the node's code: waiting before the next node, with Play
        # to carry on, as after stepping a node.
        self.assertIsNone(self.model.paused_at)
        self.assertTrue(self.model.executing)
        self.assertTrue(self.model.build_paused)
        self.assertEqual([1, 10, 3], self.ran())
        # Step now runs the next node whole.
        self.run_build(start=self.win.build_view.step_build_pressed)
        self.assertEqual([], self.stops)
        self.assertEqual([1, 10, 3, 4], self.ran())
        self.assertFalse(self.model.executing)

    def test_play_after_stepping_in_and_out_finishes(self):
        self.run_build(self.model.step_out, start=self.step_into_first)
        self.assertTrue(self.model.build_paused)
        self.run_build(start=self.win.build_view.pause_resume_pressed)
        self.assertEqual([], self.stops)
        self.assertFalse(self.model.executing)
        self.assertEqual([1, 10, 3, 4], self.ran())

    def test_a_build_after_stepping_starts_fresh(self):
        self.run_build(self.model.step_build, self.model.step_build,
                       self.model.step_build, self.model.step_build,
                       start=self.step_into_first)
        # Stepped past the end of the first, and the second stepped whole.
        self.assertEqual([(FIRST, 1), (FIRST, 2), (FIRST, 3), (FIRST, 4)],
                         [stop[:2] for stop in self.stops])
        self.run_build(start=self.model.step_build)
        self.assertFalse(self.model.executing)
        self.run_build()
        self.assertEqual([], self.stops)
        self.assertEqual([1, 10, 3, 4], self.ran())
        self.assertFalse(self.model.executing)

    def test_play_after_a_step_off_the_end_runs_to_the_end(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [4])
        self.run_build(self.model.step_build)
        self.run_build(start=self.model.resume_build)
        self.assertEqual([], self.stops)
        self.assertFalse(self.model.executing)
        self.assertEqual([1, 10, 3, 4], self.ran())

    def test_play_after_stepping_runs_the_rest(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [2])
        self.run_build(self.model.step_build, self.model.resume_build)
        self.assertEqual([2, 3], [stop[1] for stop in self.stops])
        self.assertFalse(self.model.executing)
        self.assertEqual([1, 10, 3, 4], self.ran())

    def test_running_again_while_stopped_carries_on(self):
        # Execute Graph's play, or any run, while the code waits at a line.
        self.model.set_code_points(LINE_BREAKS, FIRST, [2])
        self.run_build(self.model.step_build,
                       lambda: self.model.execute_nodes([FIRST, SECOND]))
        self.assertEqual([2, 3], [stop[1] for stop in self.stops])
        self.assertFalse(self.model.executing)
        self.assertEqual([1, 10, 3, 4], self.ran())

    def test_a_breakpoint_set_while_stopped_counts(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [2])

        def add_one_then_play():
            # Set by clicking the line number, as it would be.
            bar = self.editor.number_bar
            QTest.mouseClick(bar, QtCore.Qt.LeftButton,
                             QtCore.Qt.NoModifier,
                             QtCore.QPoint(4, self.row_y(3)))
            self.model.resume_build()
        self.run_build(self.model.step_build, add_one_then_play,
                       self.model.resume_build)
        self.assertEqual([2, 3, 4], [stop[1] for stop in self.stops])
        self.assertEqual([1, 10, 3, 4], self.ran())

    def test_a_breakpoint_set_while_stopped_in_a_later_node_counts(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [2])

        def add_one_then_play():
            self.model.set_code_points(LINE_BREAKS, SECOND, [1])
            self.model.resume_build()
        self.run_build(add_one_then_play, self.model.resume_build)
        self.assertEqual([(FIRST, 2), (SECOND, 1)],
                         [stop[:2] for stop in self.stops])
        self.assertEqual([1, 10, 3], self.stops[1][2])

    def test_a_breakpoint_set_while_running_counts(self):
        # Set as the build goes, with no breakpoint anywhere when it
        # started: from the node after the one running.
        def add_one(index):
            if index == 0:
                self.model.set_code_points(LINE_BREAKS, SECOND, [1])
        self.model.build_idx_changed.connect(add_one)
        self.addCleanup(self.model.build_idx_changed.disconnect, add_one)
        self.run_build(self.model.resume_build)
        self.assertEqual([(SECOND, 1)], [stop[:2] for stop in self.stops])

    def test_a_breakpoint_set_in_the_node_running_counts(self):
        if self.standalone:
            self.skipTest('Run on its own thread, the node is watched from '
                          'the next line only from Python 3.12')
        module = sys.modules[__name__]
        self.addCleanup(setattr, module, 'HOOK', HOOK)
        # A click on a line number, seen while the node lets the UI update.
        module.HOOK = lambda: self.model.set_code_points(LINE_BREAKS, HOOKED,
                                                         [4])
        self.run_build(self.model.resume_build, start=lambda:
                       self.model.execute_nodes([HOOKED]))
        self.assertEqual([(HOOKED, 4, [1, 2])],
                         [stop[:3] for stop in self.stops])
        self.assertFalse(self.model.executing)

    def test_stop_ends_the_build_there(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [3])
        self.run_build(self.model.stop_build)
        self.assertFalse(self.model.executing)
        self.assertEqual([1], self.ran())

    def test_ignore_breakpoints_goes_through(self):
        self.model.set_code_points(LINE_BREAKS, FIRST, [3])
        key = user_dir.USER_PREF.IGNORE_BREAKS
        before = user_dir.user_prefs.get(key, False)
        self.addCleanup(user_dir.user_prefs.__setitem__, key, before)
        user_dir.user_prefs[key] = True
        self.run_build()
        self.assertEqual([], self.stops)
        self.assertEqual([1, 10, 3, 4], self.ran())


class LinePointsShown(GraphWindow):
    """A node with line points has them marked in the graph and the
    Outliner, and they come off from either, or all at once."""

    def setUp(self):
        super(LinePointsShown, self).setUp()
        self.model.set_code_points(LINE_BREAKS, FIRST, [2, 3])
        self.model.set_code_points(LINE_SKIPS, FIRST, [4])
        self.model.set_code_points(LINE_BREAKS, SECOND, [1])
        self.model.undo_stack.clear()
        app.processEvents()

    def test_the_node_in_the_graph_has_them(self):
        graphic = self.win.view.get_node_graphic(FIRST)
        self.assertEqual({LINE_BREAKS: [2, 3], LINE_SKIPS: [4]},
                         graphic.code_points)
        self.assertGreater(graphic.code_points_width(), 0)
        tip = graphic.get_node_tool_tip()
        self.assertIn('Line breakpoints on line(s) 2, 3', tip)
        self.assertIn('Line skip points on line(s) 4', tip)
        self.model.set_code_points(LINE_SKIPS, FIRST, [])
        self.assertEqual({LINE_BREAKS: [2, 3]}, graphic.code_points)

    def test_the_outliner_has_them(self):
        outliner = self.win.outliner
        outliner.show()
        self.addCleanup(outliner.hide)
        app.processEvents()
        item = outliner.items[FIRST]
        # Its start point first, as /first is one.
        self.assertEqual(['start', 'line skip', 'line break'],
                         item.data(0, outliner_module.POINTS_ROLE))
        self.assertIn('Line breakpoints on line(s) 2, 3', item.toolTip(0))
        self.model.clear_code_points([FIRST])
        app.processEvents()
        self.assertEqual(['start'], outliner.items[FIRST].data(
            0, outliner_module.POINTS_ROLE))

    def test_the_node_menu_clears_the_selected_nodes_in_one_undo(self):
        self.model.set_breakpoints([FIRST], value=True)
        self.model.set_skippoints([FIRST], True)
        self.model.undo_stack.clear()
        self.model.set_selection([FIRST])
        menu = self.win.view.node_menu(FIRST)
        clear = self.win.execute_actions.clear_points_action
        self.assertIn(clear, menu.actions())
        clear.trigger()
        self.assertFalse(self.model.get_is_node_breakpoint(FIRST))
        self.assertFalse(self.model.is_node_skippoint(FIRST))
        self.assertEqual([], self.model.get_code_points(LINE_BREAKS, FIRST))
        self.assertEqual([], self.model.get_code_points(LINE_SKIPS, FIRST))
        # Only the selected node.
        self.assertEqual([1], self.model.get_code_points(LINE_BREAKS,
                                                         SECOND))
        self.model.undo_stack.undo()
        self.assertTrue(self.model.get_is_node_breakpoint(FIRST))
        self.assertTrue(self.model.is_node_skippoint(FIRST))
        self.assertEqual([2, 3], self.model.get_code_points(LINE_BREAKS,
                                                            FIRST))
        self.assertEqual([4], self.model.get_code_points(LINE_SKIPS, FIRST))
        self.model.set_breakpoints([FIRST], value=False)
        self.model.set_skippoints([FIRST], False)

    def test_no_clear_on_the_menu_without_any(self):
        self.model.clear_code_points([FIRST])
        self.model.set_selection([FIRST])
        menu = self.win.view.node_menu(FIRST)
        self.assertNotIn(self.win.execute_actions.clear_points_action,
                         menu.actions())

    def line_menu(self, row):
        """The actions of the line number's right click menu on row."""
        bar = self.editor.number_bar
        pos = QtCore.QPoint(4, LineBreakpoints.row_y(self, row))
        shown = []
        with mock.patch.object(QtWidgets.QMenu, 'exec_',
                               lambda menu, *args: shown.append(menu)):
            bar.contextMenuEvent(QtGui.QContextMenuEvent(
                QtGui.QContextMenuEvent.Mouse, pos, bar.mapToGlobal(pos)))
        return shown[0].actions()

    def test_the_line_menu_names_the_line_once_with_marks(self):
        self.ce.update_editor()
        app.processEvents()
        actions = self.line_menu(1)
        header = actions[0]
        self.assertIsInstance(header, QtWidgets.QWidgetAction)
        self.assertEqual('Line 2', header.defaultWidget().text())
        self.assertFalse(header.isEnabled())
        texts = [action.text() for action in actions[1:3]]
        # Line 2 has a breakpoint and no skip point.
        self.assertEqual(['Remove Breakpoint', 'Add Skip Point'], texts)
        for action in actions[1:3]:
            self.assertFalse(action.icon().isNull())
            self.assertNotIn('Line', action.text())
        actions[2].trigger()
        self.assertEqual([2, 4], self.model.get_code_points(LINE_SKIPS,
                                                            FIRST))

    def test_a_breakpoint_on_a_blank_line_stops_at_the_next_with_code(self):
        self.model.clear_code_points()
        app.processEvents()
        self.addCleanup(self.ce.update_editor)
        self.editor.setPlainText('a = 1\n\n    # a note\nb = 2')
        self.assertEqual(3, self.editor.stop_row(1))
        self.assertEqual(3, self.editor.stop_row(2))
        self.assertEqual(0, self.editor.stop_row(0))
        self.editor.setPlainText('a = 1\n')
        self.assertIsNone(self.editor.stop_row(1))

    def test_a_breakpoint_goes_on_the_line_clicked(self):
        self.model.clear_code_points()
        app.processEvents()
        self.addCleanup(self.ce.update_editor)
        # As many rows as the node has lines, the second one blank.
        self.editor.setPlainText('a = 1\n\n\nb = 2')
        self.ce.toggle_line_points(LINE_BREAKS, [1])
        self.assertEqual([2], self.model.get_code_points(LINE_BREAKS, FIRST))

    def test_ctrl_z_in_the_code_editor_undoes_a_breakpoint(self):
        self.model.clear_code_points()
        self.model.undo_stack.clear()
        self.addCleanup(self.ce.update_editor)
        self.ce.update_editor()
        self.ce.toggle_line_points(LINE_BREAKS, [2])
        self.assertEqual([3], self.model.get_code_points(LINE_BREAKS, FIRST))
        self.win.activateWindow()
        self.editor.setFocus()
        app.processEvents()
        QTest.keyClick(self.editor, QtCore.Qt.Key_Z,
                              QtCore.Qt.ControlModifier)
        app.processEvents()
        self.assertEqual([], self.model.get_code_points(LINE_BREAKS, FIRST))
        QTest.keyClick(self.editor, QtCore.Qt.Key_Z,
                              QtCore.Qt.ControlModifier |
                              QtCore.Qt.ShiftModifier)
        app.processEvents()
        self.assertEqual([3], self.model.get_code_points(LINE_BREAKS, FIRST))

    def test_ctrl_z_while_typing_undoes_the_typing(self):
        self.model.clear_code_points()
        self.model.undo_stack.clear()
        self.addCleanup(self.ce.update_editor)
        self.ce.toggle_line_points(LINE_BREAKS, [2])
        self.editor.setReadOnly(False)
        self.addCleanup(self.editor.setReadOnly, True)
        self.editor.setPlainText('a = 1')
        self.editor.setFocus()
        app.processEvents()
        QTest.keyClicks(self.editor, 'b')
        QTest.keyClick(self.editor, QtCore.Qt.Key_Z,
                              QtCore.Qt.ControlModifier)
        app.processEvents()
        self.assertEqual('a = 1', self.editor.toPlainText())
        self.assertEqual([3], self.model.get_code_points(LINE_BREAKS, FIRST))

    def test_clear_all_breakpoints_takes_the_line_ones_too(self):
        self.model.set_breakpoints([SECOND], value=True)
        self.win.execute_actions.clear_breaks_action.trigger()
        self.assertFalse(self.model.get_is_node_breakpoint(SECOND))
        self.assertEqual({}, self.model.get_all_code_points(LINE_BREAKS))
        # The skips stay.
        self.assertEqual({FIRST: [4]},
                         self.model.get_all_code_points(LINE_SKIPS))
        self.model.undo_stack.undo()
        self.assertTrue(self.model.get_is_node_breakpoint(SECOND))
        self.assertEqual([2, 3], self.model.get_code_points(LINE_BREAKS,
                                                            FIRST))
        self.model.set_breakpoints([SECOND], value=False)

    def test_clear_all_skip_points_takes_the_line_ones_too(self):
        self.model.set_skippoints([SECOND], True)
        self.win.execute_actions.clear_skips_action.trigger()
        self.assertFalse(self.model.is_node_skippoint(SECOND))
        self.assertEqual({}, self.model.get_all_code_points(LINE_SKIPS))
        self.assertEqual({FIRST: [2, 3], SECOND: [1]},
                         self.model.get_all_code_points(LINE_BREAKS))
        self.model.undo_stack.undo()
        self.assertTrue(self.model.is_node_skippoint(SECOND))
        self.assertEqual([4], self.model.get_code_points(LINE_SKIPS, FIRST))
        self.model.set_skippoints([SECOND], False)


class LineBreakpointsInAHost(LineBreakpoints):
    """As in Maya: the node runs on the main thread."""
    standalone = False


if __name__ == '__main__':
    unittest.main()
