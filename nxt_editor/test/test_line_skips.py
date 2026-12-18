"""Line skip points in the code editor: Shift+click a line number, or
Ctrl+Shift+X, and that line of the node's code is left out when it runs.
They stay on their lines as the code is edited, and undo with it.
"""
# Builtin
import json
import os
import shutil
import sys
import tempfile
import unittest

# External
from Qt import QtCore, QtGui, QtWidgets
from Qt.QtTest import QTest

# Internal
from nxt import nxt_path
from nxt_editor import user_dir
from nxt_editor.stage_model import LINE_SKIPS

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

# Imported after the application exists, because building the main window
# touches widgets.
from nxt_editor.main_window import MainWindow  # noqa: E402

NODE = '/node'
CODE = ['STAGE.ran.append(1)',
        'STAGE.ran.append(2)',
        'STAGE.ran.append(3)']


class LineSkips(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='nxt_editor_line_skips_')
        cls.graph = os.path.join(cls.folder, 'skips.nxt').replace(os.sep, '/')
        with open(cls.graph, 'w') as fp:
            json.dump({'version': '1.17', 'alias': 'skips',
                       'nodes': {'/': {'code': ['STAGE.ran = []']},
                                 NODE: {'start_point': True,
                                        'code': CODE}}}, fp)
        cls.win = MainWindow(filepath=cls.graph)
        cls.win.resize(1200, 800)
        cls.win.show()
        cls.ce = cls.win.code_editor
        cls.editor = cls.ce.editor
        cls.model = cls.ce.stage_model
        cls.model.set_selection([NODE])
        cls.win.resizeDocks([cls.ce], [400], QtCore.Qt.Vertical)
        app.processEvents()

    @classmethod
    def tearDownClass(cls):
        # Nothing to ask about saving on the way out.
        cls.model.undo_stack.clear()
        cls.win.close()
        # Gone before Python goes, so nothing is left for Qt to take down
        # in the wrong order at exit.
        cls.win.deleteLater()
        app.processEvents()
        cls.win = None
        shutil.rmtree(cls.folder, True)

    def setUp(self):
        self.ce.exit_editing()
        self.model.set_node_code_lines(NODE, CODE)
        self.model.set_code_points(LINE_SKIPS, NODE, [])
        self.model.undo_stack.clear()
        app.processEvents()
        self.addCleanup(self.forget)

    def forget(self):
        path = self.model.top_layer.real_path
        for prefs in (user_dir.line_skippoints, user_dir.line_breakpoints):
            if path in prefs:
                prefs.pop(path)

    def run_graph(self):
        self.model.execute_nodes([NODE])
        while self.model.is_build_setup():
            app.processEvents()
        return self.model.current_rt_layer.lookup(nxt_path.WORLD).ran

    def row_y(self, row):
        block = self.editor.document().findBlockByNumber(row)
        geometry = self.editor.blockBoundingGeometry(block).translated(
            self.editor.contentOffset())
        return int(geometry.center().y())

    def shift_click_row(self, row):
        bar = self.editor.number_bar
        QTest.mouseClick(bar, QtCore.Qt.LeftButton,
                         QtCore.Qt.ShiftModifier,
                         QtCore.QPoint(bar.width() // 2, self.row_y(row)))
        # Qt keeps the click's Shift as held until the next input says
        # otherwise, which made a key typed in a later test Shift+ that key.
        QTest.mouseMove(bar, QtCore.QPoint(1, 1))
        QTest.keyRelease(bar, QtCore.Qt.Key_Shift)
        app.processEvents()

    def test_shift_click_skips_the_line_when_the_node_runs(self):
        self.shift_click_row(1)
        self.assertEqual([2], self.model.get_code_points(LINE_SKIPS, NODE))
        self.assertEqual({1}, self.editor.line_skip_rows)
        self.assertEqual([1, 3], self.run_graph())

    def test_shift_click_again_runs_it_again(self):
        self.shift_click_row(1)
        self.shift_click_row(1)
        self.assertEqual([], self.model.get_code_points(LINE_SKIPS, NODE))
        self.assertEqual([1, 2, 3], self.run_graph())

    def test_they_are_kept_by_the_graph_file(self):
        self.shift_click_row(0)
        self.assertEqual({NODE: [1]}, user_dir.line_skippoints.get(
            self.model.top_layer.real_path))

    def test_the_shortcut_skips_the_selected_lines(self):
        cursor = self.editor.textCursor()
        cursor.setPosition(0)
        cursor.movePosition(QtGui.QTextCursor.Down,
                            QtGui.QTextCursor.KeepAnchor)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()
        self.ce.ce_actions.toggle_line_skip_action.trigger()
        self.assertEqual([1, 2], self.model.get_code_points(LINE_SKIPS, NODE))
        self.ce.ce_actions.toggle_line_skip_action.trigger()
        self.assertEqual([], self.model.get_code_points(LINE_SKIPS, NODE))

    def test_a_skipped_line_is_dimmed(self):
        self.shift_click_row(2)
        dimmed = self.editor.extra_selection_layers['line_skips']
        self.assertEqual([2], [s.cursor.blockNumber() for s in dimmed])

    def test_code_changed_above_moves_it_with_its_line(self):
        self.model.set_code_points(LINE_SKIPS, NODE, [2])
        self.model.set_node_code_lines(NODE, ['STAGE.ran.append(0)'] + CODE)
        self.assertEqual([3], self.model.get_code_points(LINE_SKIPS, NODE))
        self.model.undo_stack.undo()
        self.assertEqual(CODE, self.model.shown_code_lines(NODE))
        self.assertEqual([2], self.model.get_code_points(LINE_SKIPS, NODE))

    def test_editing_carries_them_and_accepting_keeps_them(self):
        self.model.set_code_points(LINE_SKIPS, NODE, [2])
        self.ce.enter_editing()
        cursor = self.editor.textCursor()
        cursor.setPosition(0)
        cursor.insertText('STAGE.ran.append(0)\n')
        self.assertEqual({2}, self.editor.line_skip_rows)
        # Toggled while editing too, on the line just added.
        self.shift_click_row(0)
        self.ce.accept_edit()
        self.assertEqual([1, 3], self.model.get_code_points(LINE_SKIPS, NODE))
        self.assertEqual([1, 3], self.run_graph())
        # One undo puts back the code and where the points were.
        self.model.undo_stack.undo()
        self.assertEqual(CODE, self.model.shown_code_lines(NODE))
        self.assertEqual([2], self.model.get_code_points(LINE_SKIPS, NODE))

    def test_set_while_editing_they_count_at_once(self):
        # A run, or code stopped at a line, goes by them before the edit is
        # accepted. Cancelling the edit leaves them.
        self.model.set_code_points(LINE_SKIPS, NODE, [2])
        self.ce.enter_editing()
        self.shift_click_row(0)
        self.assertEqual([1, 2], self.model.get_code_points(LINE_SKIPS,
                                                            NODE))
        self.ce.exit_editing()
        self.assertEqual([1, 2], self.model.get_code_points(LINE_SKIPS,
                                                            NODE))
        self.assertEqual({0, 1}, self.editor.line_skip_rows)

    def test_set_while_editing_they_go_on_the_line_as_it_is(self):
        self.ce.enter_editing()
        cursor = self.editor.textCursor()
        cursor.setPosition(0)
        cursor.insertText('STAGE.ran.append(0)\n')
        # The line typed has no line in the code as it is, the one under
        # it is its line 1.
        self.shift_click_row(0)
        self.shift_click_row(1)
        self.assertEqual([1], self.model.get_code_points(LINE_SKIPS, NODE))
        self.ce.accept_edit()
        self.assertEqual([1, 2], self.model.get_code_points(LINE_SKIPS,
                                                            NODE))


if __name__ == '__main__':
    unittest.main()
