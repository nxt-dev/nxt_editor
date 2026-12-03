"""A look chosen in Preferences shows at once, in the open editor.

Putting a look in place fills every stylesheet set with theme.style again
and tells what keeps anything else of the look, such as the graph, to
take it again.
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
from Qt import QtGui, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

# Internal
import nxt_editor  # noqa: E402
from nxt_editor import colors, stage_model, theme, user_dir  # noqa: E402
from nxt_editor.main_window import MainWindow  # noqa: E402
from nxt_editor.mini_map import MiniMap  # noqa: E402
from nxt_editor.node_graphics_item import NodeGraphicsItem  # noqa: E402

PREF = user_dir.USER_PREF


class LookChange(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='nxt_look_')
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.prefs = user_dir.JsonPref(
            os.path.join(self.folder, 'prefs.json'))
        for name in ('user_prefs', 'hotkeys'):
            patch = mock.patch.object(user_dir, name, user_dir.JsonPref(
                os.path.join(self.folder, name + '.json')))
            patch.start()
            self.addCleanup(patch.stop)
        self.prefs = user_dir.user_prefs
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(theme.LOOK_ENV_VAR, None)
        os.environ.pop(theme.STYLESHEET_ENV_VAR, None)
        # Back to modern for the tests after these.
        self.addCleanup(theme.take_stored_look)
        self.addCleanup(self.prefs.__setitem__, PREF.LOOK, theme.LOOK_MODERN)

    def choose(self, look):
        self.prefs[PREF.LOOK] = look
        return theme.take_stored_look()


class PutInPlace(LookChange):

    def test_a_new_look_is_put_in_place(self):
        self.choose(theme.LOOK_MODERN)
        self.assertTrue(self.choose(theme.LOOK_CLASSIC))
        self.assertEqual(theme.LOOK_CLASSIC, theme.LOOK)
        self.assertEqual(theme.CLASSIC['BASE'], theme.BASE)
        self.assertEqual(1, theme.NODE_MONO)

    def test_back_to_modern_leaves_nothing_of_the_last_look(self):
        self.choose(theme.LOOK_MODERN)
        modern = dict(theme.tokens())
        self.choose(theme.LOOK_CLASSIC)
        self.choose(theme.LOOK_MODERN)
        self.assertEqual(modern, dict(theme.tokens()))

    def test_the_same_look_again_changes_nothing(self):
        self.choose(theme.LOOK_CLASSIC)
        self.assertFalse(self.choose(theme.LOOK_CLASSIC))

    def test_values_kept_from_the_look_follow_it(self):
        self.choose(theme.LOOK_CLASSIC)
        self.assertEqual(QtGui.QColor(theme.CLASSIC['GRAPH']),
                         colors.GRAPH_BG_COLOR)
        self.assertEqual(QtGui.QColor(theme.CLASSIC['SELECTED']),
                         colors.SELECTED)
        self.assertEqual(theme.CLASSIC['NODE_RADIUS'],
                         NodeGraphicsItem.ROUND_X)
        self.assertEqual(theme.color(theme.CLASSIC['BASE'], 0.92),
                         MiniMap.BG_COLOR)
        self.choose(theme.LOOK_MODERN)
        self.assertEqual(QtGui.QColor(theme.GRAPH), colors.GRAPH_BG_COLOR)
        self.assertEqual(theme.NODE_RADIUS, NodeGraphicsItem.ROUND_X)

    def test_a_host_widget_hiding_qts_methods_does_not_stop_it(self):
        # A host's widget, Maya's for one, can have a font attribute where
        # QWidget has font(). Changing the look went through it and broke.
        class Hiding(QtWidgets.QLabel):
            pass
        widget = Hiding()
        self.addCleanup(widget.deleteLater)
        widget.setFont(theme.font())
        widget.font = QtGui.QFont()
        widget.property = 'not a method'
        self.choose(theme.LOOK_MODERN)
        with mock.patch.object(theme, 'running_host',
                               return_value=theme.BLENDER):
            self.choose(theme.LOOK_HOST)
        self.assertEqual(theme.font_family(),
                         QtWidgets.QWidget.font(widget).family())

    def test_host_on_its_own_is_modern(self):
        self.choose(theme.LOOK_CLASSIC)
        with mock.patch.object(theme, 'running_host', return_value=''),                 mock.patch.object(theme, 'host_colors', return_value={}):
            self.choose(theme.LOOK_HOST)
        self.assertEqual(theme.LOOK_MODERN, theme.LOOK)


class Live(LookChange):
    """A look chosen in Preferences dresses the open editor at once."""

    def setUp(self):
        super(Live, self).setUp()
        self.choose(theme.LOOK_MODERN)
        self.graph = os.path.join(self.folder, 'graph.nxt')
        with open(self.graph, 'w') as handle:
            json.dump({'version': '1.17', 'alias': 'graph',
                       'nodes': {'/node': {}}}, handle)
        self.win = MainWindow(filepath=self.graph)
        self.win.show()
        app.processEvents()

    def tearDown(self):
        if self.win.preference_editor is not None:
            self.win.preference_editor.deleteLater()
            self.win.preference_editor = None
        with mock.patch.object(stage_model.StageModel,
                               'get_unsaved_changes', return_value=[]):
            self.win.close()
            app.processEvents()
        self.win.deleteLater()
        app.processEvents()

    def pick(self, look):
        """Choose a look in Preferences, as a user does."""
        dialog = self.win.open_preferences()
        box = dialog.editors[PREF.LOOK]
        box.setCurrentIndex(box.findData(look))
        app.processEvents()
        return dialog

    def test_choosing_a_look_dresses_the_open_editor(self):
        self.pick(theme.LOOK_CLASSIC)
        self.assertEqual(theme.LOOK_CLASSIC, self.prefs[PREF.LOOK])
        self.assertEqual(theme.LOOK_CLASSIC, theme.LOOK)
        self.assertTrue(self.win.isVisible())
        self.assertEqual(nxt_editor.stylesheet(), self.win.styleSheet())
        self.assertIn(theme.CLASSIC['BASE'],
                      self.win.status_bar.styleSheet())

    def test_a_widget_styled_from_the_look_follows_it(self):
        widget = QtWidgets.QLabel()
        self.addCleanup(widget.deleteLater)
        theme.style(widget, 'background: {BASE};')
        self.pick(theme.LOOK_CLASSIC)
        self.assertEqual('background: %s;' % theme.CLASSIC['BASE'],
                         widget.styleSheet())
        self.pick(theme.LOOK_MODERN)
        self.assertEqual('background: %s;' % theme.BASE, widget.styleSheet())

    def test_the_open_preferences_follow_too(self):
        dialog = self.pick(theme.LOOK_CLASSIC)
        styled = [widget for widget in dialog.findChildren(QtWidgets.QWidget)
                  if widget.property(theme.STYLE_PROPERTY)]
        self.assertTrue(styled)
        for widget in styled:
            self.assertEqual(
                theme.fill(widget.property(theme.STYLE_PROPERTY)),
                widget.styleSheet())

    def test_the_graph_is_drawn_again_in_the_new_look(self):
        view = self.win.view
        node = view._node_graphics['/node']
        self.assertNotEqual(theme.font(mono=True).family(),
                            node.title_font.family())
        # Classic writes node titles in the code font.
        self.pick(theme.LOOK_CLASSIC)
        self.assertIs(node, view._node_graphics['/node'])
        self.assertEqual(theme.font(mono=True).family(),
                         node.title_font.family())

    def test_a_stylesheet_of_ones_own_shows_at_once(self):
        sheet = os.path.join(self.folder, 'mine.qss')
        with open(sheet, 'w') as handle:
            handle.write('QLabel { color: #123456; }')
        dialog = self.win.open_preferences()
        field = dialog.editors[PREF.LOOK_STYLESHEET]
        field.setText(sheet)
        field.editingFinished.emit()
        app.processEvents()
        self.assertIn('#123456', self.win.styleSheet())

    def test_a_font_of_its_own_takes_the_looks_family(self):
        label = QtWidgets.QLabel()
        self.addCleanup(label.deleteLater)
        label.setFont(theme.font(theme.SMALL_PX))
        code = QtWidgets.QLabel()
        self.addCleanup(code.deleteLater)
        code.setFont(theme.font(mono=True))
        with mock.patch.object(theme, 'running_host',
                               return_value=theme.BLENDER):
            self.pick(theme.LOOK_HOST)
        self.assertEqual(theme.HOST_LOOKS[theme.BLENDER]['HOST_FAMILY'],
                         label.font().family())
        self.assertEqual(theme.SMALL_PX, label.font().pixelSize())
        self.assertEqual(theme.font(mono=True).family(),
                         code.font().family())

    def test_preferences_that_will_not_close_keep_the_editor(self):
        dialog = self.win.open_preferences()
        with mock.patch.object(type(dialog), 'reject', lambda d: None):
            self.assertFalse(self.win.close())
        self.assertTrue(dialog.isVisible())
        dialog.hide()


if __name__ == '__main__':
    unittest.main()
