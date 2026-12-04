"""An outline around a panel, and a pill naming the mode, while a mode
that changes what editing does is on, such as Meta Data mode.

It draws over the panel it is given without taking any clicks, and keeps
to the panel's size. Off, it is hidden and the panel is as it always is.
"""
# External
from Qt import QtCore, QtGui, QtWidgets

# Internal
from nxt_editor import theme


class ModeOutline(QtWidgets.QWidget):
    WIDTH = 2
    RADIUS = 5
    PILL_MARGIN = 10
    PILL_PAD = 9
    PILL_HEIGHT = 20

    def __init__(self, target, pill=False):
        """
        :param target: the panel to outline
        :param pill: whether to name the mode in a pill at the bottom left
        """
        super(ModeOutline, self).__init__(target)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WA_NoSystemBackground)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.pill = pill
        self.text = ''
        target.installEventFilter(self)
        self.setGeometry(target.rect())
        self.hide()

    def set_on(self, on, text=''):
        """Show or hide it.

        :param text: what the pill says
        """
        self.text = text
        self.setGeometry(self.parentWidget().rect())
        self.setVisible(bool(on))
        if on:
            self.raise_()
        self.update()

    def eventFilter(self, watched, event):
        if (watched is self.parentWidget() and
                event.type() == QtCore.QEvent.Resize):
            self.setGeometry(watched.rect())
            self.raise_()
        return False

    def pill_rect(self):
        """Where the pill is, or an empty rect when there is none."""
        if not (self.pill and self.text):
            return QtCore.QRectF()
        font = theme.font(theme.SMALL_PX, weight=QtGui.QFont.DemiBold)
        width = (QtGui.QFontMetrics(font).horizontalAdvance(self.text) +
                 self.PILL_PAD * 2)
        return QtCore.QRectF(self.PILL_MARGIN,
                             self.height() - self.PILL_MARGIN -
                             self.PILL_HEIGHT, width, self.PILL_HEIGHT)

    def paintEvent(self, event):
        color = theme.color(theme.META_MODE)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        inset = self.WIDTH / 2.0
        painter.setPen(QtGui.QPen(color, self.WIDTH))
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(
            inset, inset, -inset, -inset), self.RADIUS, self.RADIUS)
        pill = self.pill_rect()
        if not pill.isEmpty():
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(color)
            radius = pill.height() / 2.0
            painter.drawRoundedRect(pill, radius, radius)
            painter.setFont(theme.font(theme.SMALL_PX,
                                       weight=QtGui.QFont.DemiBold))
            painter.setPen(theme.readable_text(color))
            painter.drawText(pill, QtCore.Qt.AlignCenter, self.text)
        painter.end()


def meta_mode_text(model):
    """What the pill says in Meta Data mode."""
    layer = model.target_layer
    return 'Meta Data Mode · {}'.format(layer.get_alias() if layer
                                            else '')
