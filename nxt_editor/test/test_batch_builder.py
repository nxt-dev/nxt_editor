"""Execute > Batch Build builds a list of graphs one after another.

Each graph is executed in a new scene of the host, and the scene saved to
one folder under the graph's name. A graph that fails is reported and the
next one is built. With no host the graphs are only executed.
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

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor import batch_build, batch_builder, user_dir  # noqa: E402
from nxt_editor.dialogs import NxtConfirmDialog  # noqa: E402
from nxt_editor.integration import hosts  # noqa: E402


class FakeHost(hosts.Host):
    """A host that writes down what it is asked."""
    key = 'fake'
    name = 'Fake'
    has_scenes = True
    scene_extension = '.scene'

    def __init__(self, is_modified=False):
        super(FakeHost, self).__init__(None)
        self.calls = []
        self.is_modified = is_modified

    def scene_modified(self):
        return self.is_modified

    def new_scene(self, path=None):
        self.calls.append('new')

    def save_scene(self, path):
        self.calls.append(path)
        with open(path, 'w') as fp:
            fp.write('scene')


class Level(hosts.Unreal):
    """Unreal, writing down the levels it is asked to make and save."""

    def __init__(self):
        super(Level, self).__init__(None)
        self.calls = []

    def scene_modified(self):
        return False

    def new_scene(self, path=None):
        self.calls.append(('new', path))

    def save_scene(self, path):
        self.calls.append(('save', path))


class Clickable(QtWidgets.QWidget):
    """A window of its own that counts the clicks reaching it."""

    def __init__(self):
        super(Clickable, self).__init__()
        self.pressed = 0

    def mousePressEvent(self, event):
        self.pressed += 1

    def press(self):
        point = QtCore.QPointF(2, 2)
        event = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonPress, point, point,
            QtCore.Qt.LeftButton, QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(self, event)


class Base(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='nxt_batch_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.out = os.path.join(self.tmp, 'out').replace(os.sep, '/')
        self.ran = os.path.join(self.tmp, 'ran.txt')

    def graph(self, name, code=None, folder=None):
        """Write a graph that adds its name to a file as it runs."""
        folder = folder or self.tmp
        if not os.path.isdir(folder):
            os.makedirs(folder)
        if code is None:
            code = ['with open({!r}, "a") as fp:'.format(self.ran),
                    '    fp.write("${name} ")']
        data = {'version': '1.17', 'alias': name,
                'nodes': {'/make': {'start_point': True, 'code': code,
                                    'attrs': {'name': {'value': name}}}}}
        path = os.path.join(folder, name + '.nxt').replace(os.sep, '/')
        with open(path, 'w') as fp:
            json.dump(data, fp)
        return path

    def what_ran(self):
        if not os.path.isfile(self.ran):
            return []
        with open(self.ran) as fp:
            return fp.read().split()


class Building(Base):

    def test_each_graph_is_built_in_a_new_scene_and_saved(self):
        scenes = FakeHost()
        paths = [self.graph('arm'), self.graph('leg')]
        results = batch_build.build_graphs(paths, self.out, host=scenes)
        self.assertEqual(self.what_ran(), ['arm', 'leg'])
        self.assertEqual(scenes.calls,
                         ['new', self.out + '/arm.scene',
                          'new', self.out + '/leg.scene'])
        self.assertEqual([result.scene for result in results],
                         [self.out + '/arm.scene', self.out + '/leg.scene'])
        self.assertTrue(all(result.built for result in results))
        self.assertTrue(os.path.isfile(results[1].scene))

    def test_a_graph_that_fails_does_not_stop_the_rest(self):
        scenes = FakeHost()
        paths = [self.graph('arm'),
                 self.graph('bad', code=['raise ValueError("no joints")']),
                 self.graph('leg')]
        results = batch_build.build_graphs(paths, self.out, host=scenes)
        self.assertEqual([result.built for result in results],
                         [True, False, True])
        self.assertEqual(self.what_ran(), ['arm', 'leg'])
        self.assertIsNone(results[1].scene)
        self.assertIn('no joints', results[1].details)
        self.assertTrue(results[1].error)
        # Nothing is saved of the one that failed.
        self.assertNotIn(self.out + '/bad.scene', scenes.calls)
        self.assertEqual(scenes.calls.count('new'), 3)

    def test_a_graph_that_is_not_there_fails_before_the_scene_goes(self):
        scenes = FakeHost()
        results = batch_build.build_graphs(
            [os.path.join(self.tmp, 'gone.nxt')], self.out, host=scenes)
        self.assertFalse(results[0].built)
        self.assertEqual(scenes.calls, [])

    def test_without_a_host_the_graphs_are_only_executed(self):
        paths = [self.graph('arm'), self.graph('leg')]
        results = batch_build.build_graphs(paths, self.out, host=None)
        self.assertEqual(self.what_ran(), ['arm', 'leg'])
        self.assertEqual([result.scene for result in results], [None, None])
        self.assertFalse(os.path.exists(self.out))

    def test_it_can_be_stopped_between_two_graphs(self):
        paths = [self.graph('arm'), self.graph('leg'), self.graph('tail')]
        seen = []

        def before(index, path):
            seen.append(index)
            return index < 2
        done = []
        results = batch_build.build_graphs(
            paths, self.out, host=FakeHost(), before=before,
            after=lambda index, result: done.append(index))
        self.assertEqual(seen, [0, 1, 2])
        self.assertEqual(done, [0, 1])
        self.assertEqual(len(results), 2)
        self.assertEqual(self.what_ran(), ['arm', 'leg'])

    def test_parameters_are_set_in_every_graph(self):
        paths = [self.graph('arm'), self.graph('leg')]
        batch_build.build_graphs(paths, self.out, host=FakeHost(),
                                 parameters={'/make.name': 'x'})
        self.assertEqual(self.what_ran(), ['x', 'x'])

    def test_graphs_of_the_same_name_do_not_share_a_scene(self):
        one = self.graph('rig', folder=os.path.join(self.tmp, 'hero'))
        two = self.graph('rig', folder=os.path.join(self.tmp, 'horse'))
        other = self.graph('face')
        names = batch_build.scene_names([one, two, other])
        self.assertEqual(names, {one: 'hero_rig', two: 'horse_rig',
                                 other: 'face'})
        results = batch_build.build_graphs([one, two], self.out,
                                           host=FakeHost())
        self.assertEqual([os.path.basename(result.scene)
                          for result in results],
                         ['hero_rig.scene', 'horse_rig.scene'])

    def test_no_two_scenes_get_the_same_name(self):
        one = self.graph('rig', folder=os.path.join(self.tmp, 'p', 'a'))
        two = self.graph('rig', folder=os.path.join(self.tmp, 'q', 'a'))
        three = self.graph('a_rig_2')
        four = self.graph('A_RIG', folder=os.path.join(self.tmp, 'caps'))
        for paths in ([one, two, three, four], [three, four, two, one]):
            names = batch_build.scene_names(paths)
            lowered = [name.lower() for name in names.values()]
            self.assertEqual(len(set(lowered)), 4, names)

    def test_graphs_are_found_in_a_folder(self):
        self.graph('b')
        self.graph('a')
        self.graph('deep', folder=os.path.join(self.tmp, 'sub'))
        with open(os.path.join(self.tmp, 'notes.txt'), 'w') as fp:
            fp.write('x')
        found = batch_build.find_graphs(self.tmp)
        self.assertEqual([os.path.basename(path) for path in found],
                         ['a.nxt', 'b.nxt'])
        found = batch_build.find_graphs(self.tmp, recursive=True)
        self.assertEqual(len(found), 3)


class Dialog(Base):

    def setUp(self):
        super(Dialog, self).setUp()
        before = user_dir.user_prefs.get(batch_builder.PREF_KEY)

        def put_back():
            if before is None:
                user_dir.user_prefs.pop(batch_builder.PREF_KEY)
            else:
                user_dir.user_prefs[batch_builder.PREF_KEY] = before
        self.addCleanup(put_back)
        user_dir.user_prefs[batch_builder.PREF_KEY] = {}
        self.host = FakeHost()

    def dialog(self, host=True):
        dialog = batch_builder.BatchBuilder(
            host=self.host if host is True else host)
        self.addCleanup(dialog.deleteLater)
        dialog.show()
        dialog.output_edit.setText(self.out)
        return dialog

    def result_of(self, dialog, row):
        return dialog.graph_list.topLevelItem(row).text(
            batch_builder.RESULT_COL)

    def test_graphs_are_added_once(self):
        dialog = self.dialog()
        arm = self.graph('arm')
        self.assertEqual(dialog.add_graphs([arm, self.graph('leg')]), 2)
        self.assertEqual(dialog.add_graphs([arm.replace('/', os.sep)]), 0)
        self.assertEqual([os.path.basename(path)
                          for path in dialog.graph_paths()],
                         ['arm.nxt', 'leg.nxt'])
        self.assertEqual(dialog.build_button.text(), 'Build 2')

    def test_only_the_ticked_graphs_are_built(self):
        dialog = self.dialog()
        dialog.add_graphs([self.graph('arm'), self.graph('leg'),
                           self.graph('tail')])
        dialog.graph_list.topLevelItem(1).setCheckState(
            batch_builder.GRAPH_COL, QtCore.Qt.Unchecked)
        self.assertEqual(dialog.tick_box.checkState(),
                         QtCore.Qt.PartiallyChecked)
        self.assertEqual(dialog.build_button.text(), 'Build 2')
        results = dialog.build()
        self.assertEqual(self.what_ran(), ['arm', 'tail'])
        self.assertEqual(len(results), 2)
        self.assertTrue(self.result_of(dialog, 0).startswith('Built in'))
        self.assertIn('arm.scene', self.result_of(dialog, 0))
        self.assertEqual(self.result_of(dialog, 1), '')
        self.assertIn('2 built', dialog.status.text())
        self.assertIn(self.out, dialog.status.text())
        self.assertFalse(dialog.running)
        self.assertTrue(dialog.build_button.isEnabled())

    def test_a_failure_is_shown_in_its_row(self):
        dialog = self.dialog()
        dialog.add_graphs([
            self.graph('bad', code=['raise ValueError("no joints")']),
            self.graph('leg')])
        dialog.build()
        self.assertTrue(self.result_of(dialog, 0).startswith('Failed'))
        tip = dialog.graph_list.topLevelItem(0).toolTip(
            batch_builder.RESULT_COL)
        self.assertIn('no joints', tip)
        self.assertTrue(self.result_of(dialog, 1).startswith('Built in'))
        self.assertIn('1 built, 1 failed', dialog.status.text())

    def test_a_scene_with_unsaved_changes_is_asked_about(self):
        self.host.is_modified = True
        dialog = self.dialog()
        dialog.add_graphs([self.graph('arm')])
        with mock.patch.object(NxtConfirmDialog, 'show_message',
                               return_value=False) as confirm:
            self.assertEqual(dialog.build(), [])
            confirm.assert_called_once()
        self.assertEqual(self.host.calls, [])
        self.assertEqual(self.what_ran(), [])
        with mock.patch.object(NxtConfirmDialog, 'show_message',
                               return_value=True):
            self.assertEqual(len(dialog.build()), 1)
        self.assertEqual(self.what_ran(), ['arm'])

    def test_a_saved_scene_is_not_asked_about(self):
        dialog = self.dialog()
        dialog.add_graphs([self.graph('arm')])
        with mock.patch.object(NxtConfirmDialog, 'show_message') as confirm:
            dialog.build()
            confirm.assert_not_called()

    def test_stop_ends_the_batch_after_the_graph_being_built(self):
        dialog = self.dialog()
        dialog.add_graphs([self.graph('arm'), self.graph('leg')])
        real = dialog.show_now
        clicks = []
        elsewhere = Clickable()
        self.addCleanup(elsewhere.deleteLater)

        def stop_during_the_first():
            real()
            if not clicks:
                clicks.append(1)
                self.assertEqual(dialog.build_button.text(), 'Stop')
                # Only the dialog takes a click while it builds.
                elsewhere.press()
                self.assertEqual(elsewhere.pressed, 0)
                dialog.build_button.click()
        with mock.patch.object(batch_builder, 'DOUBLE_CLICK_SECONDS', 0.0), \
                mock.patch.object(dialog, 'show_now', stop_during_the_first):
            results = dialog.build()
        elsewhere.press()
        self.assertEqual(elsewhere.pressed, 1)
        self.assertTrue(dialog.isVisible())
        self.assertEqual(len(results), 1)
        self.assertEqual(self.what_ran(), ['arm'])
        self.assertIn('1 not started', dialog.status.text())
        self.assertTrue(dialog.build_button.text().startswith('Build'))

    def test_a_double_click_on_build_does_not_stop_it(self):
        dialog = self.dialog()
        dialog.add_graphs([self.graph('arm'), self.graph('leg')])
        real = dialog.show_now
        clicks = []

        def second_click():
            real()
            if not clicks:
                clicks.append(1)
                dialog.build_button.click()
        with mock.patch.object(dialog, 'show_now', second_click):
            results = dialog.build()
        self.assertEqual(len(results), 2)
        self.assertEqual(self.what_ran(), ['arm', 'leg'])

    def test_a_folder_that_is_not_a_whole_path_is_refused(self):
        dialog = self.dialog()
        dialog.add_graphs([self.graph('arm')])
        for text in ('builds', '$NXT_NOT_SET_ANYWHERE/builds'):
            dialog.output_edit.setText(text)
            self.assertEqual(dialog.build(), [], text)
            self.assertTrue(dialog.output_problem(), text)
            self.assertEqual(dialog.status.text(), dialog.output_problem())
        self.assertEqual(self.host.calls, [])
        self.assertEqual(self.what_ran(), [])
        dialog.output_edit.setText(self.out)
        self.assertEqual(dialog.output_problem(), '')

    def test_ticking_all_saves_once(self):
        dialog = self.dialog()
        dialog.add_graphs([self.graph('arm'), self.graph('leg'),
                           self.graph('tail')])
        with mock.patch.object(dialog, 'save_prefs',
                               wraps=dialog.save_prefs) as save:
            dialog.tick_box.click()
        self.assertEqual(save.call_count, 1)
        self.assertEqual(dialog.graph_paths(ticked=True), [])
        dialog.tick_box.click()
        self.assertEqual(len(dialog.graph_paths(ticked=True)), 3)

    def test_a_new_order_is_kept(self):
        dialog = self.dialog()
        arm, leg = self.graph('arm'), self.graph('leg')
        dialog.add_graphs([arm, leg])
        # As a drag does: the row is taken out and put back in.
        item = dialog.graph_list.takeTopLevelItem(0)
        dialog.graph_list.addTopLevelItem(item)
        self.assertEqual(self.dialog().graph_paths(), [leg, arm])

    def test_the_list_and_the_folder_are_kept(self):
        dialog = self.dialog()
        arm, leg = self.graph('arm'), self.graph('leg')
        dialog.add_graphs([arm, leg])
        dialog.graph_list.topLevelItem(1).setCheckState(
            batch_builder.GRAPH_COL, QtCore.Qt.Unchecked)
        dialog.save_prefs()
        again = self.dialog()
        self.assertEqual(again.graph_paths(), [arm, leg])
        self.assertEqual(again.graph_paths(ticked=True), [arm])
        self.assertEqual(again.output_dir(), self.out)

    def test_each_host_keeps_its_own_folder(self):
        dialog = self.dialog()
        dialog.output_edit.editingFinished.emit()
        unreal = self.dialog(host=Level())
        unreal.output_edit.setText('/Game/rigs')
        unreal.output_edit.editingFinished.emit()
        kept = user_dir.user_prefs[batch_builder.PREF_KEY]['outputs']
        self.assertEqual(kept, {'fake': self.out, 'unreal': '/Game/rigs'})
        unreal.output_edit.setText('')
        self.assertEqual(unreal.output_dir(), '/Game/nxt_builds')

    def test_unreal_saves_levels_in_its_content(self):
        level = Level()
        dialog = self.dialog(host=level)
        self.assertEqual(dialog.output_label.text(), 'Save levels to')
        self.assertTrue(dialog.browse_button.isHidden())
        self.assertFalse(dialog.open_button.isHidden())
        dialog.output_edit.setText('D:/builds')
        self.assertTrue(dialog.output_problem())
        dialog.output_edit.setText('/Game/rigs/')
        self.assertEqual(dialog.output_problem(), '')
        dialog.add_graphs([self.graph('arm-v2')])
        results = dialog.build()
        self.assertTrue(results[0].built, results[0].details)
        self.assertEqual(level.calls, [('new', '/Game/rigs/arm_v2'),
                                       ('save', '/Game/rigs/arm_v2')])

    def test_preferences_that_are_not_its_own_are_passed_over(self):
        user_dir.user_prefs[batch_builder.PREF_KEY] = {
            'graphs': 'arm.nxt', 'unticked': 3, 'outputs': None}
        dialog = self.dialog()
        self.assertEqual(dialog.graph_paths(), [])
        user_dir.user_prefs[batch_builder.PREF_KEY] = ['x']
        self.assertEqual(self.dialog().graph_paths(), [])

    def test_graph_files_and_folders_can_be_dropped_on_it(self):
        dialog = self.dialog()
        arm = self.graph('arm')
        leg = self.graph('leg', folder=os.path.join(self.tmp, 'limbs'))
        data = QtCore.QMimeData()
        data.setUrls([QtCore.QUrl.fromLocalFile(arm),
                      QtCore.QUrl.fromLocalFile(os.path.dirname(leg)),
                      QtCore.QUrl.fromLocalFile(self.ran)])
        point = QtCore.QPointF(10, 10)
        drop = QtGui.QDropEvent(point, QtCore.Qt.CopyAction, data,
                                QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        dialog.graph_list.dropEvent(drop)
        self.assertEqual(dialog.graph_paths(), [arm, leg])

    def test_delete_takes_the_selected_graphs_off(self):
        dialog = self.dialog()
        dialog.add_graphs([self.graph('arm'), self.graph('leg')])
        dialog.graph_list.topLevelItem(0).setSelected(True)
        QTest.keyClick(dialog.graph_list, QtCore.Qt.Key_Delete)
        self.assertEqual([os.path.basename(path) for path in
                          dialog.graph_paths()], ['leg.nxt'])

    def test_the_failed_can_be_built_again_alone(self):
        dialog = self.dialog()
        dialog.add_graphs([self.graph('arm'),
                           self.graph('leg', code=['raise ValueError("no")']),
                           self.graph('tail')])
        dialog.build()
        item = dialog.graph_list.topLevelItem(1)
        menu = dialog.menu(item)
        texts = {action.text(): action for action in menu.actions()}
        self.assertTrue(texts['Copy Error'].isEnabled())
        self.assertFalse(dialog.menu(dialog.graph_list.topLevelItem(0))
                         .actions()[1].isEnabled())
        texts['Copy Error'].trigger()
        self.assertIn('ValueError',
                      QtWidgets.QApplication.clipboard().text())
        texts['Tick Only the Failed'].trigger()
        self.assertEqual(dialog.graph_paths(ticked=True),
                         [item.data(0, batch_builder.PATH_ROLE)])
        self.assertEqual(dialog.build_button.text(), 'Build 1')

    def test_double_clicking_a_graph_opens_it_in_the_editor(self):
        window = QtWidgets.QWidget()
        self.addCleanup(window.deleteLater)
        window.load_file = mock.Mock()
        dialog = batch_builder.BatchBuilder(parent=window, host=self.host)
        self.addCleanup(dialog.deleteLater)
        dialog.add_graphs([self.graph('arm')])
        item = dialog.graph_list.topLevelItem(0)
        dialog.graph_list.itemDoubleClicked.emit(item, 0)
        window.load_file.assert_called_once_with(
            item.data(0, batch_builder.PATH_ROLE))

    def test_a_graph_whose_file_is_gone_says_so(self):
        dialog = self.dialog()
        dialog.add_graphs([os.path.join(self.tmp, 'gone.nxt')])
        self.assertEqual(self.result_of(dialog, 0), 'File not found')

    def test_with_no_folder_typed_the_usual_one_is_used(self):
        dialog = self.dialog()
        dialog.output_edit.setText('')
        self.assertEqual(dialog.output_dir(),
                         self.host.default_scene_folder())
        self.assertTrue(dialog.output_dir().endswith('nxt_builds'))

    def test_on_its_own_it_has_no_folder_to_ask_for(self):
        dialog = self.dialog(host=None)
        for widget in dialog.output_widgets:
            self.assertTrue(widget.isHidden())
        dialog.add_graphs([self.graph('arm')])
        results = dialog.build()
        self.assertEqual(self.what_ran(), ['arm'])
        self.assertIsNone(results[0].scene)
        self.assertEqual(dialog.status.text(), '1 built')

    def test_it_is_not_closed_while_building(self):
        dialog = self.dialog()
        dialog.running = True
        dialog.reject()
        self.assertTrue(dialog.isVisible())
        dialog.running = False
        dialog.reject()
        self.assertFalse(dialog.isVisible())


class InTheEditor(unittest.TestCase):

    def test_it_opens_from_the_execute_menu(self):
        from nxt_editor import main_window, stage_model
        window = main_window.MainWindow()
        try:
            action = window.execute_actions.batch_build_action
            self.assertIn(action, window.menu_bar.execute_menu.actions())
            self.assertTrue(action.isEnabled())
            action.trigger()
            dialog = window.batch_builder
            self.assertTrue(dialog.isVisible())
            self.assertIs(window.open_batch_builder(), dialog)
            dialog.reject()
        finally:
            with mock.patch.object(stage_model.StageModel,
                                   'get_unsaved_changes', return_value=[]):
                window.close()


if __name__ == '__main__':
    unittest.main()
