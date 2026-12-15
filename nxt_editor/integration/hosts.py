"""The host application the editor runs in: Maya, Blender, Unreal, or none.

One class per host says what the editor asks of it: what it is called, the
names of what is selected in it, selecting by name, which names it has, and
its scene: whether it has unsaved changes, a new one, and saving it. What a
host cannot do it leaves out, and the editor hides what would need it.

A host is found among the modules already loaded, so asking never imports
one, and nothing here imports Qt. To add a host, write a class like
:class:`Maya` and list it in :data:`HOSTS`.
"""
# Builtin
import logging
import os
import re
import sys

logger = logging.getLogger(__name__)


class Host(object):
    """A host, around its own module.

    :ivar module: the module whose being loaded says the editor runs in it
    """
    #: As NXT_DCC names it.
    key = ''
    #: As people call it.
    name = ''
    module_name = ''
    #: Whether it has a scene to start anew and save, see new_scene.
    has_scenes = False
    #: What it calls a scene, as in "a new Maya scene".
    scene_word = 'scene'
    #: The extension a scene is saved with, for a host that saves files.
    scene_extension = ''
    #: Whether its scenes are files in a folder on disk. Unreal's are
    #: assets in a folder of its content, such as /Game/builds.
    scenes_on_disk = True
    #: Whether it has a selection of objects with names.
    has_selection = False

    def __init__(self, module):
        self.module = module

    def __repr__(self):
        return '<{} host>'.format(self.name)

    # Selection, never raising: a host that fails to answer has nothing
    # selected and no objects.

    def selected_names(self):
        """The names of what is selected, in the order it was selected.

        :rtype: list
        """
        return self._safely(self._selected, 'read the selection')

    def select_names(self, names):
        """Select the named objects, passing over what is not there.

        :return: the names that were selected
        :rtype: list
        """
        names = [str(name) for name in names]
        return self._safely(lambda: self._select(names), 'select')

    def existing_names(self, names):
        """Those of names the host has an object for.

        :rtype: list
        """
        names = [str(name) for name in names]
        return self._safely(lambda: self._existing(names),
                            'ask what exists')

    def _safely(self, ask, what):
        if not self.has_selection:
            return []
        try:
            return [str(name) for name in ask()]
        except Exception:
            logger.exception('Could not {} in {}'.format(what, self.name))
            return []

    def _selected(self):
        return []

    def _select(self, names):
        return []

    def _existing(self, names):
        return []

    # Scenes, raising what the host raises: a scene that cannot be made or
    # saved is a build that failed.

    def default_scene_folder(self):
        """Where scenes are saved until a folder is chosen.

        :rtype: str
        """
        return os.path.expanduser(os.path.join('~', 'nxt_builds')).replace(
            os.sep, '/')

    def scene_folder(self, text):
        """A folder as it was typed, as scenes are saved in it.

        :rtype: str
        """
        return os.path.expandvars(os.path.expanduser(text.strip())).replace(
            os.sep, '/')

    def scene_folder_problem(self, folder):
        """What is wrong with a folder to save scenes in, or ''. A folder
        that is not a whole path would land wherever the host happens to
        be working.

        :rtype: str
        """
        if '$' in folder or '%' in folder:
            return ('{} has an environment variable that is not '
                    'set.'.format(folder))
        if not os.path.isabs(folder):
            return ('{} is not a whole path: give the folder from its '
                    'drive or root.'.format(folder))
        if os.path.isfile(folder):
            return '{} is a file, not a folder.'.format(folder)
        return ''

    def scene_path(self, folder, name):
        """Where the scene named name is saved in folder, which is made if
        it is not there.

        :rtype: str
        """
        if not os.path.isdir(folder):
            os.makedirs(folder)
        # Forward slashes: a host may take a back slash for an escape.
        return os.path.join(folder, name + self.scene_extension).replace(
            os.sep, '/')

    def show_scene_folder(self, folder):
        """Show the folder scenes were saved in, for a host whose scenes
        are not on disk; the editor opens a folder on disk itself.

        :return: whether it was shown
        :rtype: bool
        """
        return False

    def scene_modified(self):
        """Whether the open scene has changes that were not saved."""
        return False

    def new_scene(self, path=None):
        """Close the open scene, saved or not, for a new one.

        :param path: where it will be saved, see scene_path, or None when
            it will not be. Only a host that must name a scene as it makes
            it uses it.
        """

    def save_scene(self, path):
        """Save the open scene to path."""


class Maya(Host):
    """Scenes are saved as Maya ASCII."""
    key = 'maya'
    name = 'Maya'
    module_name = 'maya.cmds'
    has_scenes = True
    scene_extension = '.ma'
    has_selection = True

    def _selected(self):
        return self.module.ls(selection=True) or []

    def _select(self, names):
        found = self._existing(names)
        if found:
            self.module.select(found, replace=True)
        else:
            self.module.select(clear=True)
        return found

    def _existing(self, names):
        return [name for name in names if self.module.objExists(name)]

    def scene_modified(self):
        return bool(self.module.file(query=True, modified=True))

    def new_scene(self, path=None):
        self.module.file(new=True, force=True)

    def save_scene(self, path):
        self.module.file(rename=path)
        self.module.file(save=True, type='mayaAscii', force=True)


class Blender(Host):
    """A new scene is the start-up file, as File > New gives it."""
    key = 'blender'
    name = 'Blender'
    module_name = 'bpy'
    has_scenes = True
    scene_extension = '.blend'
    has_selection = True

    def _view_layer(self):
        """The view layer of the window, which is what its selection is
        of. The editor runs from a timer of Blender's, whose context no
        longer has one once a file is loaded, a new scene by a batch
        build say, so it is asked of the window then.
        """
        bpy = self.module
        view_layer = getattr(bpy.context, 'view_layer', None)
        if view_layer is not None:
            return view_layer
        for window in bpy.context.window_manager.windows:
            if window.view_layer is not None:
                return window.view_layer
        return bpy.data.scenes[0].view_layers[0]

    def _selected(self):
        view_layer = self._view_layer()
        return [obj.name for obj in view_layer.objects
                if obj.select_get(view_layer=view_layer)]

    def _select(self, names):
        wanted = set(names)
        found = []
        view_layer = self._view_layer()
        for obj in view_layer.objects:
            obj.select_set(obj.name in wanted, view_layer=view_layer)
            if obj.name in wanted:
                found.append(obj.name)
        return found

    def _existing(self, names):
        present = set(obj.name for obj in self.module.data.objects)
        return [name for name in names if name in present]

    def scene_modified(self):
        return bool(self.module.data.is_dirty)

    def new_scene(self, path=None):
        self.module.ops.wm.read_homefile()

    def save_scene(self, path):
        self.module.ops.wm.save_as_mainfile(filepath=path)


class Unreal(Host):
    """A scene is a level, saved as an asset in a folder of the project's
    content, and the selection is of the level's actors, by their labels as
    the Outliner shows them."""
    key = 'unreal'
    name = 'Unreal'
    module_name = 'unreal'
    has_scenes = True
    scene_word = 'level'
    scenes_on_disk = False
    has_selection = True
    #: What an asset's name cannot have.
    NOT_IN_A_NAME = re.compile(r'[^A-Za-z0-9_]')

    def _subsystem(self, name):
        """One of the editor's subsystems, None before Unreal 5."""
        unreal = self.module
        kind = getattr(unreal, name, None)
        getter = getattr(unreal, 'get_editor_subsystem', None)
        if kind is None or getter is None:
            return None
        return getter(kind)

    def _actors_library(self):
        return (self._subsystem('EditorActorSubsystem') or
                self.module.EditorLevelLibrary)

    def _levels_library(self):
        return (self._subsystem('LevelEditorSubsystem') or
                self.module.EditorLevelLibrary)

    def _selected(self):
        actors = self._actors_library().get_selected_level_actors()
        return [actor.get_actor_label() for actor in actors]

    def _select(self, names):
        wanted = set(names)
        library = self._actors_library()
        actors = [actor for actor in library.get_all_level_actors()
                  if actor.get_actor_label() in wanted]
        library.set_selected_level_actors(actors)
        return [actor.get_actor_label() for actor in actors]

    def _existing(self, names):
        present = set(actor.get_actor_label() for actor in
                      self._actors_library().get_all_level_actors())
        return [name for name in names if name in present]

    def default_scene_folder(self):
        return '/Game/nxt_builds'

    def scene_folder(self, text):
        return text.strip().replace('\\', '/').rstrip('/')

    def scene_folder_problem(self, folder):
        if not folder.startswith('/') or ':' in folder:
            return ('{} is not a folder of the project\'s content: give one '
                    'such as /Game/nxt_builds.'.format(folder))
        return ''

    def scene_path(self, folder, name):
        return '{}/{}'.format(folder.rstrip('/'),
                              self.NOT_IN_A_NAME.sub('_', name))

    def show_scene_folder(self, folder):
        library = self.module.EditorAssetLibrary
        assets = library.list_assets(folder, recursive=False)
        if not assets:
            return False
        library.sync_browser_to_objects(list(assets))
        return True

    def scene_modified(self):
        utils = self.module.EditorLoadingAndSavingUtils
        return bool(utils.get_dirty_map_packages())

    def _blank_level(self):
        """A new level that is not saved anywhere, as File > New Level."""
        utils = self.module.EditorLoadingAndSavingUtils
        if not utils.new_blank_map(False):
            raise RuntimeError('Could not make a new level')

    def new_scene(self, path=None):
        if not path:
            self._blank_level()
            return
        assets = self.module.EditorAssetLibrary
        if assets.does_asset_exist(path):
            # Replaced, as a scene file is: away from it first, as the
            # level open in the editor cannot be deleted.
            self._blank_level()
            if not assets.delete_asset(path):
                raise RuntimeError('Could not replace the level ' + path)
        if not self._levels_library().new_level(path):
            raise RuntimeError('Could not make the level ' + path)

    def save_scene(self, path):
        if not self._levels_library().save_current_level():
            raise RuntimeError('Could not save the level ' + path)


#: Asked in this order when NXT_DCC names none of them: Blender and Unreal
#: before Maya, whose modules another host may have loaded for a tool.
HOSTS = (Blender, Unreal, Maya)
KEYS = tuple(host.key for host in HOSTS)


def named():
    """The host NXT_DCC names, as its integration sets it on opening the
    editor, or ''.

    :rtype: str
    """
    try:
        from nxt.constants import NXT_DCC_ENV_VAR
    except ImportError:
        return ''
    key = os.environ.get(NXT_DCC_ENV_VAR, '').strip().lower()
    return key if key in KEYS else ''


def current():
    """The host the editor runs in, or None standalone.

    The one NXT_DCC names when its module is loaded, otherwise the first
    of HOSTS whose module is.

    :rtype: Host or None
    """
    key = named()
    ordered = sorted(HOSTS, key=lambda host: host.key != key)
    for host in ordered:
        module = sys.modules.get(host.module_name)
        if module is not None:
            return host(module)
    return None


def current_key():
    """The key of the host the editor runs in, or '' standalone.

    NXT_DCC counts even before its host's module is loaded, as the
    integration can set it first.

    :rtype: str
    """
    key = named()
    if key:
        return key
    host = current()
    return host.key if host else ''
