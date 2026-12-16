"""Layer Overrides everywhere a value's layers are listed, raw or resolved
as values are shown, and the Property Editor's columns shown as chosen.

Every list of the layers that set a value is Layer Overrides: the name
and Source menus for an attribute, the Instance and Exec Input fields'
menus for theirs. Their values follow the view, raw in Raw and resolved
in the others. The columns the table shows are one preference, set from
the header's menu or from Preferences, each following the other.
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
from Qt import QtWidgets

# Internal
from nxt import DATA_STATE
from nxt.nxt_node import INTERNAL_ATTRS
from nxt.session import Session
from nxt_editor import property_columns, preference_editor, stage_model
from nxt_editor import user_dir
from nxt_editor.dockwidgets import property_editor
from nxt_editor.dockwidgets.property_editor import (COLUMNS, NO_OVERRIDES,
                                                    OpinionRows,
                                                    PropertyEditor,
                                                    opinions_menu)

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor.main_window import MainWindow  # noqa: E402

GRAPH = {'version': '1.17', 'alias': 'overrides', 'color': '#0052aa',
         'nodes': {
             '/src': {'attrs': {'size': {'value': '${count}'},
                                'count': {'value': '4'}}},
             '/inst': {'instance': '/src'},
             '/deep': {'instance': '/inst'},
             '/plain': {'attrs': {'note': {'value': 'x'}}}}}


def write_graph(test):
    folder = tempfile.mkdtemp(prefix='nxt_overrides_')
    test.addCleanup(shutil.rmtree, folder, True)
    path = os.path.join(folder, 'overrides.nxt')
    with open(path, 'w') as fp:
        json.dump(GRAPH, fp)
    return path


def keep_hidden_columns(test):
    """Put the columns preference back as it was after test."""
    key = property_columns.PREF_KEY
    before = user_dir.user_prefs.get(key)

    def restore():
        if before is None:
            if key in user_dir.user_prefs:
                user_dir.user_prefs.pop(key)
        else:
            user_dir.user_prefs[key] = before
    test.addCleanup(restore)


class Opinions(unittest.TestCase):

    def setUp(self):
        self.model = stage_model.StageModel(
            Session().load_file(write_graph(self)))
        self.addCleanup(self.model.deleteLater)

    def texts(self, opinions):
        return [self.model.opinion_text(o) for o in opinions]

    def test_raw_shows_the_value_as_written(self):
        self.model.data_state = DATA_STATE.RAW
        opinions = self.model.attr_opinions('/inst', 'size')
        self.assertEqual(self.texts(opinions), ['${count}'])

    def test_resolved_and_cached_show_it_resolved(self):
        opinions = self.model.attr_opinions('/inst', 'size')
        for state in (DATA_STATE.RESOLVED, DATA_STATE.CACHED):
            self.model.data_state = state
            self.assertEqual(self.texts(opinions), ['4'])

    def test_an_instance_lists_the_layers_that_set_it(self):
        self.model.data_state = DATA_STATE.RAW
        opinions = self.model.attr_opinions('/deep',
                                            INTERNAL_ATTRS.INSTANCE_PATH)
        # Its own, then what it instances names in turn.
        self.assertEqual([o['node'] for o in opinions], ['/deep', '/inst'])
        self.assertEqual(self.texts(opinions), ['/inst', '/src'])

    def test_the_rows_show_the_value_as_the_view_does(self):
        rows = OpinionRows()
        self.addCleanup(rows.deleteLater)
        opinions = self.model.attr_opinions('/inst', 'size')
        self.model.data_state = DATA_STATE.RAW
        rows.set_opinions(self.model, opinions)
        self.assertEqual(rows.rows[0]['cells'][2], '${count}')
        self.model.data_state = DATA_STATE.RESOLVED
        rows.set_opinions(self.model, opinions)
        self.assertEqual(rows.rows[0]['cells'][2], '4')

    def test_nothing_to_list_says_so(self):
        menu = opinions_menu(None, self.model, '/plain', opinions=[])
        self.addCleanup(menu.deleteLater)
        self.assertEqual(menu.title(), 'Layer Overrides')
        [action] = menu.actions()
        self.assertEqual(action.text(), NO_OVERRIDES)
        self.assertFalse(action.isEnabled())

    def test_the_old_history_menu_is_gone(self):
        self.assertFalse(hasattr(property_editor, 'HistoricalContextMenu'))


class HiddenColumns(unittest.TestCase):

    def setUp(self):
        keep_hidden_columns(self)
        property_columns.set_hidden_columns([])

    def test_every_column_shows_by_default(self):
        user_dir.user_prefs.pop(property_columns.PREF_KEY)
        self.assertEqual(property_columns.hidden_columns(), [])

    def test_name_and_value_cannot_be_hidden(self):
        property_columns.set_hidden_columns(['name', 'value', 'comment'])
        self.assertEqual(property_columns.hidden_columns(), ['comment'])

    def test_what_is_no_column_is_left_out(self):
        user_dir.user_prefs[property_columns.PREF_KEY] = ['gone', 'source']
        self.assertEqual(property_columns.hidden_columns(), ['source'])
        user_dir.user_prefs[property_columns.PREF_KEY] = 'source'
        self.assertEqual(property_columns.hidden_columns(), [])

    def test_one_column_at_a_time_keeps_the_table_order(self):
        property_columns.set_column_hidden('comment', True)
        property_columns.set_column_hidden('nxt_type', True)
        self.assertEqual(property_columns.hidden_columns(),
                         ['nxt_type', 'comment'])
        property_columns.set_column_hidden('comment', False)
        self.assertEqual(property_columns.hidden_columns(), ['nxt_type'])

    def test_the_menu_sets_the_preference_and_follows_it(self):
        menu = property_columns.columns_menu()
        self.addCleanup(menu.deleteLater)
        self.assertEqual(list(menu.items),
                         ['nxt_type', 'source', 'locality', 'comment'])
        texts = [a.text() for a in menu.actions()]
        self.assertNotIn('Name', texts)
        self.assertNotIn('Value', texts)
        self.assertFalse(menu.show_all.isEnabled())
        menu.items['locality'].setChecked(False)
        self.assertEqual(property_columns.hidden_columns(), ['locality'])
        self.assertTrue(menu.show_all.isEnabled())
        property_columns.set_hidden_columns(['source'])
        self.assertTrue(menu.items['locality'].isChecked())
        self.assertFalse(menu.items['source'].isChecked())
        menu.show_all.trigger()
        self.assertEqual(property_columns.hidden_columns(), [])

    def test_a_check_item_toggles_without_closing_the_menu(self):
        menu = property_columns.columns_menu()
        self.addCleanup(menu.deleteLater)
        action = menu.items['comment']
        with mock.patch.object(menu, 'activeAction', return_value=action), \
                mock.patch.object(QtWidgets.QMenu,
                                  'mouseReleaseEvent') as closes:
            menu.mouseReleaseEvent(mock.Mock())
        closes.assert_not_called()
        self.assertEqual(property_columns.hidden_columns(), ['comment'])

    def test_the_chips_offer_only_what_can_be_hidden(self):
        chips = property_columns.ColumnChips()
        self.addCleanup(chips.deleteLater)
        self.assertEqual(list(chips.chips),
                         ['nxt_type', 'source', 'locality', 'comment'])
        said = []
        chips.changed.connect(said.append)
        chips.chips['source'].setChecked(False)
        self.assertEqual(said, [['source']])
        chips.set_hidden(['comment'])
        self.assertTrue(chips.chips['source'].isChecked())
        self.assertFalse(chips.chips['comment'].isChecked())
        self.assertEqual(len(said), 1, 'showing a value is no change')


class PreferenceRow(unittest.TestCase):

    def setUp(self):
        keep_hidden_columns(self)
        property_columns.set_hidden_columns([])
        self.dialog = preference_editor.PreferenceEditor()
        self.addCleanup(self.dialog.deleteLater)
        self.chips = self.dialog.editors[property_columns.PREF_KEY]

    def test_the_chips_set_the_preference(self):
        self.chips.chips['comment'].setChecked(False)
        self.assertEqual(property_columns.hidden_columns(), ['comment'])

    def test_set_from_the_header_the_chips_follow(self):
        property_columns.set_hidden_columns(['locality'])
        self.assertFalse(self.chips.chips['locality'].isChecked())

    def test_reset_shows_every_column(self):
        property_columns.set_hidden_columns(['locality', 'source'])
        pref = [p for p in preference_editor.PREFERENCES
                if p.key == property_columns.PREF_KEY][0]
        self.dialog.reset(pref)
        self.assertEqual(property_columns.hidden_columns(), [])
        self.assertTrue(self.chips.chips['locality'].isChecked())


class TableColumns(unittest.TestCase):

    def setUp(self):
        keep_hidden_columns(self)
        property_columns.set_hidden_columns([])
        self.win = MainWindow(filepath=write_graph(self))
        self.win.show()
        self.win.model.set_selection(['/src'])
        app.processEvents()
        self.editor = self.win.findChild(PropertyEditor)
        self.header = self.editor.table_view.horizontalHeader()

    def tearDown(self):
        unsaved = mock.patch.object(stage_model.StageModel,
                                    'get_unsaved_changes', return_value=[])
        with unsaved:
            self.win.close()
            app.processEvents()
        self.win.deleteLater()
        app.processEvents()

    def shown(self):
        return [column for column in range(self.header.count())
                if not self.header.isSectionHidden(column)]

    def test_every_column_shows_by_default(self):
        self.assertEqual(self.shown(), list(range(6)))

    def test_hiding_one_hides_it_at_once_and_keeps_its_width(self):
        width = self.header.sectionSize(COLUMNS.source)
        property_columns.set_column_hidden('source', True)
        self.assertNotIn(COLUMNS.source, self.shown())
        property_columns.set_column_hidden('source', False)
        self.assertIn(COLUMNS.source, self.shown())
        self.assertEqual(self.header.sectionSize(COLUMNS.source), width)

    def test_another_node_keeps_them_hidden(self):
        property_columns.set_column_hidden('comment', True)
        self.win.model.set_selection(['/plain'])
        app.processEvents()
        self.assertNotIn(COLUMNS.comment, self.shown())

    def test_the_header_menu_hides_them(self):
        menu = self.editor.header_context_menu(self.header.rect().center())
        menu.items['locality'].setChecked(False)
        self.assertNotIn(COLUMNS.locality, self.shown())
        menu.close()

    def test_the_source_menu_is_layer_overrides(self):
        with mock.patch.object(QtWidgets.QMenu, 'popup') as popup:
            menus = []
            real = property_editor.opinions_menu

            def made(*args, **kwargs):
                menus.append(real(*args, **kwargs))
                return menus[-1]
            with mock.patch.object(property_editor, 'opinions_menu', made):
                table = self.editor.table_view
                model = table.model()
                row = [r for r in range(model.rowCount())
                       if model.index(r, COLUMNS.name).data() == 'size'][0]
                rect = table.visualRect(model.index(row, COLUMNS.source))
                self.editor.custom_context_menu(rect.center())
        self.assertTrue(popup.called)
        self.assertEqual(menus[0].title(), 'Layer Overrides')


if __name__ == '__main__':
    unittest.main()
