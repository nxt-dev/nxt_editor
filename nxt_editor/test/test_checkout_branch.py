"""The branch in the title is read from the checkout, never by running git,
which froze Maya when its output never ended."""
# Builtin
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

# Internal
from nxt_editor import main_window
from nxt_editor.main_window import checkout_branch


class CheckoutBranch(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='nxt_checkout_')
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def write(self, path, text):
        path = os.path.join(self.root, path)
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        with open(path, 'w', encoding='utf-8') as fp:
            fp.write(text)

    def test_a_checkout_on_a_branch(self):
        self.write('.git/HEAD', 'ref: refs/heads/feature/run-time\n')
        self.assertEqual(checkout_branch(self.root), 'feature/run-time')

    def test_a_worktree(self):
        worktree = os.path.join(self.root, 'wt')
        self.write('wt/.git', 'gitdir: ../gitdirs/wt\n')
        self.write('gitdirs/wt/HEAD', 'ref: refs/heads/dev\n')
        self.assertEqual(checkout_branch(worktree), 'dev')

    def test_detached_installed_or_unreadable_is_nothing(self):
        self.assertEqual(checkout_branch(self.root), '')
        self.write('.git/HEAD', '0123456789abcdef0123456789abcdef01234567\n')
        self.assertEqual(checkout_branch(self.root), '')
        self.write('.git/HEAD', '')
        self.assertEqual(checkout_branch(self.root), '')

    def test_git_is_never_run(self):
        self.write('.git/HEAD', 'ref: refs/heads/dev\n')
        with mock.patch.object(subprocess, 'Popen',
                               side_effect=AssertionError('ran git')):
            self.assertEqual(checkout_branch(self.root), 'dev')
        self.assertFalse(hasattr(main_window, 'subprocess'))
