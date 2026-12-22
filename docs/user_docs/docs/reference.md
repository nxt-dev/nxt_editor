# Example Graphs
Checkout our example graphs [here](https://github.com/nxt-dev/nxt_editor/tree/release/examples).

*If you're looking for workflow checkout our workflow and transition map [here](workflows.md).*

# Editors

![The nxt editor](images/editor_overview.png)

The editor is made of a graph (the stage view) in the middle, surrounded by
dock widgets that can be moved, tabbed and closed: the Layer Manager,
Property Editor, Code Editor, History View, Build View, Workflow Tools,
Output Log, [Outliner](#outliner), [Instance View](#instance-view) and [Hotkeys](hotkeys.md). Closed
docks come back from the **Window** menu.

## Docks and layout

![View > Reset Layout](images/view_reset_layout.png)

- **Float a dock** by dragging its title bar or tab out of the window, or,
  where several docks share a space as tabs, by double clicking its tab.
- **Dock it again** by dragging it back over the window until a space opens
  for it, or by double clicking its title bar, which returns it to where it
  was docked last.
- **View > Reset Layout** puts every dock back where a fresh install has
  it, with its default size. It resets to the editor's own layout, not to
  the one you left at the end of your last session. The layout you leave the
  editor in is still remembered for next time.

## Stage View

The stage view draws the composited graph for the open tab. Each tab is
composited and drawn the first time it is selected, and kept from then on,
so switching back to a tab is instant.

**Window > Stage View** hides the graph, leaving the space to the docks,
and shows it again. The editor remembers your choice. With the graph
hidden, switch between open files from the bottom of the **Window** menu.

### Tabs

Each open graph has a tab above the stage view. The **+** after the last
tab, or a double click on the empty bar beside the tabs, makes a new
graph, the same as **File > New Graph** (`Ctrl+N`). With no graph open,
the empty space offers **New Graph** and **Open...**.

### Moving around

- **Pan** by dragging with the middle mouse button, or hold `Space` and
  drag with the left button, for a trackpad or a mouse without a middle
  button. The cursor turns into a hand while `Space` is held, and a left
  drag then only pans: it does not select or move anything.
- **Zoom** with the scroll wheel, or hold `Alt` and drag with the right
  mouse button.
- **Frame** everything with `A`, or the selected nodes with `F`.
- **Isolate Selected**, with `I`, the right click menu or the **View**
  menu, shows only the selected nodes, the nodes under them and the
  parents they are in, and hides the rest of the graph, its lines and
  backdrops. Choose it again, or press `I`, to show everything. It is
  checked while a graph is isolated. Only what the graph shows changes:
  no layer is hidden, the graph builds and runs the same, and nothing is
  saved. Each graph tab is isolated on its own, and a node made while
  isolating is shown.
- **Frame All on Open**: a graph is framed to show all of its nodes when
  it is first shown, zoomed out as far as that takes but never zoomed in
  past 100%, so a small graph looks as it always has. Turn it off in the
  **View** menu, next to **Frame All**, to have graphs open at the origin
  instead. The choice is remembered.
- **Bookmarks** save a view of the graph under a name to come back to.
  `Ctrl+B`, or **Add Bookmark...** in the **View > Bookmarks** menu or
  the bookmark button on the toolbar, saves the part of the graph in view,
  and picking a bookmark from the same menu shows that part again. The
  first four go to with `Ctrl+1` to `Ctrl+4`, shown beside their names.
  The menu also renames and deletes them. Bookmarks are saved with the
  graph, in the top layer's meta data like node positions, so they are
  there for anyone who opens it, and adding, renaming and deleting them
  can be undone.

### How nodes look

The editor is drawn in neutral dark greys, so the only color on screen is
your layers'. It ships its own fonts, sized in pixels, and its own colors,
so it looks the same on Windows, macOS and Linux, and inside Maya, Unreal
and Blender.

- A node is a rounded card. Its title bar is the color of the layer with
  the strongest opinion on it, and each weaker layer with an opinion adds a
  chip of its color at the right end. How layer colors are shown can be
  changed for you alone, see [Layer Color View](#layer-color-view)
  below.
- Names are white. A disabled node's title is faded and struck through, and
  an instance has its name in italics. A proxy node, one made by an
  instance that has nothing of its own yet, has diagonal stripes across its
  title. Change anything on it and it becomes a node of its own, drawn like
  any other.
- A selected node has an amber outline, and the node under the mouse a thin
  white one.
- Start, skip and break points sit on the node's exec input: a green
  triangle, an orange bar and a red square.

### Layer Color View

**Window > Layer Color View...** sets how layer and backdrop colors
are shown to you. It is a view preference, yours alone and remembered with
your preferences. It never changes the color a layer or backdrop is given:
that is chosen with **Change Color**, and is the same whatever anyone's
view, so a teammate sees the same file in their own view.

- **Raw (default)** shows every color exactly as it is.
- **White-text safe** shows a color too light for the white names on it
  darker, only as far as it takes for them to read at 4.5:1, keeping its
  hue.
- **Even (OKLCH)** shows every color at one lightness and chroma, keeping
  its hue, so no layer stands out from another. Set them with the sliders.
  Hues the screen can not show that colorful get as close as it can, and a
  grey stays grey.
- Example colors and three sample nodes show the view as you set it, with
  how well white text reads on the color it reads worst on: green when it reads
  at 4.5:1, amber when weaker, red below 3:1. A tick on the lightness
  slider marks where white text stops reading at 4.5:1 on every hue.
- While you drag a slider only the dialog follows it, and the editor is
  redrawn when you let go, or just after a typed value. **OK** keeps it,
  **Cancel** puts back the view you had, and **Reset to Default** goes back
  to raw.
- **In your view** in **Change Color** shows how the color you are choosing
  will look to you in this view.

### Running nodes

Besides **Execute Graph** (the green play button) and stop, the toolbar has a
button for each way of running part of the graph. Hover a button to see
what it runs.

- **Execute Selected** (`Enter`), the play button with a node: runs only
  the selected nodes.
- **Execute From Selected**, the play button with a node and an arrow down:
  runs the selected node, then on down its exec chain.
- **Execute Hierarchy**, the play button with a parent and its children:
  runs the selected node and every node under it.

**Ignore Breakpoints**, in the Execute menu and on the toolbar beside the
other breakpoint buttons, lets every run go straight through breakpoints
without taking any of them off. While it is on, breakpoints are drawn as
hollow red squares. It can be turned on while a build is paused at a
breakpoint, and the rest of the run goes through. The editor remembers it
between sessions.

While a run goes, or you step through one, the bottom left of the window
shows how far through the run it is, such as `3 of 40`, with a bar
that moves on as the run goes on to each node, and the node it is
on, green while it runs and yellow paused. On its own the
editor also shows the line the node's code is on. When the run ends it
says **Done** with the run's time, or where it **stopped**, then fades. A
failed node stays in red until the next run. Click the node to select and
frame it, or anywhere else on it to show the Build. In Maya, Blender and
Unreal it shows each node as it starts and once it is done: nothing is
drawn while a node runs there, as the node runs on the thread that draws
the host's window.

![Run progress: the second of two nodes, arm_L, stopped at a line](images/run_progress.png)

After the bar is how long the run's nodes have taken so far, counted as
each node runs. Time paused between nodes or at a breakpoint is not
counted, and once the run is done it stays there beside **Done**. **Show
Run Time** in **Edit > Preferences > Running** turns it off.

None of this slows a build: the node's code is never traced, only looked
at from outside it about ten times a second. **Show Run Progress** in
**Edit > Preferences > Running** turns it off, and then none of it
happens at all.

When a node fails and stops the build, the editor plays its error sound
and, if another window is in front, flashes in the taskbar (or bounces in
the Dock) until you look at it. **Error Sound** in **Edit > Preferences > Running** turns the sound
off.

### Find Node

Press `/` over the graph to find nodes. Type any part of a node's name, and
the nodes that match are listed once you stop typing, ignoring case.

- `*` stands for anything: `arm*ctrl` finds `arm_L_ctrl` and `arm_R_ctrl`.
- Commas separate names: `arm, leg` finds either.
- A name with a `/` in it matches the whole path: `rig/*ctrl` finds the
  controls under `rig`.
- Nothing else is special. Dots, brackets and the like are matched as they
  are typed.

Pick a node in the list to select and frame it, or press `Enter` to select
and frame every node that matches. The Outliner's search box works the same
way.

### Mini map

![The mini map](images/mini_map.png)

The mini map in the bottom right corner shows the whole graph, the selected
nodes, and a rectangle for the part of the graph the view is showing.

- Click anywhere in the mini map to centre the view there, or drag in it to
  pan.
- Toggle it with **View > Toggle Mini Map** or `Ctrl+M`. The choice is
  remembered between sessions.

### Backdrops

A backdrop is a colored box with a title and a note, drawn behind a group of
nodes to label what that part of the graph does. It only changes how the
graph looks: it is not a node and it never runs.

- **Add one** with `C` or **Add Backdrop** in the right click menu. With
  nodes selected the backdrop is drawn around them, otherwise an empty one
  is added under the mouse.
- **Move it** by dragging its header, the title and note at the top. Every
  node inside it, and every backdrop wholly inside it, moves with it, and
  the whole move is one undo. Hold `Ctrl` while dragging to move the
  backdrop on its own. Hold `Shift`, or turn on grid snapping, to snap to
  the grid.
- **Put nodes in it or take them out** by dragging the nodes. A node
  belongs to a backdrop when its middle is inside it, so nothing has to be
  kept up to date when nodes are renamed, deleted or pasted.
- **Resize it** by dragging the bottom right corner.
- **Edit the title, note and color** by double clicking the header, or
  with **Edit Backdrop...** in its right click menu. The note is shown under
  the title at the top left, wrapped to the backdrop's width, and grows the
  header to fit. The right click menu also has a **Color** submenu, **Select
  Nodes Inside** and **Fit to Nodes Inside**. Backdrops take the same
  colors as layers: any color, shown in your Layer Color View.
- **Delete it** with `Del` while it is selected, or **Delete Backdrop** in
  its right click menu. The nodes inside it stay where they are.

Only the header and the resize corner take the mouse, so you can still
start a rubber band selection inside a backdrop.

Backdrops are saved in the top layer's meta data, next to the node
positions. Backdrops from referenced layers are shown too. Changing one
saves the change on the top layer and leaves the referenced layer as it
was. To edit a referenced layer's backdrops on that layer, use
[Meta Data mode](#meta-data-mode).

### Lines between nodes

- **Connect by dragging**: drag out of a plug and drop on another to
  connect them. The line does not have to land right on the plug: it
  snaps to the nearest plug that can take it within a few pixels on
  screen, at any zoom, and that plug is ringed in white while you drag so
  you can see where it will go. An output connects to an input and the
  other way round, an exec plug only to another node's exec plug, and an
  attribute only to an attribute. Locked nodes take nothing.
- **Straight or curved**: **View > Curved Connections** draws the graph's
  lines as curves that leave and meet each plug going across. The choice
  is saved with the graph, so everyone who opens it sees the same lines.
  It is also remembered in your preferences, and a graph that has not
  saved a choice of its own is drawn the way you last picked. With no
  preference, lines are straight.
- **Route a line through points**: double click a line to add a point
  there, then drag the point to bend the line around other nodes. A line
  can have as many points as you like, and the line passes through them in
  order. Hold `Shift`, or turn on grid snapping, to snap a point to the
  grid.
- **Points turn with the line**: on a curved line, each point is passed
  going right while the next point or plug is to the right of the one
  before, and going left once it is to the left, so the line runs
  smoothly through the point instead of looping back round it. A point
  only turns round once the things either side of it have crossed over,
  so it does not flicker back and forth while you drag.

- **Remove a point** by double clicking it, or select it and press `Del`.
  `Shift` click adds points to or takes them out of the selection.
- **Select points with a box**: dragging a selection box picks up the
  points inside it along with the nodes, with the same keys as nodes
  (`Ctrl+Shift` adds, `Shift` toggles, `Ctrl` takes away). `Del` then
  removes the points and nodes together, as one undo.
- **Break a connection** by right clicking its line, a point on it, or a
  plug, and picking **Break Connection**. On a plug it breaks every line
  on that plug. What the line came from is taken out and nothing is left
  in its place: an exec input or instance is cleared, and an attribute is
  left empty, keeping any other text it held around the reference. A
  connection made on a weaker layer is broken by making that layer the
  target first. Lines into a node's code come from its code, and are
  changed in the code editor.

Points are the same size on screen at any zoom, so they can still be told
apart from their line when you zoom out.

Points stay where you put them when nodes move. Like backdrops, they are
saved in the top layer's meta data, and points from referenced layers are
shown too. A line's points belong to that one connection, so if the
connection is removed and made again its points come back.

### Aligning nodes and points

Line up the selected nodes and the points on their lines, or space them
out evenly. Select them together with a box, or `Ctrl+Shift` click to add
to the selection, then pick a way from **Align** in the right click menu,
from the Align button on the toolbar, or with its shortcut. Each is one
step on the undo stack, nodes and points together.

| Action | Shortcut | What it does |
| :----- | :------: | :----------- |
| Align Left | `Shift+A` | Moves everything to the left most left edge. |
| Align Center | `Alt+Shift+S` | Lines everything up on a line down the middle of them all. |
| Align Right | `Shift+D` | Moves everything to the right most right edge. |
| Align Top | `Shift+W` | Moves everything to the top most top edge. |
| Align Middle | `Alt+Shift+W` | Lines everything up on a line across the middle of them all. |
| Align Bottom | `Shift+S` | Moves everything to the bottom most bottom edge. |
| Distribute Horizontally | `Alt+Shift+A` | Leaves the left and right most where they are and evens out the gaps between the rest. |
| Distribute Vertically | `Alt+Shift+D` | Leaves the top and bottom most where they are and evens out the gaps between the rest. |

A node is lined up by the box it is drawn in, and a point by its center.
Only top level nodes move: a child stays stacked under its parent.
**Align** is greyed out until there are two things selected, and the
distributes need three. The shortcuts only work while the graph has focus,
so typing in the code editor never moves anything, and they can be changed
in [Hotkeys](hotkeys.md#alignment).

Aligning a line's point with the nodes either side of it straightens the
line. For example, **Align Middle** on three nodes and the point between
two of them puts them all in a straight line.

The Align button sits on the toolbar just before **Select All**, with the
same menu. **Select All** (`Ctrl+A`) is the icon of two nodes in a dashed
box, and hovering it shows its shortcut.

### Laying out nodes

**Layout Nodes** (`Shift+L`) tidies the graph up by the order it runs in.
It arranges the selected top level nodes, or every one when none are
selected, as one undo:

- Each exec chain runs left to right, a column per node, in the order the
  nodes run. Builds from start points come first, as in the
  [Outliner](#outliner).
- Where a node runs more than one node after it, the one that runs first
  carries on along the same row and each of the others starts a row of its
  own below, laid out the same way.
- Nodes on no chain get a row each, below the chains.
- Each column is as wide as its widest node and each row as tall as its
  tallest, children stacked under a node included, so nothing overlaps.
- The nodes start from the top left of where they were, so the layout
  stays in the same part of the graph. With grid snapping on, they land on
  the grid.
- A backdrop with nodes being laid out in it is fitted around them again
  afterwards, so they stay in it.

It is in the **Graph** menu, the right click menu of selected nodes, and
the right click menu of empty space when nothing is selected. Locked nodes
are left where they are.

### Animate Nodes

Nodes no longer slide open when a parent is expanded. Every child is
animated separately, so a node with hundreds of children opens noticeably
slower that way. The **Animate Nodes** action turns the animation back on.
It is listed under **Graph** in [Hotkeys](hotkeys.md#graph),
where you can give it a shortcut, and the choice is remembered between
sessions.

### Deleting and pasting nodes

`Del` removes the selected node from the target layer. If no other layer has
an opinion on the deleted node's path, its descendants are removed with it,
so nothing is left behind as an implied "ghost" node. If another layer does
provide the node, the node from that layer shows through, as you would
expect from [layering](#layers). `Shift+Del` deletes the node and all of its
descendants.

Pasting nodes (`Ctrl+V`) is a single step on the undo stack however many
nodes are pasted.

The world node (`/`) can be copied too: double click a layer in the Layer
Manager to select it, then `Ctrl+C`. Pasting it into another graph or onto
another layer does not make a new node, as a graph has only one world
node. Its attributes are set on the target layer's world node, taking the
place of any of the same name and leaving the others, and its code and
comment, when it has them, take the place of the world node's own. It is
one step on the undo stack. Cutting the world node copies it and leaves it
where it is.

### Pushing positions to a lower layer

Moving a node always saves where it is on the top layer, so a layer below
keeps the layout it had when it was last the top, or none. To give a lower
layer the layout you see, make it the target layer, select the nodes and
pick **Push Positions to Target Layer** from the right click menu. It
writes where the selected top level nodes are now onto the target layer,
as one undo, and nothing moves. It is greyed out while the top layer is
the target, as that is where positions go already.

### Meta Data mode

A node's position, whether it is collapsed, and [backdrops](#backdrops)
are meta data, kept by each layer for itself; the graph shows the
strongest layer's. Normally they are all edited on the top layer. **Meta
Data Mode** edits them on the target layer instead, to lay out or tidy a
lower layer without touching the layers above it.

- Turn it on with the tag button after **Raw**, **Resolved** and
  **Cached** on the toolbar, which turns violet while it is on, in the
  **View** menu, or from a layer's right click menu in the Layer Manager,
  which also makes that layer the target. Each tab has its own, and it is
  off when a graph opens.
- While it is on, the graph, the Layer Manager and the Outliner are
  outlined in violet, and a pill at the bottom left of the graph names the
  mode and the layer being written to.
- Moving, collapsing and expanding nodes writes to the target layer's own
  meta data. A stronger layer's position for a node still wins, as it does
  when the graph is built, so the node stays where that layer has it.
- Adding, moving, resizing, renaming, recoloring and deleting backdrops
  edits the target layer's. Deleting one a lower layer made hides it from
  the target layer up.
- The Layer Manager underlines the layers with meta data of their own for
  the selected nodes and backdrops, rather than the layers with the nodes,
  so you can see where a backdrop lives.
- The graph takes the keyboard as soon as the mouse is on it or scrolls
  it, so after picking a layer in the Layer Manager, `Del` works on the
  selection straight away, without clicking a node again. Not while you
  are typing in a field.
- `Del`, or **Remove Meta Data from Target Layer** on the node menu, takes
  the selected nodes' positions and collapse states off the target layer,
  and `Del` the selected backdrops' copies on it. The nodes and backdrops
  are not deleted, and the graph shows the next strongest layer's. The recursive delete takes off the meta data of the nodes under
  them too.
- A layer's right click menu has a **Meta Data** menu, each item one undo:
    - **Localize Selected** puts what the graph shows of the selected
      nodes' positions and collapse states, and the selected backdrops,
      onto that layer, where it has none of its own or its own differs.
    - **Remove Selected** takes the selected nodes' positions and collapse
      states and the selected backdrops off that layer.
    - **Remove All** takes all of its meta data off.

    To move a backdrop or a layout from one layer to another, Localize
    Selected on the layer it goes to, then Remove Selected on the one it
    came from. They work only in Meta Data mode, and are greyed out
    otherwise.
- A layer with a meta data edit is marked unsaved like any other edit,
  with its `*` and stripes, in either mode. Everything can be undone.

## Code Editor

The code editor shows the compute of the selected node. It is read only
until you **double click** into it. Accept your edit with `Ctrl+Enter`, the
numpad `Enter`, or by clicking off the code, and cancel it with `Esc`.

The shortcuts below only apply while the code editor has focus, so for
example `Ctrl+D` expands the selection in the code editor but duplicates the
selected node in the graph. While the code editor, or one of its find
fields, has focus the main window's shortcuts are kept from what you type,
so `Q`, `W` and `E` type rather than change the view and `Ctrl+S` does not
save the layer. Their menu entries still work: **Edit > Preferences** opens
while you type. Where the code editor has its own shortcut on the same
key, such as `Ctrl+=` for its font size, its own one is used. All of these can be rebound in the
[Hotkeys](hotkeys.md#code-editor), and most are also on the code
editor's right click menu, with the line commands under **Line**.

| Action | Shortcut | Notes |
| :----- | :------: | :---- |
| Find In Code | `Ctrl+F` | Opens the find panel, filled in with the selected text |
| Replace In Code | `Ctrl+H` | Opens the find panel with the replace row showing |
| Find Next / Find Previous | `F3` / `Shift+F3` | Wraps around at either end |
| Go To Line | `Ctrl+G` | |
| Duplicate Line | `Ctrl+Shift+D` | Copies the selected line(s) below |
| Move Line Up / Down | `Alt+Up` / `Alt+Down` | |
| Delete Line | `Ctrl+Shift+K` | |
| Expand Selection | `Ctrl+D` | The word under the cursor, then the line, then everything |
| Fold / Unfold Block | `Ctrl+Shift+[` / `Ctrl+Shift+]` | See [Folding](#folding) |
| Fold All / Unfold All | `Ctrl+K, Ctrl+0` / `Ctrl+K, Ctrl+J` | |
| Complete Word | `Ctrl+Space` | See [Completion](#completion) |
| Go to a token's node | `Ctrl+click` | See [Following tokens](#following-tokens) |
| Indent / Un-Indent Line | `Tab` / `Shift+Tab` | Works on several lines at once |
| Comment Line | `Ctrl+/` | |
| Execute Selection Locally | `Shift+Return` | |
| Execute Selection Globally | `Ctrl+Shift+Return` | |
| Copy Resolved Code | `Ctrl+Shift+C` | |

!!! note "Two kinds of find"
    `Ctrl+F` in the code editor searches the compute you are looking at.
    `Ctrl+F` anywhere else opens the graph wide **Find and Replace**, which
    searches node attributes across the whole stage.

### Find and replace

![Find and replace in the code editor](images/code_editor_find.png)

The find panel floats over the top right corner of the code, so the code
never moves when it opens.

- Type in the **Find** field and every match is highlighted, with the
  current match in a stronger colour. The counter shows which match you are
  on (`3 of 3`), or `bad pattern` when a regular expression is not valid.
- `Enter` and `Shift+Enter` in the field, `F3` and `Shift+F3`, or the arrow
  buttons step through the matches.
- The three toggles inside the field are **regular expression** (`.*`),
  **whole word** (`ab`) and **match case** (`Aa`).
- The chevron on the left shows the replace row. **Replace** replaces the
  current match and moves on to the next one; **All** replaces every match
  in one undoable step. Replacing needs the editor to be in editing mode;
  while it is read only the panel says *double click to edit*.
- `Esc` closes the panel.

### Go to line

![Go to line](images/code_editor_goto_line.png)

`Ctrl+G` drops a small field from the top of the editor. The view scrolls to
the line as you type, `Enter` goes there, and `Esc` puts the cursor back
where it was before you started.

### Highlighting

![Word and bracket highlighting](images/code_editor_highlight.png)

Every use of the word under the cursor is highlighted, and so is the bracket
next to the cursor together with its partner. A bracket without a partner is
drawn in a warning colour.

Syntax colouring applies to every match on a line, so a line with several
tokens or strings has all of them coloured, not only the first.

Strings and comments are found by reading each line from the left, the way
Python does, so a `#` inside a string is part of the string and a quote
inside a comment is part of the comment. A triple quoted string, such as a
docstring, stays coloured on every line it spans.

### Auto-pairing

While you edit, brackets and quotes come in pairs:

- Typing `(`, `[`, `{`, `"` or `'` adds the closing character after the
  cursor, so typing `${` gives `${}` with the cursor inside.
- Typing a closing character that is already right after the cursor steps
  over it rather than adding a second one, so typing the closer yourself
  out of habit does no harm.
- With text selected, typing an opening bracket or a quote wraps the
  selection in the pair, and the text stays selected.
- A quote typed straight after a letter or digit, or before one, is just
  typed, so apostrophes and string prefixes such as `f'` work as usual.
  Typing `"""` gives exactly three quotes.
- Keyboard layouts that type `[` and `{` with `AltGr` pair them too.
- Accepting a token completion inside `${}` does not leave a spare `}`
  behind.

### Folding

A line that opens an indented block, such as a `def`, a `class`, an `if` or
a `for`, has a small arrow in the gutter next to its line number. Click the
arrow, or anywhere on that line's number, to fold the block away behind the
line, which then ends in a `...` marker. Click it again to show the block.
Blank lines after a block stay on show.

- `Ctrl+Shift+[` folds the block the cursor is in, and `Ctrl+Shift+]`
  unfolds the folded line the cursor is on.
- `Ctrl+K, Ctrl+0` folds every outermost block, and `Ctrl+K, Ctrl+J` shows
  everything again.
- The same commands are under **Folding** in the right click menu.

Folding only changes what is on show. The folded lines are still part of
the code, so they are saved and run as usual, and copying across a fold
copies them too. Folding works while the code is read only, and what is
folded stays folded when you double click to edit. Editing a folded line,
or moving the cursor into a fold, for example with find or go to line,
opens it. Selecting another node, or the code changing, shows everything
again.

### Line breakpoints and skipped lines

Click the margin beside a line number to put a breakpoint on that line,
a red dot: the node stops there when it runs. `Shift+click` skips the
line instead, an orange bar: it is left out when the node runs. Right
click a line number for a menu with both, named for the line, and to
clear every line point on the node. A breakpoint on a line with nothing
to run, such as a blank one, is a red ring, and the node stops at the
next line with code.

![Stopped at the breakpoint on line 3, with another on line 5](images/line_breakpoint.png)

Stopped at a line, the build buttons carry on from there: **Step** runs
that line and stops at the next, **Step Into** goes into the function it
calls, and **Step Out** runs the rest of the function or node and stops
after it. **Window > Variables** shows the values the code can see where
it stopped. **Ignore Breakpoints** runs straight through them, line ones
too.

![Window > Variables, stopped at line 3 of /arm_L](images/variables_view.png)

Type an expression in the field under the values, such as `len(joints)`,
and press `Enter` to work it out where the code is stopped.

### Dropping files

While you edit, drop a file from your file browser into the code to write
a `${contents::}` token for it where it lands, such as
`${contents::D:/scripts/setup.py}`. The compute then reads the file each
time it runs, so it keeps up as the file changes. Hold `Ctrl` as you drop
to write the text in the file instead. Dropping several files writes one
line for each. Dropped text is inserted as usual.

The token holds the file's full path. To keep a graph portable, you can
change it to a path relative to the layer, as in
`${contents::${file::setup.py}}`; see [Tokens](#tokens).

### Following tokens

![Hovering a token shows its value](images/code_editor_token_hover.png)

In Raw View (`Q`), where the code shows its `${}` tokens, the tokens can be
inspected and followed:

- **Hover** a token that reads an attribute, such as `${/settings.out_dir}`
  or a local `${suffix}`, to see the value it resolves to in a tooltip. If
  the token names a node that does not exist, the tooltip says so instead.
  `${file::}`, `${contents::}`, `${path::}` and tokens added by plugins are
  never resolved by hovering, because resolving them reads files or runs
  plugin code.
- **`Ctrl+click`** a token that reads an attribute of another node to select
  that node in the graph and frame it. While `Ctrl` is held, the mouse
  pointer turns into a pointing hand over a token you can follow. A token
  that reads the node's own attribute stays where it is, and a token naming
  a node that does not exist logs a warning.

`Ctrl+click` does nothing while you are editing the code, so it can never
take you to another node, and accept your edit on the way, by accident.

### Completion

![Completing names from an imported module](images/completion_modules.png)

`Ctrl+Space` offers completions for the word in front of the cursor. Use the
arrow keys to choose one and `Enter` or `Tab` to insert it; `Esc` closes the
list. With **Code Editor Autocomplete** on, the list also appears by itself
once you have typed two characters of a word and paused, or straight away
after a `.`. While it is open, typing more of the word narrows it, and it
shows up to 12 names at a time.

Completions come from six sources:

| Source | What it offers |
| :----- | :------------- |
| Python Builtins | Python's keywords and builtins, such as `return` and `enumerate`. |
| Imported Modules | Names inside the modules this compute imports, and inside the modules the world node (`/`) imports, since every compute can use those: `os.pa` offers `os.path`, and `os.path.jo` offers `os.path.join`. Aliases such as `import numpy as np` are understood. Only modules named on import lines are looked at, and a module that fails to import is skipped. |
| Node Attributes And Tokens | The node's attributes written as `name`, `self.name` and `${name}`; the names nxt gives every compute, `STAGE`, `self`, `w`, `execute`, `nxt_path`, `ExitNode`, `ExitGraph` and `types` (`nxt_path.` looks inside it); the token prefixes nxt knows about, including any added by plugins: `${file::`, `${filelist::`, `${path::` and so on; and [node paths](#node-paths-and-their-attributes) inside `${/`. |
| Words In This Compute | Words already written in the compute, which catches your own variable names. |
| Host Modules | The modules the host application already has loaded, under the names scripts usually give them, so they complete before any import line is written: `cmds`, `mc`, `mel`, `om`, `oma`, `omui`, `omr` and `pm` in Maya, `unreal` in Unreal, `bpy` in Blender, `pyfbsdk` in MotionBuilder and `pymxs` in 3ds Max. Only modules the host has already loaded are offered; nothing is imported for them. In the standalone editor there are none. |
| Python Analysis (jedi) | Optional. Uses [jedi](https://github.com/davidhalter/jedi) to work out what a name is, so that after a dot it can complete what a call returns or what a variable holds. See [Python analysis with jedi](#python-analysis-with-jedi). |

![Completing tokens](images/completion_tokens.png)

#### Node paths and their attributes

![Completing another node's attributes](images/completion_node_attrs.png)

Inside a token that starts with `${/`, completion offers the paths of the
nodes in the graph (`${/settings`, `${/export/report`). Once a node path is
followed by a dot, it offers that node's attributes as whole tokens, so
choosing one writes `${/settings.out_dir}` complete with its closing brace.

Attribute values in the Property Editor complete tokens the same way; see
[Completing paths and tokens](#completing-paths-and-tokens).

#### Python analysis with jedi

![jedi completing a string's methods](images/completion_jedi.png)

The other sources read names: they can complete `os.path.jo` because `os`
is imported, but not what `os.path.join(...)` returns. jedi analyses the
code, so after `path = os.path.join(out_dir, name)` it knows `path` is a
string and offers `path.split` and `path.splitlines`.

- It is optional. Install it from **Edit > Preferences > Optional Components**, in
  any host, or with `pip install nxt-editor[completion]` (see
  [Optional Components](optional_components.md)). Without it, **Python
  Analysis (jedi)** in the menu offers to install it. Once installed it
  is used straight away, with no restart.
- It is only asked after a dot. Bare names still come from the other
  sources, so switching one of those off keeps its names out of the list.
- It is asked once typing pauses, or straight away with `Ctrl+Space`, and
  works in the background, so typing never waits for it. Its names join the
  list when it answers, if the cursor is still where it was asked. The
  answer is kept while you type more of the same name.
- The first time it reads a library it takes a moment longer, as it saves
  what it learned for next time.
- It sees the world node's imports and the names nxt gives every compute.
  `${}` tokens are read as plain strings, so a compute full of tokens can
  still be analysed.
- jedi is loaded the first time it is needed, not when the editor starts,
  and keeps its cache in the nxt user directory.

#### STAGE and self after a build

Before the graph has run there is nothing to offer after `STAGE.`, and
`self.` only offers the node's attributes. Once it has run, both complete on
what the build left behind: `STAGE.` on whatever the graph stored on the
stage (`STAGE.rig`, then `STAGE.rig.build_guides`), and `self.` on the node
being edited as it ran. This needs **Node Attributes And Tokens** switched
on, and works with or without jedi. Nothing is run to complete: a property
is listed, but its value is not looked inside, and the names come from what
is stored on each object rather than from its `__dir__` or `__getattr__`.
At most 2000 names that match what you typed are offered, and nothing is
offered while a node is running.

#### Autocomplete options

![Autocomplete, in the code editor's right-click menu](images/options_autocomplete.png)

**Autocomplete**, in the code editor's right-click menu, holds the
completion switches, which are in **Edit > Preferences > Code Editor**
too. They are all on by
default and remembered between sessions, and a change applies straight away,
even to a list that is already open.

- **Code Editor Autocomplete**: offer completions while you type. When it is
  off, completions only appear when you press `Ctrl+Space`.
- **Python Builtins**, **Imported Modules**, **Node Attributes And Tokens**,
  **Words In This Compute**, **Host Modules** and **Python Analysis (jedi)**:
  the sources described above.

## Layer Manager

The Layer Manager lists the layers of the open graph: the top layer and,
nested under it, the layers it references. Click a layer's arrow to open
or close it, or hold `Shift` to open or close every layer under it too, as
in the [Outliner](#outliner). Right click a layer for its menu.

A layer with unsaved changes has a `*` after its name and is striped, in
shades of its own color: lighter stripes on a bright layer, darker ones on
a deep one, so its name always reads over them. The target layer's whole
row is filled with its color.

![The layer menu](images/layer_menu.png)

Two items on this menu change what a layer pulls in from disk:
**Edit References...** and **Reload Source...**.

### Layer toggles

![The toggles in the Layer Manager](images/layer_columns.png)

Each row ends in five toggles, drawn as icons. A toggle that is on sits on
a chip of the layer's color; one that is off is a dim outline. Hover over
an icon for a tooltip that says what a click does and what the toggle
means. Click an icon to toggle it; mute, solo and lock can be undone.

| Icon | Off | On | What it does |
|------|-----|----|--------------|
| Stack of layers | Outline | Filled, on a chip | Picks the display layer: the graph shows the comp of that layer and the layers under it. Click another layer's stack to display from it. |
| Speaker | Sounding | Crossed out, on a chip | **Mute**: a muted layer is left out of the comp and builds. |
| Headphones | Outline | Filled, on a chip | **Solo**: while any layer is soloed, only soloed layers are comped. |
| Padlock | Open | Shut, on a chip | **Lock**: a locked layer cannot be edited or made the target layer. |
| Eye | Open | Struck through, on a chip | **Hide** the layer's nodes in the graph. See below. |

The layer's name shows some of this too: a muted layer is outlined with a
dashed line, and a soloed layer has a round swatch and a bold name.

### Hiding a layer in the graph

![The eye in the Layer Manager](images/layer_eye.png)

The eye at the end of each row hides that layer's nodes in the graph, for
example a library layer of nodes that are only there to be instanced. Click
it again, or use **Show In Graph** on the layer's menu, to bring them back.

- Only what that layer alone has is hidden, a node at a time: a node goes
  when every layer with an opinion on it is hidden, along with the lines to
  and from it, and the backdrops only hidden layers draw. A node that a
  layer still showing also has an opinion on stays in view, and so does a
  parent while anything under it is showing. So hiding a layer that adds
  steps under a shared node such as `/load` hides just those steps.
- A hidden child takes no room: the children under the same parent close
  up, and open up again when it is shown. A node made by an instance goes
  with the node it is under, so an instance that is showing shows what it
  brings, whichever layer that comes from.
- It is a way of looking at the graph. The layer still composites and
  runs, which is the difference from **Mute**, and its nodes are still in
  the Outliner.
- Only what is showing can be selected in the graph: **Select All** and a
  box leave hidden nodes, and points on hidden lines, out, and hiding a
  layer takes its nodes out of the selection. Copy and delete only reach
  what you can see.
- A node you make, paste, duplicate or instance on a hidden target layer
  would vanish as it was made, so the layer is shown again and the graph
  says so in its bottom left corner.
- Framing leaves hidden nodes out. When everything there is to frame is
  hidden, for example a node picked in the Outliner, the graph stays where
  it is and says the node is on a hidden layer. Show the layer to see it.
  **Go to Source** and **Go to Target** on a line, in the graph or the
  Instance View, do the same.
- Lines to and from a hidden node are hidden whatever the line toggles
  say, exec lines included.
- It is remembered for you, per graph. It is not saved in the layer and
  does not mark anything unsaved. Saving the graph to a new file keeps it,
  a reference you remove is forgotten, and two tabs on the same graph each
  keep their own.

### Reference Editor

**Edit References...** opens the Reference Editor on that layer.

Opening a graph with references that cannot be found or opened shows a
notice listing them (**Show Details...**), with **Edit References...** to
open the Reference Editor on the first layer holding one. The notice does
not hold anything up, so you can look at the graph first or close it with
**Ignore**. References that are not found are kept as written, in case they
resolve on another machine.

A graph saved by a newer version of nxt, or one referencing such a file, is
not opened straight away. The editor says which version saved it and asks
first. **Open Anyway** opens it, but anything this version does not
understand is left out, and saving writes the file without it, so updating
nxt is the safe way to open it. From Python, open one inside
`nxt_io.allow_newer_files()`.

![The Reference Editor](images/reference_editor.png)

- **Layer** picks which layer's references you are editing. Only layers that
  are open in this graph and not locked can be edited.
- **The list** holds that layer's references in stack order: a reference
  higher in the list is stronger than the ones below it. Drag a row, or use
  the up and down arrow buttons, to change the order.
- **The field under the list** edits the selected reference. What you type
  is stored exactly as written, so a path with an environment variable in
  it, a path relative to the layer, or a path under one of your
  [file roots](#how-references-are-found) keeps working on other machines.
  The folder button next to the field picks a file with a file browser
  instead. A picked file that sits next to the layer, or in a folder below
  it, is stored relative to the layer; one under a file root is stored
  relative to that root, unless an earlier root holds a file of the same
  name; one in a folder that an [env file](extensions.md#env-files) variable
  names is stored from that variable, as `$PROJECT_GRAPHS/rig.nxt`; anything
  else is stored as a full path. A relative path is looked for under your
  file roots before the
  layer's folder, so check the resolved view if a root might hold a file of
  the same name.
- **+** adds an empty row and puts the cursor in the field, ready to type.
  An empty row that is never filled in is dropped. **-** removes the
  selected reference.
- **The resolved toggle** next to the layer picker switches every row
  between the path as stored and where it resolves to on this machine.
  Resolved paths are only for looking: they cannot be edited, so this
  machine's answer is never written into the layer.
- **Missing references** are drawn in red and counted
  (`1 could not be found`). They are kept exactly as written, in case they
  resolve on another machine. Hover over a row to see where nxt looked.

![Typing a reference that uses an environment variable](images/reference_editor_typed.png)

Pressing `Enter` in the field does not close the dialog. **OK** applies the
change to the open graph: the referenced layers are reloaded, the graph is
composited again, and the layer is marked unsaved. Nothing is written to
disk until you save the layer. Applying is one step on the undo stack, and
pressing **OK** with nothing changed does nothing at all.

### Reload Source

**Reload Source...** reads a layer from disk again, for example when
somebody else has saved a file your graph is built on. It is on every
layer's right click menu, and in the **File** menu next to **Save Layer**,
where it acts on the target layer.

![Reload Source](images/reload_source.png)

A layer is rarely just one file, so the dialog lists the layer and every
layer it references, as deep as they go, indented to show which layer
references which. Every row starts checked; uncheck the files you do not
want read again, or use the **Uncheck All** / **Check All** toggle. A file
referenced from several places is listed once. Rows with unsaved changes say
so, because reloading them throws those changes away.

**Reload Checked** reads the checked files again and composites the graph.
If a file now references something different, the layer stack follows it:
layers can appear, disappear or change order. Reloading is one step on the
undo stack, and undoing it puts back exactly what each layer held before,
without reading the files again.

### Files changed on disk

The editor notes when each layer file was last read or written. If
something else changes a file after that, a version control update for
example, saving that layer asks first: **Overwrite** writes the graph over
the changes on disk, **Reload...** opens Reload Source instead, and
**Cancel** leaves the file alone.

When you come back to the editor from another window, it also offers to
reload the current graph's files that have changed. **Keep Mine** is
remembered until the file changes again. Turn this off with **Notice Files Changed on Disk** in **Edit > Preferences >
Editing**; saving over a changed file still asks.

## Build View

![The build view](images/build_view_find.png)

The Build View lists the nodes that will run, in execution order, from the
start point chosen in the drop down. Next to the drop down are buttons to
find the selected node, run the build, step through it, stop it and
restart it.

- **Find the selected node** (the magnifier) scrolls the build so the node
  selected in the graph is at the top of the list, and marks its row. A
  selected node is not always part of the build: it may be disabled,
  outside the start point's branch, or not executable at all. In that case
  the Output Log says the node is not in the build, and the editor dings.
- The node selected, here or anywhere else, has an amber edge, and the
  node under the mouse a white one. Only the node's name is outlined, not
  the break and skip boxes beside it, and the node that runs next stays
  red.
- The build stays current as you edit. Enabling or disabling a node,
  changing a start point, exec input, child order, instance path or parent,
  and renaming or deleting a node all update the list straight away.
- If the graph has changed since the last run in a way the cached runtime
  does not know about (a node was moved, renamed or deleted), the cache is
  cleared and rebuilt when the build is set up, before anything runs, and
  the Output Log says so.

## Batch Build

**Execute > Batch Build...** builds a list of graphs one after another
and saves what each one built.

![Batch Build](images/batch_build.png)

Inside Maya each ticked graph is built in a **new scene**, in the Maya
session the editor is open in, and the scene is saved as Maya ASCII under
the graph's name in the folder you choose: `biped.nxt` becomes
`biped.ma`. Nothing is launched and nothing is sent anywhere, so the
graphs run with the plug-ins, paths and environment variables the session
already has. Blender works the same way with `.blend` files, and Unreal
with levels: each graph is built in a new level, saved as an asset in a
folder of the project's content.

- **+** adds graphs, every graph in a folder, or the graphs open in the
  editor, and graph files or folders can be dropped on the list. Drag
  them to change the order they are built in, and untick the ones to
  leave out this time. **-** or `Delete` takes the selected ones off.
- Right click a graph to **Open Graph** in the editor (or double click
  it), **Copy Error** of one that failed, or **Tick Only the Failed** to
  build just those again after fixing them.
- **Save scenes to** is the folder for every scene, made if it is not
  there. `~` and environment variables in it are expanded, and it has to
  be a whole path. Left empty it is `nxt_builds` in your home folder. A scene already there under the
  same name is replaced. Two graphs of the batch with the same file name
  get the name of their folder in front: `hero_rig.ma`, `horse_rig.ma`.
  In Unreal it is **Save levels to**, a content folder such as
  `/Game/nxt_builds`, the default; **Show** finds the levels in the
  Content Browser. Each host keeps its own folder.
- **Build** starts with the first ticked graph. Each row then says how its
  build went: how long it took and the scene it saved, or what failed,
  with the whole error in the row's tooltip and in the Output Log. A
  graph that fails does not stop the ones after it. **Stop** ends the
  batch once the graph being built is done.

The scene that is open is closed for the first build. If it has unsaved
changes the editor asks before going on.

The host is busy while a batch runs, as it is while one graph executes,
and only **Stop** takes a click until it is over.
To build without a host's interface at all, see
[Running Graphs Headless](headless.md).

In nxt on its own the ticked graphs are executed in turn, with the same
results in each row, and nothing is saved.

From a script the same is, wherever `nxt_editor` can be imported:

```python
from nxt_editor import batch_build
results = batch_build.build_graphs(['biped.nxt', 'wing.nxt'], 'D:/builds')
for result in results:
    print(result.graph, result.built, result.scene, result.error)
```

Each host is a small class in `nxt_editor/integration/hosts.py`: its
selection, and its scene: whether the open one has unsaved changes, a new
one, and saving it to a path. Add one there for a host of your own.

## Outliner

The Outliner lists the graph's nodes as a tree. It is off until you turn it
on from **Window > Outliner**.

- Root nodes are grouped by the build that runs them. Each start point
  has a **Build from** section listing the roots that run from it, in
  order, following exec connections. A root two builds reach is listed
  under the first. Everything no start point leads to is under **Not in a
  build**.
- Each node's children sit under it in their child order. Closed branches
  stay closed as you edit.
- A row is filled with the color of the layer with the strongest opinion
  on the node, and each weaker layer with an opinion adds a chip of its
  color at the right end, as on the node in the graph.
- The search box at the top finds nodes at any depth by their name, the
  same way as [Find Node](#find-node). Matching rows are bold, the nodes
  above them stay so you can see where they are, and `Enter` frames the
  first match.
- Text is white, as on the node in the graph, and a disabled node's is
  faded and in italics. A proxy node's row is striped, as its title is
  in the graph. Hovering a row outlines it in white and selecting
  it outlines it in amber, the row's color staying as it is.
- Start, break and skip points show before the name as they do on the
  node in the graph: the start icon, a red square for a breakpoint and an
  orange bar for a skip point.
- Selecting rows selects the nodes in the graph, and selecting nodes in the
  graph selects their rows.
- Rows work like their nodes in the graph. The node hotkeys work while
  the Outliner has focus (`D` to disable, `N` to add, `Del` to delete, `S`
  for a start point, `F` to frame and so on), and a right click gives the
  graph's node menu, with **Frame in Graph** at the top. `I` isolates the
  selected nodes in the graph, see [Moving around](#moving-around). Double click a
  row, or click its arrow, to collapse or expand its node, hold `Shift` to
  do the same to everything below it, and `Ctrl` double click, or `F2`, to rename it
  right there in the row.
- `Shift` click a group's arrow, or `Shift` double click its heading, to
  collapse every node in that build, or in **Not in a build**. When they
  all are, it expands them all. A plain click on the arrow only opens or
  closes the group.
- Drag rows onto another row to parent their nodes to its node, or drag
  them below the rows or onto a group's heading to unparent them, as one
  undo. The row they would go under is outlined in amber while you drag,
  and the whole list with a dashed amber line when they would go to the
  top of the hierarchy. A node cannot be dropped onto itself or anything
  below it, or where it already is. Dragging a node and its child together
  only moves the node, the child going with it.
- Right click below the rows for the graph's menu for empty space, to add
  or paste a node at the top of the hierarchy. It lands in the middle of
  the graph's view.
- Letters are hotkeys here, so typing does not jump between rows. Use the
  search box to find a node.

## Instance View

The Instance View shows a node's instance connections and nothing else.
Turn it on from **Window > Instance View**.

- It shows what the node instances from, back to the first source, on the
  left, and every node that instances it, and those that instance them, on
  the right, joined by the graph's instance lines. Nodes that only share a
  source with it are left out.
- Nodes are grey cards so they can be told from the graph at a glance. The
  layer colors are in a strip along the top: the strongest layer's across
  it, and a chip for each weaker one at its right end, as on the node in
  the graph. Each card shows the node's name and path.
- The node the view is drawn from has a target at the end of its name, the
  same target as on **Follow Selection**, and a light edge. It moves to
  whichever node you show, from the graph, the Outliner, **Show Selected**
  or a double click in the view.
- **Follow Selection** shows whichever node is selected in the graph or the
  Outliner. With it off, select a node and press **Show Selected**. Double
  click a node in the view to show its connections instead.
- **Sync Selection** selects the nodes you pick in the Instance View in the
  graph and the Outliner too. Both toggles are remembered.
- Scroll to zoom, drag with the middle mouse button to pan, drag to box
  select, and press `F` to frame everything.

## AI Assistant

The AI Assistant is a panel for chatting with Claude, OpenAI, Grok or a local
model about the open graph. It can look over the graph, explain it, change it
and test its changes, and it shows each step it takes as it works.

It is off until it is turned on in **Edit > Preferences > AI Assistant**. Once it is on,
**Window > AI Assistant** opens the panel. Nothing is sent to a provider until
you ask it something.

### The parts of the panel

1. **Provider and model.** Who answers, and which of their models. The line
   under them says which sign in or key is being used. **Settings** opens
   **Edit > Preferences > AI Assistant**.
2. **Chats.** Every chat is kept, so **New Chat** does not lose the last
   one. Click a chat to go back to it and carry on. Right click a chat to
   **Pin** it to the top or **Delete** it. Pinned chats are listed first,
   then the rest, most recent first. Chats are saved in the editor's prefs
   folder, on this computer only.
3. **The conversation.** Your messages and the replies, each with the time
   it was sent, and the day wherever it changes. Each reply lists the steps
   it took, with a dot for each kind: blue for looking, purple for selecting
   nodes to show you, green for changing the graph, orange for running code,
   and a red cross for a step that could not be done. Changes it made are
   listed in a green box under the reply.

    Anything in the chat that names a place is a link. A node path
    selects the node and frames it in the graph, opening any collapsed node
    it is under. An attribute, as `/node.attr`, does the same and selects
    the attribute in the Property Editor. A `.nxt` file opens in the
    editor; other files and folders open as your system opens them. Only
    nodes and attributes in the open graph, and files that are there, are
    links.

    While a reply comes in, the chat stays where you scroll it. Scroll
    back to the bottom and it follows the reply again.
4. **Apply Code** and **Copy Code** show when a reply has a block of code.
   **Apply Code** puts it in the selected node, and undo puts the old code
   back. **Copy Code** copies it.
5. **The message box.** `Ctrl+Enter` sends. While a reply is coming,
   **Send** becomes **Stop**. To show it a picture, such as a screenshot
   of the graph, an error or a rig, paste it with `Ctrl+V`, drop a picture
   file on the box, or click **Picture**. Pictures wait above the box as
   thumbnails until you send; click one to take it off. They show in your
   message, are kept with the chat, and are deleted with it. Every
   provider is sent them; a local model reads them only if it is one that
   can.
6. **What it may do.** These toggles are remembered:
    - **Selection** sends the selected nodes, their attributes and code with
      your message.
    - **Edit graph** lets it make, change and delete nodes, hierarchies,
      code, attributes and layers, and write the comments on nodes and on
      attributes. All the changes in one reply are one undo step, so
      `Ctrl+Z` takes them back.
    - **Run code** lets it run nodes, builds and snippets of Python, in the
      editor or in the host such as Maya, to test its work and read what
      they print. It is off until you turn it on, and shows orange when on.

### Signing in

**Edit > Preferences > AI Assistant > Providers** has a section for each provider.
Its header says how it is set up, such as *Signed in · opus* or *Not set
up*, and *Problem* in red when something went wrong (rest the mouse on it
for what). Click a header, or press Space or Enter on it, to open or close
it; the provider asked first is marked *Default* and starts open. With
several open the list scrolls, and the window is never taller than the
screen.


- **Claude** uses the Claude Code app's sign in, so any Claude plan works
  and the editor never sees the account's token. **Sign in with Claude
  Code** (or **Switch Account**) runs Claude Code's own sign in in the
  browser. Claude Code needs to be installed for this.
- **OpenAI** can sign in with a ChatGPT plan, and **Grok** with SuperGrok.
- Each can use an **API key** instead, or the usual environment variable
  (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `XAI_API_KEY`).
- **Local Model** points at a server on this computer or the network:
  Ollama, LM Studio, llama.cpp, vLLM or Jan. **Find** looks for one that is
  running.

**Ask ... first** picks the provider the panel starts with, and **Check**
asks a provider for its models. Keys and sign ins are kept in the operating
system's secure store.

### How it works with the graph

The assistant uses tools to look at the graph rather than guessing: it can
look over the layers and nodes, list a hierarchy, read a node's attributes
and code, search, check the build order, find problems and read the Output
Log. With **Edit graph** on it can change the graph, and with **Run code** on
it can run what it changed and read the output.

With a Claude sign in, the tools are served to Claude Code by the editor's
own MCP server, which only listens on this computer and takes a new key for
every reply. The other providers use the same tools through their own tool
calling. A model that can not use tools answers without them, and changes
the graph with a block of changes the editor applies instead.

### Reading code and imports

The assistant can read code on this computer. The open graph's folder is
free to read. Before it reads anywhere else it asks, with its reason:

- **Allow** lets it read that folder for the rest of the chat.
- **Always allow** lets it read the folder in every chat, and remembers it
  in **Memory** with what the folder holds, so later chats know to look
  there.
- **Deny** says no, and it does not ask again in that reply.

It can also inspect the modules a graph imports: where each one is found,
what functions and classes it has and their arguments, or one of them in
full. Modules are read as source, without being imported, so their code is
not run. A module that is already imported, such as `maya.cmds` in Maya, is
looked at as it is.

### Memory

Ask the assistant to remember something, such as how you name controls, and
it saves a short note. Notes are sent at the start of every chat.
**Edit > Preferences > AI Assistant > Memory** lists them, and the folders it can
always read with what each one holds. Double click a note, or what a folder
holds, to change it; **Remove** takes it away, and **Add Note** and **Add
Folder...** add your own.

## Property Editor, History View, Output Log and Workflow Tools

See the [tutorial videos](tutorials.md) for a tour of these. The History
View lists every step on the undo stack, including reference edits and
reloads.

The Output Log follows new text while it is scrolled to the bottom, and
resizing it keeps it there. Scroll up to read something and it stays where
you left it; scroll back to the bottom and it follows again.

Each log keeps its last 10,000 lines, and drops older ones from the top.
Long lines wrap to the width of the log. The log lays out only the lines
on show, so dragging the window or a panel beside it stays quick however
much is in it. A line longer than 1,000 characters, a big
dictionary printed say, is broken into lines of up to 1,000 characters
as it is written. Turn off **Wrap Lines** in the log's right click menu
to show lines whole with a horizontal scroll bar instead. The setting
applies to both the Rich Output and Raw Output tabs and is remembered
with your preferences.

In the Property Editor's attribute table, each row is in the color of the
layer its value comes from, lighter where the selected node sets the value
itself and darker where it inherits it. Instanced values are in italics.

Darker layer colors can be hard to read as text, so **View > Options >
Neutral Property Text** (or **Neutral Property Text** in **Edit >
Preferences > Panels**) shows the rows in neutral text instead: bright,
in bold across the row, where the node sets the value, and a softer grey where it
inherits it. The row header on the left is filled with the layer's color,
and stays in view however far you scroll the table. The source looks like a
button only under the mouse; click it to go to that node. It is off by
default and remembered with your preferences.

### Editing values by type

Double click a value to edit it. What opens depends on the value's
**Type**, which is what its text reads as:

- **int** and **float** have small arrows before the value, where True
  and False have their check box. Click them to step the value without
  opening it.
  Double clicked, a number opens in a field with arrows. The arrows, the
  arrow keys and the mouse wheel step an int by 1 and a float by 0.1, and
  `Page Up` and `Page Down` by ten times that. Anything can still be typed
  in the field, and tokens complete in it: type a token or a word in place
  of the number to change its type.
- **bool** has a check box in the table. Click it to switch between
  `True` and `False`. Clicking it is one undo, as stepping a number is.
- **list** and **tuple** open in a dialog listing their items, each with
  its place in the list, counted from 0, and a dot in the color of its
  type, and its type written beside it, as the **Type** column names
  types, so the number `5` (int) and the text `'5'` (str) are told
  apart. Names need no quotes; a
  number is a number unless you quote it.

    ![The list editor](images/list_editor.png)

    - **Add** (`Ins`) adds an item after the selected ones and types in
      it. `Return` goes on to the next item, and leaving one blank ends
      that. Double clicking under the items adds one too. Tokens complete
      as they do in a value.
    - Double click an item, or press `F2`, to edit it.
    - **Remove** (`Del`) removes the selected items. The arrows,
      `Alt+Up` and `Alt+Down`, or dragging reorder them.
    - `Ctrl+C` copies the selected items as lines of text and `Ctrl+V`
      adds one for each line pasted, or each item of a pasted list.
    - Right click for the rest: **Duplicate** (`Ctrl+D`), **Sort A to Z**,
      which keeps `arm_2` before `arm_10`, **Reverse** and **Remove
      Duplicates**.
    - Items show as the editor's view shows values. The three buttons
      at the top right are the editor's own **Raw**, **Resolved** and
      **Cached View**, so switching there or here (or with `Q`, `W` and
      `E` in the editor) switches both. In the Resolved View an item
      such as `${side}_arm` shows `left_arm`, and hovering it shows how
      it is typed. In the Cached View the items are as the last build
      left them, while the list is as it was built. Editing an item
      always edits it as it is typed, tokens and all. The line under the
      items follows the view too, and is as typed while you type in it.
      `Q`, `W` and `E` switch the view in the dialog too, except while
      you type.
    - A list that is only a token, such as `${filelist::*.py}` or
      `${/rig.joints}`, here or inherited, opens on the items it gives.
      A note under the title says where they come from, and the Raw View
      shows the token in the line under the items, with the items
      dimmed. Changed and applied, the items are set on this node in
      place of the token; undo brings the token back.
    - An item that is only a token, such as `${count}`, is put in the
      list as a token, `[${count}, 2]`, so it takes the type of what it
      resolves to, as a value that is only a token does: an int here,
      with its type beside it. A token that resolves to a word, such as a
      name, is put in quotes, `'${side}'`, since a bare word would not
      read as one in a list. To keep a token as a string, quote it.
    - **Code in an item stays code.** Number math, with tokens or
      without, such as `-90 * ${side_multiplier}` or `45 * ${scale}`, is
      kept as it is typed and never quoted. Its type is what it works out
      to, an int here, so the node gets the number when it runs: the
      attribute `[-90 * ${side_multiplier}, 0, 0]` is the list
      `[90, 0, 0]` when `side_multiplier` is `-1`. Names with tokens in
      them, such as `${side}_arm`, are still text.

        ![Items that are code keep their tokens, with the type they work out to](images/list_editor_code.png)

    - The line under the items is the whole value as text. Type or paste
      a list there and the items follow. Anything that is not a list,
      such as a token, is set as it is typed. It is one line until you
      click in it; then it grows up over the items to show all of a long
      list, wrapped, and goes back to one line when you click away.
      `Return` ends typing there and goes back to the items.

        ![Clicked, the line under the items shows all of a long list](images/list_editor_text.png)

    - A list with raw text in it, such as `[hip, 2]`, where `hip` has no
      quotes and is no value, still opens. The raw items are shown in
      red, and a note under the items says raw values are not allowed
      in a list. **Make Text** quotes them, so `hip` becomes `'hip'`, or
      edit each one. Until then, OK leaves the dialog open, selects the
      raw items, and sets nothing.
    - **OK** sets the attribute and closes, as one undo. **Cancel**,
      `Escape` or the window's close button close it and leave the
      attribute as it was, whatever you changed. The round arrow puts the
      list back as the attribute has it. Opening another list while this
      one has changes brings this one to the front instead.

    Inside Maya, Blender or Unreal three more buttons follow the arrows:
    **Add Selected**, which adds the objects selected in the host that are
    not listed yet, **Replace with Selected**, and **Select in Maya** (or
    Blender, or Unreal), the pointer, which selects the listed objects in
    the host. On its own, the editor has nothing to select, so they are
    not there. In Unreal they
    are the level's actors, by the labels the Outliner shows. The dialog
    stays open beside the editor while you select. When some of the listed
    names are objects of the scene, the ones that are not are dimmed and
    marked *not in the scene*, or *not in the level* in Unreal. Items
    with tokens are looked for, selected and added by what they resolve
    to, so `${side}_arm` selects `left_arm`.

    To type a list in the table instead, right click the value and choose
    **Edit as Text**.

- **dict** opens in the same dialog, with a row for each entry: its key,
  then its value with the value's type beside it. Code and tokens in a
  value work as they do in a list, so `'twist': -90 * ${side_multiplier}`
  is an int.

    ![The dict editor](images/dict_editor.png)

    - Double click a row, or press `F2`, to edit its key and its value.
      `Return` in the key goes on to the value, and `Return` in the value
      sets the entry.
    - **Add**, **Remove**, the arrows, copy, paste, **Duplicate** and the
      sorts work as they do in a list. Paste a dict, or lines of
      `key: value`, to add their entries. **Remove Duplicate Keys** keeps
      the first entry of each key.
    - An entry with a key and no value is raw, shown in red, and the dict
      is not set until it is fixed.
    - The line under the entries is the whole dict as text, and grows when
      clicked as a list's does.
    - The buttons that add or select what is selected in Maya, Blender or
      Unreal are only for lists, so a dict does not have them.

    To type a dict in the table instead, right click the value and choose
    **Edit as Text**.

Every other type is typed as text. Whatever the editor, the value is
set on the target layer.

A value or comment longer than its cell is typed in a field that grows
to show all of it, as a spreadsheet cell does: wider as far as the
table's right edge, then wrapped and taller over the rows below. In the
last column it grows left too, and near the bottom of the table, up. The
rows and columns stay as they are. `Return` sets it and `Escape` leaves
it as it was. Text pasted on several lines is joined into one.

A value that is a token, such as `${/settings.mirror}`, is edited by the
type of what it resolves to: True or False gets a check box, a number its
arrows, and a list opens in the list editor. Clicking the check box,
stepping the number or applying the list sets the value on this node in
place of the token, as typing over it would; undo brings the token back.
Double clicked, the value is typed as its token. A list with tokens in
it, such as `[${count}, 2]`, opens in the list editor with its tokens
kept.

To type every value as text, as before, turn off **View > Options > Edit
Values by Type** (or **Edit Values by Type** in **Preferences > Panels**).
It is on by default and takes effect right away.

### Where a value comes from

Right click an attribute's **Name** and open **Layer Overrides** to see every
layer that sets or overrides it, top down: the one its value comes from,
then the ones under it, through parents, instances and lower layers.
Each row is in its layer's color, with the layer, the node and the value
in columns that line up, the same list a stacked layer chip shows. Click
a row to select and frame its node. Right clicking the **Source** cell
opens the same list, and so do the **Instance** and **Exec Input**
fields' right click menus for theirs. The values are raw
in the Raw view and resolved in the others, as the table shows them.

![Layer Overrides of arm_R's length: arm_L sets it on the top layer, over /limb on both layers](images/layer_overrides.png)

**Stacked Layer Chips**, in **View > Options** or **Preferences >
Panels**, puts a chip in each row's header with a band for every layer
that sets the attribute, as one pill: the layer its value comes from
fills it, and each layer under it adds a sliver at the bottom, as a
node's title bar has a chip for each of its other layers. Hover the
chip for the same list as **Layer Overrides**; click a row to select and frame
its node. The list stays while the mouse is on it or the chip. With **Neutral Property Text** the chip takes the
place of the single layer color; with colored text the text keeps its
color. It is off by default.

### Types changed by running

A compute can leave an attribute a different type than the graph gives
it, a string where it was a list say. In the Cached view (`E`) the
Property Editor highlights that attribute's **Type** in orange, and its
tooltip says what changed, such as "was list, now raw". Attributes a
compute made itself, and the Raw and Resolved views, are not marked.

### Choosing the columns

Right click the attribute table's header to show or hide its columns:
**Type**, **Source**, **Locality** and **Comment**. The menu stays open
while you tick them, and **Show All Columns** brings every one back.
**Name** and **Value** always show. The same choice is **Property Editor
Columns** in **Edit > Preferences > Panels**, and either one updates the
other. A hidden column keeps its place and width for when it is shown
again. Every column shows by default.

### Filtering attributes

Type in the **Filter attributes** field above the attribute table to show
only the attributes whose name or value has what you typed in it, ignoring
case. As in the node searches, `*` stands for anything and commas separate
terms, any of which can match: `arm*len, side` shows `arm_length` and
`side`. Values match as the table shows them, raw, resolved or cached. The
filter stays on as you select other nodes; clear it with the button at its
end.

### Copying and pasting attributes

Select attributes in the table and choose **Copy Attributes** from the
right click menu, or press `Ctrl+C`, to copy them with their values, types
and comments. Select one or more nodes, in this graph or another, and
choose **Paste Attributes**, or press `Ctrl+V` with the Property Editor in
focus, to add them to every selected node on the target layer. A node
that already has one of them gets the copied value instead. The paste is
one undo. The clipboard holds them as JSON, so they can be read or edited
as text too.

To copy only a value, right click it and choose **Copy Raw**, **Copy
Resolved** or **Copy Cached**.

### Completing paths and tokens

The **Instance** field offers the paths of the other nodes in the graph as
you type, and **Exec Input** the other root nodes. Both match anywhere in
the path and ignore case, so typing `arm` offers `/rig/arm`.

While you edit an attribute's value, typing `${` offers the node's
attributes as tokens (`${side}`) and the token prefixes nxt knows about
(`${file::` and so on), `${/` offers every node path, and a node path
followed by a dot offers that node's attributes as whole tokens, as in the
[Code Editor](#node-paths-and-their-attributes). Choose one with the arrow
keys and Return, or the mouse; it replaces only the token you were typing.

### Position

The **Position** fields show where the selected root node is in the
graph, and follow it while you drag it. The move goes on the undo stack
once, when you let go.

With several nodes selected, the fields move all of them. Typing a value
puts every selected node there on that axis, each keeping its place on
the other one. Stepping with the arrows, the arrow keys or the mouse
wheel moves every selected node by the same amount, so they keep their
places relative to each other. Either is one undo. Child nodes in the
selection are left where they are under their parents.

## Preferences

**Edit > Preferences...** (`Ctrl+,`) has every setting in one window, which
stays open beside the editor while you work. Its sections are listed on the
left, and the one you choose is shown on the right:

- **Graph**, **Running**, **Editing**, **Panels** and **Code Editor**: each
  preference with what it does. Changes are made straight away: one that
  also has a toggle in a menu is set through that toggle, so the menu
  agrees. A preference that is not at its default has a **Reset** button
  beside it.
- **Hotkeys**: every action's keyboard shortcut. See [Hotkeys](hotkeys.md).
- **AI Assistant**: turning the assistant on, signing in, and what it
  remembers. See [AI Assistant](#ai-assistant).
- **Environment Variables**: the env files nxt reads as it starts. Edits
  here are applied with **Apply**, and closing Preferences asks about any
  that are not. See [Environment variables from files](extensions.md).
- **Optional Components**: extras the editor can install, such as jedi.
  See [Optional Components](optional_components.md).

![Preferences](images/preferences.png)

**Search all preferences and hotkeys**, at the top, looks through every
section at once: a preference by its name, what it does or its key in your
`prefs.json`, a hotkey by its name or its keys, and the other pages by what
they are for. It searches when you stop typing, or straight away on
`Enter`. What it finds is shown together under each section's title, with
the words found marked, and the list on the left keeps only those
sections: choosing one moves to its part of the results. A page found by
the search has a button that goes to it. Clear the search to go back to
the section you had open.

![Searching all preferences and hotkeys](images/preferences_search.png)

**Layer Color View** is in the **Window** menu, and the code editor's
**Autocomplete** switches in its right-click menu as well as in
Preferences.

### The editor's look

**Look**, under Panels, chooses how the editor is drawn:

- **Modern**, the default, is the editor's own look, the same standalone
  and in every host.
- **Classic** is how the editor looked before the modern look: the
  original dark stylesheet and its blue highlights, and nodes with square
  corners and their names in the code font.
- **Host application** looks like the host the editor runs in:
    - In **Maya**, the editor takes Maya's colors and font, and Maya draws
      its widgets, so it looks like a Maya window. Workflow Tools keep
      their round buttons, in Maya's colors. The Property Editor and the
      Code Editor sit on Maya's darker field grey, as in the classic look,
      so layer colors look as they do on the nodes and code reads clearly,
      and the code editor's current line is a shade darker than the code.
    - In **Blender** and **Unreal**, which draw their own interface
      without Qt, the editor draws its widgets itself in that host's
      colors and font: Blender's default theme and its Inter font, and
      Unreal's editor colors and Roboto.
    - On its own, the editor is Modern, and Host application is greyed
      out in Preferences. Chosen in a host, it is kept for the next time
      the editor runs there.

![Modern](images/look_modern.png)
![Classic](images/look_classic.png)
![Host application, in Maya](images/look_host.png)
![Host application, in Blender](images/look_host_blender.png)
![Host application, in Unreal](images/look_host_unreal.png)

**Stylesheet**, beside it, names a `.qss` file of your own that is laid
over whichever look is chosen, to restyle what you like: a studio's own
colors, or one host's look in another. It can use the look's colors by
name, in braces, such as `{BASE}`, `{RAISED}`, `{TEXT}` and `{ACCENT}`.
A file that cannot be read is passed over, with a line in the log.

```css
/* studio.qss: a line under each panel's title, and larger text */
QDockWidget::title {
    background: {ACCENT_DIM};
    color: {TEXT};
    border-bottom: 2px solid #2bb3a3;
}
QMenuBar, QMenu, QLabel {
    font-size: 14px;
}
```

![Modern, with the stylesheet above](images/look_stylesheet.png)

A look or stylesheet chosen in Preferences shows straight away, in the
editor that is open, with its graphs, selection and undo history as they
were.

A pipeline can set both for everyone with
the environment variables `NXT_EDITOR_LOOK` (`modern`, `classic` or
`host`) and `NXT_EDITOR_STYLESHEET` (a file), which have the last word
over the preferences. When `NXT_EDITOR_LOOK` is set, Preferences shows
the look it sets and can not change it.

## The start-up picture

While the editor opens it shows nxt's mark with the frame around the N
filling like water, and under it what is being set up. The water rises
toward nearly full over the time the last start-up took, and the rest of
the way when the editor is ready, so it tells how long is left on your
machine rather than how many steps are done.

On Windows the picture is shown by a thread and a system window of its
own, so it keeps moving while the editor is built, standalone and in a
host such as Maya. Elsewhere it is a Qt splash screen that is drawn again
at each step. Set the environment variable `NXT_PLAIN_SPLASH=1` to get
that one on Windows too.

# Terms and Definitions

## Stage

The stage is a collection of graphs, trees, and layers of nxt [nodes ](#node)that set the [composition structure](#stage-composition) and [execution order](#execution-order) for an nxt file.

!!! note "Stage attributes and composition"
    Note that each layer is also a node, and those nodes get composited to the master STAGE. Each node that is parented to a layer inherits the attributes of the layer/stage. This can be useful for defining global variables, or a state that needs to propogate into the entire graph.

## Node

A node is a container for code (or compute) and a collection of attributes. Every node contains a single [code block](#compute) that is executed when a node is run. [Execution order](#execution-order) is defined both by hierarchy and connections to execution plugs on the nodes.

## Attributes

[Nodes](#node) contain [attributes ](#attributes)that are read from and written to from inside a node’s [code block](#compute). Attributes can also be connected to inputs and outputs of other nodes via [tokens ](#tokens)in  attributes, token paths within the code block, or dragging and dropping attribute connections between nodes.

At editor time (before the graph has begun [executing](#execution-order)) attribute values can be composited into other attribute’s values or into the text of a code block via `${path/to/node.otherattr}_rest_of_attr_value`. 

A node’s local attributes can be resolved by name alone via `${attrname}`

!!! note "Hotkeys"
    The raw/composited state can be visualized by toggling editor resolution on and off using `Q`, `W`, `E`.
    NXT includes a full hot key editor. (Window > [Hotkey ](hotkeys.md)Editor)

!!! example
    The node at `/path/to/node` has the attribute `otherattr` with the value `simple_stupid`, and our local node has an attribute named `myattr` with the value `never_eat`

    | Unresolved                       | Resolved                 |
    | -------------------------------- | ------------------------ |
    | keep_it_${path/to/node.attrname} | keep_it_simple_stupid    |
    | ${myattr}_shredded_wheat         | never_eat_shredded_wheat |

!!! warning "Cached view"
    Cached view should only be used to inspect and debug your data. It should not be considered accurate, _especially_ if you are changing the data via the `self.attribute` paridigm. Any data that NXT is not confident in will be drawn with red hashes.



A node’s local attributes can be changed inside a node’s code block following python convention as seen below.

    self.attr_name = 'example code'
    print(self.attr_name + ' is always boring.')

While executing, the [Stage](#stage) can have arbitrary attributes add/set/retrieved on it, that will be available to all nodes, as seen below. Note: Inside a node’s codeblock the stage is accessed via all caps STAGE

    STAGE.anyattr = 'anything you want'
    print(Stage.anyattr)

!!! note "Attribute connections"
    It is best practice to display inter-node dependencies via hierarchy or connections of attributes, rather than hide that dependency in the code. This will make your layers more portable and friendly to other users. Despite this best practice, other nodes and their attributes can be accessed inside a code `block using STAGE.lookup('path/to/node')` and `STAGE.lookup('path/to/node.otherattr')`.

### Renaming an attribute

Renaming an attribute also renames the [tokens](#tokens) in its layer
that use it, `${attr}` on its own node and `${/path/to/node.attr}`
anywhere, in attribute values and code, so they keep working. An
attribute of the same name on another node is left alone. Undo puts the
tokens back with the name. To rename only the attribute, turn off
**Update Tokens on Attr Rename** in **Edit > Preferences > Editing**.

## Tokens

A token is like a [reference or pointer](workflows.md#transition-map) to another token or value. [OS ](workflows.md#transition-map)style pathing is used to resolve attribute and file tokens.

Attribute token syntax is `${}`: if it can resolve, it substitutes the attribute, if not it will be empty

```
        ${attribute}
        ${/absolute_node_path.attribute}
        ${../relative_nodepath.attribute}
```

File validation syntax `${file::}`: this will always resolve to a real file, and will return an empty string if the file doesn't exist. Used to validate files for reading.

```
        ${file::file.nxt}
        ${file::C:/absolute_path/file.nxt}
        ${file::../relative_path/file.nxt}
```

File path token syntax `${path::}`this will  attempt to resolve to a valid path. If not, it will be empty. Used to expand paths for writing.

File path token syntax `${contents::}` will include the contents of an external file. For example, `${contents::${file::external.py}}` will include the contents of `external.py` in the attribute, compute, _and_ it will resolve tokens written within this file.

!!! note "Relative file resolution"
    The `${file::}` and `${path::}` tokens will resolve relative paths based on the parent folder of the current display layer.

!!! note "Using an external IDE"
    The `${contents::}` token allows the use of an external IDE for authoring your compute blocks.

Tokens are _not_ python template strings, even though they share the syntax.

!!! note "Quote behavior in tokens"
    Since all attribute values are stored and processed as strings in NXT before they are composed as python objects, you have do manually manage string attributes. The value will _substitute as written_. In some cases, it makes sense to have string attributes in quotes, in other cases, it makes sense to add quotes in the code block. 
    For example if you had an attribute `side` set to a value of `L`

    `foot_${side}` and `'foot_' + '${side}'` are equally valid. This really comes down to convention.
    
    There is a simple `w()` convivence function to assist with adding quotes when using a python string object as a string.
    
    ```
    my_attr = 'quotes go away when it becomes a string object'
    self.attribute = w(my_attr)
    ```
    
    `my_attr` can now be used by downstream nodes as a string

## Compute

The compute block/code block  is standard python code, with the exception that it will deep-resolve tokens over 1000 levels deep. (should this be a preference?)

![code_editor.PNG](images/code_editor.PNG)

!!! note "Hotkeys"
    The raw/composited state can be visualized by toggling editor resolution on and off using `Q`, `W`, `E`.

    `numreturn` or `ctrl+enter` or clicking off the code will accept your edit
    
    `tab` and `shift+tab` handle multi-line indents
    
    NXT includes a full hot key editor.(Window > [Hotkey ](hotkeys.md)Editor)

## Execution Order

### Stage/Layer Node
_Stub for this feature once new layer editor arrives_

### Execution Root

A stage can have root nodes with no parent node and no node connected to it’s input execution plug. Use execute tags to define the order

![execution_tag.PNG](images/execution_tag.PNG)

### Execution Plugs

Nodes have execution plugs on their left and right to determine execution order. Nodes are executed from left to right along the execution chain specified by these connections.

![graph_intro.PNG](images/graph_intro.PNG)

!!! danger
    We don't have checks for circular dependencies yet. So don't setup loops.

### Hierarchies/Stacks

Nodes have relationships we refer to as “parent”, “child”, and “sibling” to describe their relationship to one another inside the stage to influence composition and execution order. 

![hierarchy.PNG](images/hierarchy.PNG)

To begin execution from a given node, the first node is run, followed by a depth first execution of each of it’s descendants. Following the execution of the descendants, the root node whose input [execution plug](#execution-plugs) is connected to the current node’s output execution plug will be run following the same logic.

## Stage Composition

### Layers

[Stages ](#stage)are designed to be combined together to create a hierarchy of instructions that can be reused and repurposed by several NXT users for use on several assets or workflows. When a stage is referenced into another stage, it is a “layer” within that stage.
![nxt_layers](images/layers_concept.png)
![layers.PNG](images/layers.PNG)

All of the layers in your file are composited together to produce final code to execute. Each layer has the power to change as much or as little as is needed to customize the composited node’s attributes and code block. These changes are stored in the file they are made on, keeping referenced files safe to use for many purposes.

Layer color propagates into nodes an also attributes.

A layer can be any color. **Change Color** picks from the full spectrum: the
layer palette, a field of every hue and saturation, a shade bar from black
to the hue at its brightest, and a hex field. The layer is given exactly the
color picked, and by default every color is shown exactly as it is. How
layer colors are shown is your own view, see
[Layer Color View](#layer-color-view). **In
your view** in Change Color shows how the color you are choosing will look
to you.

![attribute_color.PNG](images/attribute_color.PNG)

### References

A layer pulls other layers in through its **references**. They are stored in
the layer's file as a list:

    "references": [
        "base_steps.nxt",
        "$PROJECT_ROOT/lib/shared_steps.nxt"
    ]

References are a stack: the first one in the list is the strongest of them,
directly below the layer that references it, and each one after it is
weaker. A referenced layer can have references of its own.

Edit them with the [Reference Editor](#reference-editor) (right click a layer
in the Layer Manager > **Edit References...**), or add one with
**Reference Layer Above/Below** and **Reference Builtin Graph** from the
**File** menu. To pick up changes somebody else saved to any of these files,
use [Reload Source](#reload-source).

#### How references are found

A reference is stored exactly as it was written, which is often only part of
a path. Environment variables (`$NAME`) and `~` in it are expanded first.
Then:

1. **An absolute path** is used as it is.
2. **Anything else** is looked for under each folder listed in the
   `NXT_FILE_ROOTS` environment variable, in order. Separate the folders
   with `;` on Windows and `:` on Linux and macOS.
3. If no root has it, it is looked for relative to the folder of the layer
   that holds the reference. That is the layer's own folder, not the folder
   of the top graph and not wherever the editor was started.

The first file found is used. The same order is used when a graph is
opened, when a reference is added in the editor, when a layer is reloaded
with Reload Source, and by the Reference Editor's resolved view, so they
always agree.

For example, with `NXT_FILE_ROOTS=/projects/show_a;/projects/library`, the
reference `lib/shared_steps.nxt` is found at
`/projects/show_a/lib/shared_steps.nxt` if it exists there, otherwise at
`/projects/library/lib/shared_steps.nxt`, and otherwise at
`lib/shared_steps.nxt` in the referring layer's folder. Because what is
stored is the partial path, the same graph keeps working on another
machine, or for another project, with different roots.

!!! note "A root wins over a file beside the layer"
    Because the roots are tried first, a file under a root is used even when
    a file of the same name sits next to the layer. This is deliberate: put
    a folder holding your working copies first in `NXT_FILE_ROOTS`, and a
    graph that references `rig_steps.nxt` picks up your working copy of
    `rig_steps.nxt` instead of the published one beside it, without
    changing the graph. Take the folder out of `NXT_FILE_ROOTS` to go back.
    To always use one particular file, reference it by an absolute path, or
    by a path built from an environment variable.

!!! note "Picked files under a root are stored short"
    Once `NXT_FILE_ROOTS` is set, by an [env file](extensions.md#env-files)
    or any other way, a file you pick in a file browser that sits under one
    of the roots is stored relative to that root, as `lib/shared_steps.nxt`,
    not as its full path. This is so for everyone with `NXT_FILE_ROOTS` set,
    whether or not they use env files: before, a picked file was always
    stored whole. A file in a folder that an env file variable names is
    stored from that variable, as `$PROJECT_GRAPHS/rig.nxt`. The short path
    is only used when it resolves back to the file you picked, and it keeps
    the folders you picked it through: picked as `current/rig.nxt`, with
    `current` a link to `v12`, it stays `current/rig.nxt`. Type the full
    path in the Reference Editor to store that instead.

The [Reference Editor](#reference-editor) shows where each reference
resolves on this machine with its resolved toggle, and the tooltip on a row
says where nxt looked.

!!! note "References that cannot be found are kept"
    If a referenced file cannot be found, for example because it lives on a
    share this machine cannot see, the graph still opens without that layer,
    and the failure is logged. The reference itself is kept on the layer
    exactly as written, so saving the layer does not remove it. The Reference
    Editor draws such references in red.

### Composition Inside Node Hierarchies

When a [node ](#node)is a child of another node, it [inherits ](concepts.md#inheritance)its [attributes ](#attributes)from that node which can be overwritten locally on the node.

## Instancing

Instancing allows you to reuse nodes from other parts of the graph with specific overrides. 

Instances in NXT can be simple and powerful. But they can also be extremely complicated with mind-bending edge cases. In simple terms, you can think about an  instance as a clone of another node. It's like a live copy. But it's a bit more nuanced to think about an instance like an additional parent that's outside the hierarchy.

!!! example

    - If you create a node, don't add any attributes or code, it will just look like a clone of the instance source.
    
    ![simple](images/instance_simple.PNG)
    
    - If you create a node with unique attributes it will look like the instance source is another parent. All the attributes will composite from the instance source, and the local attributes will be visible as well.
    
    ![local](images/instance_local.PNG)
    - If you create a node with attributes named the same as the instance source, the local attributes will have a stronger opinion and overwrite the instance values. In this case, `cat` exists on `custom_node` so it's value wins.
    ![overwrite](images/instance_overwrite.PNG)

The children of the instance node get inserted into the hierarchy as proxy children. This data exists only as a result of the composite. The are not local saved data. Proxy children are drawn in a hashed style to make it clear you haven't touched the data.

![proxy_children.PNG](images/proxy_children.PNG)

As soon as you begin to edit proxy children, the are converted into real editable nodes and exist in the hierarchy

!!! note
    The hierarchy has the final opinion in the composite. _UNLESS_ the node has an local opinion on the data.

    - Layer stage
    - Node parent
    - Node
    - Instance parent
    - Instance

!!! example
    Build a base arm. Instance it twice. Change L to R, done.
    ![proxy_children.PNG](images/inheritance_arm.gif)

An instance of a node inherits data like a child. It creates proxy children of the instance source’s children, and can be arranged into a separate parent-child relationship as it’s instance source. 

Most instance attributes are carried over. Execution input is never inherited. Child order is inherited by instances but not by children.

Data comes from the hierarchical parent as well as the instance source, with hierarchical parent  having final word. Instance execution order is defined by the hierarchical parent.

!!! danger
    If a node instances itself, or any ancestor or descendants, it will crash. It's best (because that's all thats possible) to only instance from other hierarchies or sibling nodes

### Parenting an instanced node

When you parent a node that other nodes instance, or a node under it,
the instance paths in the layer that point at it are changed to its new
path, so its instances keep instancing it. A relative instance path stays
relative. Undo puts them back. To leave instance paths as they are, turn
off **Update Instance Paths on Parent** in **Edit > Preferences >
Editing**.

### Sub-graph nodes

A sub-graph node runs another graph: it instances `/_sub_graph` from the
builtin `sub_graphs.nxt` graph (**File > Reference Builtin Graph**) and
names the graph in its `_graph_path` attribute. Each of its own
attributes is given to that graph as an attribute of its world node.

- **Open Sub-graph** (`Ctrl+Shift+G`), on the node's right click menu,
  opens the graph it runs in a new tab. A path that is not absolute is
  looked for beside the graph you have open.
- The Property Editor lists the attributes on the sub-graph's world node
  that the node does not set, as **4.Graph** rows, in italics with the
  graph as their source. Set one's value to give the node its own, and
  click its source to open the graph.

# NXT file spec

NXT files follow standard `.json` file specifications with a few specific keys in the root dictionary. 

---TODO: Figure out what these keys are.

# Design Philosophy

Nobody will ever read this pretentious wall of text, but it was an important part of the development process. We hope you find it interesting, and you may find your way here if your start to dig deeper and wonder why things are the way they are.

### Discovery

Nxt provides a visual map/model of user facing attributes that can be understood at a glance, and presents the code in context. This invites the user to extend and modify the functionality. 

Nxt is designed around making processes and code as accessible as possible with low overhead. 

- Artists can modify attributes on code templates and learn to make code changes that would normally require a TD.

- TD’s can establish layered templates for processes and write nodes and graphs.

- Developers can provide Nxt ‘factory nodes’ for using their tools without writing a custom UI.

### Functional/Procedural

Nxt follows a functional model. It eschews object oriented inheritance with a layer model. This allows data to be inspected on the fly and easily read.

##### Why not visual programming?

Nxt differs from a visual programming environment where every function (math, concatenation, data, flow control) is wrapped up in a node. Fully visual programming environments result in sprawling graphs. While the functions are readable, they are not dense. Nxt displays code standard text notation but creates a visualization for the data.

- VP graphs can be tedious to construct. A simple operation can often require a dozen nodes but could be represented in 3 lines of code.

- VP graphs are code under the surface anyway, so to extend the functionality, you need to write code, or construct graphs of graphs.

- VP is a great tool for visualization of your data and flow, readability, experimentation, and discovery.

- NXT is half visual. Half code. Seeks to keep the best parts and remove the friction for more seasoned developers.

##### Why not Houdini?

Houdini is a tool for building tools. It’s a visual processing engine. Can’t it do all of this already?

- Houdini doesn’t do layering

- Houdini is great, but maybe not the best at everything

- Artists have decades of experience in other tools

- Large segments of production already built around need to be built around Maya, Nuke, Unreal

- HDA’s are black boxes and can be slow in host applications

- PDG is great, and expensive.
  
# Application structure

![nxt_structure](images/nxt_structure.png)
