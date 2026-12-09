"""Build several graphs one after another, each in a new scene of the
host, and save every scene to one folder.

It runs in the session it is called from: inside Maya that is the open
Maya, with its plug-ins, paths and environment as they are, and nothing is
launched or sent anywhere. A graph that fails is reported and the next one
is built.

What a scene is comes from ``integration/host_scenes.py``. Without a host
that has scenes, nxt on its own for one, the graphs are executed in turn
and nothing is saved.

The dialog is ``batch_builder.py``. This module has no Qt of its own, and
is as usable from a script wherever ``nxt_editor`` can be imported, which
takes Qt.py and PySide6::

    from nxt_editor import batch_build
    results = batch_build.build_graphs(['a.nxt', 'b.nxt'], 'D:/builds')
"""
# Builtin
import logging
import os
import time
import traceback

# Internal
from nxt_editor import LOGGER_NAME
from nxt_editor.integration import host_scenes

logger = logging.getLogger(LOGGER_NAME)

GRAPH_EXTENSIONS = ('.nxt', '.nxtb')
#: In place of scenes: use the host's, if it has any.
HOST = object()


class Result(object):
    """How the build of one graph went.

    :ivar graph: path of the graph
    :ivar scene: path of the scene it was saved to, None when nothing was
    :ivar error: what went wrong as one line, None when it was built
    :ivar details: the whole traceback of what went wrong
    :ivar seconds: how long it took
    """

    def __init__(self, graph, scene=None, error=None, details=None,
                 seconds=0.0):
        self.graph = graph
        self.scene = scene
        self.error = error
        self.details = details
        self.seconds = seconds

    @property
    def built(self):
        return self.error is None

    def __repr__(self):
        return 'Result({!r}, built={}, scene={!r})'.format(
            self.graph, self.built, self.scene)


def find_graphs(folder, recursive=False):
    """The graphs in a folder, by name.

    :param recursive: look in the folders inside it too
    :rtype: list
    """
    found = []
    for root, folders, files in os.walk(folder):
        folders.sort()
        for name in sorted(files):
            if name.lower().endswith(GRAPH_EXTENSIONS):
                found.append(os.path.join(root, name))
        if not recursive:
            break
    return found


def scene_names(graph_paths):
    """The name each graph's scene is saved under, without an extension:
    the graph's own file name, with the name of its folder in front where
    two graphs of the batch share a file name.

    :return: {graph path: scene name}
    :rtype: dict
    """
    names = {}
    for path in graph_paths:
        names[path] = os.path.splitext(os.path.basename(path))[0]
    taken = {}
    for path, name in names.items():
        taken.setdefault(name.lower(), []).append(path)
    for paths in taken.values():
        if len(paths) < 2:
            continue
        for path in paths:
            folder = os.path.basename(os.path.dirname(os.path.abspath(path)))
            names[path] = '{}_{}'.format(folder, names[path])
    # The same name in folders of the same name, or a name another graph
    # already has: number what is left until every one is its own. Capitals
    # aside, as a file system may not tell them apart.
    used = set()
    for path in graph_paths:
        name, number = names[path], 1
        while name.lower() in used:
            number += 1
            name = '{}_{}'.format(names[path], number)
        used.add(name.lower())
        names[path] = name
    return names


def build_graph(graph_path, output_dir=None, parameters=None, scenes=HOST,
                scene_name=None):
    """Execute a graph in a new scene and save the scene.

    :param graph_path: the graph to execute
    :param output_dir: the folder the scene is saved in, made if missing.
        Nothing is saved without one.
    :param parameters: {attr path: value} to set before it runs
    :param scenes: the host's scenes, see host_scenes. Those of the host
        nxt is running in when not given, and None for no scene at all.
    :param scene_name: the scene's file name without an extension, the
        graph's own when not given
    :return: the path of the saved scene, or None when none was saved
    :raises: whatever the graph or the host raises
    """
    from nxt import execute_graph
    if scenes is HOST:
        scenes = host_scenes.current()
    graph_path = os.path.abspath(os.path.expanduser(graph_path))
    if not os.path.isfile(graph_path):
        raise IOError('No graph at {}'.format(graph_path))
    if scenes is not None:
        scenes.new()
    execute_graph(graph_path, parameters=parameters or None)
    if scenes is None or not output_dir:
        return None
    output_dir = os.path.abspath(os.path.expanduser(output_dir))
    if not os.path.isdir(output_dir):
        os.makedirs(output_dir)
    if not scene_name:
        scene_name = os.path.splitext(os.path.basename(graph_path))[0]
    # Forward slashes: a host may take a back slash in a path for an
    # escape.
    scene = os.path.join(output_dir,
                         scene_name + scenes.extension).replace(os.sep, '/')
    scenes.save(scene)
    return scene


def build_graphs(graph_paths, output_dir=None, parameters=None, scenes=HOST,
                 before=None, after=None):
    """Build graphs one after another. One that fails does not stop the
    rest.

    :param graph_paths: the graphs, in the order to build them
    :param output_dir: the folder every scene is saved in
    :param parameters: {attr path: value} to set in every graph
    :param scenes: see build_graph
    :param before: before(index, graph path) called ahead of each build.
        Returning False stops the batch there.
    :param after: after(index, Result) called when each build is over
    :return: a Result for each graph that was started
    :rtype: list
    """
    if scenes is HOST:
        scenes = host_scenes.current()
    graph_paths = list(graph_paths)
    names = scene_names(graph_paths)
    results = []
    for index, graph_path in enumerate(graph_paths):
        if before is not None and before(index, graph_path) is False:
            logger.info('Batch build stopped before {}'.format(graph_path))
            break
        started = time.time()
        result = Result(graph_path)
        try:
            result.scene = build_graph(
                graph_path, output_dir, parameters=parameters, scenes=scenes,
                scene_name=names[graph_path])
        except Exception as error:
            result.details = traceback.format_exc()
            lines = str(error).strip().splitlines()
            result.error = '{}: {}'.format(
                type(error).__name__, lines[-1] if lines else '').rstrip(': ')
            logger.error('Batch build: {} failed\n{}'.format(
                graph_path, result.details))
        result.seconds = time.time() - started
        if result.built:
            logger.info('Batch build: {} built in {:.1f} s{}'.format(
                graph_path, result.seconds,
                ', saved to {}'.format(result.scene) if result.scene else ''))
        results.append(result)
        if after is not None:
            after(index, result)
    return results
