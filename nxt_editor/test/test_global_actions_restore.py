"""Typing in the code editor never sets off the main window's shortcuts,
and the main window's menus still work while it has focus.

The editor used to disable every main window action while it had focus,
so typing could not fire them. Their menu entries were greyed out with
them: Edit > Preferences could not be opened until focus went elsewhere,
and a second disable once left Save Layer greyed out for good. Now the
editor, and its find and go to line fields, only claim the keys: Qt asks
the widget with focus before a shortcut fires, and they say they want
any key that is a window shortcut. The actions stay enabled.

The keys are sent through Qt, as typing is, so the editor's own handling
of them is what is tested: calling its event() directly once passed while
Q, W and E typed in it switched the Raw, Resolved and Cached views.
"""
# Builtin
import os
import sys
import unittest

# External
from Qt import QtCore, QtTest, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor.main_window import MainWindow  # noqa: E402

CTRL = QtCore.Qt.ControlModifier


class TypingKeepsTheWindowsKeys(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.chdir(os.path.dirname(__file__))
        cls.win = MainWindow(filepath="StageInstanceTest.nxt")
        cls.win.show()
        app.processEvents()
        model = cls.win.model
        model.set_selection([model.get_descendants('/')[0]])
        app.processEvents()
        cls.code_editor = cls.win.code_editor
        cls.editor = cls.code_editor.editor

    @classmethod
    def tearDownClass(cls):
        cls.code_editor.exit_editing()
        cls.win.close()
        cls.win = None

    def setUp(self):
        self.code_editor.enter_editing()
        self.win.activateWindow()
        self.editor.setFocus()
        app.processEvents()
        self.assertIs(self.editor, app.focusWidget())

    def counted(self, *actions):
        fired = []
        for action in actions:
            action.triggered.connect(
                lambda *_, name=action.text(): fired.append(name))
            self.addCleanup(action.triggered.disconnect)
        return fired

    def window_actions(self, *keys):
        return [a for a in self.win.get_global_actions()
                if a.shortcut().toString() in keys]

    def test_the_menus_stay_usable_while_typing(self):
        self.assertTrue(all(a.isEnabled() for a in self.window_actions(
            'Ctrl+,', 'Ctrl+S', 'Q')))
        prefs = self.win.app_actions.preferences_action
        self.assertTrue(prefs.isEnabled(), 'Preferences was greyed out')

    def test_letters_type_and_never_set_off_their_hotkeys(self):
        # Q, W and E switch the Raw, Resolved and Cached views.
        views = self.window_actions('Q', 'W', 'E')
        self.assertEqual(3, len(views))
        fired = self.counted(*views)
        self.editor.clear()
        QtTest.QTest.keyClicks(self.editor, 'qwe')
        app.processEvents()
        self.assertEqual([], fired)
        self.assertEqual('qwe', self.editor.toPlainText())

    def test_the_find_field_types_them_too(self):
        fired = self.counted(*self.window_actions('Q', 'W', 'E'))
        self.editor.open_find()
        app.processEvents()
        field = self.editor.find_widget.find_field
        field.clear()
        field.setFocus()
        app.processEvents()
        QtTest.QTest.keyClicks(field, 'qwe')
        app.processEvents()
        self.assertEqual([], fired)
        self.assertEqual('qwe', field.text())
        self.editor.find_widget.close_bar()

    def test_a_window_shortcut_with_ctrl_is_kept_from_the_window(self):
        save = self.win.layer_actions.save_layer_action
        self.assertEqual('Ctrl+S', save.shortcut().toString())
        fired = self.counted(save)
        QtTest.QTest.keyClick(self.editor, QtCore.Qt.Key_S, CTRL)
        app.processEvents()
        self.assertEqual([], fired)

    def test_the_editors_own_key_wins_over_the_windows(self):
        # Ctrl+= sizes the editor's font, and the whole window's from
        # anywhere else.
        own = [a for a in self.code_editor.ce_actions.actions()
               if a.shortcut().toString() == 'Ctrl+=']
        window = self.window_actions('Ctrl+=')
        self.assertTrue(own and window)
        fired_own, fired_window = self.counted(*own), self.counted(*window)
        QtTest.QTest.keyClick(self.editor, QtCore.Qt.Key_Equal, CTRL)
        app.processEvents()
        self.assertEqual(len(own), len(fired_own))
        self.assertEqual([], fired_window)


if __name__ == '__main__':
    unittest.main()
