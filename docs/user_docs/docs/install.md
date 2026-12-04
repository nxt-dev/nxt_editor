# Requirements

nxt comes in two packages:

| Package | What it is | Python |
| :------ | :--------- | :----- |
| [nxt-core](https://pypi.org/project/nxt-core/) | The graph engine. Loads, composites and executes graphs, with no UI. | 3.10 to 3.13 |
| [nxt-editor](https://pypi.org/project/nxt-editor/) | The visual editor. Installs nxt-core with it. | 3.11 to 3.13, with PySide6 6.x below 6.12 |

The editor uses [Qt.py](https://github.com/mottosso/Qt.py) on top of
PySide6, both of which pip installs for you. The same release runs on
Windows, macOS and Linux, and carries nxt's
[faster comp engine](#the-faster-comp-engine) built for each of them.

!!! note "PySide6 6.12"
    nxt-editor asks pip for a PySide6 below 6.12, because the editor has not
    been tested on 6.12 yet. If another package
    in the same environment needs PySide6 6.12 or newer, give nxt an
    environment of its own.

We strongly recommend installing into a Python
[virtual environment](https://docs.python.org/3/library/venv.html).

# Standalone Installation

To install the latest release from [PyPI](https://pypi.org/project/nxt-editor/):

- Install
    - `pip install nxt-editor`
    - Optionally, for richer code completion:
      `pip install nxt-editor[completion]`, or later from
      **Edit > Preferences > Optional Components** in the editor. This adds
      [jedi](https://github.com/davidhalter/jedi), which the
      [Python Analysis](reference.md#python-analysis-with-jedi) completion
      source uses. The editor works the same without it. See
      [Optional Components](optional_components.md).
- Launch the editor
    - `nxt ui`, or `nxt ui path/to/graph.nxt` to open a graph
- Update
    - `pip install -U nxt-editor`

If you only need to run graphs, without the editor, install the core on its
own with `pip install nxt-core`. Graphs can then be run from the command
line with `nxt exec path/to/graph.nxt`, optionally with `-s /start/node`.

To install a specific version, or the latest code, directly from GitHub:

```
pip install git+https://github.com/nxt-dev/nxt.git@{ tag name }
pip install git+https://github.com/nxt-dev/nxt_editor.git@{ tag name }
```

Omit `@{ tag name }` to get the latest from the `release` branch.

## The faster comp engine

nxt composites graphs, working out what every node ends up with from its
layers, parents and instances, with a compiled module written in Rust. On a
big graph that is two to three times faster, so graphs open, save and run
sooner. It gives exactly what nxt's Python code gives, so nothing about a
graph changes, only how long it takes.

It is on by default, and there is nothing to install or set:

- `pip install nxt-core` or `pip install nxt-editor` carries it for
  Windows (x86_64), macOS (Intel and Apple silicon) and Linux (x86_64 and
  ARM64), for Python 3.10 to 3.13.
- The [Maya](#maya), [Unreal](#unreal) and [Blender](#blender) zips carry
  it too, so it runs inside the host.
- An install from GitHub builds it for your machine during the install
  when [Rust](https://rustup.rs) is installed. Without Rust the install
  still works, and nxt runs on its Python code. In a checkout of nxt,
  build it with `python native/build.py`; the
  [nxt contributing guide](https://github.com/nxt-dev/nxt/blob/dev/CONTRIBUTING.md#the-faster-comp-engine-in-a-checkout)
  has the steps for each OS.

To see which engine you have, run `nxt --version`. It ends with
`Comp native` when the faster engine is in use, or `Comp python` and the
reason when it isn't.

nxt uses its Python code instead, with the same result, whenever the
faster engine can't help:

- There is no build for your platform, or it doesn't load, or it is from
  another version of nxt.
- It fails while working. nxt logs one warning and uses the Python code
  for the rest of the session.
- A graph it doesn't composite yet, such as one that has never been saved.

To turn it off, set the environment variable `NXT_COMP_ENGINE=python`.
`NXT_NO_NATIVE=1` turns off everything the compiled module does.

---

# Host Applications

Each supported host gets a zip on the
[latest nxt_editor release](https://github.com/nxt-dev/nxt_editor/releases/latest).
Each zip also contains a `README.md` with these same steps.

| Host | Versions | Qt |
| :--- | :------- | :- |
| [Maya](#maya) | 2025, 2026, 2027 | Ships with Maya |
| [Unreal](#unreal) | 5.4 to 5.8 | Installed once from the nxt menu |
| [Blender](#blender) | 4.2 and newer | Installed once from the NXT menu |

## Maya

The Maya plugin is a Maya module folder that carries nxt, nxt_editor and
Qt.py. Maya ships its own PySide6, so there is nothing else to install.

### Automated install

1. Place the nxt module folder somewhere you would like to keep it, and that
   will be easy to find when you are ready to install a newer version.
2. Drag the file `drag_into_maya.py` from that folder into the Maya viewport.
    - A file browser appears. Select the folder you would like the nxt module
      file (`nxt.mod`) to go in. Make sure the location you choose is on your
      Maya modules path. This replaces any existing `nxt.mod` in that folder.
      If you are not sure, the default should work.
3. Restart Maya.
4. `nxt_maya.py` is now available to load in the Plug-in Manager.

!!! warning "Keep the folder"
    Do not delete the module folder after installing. Maya loads nxt from it.
    To update nxt, replace the folder's contents with the newer release and
    restart Maya.

### By hand

If you are familiar with Maya modules: the module folder contains an example
`nxt.mod`. Fill in the module path with the path to the extracted module
folder and put the `nxt.mod` somewhere on your Maya modules path.

### Usage

When the plugin is loaded there is an **nxt** menu in Maya's main menu bar.
Choose **Open Editor** to get started.

To leave the **nxt** menu out, see
[Leaving the nxt menu out](#leaving-the-nxt-menu-out). The `nxt_ui` command
below is registered either way.

The plugin also adds an `nxt_ui` command, for shelf buttons and scripts.
There is one editor at a time: when an editor is already open, `nxt_ui`
uses it rather than opening a second one.

The editor's title shows the name of the scene Maya has open, for example
`nxt maya [rig_v012.ma]`, and follows it when you open, save or start
another scene. With several Maya sessions running, that tells you which
Maya each editor belongs to. Blender does the same with its `.blend` file.

| Flag | What it does |
| :--- | :----------- |
| *(none)* | Opens the editor, or, when one is already open, brings it to the front, restoring it if it was minimised. |
| `-path`, `-p` | Opens a graph, as a new tab of the open editor or in a new editor. Can be given more than once. |
| `-reload`, `-r` | Closes the editor and opens a fresh one. Closing asks about unsaved changes as usual; if you cancel, the reload stops with a warning and the editor stays open. |
| `-close`, `-c` | Closes the editor. |

In Python:

```python
from maya import cmds

cmds.nxt_ui()
cmds.nxt_ui(path=['C:/graphs/build.nxt', 'C:/graphs/publish.nxt'])
cmds.nxt_ui(reload=True)
cmds.nxt_ui(close=True)
```

In MEL:

```
nxt_ui;
nxt_ui -p "C:/graphs/build.nxt" -p "C:/graphs/publish.nxt";
nxt_ui -reload;
nxt_ui -close;
```

!!! note "Older scripts"
    Before these flags, `nxt_ui` took `close` (and `reload`) as a plain
    argument: `cmds.nxt_ui('close')`. That still works, but prints a warning
    that it is deprecated. Use `cmds.nxt_ui(close=True)` and
    `cmds.nxt_ui(reload=True)` instead.

### Running a graph in Maya standalone

`run_maya_graph.py` runs a graph in a headless Maya session, with `mayapy`:

```
mayapy run_maya_graph.py -g path/to/graph.nxt
```

See [Running Graphs Headless](headless.md#maya) for its arguments, and for
starting it from inside another graph.

## Unreal

The Unreal plugin carries nxt, nxt_editor and Qt.py in its `Content/Python`
folder, so it runs the nxt it was released with and does not install nxt
from PyPI. It is experimental: save early, save often.

1. Move the plugin folder into either your project's or the engine's
   `Plugins` folder.
2. Make sure the **Python Editor Script Plugin** is enabled.
3. Enable the nxt plugin in the plugin browser and restart the editor.
4. The first time, choose **nxt > Install Qt (PySide6)**. Unreal ships no Qt,
   so this downloads PySide6 with the engine's own pip. See
   [Qt for Blender and Unreal](#qt-for-blender-and-unreal).
5. Optionally, for smarter code completion, open the editor and install
   **Python Analysis (jedi)** from **Edit > Preferences > Optional Components**. See
   [Optional Components](optional_components.md).

After that, the **nxt** menu in the main menu bar has **Open Editor**. The
editor window is parented to the Unreal editor and stays responsive while
Unreal runs. If a menu command fails, the error is logged and shown rather
than taking the Unreal editor down.

To run a graph in Unreal without the editor, from a shell or a farm, see
[Running Graphs Headless](headless.md#unreal).

To update, replace the plugin folder with the one from a newer release. If
an older version of the plugin pip installed `nxt-editor` into the engine,
the bundled copy is used ahead of it; you can remove the old one with
`<engine python> -m pip uninstall nxt-editor nxt-core`. The engine's python
is under `Engine/Binaries/ThirdParty/Python3`.

## Blender

The Blender add-on carries nxt, nxt_editor and Qt.py, so nothing else has to
be installed or put on a path.

1. In Blender, open **Edit > Preferences > Add-ons**, choose
   **Install from Disk**, and pick `nxt_blender.zip` from the release.
2. Tick the add-on to enable it.
3. The first time, choose **NXT > Install Qt (PySide6)**. See
   [Qt for Blender and Unreal](#qt-for-blender-and-unreal).
4. Optionally, for smarter code completion, open the editor and install
   **Python Analysis (jedi)** from **Edit > Preferences > Optional Components**. See
   [Optional Components](optional_components.md).

The **NXT** menu appears in Blender's top bar, next to **Help**. Enabling the
add-on does not open anything on its own.

The editor's title shows the name of the `.blend` file that is open, for
example `nxt blender [shot_010.blend]`, as it does for a Maya scene.

| Menu item | What it does |
| :-------- | :----------- |
| Open Editor | Opens an nxt editor window inside Blender. |
| Close Editor | Closes the editor windows this session opened. |
| Install Qt (PySide6) | Only shown while Qt is missing. Installs PySide6 for this Blender. |
| Run Graph... | Picks a `.nxt` file and runs it in the current scene, without opening the editor. |
| Run Last Graph | Runs the same graph again. |
| Reload Code | Forgets the nxt modules Blender has already imported, so the next run uses the files on disk. |

Only the editor window needs Qt. **Run Graph** works in any Blender, even
before Qt is installed, and in background (`--background`) sessions an error
from a graph is printed rather than shown in a dialog.

!!! note "Why Reload Code matters"
    Blender keeps imported modules for the whole session. If you update nxt,
    or code your graph imports, and run a graph again, Blender runs what it
    had already imported, which looks like your change had no effect.
    **Run Graph** reloads first by default (the **Reload code first** option
    in its file browser), and **Run Last Graph** always does.

Graphs whose nodes use `bpy` can only be *run* in Blender, but they can be
*edited* anywhere, including the standalone editor.

To run a graph in Blender from a shell or a farm, without its UI, see
[Running Graphs Headless](headless.md#blender).

## Qt for Blender and Unreal

Blender and Unreal ship no Qt, and the nxt editor is a Qt application, so
both menus offer **Install Qt (PySide6)**. Qt is one of nxt's
[Optional Components](optional_components.md). The menu item uses the
host's own pip to install PySide6 once, into a folder outside the host:

```
~/nxt/deps/py<python version>
```

for example `~/nxt/deps/py311` for Unreal and `~/nxt/deps/py313` for
Blender 5. The folder is named for the python version because PySide6 only
loads in the python it was installed for. Keeping it outside the host means
it survives host updates and needs no write access to the host's install
folder. The host pauses while PySide6 downloads.

On Windows, Blender 4.2 to 4.5 ship an older Microsoft C++ runtime that the
newest PySide6 crashes on, so they get PySide6 6.10 in a folder of its own,
`py311-crt14.29`. Install Qt picks the right one by itself; the folder names
only matter when installing by hand.

!!! note "Studio installs and machines without internet access"
    Set the `NXT_DEPS` environment variable to a shared folder, and nxt
    looks for (and installs) PySide6 under it instead of `~/nxt/deps`.
    `NXT_QT_DEPS`, its older name, still works. Set `NXT_DEPS_WHEELS` to a
    folder of wheels made with `pip download`, and installs come from there
    with no internet access. See
    [Optional Components](optional_components.md#for-studios).

    If `NXT_USER_DIR` is set, the default folder is `$NXT_USER_DIR/deps`
    rather than `~/nxt/deps`.

## Leaving the nxt menu out

A pipeline that opens the editor from its own menu or shelf can leave nxt's
own menu out of every host: set the environment variable `NXT_NO_MENU=1`
before the plugin loads, for example in the `nxt.mod` module file, the
studio's Blender startup environment, or Unreal's launch environment. An
empty value, `0`, `false`, `no` or `off` keeps the menu. The rule is the same
in Maya, Blender and Unreal.

Everything else still loads, and the editor opens from the host's Python:

| Host | Open the editor |
| :--- | :-------------- |
| Maya | `cmds.nxt_ui()` (see [Maya usage](#usage)) |
| Blender | `bpy.ops.nxt.open_editor()` |
| Unreal | `import nxt_unreal_menu; nxt_unreal_menu.launch_nxt_editor()` |

The other menu items are there too: in Blender every item is a
`bpy.ops.nxt` operator, such as `bpy.ops.nxt.install_qt()`, and in Unreal
`nxt_unreal_menu.install_qt()`.

## Other hosts

nxt can run inside any host with a Python 3 interpreter that nxt-core
supports. The editor additionally needs PySide6. Planned host plugins
include Houdini and Nuke.

---

# Developer Installation

See our [contributing documentation](https://github.com/nxt-dev/nxt_editor/blob/release/CONTRIBUTING.md).

### Bootstrapping nxt in another host

For a host without a plugin, you can open the editor from the host's own
python, as long as nxt, nxt_editor and Qt.py are importable there and the
host provides PySide6.

    import sys
    import os
    # Path to the folder containing the nxt and nxt_editor packages,
    # for example a virtual environment's site-packages.
    NXT_PATH = os.path.expanduser('~/nxt_env/Lib/site-packages')
    # Default file to open, can be None
    LAUNCH_FILE = None
    if NXT_PATH not in sys.path:
        sys.path.append(NXT_PATH)
    from Qt import QtCore
    import nxt_editor.main_window
    instance = nxt_editor.main_window.MainWindow(filepath=LAUNCH_FILE)
    if sys.platform == 'win32':
        instance.setWindowFlags(QtCore.Qt.Window)
    instance.show()
    # To force close the instance run this line:
    # instance.close()

!!! warning
    The packages must have been installed for the same Python version as the
    host's python (for example 3.11), or compiled dependencies will fail to
    import.

##### Optional window attach

To attach to the main window in Nuke

    from Qt import QtWidgets

    def _nuke_main_window():
        """Returns Nuke's main window"""
        for obj in QtWidgets.QApplication.topLevelWidgets():
            if (obj.inherits('QMainWindow') and
                    obj.metaObject().className() == 'Foundry::UI::DockMainWindow'):
                return obj
        else:
            raise RuntimeError('Could not find DockMainWindow instance')
    nuke_window = _nuke_main_window()
    instance = nxt_editor.main_window.MainWindow(parent=nuke_window, filepath=LAUNCH_FILE)

To attach to the main window in Houdini

    from Qt import QtCore
    instance = nxt_editor.main_window.MainWindow()
    instance.setParent(hou.qt.mainWindow(), QtCore.Qt.Window)
