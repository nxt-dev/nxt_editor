# Built-in
import logging
import os
import webbrowser
from functools import partial

# External
from Qt import QtCore, QtGui, QtWidgets

# Internal
from . import DIRECTIONS
from nxt_editor.constants import NXT_WEBSITE
from nxt_editor import (align, bookmarks, connection_graphics_item,
                        layout_icons, sub_graphs, user_dir, wires)
from nxt_editor.dockwidgets import code_completion
from nxt import nxt_layer, DATA_STATE, nxt_path
from nxt_editor import colors, exec_icons, finder, file_search, file_browser
from nxt_editor import theme, vector_icons
from nxt_editor.layer_color_dialog import LayerColorDialog

logger = logging.getLogger('nxt')

# The icon an action has in menus, by its text, for the actions not given
# one of their own below: the drawing of whatever does the same to a node,
# or of what the action makes or changes.
MENU_ICONS = {
    'Open Graph': 'folder',
    'Find and Open Graph': 'folder',
    'Open Source': 'folder',
    file_browser.ACTION_TEXT: 'folder',
    'Reload Source...': 'reset',
    'Reset Font Size': 'reset',
    'Revert Font Size': 'reset',
    'Create Layer Above': 'plus',
    'Create Layer Below': 'plus',
    'Reference Layer Above': 'link',
    'Reference Layer Below': 'link',
    'Edit References...': 'link',
    'Remove Layer': 'delete',
    'Change Alias': 'pencil',
    'Rename Node': 'pencil',
    'Add Backdrop': 'plus',
    'Add Bookmark...': 'plus',
    'Recursive Delete Node': 'delete_node',
    'Find Node': 'locate',
    'Push Positions to Target Layer': 'meta_data',
    'Remove Meta Data from Target Layer': 'meta_data',
    'Revert child order': 'revert_node',
    'Toggle Start Point': 'add_startpoint',
    'Revert Start Point': 'remove_startpoint',
    'Toggle Breakpoint': 'add_breakpoint',
    'Pause Execution': 'pause',
    'Run Build': 'play',
    'Localize Instance Path': 'localize_node',
    'Revert Instance Path': 'revert_node',
    'Localize Exec Path': 'localize_node',
    'Revert Exec Path': 'revert_node',
    'Add Attribute': 'plus',
    'Remove Attribute': 'minus',
    'Localize Attribute': 'localize_node',
    'Revert Attribute': 'revert_node',
    'Copy Attributes': 'copy_node',
    'Paste Attributes': 'paste_node',
    'Copy Raw': 'raw_view',
    'Copy Resolved': 'copy_resolved',
    'Copy Cached': 'cached_view',
    'Copy Resolved Code': 'copy_resolved',
    'Localize Code': 'localize_node',
    'Revert Code': 'revert_node',
    'Execute Selection Locally': 'play',
    'Execute Selection Globally': 'play',
    'Delete Line': 'delete',
    'Clear All Logs': 'delete',
}


class NxtAction(QtWidgets.QAction):
    def __init__(self, text, parent=None):
        """Creates action that can have user defined shortcuts
        :param parent: Main window instance that will own the action.
        :param text: Name for the action that will be saved as the key
        in the hotkeys.json
        """
        super(NxtAction, self).__init__(text, parent)
        self.cached_user_shortcuts = self.cache_shortcuts()
        self.setShortcutContext(QtCore.Qt.WidgetShortcut)
        self.default_shortcut = None
        if text in MENU_ICONS:
            self.setIcon(vector_icons.svg(MENU_ICONS[text]))
        if parent:
            parent.addAction(self)
        if text in self.cached_user_shortcuts.keys():
            self.setShortcut(self.cached_user_shortcuts[text],
                             user_override=True)

    def cache_shortcuts(self):
        """Populates `self.cached_user_shortcuts` with a copy of the on-disk
        preference dictionary of shortcuts. Returns said copy.
        """
        self.cached_user_shortcuts = user_dir.hotkeys.copy()
        return self.cached_user_shortcuts

    def setShortcut(self, shortcut, user_override=False):
        self.cache_shortcuts()
        text = self.text()
        if not user_override:
            self.default_shortcut = shortcut
        if not user_override and text in self.cached_user_shortcuts.keys():
            shortcut = self.cached_user_shortcuts.get(text)
        elif user_override:
            self.save_shortcut(name=text, shortcut=shortcut)
        super(NxtAction, self).setShortcut(shortcut)

    def text(self):
        """Makes sure we get a string back at some point unicode messed us up"""
        text = super(NxtAction, self).text()
        return str(text)

    def setText(self, new_text):
        old_text = self.text()
        if not new_text:
            raise Exception('Sorry Nxt Actions must have valid text!')
        if old_text and old_text != new_text:
            # This code is only reached if somehow you change the name of
            # the action in the code, this does not retroactively update the
            # user's pref file!
            self.update_shortcut(old_text, new_text, self.shortcut())
        super(NxtAction, self).setText(new_text)

    def save_shortcut(self, name, shortcut):
        if isinstance(shortcut, QtGui.QKeySequence):
            shortcut = str(shortcut.toString())
        default_shortcut = self.default_shortcut
        if isinstance(default_shortcut, QtGui.QKeySequence):
            default_shortcut = default_shortcut.toString()
        if shortcut == default_shortcut:
            self.remove_shortcut(name)
        else:
            self.cached_user_shortcuts[name] = shortcut or None
        user_dir.hotkeys[name] = shortcut or None

    def update_shortcut(self, old_name, new_name, shortcut):
        self.cache_shortcuts()
        if isinstance(shortcut, QtGui.QKeySequence):
            shortcut = str(shortcut.toString())
        self.remove_shortcut(old_name)
        self.save_shortcut(new_name, shortcut)

    def remove_shortcut(self, name):
        if name in self.cached_user_shortcuts.keys():
            self.cached_user_shortcuts.pop(name)


class NxtActionContainer(QtWidgets.QWidget):
    def __init__(self, main_window):
        """QObject used to hold pointers to actions and organize them
        logically. In general actions in a container object should be
        ones that logically would NOT have conflicting hotkeys. For example
        you wouldn't want actions controlling the mute state of a  layer in
        the same container as actions controlling the disabled state of a node.

        Often action's triggered signal will need to be connected somewhere
        outside of the container object. Carefully consider when and where
        action is needed/used to determine if it should be connected to a
        when it is created in the container init.
        :param main_window: nxt MainWindow object
        """
        super(NxtActionContainer, self).__init__(parent=main_window)
        self.main_window = main_window
        self.main_window.tab_changed.connect(self.handle_model_change)
        self.action_display_order = []
        self.available_without_model = []
        self.prev_enabled_state = {}

    def get_action_data(self):
        """Parses the container for actions and assembles a sorted multi
        dimensional list. Each sub-list contains the following: Name, What's
        This, Tooltip, Shortcut (string), NxtAction. This data is intended to
        be used by the hotkey dockwidet.
        :return: list
        """
        action_list = []
        for action in self.actions():
            name = action.text()
            what = action.whatsThis()
            tool_tip = action.toolTip()
            shortcut = action.shortcut().toString()
            action_list += [[name, what, tool_tip, shortcut, action]]
        info = (len(action_list), self.objectName())
        logger.debug('{} action(s) found in {}'.format(*info))
        return action_list

    def actions(self):
        """Attempts to return the display order of the actions if it is
        different than the declaration order.
        :return: list
        """
        ordered_actions = self.action_display_order[:]
        for action in super(NxtActionContainer, self).actions():
            if action not in ordered_actions:
                ordered_actions += [action]
        return ordered_actions

    def handle_model_change(self):
        if not self.main_window.model:
            for action in self.actions():
                if action in self.available_without_model:
                    continue
                self.prev_enabled_state[action] = action.isEnabled()
                action.setEnabled(False)
        else:
            for action in self.actions():
                if action in self.available_without_model:
                    continue
                prev_state = self.prev_enabled_state.get(action, None)
                if prev_state is not None:
                    action.setEnabled(prev_state)
            self.prev_enabled_state = {}


class BoolUserPrefAction(NxtAction):
    """NxtAction that saves state between sessions via preference key."""
    def __init__(self, text, pref_key, default=False, parent=None):
        """NxtAction that saves state between sessions via preference key

        Note that default checked state is set during initialization, before
        signals have been hooked up. Meaning any later-connected function is not
        automatically called to "kick start" the application state. Either
        build that into the start of the UI, or call your action once manually
        to kick start.

        :param text: Action description.
        :type text: str
        :param pref_key: Preference key to save at
        :type pref_key: str
        :param default: Deafult value, loads default state from user pref, only
        falling back to this default when no save exists, defaults to False
        :type default: bool, optional
        :param parent: Action parent, defaults to None
        :type parent: QObject, optional
        """
        super(BoolUserPrefAction, self).__init__(text, parent)
        self.setCheckable(True)
        self.pref_key = pref_key
        self.setChecked(user_dir.user_prefs.get(self.pref_key, default))
        self.triggered.connect(self.on_triggered)

    def on_triggered(self):
        user_dir.user_prefs[self.pref_key] = bool(self.isChecked())


class AppActions(NxtActionContainer):
    def __init__(self, main_window):
        super(AppActions, self).__init__(main_window)
        self.setObjectName('Application Actions')
        # GENERAL ACTIONS
        context = QtCore.Qt.WindowShortcut
        # User docs

        def open_user_docs():
            webbrowser.open_new(NXT_WEBSITE)
        self.docs_action = NxtAction(text='User Docs', parent=self)
        self.docs_action.setShortcut('F1')
        self.docs_action.triggered.connect(open_user_docs)
        self.docs_action.setWhatsThis('Open user docs.')
        self.docs_action.setShortcutContext(context)
        # Undo
        self.undo_action = NxtAction(text='Undo', parent=self)
        self.undo_action.setShortcut('Ctrl+Z')
        self.undo_action.triggered.connect(self.main_window.undo)
        self.undo_action.setWhatsThis('Undo last command.')
        self.undo_action.setShortcutContext(context)

        # Redo
        self.redo_action = NxtAction(text='Redo', parent=self)
        self.redo_action.setShortcut('Ctrl+Shift+Z')
        self.redo_action.triggered.connect(self.main_window.redo)
        self.redo_action.setWhatsThis('Redo last command.')
        self.redo_action.setShortcutContext(context)

        # Close
        self.close_action = NxtAction(text='Exit', parent=self)
        self.close_action.setShortcut('Alt+F4')
        self.close_action.triggered.connect(self.main_window.close)
        self.close_action.setWhatsThis('Close nxt.')
        self.available_without_model.append(self.close_action)
        self.close_action.setShortcutContext(context)

        # New graph
        self.new_graph_action = NxtAction(text='New Graph',
                                          parent=self)
        self.new_graph_action.triggered.connect(self.main_window.new_tab)
        self.new_graph_action.setShortcut('Ctrl+N')
        self.new_graph_action.setShortcutContext(context)
        self.new_graph_action.setWhatsThis('New empty graph.')
        self.available_without_model.append(self.new_graph_action)

        # Open graph
        self.open_file_action = NxtAction(text='Open Graph',
                                          parent=self)
        self.open_file_action.triggered.connect(self.main_window.load_file)
        self.open_file_action.setShortcut('Ctrl+O')
        self.open_file_action.setShortcutContext(context)
        self.open_file_action.setWhatsThis('Open nxt file.')
        self.available_without_model.append(self.open_file_action)

        # Open Previous
        def open_previous():
            pref_key = user_dir.EDITOR_CACHE.LAST_CLOSED
            last_sessions = user_dir.editor_cache[pref_key]
            prev_session = []
            try:
                prev_session = last_sessions.pop(-1)
            except IndexError:
                logger.info("No more sessions to re-open")
            for path in prev_session:
                self.main_window.load_file(filepath=path)
            user_dir.editor_cache[pref_key] = last_sessions
        self.open_previous_action = NxtAction(text='Open Last Closed',
                                              parent=self)
        self.open_previous_action.setShortcut('Ctrl+Shift+T')
        self.open_previous_action.setShortcutContext(context)
        self.open_previous_action.setWhatsThis('Open previously closed file(s)')
        self.open_previous_action.triggered.connect(open_previous)
        self.available_without_model.append(self.open_previous_action)

        # Close Tab
        def close_tab():
            current_idx = self.main_window.open_files_tab_widget.currentIndex()
            self.main_window.open_files_tab_widget.close_tab(current_idx)

        self.close_tab_action = NxtAction(text='Close Tab',
                                          parent=self)
        self.close_tab_action.setShortcut('Ctrl+W')
        self.close_tab_action.setShortcutContext(context)
        self.close_tab_action.setWhatsThis('Close active tab')
        self.close_tab_action.triggered.connect(close_tab)

        # Open Find and Replace
        def open_find_rep():
            find_rep_widget = self.main_window.find_rep
            if not find_rep_widget.isVisible():
                find_rep_widget.show()
            find_rep_widget.raise_()

        self.find_rep_action = NxtAction(text='Find and Replace', parent=self)
        self.find_rep_action.setShortcut('Ctrl+F')
        self.find_rep_action.setShortcutContext(context)
        self.find_rep_action.setWhatsThis('Open find and replace dialog')
        self.find_rep_action.triggered.connect(open_find_rep)

        # Dock Widget Actions
        # Layer Manager
        self.layer_manager_action = NxtAction(text='Layer Manager',
                                              parent=self)
        self.layer_manager_action.setCheckable(True)
        self.layer_manager_action.setWhatsThis('Toggle the layer manager '
                                               'widget.')
        self.layer_manager_action.setShortcutContext(context)
        self.available_without_model.append(self.layer_manager_action)

        # Property editor
        self.property_editor_action = NxtAction(text='Property Editor',
                                                parent=self)
        self.property_editor_action.setCheckable(True)
        self.property_editor_action.setShortcutContext(context)
        self.property_editor_action.setWhatsThis('Toggle the property editor '
                                               'widget.')
        self.available_without_model.append(self.property_editor_action)

        # Code editor
        self.code_editor_action = NxtAction(text='Code Editor',
                                            parent=self)
        self.code_editor_action.setCheckable(True)
        self.code_editor_action.setShortcutContext(context)
        self.code_editor_action.setWhatsThis('Toggle the code editor widget.')
        self.available_without_model.append(self.code_editor_action)

        # History view
        self.history_view_action = NxtAction(text='History View',
                                             parent=self)
        self.history_view_action.setCheckable(True)
        self.history_view_action.setShortcutContext(context)
        self.history_view_action.setWhatsThis('Toggle the history view widget.')
        self.available_without_model.append(self.history_view_action)

        # Output log
        self.output_log_action = NxtAction(text='Output Log',
                                           parent=self)
        self.output_log_action.setCheckable(True)
        self.output_log_action.setShortcutContext(context)
        self.output_log_action.setWhatsThis('Toggle the output log widget.')
        self.available_without_model.append(self.output_log_action)

        # Stage view
        self.stage_view_action = NxtAction(text='Stage View', parent=self)
        self.stage_view_action.setCheckable(True)
        self.stage_view_action.setShortcutContext(context)
        self.stage_view_action.setWhatsThis('Toggle the graph.')
        self.available_without_model.append(self.stage_view_action)

        # Outliner
        self.outliner_action = NxtAction(text='Outliner', parent=self)
        self.outliner_action.setCheckable(True)
        self.outliner_action.setShortcutContext(context)
        self.outliner_action.setWhatsThis('Toggle the outliner, the graph\'s '
                                          'nodes as a tree in the order they '
                                          'run.')
        self.available_without_model.append(self.outliner_action)

        # Instance View
        self.instance_view_action = NxtAction(text='Instance View',
                                              parent=self)
        self.instance_view_action.setCheckable(True)
        self.instance_view_action.setShortcutContext(context)
        self.instance_view_action.setWhatsThis(
            'Toggle the Instance View, the nodes the selected node '
            'instances from and those that instance it.')
        self.available_without_model.append(self.instance_view_action)

        self.variables_view_action = NxtAction(text='Variables', parent=self)
        self.variables_view_action.setCheckable(True)
        self.variables_view_action.setShortcutContext(context)
        self.variables_view_action.setWhatsThis(
            "Toggle Variables, the values a node's code can see where it "
            "is stopped at a line breakpoint.")
        self.available_without_model.append(self.variables_view_action)

        # Hotkeys, a section of Preferences.
        self.hotkey_editor_action = NxtAction(text='Hotkey Editor',
                                              parent=self)
        self.hotkey_editor_action.setShortcutContext(context)
        self.hotkey_editor_action.setWhatsThis(
            'Open Preferences at Hotkeys, every action\'s keyboard '
            'shortcut.')
        self.hotkey_editor_action.triggered.connect(
            lambda _=False: self.main_window.open_preferences('Hotkeys'))
        self.available_without_model.append(self.hotkey_editor_action)

        # Build View
        self.build_view_action = NxtAction(text='Build View',
                                           parent=self)
        self.build_view_action.setCheckable(True)
        self.build_view_action.setShortcutContext(context)
        self.build_view_action.setWhatsThis('Toggle the build view '
                                            'widget.')
        self.available_without_model.append(self.build_view_action)

        # Workflow tools
        self.workflow_tools_action = NxtAction(text='Workflow Tools',
                                               parent=self)
        self.workflow_tools_action.setCheckable(True)
        self.workflow_tools_action.setShortcutContext(context)
        self.workflow_tools_action.setWhatsThis('Workflow tools dock widget.')
        self.available_without_model.append(self.workflow_tools_action)

        # AI assistant, only in the Window menu once it is turned on
        self.ai_assistant_action = NxtAction(text='AI Assistant',
                                             parent=self)
        self.ai_assistant_action.setCheckable(True)
        self.ai_assistant_action.setShortcutContext(context)
        self.ai_assistant_action.setWhatsThis('Chat with Claude, OpenAI or '
                                              'Grok about the graph.')
        self.available_without_model.append(self.ai_assistant_action)

        self.ai_settings_action = NxtAction(text='AI Assistant...',
                                            parent=self)
        self.ai_settings_action.setWhatsThis(
            'Turn the AI assistant on or off, sign in to providers and '
            'save API keys.')
        self.ai_settings_action.triggered.connect(
            lambda _=False: self.main_window.open_ai_settings())
        self.ai_settings_action.setShortcutContext(context)
        self.available_without_model.append(self.ai_settings_action)

        self.optional_components_action = NxtAction(
            text='Optional Components...', parent=self)
        self.optional_components_action.setWhatsThis(
            'Install extras the editor can use, such as jedi for smarter '
            'code completion.')
        self.optional_components_action.triggered.connect(
            lambda _=False: self.main_window.open_optional_components())
        self.optional_components_action.setShortcutContext(context)
        self.available_without_model.append(self.optional_components_action)

        self.preferences_action = NxtAction(text='Preferences...',
                                            parent=self)
        self.preferences_action.setWhatsThis(
            'Every preference you can set, by section, with what each '
            'does. Changes are made straight away.')
        self.preferences_action.triggered.connect(
            lambda _=False: self.main_window.open_preferences())
        self.preferences_action.setShortcut('Ctrl+,')
        self.preferences_action.setShortcutContext(context)
        self.available_without_model.append(self.preferences_action)

        self.env_files_action = NxtAction(text='Environment Variables...',
                                          parent=self)
        self.env_files_action.setWhatsThis(
            'Edit the env files nxt sets environment variables from when '
            'it starts: your own, the site\'s, and project files kept '
            'under version control.')
        self.env_files_action.triggered.connect(
            lambda _=False: self.main_window.open_env_files())
        self.env_files_action.setShortcutContext(context)
        self.available_without_model.append(self.env_files_action)
        # Hidden with an nxt core from before env files, which has nothing
        # for it to edit.
        from nxt_editor import env_dialog
        self.env_files_action.setVisible(env_dialog.available())

        self.color_range_action = NxtAction(text='Layer Color View...',
                                            parent=self)
        self.color_range_action.setWhatsThis(
            'How layer and backdrop colors are shown to you: white text '
            'safe, the default, or every hue at one lightness and chroma. '
            'It does not change the color of any layer.')
        self.color_range_action.triggered.connect(
            self.main_window.open_color_range)
        self.color_range_action.setShortcutContext(context)
        self.available_without_model.append(self.color_range_action)

        def find_node():
            if not self.main_window.model:
                return
            finder.FinderWidget(self.main_window, self.main_window.model).show()

        self.find_node_action = NxtAction(text='Find Node',
                                          parent=self)
        self.find_node_action.setWhatsThis('Find nodes by name, with * for '
                                           'anything and commas between '
                                           'names, then select and frame '
                                           'them.')
        self.find_node_action.setShortcut('/')
        self.find_node_action.triggered.connect(find_node)
        self.find_node_action.setShortcutContext(context)

        def find_and_open():
            parent = self.main_window
            width = parent.width()*.75
            window_path = self.main_window.get_current_tab_file_path()
            path = None
            if window_path:
                path = os.path.dirname(window_path)
            if not path:
                path = os.getcwd()
            filepath = file_search.Searcher.get_open_file_path(parent, width,
                                                               default=path)
            filepath = nxt_path.full_file_expand(filepath)
            if os.path.isfile(filepath):
                self.main_window.load_file(filepath)

        self.find_and_open_action = NxtAction(text='Find and Open Graph',
                                              parent=self)
        self.find_and_open_action.setShortcut('Ctrl+P')
        self.find_and_open_action.triggered.connect(find_and_open)
        self.find_and_open_action.setShortcutContext(context)
        self.available_without_model.append(self.find_and_open_action)

        def clear_logs():
            rich = self.main_window.output_log.rich_output_textedit
            raw = self.main_window.output_log.raw_output_textedit
            rich.clear()
            raw.clear()

        self.clear_logs_action = NxtAction(text='Clear All Logs',
                                           parent=self)
        self.clear_logs_action.setWhatsThis('Clear all the text from all of the output logs (raw and rich).')
        self.clear_logs_action.triggered.connect(clear_logs)
        self.clear_logs_action.setShortcutContext(context)
        self.available_without_model.append(self.clear_logs_action)

        # Toggle error ding sound
        def toggle_ding():
            pref_key = user_dir.USER_PREF.DING
            ding_state = self.toggle_ding_action.isChecked()
            user_dir.user_prefs[pref_key] = ding_state

        self.toggle_ding_action = NxtAction('Error sound', parent=self)
        self.toggle_ding_action.setWhatsThis('When enabled a "ding" sound will be played when NXT is given bad input '
                                             'or encounters and error')
        self.toggle_ding_action.setCheckable(True)
        _ding_state = user_dir.user_prefs.get(user_dir.USER_PREF.DING, True)
        self.toggle_ding_action.setChecked(_ding_state)
        self.toggle_ding_action.triggered.connect(toggle_ding)
        self.toggle_ding_action.setShortcutContext(context)
        self.available_without_model.append(self.toggle_ding_action)
        # Notice files changed on disk
        pref_key = user_dir.USER_PREF.CHECK_DISK_CHANGES
        self.check_disk_action = BoolUserPrefAction(
            'Notice Files Changed on Disk', pref_key, default=True,
            parent=self)
        self.check_disk_action.setWhatsThis(
            'When the editor comes back to the front, offer to reload the '
            "graph's files that something else has changed on disk. Saving "
            'over a changed file asks first either way.')
        self.check_disk_action.setShortcutContext(context)
        self.available_without_model.append(self.check_disk_action)

        # Keep what points at an attr or a node pointing at it when it
        # changes, see commands.refactor_attr_rename
        self.refactor_rename_action = BoolUserPrefAction(
            'Update Tokens on Attr Rename',
            user_dir.USER_PREF.REFACTOR_ATTR_RENAME, default=True,
            parent=self)
        self.refactor_rename_action.setWhatsThis(
            'When on, renaming an attribute also renames the tokens in its '
            'layer that use it, such as ${attr} and ${/node.attr}, so they '
            'keep working. Attributes of the same name on other nodes are '
            'left alone.')
        self.refactor_rename_action.setShortcutContext(context)
        self.available_without_model.append(self.refactor_rename_action)
        self.refactor_parent_action = BoolUserPrefAction(
            'Update Instance Paths on Parent',
            user_dir.USER_PREF.REFACTOR_INSTANCE_PATHS, default=True,
            parent=self)
        self.refactor_parent_action.setWhatsThis(
            'When on, parenting nodes also updates the instance paths in the '
            'layer that point at them, or at anything under them, so their '
            'instances follow. Relative paths stay relative.')
        self.refactor_parent_action.setShortcutContext(context)
        self.available_without_model.append(self.refactor_parent_action)

        # Font size actions
        self.increase_font_size_action = NxtAction(text='Increase Font '
                                                        'Size', parent=self)
        self.increase_font_size_action.setShortcut('Ctrl+=')
        self.increase_font_size_action.setShortcutContext(context)
        self.increase_font_size_action.setAutoRepeat(False)
        #  Decrease font size action
        self.decrease_font_size_action = NxtAction(text='Decrease Font Size',
                                                   parent=self)
        self.decrease_font_size_action.setShortcut('Ctrl+-')
        self.decrease_font_size_action.setShortcutContext(context)
        self.decrease_font_size_action.setAutoRepeat(False)
        # Reset font size action
        self.reset_font_size_action = NxtAction(text='Reset Font Size',
                                                parent=self)
        self.reset_font_size_action.setShortcut('Ctrl+0')
        self.reset_font_size_action.setShortcutContext(context)
        self.reset_font_size_action.setAutoRepeat(False)

        self.action_display_order = [self.increase_font_size_action,
                                     self.decrease_font_size_action,
                                     self.reset_font_size_action,
                                     self.find_node_action,
                                     self.new_graph_action,
                                     self.open_file_action, self.undo_action,
                                     self.redo_action,
                                     self.layer_manager_action,
                                     self.property_editor_action,
                                     self.code_editor_action,
                                     self.history_view_action,
                                     self.build_view_action,
                                     self.output_log_action,
                                     self.stage_view_action,
                                     self.outliner_action,
                                     self.instance_view_action,
                                     self.variables_view_action,
                                     self.hotkey_editor_action,
                                     self.workflow_tools_action,
                                     self.ai_assistant_action,
                                     self.ai_settings_action,
                                     self.toggle_ding_action,
                                     self.check_disk_action,
                                     self.preferences_action,
                                     self.refactor_rename_action,
                                     self.refactor_parent_action,
                                     self.clear_logs_action,
                                     self.close_action]


class LayerActions(NxtActionContainer):
    def __init__(self, main_window):
        super(LayerActions, self).__init__(main_window)
        self.setObjectName('Layers')
        app_context = QtCore.Qt.WindowShortcut
        widget_context = QtCore.Qt.WidgetWithChildrenShortcut
        # Save
        self.save_layer_action = NxtAction(text='Save Layer',
                                           parent=self)
        self.save_layer_action.setAutoRepeat(False)
        self.save_layer_action.setData(None)
        self.save_layer_action.setShortcut('Ctrl+S')
        self.save_layer_action.setShortcutContext(app_context)
        self.save_layer_action.setToolTip('Save Layer')
        self.save_layer_action.setWhatsThis('Saves the current layer to disc')

        def save_layer():
            layer = self.save_layer_action.data()
            clear_action_data(self.actions())
            self.main_window.save_layer(layer)
        self.save_layer_action.triggered.connect(save_layer)
        # Edit references
        self.edit_references_action = NxtAction(text='Edit References...',
                                                parent=self)
        self.edit_references_action.setAutoRepeat(False)
        self.edit_references_action.setData(None)
        self.edit_references_action.setToolTip('Edit which layers this layer '
                                               'references')
        self.edit_references_action.setWhatsThis(
            'Change what a layer references. Applying reloads the referenced '
            'layers and recomposites; the layer is written when you save it.')

        def edit_references():
            layer = self.edit_references_action.data()
            clear_action_data(self.actions())
            self.main_window.edit_layer_references(layer)
        self.edit_references_action.triggered.connect(edit_references)
        # Save as
        self.save_layer_as_action = NxtAction(text='Save Layer As',
                                              parent=self)
        self.save_layer_as_action.setAutoRepeat(False)
        self.save_layer_as_action.setData(None)
        self.save_layer_as_action.setShortcut('Ctrl+Shift+S')
        self.save_layer_as_action.setShortcutContext(app_context)

        def save_layer_as():
            layer = self.save_layer_as_action.data()
            clear_action_data(self.actions())
            self.main_window.save_layer_as(layer)
        self.save_layer_as_action.triggered.connect(save_layer_as)
        # Save all layers
        self.save_all_layers_action = NxtAction(text='Save All Layers',
                                                parent=self)
        self.save_all_layers_action.setShortcutContext(app_context)
        save_all = self.main_window.save_all_layers
        self.save_all_layers_action.triggered.connect(save_all)
        # Open source
        self.open_source_action = NxtAction(text='Open Source',
                                            parent=self)
        self.open_source_action.setWhatsThis('Open target layer in new tab.')
        self.open_source_action.setAutoRepeat(False)
        self.open_source_action.setData(None)
        self.open_source_action.setShortcut('Ctrl+Shift+O')
        self.open_source_action.setShortcutContext(app_context)

        def open_source():
            layer = self.open_source_action.data()
            clear_action_data(self.actions())
            self.main_window.open_source(layer)
        self.open_source_action.triggered.connect(open_source)
        # Reload source
        self.reload_source_action = NxtAction(text='Reload Source...',
                                              parent=self)
        self.reload_source_action.setAutoRepeat(False)
        self.reload_source_action.setData(None)
        self.reload_source_action.setToolTip('Re-read this layer and what '
                                             'it references from disk')
        self.reload_source_action.setWhatsThis(
            'Re-read a layer, and as much of what it references as you '
            'choose, from disk, and composite the graph again. Anything '
            'unsaved in a reloaded layer is lost, and it can be undone.')

        def reload_source():
            layer = self.reload_source_action.data()
            clear_action_data(self.actions())
            self.main_window.reload_layer_source(layer)
        self.reload_source_action.triggered.connect(reload_source)
        # Show in the file browser
        self.show_in_file_browser_action = NxtAction(
            text=file_browser.ACTION_TEXT, parent=self)
        self.show_in_file_browser_action.setAutoRepeat(False)
        self.show_in_file_browser_action.setData(None)
        self.show_in_file_browser_action.setToolTip('Open the folder this '
                                                    'layer is saved in')
        self.show_in_file_browser_action.setWhatsThis(
            'Open the folder a layer is saved in, in Explorer, the Finder or '
            "the file manager, with the layer's file selected.")

        def show_in_file_browser():
            layer = self.show_in_file_browser_action.data()
            clear_action_data(self.actions())
            self.main_window.show_layer_in_file_browser(layer)
        self.show_in_file_browser_action.triggered.connect(
            show_in_file_browser)
        # Change color
        self.change_color_action = NxtAction(text='Change Color',
                                             parent=self)
        self.change_color_action.setAutoRepeat(False)
        self.change_color_action.setData(None)

        def change_color():
            layer = self.change_color_action.data()
            self.change_color_action.setData(None)
            if not layer:
                layer = self.main_window.model.target_layer
            if not layer:
                return
            # Only colors white text reads on, see LayerColorDialog.
            model = self.main_window.model
            color_name = LayerColorDialog.get_color(
                model.get_layer_color(layer), parent=self.main_window)
            if color_name:
                model.set_layer_color(layer_path=layer.real_path,
                                      color=color_name)
        self.change_color_action.triggered.connect(change_color)
        # Change Alias
        self.change_alias_action = NxtAction(text='Change Alias',
                                             parent=self)
        self.change_alias_action.setAutoRepeat(False)
        self.change_alias_action.setData(None)
        # Remove layer
        self.remove_layer_action = NxtAction(text='Remove Layer',
                                             parent=self)
        self.remove_layer_action.setAutoRepeat(False)
        self.remove_layer_action.setData(None)

        def remove_layer():
            layer = self.remove_layer_action.data()
            clear_action_data(self.actions())
            if not layer:
                layer = self.main_window.model.display_layer
            if not layer:
                return
            safe = self.main_window.validate_layers_saved(single_layer=layer)
            if not safe:
                return
            self.main_window.model.remove_sublayer(layer)
        self.remove_layer_action.triggered.connect(remove_layer)
        # Mute layer
        self.mute_layer_action = NxtAction(text='Toggle Layer Mute',
                                           parent=self)
        self.mute_layer_action.setAutoRepeat(False)
        self.mute_layer_action.setData(None)
        self.mute_layer_action.setShortcut('M')
        self.mute_layer_action.setShortcutContext(widget_context)

        def mute_layer():
            layer = self.mute_layer_action.data()
            clear_action_data(self.actions())
            if not layer:
                layer = self.main_window.model.target_layer
            if not layer:
                return
            self.main_window.model.mute_toggle_layer(layer)
        self.mute_layer_action.triggered.connect(mute_layer)
        # Solo layer
        self.solo_layer_action = NxtAction(text='Toggle Layer Solo',
                                           parent=self)
        self.solo_layer_action.setAutoRepeat(False)
        self.solo_layer_action.setData(None)
        self.solo_layer_action.setShortcut('S')
        self.solo_layer_action.setShortcutContext(widget_context)

        def solo_layer():
            layer = self.solo_layer_action.data()
            clear_action_data(self.actions())
            if not layer:
                layer = self.main_window.model.target_layer
            if not layer:
                return
            self.main_window.model.solo_toggle_layer(layer)
        self.solo_layer_action.triggered.connect(solo_layer)
        # Create Above
        self.new_layer_above_action = NxtAction(text='Create Layer Above',
                                                parent=self)
        self.new_layer_above_action.setData(None)
        self.new_layer_above_action.setShortcutContext(widget_context)

        def new_above():
            layer = self.new_layer_above_action.data()
            clear_action_data(self.actions())
            if not layer:
                layer = self.main_window.model.target_layer
            if not layer:
                return
            self.main_window.model.new_layer(layer, nxt_layer.AUTHORING.CREATE,
                                             nxt_layer.AUTHORING.ABOVE)
        self.new_layer_above_action.triggered.connect(new_above)
        # Create Below
        self.new_layer_below_action = NxtAction(text='Create Layer Below',
                                                parent=self)
        self.new_layer_below_action.setData(None)
        self.new_layer_below_action.setShortcutContext(widget_context)

        def new_below():
            layer = self.new_layer_below_action.data()
            clear_action_data(self.actions())
            if not layer:
                layer = self.main_window.model.target_layer
            if not layer:
                return
            self.main_window.model.new_layer(layer, nxt_layer.AUTHORING.CREATE,
                                             nxt_layer.AUTHORING.BELOW)
        self.new_layer_below_action.triggered.connect(new_below)
        # Ref Above
        self.ref_layer_above_action = NxtAction(text='Reference Layer Above',
                                                parent=self)

        self.ref_layer_above_action.setData(None)
        self.ref_layer_above_action.setShortcutContext(widget_context)

        def ref_above():
            layer = self.ref_layer_above_action.data()
            clear_action_data(self.actions())
            if not layer:
                layer = self.main_window.model.target_layer
            if not layer:
                return
            reference = nxt_layer.AUTHORING.REFERENCE
            self.main_window.model.new_layer(layer, reference,
                                             nxt_layer.AUTHORING.ABOVE)
        self.ref_layer_above_action.triggered.connect(ref_above)
        # Ref Below
        self.ref_layer_below_action = NxtAction(text='Reference Layer Below',
                                                parent=self)
        self.ref_layer_below_action.setData(None)
        self.ref_layer_below_action.setShortcutContext(widget_context)

        def ref_below():
            layer = self.ref_layer_below_action.data()
            clear_action_data(self.actions())
            if not layer:
                layer = self.main_window.model.target_layer
            if not layer:
                return
            reference = nxt_layer.AUTHORING.REFERENCE
            self.main_window.model.new_layer(layer, reference,
                                             nxt_layer.AUTHORING.BELOW)
        self.ref_layer_below_action.triggered.connect(ref_below)
        # Layer Manager Table View
        pref_key = user_dir.USER_PREF.LAYER_TABLE
        text = 'Layer Manager as Table'
        self.lay_manger_table_action = BoolUserPrefAction(text, pref_key,
                                                          parent=self)
        self.lay_manger_table_action.setShortcut('V')
        self.lay_manger_table_action.setShortcutContext(widget_context)

        self.action_display_order = [self.save_layer_action,
                                     self.save_layer_as_action,
                                     self.save_all_layers_action,
                                     self.open_source_action,
                                     self.reload_source_action,
                                     self.show_in_file_browser_action,
                                     self.mute_layer_action,
                                     self.solo_layer_action,
                                     self.change_color_action,
                                     self.change_alias_action,
                                     self.new_layer_above_action,
                                     self.new_layer_below_action,
                                     self.ref_layer_above_action,
                                     self.ref_layer_below_action,
                                     self.remove_layer_action,
                                     self.edit_references_action]


class NodeActions(NxtActionContainer):
    def __init__(self, main_window):
        super(NodeActions, self).__init__(main_window)
        self.setObjectName('Nodes')
        # add node
        self.add_node_action = NxtAction(text='Add Node',
                                         parent=self)
        self.add_node_action.setShortcut('N')
        self.add_node_action.setAutoRepeat(False)
        self.add_node_action.setToolTip('Add Node')
        self.add_node_action.setWhatsThis('Add a new node to the current '
                                          'graph')
        self.add_node_action.setIcon(
            vector_icons.svg('add_node', hover=vector_icons.GREEN))

        def add_node():
            self.main_window.view.add_node()
        self.add_node_action.triggered.connect(add_node)

        # add backdrop
        self.add_backdrop_action = NxtAction(text='Add Backdrop',
                                             parent=self)
        self.add_backdrop_action.setShortcut('C')
        self.add_backdrop_action.setAutoRepeat(False)
        self.add_backdrop_action.setWhatsThis('Add a backdrop around the '
                                              'selected nodes, or an empty '
                                              'one when none are selected.')

        def add_backdrop():
            if self.main_window.view:
                self.main_window.view.add_backdrop()
        self.add_backdrop_action.triggered.connect(add_backdrop)

        # delete nodes
        def del_nodes(recursive=False):
            # A selected backdrop is deleted on its own, never together
            # with nodes. Points on lines go with the nodes a box picked
            # up alongside them, as one undo.
            view = self.main_window.view
            model = self.main_window.model
            if model is not None and model.meta_data_mode:
                # Only meta data is edited in Meta Data mode: the nodes and
                # backdrops stay, and what the target layer itself says of
                # them goes, so the graph shows the next layer's. Below the
                # nodes too with the recursive delete.
                paths = list(model.get_selected_nodes())
                if recursive:
                    for path in list(paths):
                        paths += model.get_descendants(path, model.comp_layer,
                                                       include_implied=True)
                backdrop_ids = view.selected_backdrops if view else ()
                model.clear_layer_meta_data(model.target_layer,
                                            node_paths=paths,
                                            backdrop_ids=backdrop_ids)
                return
            if view and view.selected_points:
                if not model.selection:
                    view.delete_selected_points()
                    return
                model.undo_stack.beginMacro('Delete')
                try:
                    view.delete_selected_points()
                    model.delete_nodes(recursive=recursive)
                finally:
                    model.undo_stack.endMacro()
                return
            if view and view.delete_selected_backdrops():
                return
            model.delete_nodes(recursive=recursive)
        self.delete_node_action = NxtAction(text='Delete Node', parent=self)
        self.delete_node_action.setShortcut('Del')
        self.delete_node_action.setWhatsThis('Delete the selected node(s).')
        self.delete_node_action.triggered.connect(partial(del_nodes, False))
        self.delete_node_action.setIcon(
            vector_icons.svg('delete_node', hover=vector_icons.RED))
        # Recursive delete node
        self.recursive_delete_node_action = NxtAction(text='Recursive Delete '
                                                           'Node', parent=self)
        self.recursive_delete_node_action.setWhatsThis('Delete selected node '
                                                       'and all of its '
                                                       'descendants '
                                                       'recursively.')
        self.recursive_delete_node_action.setShortcut('Shift+Del')
        self.recursive_delete_node_action.triggered.connect(partial(del_nodes,
                                                                    True))

        # duplicate node
        self.duplicate_node_action = NxtAction(text='Duplicate Node',
                                               parent=self)
        self.duplicate_node_action.setShortcut('Ctrl+D')
        self.duplicate_node_action.setAutoRepeat(False)

        def dupe_nodes():
            self.main_window.model.duplicate_nodes()
        self.duplicate_node_action.triggered.connect(dupe_nodes)
        self.duplicate_node_action.setIcon(
            vector_icons.svg('duplicate_node', hover=vector_icons.BLUE))

        # instance node
        self.instance_node_action = NxtAction(text='Instance Node',
                                              parent=self)
        self.instance_node_action.setShortcut('Ctrl+I')
        self.instance_node_action.setAutoRepeat(False)

        def inst_nodes():
            self.main_window.model.instance_nodes()
        self.instance_node_action.triggered.connect(inst_nodes)
        self.instance_node_action.setIcon(
            vector_icons.svg('instance_node', hover=vector_icons.YELLOW))

        # remove instance node
        self.remove_instance_action = NxtAction(text='Remove Instance',
                                                parent=self)
        self.remove_instance_action.setShortcut('Ctrl+Shift+I')
        self.remove_instance_action.setAutoRepeat(False)
        self.remove_instance_action.setToolTip('Removes Instance')
        self.remove_instance_action.setWhatsThis('Removes instance path from '
                                                 'node overloading weaker '
                                                 'layer instance opinions.')
        self.remove_instance_action.setIcon(
            vector_icons.svg('uninstance_node', hover=vector_icons.YELLOW))

        def rm_inst():
            model = self.main_window.model
            for node_path in model.selection:
                self.main_window.model.set_node_instance(node_path, '',
                                                         model.target_layer)
        self.remove_instance_action.triggered.connect(rm_inst)
        # self.addSeparator()

        # cut node
        self.cut_node_action = NxtAction(text='Cut', parent=self)
        self.cut_node_action.setShortcut('Ctrl+X')

        def cut_nodes():
            self.main_window.model.cut_nodes()
        self.cut_node_action.triggered.connect(cut_nodes)
        self.cut_node_action.setIcon(
            vector_icons.svg('cut_node', hover=vector_icons.RED))

        # copy node
        self.copy_node_action = NxtAction(text='Copy', parent=self)
        self.copy_node_action.setShortcut('Ctrl+C')
        self.copy_node_action.setShortcutContext(QtCore.Qt.WidgetShortcut)

        def copy_nodes():
            self.main_window.model.copy_nodes()
        self.copy_node_action.triggered.connect(copy_nodes)
        self.copy_node_action.setIcon(
            vector_icons.svg('copy_node', hover=vector_icons.BLUE))

        # paste node
        self.paste_node_action = NxtAction(text='Paste', parent=self)
        self.paste_node_action.setShortcut('Ctrl+V')

        def paste_nodes():
            self.main_window.view.paste_nodes()
        self.paste_node_action.triggered.connect(paste_nodes)
        self.paste_node_action.setIcon(
            vector_icons.svg('paste_node', hover=vector_icons.GREEN))

        # self.addSeparator()

        # localize node
        self.localize_node_action = NxtAction(text='Localize Node',
                                              parent=self)

        def localize_nodes():
            self.main_window.model.localize_nodes()
        self.localize_node_action.triggered.connect(localize_nodes)
        self.localize_node_action.setIcon(
            vector_icons.svg('localize_node', hover=vector_icons.GREEN))
        # revert node
        self.revert_node_action = NxtAction(text='Revert Node', parent=self)

        def revert_nodes():
            tgt = self.main_window.model.target_layer
            self.main_window.model.revert_nodes(layer=tgt)
        self.revert_node_action.triggered.connect(revert_nodes)
        self.revert_node_action.setIcon(
            vector_icons.svg('revert_node', hover=vector_icons.RED))
        # Push positions to the target layer

        def push_positions():
            self.main_window.model.push_node_positions()
        self.push_positions_action = NxtAction(
            text='Push Positions to Target Layer', parent=self)
        self.push_positions_action.setToolTip(
            'Push Positions to Target Layer')
        self.push_positions_action.setWhatsThis(
            'Write where the selected nodes are now onto the target layer, '
            'so it keeps this layout without the layers above it.')
        self.push_positions_action.triggered.connect(push_positions)
        # Select all

        def select_all():
            self.main_window.view.select_all()
        self.select_all_action = NxtAction(text='Select All Nodes',
                                           parent=self)

        self.select_all_action.setShortcut('Ctrl+A')
        self.select_all_action.triggered.connect(select_all)
        self.select_all_action.setIconText('Select All')
        self.select_all_action.setIcon(layout_icons.select_all_icon())

        def select_all_tip():
            # With the shortcut, kept up to date when it is rebound.
            tip = 'Select all nodes'
            keys = self.select_all_action.shortcut().toString(
                QtGui.QKeySequence.NativeText)
            if keys:
                tip += ' ({})'.format(keys)
            if self.select_all_action.toolTip() != tip:
                self.select_all_action.setToolTip(tip)
        select_all_tip()
        self.select_all_action.changed.connect(select_all_tip)

        # Rename node

        def rename_node():
            # Renamed where it was asked for: in its Outliner row when the
            # Outliner has focus, else on the node in the graph.
            outliner = getattr(self.main_window, 'outliner', None)
            if outliner is not None and outliner.tree.hasFocus():
                outliner.rename_selected()
                return
            self.main_window.view.rename_node()
        self.rename_node_action = NxtAction(text='Rename Node', parent=self)
        self.rename_node_action.setShortcut('F2')
        self.rename_node_action.setWhatsThis('Rename the selected node.')
        self.rename_node_action.triggered.connect(rename_node)

        # Open the graph a sub-graph node runs, see nxt_editor.sub_graphs
        def open_sub_graph():
            model = self.main_window.model
            selected = model.get_selected_nodes() if model else []
            path = (sub_graphs.graph_path(model, selected[0])
                    if len(selected) == 1 else None)
            if path:
                self.main_window.load_file(path)
        self.open_sub_graph_action = NxtAction(text='Open Sub-graph',
                                               parent=self)
        self.open_sub_graph_action.setShortcut('Ctrl+Shift+G')
        self.open_sub_graph_action.setAutoRepeat(False)
        self.open_sub_graph_action.setWhatsThis(
            'Open the graph the selected sub-graph node runs, named in its '
            '_graph_path, in a new tab.')
        self.open_sub_graph_action.triggered.connect(open_sub_graph)
        # Disable node

        def toggle_disable():
            self.main_window.model.toggle_nodes_enabled()
        self.disable_node_action = NxtAction(text='Enable/Disable Node',
                                             parent=self)
        self.disable_node_action.setShortcut('D')
        self.disable_node_action.setAutoRepeat(False)
        self.disable_node_action.triggered.connect(toggle_disable)
        # Revert child order

        def revert_child_order():
            self.main_window.model.revert_child_order()
        self.revert_child_order_action = NxtAction(text='Revert child order',
                                                   parent=self)
        self.revert_child_order_action.triggered.connect(revert_child_order)

        # move up in child order

        def up_child_order():
            model = self.main_window.model
            if model:
                model.reorder_child_nodes(model.get_selected_nodes(), -1)
        self.up_child_order_action = NxtAction(text='Move up in child '
                                                    'order', parent=self)
        self.up_child_order_action.triggered.connect(up_child_order)
        self.up_child_order_action.setShortcut('Ctrl+Up')
        # move down in child order
        self.down_child_order_action = NxtAction(text='Move down in child '
                                                      'order', parent=self)

        def down_child_order():
            model = self.main_window.model
            if model:
                model.reorder_child_nodes(model.get_selected_nodes(), 1)

        self.down_child_order_action.triggered.connect(down_child_order)
        self.down_child_order_action.setShortcut('Ctrl+Down')

        # Parent node action

        def parent_nodes():
            sel_node_paths = self.main_window.model.get_selected_nodes()
            if len(sel_node_paths) > 1:
                node_paths = sel_node_paths[:-1]
                parent_path = sel_node_paths[-1]
            else:
                logger.info("Not enough nodes selected for parent command.")
                return
            self.main_window.model.parent_nodes(node_paths=node_paths,
                                                parent_path=parent_path)
        self.parent_nodes_action = NxtAction(text='Parent', parent=self)
        self.parent_nodes_action.setShortcut('P')
        self.parent_nodes_action.setAutoRepeat(False)
        self.parent_nodes_action.triggered.connect(parent_nodes)
        self.parent_nodes_action.setWhatsThis('Parent node(s).')
        # Un-Parent node action

        def unparent_nodes():
            model = self.main_window.model
            model.parent_nodes(node_paths=model.get_selected_nodes(),
                               parent_path=nxt_path.WORLD)
        self.unparent_nodes_action = NxtAction(text='Un-Parent', parent=self)
        self.unparent_nodes_action.setShortcut('Shift+P')
        self.unparent_nodes_action.setAutoRepeat(False)
        self.unparent_nodes_action.triggered.connect(unparent_nodes)
        self.unparent_nodes_action.setWhatsThis('Un-parent node(s).')

        # Toggle Collapse
        def toggle_collapse(recursive):
            model = self.main_window.model
            model.toggle_node_collapse(model.get_selected_nodes(),
                                       recursive_down=recursive)
        self.toggle_collapse_action = NxtAction(text='Toggle Node Collapse',
                                                parent=self)
        self.toggle_collapse_action.setShortcut('Alt+C')
        self.toggle_collapse_action.setAutoRepeat(False)
        self.toggle_collapse_action.setWhatsThis('Toggle the collapse state '
                                                 'for the selected node(s).')
        self.toggle_collapse_action.triggered.connect(partial(toggle_collapse,
                                                              False))

        self.toggle_recursive_collapse_action = NxtAction(text='Recursive '
                                                               'Toggle Node '
                                                               'Collapse',
                                                          parent=self)
        self.toggle_recursive_collapse_action.setShortcut('Shift+Alt+C')
        self.toggle_recursive_collapse_action.setAutoRepeat(False)
        self.toggle_recursive_collapse_action.setWhatsThis('Recursively toggle '
                                                           'the collapse '
                                                           'state for the '
                                                           'selected node(s).')
        func = partial(toggle_collapse, True)
        self.toggle_recursive_collapse_action.triggered.connect(func)

        self.action_display_order = [self.select_all_action,
                                     self.add_node_action,
                                     self.add_backdrop_action,
                                     self.delete_node_action,
                                     self.recursive_delete_node_action,
                                     self.cut_node_action,
                                     self.copy_node_action,
                                     self.paste_node_action,
                                     self.duplicate_node_action,
                                     self.instance_node_action,
                                     self.remove_instance_action,
                                     self.localize_node_action,
                                     self.revert_node_action,
                                     self.open_sub_graph_action,
                                     self.push_positions_action,
                                     self.disable_node_action,
                                     self.parent_nodes_action,
                                     self.unparent_nodes_action,
                                     self.up_child_order_action,
                                     self.down_child_order_action,
                                     self.toggle_collapse_action,
                                     self.toggle_recursive_collapse_action]


class PropertyEditorActions(NxtActionContainer):
    def __init__(self, main_window):
        super(PropertyEditorActions, self).__init__(main_window)
        self.setObjectName('Property Editor')
        context = QtCore.Qt.WidgetWithChildrenShortcut
        # localize instance path action
        self.localize_inst_path_action = NxtAction(text='Localize '
                                                        'Instance Path',
                                                   parent=self)
        self.localize_inst_path_action.setShortcutContext(context)
        self.localize_inst_path_action.setAutoRepeat(False)
        # revert instance path action
        self.revert_inst_path_action = NxtAction(text='Revert Instance Path',
                                                 parent=self)
        self.revert_inst_path_action.setShortcutContext(context)
        self.revert_inst_path_action.setAutoRepeat(False)
        # localize exec connection action
        self.localize_exec_path_action = NxtAction(text='Localize Exec Path',
                                                   parent=self)
        self.localize_exec_path_action.setShortcutContext(context)
        self.localize_exec_path_action.setAutoRepeat(False)
        # revert exec connection action
        self.revert_exec_path_action = NxtAction(text='Revert Exec Path',
                                                 parent=self)
        self.revert_exec_path_action.setShortcutContext(context)
        self.revert_exec_path_action.setAutoRepeat(False)
        # Add attr action
        self.add_attr_action = NxtAction(text='Add Attribute', parent=self)
        self.add_attr_action.setShortcut('Ctrl+A')
        self.add_attr_action.setShortcutContext(context)
        self.add_attr_action.setAutoRepeat(False)
        # Remove attr action
        self.remove_attr_action = NxtAction(text='Remove Attribute',
                                            parent=self)
        self.remove_attr_action.setShortcutContext(context)
        self.remove_attr_action.setAutoRepeat(False)
        # Localize attr action
        self.localize_attr_action = NxtAction(text='Localize Attribute',
                                              parent=self)
        self.localize_attr_action.setShortcutContext(context)
        self.localize_attr_action.setAutoRepeat(False)
        # Revert attr action
        self.revert_attr_action = NxtAction(text='Revert Attribute',
                                            parent=self)
        self.revert_attr_action.setShortcutContext(context)
        self.revert_attr_action.setAutoRepeat(False)
        # Copy and paste whole attributes, between nodes and graphs
        self.copy_attrs_action = NxtAction(text='Copy Attributes',
                                           parent=self)
        self.copy_attrs_action.setShortcut('Ctrl+C')
        self.copy_attrs_action.setShortcutContext(context)
        self.copy_attrs_action.setAutoRepeat(False)
        self.copy_attrs_action.setWhatsThis(
            'Copy the selected attributes, with their values, types and '
            'comments, to paste onto other nodes.')
        self.paste_attrs_action = NxtAction(text='Paste Attributes',
                                            parent=self)
        self.paste_attrs_action.setShortcut('Ctrl+V')
        self.paste_attrs_action.setShortcutContext(context)
        self.paste_attrs_action.setAutoRepeat(False)
        self.paste_attrs_action.setWhatsThis(
            'Add the copied attributes to the selected node(s) on the '
            'target layer, or set them where a node already has them.')
        # Copy actions
        self.copy_raw_action = NxtAction(text='Copy Raw')
        self.copy_raw_action.setShortcutContext(context)
        self.copy_raw_action.setAutoRepeat(False)
        self.copy_resolved_action = NxtAction(text='Copy Resolved')
        self.copy_resolved_action.setShortcutContext(context)
        self.copy_resolved_action.setAutoRepeat(False)
        self.copy_cached_action = NxtAction(text='Copy Cached')
        self.copy_cached_action.setShortcutContext(context)
        self.copy_cached_action.setAutoRepeat(False)


class NodeCommentActions(NxtActionContainer):
    def __init__(self, main_window):
        super(NodeCommentActions, self).__init__(main_window)
        self.setObjectName('Node Comment')
        self.accept_comment_action = NxtAction('Accept Node Comment',
                                               parent=self)
        self.accept_comment_action.setWhatsThis('Accepts the current text in '
                                                'the comment box as the node '
                                                'comment.')
        self.accept_comment_action.setShortcut('Ctrl+Return')

        self.cancel_comment_action = NxtAction('Cancel Node Comment',
                                               parent=self)
        self.cancel_comment_action.setWhatsThis('Cancels the edit of the node '
                                                'comment.')
        self.cancel_comment_action.setShortcut('Esc')


class AlignmentActions(NxtActionContainer):
    def __init__(self, main_window):
        super(AlignmentActions, self).__init__(main_window)
        self.setObjectName('Alignment')

        def toggle_grid_snap():
            pref_key = user_dir.USER_PREF.GRID_SNAP
            state = self.snap_action.isChecked()
            user_dir.user_prefs[pref_key] = state
        self.snap_action = NxtAction(text='Toggle Grid Snapping',
                                     parent=self)
        self.snap_action.setShortcut('Ctrl+G')
        self.snap_action.setToolTip('Toggle snap to grid')
        self.snap_action.setWhatsThis('Toggles grid snapping while moving '
                                      'nodes.')
        self.snap_action.setCheckable(True)
        self.snap_action.toggled.connect(toggle_grid_snap)
        snap_state = user_dir.user_prefs.get(user_dir.USER_PREF.GRID_SNAP,
                                             False)
        self.snap_action.setChecked(snap_state)
        # Red while on. Under the mouse it shows what a click turns it to.
        self.snap_action.setIcon(vector_icons.svg(
            'grid_snap', hover=vector_icons.SNAP_RED_HOVER,
            on=vector_icons.SNAP_RED, on_hover=vector_icons.GREY))

        # Align and distribute the selected nodes and points.
        def add(text, shortcut, icon, tip, call):
            action = NxtAction(text=text, parent=self)
            if shortcut:
                action.setShortcut(shortcut)
            action.setAutoRepeat(False)
            action.setIcon(icon)
            action.setWhatsThis(tip)
            action.triggered.connect(call)
            return action

        def view_call(name, arg):
            def call():
                view = self.main_window.view
                if view is not None:
                    getattr(view, name)(arg)
            return call
        self.align_left_action = add(
            'Align Left', 'Shift+A', layout_icons.align_icon(align.LEFT),
            'Line the selected nodes and points up on the left most one.',
            view_call('align', align.LEFT))
        self.align_hcenter_action = add(
            'Align Center', 'Alt+Shift+S',
            layout_icons.align_icon(align.HCENTER),
            'Line the selected nodes and points up on a line down the '
            'middle of them.', view_call('align', align.HCENTER))
        self.align_right_action = add(
            'Align Right', 'Shift+D', layout_icons.align_icon(align.RIGHT),
            'Line the selected nodes and points up on the right most one.',
            view_call('align', align.RIGHT))
        self.align_top_action = add(
            'Align Top', 'Shift+W', layout_icons.align_icon(align.TOP),
            'Line the selected nodes and points up on the top most one.',
            view_call('align', align.TOP))
        self.align_vcenter_action = add(
            'Align Middle', 'Alt+Shift+W',
            layout_icons.align_icon(align.VCENTER),
            'Line the selected nodes and points up on a line across the '
            'middle of them.', view_call('align', align.VCENTER))
        self.align_bottom_action = add(
            'Align Bottom', 'Shift+S', layout_icons.align_icon(align.BOTTOM),
            'Line the selected nodes and points up on the bottom most one.',
            view_call('align', align.BOTTOM))
        self.distribute_horizontal_action = add(
            'Distribute Horizontally', 'Alt+Shift+A',
            layout_icons.distribute_icon(align.HORIZONTAL),
            'Space the selected nodes and points out evenly from left to '
            'right, leaving the ends where they are.',
            view_call('distribute', align.HORIZONTAL))
        self.distribute_vertical_action = add(
            'Distribute Vertically', 'Alt+Shift+D',
            layout_icons.distribute_icon(align.VERTICAL),
            'Space the selected nodes and points out evenly from top to '
            'bottom, leaving the ends where they are.',
            view_call('distribute', align.VERTICAL))
        self.align_actions = [self.align_left_action,
                              self.align_hcenter_action,
                              self.align_right_action,
                              self.align_top_action,
                              self.align_vcenter_action,
                              self.align_bottom_action]
        self.distribute_actions = [self.distribute_horizontal_action,
                                   self.distribute_vertical_action]

        def layout_nodes():
            view = self.main_window.view
            if view is not None:
                view.layout_nodes()
        self.layout_action = add(
            'Layout Nodes', 'Shift+L', layout_icons.layout_icon(),
            'Arrange the selected top level nodes, or every one when none '
            'are selected, by the order they run in: each exec chain left '
            'to right, with its branches stacked below.', layout_nodes)
        self.layout_action.setToolTip('Layout Nodes')

        self.action_display_order = [self.snap_action] + \
            self.align_actions + self.distribute_actions + \
            [self.layout_action]

    def align_menu(self, parent=None):
        """The Align menu: every way to line up and space out the selected
        nodes and points, for the right click menus and the toolbar.

        :rtype: QtWidgets.QMenu
        """
        menu = QtWidgets.QMenu('Align', parent)
        menu.setIcon(layout_icons.align_icon(align.LEFT))
        menu.addActions(self.align_actions[:3])
        menu.addSeparator()
        menu.addActions(self.align_actions[3:])
        menu.addSeparator()
        menu.addActions(self.distribute_actions)
        return menu


class DisplayActions(NxtActionContainer):
    def __init__(self, main_window):
        super(DisplayActions, self).__init__(main_window)
        self.setObjectName('Display')
        # This action group is uses to toggle these actions inside of the
        # code editor so they don't trigger when you type Q,W,E

        def set_data_state(state, *args):
            self.main_window.model.data_state = state
        self.ag_data_state = QtWidgets.QActionGroup(self)
        # RAW
        self.raw_action = NxtAction(text='Raw View', parent=self)
        self.raw_action.setShortcut('Q')
        self.raw_action.setShortcutContext(QtCore.Qt.WindowShortcut)
        self.raw_action.setToolTip(
            'Raw View (Q): values as they are typed, tokens and all')
        self.raw_action.setWhatsThis('Displays raw editor values for this tab.')
        self.raw_action.setCheckable(True)
        self.ag_data_state.addAction(self.raw_action)
        self.raw_action.triggered.connect(partial(set_data_state,
                                                  DATA_STATE.RAW))
        self.raw_action.setIcon(vector_icons.svg(
            'raw_view', normal=vector_icons.GREY,
            hover=vector_icons.BLUE, on=vector_icons.BLUE,
            on_hover=vector_icons.GREY))
        # RESOLVE
        self.resolve_action = NxtAction(text='Resolved View',
                                        parent=self)
        self.resolve_action.setShortcut('W')
        self.resolve_action.setShortcutContext(QtCore.Qt.WindowShortcut)
        self.resolve_action.setToolTip(
            'Resolved View (W): values with their tokens resolved')
        self.resolve_action.setWhatsThis('Displays resolved values for this '
                                         'tab.')
        self.resolve_action.setCheckable(True)
        self.ag_data_state.addAction(self.resolve_action)
        self.resolve_action.triggered.connect(partial(set_data_state,
                                                    DATA_STATE.RESOLVED))
        self.resolve_action.setIcon(vector_icons.svg(
            'resolved_view', normal=vector_icons.GREY,
            hover=vector_icons.BLUE, on=vector_icons.BLUE,
            on_hover=vector_icons.GREY))
        # CACHED
        self.cached_action = NxtAction(text='Cached View',
                                       parent=self)
        self.cached_action.setShortcut('E')
        self.cached_action.setShortcutContext(QtCore.Qt.WindowShortcut)
        self.cached_action.setToolTip(
            'Cached View (E): values as the last build left them')
        self.cached_action.setWhatsThis('Displays cached values for this '
                                        'tab.')
        self.cached_action.setCheckable(True)
        self.ag_data_state.addAction(self.cached_action)
        self.cached_action.triggered.connect(partial(set_data_state,
                                                   DATA_STATE.CACHED))
        self.cached_action.setIcon(vector_icons.svg(
            'cached_view', normal=vector_icons.WHITE,
            hover=vector_icons.BLUE, on=vector_icons.BLUE,
            on_hover=vector_icons.WHITE))

        # META DATA MODE
        self.meta_data_mode_action = NxtAction(text='Meta Data Mode',
                                               parent=self)
        self.meta_data_mode_action.setShortcutContext(
            QtCore.Qt.WindowShortcut)
        self.meta_data_mode_action.setCheckable(True)
        self.meta_data_mode_action.setToolTip(
            'Move, collapse and expand nodes on the target layer')
        self.meta_data_mode_action.setWhatsThis(
            'While on, moving nodes and collapsing or expanding them is '
            'written to the target layer\'s meta data, rather than the top '
            'layer\'s, and the Layer Manager underlines the layers with '
            'meta data for the selected nodes. Remove Meta Data from Target '
            'Layer, on the node menu, takes it off. Each tab has its own.')

        def set_meta_data_mode(on):
            model = self.main_window.model
            if model is None:
                return
            layer = self.meta_data_mode_action.data()
            self.meta_data_mode_action.setData(None)
            if on and layer is not None and layer is not model.target_layer:
                # Chosen from a layer's menu: in Meta Data mode on that one.
                model.set_target_layer(model.get_layer_path(layer))
            model.meta_data_mode = on

        self.meta_data_mode_action.triggered.connect(set_meta_data_mode)
        # On, in the color of the outlines and pill it puts up.
        self.meta_data_mode_action.setIcon(vector_icons.svg(
            'meta_data', normal=vector_icons.GREY,
            hover=vector_icons.BLUE, on=theme.META_MODE,
            on_hover=theme.META_MODE))
        self.remove_meta_data_action = NxtAction(
            text='Remove Meta Data from Target Layer', parent=self)
        self.remove_meta_data_action.setWhatsThis(
            'Takes the selected nodes\' positions and collapse states off '
            'the target layer, so the graph shows the next strongest '
            'layer\'s.')

        def remove_meta_data():
            model = self.main_window.model
            if model is not None:
                model.remove_node_meta_data()

        self.remove_meta_data_action.triggered.connect(remove_meta_data)

        self.action_display_order = [self.raw_action, self.resolve_action,
                                     self.cached_action,
                                     self.meta_data_mode_action,
                                     self.remove_meta_data_action]


class StageViewActions(NxtActionContainer):
    def __init__(self, main_window):
        super(StageViewActions, self).__init__(main_window)
        self.setObjectName('Graph')
        # TOGGLE GRID

        def toggle_grid():
            state = self.grid_action.isChecked()
            self.main_window.view.toggle_grid(state)

        self.grid_action = BoolUserPrefAction('Toggle Grid',
                                              user_dir.USER_PREF.SHOW_GRID,
                                              default=True,
                                              parent=self)
        self.grid_action.setShortcut('Ctrl+;')
        self.grid_action.setToolTip('Show / Hide the Grid')
        self.grid_action.setWhatsThis('Shows or hides the grid for all tabs.')
        self.grid_action.triggered.connect(toggle_grid)
        self.grid_action.setIcon(vector_icons.svg(
            'grid', normal=vector_icons.GREY,
            hover=vector_icons.BLUE, on=vector_icons.BRIGHT_BLUE,
            on_hover=vector_icons.GREY))
        # TOGGLE MINI MAP

        def toggle_mini_map():
            state = self.mini_map_action.isChecked()
            self.main_window.view.toggle_mini_map(state)

        self.mini_map_action = BoolUserPrefAction(
            'Toggle Mini Map', user_dir.USER_PREF.SHOW_MINI_MAP,
            default=True, parent=self)
        self.mini_map_action.setShortcut('Ctrl+M')
        self.mini_map_action.setToolTip('Show / Hide the Mini Map')
        self.mini_map_action.setWhatsThis('Shows or hides the mini map in '
                                          'the bottom right of the graph '
                                          'for all tabs.')
        self.mini_map_action.triggered.connect(toggle_mini_map)
        # TOGGLE NODE ANIMATIONS

        def toggle_animations():
            state = self.animation_action.isChecked()
            self.main_window.view.set_animations(state)

        self.animation_action = BoolUserPrefAction(
            'Animate Nodes', user_dir.USER_PREF.ANIMATION,
            default=False, parent=self)
        self.animation_action.setToolTip('Animate nodes opening and closing')
        self.animation_action.setWhatsThis('When on, nodes slide and fade as '
                                           'they open and close. Every node '
                                           'is animated separately, so a '
                                           'parent with a lot of children '
                                           'takes noticeably longer to open.')
        self.animation_action.triggered.connect(toggle_animations)
        # TOGGLE CONNECTION LINES
        # Lines, and each kind of line but exec lines, which always show,
        # can be hidden, remembered for the tabs opened after this one and
        # the next session, the way the grid is.

        def lines_action(kind, text, tip):
            action = NxtAction(text=text, parent=self)
            action.setToolTip(tip)
            action.setWhatsThis(tip)
            action.setCheckable(True)
            action.setChecked(connection_graphics_item.lines_shown(kind))

            def toggle():
                state = action.isChecked()
                view = self.main_window.view
                if view:
                    view.show_lines(kind, state)
                else:
                    connection_graphics_item.show_lines(kind, state)
            action.triggered.connect(toggle)
            return action

        # Ctrl+L shows or hides every line but exec lines, leaving each
        # kind on or off as it was, so they come back as they were.
        self.lines_action = lines_action(
            None, 'Show Lines',
            'Show / Hide all lines but exec lines (Ctrl+L)')
        self.lines_action.setShortcut('Ctrl+L')
        self.implicit_action = self.lines_action
        self.property_lines_action = lines_action(
            connection_graphics_item.PROPERTY_LINES, 'Property Lines',
            'Show / Hide the lines from properties to the properties that '
            'use them')
        self.instance_lines_action = lines_action(
            connection_graphics_item.INSTANCE_LINES, 'Instance Lines',
            'Show / Hide the lines from nodes to their instances')
        self.code_lines_action = lines_action(
            connection_graphics_item.CODE_LINES, 'Code Lines',
            'Show / Hide the lines to nodes from the properties their code '
            'uses')
        self.lines_actions = [self.property_lines_action,
                              self.instance_lines_action,
                              self.code_lines_action]
        self.lines_icon = vector_icons.svg(
            'lines', normal=vector_icons.GREY,
            hover=vector_icons.BLUE, on=vector_icons.BRIGHT_BLUE,
            on_hover=vector_icons.GREY)

        # Straight or curved lines, saved with the graph.
        def toggle_curved():
            view = self.main_window.view
            if not view:
                return
            curved = self.curved_action.isChecked()
            view.model.set_connection_style(
                wires.CURVED if curved else wires.STRAIGHT)

        self.curved_action = NxtAction(text='Curved Connections',
                                       parent=self)
        self.curved_action.setWhatsThis('Draws this graph\'s connections as '
                                        'curves rather than straight '
                                        'lines. Saved with the graph.')
        self.curved_action.setCheckable(True)
        self.curved_action.triggered.connect(toggle_curved)
        # FRAME
        # Frame all
        self.frame_all_action = NxtAction(text='Frame All',
                                          parent=self)
        self.frame_all_action.setShortcut(QtGui.QKeySequence(QtCore.Qt.Key_A))
        self.frame_all_action.setToolTip('Frame all nodes')
        self.frame_all_action.setWhatsThis('Frames all nodes so they are '
                                           'visible.')

        def frame_all():
            self.main_window.view.frame_all()

        self.frame_all_action.triggered.connect(frame_all)
        self.frame_all_action.setShortcutContext(QtCore.Qt.WidgetWithChildrenShortcut)
        self.frame_all_action.setIcon(vector_icons.svg(
            'frame_all', normal=vector_icons.WHITE,
            hover=vector_icons.BLUE))

        # Frame selection
        self.frame_selection_action = NxtAction(text='Frame Selection',
                                                parent=self)
        self.frame_selection_action.setShortcut('F')
        self.frame_selection_action.setToolTip('Frame selected node')
        self.frame_selection_action.setWhatsThis('Frames the selected node.')

        def frame_selection():
            self.main_window.view.frame_selection()

        self.frame_selection_action.triggered.connect(frame_selection)
        self.frame_selection_action.setIcon(vector_icons.svg(
            'frame_selection', normal=vector_icons.WHITE,
            hover=vector_icons.BLUE))

        # Isolate: only the selected nodes and their hierarchy in sight.
        self.isolate_action = NxtAction(text='Isolate Selected',
                                        parent=self)
        self.isolate_action.setShortcut('I')
        self.isolate_action.setCheckable(True)
        self.isolate_action.setToolTip('Show only the selected nodes and '
                                       'their hierarchy, or everything again')
        self.isolate_action.setWhatsThis(
            'Shows only the selected nodes in this graph, with the nodes '
            'under them and the parents they are in, and hides the rest '
            'until it is chosen again. Only what the graph shows changes: '
            'nothing is hidden on a layer, run differently or saved.')

        def isolate():
            view = self.main_window.view
            if view is not None:
                view.isolate_selected()
                self.isolate_action.setChecked(view.isolating)

        self.isolate_action.triggered.connect(isolate)

        # Frame all when a graph is opened. The view reads the preference
        # when it first shows a graph, so there is nothing to call here.
        self.frame_on_open_action = BoolUserPrefAction(
            'Frame All on Open', user_dir.USER_PREF.FRAME_ON_OPEN,
            default=True, parent=self)
        self.frame_on_open_action.setToolTip('Frame all nodes when a graph '
                                             'is opened')
        self.frame_on_open_action.setWhatsThis(
            'When on, a graph is framed to show all of its nodes when it is '
            'first shown, zoomed out as far as it takes but never in past '
            '100%. When off, it is shown at the origin.')

        # Camera bookmarks, see nxt_editor.bookmarks
        def add_bookmark():
            view = self.main_window.view
            if view is not None:
                view.add_bookmark_named()
        self.add_bookmark_action = NxtAction(text='Add Bookmark...',
                                             parent=self)
        self.add_bookmark_action.setShortcut('Ctrl+B')
        self.add_bookmark_action.setAutoRepeat(False)
        self.add_bookmark_action.setToolTip('Bookmark this view of the graph')
        self.add_bookmark_action.setWhatsThis(
            'Save the part of the graph in view under a name, to go back to '
            'from the Bookmarks menu. Saved with the graph.')
        self.add_bookmark_action.setShortcutContext(
            QtCore.Qt.WidgetWithChildrenShortcut)
        self.add_bookmark_action.triggered.connect(add_bookmark)
        self.go_to_bookmark_actions = []
        for number in range(1, bookmarks.SHORTCUT_COUNT + 1):
            action = NxtAction(text='Go to Bookmark {}'.format(number),
                               parent=self)
            action.setShortcut('Ctrl+{}'.format(number))
            action.setAutoRepeat(False)
            action.setToolTip('Go to Bookmark {}'.format(number))
            action.setWhatsThis('Show the part of the graph saved as the '
                                "graph's bookmark number {}.".format(number))
            action.setShortcutContext(QtCore.Qt.WidgetWithChildrenShortcut)
            action.triggered.connect(partial(self.go_to_bookmark,
                                             number - 1))
            self.go_to_bookmark_actions.append(action)
        self.bookmarks_icon = layout_icons.bookmark_icon()

        # Attr display actions
        self.hide_attrs_action = NxtAction(text='Display No Attrs',
                                           parent=self)
        self.hide_attrs_action.setIconText('0')
        self.hide_attrs_action.setShortcut('0')
        self.hide_attrs_action.setAutoRepeat(False)
        self.hide_attrs_action.setWhatsThis('Display no attributes')

        def set_attr_disp(state):
            self.main_window.model.set_attr_display_state(state=state)

        self.hide_attrs_action.triggered.connect(partial(set_attr_disp, 0))
        # Display Local Attrs
        self.disp_local_attrs_action = NxtAction(text='Display Local Attrs',
                                                 parent=self)
        self.disp_local_attrs_action.setIconText('1')
        self.disp_local_attrs_action.setShortcut('1')
        self.disp_local_attrs_action.setAutoRepeat(False)
        self.disp_local_attrs_action.setWhatsThis('Display local '
                                                  'attributes only')
        self.disp_local_attrs_action.triggered.connect(
            partial(set_attr_disp, 1))
        # Display Local and Inst Attrs
        self.disp_inst_attrs_action = NxtAction(text='Display '
                                                     'Local+Inst Attrs',
                                                parent=self)
        self.disp_inst_attrs_action.setIconText('2')
        self.disp_inst_attrs_action.setShortcut('2')
        self.disp_inst_attrs_action.setAutoRepeat(False)
        self.disp_inst_attrs_action.setWhatsThis('Display local and instanced'
                                                 ' attributes')
        self.disp_inst_attrs_action.triggered.connect(partial(set_attr_disp, 2))
        # Display all attrs
        self.disp_all_attrs_action = NxtAction(text='Display All Attrs',
                                               parent=self)
        self.disp_all_attrs_action.setIconText('3')
        self.disp_all_attrs_action.setShortcut('3')
        self.disp_all_attrs_action.setAutoRepeat(False)
        self.disp_all_attrs_action.setWhatsThis('Display local, '
                                                'instanced, and inherited '
                                                'attributes')
        self.disp_all_attrs_action.triggered.connect(partial(set_attr_disp, 3))

        # GENERAL ACTIONS

        def pick_walk(direction):
            self.main_window.model.pick_walk(direction)

        def nudge(direction):
            self.main_window.model.nudge(direction)
        # Pick walk up
        self.pick_walk_up_action = NxtAction(text='Pick walk up', parent=self)
        self.pick_walk_up_action.setShortcut('Up')
        self.pick_walk_up_action.triggered.connect(partial(pick_walk,
                                                           DIRECTIONS.UP))
        # Pick walk down
        self.pick_walk_down_action = NxtAction(text='Pick walk down',
                                               parent=self)
        self.pick_walk_down_action.setShortcut('Down')
        self.pick_walk_down_action.triggered.connect(partial(pick_walk,
                                                             DIRECTIONS.DOWN))
        # Pick walk left
        self.pick_walk_left_action = NxtAction(text='Pick walk left',
                                               parent=self)
        self.pick_walk_left_action.setShortcut('Left')
        self.pick_walk_left_action.triggered.connect(partial(pick_walk,
                                                             DIRECTIONS.LEFT))
        # Pick walk right
        self.pick_walk_right_action = NxtAction(text='Pick walk right',
                                                parent=self)
        self.pick_walk_right_action.setShortcut('Right')
        self.pick_walk_right_action.triggered.connect(partial(pick_walk,
                                                              DIRECTIONS.RIGHT))

        # Nudge up
        self.nudge_up_action = NxtAction(text='Nudge up', parent=self)
        self.nudge_up_action.setShortcut('Shift+Up')
        self.nudge_up_action.triggered.connect(partial(nudge,
                                                       DIRECTIONS.UP))

        # Nudge down
        self.nudge_down_action = NxtAction(text='Nudge down',
                                           parent=self)
        self.nudge_down_action.setShortcut('Shift+Down')
        self.nudge_down_action.triggered.connect(partial(nudge,
                                                         DIRECTIONS.DOWN))
        # Nudge left
        self.nudge_left_action = NxtAction(text='Nudge left',
                                           parent=self)
        self.nudge_left_action.setShortcut('Shift+Left')
        self.nudge_left_action.triggered.connect(partial(nudge,
                                                         DIRECTIONS.LEFT))
        # Nudge right
        self.nudge_right_action = NxtAction(text='Nudge right',
                                            parent=self)
        self.nudge_right_action.setShortcut('Shift+Right')
        self.nudge_right_action.triggered.connect(partial(nudge,
                                                          DIRECTIONS.RIGHT))

        # Toggle node tooltips
        def toggle_tooltip():
            pref_key = user_dir.USER_PREF.NODE_TOOLTIPS
            tooltip_state = self.tooltip_action.isChecked()
            user_dir.user_prefs[pref_key] = tooltip_state
        self.tooltip_action = NxtAction(text='Display Node Tooltips',
                                        parent=self)
        self.tooltip_action.setCheckable(True)
        self.tooltip_action.toggled.connect(toggle_tooltip)
        tt_state = user_dir.user_prefs.get(user_dir.USER_PREF.NODE_TOOLTIPS,
                                           True)
        self.tooltip_action.setChecked(tt_state)
        def toggle_neutral_property_text(state):
            from nxt_editor.dockwidgets import property_editor
            property_editor.set_neutral_text(state)
            editor = getattr(self.main_window, 'property_editor', None)
            if editor is not None:
                property_editor.refresh_neutral_text(editor)
        self.neutral_property_text_action = NxtAction(
            text='Neutral Property Text', parent=self)
        self.neutral_property_text_action.setWhatsThis(
            'Show the Property Editor\'s attributes in neutral text, bright '
            'where the node sets the value and softer where it inherits '
            'it, with the color of the layer each comes from in the row '
            'header. Off, rows are in their layer\'s color, brighter '
            'and bold where the node sets the value.')
        self.neutral_property_text_action.setCheckable(True)
        self.neutral_property_text_action.setChecked(bool(
            user_dir.user_prefs.get(
                user_dir.USER_PREF.NEUTRAL_PROPERTY_TEXT, False)))
        self.neutral_property_text_action.toggled.connect(
            toggle_neutral_property_text)

        def toggle_values_by_type(state):
            from nxt_editor.dockwidgets import attr_editors, property_editor
            attr_editors.set_by_type(state)
            editor = getattr(self.main_window, 'property_editor', None)
            if editor is not None:
                property_editor.refresh_neutral_text(editor)
        self.values_by_type_action = NxtAction(
            text='Edit Values by Type', parent=self)
        self.values_by_type_action.setWhatsThis(
            "Edit the Property Editor's values by their type: True and "
            'False with a check box, numbers with arrows to step them, '
            'and lists in a list of their items. Off, every value is '
            'typed as text.')
        self.values_by_type_action.setCheckable(True)
        self.values_by_type_action.setChecked(bool(
            user_dir.user_prefs.get(
                user_dir.USER_PREF.EDIT_VALUES_BY_TYPE, True)))
        self.values_by_type_action.toggled.connect(toggle_values_by_type)

        def toggle_stacked_layer_chips(state):
            from nxt_editor.dockwidgets import property_editor
            property_editor.set_stacked_chips(state)
            editor = getattr(self.main_window, 'property_editor', None)
            if editor is not None:
                property_editor.refresh_neutral_text(editor)
        self.stacked_layer_chips_action = NxtAction(
            text='Stacked Layer Chips', parent=self)
        self.stacked_layer_chips_action.setWhatsThis(
            "Show a chip at each of the Property Editor's attributes with "
            'a band of color for every layer that sets or overrides it, '
            'the layer its value comes from at the top. Hover it for the '
            'layers and their values. Off, the chip and the text are as '
            'Neutral Property Text has them.')
        self.stacked_layer_chips_action.setCheckable(True)
        self.stacked_layer_chips_action.setChecked(bool(
            user_dir.user_prefs.get(
                user_dir.USER_PREF.STACKED_LAYER_CHIPS, False)))
        self.stacked_layer_chips_action.toggled.connect(
            toggle_stacked_layer_chips)
        self.action_display_order = [self.tooltip_action,
                                     self.neutral_property_text_action,
                                     self.stacked_layer_chips_action,
                                     self.values_by_type_action,
                                     self.frame_all_action,
                                     self.frame_selection_action,
                                     self.isolate_action,
                                     self.frame_on_open_action,
                                     self.add_bookmark_action] + \
            self.go_to_bookmark_actions + [
                                     self.hide_attrs_action,
                                     self.disp_local_attrs_action,
                                     self.disp_inst_attrs_action,
                                     self.disp_all_attrs_action,
                                     self.grid_action, self.mini_map_action,
                                     self.animation_action,
                                     self.lines_action,
                                     self.property_lines_action,
                                     self.instance_lines_action,
                                     self.code_lines_action,
                                     self.curved_action,
                                     self.pick_walk_up_action,
                                     self.pick_walk_down_action,
                                     self.pick_walk_left_action,
                                     self.pick_walk_right_action,
                                     self.nudge_up_action,
                                     self.nudge_down_action,
                                     self.nudge_up_action]


    def go_to_bookmark(self, index):
        view = self.main_window.view
        if view is not None:
            view.go_to_bookmark(index)

    def bookmarks_menu(self, parent=None):
        """The Bookmarks menu: add one, go to one, or rename or delete
        one. Filled in each time it opens, from the graph shown then.

        :rtype: QtWidgets.QMenu
        """
        menu = QtWidgets.QMenu('Bookmarks', parent)
        menu.setIcon(self.bookmarks_icon)
        menu.aboutToShow.connect(partial(self.fill_bookmarks_menu, menu))
        # Something to open before it is first filled. The window has no
        # graph to ask yet while its menus are being made.
        menu.addAction(self.add_bookmark_action)
        return menu

    def fill_bookmarks_menu(self, menu):
        menu.clear()
        menu.addAction(self.add_bookmark_action)
        view = self.main_window.view
        model = view.model if view is not None else None
        records = model.get_bookmarks() if model is not None else []
        self.add_bookmark_action.setEnabled(model is not None)
        menu.addSeparator()
        if not records:
            empty = menu.addAction('No bookmarks yet')
            empty.setEnabled(False)
            return
        for index, record in enumerate(records):
            text = record[bookmarks.NAME]
            if index < len(self.go_to_bookmark_actions):
                # Shown in the shortcut column, without taking the key.
                shortcut = self.go_to_bookmark_actions[index].shortcut()
                text += '\t' + shortcut.toString(
                    QtGui.QKeySequence.NativeText)
            go = menu.addAction(text)
            go.triggered.connect(partial(self.go_to_bookmark, index))
        menu.addSeparator()
        # Made with the menu as their parent, so they live as long as it.
        rename_menu = QtWidgets.QMenu('Rename Bookmark', menu)
        delete_menu = QtWidgets.QMenu('Delete Bookmark', menu)
        menu.addMenu(rename_menu)
        menu.addMenu(delete_menu)
        for index, record in enumerate(records):
            rename = rename_menu.addAction(record[bookmarks.NAME])
            rename.triggered.connect(partial(view.rename_bookmark_named,
                                             index))
            delete = delete_menu.addAction(record[bookmarks.NAME])
            delete.triggered.connect(partial(model.remove_bookmark, index))

    def lines_menu(self, parent=None):
        """The Lines menu: which kinds of line the graph shows.

        :rtype: QtWidgets.QMenu
        """
        menu = QtWidgets.QMenu('Lines', parent)
        menu.setIcon(self.lines_icon)
        menu.addAction(self.lines_action)
        menu.addSeparator()
        menu.addActions(self.lines_actions)
        return menu

class ExecuteActions(NxtActionContainer):
    def __init__(self, main_window):
        super(ExecuteActions, self).__init__(main_window)
        self.setObjectName('Graph Execution')
        # Execute graph
        self.execute_graph_action = NxtAction(text='Execute Graph',
                                              parent=self)
        self.execute_graph_action.setAutoRepeat(False)
        self.execute_graph_action.setIcon(exec_icons.execute_graph())

        def exec_stage():
            if not self.main_window.model:
                logger.error("No stage to execute")
                return
            self.main_window.model.execute_stage()
        self.execute_graph_action.triggered.connect(exec_stage)
        # Execute selection
        self.execute_selected_action = NxtAction(text='Execute '
                                                      'Selected', parent=self)

        self.execute_selected_action.setAutoRepeat(False)
        self.execute_selected_action.setShortcut('Enter')
        self.execute_selected_action.setIconText('Exec Sel')
        self.execute_selected_action.setIcon(exec_icons.execute_selected())
        self.execute_selected_action.setToolTip(
            'Execute Selected (Enter): run only the selected nodes.')
        self.execute_selected_action.setWhatsThis(
            'Run only the selected nodes.')

        def exec_selected():
            if not self.main_window.model:
                logger.error("No stage to execute")
                return
            self.main_window.model.execute_selected()
        self.execute_selected_action.triggered.connect(exec_selected)
        # Execute from selected
        self.execute_from_action = NxtAction(text='Execute '
                                                  'From Selected', parent=self)
        self.execute_from_action.setToolTip(
            'Execute From Selected: run the selected node, then on down its '
            'exec chain.')
        self.execute_from_action.setWhatsThis('Execute from the currently '
                                              'selected node and continue '
                                              'down the exec chain.')
        self.execute_from_action.setAutoRepeat(False)
        self.execute_from_action.setIconText('Exec From Sel')
        self.execute_from_action.setIcon(exec_icons.execute_from())

        def exec_from_sel():
            if not self.main_window.model:
                logger.error("No stage to execute")
                return
            self.main_window.model.execute_from_selected()
        self.execute_from_action.triggered.connect(exec_from_sel)
        # Execute Hierarchy
        self.execute_hierarchy_action = NxtAction(text='Execute '
                                                       'Hierarchy',
                                                  parent=self)
        self.execute_hierarchy_action.setAutoRepeat(False)
        self.execute_hierarchy_action.setIconText('Exec Hierarchy')
        self.execute_hierarchy_action.setIcon(exec_icons.execute_hierarchy())
        self.execute_hierarchy_action.setToolTip(
            'Execute Hierarchy: run the selected node and every node under '
            'it.')
        self.execute_hierarchy_action.setWhatsThis(
            'Run the selected node and every node under it.')

        def exec_hierarchy():
            if not self.main_window.model:
                logger.error("No stage to execute")
                return
            self.main_window.model.execute_hierarchy()
        self.execute_hierarchy_action.triggered.connect(exec_hierarchy)

        # add start point
        self.add_start_action = NxtAction(text='Add Start Point',
                                          parent=self)
        self.add_start_action.setAutoRepeat(False)
        self.add_start_action.setIcon(
            vector_icons.svg('add_startpoint', hover=vector_icons.BLUE))

        def add_start():
            self.main_window.model.set_startpoints(state=True)
        self.add_start_action.triggered.connect(add_start)

        # remove start point
        self.remove_start_action = NxtAction(text='Remove Start Point',
                                             parent=self)
        self.remove_start_action.setAutoRepeat(False)
        self.remove_start_action.setIcon(
            vector_icons.svg('remove_startpoint', hover=vector_icons.BLUE))

        def rm_start():
            self.main_window.model.set_startpoints(state=False)
        self.remove_start_action.triggered.connect(rm_start)
        # Find start point(s)
        self.find_start_action = NxtAction(text='Find Startpoint',
                                           parent=self)
        self.find_start_action.setAutoRepeat(False)
        self.find_start_action.setToolTip('Find Startpoint(s)')
        self.find_start_action.setWhatsThis('Cycles the node focus through all '
                                            'start points.')
        self.find_start_action.setIcon(
            vector_icons.svg('find_startpoint', hover=vector_icons.BLUE))
        self.find_start_action.triggered.connect(self.main_window.find_startpoint)
        # add breakpoint
        self.add_break_action = NxtAction(text='Add Breakpoint',
                                          parent=self)
        self.add_break_action.setWhatsThis('Adds the breakpoint on the '
                                           'selected node(s).')
        self.add_break_action.setAutoRepeat(False)

        # revert start point
        self.revert_start_action = NxtAction(text='Revert Start Point',
                                             parent=self)
        self.revert_start_action.setAutoRepeat(False)

        def rvt_start():
            self.main_window.model.set_startpoints(state=None)
        self.revert_start_action.triggered.connect(rvt_start)

        def add_breaks():
            self.main_window.model.set_breakpoints(value=True)
        self.add_break_action.triggered.connect(add_breaks)
        self.add_break_action.setIcon(
            vector_icons.svg('add_breakpoint', hover=vector_icons.BLUE))
        # remove breakpoints
        self.remove_break_action = NxtAction(text='Remove Breakpoint',
                                             parent=self)
        self.remove_break_action.setWhatsThis('Removes the breakpoint on the '
                                              'selected node(s).')

        def rm_breaks():
            self.main_window.model.set_breakpoints(value=False)
        self.remove_break_action.triggered.connect(rm_breaks)
        self.remove_break_action.setAutoRepeat(False)
        self.remove_break_action.setIcon(
            vector_icons.svg('remove_breakpoint', hover=vector_icons.BLUE))
        # clear breakpoints
        self.clear_breaks_action = NxtAction(text='Clear All Breakpoints',
                                             parent=self)
        self.clear_breaks_action.setAutoRepeat(False)

        def clear_breaks():
            self.main_window.model.clear_breakpoints()
        self.clear_breaks_action.triggered.connect(clear_breaks)
        self.clear_breaks_action.setIcon(
            vector_icons.svg('clear_breakpoints', hover=vector_icons.BLUE))
        self.clear_breaks_action.setWhatsThis(
            'Take every breakpoint off, those on nodes and those on lines of '
            'their code.')
        # clear skip points
        self.clear_skips_action = NxtAction(text='Clear All Skip Points',
                                            parent=self)
        self.clear_skips_action.setWhatsThis(
            'Take every skip point off, those on nodes and those on lines of '
            'their code.')
        self.clear_skips_action.setAutoRepeat(False)
        self.clear_skips_action.triggered.connect(
            lambda: self.main_window.model.clear_skippoints())
        # Everything that stops or skips the selected nodes: their own
        # break and skip points and those on lines of their code.
        self.clear_points_action = NxtAction(
            text='Clear Break and Skip Points', parent=self)
        self.clear_points_action.setWhatsThis(
            'Take the breakpoints and skip points off the selected node(s), '
            'and off the lines of their code.')
        self.clear_points_action.setAutoRepeat(False)

        def clear_points():
            model = self.main_window.model
            paths = model.get_selected_nodes()
            if not paths:
                logger.info('Select the nodes to clear break and skip points '
                            'from.')
                return
            model.clear_points(paths)
        self.clear_points_action.triggered.connect(clear_points)
        # Ignore breakpoints, without taking them off. Read as a run goes,
        # so it can be flipped while a build is paused at one.
        self.ignore_breaks_action = BoolUserPrefAction(
            'Ignore Breakpoints', user_dir.USER_PREF.IGNORE_BREAKS,
            parent=self)
        self.ignore_breaks_action.setAutoRepeat(False)
        self.ignore_breaks_action.setShortcutContext(QtCore.Qt.WindowShortcut)
        self.ignore_breaks_action.setToolTip('Ignore Breakpoints')
        self.ignore_breaks_action.setWhatsThis(
            'Runs go straight through every breakpoint while this is on. The '
            'breakpoints are kept.')
        self.ignore_breaks_action.setIcon(exec_icons.ignore_breakpoints())
        self.ignore_breaks_action.toggled.connect(
            self.main_window.on_ignore_breaks_toggled)

        # Toggle start point

        def toggle_startpoints():
            self.main_window.model.set_startpoints(toggle=True)
        self.toggle_start_action = NxtAction(text='Toggle Start Point',
                                             parent=self)
        self.toggle_start_action.setWhatsThis('Toggles a startpoint on the '
                                              'selected node.')
        self.toggle_start_action.setShortcut('S')
        self.toggle_start_action.setAutoRepeat(False)
        self.toggle_start_action.triggered.connect(toggle_startpoints)
        # Toggle breakpoint

        def toggle_breakpoints():
            self.main_window.model.set_breakpoints()
        self.toggle_break_action = NxtAction(text='Toggle Breakpoint',
                                             parent=self)
        self.toggle_break_action.setWhatsThis('Toggles a breakpoint on the '
                                              'selected node(s).')
        self.toggle_break_action.setAutoRepeat(False)
        self.toggle_break_action.setShortcut('B')

        self.toggle_break_action.triggered.connect(toggle_breakpoints)

        self.run_build_action = NxtAction('Run Build', parent=self)
        self.run_build_action.setWhatsThis('Runs build specified by the '
                                           'current value of build view.')

        self.toggle_skip_action = NxtAction(text='Toggle Skippoint',
                                            parent=self)
        self.toggle_skip_action.setWhatsThis('Toggle skippoint on the selected'
                                             'node(s)')
        self.toggle_skip_action.setAutoRepeat(False)
        self.toggle_skip_action.setShortcut('X')

        def toggle_skip():
            node_paths = self.toggle_skip_action.data()
            self.toggle_skip_action.setData(None)
            if not node_paths:
                node_paths = self.main_window.model.get_selected_nodes()
            if not node_paths:
                logger.info("No nodes to toggle skip on.")
                return
            layer = self.main_window.model.top_layer.real_path
            self.main_window.model.toggle_skippoints(node_paths, layer)
        self.toggle_skip_action.triggered.connect(toggle_skip)

        self.set_descendent_skips = NxtAction('Toggle Skip with Descendants',
                                              parent=self)
        self.set_descendent_skips.setWhatsThis('Toggles skip of the selected '
                                               'node(s), applying the '
                                               'skip state to all descendents')
        self.set_descendent_skips.setAutoRepeat(False)
        self.set_descendent_skips.setShortcut('Shift+X')

        def toggle_descendant_skips():
            node_paths = self.set_descendent_skips.data()
            self.set_descendent_skips.setData(None)
            if not node_paths:
                node_paths = self.main_window.model.get_selected_nodes()
            if not node_paths:
                logger.info("No nodes to toggle skip on.")
                return
            self.main_window.model.toggle_descendant_skips(node_paths)
        self.set_descendent_skips.triggered.connect(toggle_descendant_skips)

        def stop():
            self.main_window.model.stop_build()
        self.stop_exec_action = NxtAction(text='Stop Execution', parent=self)
        self.stop_exec_action.setShortcutContext(QtCore.Qt.WidgetShortcut)
        self.stop_exec_action.setShortcut('Esc')
        self.stop_exec_action.setAutoRepeat(True)
        self.stop_exec_action.setEnabled(False)
        self.stop_exec_action.triggered.connect(stop)
        self.stop_exec_action.setIcon(exec_icons.stop())

        def pause():
            self.main_window.model.pause_build()

        self.pause_exec_action = NxtAction(text='Pause Execution', parent=self)
        self.pause_exec_action.setShortcutContext(QtCore.Qt.WidgetShortcut)
        self.pause_exec_action.setAutoRepeat(True)
        self.pause_exec_action.triggered.connect(pause)

        self.pause_resume_exec_action = NxtAction(text='Pause/Resume Execution',
                                                  parent=self)
        self.pause_resume_exec_action.setShortcutContext(QtCore.Qt.WidgetShortcut)
        self.pause_resume_exec_action.setAutoRepeat(True)
        self.pause_resume_exec_action.setCheckable(True)
        self.pause_resume_exec_action.setChecked(False)
        # Play while paused and pause while running, and under the mouse what
        # a click turns it to, in white.
        def pause_or_play(painter, mode, state):
            hover = mode == QtGui.QIcon.Active
            if (state == QtGui.QIcon.On) != hover:
                vector_icons.paint_svg(painter, 'pause', vector_icons.WHITE
                                       if hover else vector_icons.GREY)
            else:
                vector_icons.paint_svg(painter, 'play', vector_icons.GREY)
        self.pause_resume_exec_action.setIcon(vector_icons.drawn(pause_or_play))

        def step():
            self.main_window.model.step_build()
        self.step_build_action = NxtAction(text='Step Build', parent=self)
        self.step_build_action.setShortcutContext(QtCore.Qt.WidgetShortcut)
        self.step_build_action.setAutoRepeat(False)
        self.step_build_action.triggered.connect(step)
        self.step_build_action.setIcon(vector_icons.svg(
            'step_forward', hover=vector_icons.BLUE))
        self.step_build_action.setWhatsThis(
            'Run the next node. Stopped at a line of code, run that line '
            'and stop at the next.')
        # Through code stopped at a line, see nxt.debugger.
        self.step_into_action = NxtAction(text='Step Into', parent=self)
        self.step_into_action.setWhatsThis(
            'Stopped at a line of code, step into the function it calls. '
            'Waiting before a node, stop at its first line.')
        self.step_into_action.setAutoRepeat(False)
        self.step_into_action.triggered.connect(
            lambda: self.main_window.model.step_into())
        self.step_into_action.setIcon(vector_icons.svg(
            'step_into', hover=vector_icons.BLUE))
        self.step_out_action = NxtAction(text='Step Out', parent=self)
        self.step_out_action.setWhatsThis(
            'Stopped at a line of code, run the rest of the function, or '
            'node, it is in and stop at the next line after.')
        self.step_out_action.setAutoRepeat(False)
        self.step_out_action.triggered.connect(
            lambda: self.main_window.model.step_out())
        self.step_out_action.setIcon(vector_icons.svg(
            'step_out', hover=vector_icons.BLUE))

        def clear_cache():
            self.main_window.model.clear_cache()

        self.clear_cache_action = NxtAction('Clear Cache', parent=self)
        self.clear_cache_action.setWhatsThis('Clears the Python interpreter '
                                             'and cached data.')
        self.clear_cache_action.setToolTip('Clear Cache Now')
        self.clear_cache_action.triggered.connect(clear_cache)
        self.clear_cache_action.setShortcutContext(QtCore.Qt.WindowShortcut)
        # Build states: what a build has done, saved to carry on from.
        self.save_build_state_action = NxtAction('Save Build State...',
                                                 parent=self)
        self.save_build_state_action.setToolTip(
            'Save what the build has done so far to a file')
        self.save_build_state_action.setWhatsThis(
            'Saves what the build has done so far: the values its code set '
            'on nodes and STAGE, its global variables and the cached '
            'values. Load it later to carry on from there, even after '
            'closing nxt. What the build did in the host, a Maya scene '
            'for instance, is not in it: save the scene as well.')
        self.save_build_state_action.triggered.connect(
            lambda: self.main_window.save_build_state())
        self.load_build_state_action = NxtAction('Load Build State...',
                                                 parent=self)
        self.load_build_state_action.setToolTip(
            'Load a saved build state, to carry on from it')
        self.load_build_state_action.setWhatsThis(
            'Loads a build state saved with Save Build State. The next '
            'build, from whichever start point or node you choose, carries '
            'on from it, with the graph as it is now.')
        self.load_build_state_action.triggered.connect(
            lambda: self.main_window.load_build_state())
        # Toggle workflow tools recomping
        self.wt_recomp_action = NxtAction(text='Workflow Tools Always Recomp',
                                          parent=self)
        self.wt_recomp_action.setCheckable(True)
        recomp_pref_key = user_dir.USER_PREF.RECOMP_PREF
        recomp_pref_state = user_dir.user_prefs.get(recomp_pref_key, True)
        self.wt_recomp_action.setChecked(recomp_pref_state)

        def toggle_wt_recomp():
            pref_key = user_dir.USER_PREF.RECOMP_PREF
            recomp_checked = self.wt_recomp_action.isChecked()
            user_dir.user_prefs[pref_key] = recomp_checked
        self.wt_recomp_action.toggled.connect(toggle_wt_recomp)
        # Build a list of graphs, each in a new scene of the host
        self.batch_build_action = NxtAction(text='Batch Build...',
                                            parent=self)
        self.batch_build_action.setWhatsThis(
            'Build a list of graphs one after another in this session, '
            'each in a new scene of the host, and save every scene to one '
            'folder.')
        self.batch_build_action.setToolTip(
            'Batch Build: build several graphs, each in a new scene')
        self.batch_build_action.triggered.connect(
            lambda _=False: self.main_window.open_batch_builder())
        self.batch_build_action.setShortcutContext(QtCore.Qt.WindowShortcut)
        self.available_without_model.append(self.batch_build_action)
        # RPC
        self.startup_rpc_action = NxtAction('Startup RPC server', parent=self)
        self.startup_rpc_action.setWhatsThis('Starts RPC (if none is running)')
        self.startup_rpc_action.setToolTip('Startup RPC Server')
        startup_rpc_server = self.main_window.startup_rpc_server
        self.startup_rpc_action.triggered.connect(startup_rpc_server)
        self.startup_rpc_action.setShortcutContext(QtCore.Qt.WindowShortcut)

        self.shutdown_rpc_action = NxtAction('Kill RPC server', parent=self)
        self.shutdown_rpc_action.setWhatsThis('Kills the active rpc server if '
                                              'there is one attached to the '
                                              'main application.')
        self.shutdown_rpc_action.setToolTip('Kill RPC Server')
        shutdown_rpc_server = self.main_window.shutdown_rpc_server
        self.shutdown_rpc_action.triggered.connect(shutdown_rpc_server)
        self.shutdown_rpc_action.setShortcutContext(QtCore.Qt.WindowShortcut)
        self.shutdown_rpc_action.setShortcut('Alt+K')

        def exec_over_cmd_port():
            # TODO: Enabled cmd port entry point once multi-context works
            logger.info('This is a placeholder!')
            # state = self.enable_cmd_port_action.isChecked()
            # self.main_window.model.use_cmd_port = state
            # if state and not self.main_window.model.use_cmd_port:
            #     # Failed to open port
            #     self.enable_cmd_port_action.blockSignals(True)
            #     self.enable_cmd_port_action.setChecked(False)
            #     self.enable_cmd_port_action.blockSignals(False)

        self.enable_cmd_port_action = NxtAction('Connect Command Port',
                                                parent=self)
        self.enable_cmd_port_action.setCheckable(True)
        self.enable_cmd_port_action.setChecked(False)
        self.enable_cmd_port_action.setEnabled(False)
        self.enable_cmd_port_action.toggled.connect(exec_over_cmd_port)

        self.action_display_order = [self.run_build_action,
                                     self.execute_graph_action,
                                     self.execute_selected_action,
                                     self.execute_from_action,
                                     self.execute_hierarchy_action,
                                     self.add_start_action,
                                     self.remove_start_action,
                                     self.revert_start_action,
                                     self.find_start_action,
                                     self.add_break_action,
                                     self.remove_break_action,
                                     self.clear_breaks_action,
                                     self.ignore_breaks_action,
                                     self.wt_recomp_action,
                                     self.clear_cache_action,
                                     self.save_build_state_action,
                                     self.load_build_state_action,
                                     self.enable_cmd_port_action,
                                     self.startup_rpc_action,
                                     self.shutdown_rpc_action]


class CodeEditorActions(NxtActionContainer):
    def __init__(self, main_window):
        super(CodeEditorActions, self).__init__(main_window)
        self.setObjectName('Code Editor')
        self.indent_line = NxtAction('Indent Line', parent=self)
        self.indent_line.setWhatsThis('Indent selected line(s).')
        self.indent_line.setShortcut('Tab')
        self.unindent_line = NxtAction('Un-Indent Line', parent=self)
        self.unindent_line.setWhatsThis('Un-indent selected line(s).')
        self.unindent_line.setShortcut('Shift+Tab')
        self.new_line = NxtAction('New Line', parent=self)
        self.new_line.setWhatsThis('Insert a new line.')
        self.new_line.setShortcut('Return')
        self.comment_line = NxtAction('Comment Line', parent=self)
        self.comment_line.setWhatsThis('Comment the selected line(s).')
        self.comment_line.setShortcut('Ctrl+/')
        self.font_bigger = NxtAction('Increase Font Size', parent=self)
        self.font_bigger.setWhatsThis('Increase the code editor font size.')
        self.font_bigger.setShortcut('Ctrl+=')
        self.font_smaller = NxtAction('Decrease Font Size', parent=self)
        self.font_smaller.setWhatsThis('Decrease the code editor font size.')
        self.font_smaller.setShortcut('Ctrl+-')
        self.font_size_revert = NxtAction('Revert Font Size', parent=self)
        self.font_size_revert.setWhatsThis('Revert the code editor font size '
                                           'to default.')
        self.font_size_revert.setShortcut('Ctrl+0')
        # find and replace, inside the code being edited. The graph wide
        # find and replace dock also answers to Ctrl+F, but these are widget
        # shortcuts, so they win while the code editor has focus.
        self.find_action = NxtAction('Find In Code', parent=self)
        self.find_action.setWhatsThis('Search the code in this editor.')
        self.find_action.setAutoRepeat(False)
        self.find_action.setShortcut('Ctrl+F')
        self.replace_action = NxtAction('Replace In Code', parent=self)
        self.replace_action.setWhatsThis('Search and replace in the code in '
                                         'this editor.')
        self.replace_action.setAutoRepeat(False)
        # Ctrl+H, and Ctrl+R for anyone coming from PyCharm.
        self.replace_action.setShortcuts(['Ctrl+H', 'Ctrl+R'])
        self.find_next_action = NxtAction('Find Next', parent=self)
        self.find_next_action.setWhatsThis('Jump to the next match.')
        self.find_next_action.setShortcut('F3')
        self.find_prev_action = NxtAction('Find Previous', parent=self)
        self.find_prev_action.setWhatsThis('Jump to the previous match.')
        self.find_prev_action.setShortcut('Shift+F3')
        # navigation
        self.goto_line_action = NxtAction('Go To Line', parent=self)
        self.goto_line_action.setWhatsThis('Jump to a line number.')
        self.goto_line_action.setAutoRepeat(False)
        self.goto_line_action.setShortcut('Ctrl+G')
        # line editing
        self.duplicate_line = NxtAction('Duplicate Line', parent=self)
        self.duplicate_line.setWhatsThis('Copy the selected line(s) below.')
        self.duplicate_line.setShortcut('Ctrl+Shift+D')
        self.move_line_up = NxtAction('Move Line Up', parent=self)
        self.move_line_up.setWhatsThis('Swap the selected line(s) with the '
                                       'line above.')
        self.move_line_up.setShortcut('Alt+Up')
        self.move_line_down = NxtAction('Move Line Down', parent=self)
        self.move_line_down.setWhatsThis('Swap the selected line(s) with the '
                                         'line below.')
        self.move_line_down.setShortcut('Alt+Down')
        self.delete_line = NxtAction('Delete Line', parent=self)
        self.delete_line.setWhatsThis('Delete the selected line(s).')
        self.delete_line.setShortcut('Ctrl+Shift+K')
        self.expand_selection = NxtAction('Expand Selection', parent=self)
        self.expand_selection.setWhatsThis('Grow the selection from the word '
                                           'under the cursor, to the line, to '
                                           'everything.')
        self.expand_selection.setShortcut('Ctrl+D')
        # line breakpoints, see nxt.debugger, and line skip points, see
        # nxt.line_skips
        self.toggle_line_break_action = NxtAction('Toggle Line Breakpoint',
                                                  parent=self)
        self.toggle_line_break_action.setWhatsThis(
            'Stop at the selected line(s) when the node runs, or not. '
            'Clicking a line number does the same.')
        self.toggle_line_break_action.setAutoRepeat(False)
        self.toggle_line_break_action.setShortcut('F9')
        self.toggle_line_skip_action = NxtAction('Toggle Line Skip Point',
                                                 parent=self)
        self.toggle_line_skip_action.setWhatsThis(
            'Skip the selected line(s) when the node runs, or run them '
            'again. Shift+click a line number does the same.')
        self.toggle_line_skip_action.setAutoRepeat(False)
        self.toggle_line_skip_action.setShortcut('Ctrl+Shift+X')
        # folding, which only changes what is on show, never the code
        self.fold_block_action = NxtAction('Fold Block', parent=self)
        self.fold_block_action.setWhatsThis('Fold away the indented block '
                                            'the cursor is in.')
        self.fold_block_action.setShortcut('Ctrl+Shift+[')
        self.unfold_block_action = NxtAction('Unfold Block', parent=self)
        self.unfold_block_action.setWhatsThis('Show the block folded away '
                                              'behind the line the cursor '
                                              'is on.')
        self.unfold_block_action.setShortcut('Ctrl+Shift+]')
        self.fold_all_action = NxtAction('Fold All', parent=self)
        self.fold_all_action.setWhatsThis('Fold away every indented block.')
        self.fold_all_action.setShortcut('Ctrl+K, Ctrl+0')
        self.unfold_all_action = NxtAction('Unfold All', parent=self)
        self.unfold_all_action.setWhatsThis('Show every folded block.')
        self.unfold_all_action.setShortcut('Ctrl+K, Ctrl+J')
        # completion
        self.complete_action = NxtAction('Complete Word', parent=self)
        self.complete_action.setWhatsThis('Offer completions for the word '
                                          'being typed.')
        self.complete_action.setAutoRepeat(False)
        self.complete_action.setShortcut('Ctrl+Space')
        self.autocomplete_action = NxtAction('Code Editor Autocomplete',
                                             parent=self)
        self.autocomplete_action.setWhatsThis('When on, completions are '
                                              'offered as you type. Ctrl+Space '
                                              'always offers them either way.')
        self.autocomplete_action.setAutoRepeat(False)
        self.autocomplete_action.setCheckable(True)
        # On, like every other completion switch. The menu is the answer to
        # what it does; a default that disagrees with the menu is just a
        # second place to look.
        state = user_dir.user_prefs.get(user_dir.USER_PREF.CE_AUTOCOMPLETE,
                                        True)
        self.autocomplete_action.setChecked(state)

        def toggle_autocomplete():
            new = self.autocomplete_action.isChecked()
            user_dir.user_prefs[user_dir.USER_PREF.CE_AUTOCOMPLETE] = new

        self.autocomplete_action.toggled.connect(toggle_autocomplete)

        # What it is allowed to look at. Each source costs something
        # different: python's own names are free, a module has to be
        # introspected, and the words already written in the compute are
        # noisy on a long one. Which of those is worth it is a matter of
        # taste, so it is configurable rather than decided here.
        self.complete_python_action = NxtAction('Python Builtins', parent=self)
        self.complete_python_action.setCheckable(True)
        self.complete_python_action.setWhatsThis(
            "Python's keywords and builtins, such as return and enumerate.")

        self.complete_modules_action = NxtAction('Imported Modules',
                                                 parent=self)
        self.complete_modules_action.setCheckable(True)
        self.complete_modules_action.setWhatsThis(
            'Names from modules this compute imports, so os. offers path, '
            'listdir and the rest. Only modules the compute imports, read '
            'from its import lines.')

        self.complete_node_action = NxtAction('Node Attributes And Tokens',
                                              parent=self)
        self.complete_node_action.setCheckable(True)
        self.complete_node_action.setWhatsThis(
            "This node's attributes, as bare names, as self.name and as "
            "${name}, plus the token prefixes nxt knows about.")

        self.complete_document_action = NxtAction('Words In This Compute',
                                                  parent=self)
        self.complete_document_action.setCheckable(True)
        self.complete_document_action.setWhatsThis(
            'Words already written in this compute, which catches your own '
            'variable names.')

        self.complete_host_action = NxtAction('Host Modules', parent=self)
        self.complete_host_action.setCheckable(True)
        self.complete_host_action.setWhatsThis(
            'Modules the host application already has loaded, by the names '
            'scripts usually give them: cmds, om and pm in Maya, unreal in '
            'Unreal, bpy in Blender. They complete before an import line is '
            'written. Nothing is imported for them.')

        self.complete_jedi_action = NxtAction('Python Analysis (jedi)',
                                              parent=self)
        self.complete_jedi_action.setCheckable(True)
        # Without jedi it offers to install it, see refresh_jedi_action.
        self.complete_jedi_action.triggered.connect(self.on_jedi_triggered)

        self.completion_source_actions = (
            (self.complete_python_action,
             user_dir.USER_PREF.CE_COMPLETE_PYTHON, True),
            (self.complete_modules_action,
             user_dir.USER_PREF.CE_COMPLETE_MODULES, True),
            (self.complete_node_action,
             user_dir.USER_PREF.CE_COMPLETE_NODE, True),
            (self.complete_document_action,
             user_dir.USER_PREF.CE_COMPLETE_DOCUMENT, True),
            (self.complete_host_action,
             user_dir.USER_PREF.CE_COMPLETE_HOST, True),
            (self.complete_jedi_action,
             user_dir.USER_PREF.CE_COMPLETE_JEDI, True),
        )

        def make_source_toggle(action, pref_key, default):
            action.setChecked(user_dir.user_prefs.get(pref_key, default))

            def on_toggle():
                user_dir.user_prefs[pref_key] = action.isChecked()
                editor = getattr(self.main_window, 'code_editor', None)
                if editor is None:
                    return
                code = editor.editor
                # The word list is built from these, so it is stale now.
                code.invalidate_completion_words()
                if code.completer.popup().isVisible():
                    # Turning a source off with the list on screen should
                    # take it off the screen, not wait for the next
                    # keystroke to agree with the menu.
                    code.update_completions(force=True)

            action.toggled.connect(on_toggle)

        for source_action, pref, default in self.completion_source_actions:
            make_source_toggle(source_action, pref, default)
        self.refresh_jedi_action()
        # accept edit
        self.accept_edit_action = NxtAction('Accept Code Edit', parent=self)
        self.accept_edit_action.setWhatsThis('Accept changes and commit them '
                                             'to the node.')
        self.accept_edit_action.setAutoRepeat(False)
        self.accept_edit_action.setShortcut('Enter')
        # cancel edit
        self.cancel_edit_action = NxtAction('Cancel Code Edit', parent=self)
        self.cancel_edit_action.setWhatsThis('Discard changes to the code.')
        self.cancel_edit_action.setAutoRepeat(False)
        self.cancel_edit_action.setShortcut('Esc')
        # ACTIONS
        context = QtCore.Qt.WidgetWithChildrenShortcut
        # Copy resolved code
        self.copy_resolved_action = NxtAction('Copy Resolved Code',
                                              parent=self)
        self.copy_resolved_action.setWhatsThis('Copy the entire (resolved) '
                                               'contents of the code editor.')
        self.copy_resolved_action.setAutoRepeat(False)
        self.copy_resolved_action.setShortcut('Ctrl+Shift+C')
        self.copy_resolved_action.setShortcutContext(context)
        # Localize code
        self.localize_code_action = NxtAction('Localize Code', parent=self)
        self.localize_code_action.setWhatsThis('Localize the code to the '
                                               'target layer\'s node.')
        self.localize_code_action.setAutoRepeat(False)
        self.localize_code_action.setShortcutContext(context)
        # Revert code
        self.revert_code_action = NxtAction('Revert Code', parent=self)
        self.revert_code_action.setWhatsThis('Revert the code to the next '
                                             'strongest opinion.')
        self.revert_code_action.setAutoRepeat(False)
        self.revert_code_action.setShortcutContext(context)

        self.run_line_local_action = NxtAction('Execute Selection Locally',
                                               parent=self)
        self.run_line_local_action.setWhatsThis('Execute selected line(s) '
                                                'Locally declared variables '
                                                'fall out of scope after '
                                                'execution.')
        self.run_line_local_action.setAutoRepeat(False)
        self.run_line_local_action.setShortcutContext(context)
        self.run_line_local_action.setShortcut('Shift+Return')

        self.run_line_global_action = NxtAction('Execute Selection Globally',
                                                parent=self)
        self.run_line_global_action.setWhatsThis('Execute selected line(s)'
                                                 'All declared variable will '
                                                 'be globally available.')
        self.run_line_global_action.setAutoRepeat(False)
        self.run_line_global_action.setShortcutContext(context)
        self.run_line_global_action.setShortcut('Ctrl+Shift+Return')
        self.run_line_global_action.setShortcutContext(context)

        self.overlay_message_action = NxtAction('Show Double Click Message',
                                                parent=self)
        self.overlay_message_action.setAutoRepeat(False)
        self.overlay_message_action.setCheckable(True)
        state = user_dir.user_prefs.get(user_dir.USER_PREF.SHOW_DBL_CLICK_MSG,
                                        True)
        self.overlay_message_action.setChecked(state)

        self.show_data_state_action = NxtAction('Code Editor Data State Overlay',
                                                parent=self)
        self.show_data_state_action.setWhatsThis('When on this pref will enable a simple HUD on the top right of '
                                                 'the code editor. The HUD will update to display the current data '
                                                 'state (raw, resolved, cached).')
        self.show_data_state_action.setAutoRepeat(False)
        self.show_data_state_action.setCheckable(True)
        state = user_dir.user_prefs.get(user_dir.USER_PREF.SHOW_CE_DATA_STATE,
                                        True)
        self.show_data_state_action.setChecked(state)

        def toggle_dbl_click_msg():
            new = self.overlay_message_action.isChecked()
            user_dir.user_prefs[user_dir.USER_PREF.SHOW_DBL_CLICK_MSG] = new
            self.main_window.code_editor.overlay_widget.update()

        self.overlay_message_action.toggled.connect(toggle_dbl_click_msg)

        def toggle_data_state():
            new = self.show_data_state_action.isChecked()
            user_dir.user_prefs[user_dir.USER_PREF.SHOW_CE_DATA_STATE] = new
            self.main_window.code_editor.overlay_widget.update()

        self.show_data_state_action.toggled.connect(toggle_data_state)

        self.action_display_order = [self.copy_resolved_action,
                                     self.localize_code_action,
                                     self.revert_code_action,
                                     self.font_bigger, self.font_smaller,
                                     self.font_size_revert,
                                     self.overlay_message_action,
                                     self.show_data_state_action,
                                     self.autocomplete_action,
                                     self.complete_python_action,
                                     self.complete_modules_action,
                                     self.complete_node_action,
                                     self.complete_document_action,
                                     self.new_line, self.indent_line,
                                     self.unindent_line,
                                     self.find_action, self.replace_action,
                                     self.find_next_action,
                                     self.find_prev_action,
                                     self.goto_line_action,
                                     self.duplicate_line,
                                     self.move_line_up, self.move_line_down,
                                     self.delete_line, self.expand_selection,
                                     self.fold_block_action,
                                     self.unfold_block_action,
                                     self.fold_all_action,
                                     self.unfold_all_action,
                                     self.complete_action,
                                     self.run_line_global_action,
                                     self.run_line_local_action]

    def refresh_jedi_action(self):
        """Python Analysis as it can be now: on as the preference says when
        jedi is there, and off when it is not, where turning it on offers to
        install it.

        Asked again after Edit > Preferences > Optional Components installs or removes
        jedi, so it is picked up without a restart. Its text stays the same,
        because an NxtAction's hotkey is saved under its text.
        """
        action = self.complete_jedi_action
        pref = user_dir.USER_PREF.CE_COMPLETE_JEDI
        action.blockSignals(True)
        try:
            action.setCheckable(True)
            if code_completion.JEDI.installed():
                action.setChecked(user_dir.user_prefs.get(pref, True))
                action.setWhatsThis(
                    'Uses jedi to work out what a name is, so that after a '
                    'dot it can complete what a call returns or what a '
                    'variable holds. Asked when typing pauses, or with '
                    'Ctrl+Space.')
            else:
                action.setChecked(False)
                action.setWhatsThis(
                    'Needs jedi, a free add on that is not installed yet. '
                    'Turn this on to install it, or use Edit > Preferences > Optional '
                    'Components.')
            action.setToolTip(action.whatsThis())
            action.setEnabled(True)
        finally:
            action.blockSignals(False)

    def on_jedi_triggered(self, checked=False):
        """Without jedi, turning Python Analysis on offers to install it.

        The preference keeps the choice, so it is on once jedi is there.
        """
        if code_completion.JEDI.installed() or not checked:
            return
        action = self.complete_jedi_action
        action.blockSignals(True)
        action.setChecked(False)
        action.blockSignals(False)
        offer = getattr(self.main_window, 'offer_jedi', None)
        if offer:
            offer()


def clear_action_data(action_list):
    """Resets the data for each action in the given list to None"""
    for action in action_list:
        action.setData(None)
