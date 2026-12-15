"""What a build is running shows while it runs, in a host as well."""
# Builtin
import types
import unittest
from unittest import mock

# External
from Qt import QtWidgets

# Internal
from nxt_editor import stage_model
from nxt_editor.dockwidgets import output_log

ORDER = ['/first', '/second', '/third']


def fake_model(**kwargs):
    values = dict(executing=True, current_build_order=ORDER,
                  last_built_idx=1, build_paused=False, is_standalone=False,
                  _running_node=True)
    values.update(kwargs)
    return types.SimpleNamespace(**values)


class TestRunningLabel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or \
            QtWidgets.QApplication([])

    def label(self, model):
        log = types.SimpleNamespace(stage_model=model)
        label = output_log.RunningLabel(log)
        label.refresh()
        return label

    def test_it_names_the_node_running_and_where_it_is_in_the_build(self):
        text = self.label(fake_model()).text()
        self.assertIn('Running', text)
        self.assertIn('/second', text)
        self.assertIn('2 of 3', text)

    def test_a_paused_build_says_which_node_it_paused_after(self):
        text = self.label(fake_model(build_paused=True)).text()
        self.assertIn('Paused after', text)
        self.assertIn('/second', text)

    def test_running_is_green_and_paused_is_yellow(self):
        from nxt_editor import colors
        running = self.label(fake_model()).text()
        paused = self.label(fake_model(build_paused=True)).text()
        self.assertIn(colors.START_COLOR.name(), running)
        self.assertIn(colors.PAUSED_LINE_COLOR.name(), paused)

    def test_the_count_comes_before_the_node_and_keeps_its_width(self):
        order = ['/n{}'.format(i) for i in range(12)]
        text = self.label(fake_model(current_build_order=order,
                                     last_built_idx=2)).text()
        self.assertLess(text.index('of 12'), text.index('/n2'))
        self.assertIn(output_log.FIGURE_SPACE + '3 of 12', text)

    def test_it_is_empty_with_no_build(self):
        self.assertEqual(self.label(fake_model(executing=False)).text(), '')
        self.assertEqual(self.label(None).text(), '')

    def test_it_is_empty_before_the_first_node(self):
        self.assertEqual(self.label(fake_model(last_built_idx=-1)).text(), '')

    def test_clicking_the_node_selects_and_frames_it(self):
        model = fake_model(select_and_frame=mock.Mock())
        self.label(model).go_to('/second')
        model.select_and_frame.assert_called_once_with('/second')


class TestHostDrawsBeforeEachNode(unittest.TestCase):

    def test_the_editor_is_drawn_before_a_host_runs_the_node(self):
        calls = []
        model = mock.Mock(is_standalone=False, _build_should_stop=False)
        model.process_events.side_effect = lambda: calls.append('draw')
        model.line_debugger.take_after_node.return_value = None
        thread = mock.Mock(failed=False, raised_exception=None)
        thread._run.side_effect = lambda: calls.append('run')
        with mock.patch.object(stage_model, 'ExecuteNodeThread',
                               return_value=thread):
            stage_model.StageModel._execute_node(model, '/second')
        self.assertEqual(calls[:2], ['draw', 'run'])


class TestLogDrawsBuildLinesInAHost(unittest.TestCase):

    def log(self, model):
        log = mock.Mock(stage_model=model)
        output_log.OutputLog.draw_while_running(log)
        return log.rich_output_textedit.viewport.return_value.repaint

    def test_a_host_running_a_node_draws_the_line_at_once(self):
        self.log(fake_model()).assert_called_once_with()

    def test_standalone_draws_as_usual(self):
        self.log(fake_model(is_standalone=True)).assert_not_called()

    def test_between_nodes_draws_as_usual(self):
        self.log(fake_model(_running_node=False)).assert_not_called()


if __name__ == '__main__':
    unittest.main()
