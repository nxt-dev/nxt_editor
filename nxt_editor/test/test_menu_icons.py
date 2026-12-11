"""Menu items show the icon of what they do, where the editor has one."""
# Builtin
import os
import sys
import unittest

# External
from Qt import QtWidgets

# Internal
from nxt_editor import actions, vector_icons

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)


class MenuIcons(unittest.TestCase):

    def test_every_icon_named_is_drawn(self):
        for text, name in actions.MENU_ICONS.items():
            path = os.path.join(vector_icons.SVG_DIR, name + '.svg')
            self.assertTrue(os.path.isfile(path), text)
        for name in vector_icons.STANDARD_MENU_ICONS.values():
            path = os.path.join(vector_icons.SVG_DIR, name + '.svg')
            self.assertTrue(os.path.isfile(path), name)

    def test_an_action_gets_its_menu_icon(self):
        action = actions.NxtAction('Add Attribute')
        self.addCleanup(action.deleteLater)
        self.assertFalse(action.icon().isNull())

    def test_a_text_fields_menu_gets_the_editors_icons(self):
        field = QtWidgets.QLineEdit('text')
        self.addCleanup(field.deleteLater)
        field.selectAll()
        menu = vector_icons.dress_standard_menu(
            field.createStandardContextMenu())
        self.addCleanup(menu.deleteLater)
        named = {vector_icons.standard_action_name(a): a
                 for a in menu.actions()}
        for name in vector_icons.STANDARD_MENU_ICONS:
            self.assertFalse(named[name].icon().isNull(), name)


if __name__ == '__main__':
    unittest.main()
