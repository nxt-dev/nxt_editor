""" Dialogs. They're too small to deserve their own files.
"""
# Built-in
import logging
import os

# External
from Qt import QtCore, QtWidgets, QtGui

# Internal
import nxt_editor
from nxt_editor import theme, user_dir, vector_icons

logger = logging.getLogger(nxt_editor.LOGGER_NAME)


#: The size of the icon of a list's own small buttons, see tool_button.
TOOL_ICON = 14


def tool_button(parent, icon, tip, slot=None):
    """A small icon button for what a list's items can have done to them,
    as add, remove and move: flat until the mouse is over it.

    :rtype: QtWidgets.QToolButton
    """
    button = QtWidgets.QToolButton(parent)
    button.setIcon(icon)
    button.setIconSize(QtCore.QSize(TOOL_ICON, TOOL_ICON))
    button.setAutoRaise(True)
    button.setFocusPolicy(QtCore.Qt.NoFocus)
    button.setToolTip(tip)
    if slot is not None:
        button.clicked.connect(slot)
    return button


def push_button(parent, text, tip, slot):
    """A dialog's own button, beside its OK and Cancel. Return in the
    dialog never presses it, as it is not the dialog's default.

    :rtype: QtWidgets.QPushButton
    """
    button = QtWidgets.QPushButton(text, parent)
    button.setToolTip(tip)
    button.setAutoDefault(False)
    button.clicked.connect(slot)
    return button


class FilePathPrefEditor(QtWidgets.QDialog):
    """A dialog that defaults to existing value for a given preference key,
    provides a interface to pick a new file, and holds a value until
    user confirms intention to set the preference, when that preference
    is saved with the user's chosen value.
    """
    def __init__(self, pref_key, file_filter="*"):
        super(FilePathPrefEditor, self).__init__()
        self.pref_key = pref_key
        self.file_filter = file_filter
        self.default_file = None  # populated in self.populate
        self.layout = QtWidgets.QVBoxLayout(self)
        self.line_layout = QtWidgets.QHBoxLayout()
        self.layout.addLayout(self.line_layout)

        icon = vector_icons.svg('copy_resolved', hover=vector_icons.LIGHT)
        self.file_button = QtWidgets.QPushButton(icon, '')
        self.file_button.released.connect(self.choose_file)
        self.line_layout.addWidget(self.file_button)
        self.line_edit = QtWidgets.QLineEdit('')
        self.line_layout.addWidget(self.line_edit)

        self.buttons_layout = QtWidgets.QHBoxLayout()
        self.layout.addLayout(self.buttons_layout)

        self.cancel_button = QtWidgets.QPushButton('Cancel')
        self.cancel_button.released.connect(self.close)
        self.buttons_layout.addWidget(self.cancel_button)

        self.save_button = QtWidgets.QPushButton('Save')
        self.save_button.setDefault(True)
        self.save_button.released.connect(self.save_pressed)
        self.buttons_layout.addWidget(self.save_button)

        self.populate()

    def populate(self):
        self.default_file = user_dir.user_prefs.get(self.pref_key, '')
        self.line_edit.setText(self.default_file)

    def save_pressed(self):
        user_dir.user_prefs[self.pref_key] = str(self.line_edit.text())
        self.done(True)

    def choose_file(self):
        current_text = self.line_edit.text()
        dialog_dir = os.getcwd()
        if current_text:
            current_dir = os.path.dirname(current_text)
            if current_dir:
                dialog_dir = current_dir
        elif self.default_file:
            current_dir = os.path.dirname(self.default_file)
            if current_dir:
                dialog_dir = current_dir
        file_filter = self.file_filter
        chosen_file = QtWidgets.QFileDialog.getOpenFileName(filter=file_filter,
                                                            dir=dialog_dir)[0]
        if chosen_file:
            self.line_edit.setText(chosen_file)

    def exec_(self):
        self.populate()
        return super(FilePathPrefEditor, self).exec_()


class NxtFileDialog(QtWidgets.QDialog):
    def __init__(self, file_filter=("*.nxt", "*.nxtb"), caption=''):
        super(NxtFileDialog, self).__init__()
        self.filter = file_filter
        self.filter_string = " ".join(self.filter)
        self.dir = ''
        self._file_path = ''
        self.mode = 'open'
        self.caption = caption
        self.setWindowTitle("{} nxt layer".format(self.mode))
        self.modes = {'open': self._open,
                      'save': self._save}
        self.vb_main_layout = QtWidgets.QVBoxLayout()
        self.setLayout(self.vb_main_layout)

        self.hb_file_browse = QtWidgets.QHBoxLayout()
        self.vb_main_layout.addLayout(self.hb_file_browse)
        # File path line edit
        self.l_file_path = QtWidgets.QLineEdit()
        self.l_file_path.setText(self.get_base_path(with_file_name=False))
        self.hb_file_browse.addWidget(self.l_file_path)
        # TODO: Get the completer to complete relative paths based on the
        #  self.dir path. Right now it starts completions from the file
        #  system root.
        self.fsm_file = QtWidgets.QFileSystemModel()
        self.fsm_file.setFilter(QtCore.QDir.AllDirs |
                                QtCore.QDir.NoDotAndDotDot |
                                QtCore.QDir.Files)
        self.fsm_file.setNameFilters(self.filter)
        self.fsm_file.setNameFilterDisables(False)
        self.fsm_file.setRootPath(self.dir)
        self.completer = QtWidgets.QCompleter()
        self.completer.setModel(self.fsm_file)
        self.idx = QtCore.QModelIndex(self.fsm_file.index(self.dir))
        self.l_file_path.setCompleter(self.completer)
        # Default file browser
        self.btn_browse = QtWidgets.QPushButton('Browse')
        self.btn_browse.clicked.connect(self.browse)
        self.hb_file_browse.addWidget(self.btn_browse)

        self.hb_options = QtWidgets.QHBoxLayout()
        self.vb_main_layout.addLayout(self.hb_options)
        self.pb_rel_path = QtWidgets.QPushButton('Convert to relative path')
        self.pb_rel_path.clicked.connect(self.convert_path)
        self.hb_options.addWidget(self.pb_rel_path)
        self.btn_accept = QtWidgets.QPushButton(self.mode.capitalize())
        self.btn_accept.setDefault(True)
        self.btn_accept.clicked.connect(self.accept)
        self.hb_options.addWidget(self.btn_accept)

    def get_file_path(self, base_dir, mode, **kwargs):
        if 'filter' in kwargs.keys():
            self.filter = kwargs['filter']
        if not base_dir:
            base_dir = os.getcwd()
        self.dir = base_dir
        self.mode = mode
        self.setWindowTitle("{} nxt layer".format(self.mode))
        if not os.path.isdir(self.dir):
            self.l_file_path.setText(self.dir)
        self.exec_()

    @classmethod
    def system_file_dialog(cls, base_dir=None, mode='open', **kwargs):
        fd = cls(caption=kwargs.get('caption', ''))
        if 'filter' in kwargs.keys():
            fd.filter = kwargs['filter']
        if not base_dir:
            base_dir = os.getcwd()
        fd.dir = base_dir
        fd.mode = mode
        fd.browse()
        return fd.file_path

    @classmethod
    def get_open_file_path(cls, base_dir=None, **kwargs):
        fd = cls()
        fd.get_file_path(base_dir, 'open', **kwargs)
        return fd.file_path

    @classmethod
    def get_save_file_path(cls, base_dir=None, **kwargs):
        fd = cls()
        fd.get_file_path(base_dir, 'save', **kwargs)
        return fd.file_path

    def browse(self):
        file_path = self.modes[self.mode]()
        self.file_path = file_path

    def get_base_path(self, with_file_name=True):
        line_text = self.l_file_path.text()
        base = None
        if line_text:
            base = os.path.basename(line_text)
        if not base and os.path.isdir(self.dir) and with_file_name:
            base = os.path.join(self.dir, 'untitled.nxt')
        else:
            base = self.dir
        return base

    def _open(self):
        # TODO: Make the options a user pref
        ff = self.filter_string
        base = self.get_base_path()
        caption = 'Open'
        if self.caption:
            caption = self.caption
        options = QtWidgets.QFileDialog.DontUseNativeDialog
        file_path = QtWidgets.QFileDialog.getOpenFileName(filter=ff,
                                                          dir=base,
                                                          caption=caption,
                                                          options=options)[0]
        if not os.path.isfile(file_path):
            return
        return file_path

    def _save(self):
        ff = self.filter_string
        base = self.get_base_path()
        caption = 'Save'
        if self.caption:
            caption = self.caption
        options = QtWidgets.QFileDialog.DontUseNativeDialog
        file_path = QtWidgets.QFileDialog.getSaveFileName(filter=ff,
                                                          dir=base,
                                                          caption=caption,
                                                          options=options)[0]
        if not os.path.isdir(os.path.dirname(file_path)):
            return
        return file_path

    @property
    def file_path(self):
        return self._file_path

    @file_path.setter
    def file_path(self, file_path=None):
        line_text = self.l_file_path.text()
        if not file_path and not line_text:
            self._file_path = None
            return
        if not file_path:
            file_path = line_text
        p, ext = os.path.splitext(file_path)
        if not ext:
            file_path += '.nxt'
        if line_text != file_path:
            self.l_file_path.setText(file_path)
        self._file_path = file_path

    def set_file_path(self):
        line_text = self.l_file_path.text()
        self.file_path = line_text

    def convert_path(self):
        input_path = self.l_file_path.text()
        common = os.path.commonprefix([self.dir, input_path])
        rel_path = os.path.relpath(input_path, common)
        result_file_path = rel_path
        self.file_path = result_file_path

    def accept(self):
        self.file_path = self.l_file_path.text()
        super(NxtFileDialog, self).accept()

    def reject(self):
        self._file_path = None
        super(NxtFileDialog, self).reject()


class NxtWarningDialog(QtWidgets.QDialog):
    def __init__(self, text, info, details=''):
        super(NxtWarningDialog, self).__init__()
        self.show_details = False
        self._detail_text = details
        self.build_widgets()
        self.setDetailedText(self._detail_text)
        self.setText(text)
        self.setInformativeText(info)
        self.setWindowFlags(QtCore.Qt.WindowStaysOnTopHint)

    def build_widgets(self):
        self.icon = QtWidgets.QLabel("Pretend this is\nan icon")
        # Drawn from the SVG for the screen's scale, so it is sharp.
        scale = self.devicePixelRatioF()
        pixmap = QtGui.QIcon(':icons/icons/nxt_err.svg').pixmap(
            QtCore.QSize(128, 128), scale)
        self.icon.setPixmap(pixmap)
        self.text_label = QtWidgets.QLabel()
        self.text_label.setTextFormat(QtCore.Qt.RichText)
        self.info_label = QtWidgets.QLabel()
        self.show_details_button = QtWidgets.QPushButton("Show Details")
        self.show_details_button.released.connect(self.on_details_toggle)
        self.confirm_button = QtWidgets.QPushButton("Ok")
        self.confirm_button.setDefault(True)
        self.confirm_button.released.connect(self.close)

        self.details_text = QtWidgets.QLabel("Details")
        int_flags = (
            QtCore.Qt.TextSelectableByMouse |
            QtCore.Qt.TextSelectableByKeyboard
        )
        self.details_text.setTextInteractionFlags(int_flags)
        self.details_text.setFrameShape(QtWidgets.QFrame.Panel)
        self.details_text.setFrameShadow(QtWidgets.QFrame.Sunken)
        self.details_text.setLineWidth(1)

        self.details_line = QtWidgets.QFrame()
        self.details_line.setFrameShape(QtWidgets.QFrame.HLine)
        self.details_line.setFrameShadow(QtWidgets.QFrame.Sunken)

        self.copy_details_button = QtWidgets.QPushButton("Copy to clipboard")
        self.copy_details_button.released.connect(self.on_copy_details)

        self.save_details_button = QtWidgets.QPushButton("Save to file")
        self.save_details_button.released.connect(self.on_save_details)

        self.detail_buttons_layout = QtWidgets.QHBoxLayout()
        self.detail_buttons_layout.addStretch(1)
        self.detail_buttons_layout.addWidget(self.save_details_button)
        self.detail_buttons_layout.addWidget(self.copy_details_button)

        self.details_layout = QtWidgets.QVBoxLayout()
        self.details_layout.addWidget(self.details_line)
        self.details_layout.addWidget(self.details_text)
        self.details_layout.addLayout(self.detail_buttons_layout)
        self.details_widget = QtWidgets.QWidget()
        self.details_widget.setLayout(self.details_layout)

        self.buttons_layout = QtWidgets.QHBoxLayout()
        self.buttons_layout.addWidget(self.show_details_button)
        self.buttons_layout.addWidget(self.confirm_button)
        self.top_right_layout = QtWidgets.QVBoxLayout()
        self.top_right_layout.addWidget(self.text_label)
        self.top_right_layout.addWidget(self.info_label)
        self.top_right_layout.addStretch(1)
        self.top_right_layout.addLayout(self.buttons_layout)
        self.top_layout = QtWidgets.QHBoxLayout()
        self.top_layout.addWidget(self.icon)
        self.top_layout.addLayout(self.top_right_layout)
        self.main_layout = QtWidgets.QVBoxLayout()
        self.setLayout(self.main_layout)
        self.main_layout.addLayout(self.top_layout)
        self.main_layout.addWidget(self.details_widget)

        self._update_details()

    def setText(self, text):
        bold = '<b>' + text + '</b>'
        self.text_label.setText(bold)

    def setDetailedText(self, details):
        self._detail_text = details
        self._update_details()

    def setInformativeText(self, text):
        self.info_label.setText(text)

    def on_details_toggle(self):
        self.show_details = not self.show_details
        self._update_details()

    def on_copy_details(self):
        clipboard = QtWidgets.QApplication.clipboard()
        clipboard.setText(self._detail_text)

    def on_save_details(self):
        file_name = QtWidgets.QFileDialog.getSaveFileName()[0]
        _, ext = os.path.splitext(file_name)
        if not ext:
            file_name += '.txt'
        with open(file_name, 'w+', encoding='utf-8') as fp:
            fp.write(self._detail_text)

    def _update_details(self):
        if self._detail_text:
            self.show_details_button.show()
            self.details_text.setText(self._detail_text)
        else:
            self.show_details_button.hide()
        if self.show_details:
            self.show_details_button.setText("Hide Details...")
            self.details_widget.show()
        else:
            self.show_details_button.setText("Show Details...")
            self.details_widget.hide()

    @classmethod
    def show_message(cls, text, info, details=None):
        dialog = cls(text=text, info=info, details=details)
        dialog.exec_()


class NxtConfirmDialog(QtWidgets.QMessageBox):
    Ok = QtWidgets.QMessageBox.StandardButton.Ok
    Cancel = QtWidgets.QMessageBox.StandardButton.Cancel
    def __init__(self, text='Title', info='Confirm something!',
                 button_text=None, icon=QtWidgets.QMessageBox.Icon.Question,
                 parent=None):
        """Simple message box used for user confirmation
        :param text: Title text
        :param info: Main info text
        :param button_text: Custom button text dict:
        {QtWidgets.QMessageBox.StandardButton.Ok: 'Custom Ok Text',
        QtWidgets.QMessageBox.StandardButton.Cancel: 'Custom Cancel Text'}
        :param parent: the window it opens over, if any
        """
        super(NxtConfirmDialog, self).__init__(parent)
        self.setText(text)
        self.setInformativeText(info)
        self.setStandardButtons(self.Ok)
        self.setIcon(icon)
        self.setWindowFlags(QtCore.Qt.WindowStaysOnTopHint)
        self.setStandardButtons(self.Ok | self.Cancel)
        self.setWindowTitle(text)
        if button_text:
            self.setButtonText(self.Ok, button_text.get(self.Ok, 'Ok'))
            self.setButtonText(self.Cancel, button_text.get(self.Cancel,
                                                            'Cancel'))

    @classmethod
    def show_message(cls, *args, **kwargs):
        """Class method for easily showing the dialog. If the user clicks the
        'ok' button True is returned otherwise False is returned.
        :param kwargs: See __init__
        :return: bool
        """
        dialog = cls(*args, **kwargs)
        result = dialog.exec_()
        if result == dialog.Ok:
            return True
        return False


class UpgradePrefsDialogue(NxtConfirmDialog):
    def __int__(self, title_text, info, button_text):
        super(UpgradePrefsDialogue, self).__init__(text=title_text,
                                                   info=info,
                                                   button_text=button_text)

    @classmethod
    def confirm_upgrade_if_possible(cls):

        if not user_dir.UPGRADABLE_PREFS:
            return
        from_version = user_dir.UPGRADE_PREFS_FROM_VERSION
        title_text = f'Copy version {from_version} Preferences?'
        button_text = {
            NxtConfirmDialog.Ok: f'Copy v{from_version} prefs',
            NxtConfirmDialog.Cancel: 'Use default preferences'
        }
        i = ('Would you like to copy preferences from an older version of NXT?'
             '\nSome things like the window layout may not be preserved.')
        do_upgrade = super().show_message(text=title_text, info=i,
                                          button_text=button_text)
        if do_upgrade:
            user_dir.upgrade_prefs(user_dir.UPGRADABLE_PREFS)


class CheckDelegate(QtWidgets.QStyledItemDelegate):
    """Draws a row's checkbox so it shows on any row color, hovered or
    not: a dark box with a light edge and a light check. A row filled with
    its layer's color hid the style's own, apart from under the mouse."""

    def paint(self, painter, option, index):
        super(CheckDelegate, self).paint(painter, option, index)
        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        features = QtWidgets.QStyleOptionViewItem.HasCheckIndicator
        if not opt.features & features:
            return
        widget = opt.widget
        style = widget.style() if widget else QtWidgets.QApplication.style()
        rect = style.subElementRect(
            QtWidgets.QStyle.SE_ItemViewItemCheckIndicator, opt, widget)
        draw_check(painter, rect, opt.checkState)


def draw_check(painter, rect, state):
    """A checkbox that reads on any background, in rect."""
    side = min(rect.width(), rect.height(), 16) - 2
    box = QtCore.QRectF(0, 0, side, side)
    box.moveCenter(QtCore.QRectF(rect).center())
    painter.save()
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setPen(QtGui.QPen(theme.color(theme.NODE_TEXT), 1.2))
    painter.setBrush(theme.color(theme.GRAPH))
    painter.drawRoundedRect(box, 3, 3)
    pen = QtGui.QPen(theme.color(theme.NODE_TEXT), 2)
    pen.setCapStyle(QtCore.Qt.RoundCap)
    pen.setJoinStyle(QtCore.Qt.RoundJoin)
    painter.setPen(pen)
    x, y, w = box.left(), box.top(), box.width()
    if state == QtCore.Qt.Checked:
        painter.drawPolyline(QtGui.QPolygonF([
            QtCore.QPointF(x + w * .25, y + w * .52),
            QtCore.QPointF(x + w * .43, y + w * .7),
            QtCore.QPointF(x + w * .76, y + w * .32)]))
    elif state == QtCore.Qt.PartiallyChecked:
        painter.drawLine(QtCore.QPointF(x + w * .28, y + w * .5),
                         QtCore.QPointF(x + w * .72, y + w * .5))
    painter.restore()


class UnsavedLayersDialogue(QtWidgets.QDialog):
    @classmethod
    def save_before_exit(cls, stage_models, main_window):
        inst = cls(stage_models, main_window)
        return inst.exec_()

    def __init__(self, stage_models, main_window):
        self.main_window = main_window
        super(UnsavedLayersDialogue, self).__init__(parent=main_window)
        self.setWindowTitle('Unsaved layers')
        self.setWhatsThis('Please check the box next the layers you would like '
                          'to save.')
        self.main_layout = QtWidgets.QVBoxLayout()
        self.setLayout(self.main_layout)
        # Message Label
        message = ("The checkable layers below have unsaved changes.\n"
                   "Select layers to save.")
        self.message_label = QtWidgets.QLabel(message)
        self.main_layout.addWidget(self.message_label)
        # Unsaved Tree
        self.unsaved_tree = QtWidgets.QTreeView()
        self.unsaved_tree.setHeaderHidden(True)
        self.unsaved_tree.setItemDelegate(CheckDelegate(self.unsaved_tree))
        self.unsaved_model = self.make_unsaved_model(stage_models)
        self.unsaved_tree.setModel(self.unsaved_model)
        self.unsaved_tree.expandAll()
        self.main_layout.addWidget(self.unsaved_tree)
        # Response Buttons
        self.response_layout = QtWidgets.QHBoxLayout()
        self.cancel_button = QtWidgets.QPushButton('Cancel')
        self.cancel_button.released.connect(self.reject)
        self.response_layout.addWidget(self.cancel_button)
        self.save_button = QtWidgets.QPushButton('Save Checked and Close')
        self.save_button.released.connect(self.on_save_released)
        self.response_layout.addWidget(self.save_button)
        self.ignore_button = QtWidgets.QPushButton('Ignore and Close')
        self.ignore_button.released.connect(self.accept)
        self.response_layout.addWidget(self.ignore_button)
        self.main_layout.addLayout(self.response_layout)

    @staticmethod
    def make_unsaved_model(stage_models):
        model = QtGui.QStandardItemModel()

        def r_add(stage_model, layer, parent_item, dirty):
            item = QtGui.QStandardItem(layer.get_alias())
            item.setData(layer)
            item.setEditable(False)
            if layer in dirty:
                item.setCheckable(True)
                item.setCheckState(QtCore.Qt.Checked)
            color_code = stage_model.get_layer_color(layer)
            item.setBackground(QtGui.QBrush(QtGui.QColor(color_code)))
            item.setForeground(QtGui.QBrush(theme.readable_text(color_code)))
            parent_item.appendRow(item)
            for lay_dict in layer.sub_layers:
                # A reference that could not be resolved is kept on the
                # layer with no layer behind it. There is nothing to show
                # for it here, and nothing to save either.
                sub_layer = lay_dict.get('layer')
                if sub_layer is None:
                    continue
                r_add(stage_model, sub_layer, item, dirty)
        for s_m in stage_models:
            r_add(s_m, s_m.top_layer, model, s_m.get_unsaved_changes())
        return model

    def on_save_released(self):
        layers_to_save = []

        def save_checked(item):
            unsaved_layer = item.data()
            if item.checkState() == QtCore.Qt.Checked:
                layers_to_save.insert(0, unsaved_layer)
            for i in range(item.rowCount()):
                save_checked(item.child(i))
        for i in range(self.unsaved_model.rowCount()):
            save_checked(self.unsaved_model.item(i))
        for unsaved_layer in layers_to_save:
            self.main_window.save_layer(unsaved_layer)
        self.done(QtWidgets.QDialog.Accepted)


class ReloadSourceDialog(QtWidgets.QDialog):
    """Pick which of a layer's files to re-read from disk.

    A layer is rarely one file. What it contributes to the graph is its
    own file plus every file it references, as deep as those go, so the
    whole chain is offered and all of it is checked: somebody asking for
    the latest of a layer usually means the latest of what it is built
    from too. Unchecking is for the times they do not.

    One row per file, however many references reach it, because what a
    row decides is whether that file is read again. The rows are indented
    to show how the references run.

    Reloading throws away unsaved work on a layer, so the rows that have
    any say so.
    """

    @classmethod
    def get_layers(cls, stage_model, layer, parent=None):
        """Ask which of a layer's files to reload.

        :param stage_model: model the layer belongs to
        :param layer: layer that was asked to reload
        :param parent: widget to parent the dialog to
        :return: the layers to reload, empty if there was nothing to ask
            about or the question was declined
        :rtype: list
        """
        inst = cls(stage_model, layer, parent=parent)
        if not inst.rows:
            logger.error('Nothing to reload: "{}" has never been '
                         'saved'.format(layer.get_alias()))
            return []
        if inst.exec_() != QtWidgets.QDialog.Accepted:
            return []
        return inst.checked_layers()

    def __init__(self, stage_model, layer, parent=None):
        super(ReloadSourceDialog, self).__init__(parent=parent)
        self.stage_model = stage_model
        self.setWindowTitle('Reload Source')
        self.main_layout = QtWidgets.QVBoxLayout()
        self.setLayout(self.main_layout)

        alias = layer.get_alias()
        message = ('Re-read the checked files from disk and composite '
                   '"{}" again.\nAnything unsaved in a checked layer '
                   'is lost.'.format(alias))
        self.main_layout.addWidget(QtWidgets.QLabel(message))

        self.layer_list = QtWidgets.QListWidget()
        no_selection = QtWidgets.QAbstractItemView.NoSelection
        self.layer_list.setSelectionMode(no_selection)
        self.layer_list.setItemDelegate(CheckDelegate(self.layer_list))
        self.layer_list.itemChanged.connect(self.on_item_changed)
        self.main_layout.addWidget(self.layer_list)

        self.rows = []
        self.populate(layer)

        # A toggle rather than two buttons: there is one thing being
        # asked here, whether the lot is wanted, and it reads its own
        # answer back.
        self.check_all_button = QtWidgets.QPushButton()
        self.check_all_button.setCheckable(True)
        self.check_all_button.setChecked(True)
        self.check_all_button.toggled.connect(self.on_check_all_toggled)

        self.response_layout = QtWidgets.QHBoxLayout()
        self.response_layout.addWidget(self.check_all_button)
        self.response_layout.addStretch()
        self.cancel_button = QtWidgets.QPushButton('Cancel')
        self.cancel_button.released.connect(self.reject)
        self.response_layout.addWidget(self.cancel_button)
        self.reload_button = QtWidgets.QPushButton('Reload Checked')
        self.reload_button.setDefault(True)
        self.reload_button.released.connect(self.accept)
        self.response_layout.addWidget(self.reload_button)
        self.main_layout.addLayout(self.response_layout)
        self.refresh_check_all()
        self.resize(420, 320)

    def populate(self, layer):
        """Fill the list with the layer and everything it references.

        :param layer: layer that was asked to reload
        """
        unsaved = self.stage_model.get_unsaved_changes()
        depths = {id(layer): 0}
        listed = []
        for dependency in self.stage_model.get_reference_dependencies(layer):
            real_path = dependency.real_path
            if not real_path or not os.path.isfile(str(real_path)):
                # Nothing on disk to go and get.
                continue
            if real_path in listed:
                # A file referenced from two places is loaded twice, and
                # is two layers. What a row decides is whether that file
                # is read again, which is one question however many
                # layers came out of it.
                continue
            listed += [real_path]
            depth = depths.get(id(dependency), 0)
            for sub_layer_data in dependency.sub_layers:
                sub_layer = sub_layer_data.get('layer')
                if sub_layer is not None:
                    depths.setdefault(id(sub_layer), depth + 1)
            text = '    ' * depth + dependency.get_alias()
            if dependency in unsaved:
                text += '  (unsaved changes)'
            item = QtWidgets.QListWidgetItem(text)
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.Checked)
            item.setToolTip(str(real_path))
            item.setData(QtCore.Qt.UserRole, real_path)
            color_code = self.stage_model.get_layer_color(dependency)
            item.setForeground(QtGui.QBrush(QtGui.QColor(color_code)))
            self.layer_list.addItem(item)
            self.rows += [(item, dependency)]

    def on_check_all_toggled(self, checked):
        """Put every row where the toggle says."""
        state = QtCore.Qt.Checked if checked else QtCore.Qt.Unchecked
        self.layer_list.blockSignals(True)
        for item, _ in self.rows:
            item.setCheckState(state)
        self.layer_list.blockSignals(False)
        self.refresh_check_all()

    def on_item_changed(self, item):
        """A row was checked or unchecked by hand."""
        self.refresh_check_all()

    def refresh_check_all(self):
        """Make the toggle say what it would do, and what it did.

        It follows the rows rather than leading them, so unchecking the
        last row by hand leaves a button that offers to check them all
        rather than one still claiming everything is checked.
        """
        all_checked = all(i.checkState() == QtCore.Qt.Checked
                          for i, _ in self.rows)
        self.check_all_button.blockSignals(True)
        self.check_all_button.setChecked(all_checked)
        self.check_all_button.blockSignals(False)
        text = 'Uncheck All' if all_checked else 'Check All'
        self.check_all_button.setText(text)
        self.reload_button.setEnabled(
            any(i.checkState() == QtCore.Qt.Checked for i, _ in self.rows))

    def checked_layers(self):
        """The layers whose rows are checked.

        :rtype: list
        """
        return [layer for item, layer in self.rows
                if item.checkState() == QtCore.Qt.Checked]


class UnsavedChangesMessage(QtWidgets.QMessageBox):
    @classmethod
    def save_before_close(cls, header=None, info=None):
        header = header or 'Unsaved changes detected.'
        message = cls()
        message.setWindowTitle('Unsaved Changes!')
        message.setText(header)
        info = info or 'Do you want to save your changes?'
        message.setInformativeText(info)
        message.setStandardButtons(message.Save |
                                   message.Discard |
                                   message.Cancel)
        message.setIcon(message.Warning)
        return message.exec_()


class FileChangedMessage(QtWidgets.QMessageBox):
    """Asks what to do about a layer file something else has changed on
    disk since the editor last read or wrote it.
    """
    OVERWRITE = 'overwrite'
    RELOAD = 'reload'
    CANCEL = 'cancel'

    @classmethod
    def before_save(cls, layer_path, parent=None):
        """Ask before saving over a file that changed on disk.

        :param layer_path: the file about to be saved over
        :param parent: widget to parent the message to
        :return: OVERWRITE, RELOAD or CANCEL
        :rtype: str
        """
        message = cls(parent)
        message.setWindowTitle('File Changed on Disk')
        message.setIcon(cls.Icon.Warning)
        message.setText('"{}" has changed on disk since it was opened or '
                        'last saved.'.format(os.path.basename(layer_path)))
        message.setInformativeText(
            'Overwrite it with this graph, losing what changed on disk, or '
            'reload it, losing what is unsaved here?')
        message.setDetailedText(layer_path)
        overwrite = message.addButton('Overwrite', cls.ButtonRole.AcceptRole)
        reload_button = message.addButton('Reload...', cls.ButtonRole.ActionRole)
        cancel = message.addButton(cls.StandardButton.Cancel)
        message.setDefaultButton(cancel)
        message.exec_()
        clicked = message.clickedButton()
        if clicked is overwrite:
            return cls.OVERWRITE
        if clicked is reload_button:
            return cls.RELOAD
        return cls.CANCEL

    @classmethod
    def offer_reload(cls, layer_paths, unsaved=(), parent=None):
        """Offer to reload files that changed on disk while the editor was
        in the background.

        :param layer_paths: files that changed
        :param unsaved: those of them with unsaved changes here
        :param parent: widget to parent the message to
        :return: whether to reload them
        :rtype: bool
        """
        message = cls(parent)
        message.setWindowTitle('Files Changed on Disk')
        message.setIcon(cls.Icon.Question)
        names = [os.path.basename(p) for p in layer_paths]
        if len(names) == 1:
            text = '"{}" has changed on disk.'.format(names[0])
        else:
            text = '{} files of this graph have changed on disk.'.format(
                len(names))
        message.setText(text)
        info = 'Reload to see the changes. Reloading can be undone.'
        if unsaved:
            info += ('\nUnsaved changes to {} are replaced by what is on '
                     'disk.'.format(', '.join('"{}"'.format(
                        os.path.basename(p)) for p in unsaved)))
        message.setInformativeText(info)
        message.setDetailedText('\n'.join(layer_paths))
        reload_button = message.addButton('Reload', cls.ButtonRole.AcceptRole)
        message.addButton('Keep Mine', cls.ButtonRole.RejectRole)
        message.setDefaultButton(reload_button)
        message.exec_()
        return message.clickedButton() is reload_button


class MissingReferencesMessage(QtWidgets.QMessageBox):
    """Says which references a graph that was just opened could not load,
    with a button to open the Reference Editor on them. It is shown, not
    run, so nothing waits on it.
    """
    edit_requested = QtCore.Signal()

    def __init__(self, missing, parent=None):
        """
        :param missing: [(layer, [reference, ...]), ...] as
            StageModel.missing_references gives them
        """
        super(MissingReferencesMessage, self).__init__(parent)
        self.setModal(False)
        self.setWindowTitle('References Not Found')
        self.setIcon(self.Icon.Warning)
        count = sum(len(references) for _, references in missing)
        if count == 1:
            text = '1 reference could not be loaded.'
        else:
            text = '{} references could not be loaded.'.format(count)
        self.setText(text)
        self.setInformativeText(
            'They are kept as written, in case they resolve on another '
            'machine. Open the Reference Editor to point them at the right '
            'files.')
        lines = []
        for layer, references in missing:
            lines.append('{}:'.format(layer.get_alias()))
            lines.extend('    {}'.format(r) for r in references)
        self.setDetailedText('\n'.join(lines))
        self.edit_button = self.addButton('Edit References...',
                                          self.ButtonRole.AcceptRole)
        self.addButton('Ignore', self.ButtonRole.RejectRole)
        self.setDefaultButton(self.edit_button)
        self.buttonClicked.connect(self._on_clicked)

    def _on_clicked(self, button):
        if button is self.edit_button:
            self.edit_requested.emit()
