# External
from Qt import QtWidgets
from Qt import QtGui
from Qt import QtCore


class PixmapButton(QtWidgets.QAbstractButton):
    """A button that is only a picture: an icon, drawn for the size the
    button is (see vector_icons), or a picture for each way it can be.

    :param icon: QtGui.QIcon, in place of the pictures. Under the mouse or
        pressed it is drawn Active, and checked in its On state.
    """
    def __init__(self, pixmap=None, pixmap_hover=None, pixmap_pressed=None,
                 pixmap_checked=None, pixmap_checked_hover=None,
                 pixmap_checked_pressed=None, size=32, checkable=False,
                 parent=None, resize_signal=None, icon=None):
        super(PixmapButton, self).__init__(parent=parent)
        if icon is not None:
            self.setIcon(icon)
        self.pixmap = pixmap
        self.pixmap_hover = pixmap_hover
        self.pixmap_pressed = pixmap_pressed
        self.pixmap_checked = pixmap_checked
        self.pixmap_checked_hover = pixmap_checked_hover
        self.pixmap_checked_pressed = pixmap_checked_pressed
        self.size = size
        self.default_size = size

        if checkable:
            self.setCheckable(checkable)

        self.pressed.connect(self.update)
        self.released.connect(self.update)

        self.action = None
        if resize_signal:
            resize_signal.connect(self.font_size_changed)

    def font_size_changed(self, delta):
        if delta == 0:
            self.size = self.default_size
        else:
            self.size = self.size + delta
        self.setIconSize(QtCore.QSize(self.size, self.size))
        self.update()

    def set_action(self, action):
        self.action = action

        # get properties
        self.setToolTip(self.action.toolTip())
        self.setWhatsThis(self.action.whatsThis())

        # connect signals
        action.triggered.connect(self.update_state)
        action.toggled.connect(self.update_state)
        if action.isCheckable():
            self.toggled.connect(action.toggle)
        else:
            self.clicked.connect(action.trigger)

    def update_state(self):
        if self.action:
            self.blockSignals(True)
            self.setChecked(self.action.isChecked())
            self.blockSignals(False)

    def paintEvent(self, event):
        if not isinstance(event, QtGui.QPaintEvent):
            return
        if self.pixmap is None:
            hover = self.underMouse() or self.isDown()
            painter = QtGui.QPainter(self)
            self.icon().paint(
                painter, self.rect(), QtCore.Qt.AlignCenter,
                QtGui.QIcon.Active if hover else QtGui.QIcon.Normal,
                QtGui.QIcon.On if self.isChecked() else QtGui.QIcon.Off)
            painter.end()
            return
        if self.isChecked():
            pix = self.pixmap_checked_hover if self.underMouse() else self.pixmap_checked
            if self.isDown():
                pix = self.pixmap_checked_pressed
        else:
            pix = self.pixmap_hover if self.underMouse() else self.pixmap
            if self.isDown():
                pix = self.pixmap_pressed

        painter = QtGui.QPainter(self)
        painter.drawPixmap(event.rect(), QtGui.QPixmap(pix))
        del painter

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def sizeHint(self):
        return QtCore.QSize(self.size, self.size)