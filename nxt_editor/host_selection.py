"""What is selected in the host the editor runs in, such as Maya.

The Property Editor's list editor uses it to put the selected objects in
a list attribute, and to select what a list names. Standalone there is no
host, and the editor hides what would need one.
"""
# Builtin
import logging
import sys

# Internal
from nxt_editor import LOGGER_NAME

logger = logging.getLogger(LOGGER_NAME)


def maya_selected(cmds):
    return cmds.ls(selection=True) or []


def maya_select(cmds, names):
    found = [name for name in names if cmds.objExists(name)]
    cmds.select(found, replace=True)
    return found


def blender_selected(bpy):
    return [obj.name for obj in bpy.context.selected_objects]


def blender_select(bpy, names):
    found = []
    for obj in bpy.context.view_layer.objects:
        wanted = obj.name in names
        obj.select_set(wanted)
        if wanted:
            found.append(obj.name)
    return found


def maya_existing(cmds, names):
    return [name for name in names if cmds.objExists(name)]


def blender_existing(bpy, names):
    present = set(obj.name for obj in bpy.data.objects)
    return [name for name in names if name in present]


#: {module name: (what the host is called, the names it has of some)}
ABOUT = {'maya.cmds': ('Maya', maya_existing),
         'bpy': ('Blender', blender_existing)}


def about():
    """What is known of the loaded host, see ABOUT, or None standalone.

    :rtype: tuple or None
    """
    for module_name, (name, existing) in ABOUT.items():
        module = sys.modules.get(module_name)
        if module is not None:
            return module, name, existing
    return None


def host_name():
    """What the loaded host is called, or None standalone.

    :rtype: str or None
    """
    found = about()
    return found[1] if found else None


def existing_names(names):
    """Those of names the host has an object for.

    :rtype: list
    """
    found = about()
    if found is None:
        return []
    module, _, existing = found
    try:
        return [str(name) for name in existing(module, list(names))]
    except Exception:
        logger.exception('Could not ask the host what exists')
        return []


#: (module name, selected names, select names) for each host that has a
#: selection of named objects.
HOSTS = (('maya.cmds', maya_selected, maya_select),
         ('bpy', blender_selected, blender_select))


def host():
    """The loaded host module and its two functions, or None standalone.

    Only looked up among the modules already loaded, so asking never
    imports a host.

    :rtype: tuple or None
    """
    for module_name, selected, select in HOSTS:
        module = sys.modules.get(module_name)
        if module is not None:
            return module, selected, select
    return None


def available():
    """Whether there is a host to ask for its selection.

    :rtype: bool
    """
    return host() is not None


def selected_names():
    """The names of what is selected in the host, in selection order.

    :rtype: list
    """
    found = host()
    if found is None:
        return []
    module, selected, _ = found
    try:
        return [str(name) for name in selected(module)]
    except Exception:
        logger.exception('Could not read the host selection')
        return []


def select_names(names):
    """Select the named objects in the host, skipping what is not there.

    :param names: object names
    :type names: list
    :return: the names that were found and selected
    :rtype: list
    """
    found = host()
    if found is None:
        return []
    module, _, select = found
    try:
        return list(select(module, [str(name) for name in names]))
    except Exception:
        logger.exception('Could not select in the host')
        return []
