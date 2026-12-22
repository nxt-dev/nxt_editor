"""What a build is running shows while it runs, in a host as well."""
# Builtin
import os
import time
import types
import unittest
from unittest import mock

# External
from Qt import QtCore, QtGui, QtWidgets

# Internal
from nxt_editor import run_progress, stage_model, user_dir
from nxt_editor.dockwidgets import output_log

ORDER = ['/first', '/second', '/third']
LINES = chr(10)


def fake_model(**kwargs):
    values = dict(executing=True, current_build_order=ORDER,
                  last_built_idx=1, build_paused=False, is_standalone=False,
                  _running_node=True)
    values.update(kwargs)
    return types.SimpleNamespace(**values)


class FakeBuild(QtCore.QObject):
    """The parts of a StageModel a run's progress follows, sending what
    the model sends as it runs a build."""
    # An int, as the model's is: a build ending sends its None as 0.
    build_idx_changed = QtCore.Signal(int)
    build_paused_changed = QtCore.Signal(bool)
    executing_changed = QtCore.Signal(bool)
    build_failed = QtCore.Signal(str)
    node_started = QtCore.Signal(str)
    node_finished = QtCore.Signal(str)
    line_paused = QtCore.Signal(str, int)

    def __init__(self):
        super(FakeBuild, self).__init__()
        self.executing = False
        self.build_paused = False
        self.current_build_order = None
        self.last_built_idx = None
        self.build_start_time = time.time()
        self.select_and_frame = mock.Mock()
        self.running = None

    def start(self, order=ORDER, paused=False):
        self.current_build_order = order
        self.last_built_idx = -1
        self.build_paused = paused
        self.executing = True
        self.executing_changed.emit(True)

    def run(self, index):
        """Move on to a node and start running it."""
        self.done()
        self.last_built_idx = index
        self.build_idx_changed.emit(index)
        self.running = self.current_build_order[index]
        self.node_started.emit(self.running)

    def done(self):
        """The node running is done."""
        if self.running:
            self.node_finished.emit(self.running)
            self.running = None

    def finish(self):
        self.done()
        self.last_built_idx = None
        self.build_idx_changed.emit(0)
        self.current_build_order = None
        self.executing = False
        self.executing_changed.emit(False)


class TestRunProgress(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or \
            QtWidgets.QApplication([])

    def setUp(self):
        self.model = FakeBuild()
        self.bar = run_progress.RunProgress()
        self.bar.resize(700, 24)
        self.bar.set_stage_model(self.model)

    def test_it_names_the_node_running_and_where_it_is_in_the_build(self):
        self.model.start()
        self.model.run(1)
        self.assertEqual(self.bar.state, run_progress.RUNNING)
        self.assertEqual((self.bar.number, self.bar.count), (2, 3))
        self.assertEqual(self.bar.node_path, '/second')

    def test_it_shows_from_the_start_not_only_once_a_node_runs(self):
        self.model.start()
        self.assertEqual(self.bar.state, run_progress.RUNNING)
        self.assertEqual((self.bar.number, self.bar.count), (0, 3))

    def test_it_never_changes_size(self):
        before = self.bar.sizeHint(), self.bar.minimumSizeHint()
        self.model.start(['/a', '/a/very/long/path/' * 20, '/b'])
        for index in range(3):
            self.model.run(index)
            self.assertEqual((self.bar.sizeHint(),
                              self.bar.minimumSizeHint()), before)
        self.model.finish()
        self.assertEqual((self.bar.sizeHint(),
                          self.bar.minimumSizeHint()), before)

    def test_the_bar_matches_the_count(self):
        self.model.start()
        self.assertEqual(self.bar.done_fill(), 0.0)
        fills = []
        for index in range(3):
            self.model.run(index)
            fills.append(self.bar.done_fill())
            # Not while the node runs: only when the build goes on.
            self.model.done()
            self.assertEqual(self.bar.done_fill(), fills[-1])
        self.assertEqual(fills, [1 / 3.0, 2 / 3.0, 1.0])
        self.model.finish()
        self.assertEqual(self.bar.done_fill(), 1.0)

    def test_the_bar_stays_where_a_run_stopped(self):
        self.model.start()
        self.model.run(0)
        self.model.finish()
        self.assertEqual(self.bar.state, run_progress.STOPPED)
        self.assertEqual(self.bar.done_fill(), 1 / 3.0)

    def test_the_count_keeps_its_width(self):
        self.assertEqual(run_progress.count_text(3, 12),
                         run_progress.FIGURE_SPACE + '3 of 12')

    # The node -----------------------------------------------------------

    def wait_in(self, code, target):
        """Run code on a thread of its own until target says where it is."""
        import threading
        go = threading.Event()
        thread = threading.Thread(target=exec,
                                  args=(compile(code, '/node', 'exec'),
                                        {'go': go}))
        thread.start()
        try:
            time.sleep(0.1)
            return target()
        finally:
            go.set()
            thread.join()

    def test_the_running_code_is_seen_from_outside_the_node(self):
        code = LINES.join(['a = 1', 'b = 2', 'go.wait(5)', 'c = 3'])
        seen = self.wait_in(code, lambda: [
            (frame.f_code.co_filename, frame.f_lineno)
            for frame in run_progress.node_frames('/node')])
        self.assertEqual(seen[0], ('/node', 3))

    def test_stepping_a_node_is_followed(self):
        # The build is paused before, during and after the node, so only
        # the node ending says it is done.
        self.model.start(paused=True)
        self.model.run(0)
        self.assertEqual(self.bar.shown_state(), run_progress.RUNNING)
        self.model.done()
        self.assertEqual(self.bar.node_state, run_progress.NODE_DONE)
        self.assertFalse(self.bar.tick.isActive())
        self.assertEqual(self.bar.shown_state(), run_progress.PAUSED)

    def test_stopped_at_a_line_it_is_not_looked_at(self):
        self.model.start()
        self.model.run(0)
        self.model.line_paused.emit('/first', 3)
        self.assertFalse(self.bar.tick.isActive())
        self.model.line_paused.emit('', 0)
        self.assertTrue(self.bar.tick.isActive())

    def test_in_a_host_nothing_is_drawn_while_the_node_runs(self):
        # Drawing from inside a host's own work hung and crashed Maya.
        self.model.is_standalone = False
        self.model.start()
        self.model.run(0)
        self.assertFalse(self.bar.tick.isActive())
        self.model.done()
        self.assertEqual(self.bar.node_state, run_progress.NODE_DONE)

    def test_it_says_where_the_code_is(self):
        def frame(filename, line):
            return types.SimpleNamespace(f_code=types.SimpleNamespace(
                co_filename=filename), f_lineno=line)
        here = __file__
        line = 3
        code = open(here).read().splitlines()[line - 1].strip()
        where = run_progress.where_text([frame('/node', 5),
                                         frame(here, line)])
        self.assertEqual(where, '{} {}: {}'.format(
            os.path.basename(here), line, code))
        self.assertEqual(run_progress.where_text(
            [frame('/node', 5)], lambda path, line: 4), 'line 4')
        self.assertEqual(run_progress.where_text([]), '')

    def test_paused_then_running_again(self):
        self.model.start()
        self.model.build_paused_changed.emit(True)
        self.assertEqual(self.bar.state, run_progress.PAUSED)
        self.model.build_paused_changed.emit(False)
        self.assertEqual(self.bar.state, run_progress.RUNNING)

    def test_a_finished_run_says_it_is_done_then_settles(self):
        self.model.start()
        for index in range(3):
            self.model.run(index)
        self.model.finish()
        self.assertEqual(self.bar.state, run_progress.DONE)
        self.assertTrue(self.bar.note.startswith('Done'))
        self.assertTrue(self.bar.hold.isActive())
        self.bar.fade.finished.emit()
        self.assertEqual(self.bar.state, run_progress.IDLE)

    def test_a_run_ended_part_way_says_where_it_stopped(self):
        self.model.start()
        self.model.run(0)
        self.model.finish()
        self.assertEqual(self.bar.state, run_progress.STOPPED)
        self.assertEqual(self.bar.label()[0], 'Stopped at /first')

    def test_a_failed_run_stays_until_the_next_one(self):
        self.model.start()
        self.model.run(1)
        self.model.build_failed.emit('/second')
        self.model.finish()
        self.assertEqual(self.bar.state, run_progress.FAILED)
        self.assertFalse(self.bar.hold.isActive())
        self.model.start()
        self.assertEqual(self.bar.state, run_progress.RUNNING)

    def test_clicking_the_node_selects_and_frames_it(self):
        self.model.start()
        self.model.run(1)
        self.bar.go_to_node()
        self.model.select_and_frame.assert_called_once_with('/second')

    def test_it_can_be_turned_off_and_on_again_live(self):
        pref = user_dir.USER_PREF.RUN_PROGRESS
        before = user_dir.user_prefs.get(pref, None)
        if before is None:
            self.addCleanup(user_dir.user_prefs.pop, pref)
        else:
            self.addCleanup(user_dir.user_prefs.__setitem__, pref, before)
        self.bar.show()
        user_dir.user_prefs[pref] = False
        self.assertFalse(self.bar.isVisible())
        user_dir.user_prefs[pref] = True
        self.assertTrue(self.bar.isVisible())

    def test_turned_off_it_does_not_follow_builds_at_all(self):
        pref = user_dir.USER_PREF.RUN_PROGRESS
        before = user_dir.user_prefs.get(pref, None)
        if before is None:
            self.addCleanup(user_dir.user_prefs.pop, pref)
        else:
            self.addCleanup(user_dir.user_prefs.__setitem__, pref, before)
        user_dir.user_prefs[pref] = False
        self.assertFalse(self.bar._listening)
        self.model.start()
        self.model.run(0)
        self.assertEqual(self.bar.state, run_progress.IDLE)
        self.assertFalse(self.bar.tick.isActive())
        self.model.finish()
        user_dir.user_prefs[pref] = True
        self.model.start()
        self.assertEqual(self.bar.state, run_progress.RUNNING)

    def test_it_draws_every_state(self):
        self.bar.show()
        self.model.start()
        self.model.run(1)
        for state in (run_progress.RUNNING, run_progress.PAUSED,
                      run_progress.DONE, run_progress.STOPPED,
                      run_progress.FAILED):
            self.bar.state = state
            self.bar.grab()


class TestRunTime(unittest.TestCase):
    """How long a run's nodes have taken, after the bar."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or             QtWidgets.QApplication([])

    def setUp(self):
        self.model = FakeBuild()
        self.bar = run_progress.RunProgress()
        self.bar.resize(700, 24)
        self.bar.set_stage_model(self.model)
        self.now = [100.0]
        patcher = mock.patch.object(run_progress.time, 'time',
                                    lambda: self.now[0])
        patcher.start()
        self.addCleanup(patcher.stop)

    def pref(self, value):
        pref = user_dir.USER_PREF.RUN_TIME
        before = user_dir.user_prefs.get(pref, None)
        if before is None:
            self.addCleanup(user_dir.user_prefs.pop, pref)
        else:
            self.addCleanup(user_dir.user_prefs.__setitem__, pref, before)
        user_dir.user_prefs[pref] = value

    def test_it_adds_up_each_node_as_it_ends(self):
        self.model.start()
        self.model.run(0)
        self.now[0] += 2
        self.model.run(1)
        self.assertAlmostEqual(self.bar.node_seconds, 2)
        self.now[0] += 3
        self.model.done()
        self.assertAlmostEqual(self.bar.run_seconds(), 5)

    def test_the_node_running_counts_as_it_goes(self):
        self.model.start()
        self.model.run(0)
        self.now[0] += 1.5
        self.assertAlmostEqual(self.bar.run_seconds(), 1.5)

    def test_time_paused_is_not_counted(self):
        self.model.start()
        self.model.run(0)
        self.now[0] += 1
        self.model.line_paused.emit('/first', 3)
        self.now[0] += 60
        self.assertAlmostEqual(self.bar.run_seconds(), 1)
        self.model.line_paused.emit('', 0)
        self.now[0] += 2
        self.model.done()
        # Between nodes, as when stepping
        self.now[0] += 60
        self.assertAlmostEqual(self.bar.run_seconds(), 3)

    def test_a_new_run_starts_from_nothing(self):
        self.model.start()
        self.model.run(0)
        self.now[0] += 4
        self.model.finish()
        self.assertAlmostEqual(self.bar.run_seconds(), 4)
        self.model.start()
        self.assertEqual(self.bar.run_seconds(), 0)

    def test_the_time_reads_as_a_clock_past_a_minute(self):
        self.assertEqual(run_progress.clock_text(4.24), '4.2 s')
        self.assertEqual(run_progress.clock_text(42), '42 s')
        self.assertEqual(run_progress.clock_text(65), '1:05')
        self.assertEqual(run_progress.clock_text(3725), '1:02:05')

    def test_it_keeps_its_room_as_it_counts(self):
        self.pref(True)
        self.model.start()
        self.model.run(0)
        lefts = set()
        for seconds in (0.1, 9.9, 42, 59, 600, 3599):
            self.bar.node_seconds = seconds
            metrics = QtGui.QFontMetrics(run_progress.theme.font())
            lefts.add(self.bar.after_count(metrics))
        self.assertEqual(len(lefts), 1)

    def test_it_can_be_turned_off_live(self):
        self.pref(True)
        with_time = self.bar.minimumSizeHint().width()
        metrics = QtGui.QFontMetrics(run_progress.theme.font())
        after = self.bar.after_count(metrics)
        self.pref(False)
        self.assertLess(self.bar.minimumSizeHint().width(), with_time)
        self.assertLess(self.bar.after_count(metrics), after)
        self.bar.show()
        self.model.start()
        self.model.run(0)
        self.bar.grab()
        self.model.finish()
        self.assertEqual(self.bar.state, run_progress.STOPPED)

    def test_done_says_how_long_only_when_the_time_is_off(self):
        for shown, note in ((True, 'Done'), (False, 'Done in ')):
            self.pref(shown)
            self.model.start()
            for index in range(3):
                self.model.run(index)
            self.model.finish()
            self.assertTrue(self.bar.note.startswith(note))
            if shown:
                self.assertEqual(self.bar.note, 'Done')
            self.bar.show()
            self.bar.grab()


class TestNodeStartsAndEnds(unittest.TestCase):

    def run_node(self, failed=False, draws=False):
        sent = []
        model = mock.Mock(is_standalone=False, _build_should_stop=False)
        if draws:
            model.process_events.side_effect = lambda: sent.append(
                ('draw', None))
        model.node_started.emit.side_effect = lambda p: sent.append(
            ('started', p))
        model.node_finished.emit.side_effect = lambda p: sent.append(
            ('finished', p))
        model.line_debugger.take_after_node.return_value = None
        thread = mock.Mock(failed=failed, raised_exception=None)
        thread._run.side_effect = lambda: sent.append(('run', None))
        with mock.patch.object(stage_model, 'ExecuteNodeThread',
                               return_value=thread):
            stage_model.StageModel._execute_node(model, '/second')
        return sent

    def test_the_model_says_when_a_node_starts_and_is_done(self):
        # process_events, a Mock, draws nothing here.
        self.assertEqual(self.run_node(), [('started', '/second'),
                                           ('run', None),
                                           ('finished', '/second')])

    def test_a_failed_node_is_done_too(self):
        self.assertIn(('finished', '/second'), self.run_node(failed=True))

    def test_in_a_host_it_is_said_done_before_the_editor_is_drawn(self):
        # Drawn after: the node shows done, not as it started, until the
        # next one starts.
        self.assertEqual(self.run_node(draws=True)[-2:],
                         [('finished', '/second'), ('draw', None)])
        self.assertEqual(self.run_node().count(('finished', '/second')), 1)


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
