"""Edit > Preferences > Environment Variables edits nxt's env files.

nxt sets environment variables from env files as it starts. The dialog is
those files as a table: nothing is written until Apply, a project file is
an env file anywhere that the user's own file includes, and what is applied
reaches the running session without ever replacing a variable that was set
outside nxt.
"""
# Builtin
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

# External
from Qt import QtWidgets

# Internal
from nxt_editor import env_dialog

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

if env_dialog.available():
    from nxt import env_files


@unittest.skipUnless(env_dialog.available(),
                     'needs an nxt core with env files')
class EnvDialogCase(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='nxt_env_dialog_')
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.user = os.path.join(self.folder, 'user', 'env.json')
        self.site = os.path.join(self.folder, 'site', 'env.json')
        self.project = os.path.join(self.folder, 'project', 'nxt_env.json')
        os.makedirs(os.path.dirname(self.project))
        # Nobody's real env files, and nobody's real environment.
        for patch in (mock.patch.object(env_files, 'USER_ENV_FILE', self.user),
                      mock.patch.object(env_files, 'SITE_ENV_FILE', self.site),
                      mock.patch.object(env_files, '_applied', {}),
                      mock.patch.object(env_files, '_declared', []),
                      mock.patch.dict(os.environ, clear=False)):
            patch.start()
            self.addCleanup(patch.stop)
        for name in ('NXT_T_GRAPHS', 'NXT_T_ROOTS', 'NXT_T_FLAGS',
                     env_files.ENV_FILES_ENV_VAR):
            os.environ.pop(name, None)

    def dialog(self):
        dialog = env_dialog.EnvFilesDialog()
        self.addCleanup(dialog.deleteLater)
        return dialog

    def set_row(self, dialog, name, value):
        dialog.add_variable()
        row = dialog.table.rowCount() - 1
        dialog.table.item(row, env_dialog.NAME_COL).setText(name)
        dialog.table.item(row, env_dialog.VALUE_COL).setText(value)
        return row


class EditingTheUserFile(EnvDialogCase):

    def test_opens_on_the_users_file_before_it_exists(self):
        dialog = self.dialog()
        self.assertEqual(dialog.key(self.user), dialog.current)
        self.assertEqual(0, dialog.table.rowCount())
        self.assertFalse(os.path.isfile(self.user))

    def test_nothing_is_written_until_apply(self):
        dialog = self.dialog()
        self.set_row(dialog, 'NXT_T_GRAPHS', '/graphs')
        self.assertFalse(os.path.isfile(self.user))
        self.assertNotIn('NXT_T_GRAPHS', os.environ)
        self.assertTrue(dialog.apply())
        self.assertEqual('/graphs', os.environ['NXT_T_GRAPHS'])
        self.assertEqual(
            '/graphs',
            env_files.EnvFile.load(self.user).variables['NXT_T_GRAPHS'])

    def test_cancel_leaves_everything_alone(self):
        dialog = self.dialog()
        self.set_row(dialog, 'NXT_T_GRAPHS', '/graphs')
        dialog.reject()
        self.assertFalse(os.path.isfile(self.user))
        self.assertNotIn('NXT_T_GRAPHS', os.environ)

    def test_several_paths_are_saved_as_a_list(self):
        # A list is what nxt joins with each platform's own separator.
        dialog = self.dialog()
        self.set_row(dialog, 'NXT_T_ROOTS', '/a; /b')
        dialog.apply()
        self.assertEqual(
            ['/a', '/b'],
            env_files.EnvFile.load(self.user).variables['NXT_T_ROOTS'])
        self.assertEqual(os.pathsep.join(['/a', '/b']),
                         os.environ['NXT_T_ROOTS'])

    def test_a_list_reads_back_as_it_was_typed(self):
        self.assertEqual('/a; /b', env_dialog.value_to_text(['/a', '/b']))
        self.assertEqual(['/a', '/b'],
                         env_dialog.text_to_value('/a; /b', as_list=True))
        self.assertEqual('/a', env_dialog.text_to_value(' /a '))
        self.assertEqual('/a; /b', env_dialog.text_to_value('/a; /b'))

    def test_removing_a_variable_unsets_it(self):
        dialog = self.dialog()
        row = self.set_row(dialog, 'NXT_T_GRAPHS', '/graphs')
        dialog.apply()
        dialog.table.setCurrentCell(row, env_dialog.NAME_COL)
        dialog.remove_variable()
        dialog.apply()
        self.assertNotIn('NXT_T_GRAPHS', os.environ)
        self.assertEqual(
            {}, dict(env_files.EnvFile.load(self.user).variables))

    def test_says_when_a_variable_was_set_outside(self):
        os.environ['NXT_T_GRAPHS'] = '/from/the/launcher'
        dialog = self.dialog()
        row = self.set_row(dialog, 'NXT_T_GRAPHS', '/graphs')
        dialog.apply()
        self.assertEqual('/from/the/launcher', os.environ['NXT_T_GRAPHS'])
        now = dialog.table.item(row, env_dialog.NOW_COL).text()
        self.assertIn('/from/the/launcher', now)
        self.assertIn('set outside nxt', now)


class ListsOfPaths(EnvDialogCase):
    """Only a value ticked as a list is split at ;. Anything else keeps its
    ; and is never joined again with : on macOS and Linux."""

    def saved(self, name):
        return env_files.EnvFile.load(self.user).variables[name]

    def test_a_value_with_a_semicolon_is_kept_whole(self):
        dialog = self.dialog()
        row = self.set_row(dialog, 'NXT_T_FLAGS', 'a=1; b=2')
        self.assertFalse(dialog.is_list(row))
        dialog.apply()
        self.assertEqual('a=1; b=2', self.saved('NXT_T_FLAGS'))
        self.assertEqual('a=1; b=2', os.environ['NXT_T_FLAGS'])

    def test_names_that_hold_paths_start_as_a_list(self):
        for name in ('NXT_FILE_ROOTS', 'PYTHONPATH', 'MAYA_SCRIPT_PATH',
                     'NXT_T_ROOTS', 'nxt_t_paths'):
            self.assertTrue(env_dialog.holds_paths(name), name)
        for name in ('NXT_T_GRAPHS', 'NXT_T_FLAGS', 'PATHWAY'):
            self.assertFalse(env_dialog.holds_paths(name), name)
        dialog = self.dialog()
        self.assertTrue(dialog.is_list(self.set_row(dialog, 'PYTHONPATH',
                                                    '/a')))

    def test_ticking_list_splits_it(self):
        dialog = self.dialog()
        row = self.set_row(dialog, 'NXT_T_GRAPHS', '/a; /b')
        dialog.set_list(row, True)
        dialog.apply()
        self.assertEqual(['/a', '/b'], self.saved('NXT_T_GRAPHS'))
        self.assertEqual(os.pathsep.join(['/a', '/b']),
                         os.environ['NXT_T_GRAPHS'])

    def test_unticking_list_keeps_it_whole(self):
        dialog = self.dialog()
        row = self.set_row(dialog, 'NXT_T_ROOTS', '/a; /b')
        dialog.set_list(row, False)
        dialog.apply()
        self.assertEqual('/a; /b', self.saved('NXT_T_ROOTS'))

    def test_a_list_in_the_file_shows_ticked(self):
        env_file = env_files.EnvFile(self.user)
        env_file.variables['NXT_T_GRAPHS'] = ['/a']
        env_file.variables['NXT_T_FLAGS'] = 'a;b'
        env_file.save()
        dialog = self.dialog()
        self.assertTrue(dialog.is_list(0))
        self.assertFalse(dialog.is_list(1))
        dialog.apply()
        self.assertEqual(['/a'], self.saved('NXT_T_GRAPHS'))
        self.assertEqual('a;b', self.saved('NXT_T_FLAGS'))

    def test_adding_a_second_folder_makes_a_list(self):
        dialog = self.dialog()
        row = self.set_row(dialog, 'NXT_T_GRAPHS', '')
        dialog.add_path_to_row(row, os.path.join(self.folder, 'one'))
        self.assertFalse(dialog.is_list(row))
        dialog.add_path_to_row(row, os.path.join(self.folder, 'two'))
        self.assertTrue(dialog.is_list(row))
        dialog.apply()
        self.assertEqual(2, len(self.saved('NXT_T_GRAPHS')))


class Looks(EnvDialogCase):

    def test_the_intro_is_dimmed_like_the_other_dialogs(self):
        from nxt_editor import theme
        dialog = self.dialog()
        self.assertIn(theme.TEXT_DIM, dialog.intro.styleSheet())
        self.assertNotIn('<b>', dialog.intro.text())

    def test_an_empty_table_has_room_for_its_column_titles(self):
        dialog = self.dialog()
        dialog.show()
        app.processEvents()
        header = dialog.table.horizontalHeader()
        for column in (env_dialog.NAME_COL, env_dialog.LIST_COL):
            title = dialog.table.horizontalHeaderItem(column).text()
            room = (header.sectionSize(column)
                    - header.fontMetrics().horizontalAdvance(title))
            self.assertGreaterEqual(room, 30, title)

    def test_a_long_path_does_not_widen_the_dialog(self):
        deep = os.path.join(self.folder, *['a_folder_with_a_long_name'] * 6)
        os.environ[env_files.ENV_FILES_ENV_VAR] = os.path.join(deep, 'e.json')
        dialog = self.dialog()
        self.assertLess(dialog.minimumSizeHint().width(), 760)


class WithAnOlderCore(unittest.TestCase):

    def test_not_available_without_env_files(self):
        with mock.patch.object(env_dialog, 'env_files', None):
            self.assertFalse(env_dialog.available())

    def test_the_menu_item_is_hidden(self):
        from nxt_editor.main_window import MainWindow
        with mock.patch.object(env_dialog, 'env_files', None):
            win = MainWindow()
            self.assertFalse(win.app_actions.env_files_action.isVisible())
            self.assertIsNone(win.open_env_files())

    @unittest.skipUnless(env_dialog.available(),
                         'needs an nxt core with env files')
    def test_shown_with_one_that_has_them(self):
        from nxt_editor.main_window import MainWindow
        win = MainWindow()
        self.assertTrue(win.app_actions.env_files_action.isVisible())


class ProjectFiles(EnvDialogCase):

    def test_a_new_project_file_is_included_by_the_users(self):
        dialog = self.dialog()
        dialog.include_project_file(self.project)
        self.assertEqual(dialog.key(self.project), dialog.current)
        self.set_row(dialog, 'NXT_T_GRAPHS', '$NXT_ENV_FILE_DIR/graphs')
        dialog.apply()
        user = env_files.EnvFile.load(self.user)
        self.assertEqual([self.project.replace(os.sep, '/')], user.include)
        expected = os.path.dirname(self.project).replace(os.sep, '/')
        self.assertEqual(expected + '/graphs', os.environ['NXT_T_GRAPHS'])

    def test_a_project_file_is_listed_the_next_time(self):
        dialog = self.dialog()
        dialog.include_project_file(self.project)
        dialog.apply()
        again = self.dialog()
        self.assertIn(again.key(self.project), again.files)
        self.assertEqual('Project', again.labels[again.key(self.project)])

    def test_removing_a_project_file_keeps_the_file(self):
        dialog = self.dialog()
        dialog.include_project_file(self.project)
        self.set_row(dialog, 'NXT_T_GRAPHS', '/graphs')
        dialog.apply()
        dialog.remove_project_file()
        dialog.apply()
        self.assertTrue(os.path.isfile(self.project))
        self.assertEqual([], env_files.EnvFile.load(self.user).include)
        self.assertNotIn('NXT_T_GRAPHS', os.environ)

    def test_only_a_project_file_can_be_removed(self):
        dialog = self.dialog()
        self.assertFalse(dialog.remove_file_button.isEnabled())
        dialog.include_project_file(self.project)
        self.assertTrue(dialog.remove_file_button.isEnabled())

    def test_a_folder_under_the_file_is_written_from_its_folder(self):
        dialog = self.dialog()
        dialog.include_project_file(self.project)
        row = self.set_row(dialog, 'NXT_T_ROOTS', '')
        inside = os.path.join(os.path.dirname(self.project), 'graphs')
        outside = os.path.join(self.folder, 'elsewhere')
        dialog.add_path_to_row(row, inside)
        dialog.add_path_to_row(row, outside)
        self.assertEqual(
            '$NXT_ENV_FILE_DIR/graphs; ' + outside.replace(os.sep, '/'),
            dialog.table.item(row, env_dialog.VALUE_COL).text())

    def test_files_named_in_the_environment_are_shown(self):
        extra = os.path.join(self.folder, 'extra.json')
        os.environ[env_files.ENV_FILES_ENV_VAR] = extra
        dialog = self.dialog()
        self.assertEqual(env_files.ENV_FILES_ENV_VAR,
                         dialog.labels[dialog.key(extra)])


if __name__ == '__main__':
    unittest.main()


@unittest.skipUnless(env_dialog.has_graph_env_files(),
                     'needs an nxt core that reads a graph\'s nxt_env.json')
class GraphEnvFiles(EnvDialogCase):

    def setUp(self):
        super(GraphEnvFiles, self).setUp()
        os.environ.pop(env_files.GRAPH_ENV_VAR, None)

    def test_it_is_off_until_ticked(self):
        dialog = self.dialog()
        self.assertTrue(dialog.graph_files_box.isEnabled())
        self.assertFalse(dialog.graph_files_box.isChecked())

    def test_ticking_saves_and_applies_at_once(self):
        dialog = self.dialog()
        dialog.graph_files_box.setChecked(True)
        self.assertTrue(env_files.graph_env_files_on())
        saved = env_files.EnvFile.load(self.user)
        self.assertEqual('1', saved.variables[env_files.GRAPH_ENV_VAR])
        dialog.graph_files_box.setChecked(False)
        self.assertFalse(env_files.graph_env_files_on())
        saved = env_files.EnvFile.load(self.user)
        self.assertNotIn(env_files.GRAPH_ENV_VAR, saved.variables)

    def test_ticking_keeps_the_tables_unapplied_edits(self):
        dialog = self.dialog()
        self.set_row(dialog, 'NXT_T_FLAGS', 'typed')
        dialog.graph_files_box.setChecked(True)
        saved = env_files.EnvFile.load(self.user)
        self.assertNotIn('NXT_T_FLAGS', saved.variables)
        names = [dialog.table.item(row, env_dialog.NAME_COL).text()
                 for row in range(dialog.table.rowCount())]
        self.assertEqual(['NXT_T_FLAGS', env_files.GRAPH_ENV_VAR], names)
        dialog.apply()
        saved = env_files.EnvFile.load(self.user)
        self.assertEqual(['NXT_T_FLAGS', env_files.GRAPH_ENV_VAR],
                         list(saved.variables))

    def test_set_outside_nxt_it_cannot_be_ticked(self):
        os.environ[env_files.GRAPH_ENV_VAR] = '1'
        dialog = self.dialog()
        self.assertTrue(dialog.graph_files_box.isChecked())
        self.assertFalse(dialog.graph_files_box.isEnabled())
