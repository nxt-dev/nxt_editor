"""The scene of the host nxt runs in: a new one, and saving it to a file.

The batch builder (``nxt_editor/batch_build.py``) builds each graph in a
new scene and saves it. What a scene is and how it is saved is the host's
own, so each host has a small class here with the same three functions.
A host without one, and nxt on its own, have no scene: graphs still run
there, and nothing is saved.

To add a host, write a class like :class:`MayaScenes` and list it in
:data:`HOSTS` under the module whose presence in ``sys.modules`` says
nxt is running in that host.

Nothing here imports Qt or a host.
"""
# Builtin
import sys


class MayaScenes(object):
    """Maya's scene, saved as Maya ASCII."""
    name = 'Maya'
    extension = '.ma'

    def __init__(self, cmds):
        self.cmds = cmds

    def modified(self):
        """Whether the open scene has changes that were not saved."""
        return bool(self.cmds.file(query=True, modified=True))

    def new(self):
        """Close the open scene, saved or not, for a new one."""
        self.cmds.file(new=True, force=True)

    def save(self, path):
        """Save the open scene to path."""
        self.cmds.file(rename=path)
        self.cmds.file(save=True, type='mayaAscii', force=True)


class BlenderScenes(object):
    """Blender's file. The new one is the start-up file, as File > New
    gives it."""
    name = 'Blender'
    extension = '.blend'

    def __init__(self, bpy):
        self.bpy = bpy

    def modified(self):
        return bool(self.bpy.data.is_dirty)

    def new(self):
        self.bpy.ops.wm.read_homefile()

    def save(self, path):
        self.bpy.ops.wm.save_as_mainfile(filepath=path)


#: (module name, scenes class) for each host that has a scene to save.
HOSTS = (('maya.cmds', MayaScenes),
         ('bpy', BlenderScenes))


def current():
    """The scenes of the host nxt is running in, or None when it has none
    or nxt is on its own.

    Only looked up among the modules already loaded, so asking never
    imports a host.
    """
    for module_name, scenes in HOSTS:
        module = sys.modules.get(module_name)
        if module is not None:
            return scenes(module)
    return None
