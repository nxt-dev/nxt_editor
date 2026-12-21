"""Claude Code or Codex that can not be started says what to do, and the
AI Assistant page's rows are never cut off at the right.

An npm update of Claude Code whose install script was skipped leaves a
placeholder script where the program was, which Windows will not run
(WinError 216), while sessions already open keep the old program. Signing
in says the update did not finish and how to repair it, rather than pass
Windows' words on.
"""
# Builtin
import errno
import os
import shutil
import tempfile
import sys
import unittest
from unittest import mock

# External
from Qt import QtWidgets

# Internal
from nxt_editor import user_dir
from nxt_editor.ai import apps, claude_code, codex, providers, secret_store
from nxt_editor.ai.settings_dialog import AiSettingsDialog, ProviderBox

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)


def not_a_program():
    err = OSError(errno.ENOEXEC, 'This version of %1 is not compatible')
    err.winerror = 216
    return err


def refuses(err):
    def popen(*args, **kwargs):
        raise err
    return popen


class Memory(object):
    name = 'Memory'

    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value

    def delete(self, key):
        self.data.pop(key, None)


def make_dialog(test):
    dialog = AiSettingsDialog(
        store=secret_store.SecretStore(Memory()),
        prefs={user_dir.USER_PREF.AI_ENABLED: True})
    test.addCleanup(dialog.deleteLater)
    test.addCleanup(dialog.done, 0)
    return dialog


def placeholder(test):
    """A file as npm leaves in place of Claude Code's program."""
    folder = tempfile.mkdtemp(prefix='nxt_app_start_')
    test.addCleanup(shutil.rmtree, folder, True)
    path = os.path.join(folder, 'claude.exe')
    with open(path, 'w') as f:
        f.write('echo "Error: claude native binary not installed." >&2'
                '\n' 'exit 126\n')
    return path


class CanNotStart(unittest.TestCase):

    def test_an_unfinished_update_says_how_to_repair_it(self):
        said = apps.why(not_a_program(), 'Claude Code', placeholder(self))
        self.assertIn('An update to Claude Code did not finish', said)
        self.assertIn('already open keep working', said)
        self.assertIn(apps.NPM_REPAIR, said)
        self.assertNotIn('%1', said)

    def test_any_other_program_it_can_not_run_is_named(self):
        said = apps.why(not_a_program(), 'Claude Code', 'C:/x/claude.exe')
        self.assertIn('Claude Code at C:/x/claude.exe is not a program',
                      said)
        self.assertNotIn('%1', said)

    def test_a_program_gone_says_so(self):
        said = apps.why(FileNotFoundError(errno.ENOENT, 'gone'), 'Codex')
        self.assertIn('Codex is no longer where it was installed', said)

    def test_anything_else_is_passed_on(self):
        said = apps.why(PermissionError(errno.EACCES, 'Access is denied'),
                        'Codex')
        self.assertEqual('Could not start Codex: Access is denied', said)

    def test_signing_in_to_either_raises_its_own_error(self):
        for module, error in ((claude_code, claude_code.ClaudeCodeError),
                              (codex, codex.CodexError)):
            with mock.patch.object(module, 'forget_status'), \
                    self.assertRaises(error) as raised:
                module.Login(cli='app', popen=refuses(not_a_program()))
            self.assertIn('not a program', str(raised.exception))

    def test_the_section_shows_what_to_do(self):
        dialog = make_dialog(self)
        box = [b for b in dialog.findChildren(ProviderBox)
               if b.provider.id == 'anthropic'][0]
        with mock.patch.object(claude_code, 'find_cli',
                               return_value='claude'), \
                mock.patch.object(claude_code, 'forget_status'), \
                mock.patch.object(
                    providers.Anthropic, 'start_sign_in',
                    lambda *args: claude_code.Login(
                        cli=placeholder(self),
                        popen=refuses(not_a_program()))), \
                mock.patch.object(claude_code, 'signed_in',
                                  return_value=None), \
                mock.patch.object(claude_code, 'answers_now',
                                  return_value=True):
            box.refresh()
            box.sign_in_with_app()
        text = box.status_label.text()
        self.assertTrue(text.startswith('An update to Claude Code did not'),
                        text)
        self.assertEqual(box.problem, text)


class NothingCutOff(unittest.TestCase):

    def setUp(self):
        with mock.patch.object(claude_code, 'find_cli', return_value=None), \
                mock.patch.object(codex, 'find_cli', return_value=None):
            self.dialog = make_dialog(self)
            self.dialog.show()
            for box in self.dialog.findChildren(ProviderBox):
                box.set_expanded(True)
            app.processEvents()

    def test_the_key_link_has_all_the_room_its_text_needs(self):
        links = [box.keys_link for box in
                 self.dialog.findChildren(ProviderBox)
                 if getattr(box, 'keys_link', None) is not None and
                 box.keys_link.isVisible()]
        self.assertTrue(links)
        for link in links:
            self.assertGreaterEqual(link.width(), link.sizeHint().width())

    def test_the_window_stops_shrinking_before_the_rows_are_cut(self):
        self.dialog.resize(200, 500)
        app.processEvents()
        area = self.dialog.sections
        page = area.widget()
        self.assertGreaterEqual(area.viewport().width(),
                                page.minimumSizeHint().width())
        for box in self.dialog.findChildren(ProviderBox):
            right = box.mapTo(page, box.rect().topRight()).x()
            self.assertLessEqual(right, area.viewport().width(),
                                 box.provider.label)


if __name__ == '__main__':
    unittest.main()
