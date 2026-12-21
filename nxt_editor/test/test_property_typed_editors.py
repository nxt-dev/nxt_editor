"""Attribute values are edited by their type in the Property Editor.

A number opens in a field with arrows that step it, which still takes
anything typed, a token say. True and False have a check box to click. A
list or a tuple opens in a dialog of its items, to add, remove, edit,
reorder and sort them, or to fill with what is selected in the host, and Edit as
Text in the right click menu types it instead.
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

# Internal
from nxt import DATA_STATE
from nxt_editor import stage_model
from nxt_editor.integration import hosts
from nxt_editor.dialogs import NxtConfirmDialog
from nxt_editor.dockwidgets import attr_editors
from nxt_editor.dockwidgets.property_editor import (COLUMNS, PropertyEditor,
                                                    TokenLineEdit,
                                                    TokenTextEdit)

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor.main_window import MainWindow  # noqa: E402

GRAPH = {'version': '1.17', 'alias': 'typed', 'color': '#0052aa',
         'nodes': {
             '/node': {'attrs': {'count': {'value': '5'},
                                 'weight': {'value': '0.25'},
                                 'mirror': {'value': 'True'},
                                 'side': {'value': 'left'},
                                 'joints': {'value': "['hip', 'knee']"},
                                 'pair': {'value': '(1, 2)'},
                                 'made': {'value': '[${count}, 2]'},
                                 'linked_flag': {'value': '${mirror}'},
                                 'linked_count': {'value': '${count}'},
                                 'linked_list': {'value': '${joints}'},
                                 'linked_side': {'value': '${side}'}}}}}


class Texts(unittest.TestCase):
    """The text each editor gives back."""

    def test_an_int_steps_by_one(self):
        self.assertEqual(attr_editors.stepped_text('5', 1), '6')
        self.assertEqual(attr_editors.stepped_text(' -1 ', -2), '-3')

    def test_a_float_steps_by_a_tenth_and_keeps_its_decimals(self):
        self.assertEqual(attr_editors.stepped_text('0.25', 1), '0.35')
        self.assertEqual(attr_editors.stepped_text('0.1', 2), '0.3')
        self.assertEqual(attr_editors.stepped_text('1.50', -1), '1.40')

    def test_a_float_stays_a_float(self):
        self.assertEqual(attr_editors.stepped_text('1e2', 10), '101.0')
        self.assertEqual(attr_editors.stepped_text('0.9', 1), '1.0')

    def test_what_is_not_a_number_does_not_step(self):
        for text in ('', 'left', '${count}', 'True', 'nan', '[1]'):
            self.assertIsNone(attr_editors.stepped_text(text, 1), text)

    def test_item_text_reads_back_as_the_same_value(self):
        values = ['hip', 'arm 1', '5', 5, 0.5, None, 'None', True, '',
                  "it's", '${side}_arm', [1, 'a'], ' padded', "'quoted'",
                  'pCube1.vtx[0:3]']
        for value in values:
            text = attr_editors.item_text(value)
            parsed = attr_editors.parse_item(text)
            self.assertEqual(repr(parsed), repr(value), text)

    def test_names_are_shown_without_quotes(self):
        self.assertEqual(attr_editors.item_text('hip'), 'hip')
        self.assertEqual(attr_editors.item_text('5'), "'5'")
        self.assertEqual(attr_editors.item_text(5), '5')

    def test_pasted_text_is_a_list_lines_or_commas(self):
        self.assertEqual(attr_editors.pasted_items("['a', 2]"), ['a', 2])
        self.assertEqual(attr_editors.pasted_items('a\nb\n\n3\n'),
                         ['a', 'b', 3])
        self.assertEqual(attr_editors.pasted_items('a, b'), ['a', 'b'])
        self.assertEqual(attr_editors.pasted_items('one name'),
                         ['one name'])


class FakeHost(hosts.Host):
    """A host with a selection, which has nothing until told."""
    key = 'fake'
    name = 'Fake'
    has_selection = True

    def __init__(self):
        super(FakeHost, self).__init__(None)


class Base(unittest.TestCase):

    def setUp(self):
        self.host = FakeHost()
        in_host = mock.patch.object(attr_editors.hosts, 'current',
                                    lambda: self.host)
        in_host.start()
        self.addCleanup(in_host.stop)
        self.tmp = tempfile.mkdtemp(prefix='nxt_typed_editors_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        path = os.path.join(self.tmp, 'typed.nxt')
        with open(path, 'w') as fp:
            json.dump(GRAPH, fp)
        # Discard is the answer wherever a changed list is closed.
        confirm = mock.patch.object(NxtConfirmDialog, 'show_message',
                                    return_value=True)
        self.confirm = confirm.start()
        self.addCleanup(confirm.stop)
        self.win = MainWindow(filepath=path)
        self.win.show()
        self.model = self.win.model
        self.model.set_selection(['/node'])
        app.processEvents()
        self.editor = self.win.findChild(PropertyEditor)
        self.table = self.editor.table_view
        self.delegate = self.table.value_delegate

    def tearDown(self):
        self.model.data_state = DATA_STATE.RAW
        if self.delegate.list_editor is not None:
            self.delegate.list_editor.reject()
        unsaved = mock.patch.object(stage_model.StageModel,
                                    'get_unsaved_changes', return_value=[])
        with unsaved:
            self.win.close()
            app.processEvents()
        self.win.deleteLater()
        app.processEvents()

    def index(self, attr_name, column=COLUMNS.value):
        """The table's index for an attribute, as the view has it."""
        proxy = self.editor.proxy_model
        for row in range(proxy.rowCount()):
            if proxy.index(row, COLUMNS.name).data() == attr_name:
                return proxy.index(row, column)
        self.fail('No row for ' + attr_name)

    def value(self, attr_name):
        return self.model.get_node_attr_value(
            '/node', attr_name, self.model.comp_layer,
            data_state=DATA_STATE.RAW, as_string=True)

    def open_editor(self, attr_name):
        index = self.index(attr_name)
        self.table.scrollTo(index)
        app.processEvents()
        self.table.edit(index)
        app.processEvents()
        return self.table.indexWidget(index)

    def commit(self, widget):
        self.delegate.commitData.emit(widget)
        self.delegate.closeEditor.emit(
            widget, QtWidgets.QAbstractItemDelegate.NoHint)
        app.processEvents()


class Numbers(Base):

    def test_a_number_opens_in_a_field_with_arrows(self):
        for attr_name in ('count', 'weight'):
            widget = self.open_editor(attr_name)
            self.assertIsInstance(widget, attr_editors.NumberEdit)
            self.assertEqual(widget.text(), self.value(attr_name))
            self.commit(widget)

    def test_it_types_in_a_line_edit_that_completes_tokens(self):
        widget = self.open_editor('count')
        self.assertIsInstance(widget.lineEdit(), TokenLineEdit)

    def test_stepping_sets_the_value_when_accepted(self):
        widget = self.open_editor('count')
        widget.stepBy(3)
        self.assertEqual(self.value('count'), '5')
        self.commit(widget)
        self.assertEqual(self.value('count'), '8')

    def test_keys_step_and_return_accepts(self):
        widget = self.open_editor('count')
        QTest.keyClick(widget, QtCore.Qt.Key_Up)
        QTest.keyClick(widget, QtCore.Qt.Key_PageUp)
        self.assertEqual(widget.text(), '16')
        QTest.keyClick(widget, QtCore.Qt.Key_Return)
        app.processEvents()
        self.assertEqual(self.value('count'), '16')
        self.assertIsNone(self.table.indexWidget(self.index('count')))

    def test_a_float_steps_by_tenths(self):
        widget = self.open_editor('weight')
        widget.stepBy(-1)
        self.commit(widget)
        self.assertEqual(self.value('weight'), '0.15')

    def test_a_token_can_be_typed_in_place_of_a_number(self):
        widget = self.open_editor('count')
        widget.set_text('${weight}')
        self.assertEqual(widget.stepEnabled(),
                         QtWidgets.QAbstractSpinBox.StepNone)
        self.commit(widget)
        self.assertEqual(self.value('count'), '${weight}')

    def test_other_values_are_still_typed(self):
        for attr_name in ('side', 'mirror'):
            widget = self.open_editor(attr_name)
            self.assertIsInstance(widget, TokenTextEdit, attr_name)
            self.commit(widget)


class Bools(Base):

    def test_a_bool_has_a_check_box(self):
        index = self.index('mirror')
        self.assertEqual(index.data(QtCore.Qt.CheckStateRole),
                         QtCore.Qt.Checked)
        self.assertTrue(index.flags() & QtCore.Qt.ItemIsUserCheckable)

    def test_other_values_have_none(self):
        for attr_name in ('count', 'side', 'joints'):
            index = self.index(attr_name)
            self.assertIsNone(index.data(QtCore.Qt.CheckStateRole))
            self.assertFalse(index.flags() &
                             QtCore.Qt.ItemIsUserCheckable)

    def test_clicking_it_sets_the_other_value_as_one_undo(self):
        proxy = self.editor.proxy_model
        proxy.setData(self.index('mirror'), QtCore.Qt.Unchecked,
                      QtCore.Qt.CheckStateRole)
        app.processEvents()
        self.assertEqual(self.value('mirror'), 'False')
        self.assertEqual(self.index('mirror').data(
            QtCore.Qt.CheckStateRole), QtCore.Qt.Unchecked)
        self.model.undo()
        app.processEvents()
        self.assertEqual(self.value('mirror'), 'True')

    def check_rect(self, attr_name):
        option = QtWidgets.QStyleOptionViewItem()
        option.rect = self.table.visualRect(self.index(attr_name))
        option.widget = self.table
        return self.delegate.check_rect(option)

    def test_its_check_box_is_drawn_here_not_by_the_style(self):
        option = QtWidgets.QStyleOptionViewItem()
        self.delegate.initStyleOption(option, self.index('mirror'))
        self.assertFalse(option.features &
                         QtWidgets.QStyleOptionViewItem.HasCheckIndicator)
        self.assertEqual(option.text, '')

    def test_clicking_its_box_switches_it(self):
        point = self.check_rect('mirror').center()
        QTest.mouseClick(self.table.viewport(), QtCore.Qt.LeftButton,
                         QtCore.Qt.NoModifier, point)
        app.processEvents()
        self.assertEqual(self.value('mirror'), 'False')
        # Beside the box it does not.
        cell = self.table.visualRect(self.index('mirror'))
        QTest.mouseClick(self.table.viewport(), QtCore.Qt.LeftButton,
                         QtCore.Qt.NoModifier,
                         QtCore.QPoint(cell.right() - 6, cell.center().y()))
        app.processEvents()
        self.assertEqual(self.value('mirror'), 'False')

    def test_space_switches_it(self):
        index = self.index('mirror')
        self.table.setCurrentIndex(index)
        self.table.setFocus()
        QTest.keyClick(self.table.viewport(), QtCore.Qt.Key_Space)
        app.processEvents()
        self.assertEqual(self.value('mirror'), 'False')

    def test_a_locked_editor_has_no_check_box_to_click(self):
        self.editor.locked = True
        self.addCleanup(setattr, self.editor, 'locked', False)
        index = self.index('mirror')
        self.assertFalse(index.flags() & QtCore.Qt.ItemIsUserCheckable)
        self.assertFalse(self.editor.proxy_model.setData(
            index, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole))
        self.assertEqual(self.value('mirror'), 'True')


class Lists(Base):

    def open_list(self, attr_name):
        self.assertIsNone(self.open_editor(attr_name))
        app.processEvents()
        dialog = self.delegate.list_editor
        self.assertIsInstance(dialog, attr_editors.ListEditor)
        self.assertEqual(dialog.attr_name, attr_name)
        return dialog

    def test_a_list_opens_in_a_dialog_of_its_items(self):
        dialog = self.open_list('joints')
        self.assertTrue(dialog.isVisible())
        self.assertEqual(dialog.item_list.texts(), ['hip', 'knee'])

    def test_ok_sets_the_list_as_one_undo(self):
        dialog = self.open_list('joints')
        dialog.item_list.add_values(['ankle', 3])
        self.assertEqual(self.value('joints'), "['hip', 'knee']")
        dialog.accept()
        app.processEvents()
        self.assertEqual(self.value('joints'),
                         "['hip', 'knee', 'ankle', 3]")
        self.model.undo()
        self.assertEqual(self.value('joints'), "['hip', 'knee']")

    def test_cancel_and_an_unchanged_list_set_nothing(self):
        undos = self.model.undo_stack.count()
        dialog = self.open_list('joints')
        dialog.item_list.add_values(['ankle'])
        dialog.reject()
        dialog = self.open_list('joints')
        dialog.accept()
        app.processEvents()
        self.assertEqual(self.value('joints'), "['hip', 'knee']")
        self.assertEqual(self.model.undo_stack.count(), undos)

    def test_a_tuple_stays_a_tuple(self):
        dialog = self.open_list('pair')
        dialog.item_list.add_values([3])
        dialog.accept()
        self.assertEqual(self.value('pair'), '(1, 2, 3)')

    def test_items_are_removed_and_moved(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.add_values(['ankle', 'toe'])
        items.clearSelection()
        items.item(3).setSelected(True)
        items.move_selected(-1)
        self.assertEqual(items.texts(), ['hip', 'knee', 'toe', 'ankle'])
        items.move_selected(1)
        items.move_selected(1)
        self.assertEqual(items.texts(), ['hip', 'knee', 'ankle', 'toe'])
        items.clearSelection()
        items.item(0).setSelected(True)
        items.item(2).setSelected(True)
        items.remove_selected()
        self.assertEqual(items.texts(), ['knee', 'toe'])

    def test_several_items_move_together(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.add_values(['ankle'])
        items.clearSelection()
        items.item(0).setSelected(True)
        items.item(1).setSelected(True)
        items.move_selected(1)
        self.assertEqual(items.texts(), ['ankle', 'hip', 'knee'])
        self.assertEqual(items.selected_rows(), [1, 2])

    def test_an_edited_item_is_read_as_typed(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.item(0).setText('2')
        items.item(1).setText("'2'")
        items.add_value('').setText('  ')
        self.assertEqual(dialog.value_text(), "[2, '2']")

    def test_the_host_selection_is_added_once(self):
        dialog = self.open_list('joints')
        for button in dialog.host_buttons:
            self.assertFalse(button.isHidden())
        with mock.patch.object(self.host, 'selected_names',
                               return_value=['knee', 'ankle', 'ankle']):
            dialog.add_selected()
            self.assertEqual(dialog.item_list.texts(),
                             ['hip', 'knee', 'ankle'])
            dialog.replace_with_selected()
        self.assertEqual(dialog.item_list.texts(),
                         ['knee', 'ankle', 'ankle'])

    def test_items_are_selected_in_the_host(self):
        dialog = self.open_list('joints')
        with mock.patch.object(self.host, 'select_names') as select:
            dialog.select_items()
            select.assert_called_once_with(['hip', 'knee'])
            select.reset_mock()
            dialog.item_list.item(1).setSelected(True)
            dialog.select_items()
            select.assert_called_once_with(['knee'])

    def test_standalone_has_no_host_buttons(self):
        self.host = None
        dialog = self.open_list('joints')
        for button in dialog.host_buttons:
            self.assertTrue(button.isHidden())

    def test_a_node_that_is_gone_is_not_set(self):
        dialog = self.open_list('joints')
        dialog.item_list.add_values(['ankle'])
        dialog.node_path = '/gone'
        self.assertFalse(dialog.apply())

    def test_ok_on_a_node_that_is_gone_asks_before_closing(self):
        dialog = self.open_list('joints')
        dialog.item_list.add_values(['ankle'])
        dialog.node_path = '/gone'
        with mock.patch.object(NxtConfirmDialog, 'show_message',
                               return_value=False) as confirm:
            dialog.accept()
            confirm.assert_called_once()
        self.assertTrue(dialog.isVisible())
        with mock.patch.object(NxtConfirmDialog, 'show_message',
                               return_value=True):
            dialog.accept()
        self.assertFalse(dialog.isVisible())

    def test_an_item_of_only_spaces_is_kept(self):
        self.assertEqual(attr_editors.item_text(' '), "' '")
        self.assertEqual(attr_editors.parse_item("' '"), ' ')
        dialog = attr_editors.ListEditor(self.model, '/node', 'x',
                                         "['a', ' ', '']")
        self.addCleanup(dialog.deleteLater)
        self.assertFalse(dialog.changed())
        self.assertEqual(dialog.value_text(), "['a', ' ', '']")

    def test_a_long_list_is_looked_at_once_per_change(self):
        dialog = self.open_list('joints')
        names = ['joint_{}'.format(number) for number in range(400)]
        with mock.patch.object(dialog, 'refresh',
                               wraps=dialog.refresh) as refresh:
            dialog.item_list.add_values(names)
            self.assertLessEqual(refresh.call_count, 2)
            refresh.reset_mock()
            dialog.item_list.sort_items()
            self.assertLessEqual(refresh.call_count, 2)
            refresh.reset_mock()
            dialog.item_list.selectAll()
            dialog.item_list.remove_selected()
            self.assertLessEqual(refresh.call_count, 3)
        self.assertEqual(dialog.item_list.count(), 0)
        self.assertTrue(dialog.changed())
        self.assertFalse(dialog.remove_button.isEnabled())

    def test_return_on_the_list_types_in_the_item_and_does_not_close(self):
        dialog = self.open_list('joints')
        item_list = dialog.item_list
        item_list.setCurrentRow(0)
        QtWidgets.QApplication.sendEvent(item_list, QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, QtCore.Qt.Key_Return,
            QtCore.Qt.NoModifier))
        self.assertTrue(dialog.isVisible())
        self.assertEqual(item_list.state(),
                         QtWidgets.QAbstractItemView.EditingState)

    def test_sorting_takes_any_text(self):
        dialog = self.open_list('joints')
        dialog.item_list.set_texts(['arm_10', 'x²', 'arm_2', '²'])
        dialog.item_list.sort_items()
        texts = dialog.item_list.texts()
        self.assertLess(texts.index('arm_2'), texts.index('arm_10'))

    def test_a_quoted_name_is_asked_about_without_its_quotes(self):
        dialog = self.open_list('joints')
        asked = []

        def existing(names):
            asked.extend(names)
            return ['5']
        dialog.item_list.set_values(['5', 'elbow'])
        with mock.patch.object(self.host, 'existing_names', existing):
            dialog.check_host()
        self.assertEqual(sorted(asked), ['5', 'elbow'])
        self.assertEqual(dialog.item_list.missing, frozenset(['elbow']))

    def test_a_list_that_cannot_be_written_back_is_typed(self):
        self.assertTrue(attr_editors.editable_list("['a', (1, 2)]"))
        self.assertFalse(attr_editors.editable_list('[1e999]'))
        self.assertFalse(attr_editors.editable_list('[${count'))
        self.assertFalse(attr_editors.editable_list("'a'"))

    def test_a_float_keeps_all_its_digits_when_stepped(self):
        self.assertEqual(
            attr_editors.stepped_text('12345678901234567890123456789012.5',
                                      10),
            '12345678901234567890123456789013.5')

    def test_tabbing_into_a_list_does_not_open_the_dialog(self):
        self.delegate.tabbing = True
        self.addCleanup(setattr, self.delegate, 'tabbing', False)
        self.table.edit(self.index('joints'))
        app.processEvents()
        self.assertIsNone(self.delegate.list_editor)
        self.assertIsInstance(self.table.indexWidget(self.index('joints')),
                              TokenTextEdit)

    def test_edit_as_text_types_the_list(self):
        index = self.index('joints')
        self.assertTrue(self.delegate.has_own_editor(index))
        self.assertFalse(self.delegate.has_own_editor(self.index('count')))
        self.editor.edit_value_as_text(
            QtCore.QPersistentModelIndex(index))
        app.processEvents()
        widget = self.table.indexWidget(self.index('joints'))
        self.assertIsInstance(widget, TokenTextEdit)
        self.assertFalse(self.delegate.as_text)
        widget.setText("['${side}_hip']")
        self.commit(widget)
        self.assertEqual(self.value('joints'), "['${side}_hip']")

    def test_opening_another_list_closes_the_first(self):
        first = self.open_list('joints')
        closed = []
        first.finished.connect(closed.append)
        second = self.open_list('pair')
        self.assertIsNot(first, second)
        self.assertEqual(closed, [QtWidgets.QDialog.Rejected])
        self.assertTrue(second.isVisible())


    def test_it_has_only_ok_and_cancel(self):
        dialog = self.open_list('joints')
        box = QtWidgets.QDialogButtonBox
        self.assertEqual(
            [dialog.buttons.standardButton(button)
             for button in dialog.buttons.buttons()].count(box.Apply), 0)
        self.assertIsNotNone(dialog.buttons.button(box.Ok))
        self.assertIsNotNone(dialog.buttons.button(box.Cancel))
        self.assertEqual(len(dialog.buttons.buttons()), 2)

    def test_reset_puts_the_list_back(self):
        dialog = self.open_list('joints')
        self.assertFalse(dialog.reset_button.isEnabled())
        dialog.item_list.reverse_items()
        self.assertTrue(dialog.reset_button.isEnabled())
        dialog.reset_button.click()
        self.assertEqual(dialog.item_list.texts(), ['hip', 'knee'])
        self.assertFalse(dialog.changed())

    def test_the_buttons_need_something_to_act_on(self):
        dialog = self.open_list('joints')
        for button in (dialog.remove_button, dialog.up_button,
                       dialog.down_button):
            self.assertFalse(button.isEnabled())
        dialog.item_list.item(0).setSelected(True)
        self.assertTrue(dialog.remove_button.isEnabled())
        self.assertFalse(dialog.up_button.isEnabled())
        self.assertTrue(dialog.down_button.isEnabled())
        dialog.down_button.click()
        self.assertEqual(dialog.item_list.texts(), ['knee', 'hip'])
        self.assertTrue(dialog.up_button.isEnabled())
        self.assertFalse(dialog.down_button.isEnabled())

    def test_it_says_how_many_items_there_are(self):
        dialog = self.open_list('joints')
        self.assertEqual(dialog.status.text(), '2 items')
        dialog.item_list.item(0).setSelected(True)
        self.assertEqual(dialog.status.text(), '2 items, 1 selected')
        dialog.item_list.remove_selected()
        dialog.item_list.clearSelection()
        self.assertEqual(dialog.status.text(), '1 item')

    def test_an_item_shows_its_type(self):
        for text, kind in (('hip', 'str'), ("'5'", 'str'), ('5', 'int'),
                           ('0.5', 'float'), ('True', 'bool'),
                           ('None', 'None'), ('[1]', 'list'),
                           ('${side}_arm', 'str')):
            self.assertEqual(attr_editors.item_type(text), kind, text)

    def test_a_new_item_goes_after_the_selected_ones(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.item(0).setSelected(True)
        items.edit_new()
        app.processEvents()
        self.assertEqual(items.texts(), ['hip', '', 'knee'])
        self.assertEqual(items.currentRow(), 1)
        self.assertEqual(items.state(),
                         QtWidgets.QAbstractItemView.EditingState)

    def test_items_are_typed_in_a_line_edit_that_completes_tokens(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.edit_new()
        app.processEvents()
        widget = items.indexWidget(items.currentIndex())
        self.assertIsInstance(widget, TokenLineEdit)
        self.assertEqual(widget.node_path, '/node')

    def test_return_goes_on_to_the_next_item_and_a_blank_one_ends(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.edit_new()
        app.processEvents()
        widget = items.indexWidget(items.currentIndex())
        QTest.keyClicks(widget, 'ankle')
        QTest.keyClick(widget, QtCore.Qt.Key_Return)
        # The next item is started once the first has closed.
        app.processEvents()
        app.processEvents()
        self.assertEqual(items.texts(), ['hip', 'knee', 'ankle', ''])
        self.assertTrue(dialog.isVisible())
        widget = items.indexWidget(items.currentIndex())
        self.assertIsNotNone(widget)
        QTest.keyClick(widget, QtCore.Qt.Key_Return)
        app.processEvents()
        self.assertEqual(items.texts(), ['hip', 'knee', 'ankle'])
        self.assertEqual(items.state(),
                         QtWidgets.QAbstractItemView.NoState)
        self.assertTrue(dialog.isVisible())

    def test_items_are_duplicated_after_themselves(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.add_values([5])
        items.clearSelection()
        items.item(0).setSelected(True)
        items.item(2).setSelected(True)
        items.duplicate_selected()
        self.assertEqual(items.texts(), ['hip', 'knee', '5', 'hip', '5'])
        self.assertEqual(items.selected_rows(), [3, 4])
        self.assertEqual(dialog.value_text(),
                         "['hip', 'knee', 5, 'hip', 5]")

    def test_items_are_sorted_with_their_numbers_in_order(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.set_values(['arm_10', 'Arm_2', 'leg', 'arm_1', 3, '10'])
        items.sort_items()
        self.assertEqual(items.texts(),
                         ['3', "'10'", 'arm_1', 'Arm_2', 'arm_10', 'leg'])
        # What they are is kept: the 3 a number, the 10 a string.
        self.assertEqual(items.values()[:2], [3, '10'])
        items.reverse_items()
        self.assertEqual(items.texts()[0], 'leg')

    def test_duplicates_are_removed_keeping_the_first(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.set_values(['hip', 'knee', 'hip', 5, '5', 5])
        self.assertEqual(items.remove_duplicates(), 2)
        self.assertEqual(dialog.value_text(), "['hip', 'knee', 5, '5']")
        self.assertEqual(items.remove_duplicates(), 0)

    def test_the_right_click_menu_acts_on_the_list(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        actions = {action.text(): action
                   for action in items.menu().actions() if action.text()}
        self.assertFalse(actions['Remove'].isEnabled())
        self.assertTrue(actions['Sort A to Z'].isEnabled())
        actions['Reverse'].trigger()
        self.assertEqual(items.texts(), ['knee', 'hip'])
        items.item(0).setSelected(True)
        actions = {action.text(): action
                   for action in items.menu().actions() if action.text()}
        actions['Remove'].trigger()
        self.assertEqual(items.texts(), ['hip'])

    def test_keys_move_and_duplicate_the_selected_items(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.setCurrentRow(0)
        QTest.keyClick(items, QtCore.Qt.Key_Down, QtCore.Qt.AltModifier)
        self.assertEqual(items.texts(), ['knee', 'hip'])
        QTest.keyClick(items, QtCore.Qt.Key_D, QtCore.Qt.ControlModifier)
        self.assertEqual(items.texts(), ['knee', 'hip', 'hip'])

    def test_what_the_host_does_not_have_is_marked(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        self.assertEqual(items.missing, frozenset())
        with mock.patch.object(self.host, 'existing_names',
                               return_value=['hip']) as existing:
            items.add_values(['${side}_arm', 5])
            app.processEvents()
            # Only names are asked about, not numbers, and a token by
            # what it resolves to.
            existing.assert_called_with(['hip', 'knee', 'left_arm'])
            self.assertEqual(items.missing,
                             frozenset(['knee', '${side}_arm']))
            self.assertEqual(dialog.status.text(),
                             '4 items, 2 selected, 2 not in the scene')
            self.assertTrue(dialog.select_button.toolTip().startswith(
                'Select in Fake'))
        # A list the host has none of is not a list of its objects.
        with mock.patch.object(self.host, 'existing_names',
                               return_value=[]):
            dialog.check_host()
        self.assertEqual(items.missing, frozenset())

    def test_cancel_drops_any_changes_without_asking(self):
        # Typed in the line under the items, as well as in the items.
        dialog = self.open_list('joints')
        dialog.item_list.add_values(['ankle'])
        dialog.text_field.setFocus()
        dialog.text_field.selectAll()
        QTest.keyClicks(dialog.text_field, "['a', 'b', 'c']")
        self.assertTrue(dialog.changed())
        dialog.buttons.button(QtWidgets.QDialogButtonBox.Cancel).click()
        app.processEvents()
        self.confirm.assert_not_called()
        self.assertFalse(dialog.isVisible())
        self.assertEqual(self.value('joints'), "['hip', 'knee']")

    def test_another_list_brings_a_changed_one_forward(self):
        dialog = self.open_list('joints')
        dialog.item_list.add_values(['ankle'])
        # Its changes are not thrown away unseen.
        self.assertIs(self.delegate.edit_list('pair', '(1, 2)'), dialog)
        self.assertEqual(dialog.attr_name, 'joints')
        self.assertTrue(dialog.isVisible())
        self.confirm.assert_not_called()
        dialog.reject()
        self.assertFalse(dialog.isVisible())
        self.assertEqual(self.value('joints'), "['hip', 'knee']")

    def test_double_clicking_under_the_items_adds_one(self):
        dialog = self.open_list('joints')
        items = dialog.item_list
        items.item(0).setSelected(True)
        QTest.mouseDClick(items.viewport(), QtCore.Qt.LeftButton,
                          pos=QtCore.QPoint(40, items.viewport().height() - 5))
        app.processEvents()
        self.assertEqual(items.texts(), ['hip', 'knee', ''])
        self.assertEqual(items.state(),
                         QtWidgets.QAbstractItemView.EditingState)


class ByType(Base):
    """Edit Values by Type, on by default, and every value typed when
    it is off."""

    def setUp(self):
        super(ByType, self).setUp()
        self.addCleanup(attr_editors.set_by_type, attr_editors.by_type())

    def test_it_is_on_by_default(self):
        with mock.patch.dict(attr_editors.user_dir.user_prefs, clear=True):
            del attr_editors._by_type[:]
            self.assertTrue(attr_editors.by_type())

    def test_off_every_value_is_typed(self):
        self.win.view_actions.values_by_type_action.setChecked(False)
        self.assertFalse(attr_editors.by_type())
        index = self.index('mirror')
        self.assertIsNone(index.data(QtCore.Qt.CheckStateRole))
        self.assertFalse(index.flags() & QtCore.Qt.ItemIsUserCheckable)
        self.assertFalse(self.delegate.has_own_editor(self.index('joints')))
        self.assertFalse(self.delegate.steps(self.index('count')))
        self.assertIsInstance(self.open_editor('joints'), TokenTextEdit)
        self.assertIsNone(self.delegate.list_editor)
        self.win.view_actions.values_by_type_action.setChecked(True)
        self.assertEqual(self.index('mirror').data(QtCore.Qt.CheckStateRole),
                         QtCore.Qt.Checked)


class NumberArrows(Base):
    """A number is stepped by the arrows before it, where a bool has its
    check box."""

    def arrows(self, index):
        option = QtWidgets.QStyleOptionViewItem()
        option.rect = self.table.visualRect(index)
        option.widget = self.table
        return self.delegate.arrows_rect(option)

    def click(self, index, up):
        rect = NumberArrows.arrows(self, index)
        x = rect.center().x()
        y = rect.top() + (rect.height() // 4 if up else
                          rect.height() * 3 // 4)
        QTest.mouseClick(self.table.viewport(), QtCore.Qt.LeftButton,
                         QtCore.Qt.NoModifier, QtCore.QPoint(x, y))
        app.processEvents()

    def test_only_numbers_step(self):
        self.assertTrue(self.delegate.steps(self.index('count')))
        self.assertTrue(self.delegate.steps(self.index('weight')))
        for attr_name in ('side', 'mirror', 'joints'):
            self.assertFalse(self.delegate.steps(self.index(attr_name)))

    def test_a_click_steps_it_as_one_undo(self):
        self.click(self.index('count'), up=True)
        self.assertEqual(self.value('count'), '6')
        self.assertIsNone(self.table.indexWidget(self.index('count')))
        self.click(self.index('weight'), up=False)
        self.assertEqual(self.value('weight'), '0.15')
        self.model.undo()
        self.assertEqual(self.value('weight'), '0.25')

    def test_they_are_at_the_left_where_a_check_box_is(self):
        arrows = self.arrows(self.index('count'))
        cell = self.table.visualRect(self.index('count'))
        self.assertLess(arrows.right(), cell.left() + cell.width() // 4)
        option = QtWidgets.QStyleOptionViewItem()
        option.rect = self.table.visualRect(self.index('mirror'))
        option.widget = self.table
        check = self.delegate.check_rect(option)
        self.assertLessEqual(abs(arrows.center().x() - check.center().x()),
                             1)

    def test_a_click_beside_them_does_not_step(self):
        rect = self.table.visualRect(self.index('count'))
        QTest.mouseClick(self.table.viewport(), QtCore.Qt.LeftButton,
                         QtCore.Qt.NoModifier,
                         QtCore.QPoint(rect.right() - 8, rect.center().y()))
        app.processEvents()
        self.assertEqual(self.value('count'), '5')

    def test_a_locked_editor_does_not_step(self):
        self.editor.locked = True
        self.addCleanup(setattr, self.editor, 'locked', False)
        self.assertFalse(self.delegate.steps(self.index('count')))


class ResolvedItems(Base):
    """Items with tokens show and are used by what they resolve to."""

    def open_list(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.item_list.set_values(['hip', '${side}_arm'])
        dialog.check_host()
        return dialog

    def test_an_item_shows_what_it_resolves_to(self):
        dialog = self.open_list()
        self.assertEqual(dialog.item_list.resolved,
                         {'${side}_arm': 'left_arm'})
        self.assertEqual(dialog.item_list.resolved_text('hip'), 'hip')

    def test_items_are_selected_by_what_they_resolve_to(self):
        dialog = self.open_list()
        with mock.patch.object(self.host, 'select_names') as select:
            dialog.select_items()
        select.assert_called_once_with(['hip', 'left_arm'])

    def test_what_an_item_resolves_to_is_not_added_again(self):
        dialog = self.open_list()
        with mock.patch.object(self.host, 'selected_names',
                               return_value=['left_arm', 'toe']):
            dialog.add_selected()
        self.assertEqual(dialog.item_list.texts(),
                         ['hip', '${side}_arm', 'toe'])


class ListText(Base):
    """The whole value as a line of text, to type or paste it."""

    def test_it_shows_the_value_and_follows_the_items(self):
        dialog = Lists.open_list(self, 'joints')
        self.assertEqual(dialog.text_field.text(), "['hip', 'knee']")
        dialog.item_list.add_values(['ankle'])
        self.assertEqual(dialog.text_field.text(),
                         "['hip', 'knee', 'ankle']")

    def test_a_list_typed_becomes_the_items(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.text_field.setFocus()
        dialog.text_field.selectAll()
        QTest.keyClicks(dialog.text_field, "('a', 'b')")
        self.assertEqual(dialog.item_list.texts(), ['a', 'b'])
        dialog.accept()
        self.assertEqual(self.value('joints'), "('a', 'b')")

    def test_anything_else_is_set_as_typed(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.text_field.setFocus()
        dialog.text_field.selectAll()
        QTest.keyClicks(dialog.text_field, '${made}')
        self.assertEqual(dialog.status.text(), 'Not a list: set as typed')
        self.assertTrue(dialog.changed())
        # The items are left as they were.
        self.assertEqual(dialog.item_list.texts(), ['hip', 'knee'])
        dialog.reset()
        self.assertEqual(dialog.text_field.text(), "['hip', 'knee']")
        dialog.text_field.selectAll()
        QTest.keyClicks(dialog.text_field, '${made}')
        dialog.accept()
        self.assertEqual(self.value('joints'), '${made}')


class Tokens(Base):
    """A value from a token is edited by the type of what it resolves to,
    and a token in a list is kept as a token, not made a string."""

    def test_items_read_tokens_as_they_are(self):
        value = attr_editors.read_literal("[${a}, '${b}_x', (${c},)]")
        self.assertIsInstance(value[0], attr_editors.Token)
        self.assertEqual(repr(value), "[${a}, '${b}_x', (${c},)]")
        self.assertNotIsInstance(value[1], attr_editors.Token)
        self.assertTrue(attr_editors.editable_list('[${a}, 2]'))
        self.assertTrue(attr_editors.editable_list('[${/n.${a}}, "}"]'))

    def test_a_string_of_only_a_token_is_quoted_to_tell_it_apart(self):
        self.assertEqual(attr_editors.item_text('${a}'), "'${a}'")
        token = attr_editors.parse_item('${a}')
        self.assertIsInstance(token, attr_editors.Token)
        self.assertEqual(attr_editors.item_text(token), '${a}')
        self.assertNotIsInstance(attr_editors.parse_item('${a}_x'),
                                 attr_editors.Token)

    def test_a_token_item_is_set_as_a_token(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.item_list.add_values([attr_editors.parse_item('${count}')])
        self.assertEqual(dialog.item_list.item_type('${count}'), 'int')
        dialog.accept()
        self.assertEqual(self.value('joints'), "['hip', 'knee', ${count}]")

    def test_a_token_that_is_a_word_is_set_as_a_string(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.item_list.add_values([attr_editors.parse_item('${side}')])
        dialog.accept()
        self.assertEqual(self.value('joints'),
                         "['hip', 'knee', '${side}']")

    def test_a_list_with_tokens_opens_again_with_them(self):
        dialog = Lists.open_list(self, 'made')
        self.assertEqual(dialog.item_list.texts(), ['${count}', '2'])
        # Resolved, as the editor shows values, and raw to type in.
        self.assertEqual(dialog.text_field.text(), '[5, 2]')
        dialog.show_text(raw=True)
        self.assertEqual(dialog.text_field.text(), '[${count}, 2]')
        self.assertFalse(dialog.changed())

    def test_a_bool_from_a_token_has_a_check_box(self):
        index = self.index('linked_flag')
        self.assertEqual(index.data(QtCore.Qt.CheckStateRole),
                         QtCore.Qt.Checked)
        self.editor.proxy_model.setData(index, QtCore.Qt.Unchecked,
                                        QtCore.Qt.CheckStateRole)
        app.processEvents()
        self.assertEqual(self.value('linked_flag'), 'False')
        self.model.undo()
        app.processEvents()
        self.assertEqual(self.value('linked_flag'), '${mirror}')

    def test_a_number_from_a_token_steps(self):
        self.assertTrue(self.delegate.steps(self.index('linked_count')))
        # Typed, it is its token.
        widget = self.open_editor('linked_count')
        self.assertIsInstance(widget, TokenTextEdit)
        self.assertEqual(widget.text(), '${count}')
        self.commit(widget)
        NumberArrows.click(self, self.index('linked_count'), up=True)
        self.assertEqual(self.value('linked_count'), '6')

    def test_a_list_from_a_token_opens_its_items(self):
        dialog = Lists.open_list(self, 'linked_list')
        self.assertEqual(dialog.item_list.texts(), ['hip', 'knee'])

    def test_a_word_from_a_token_is_still_typed(self):
        self.assertIsNone(
            self.index('linked_side').data(QtCore.Qt.CheckStateRole))
        self.assertFalse(self.delegate.steps(self.index('linked_side')))


class LongText(Base):
    """Text and comments are typed in a field that grows to show all of
    the text, wider and then wrapped over the rows below, until it is set,
    as a spreadsheet's cell is."""

    LONG = ' '.join(['a_long_word_{}'.format(n) for n in range(40)])

    def setUp(self):
        super(LongText, self).setUp()
        # Room for the field to grow in.
        self.editor.setFloating(True)
        self.editor.resize(560, 900)
        app.processEvents()

    def test_a_short_value_is_typed_in_its_cell(self):
        widget = self.open_editor('side')
        self.assertIsInstance(widget, TokenTextEdit)
        self.assertEqual(widget.geometry(),
                         self.table.visualRect(self.index('side')))
        self.commit(widget)

    def test_a_long_one_grows_to_show_it_all(self):
        self.model.set_node_attr_value('/node', 'side', self.LONG,
                                       self.model.target_layer)
        app.processEvents()
        widget = self.open_editor('side')
        cell = self.table.visualRect(self.index('side'))
        viewport = self.table.viewport()
        rect = widget.geometry()
        # From the cell, or up from it when the rows below have no room.
        self.assertEqual(rect.left(), cell.left())
        self.assertLessEqual(rect.top(), cell.top())
        self.assertGreaterEqual(rect.bottom(), cell.bottom())
        self.assertEqual(rect.right(), viewport.width() - 1)
        self.assertLessEqual(rect.bottom(), viewport.height())
        self.assertGreater(widget.height(), cell.height() * 2)
        # The row is as it was.
        self.assertEqual(self.table.visualRect(self.index('side')), cell)
        self.commit(widget)

    def test_it_grows_as_it_is_typed(self):
        widget = self.open_editor('side')
        width = widget.width()
        widget.setFocus()
        QTest.keyClicks(widget, self.LONG[:120])
        self.assertGreater(widget.width(), width)

    def test_return_sets_it_and_closes(self):
        widget = self.open_editor('side')
        widget.setFocus()
        QTest.keyClicks(widget, 'right')
        QTest.keyClick(widget, QtCore.Qt.Key_Return)
        app.processEvents()
        self.assertEqual(self.value('side'), 'right')
        self.assertIsNone(self.table.indexWidget(self.index('side')))

    def test_escape_leaves_it(self):
        widget = self.open_editor('side')
        widget.setFocus()
        QTest.keyClicks(widget, 'right')
        QTest.keyClick(widget, QtCore.Qt.Key_Escape)
        app.processEvents()
        self.assertEqual(self.value('side'), 'left')

    def test_pasted_lines_are_one_value(self):
        widget = self.open_editor('side')
        mime = QtCore.QMimeData()
        mime.setText('a' + chr(10) + 'b')
        widget.insertFromMimeData(mime)
        self.assertEqual(widget.text(), 'a b')
        self.commit(widget)

    def test_tokens_complete_in_it(self):
        widget = self.open_editor('side')
        widget.setFocus()
        QTest.keyClicks(widget, '${cou')
        popup = widget.completer.popup()
        self.assertTrue(popup.isVisible())
        widget.insert_completion('${count}')
        self.assertEqual(widget.text(), '${count}')
        self.commit(widget)

    def test_a_comment_grows_too(self):
        index = self.index('side', COLUMNS.comment)
        self.table.edit(index)
        app.processEvents()
        widget = self.table.indexWidget(index)
        self.assertIsInstance(widget, attr_editors.GrowingTextEdit)
        widget.setFocus()
        QTest.keyClicks(widget, 'the side the leg is on')
        # The last column has no room to its right, so it has room to
        # wrap in to its left.
        QTest.keyClicks(widget, ', ' + self.LONG[:200])
        cell = self.table.visualRect(index)
        self.assertLess(widget.geometry().left(), cell.left())
        self.assertGreaterEqual(widget.width(), min(
            attr_editors.GrowingTextEdit.WRAP_WIDTH,
            self.table.viewport().width()))
        widget.setText('the side the leg is on')
        QTest.keyClick(widget, QtCore.Qt.Key_Return)
        app.processEvents()
        self.assertEqual(self.model.get_node_attr_comment(
            '/node', 'side', self.model.comp_layer),
            'the side the leg is on')


class FileListToken(Base):
    """A list from a resolver token such as ${filelist::}, inherited from
    the node's parent, opens on the files it finds, and shows its token in
    the raw view."""

    def setUp(self):
        super(FileListToken, self).setUp()
        open(os.path.join(self.tmp, 'a.txt'), 'w').close()
        model = self.model
        model.set_node_attr_value('/node', 'files', '${filelist::a.txt}',
                                  model.target_layer)
        model.add_node(name='child', parent_path='/node',
                       layer=model.target_layer)
        model.set_selection(['/node/child'])
        app.processEvents()

    def test_it_opens_on_the_files_with_its_token_raw(self):
        dialog = Lists.open_list(self, 'files')
        self.assertEqual(dialog.node_path, '/node/child')
        self.assertEqual(dialog.link, '${filelist::a.txt}')
        texts = dialog.item_list.texts()
        self.assertEqual(len(texts), 1)
        self.assertTrue(texts[0].replace(chr(92), '/').endswith('/a.txt'),
                        texts)
        self.model.data_state = DATA_STATE.RAW
        self.assertEqual(dialog.text_field.text(), '${filelist::a.txt}')
        self.assertTrue(dialog.item_list.dim)
        self.model.data_state = DATA_STATE.RESOLVED
        self.assertFalse(dialog.item_list.dim)
        self.assertNotIn('filelist', dialog.text_field.text())


class NameHistory(Base):
    """The name's right click menu has Layer Overrides: every layer and value that
    sets the attribute, as the stacked chip's hover list shows them."""

    def menu_at(self, attr_name, column):
        shown = []
        with mock.patch.object(QtWidgets.QMenu, 'popup',
                               lambda menu, *args: shown.append(menu)):
            rect = self.table.visualRect(self.index(attr_name, column))
            self.editor.custom_context_menu(rect.center())
        return shown[0]

    def set_on(self, attr_name):
        from nxt_editor.dockwidgets.property_editor import OpinionRows
        menu = self.menu_at(attr_name, COLUMNS.name)
        found = [action.menu() for action in menu.actions()
                 if action.menu() is not None]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].title(), 'Layer Overrides')
        self.assertFalse(found[0].icon().isNull())
        actions = found[0].actions()
        self.assertEqual(len(actions), 1)
        rows = actions[0].defaultWidget()
        self.assertIsInstance(rows, OpinionRows)
        return rows

    def test_it_lists_every_layer_and_value_in_columns(self):
        model = self.model
        model.add_node(name='other', layer=model.target_layer)
        model.set_node_instance('/other', '/node', model.target_layer)
        model.set_node_attr_value('/other', 'side', 'right',
                                  model.target_layer)
        model.set_selection(['/other'])
        app.processEvents()
        rows = self.set_on('side')
        cells = [row['cells'] for row in rows.rows]
        # This node's own value too, then what it overrides.
        self.assertEqual([cell[1:] for cell in cells],
                         [['/other', 'right'], ['/node', 'left']])
        color = model.get_layer_color(model.target_layer.real_path)
        self.assertEqual(rows.rows[1]['color'], QtGui.QColor(color))

    def test_an_inherited_value_shows_where_it_is_set(self):
        model = self.model
        model.add_node(name='child', parent_path='/node',
                       layer=model.target_layer)
        model.set_selection(['/node/child'])
        app.processEvents()
        rows = self.set_on('side')
        self.assertEqual([row['node'] for row in rows.rows], ['/node'])

    def test_clicking_a_row_goes_to_its_node(self):
        model = self.model
        model.add_node(name='child', parent_path='/node',
                       layer=model.target_layer)
        model.set_selection(['/node/child'])
        app.processEvents()
        rows = self.set_on('side')
        rows.go_to(0)
        self.assertEqual(model.selection, ['/node'])

    def test_the_value_menu_has_none(self):
        menu = self.menu_at('side', COLUMNS.value)
        self.assertFalse([action for action in menu.actions()
                          if action.menu() is not None])


class StackedChips(Base):
    """A preference, off by default, for a chip at each row with a band
    for every layer that sets its attribute, top down."""

    def setUp(self):
        super(StackedChips, self).setUp()
        self.action = self.win.view_actions.stacked_layer_chips_action
        self.addCleanup(self.action.setChecked, False)
        self.header = self.table.verticalHeader()

    def row(self, attr_name):
        return self.index(attr_name).row()

    def test_it_is_off_by_default(self):
        from nxt_editor.dockwidgets import property_editor
        self.assertFalse(self.action.isChecked())
        self.assertFalse(property_editor.stacked_chips())
        self.assertEqual(self.header.row_opinions, [])

    def test_on_each_row_has_its_layers_live(self):
        model = self.model
        model.add_node(name='other', layer=model.target_layer)
        model.set_node_instance('/other', '/node', model.target_layer)
        model.set_node_attr_value('/other', 'side', 'right',
                                  model.target_layer)
        model.set_selection(['/other'])
        app.processEvents()
        self.action.setChecked(True)
        opinions = self.header.row_opinions[self.row('side')]
        self.assertEqual([opinion['node'] for opinion in opinions],
                         ['/other', '/node'])
        # One layer sets both, so one band.
        self.assertEqual(len(self.header.stack_colors(self.row('side'))), 1)
        self.action.setChecked(False)
        self.assertEqual(self.header.row_opinions, [])

    def test_bands_go_top_down_each_layer_once(self):
        self.action.setChecked(True)
        row = self.row('side')
        red, blue = QtGui.QColor('#c03030'), QtGui.QColor('#3050c0')
        self.header.row_opinions[row] = [
            {'layer': 'top', 'node': '/node', 'value': '1', 'color': red},
            {'layer': 'top', 'node': '/up', 'value': '2', 'color': red},
            {'layer': 'base', 'node': '/node', 'value': '3', 'color': blue}]
        self.assertEqual(self.header.stack_colors(row), [red, blue])
        image = QtGui.QImage(20, 40, QtGui.QImage.Format_ARGB32)
        image.fill(QtCore.Qt.black)
        painter = QtGui.QPainter(image)
        self.header.paint_stack(painter, QtCore.QRectF(0, 0, 20, 40),
                                [red, blue])
        painter.end()
        self.assertEqual(image.pixelColor(10, 5), red)
        self.assertEqual(image.pixelColor(10, 35), blue)
        # One pill: no gap where the bands meet.
        for y in range(1, 39):
            self.assertIn(image.pixelColor(10, y), (red, blue), y)

    def test_every_chip_lines_up_on_a_scaled_screen(self):
        # Its sides on whole pixels: drawn at 1.25, a sliver's edges are
        # where the main band's are.
        image = QtGui.QImage(40, 60, QtGui.QImage.Format_ARGB32)
        image.setDevicePixelRatio(1.25)
        image.fill(QtCore.Qt.black)
        painter = QtGui.QPainter(image)
        red, blue = QtGui.QColor('#c03030'), QtGui.QColor('#3050c0')
        self.header.paint_stack(painter, QtCore.QRectF(2.3, 1, 11, 22),
                                [red, blue])
        painter.end()

        def span(y, color):
            xs = [x for x in range(image.width())
                  if image.pixelColor(x, y) == color]
            return xs[0], xs[-1]
        self.assertEqual(span(8, red), span(26, blue))

    def test_the_main_layer_takes_most_of_it(self):
        header = self.header
        # A sliver for each layer under the one the value comes from,
        # as a node's title bar has, and the rest for that one.
        self.assertEqual(header.band_edges(0, 100, 3),
                         [(0, 70), (70, 85), (85, 100)])
        # However many layers, it keeps at least half.
        edges = header.band_edges(0, 100, 8)
        self.assertGreaterEqual(edges[0][1] - edges[0][0], 50)
        self.assertEqual(header.band_edges(0, 100, 1), [(0, 100)])
        # On whole pixels of a screen scaled by 1.5, meeting exactly.
        edges = header.band_edges(1, 23, 4, ratio=1.5)
        for (_, bottom), (top, _) in zip(edges, edges[1:]):
            self.assertEqual(bottom, top)
        for top, bottom in edges:
            self.assertAlmostEqual(top * 1.5, round(top * 1.5))

    def overridden(self):
        model = self.model
        model.add_node(name='other', layer=model.target_layer)
        model.set_node_instance('/other', '/node', model.target_layer)
        model.set_node_attr_value('/other', 'side', 'right',
                                  model.target_layer)
        model.set_selection(['/other'])
        app.processEvents()
        self.action.setChecked(True)
        return self.row('side')

    def test_hovering_a_chip_lists_its_layers_in_columns(self):
        row = self.overridden()
        popup = self.header.show_opinions(row, QtCore.QPoint(100, 100))
        self.addCleanup(popup.hide)
        self.assertTrue(popup.isVisible())
        cells = [entry['cells'] for entry in popup.rows]
        self.assertEqual([cell[1] for cell in cells], ['/other', '/node'])
        self.assertEqual([cell[2] for cell in cells], ['right', 'left'])
        # Each column as wide as its widest, so the columns line up.
        metrics = QtGui.QFontMetrics(popup.font())
        for column in range(3):
            self.assertEqual(popup.widths[column], max(
                metrics.horizontalAdvance(cell[column])
                for cell in cells) + 2)
        self.assertFalse(popup.isActiveWindow())

    def test_clicking_a_row_goes_to_its_node(self):
        row = self.overridden()
        popup = self.header.show_opinions(row, QtCore.QPoint(100, 100))
        self.addCleanup(popup.hide)
        point = QtCore.QPoint(20, 1 + popup.ROW_HEIGHT + 5)
        QTest.mouseClick(popup, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
                         point)
        app.processEvents()
        self.assertEqual(self.model.selection, ['/node'])
        self.assertFalse(popup.isVisible())

    def test_it_goes_once_the_mouse_leaves(self):
        row = self.overridden()
        popup = self.header.show_opinions(row, QtCore.QPoint(100, 100))
        self.addCleanup(popup.hide)
        popup.LINGER = 0
        away = popup.geometry().bottomRight() + QtCore.QPoint(300, 300)
        popup.anchor = QtCore.QRect()
        with mock.patch.object(QtGui.QCursor, 'pos', return_value=away):
            popup.check_mouse()
            popup.check_mouse()
        self.assertFalse(popup.isVisible())

    def test_it_is_in_view_options_and_preferences(self):
        from nxt_editor import preference_editor
        from nxt_editor.user_dir import USER_PREF
        self.assertIn(self.action, self.win.menuBar().view_opt_menu.actions())
        keys = [pref.key for pref in preference_editor.PREFERENCES]
        self.assertIn(USER_PREF.STACKED_LAYER_CHIPS, keys)


class Views(Base):
    """The list editor shows values as the editor's view does, with the
    view's own actions to switch it."""

    def open_list(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.item_list.set_values(['hip', attr_editors.parse_item(
            '${side}_arm')])
        dialog.check_host()
        return dialog

    def shown(self, dialog):
        item_list = dialog.item_list
        return [item_list.shown_text(row, text)
                for row, text in enumerate(item_list.texts())]

    def test_it_has_the_editors_view_buttons(self):
        dialog = self.open_list()
        actions = self.win.display_actions
        self.assertEqual([button.defaultAction()
                          for button in dialog.view_buttons],
                         [actions.raw_action, actions.resolve_action,
                          actions.cached_action])

    def test_items_follow_the_view_wherever_it_is_switched(self):
        dialog = self.open_list()
        self.assertEqual(self.shown(dialog), ['hip', 'left_arm'])
        dialog.view_buttons[0].click()
        app.processEvents()
        self.assertEqual(self.model.data_state, DATA_STATE.RAW)
        self.assertEqual(self.shown(dialog), ['hip', '${side}_arm'])
        self.model.data_state = DATA_STATE.RESOLVED
        self.assertEqual(self.shown(dialog), ['hip', 'left_arm'])
        # Typed, an item is as it is written.
        self.assertEqual(dialog.item_list.texts()[1], '${side}_arm')

    def test_the_text_line_follows_the_view(self):
        dialog = Lists.open_list(self, 'made')
        self.assertEqual(dialog.text_field.text(), '[5, 2]')
        self.model.data_state = DATA_STATE.RAW
        self.assertEqual(dialog.text_field.text(), '[${count}, 2]')

    def test_its_keys_switch_the_view_in_the_dialog_too(self):
        dialog = self.open_list()
        actions = self.win.display_actions
        for action in (actions.raw_action, actions.resolve_action,
                       actions.cached_action):
            self.assertIn(action, dialog.actions())

    def test_a_list_that_is_a_token_shows_its_token_raw(self):
        dialog = Lists.open_list(self, 'linked_list')
        self.assertEqual(dialog.link, '${joints}')
        self.assertEqual(dialog.item_list.texts(), ['hip', 'knee'])
        self.assertIn('From ${joints}', dialog.link_note.text())
        self.assertTrue(dialog.link_note.isVisibleTo(dialog))
        self.assertEqual(dialog.text_field.text(), "['hip', 'knee']")
        self.assertFalse(dialog.item_list.dim)
        self.model.data_state = DATA_STATE.RAW
        self.assertEqual(dialog.text_field.text(), '${joints}')
        self.assertTrue(dialog.item_list.dim)
        # Changed, the items are its own, set in place of the token.
        dialog.item_list.add_values(['ankle'])
        self.assertIn('in place of ${joints}', dialog.link_note.text())
        self.assertFalse(dialog.item_list.dim)
        self.assertEqual(dialog.text_field.text(),
                         "['hip', 'knee', 'ankle']")
        dialog.accept()
        self.assertEqual(self.value('linked_list'),
                         "['hip', 'knee', 'ankle']")

    def test_a_list_of_its_own_has_no_link(self):
        dialog = Lists.open_list(self, 'joints')
        self.assertIsNone(dialog.link)
        self.assertFalse(dialog.link_note.isVisibleTo(dialog))

    def test_cached_items_are_those_of_the_last_build(self):
        dialog = Lists.open_list(self, 'joints')
        with mock.patch.object(type(dialog), 'cached_value',
                               return_value=['hip_jnt', 'knee_jnt']):
            self.model.data_state = DATA_STATE.CACHED
            self.assertEqual(self.shown(dialog), ['hip_jnt', 'knee_jnt'])
            # Changed, it is not what was built.
            dialog.item_list.add_values(['ankle'])
            self.assertIsNone(dialog.item_list.cached_texts)
            self.assertIn('not built as it is', dialog.status.text())


class RawItems(Base):
    """A list with raw text in it opens too, and is not set until the
    raw items are made values."""

    def setUp(self):
        super(RawItems, self).setUp()
        self.model.set_node_attr_value('/node', 'joints', '[hip, 1]',
                                       self.model.target_layer)
        app.processEvents()

    def test_raw_items_are_found_in_any_list(self):
        found = attr_editors.list_value("[foo, 'a, b', ${x}, (1, 2)]")
        self.assertEqual([type(item).__name__ for item in found[0]],
                         ['Raw', 'str', 'Token', 'tuple'])
        self.assertEqual(attr_editors.list_value('(a + b,)')[1], True)
        for text in ('[foo', '[a] + [b]', 'foo', '[1e999]'):
            self.assertIsNone(attr_editors.list_value(text), text)

    def test_it_opens_with_them_marked(self):
        dialog = Lists.open_list(self, 'joints')
        self.assertEqual(dialog.item_list.texts(), ['hip', '1'])
        self.assertEqual(dialog.item_list.item_type('hip'), 'raw')
        self.assertTrue(dialog.raw_banner.isVisibleTo(dialog))
        self.assertIn('not allowed in a list: hip',
                      dialog.raw_message.text())
        self.assertFalse(dialog.changed())

    def test_it_is_not_set_with_them_and_stays_open(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.item_list.add_values([2])
        dialog.accept()
        self.assertTrue(dialog.isVisible())
        self.assertEqual(self.value('joints'), '[hip, 1]')
        self.assertEqual(dialog.item_list.texts(selected=True), ['hip'])

    def test_make_text_fixes_them(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.raw_fix_button.click()
        self.assertFalse(dialog.raw_banner.isVisibleTo(dialog))
        dialog.accept()
        self.assertFalse(dialog.isVisible())
        self.assertEqual(self.value('joints'), "['hip', 1]")

    def test_one_edited_is_a_value_again(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.item_list.item(0).setText("'hip'")
        self.assertFalse(dialog.raw_banner.isVisibleTo(dialog))
        dialog.accept()
        self.assertEqual(self.value('joints'), "['hip', 1]")

    def test_a_typed_list_with_them_fills_the_items(self):
        dialog = Lists.open_list(self, 'pair')
        dialog.text_field.setFocus()
        dialog.text_field.selectAll()
        QTest.keyClicks(dialog.text_field, '[a, 2]')
        self.assertEqual(dialog.item_list.texts(), ['a', '2'])
        self.assertTrue(dialog.raw_banner.isVisibleTo(dialog))


class Code(Base):
    """An item worked out from tokens, such as -90 * ${side_multiplier},
    is code kept as it is typed, not raw text and not made a string."""

    def test_arithmetic_is_code_and_names_are_not(self):
        for text in ('-90*${count}', '2 * ${weight}', '${count} // 2',
                     '0.5 * 3'):
            self.assertIsInstance(attr_editors.parse_item(text),
                                  attr_editors.Token, text)
        for text in ('${side}_arm', 'path/${side}', '${a}${b}', 'a + b',
                     '${a}.${b}'):
            self.assertNotIsInstance(attr_editors.parse_item(text),
                                     attr_editors.Token, text)
        self.assertEqual(attr_editors.item_type('0.5 * 3'), 'float')
        self.assertEqual(attr_editors.item_type('-90*${count}'), 'token')

    def test_a_list_with_code_opens_with_it_and_sets_it(self):
        self.model.set_node_attr_value('/node', 'pair',
                                       '(-90*${count}, 0, 0) ',
                                       self.model.target_layer)
        app.processEvents()
        self.assertEqual(attr_editors.value_type(self.value('pair')),
                         'tuple')
        dialog = Lists.open_list(self, 'pair')
        items = dialog.item_list
        self.assertEqual(items.texts(), ['-90*${count}', '0', '0'])
        # What it works out to, ${count} being 5.
        self.assertEqual(items.item_type('-90*${count}'), 'int')
        self.assertFalse(dialog.raw_banner.isVisibleTo(dialog))
        self.assertFalse(dialog.changed())
        items.add_values([1])
        dialog.accept()
        self.assertFalse(dialog.isVisible())
        self.assertEqual(self.value('pair'), '(-90*${count}, 0, 0, 1)')

    def test_code_typed_in_an_item_is_not_made_a_string(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.item_list.item(0).setText('2 * ${weight}')
        self.assertEqual(dialog.item_list.item_type('2 * ${weight}'),
                         'float')
        dialog.accept()
        self.assertEqual(self.value('joints'), "[2 * ${weight}, 'knee']")


class Dicts(Base):
    """A dict opens in the list editor as its entries, a key and a value
    on each row, with the same code and raw items as a list's."""
    VALUE = "{'hip': 1, 'knee': ${count}, 'turn': -90 * ${count}}"

    def setUp(self):
        super(Dicts, self).setUp()
        self.model.set_node_attr_value('/node', 'pair', self.VALUE,
                                       self.model.target_layer)
        app.processEvents()

    def open_dict(self):
        return Lists.open_list(self, 'pair')

    def test_entries_are_read_from_any_dict(self):
        pairs = attr_editors.dict_value('{a: 1, "b:c": -2*${m}}')
        self.assertEqual([type(part).__name__ for pair in pairs
                          for part in pair], ['Raw', 'int', 'str', 'Token'])
        self.assertEqual(attr_editors.dict_value('{}'), [])
        for text in ('{1, 2}', '{a}', "{'a': 1} | {}", '[1]'):
            self.assertIsNone(attr_editors.dict_value(text), text)
        # A key with a colon of its own is quoted to be told apart.
        self.assertEqual(attr_editors.join_pair('a:b', '1'), "'a:b': 1")
        self.assertEqual(attr_editors.split_pair("'a:b': ${x:y}"),
                         ("'a:b'", '${x:y}'))

    def test_it_opens_as_its_entries(self):
        dialog = self.open_dict()
        self.assertTrue(dialog.pairs)
        items = dialog.item_list
        self.assertEqual(items.texts(), ['hip: 1', 'knee: ${count}',
                                         'turn: -90 * ${count}'])
        self.assertEqual([items.item_type(text) for text in items.texts()],
                         ['int', 'int', 'int'])
        self.assertEqual(dialog.status.text(), '3 entries')
        self.assertFalse(dialog.changed())
        # Its entries are no objects in the host.
        for button in dialog.host_buttons:
            self.assertFalse(button.isVisibleTo(dialog))

    def test_an_entry_is_typed_as_its_key_and_value(self):
        dialog = self.open_dict()
        items = dialog.item_list
        items.setCurrentRow(0)
        items.editItem(items.item(0))
        app.processEvents()
        editor = items.findChild(attr_editors.PairEdit)
        self.assertIsNotNone(editor)
        self.assertIsInstance(editor.key_edit, TokenLineEdit)
        self.assertEqual((editor.key_edit.text(), editor.value_edit.text()),
                         ('hip', '1'))
        editor.key_edit.setText('elbow')
        # Return in the key goes on to the value.
        QTest.keyClick(editor.key_edit, QtCore.Qt.Key_Return)
        self.assertTrue(editor.value_edit.hasFocus())
        editor.value_edit.setText('2 * ${weight}')
        QTest.keyClick(editor.value_edit, QtCore.Qt.Key_Return)
        app.processEvents()
        self.assertEqual(items.texts()[0], 'elbow: 2 * ${weight}')
        self.assertEqual(items.item_type(items.texts()[0]), 'float')
        dialog.accept()
        self.assertEqual(
            self.value('pair'),
            "{'elbow': 2 * ${weight}, 'knee': ${count}, "
            "'turn': -90 * ${count}}")

    def test_an_entry_without_a_value_is_raw_and_not_set(self):
        dialog = self.open_dict()
        dialog.item_list.item(0).setText('hip')
        self.assertEqual(dialog.item_list.item_type('hip'), 'raw')
        self.assertTrue(dialog.raw_banner.isVisibleTo(dialog))
        dialog.accept()
        self.assertTrue(dialog.isVisible())
        self.assertEqual(self.value('pair'), self.VALUE)

    def test_a_dict_typed_becomes_the_entries(self):
        dialog = self.open_dict()
        dialog.text_field.setFocus()
        dialog.text_field.selectAll()
        QTest.keyClicks(dialog.text_field, "{'a': ${count}, b: 2}")
        self.assertEqual(dialog.item_list.texts(), ['a: ${count}', 'b: 2'])
        # b is raw, a name with no quotes in a dict's own text.
        self.assertTrue(dialog.raw_banner.isVisibleTo(dialog))
        dialog.raw_fix_button.click()
        dialog.accept()
        self.assertEqual(self.value('pair'), "{'a': ${count}, 'b': 2}")

    def test_lines_of_key_and_value_are_pasted(self):
        dialog = self.open_dict()
        QtWidgets.QApplication.clipboard().setText('arm: 3\nleg: ${count}')
        dialog.item_list.paste()
        self.assertEqual(dialog.item_list.texts()[-2:],
                         ['arm: 3', 'leg: ${count}'])

    def test_duplicate_keys_keep_the_first(self):
        dialog = self.open_dict()
        dialog.item_list.add_values([('hip', 9)])
        self.assertEqual(dialog.item_list.remove_duplicates(), 1)
        self.assertEqual(dialog.item_list.texts()[0], 'hip: 1')


class GrowingListText(Base):
    """The whole value's text below the items is one line, and grows up
    over them to show all of a long value while it is typed in, as a long
    value does in the Property Editor."""

    def test_it_grows_up_while_typed_in(self):
        names = ['joint_{}'.format(i) for i in range(80)]
        self.model.set_node_attr_value('/node', 'joints', repr(names),
                                       self.model.target_layer)
        app.processEvents()
        dialog = Lists.open_list(self, 'joints')
        field, slot = dialog.text_field, dialog.text_slot
        self.assertIsInstance(field, TokenTextEdit)
        app.processEvents()
        self.assertEqual(field.geometry(), slot.geometry())
        # One line, with nothing of a second showing cut off under it.
        self.assertEqual(field.lineWrapMode(), QtWidgets.QTextEdit.NoWrap)
        # Over its place, which a style may fill.
        siblings = dialog.children()
        self.assertGreater(siblings.index(field), siblings.index(slot))
        field.setFocus()
        app.processEvents()
        self.assertGreater(field.height(), slot.height() * 3)
        self.assertEqual(field.lineWrapMode(),
                         QtWidgets.QTextEdit.WidgetWidth)
        self.assertEqual(field.geometry().bottom(), slot.geometry().bottom())
        self.assertEqual(field.width(), slot.width())
        dialog.item_list.setFocus()
        app.processEvents()
        self.assertEqual(field.geometry(), slot.geometry())

    def test_return_is_done_typing(self):
        dialog = Lists.open_list(self, 'joints')
        dialog.text_field.setFocus()
        app.processEvents()
        QTest.keyClick(dialog.text_field, QtCore.Qt.Key_Return)
        app.processEvents()
        self.assertTrue(dialog.item_list.hasFocus())
        self.assertTrue(dialog.isVisible())


if __name__ == '__main__':
    unittest.main()
