"""The Property Editor's row header has room for its layer color chips
whatever draws it.

The editor's stylesheet made it 15 pixels wide. Under the Host
application look the host draws it, and in Maya a header with no text
came out two pixels wide, so the chips did not show.
"""
# Builtin
import sys
import unittest

# External
from Qt import QtGui, QtWidgets

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

# Internal
from nxt_editor.dockwidgets.property_editor import LayerRowHeader  # noqa


class RowHeader(unittest.TestCase):

    def test_it_is_wide_enough_for_a_chip_without_the_editors_sheet(self):
        table = QtWidgets.QTableView()
        self.addCleanup(table.deleteLater)
        # A host's style, and none of the editor's stylesheet.
        style = QtWidgets.QStyleFactory.create('Fusion')
        self.addCleanup(style.deleteLater)
        table.setStyle(style)
        header = LayerRowHeader(table)
        table.setVerticalHeader(header)
        header.setStyle(style)
        model = QtGui.QStandardItemModel(3, 2)
        table.setModel(model)
        table.show()
        app.processEvents()
        self.assertGreaterEqual(header.width(), LayerRowHeader.CHIP_WIDTH)


if __name__ == '__main__':
    unittest.main()
