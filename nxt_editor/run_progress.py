"""What a run is doing, at the bottom left of the main window.

The node running and where it is in the run, such as 3 of 40, a bar of
how much of the run is done that moves on each time a node ends, and
standalone the line its code is on as it runs, in one row that is drawn
rather than laid out, so nothing in it changes size as the nodes go by.
The model says when each node starts and is done, see
StageModel.node_started, so stepping a node at a time, with the build
paused throughout, is followed as well as a run.

Standalone, the node runs on a thread of its own, and the line its code
is on is read from outside it TICK_MS apart, never traced, so a build runs
as fast as it would without it. In a host the node runs on the thread that
draws, and nothing may be drawn from inside its code: Maya calls back into
Python from the middle of its own work, where drawing hung and crashed it.
There the row shows each node as it starts and once it is done.

Between nodes it keeps showing the last one, and when the run ends it says
how it ended rather than going blank: done and stopped settle and fade,
failed stays until the next run or until it is clicked.

After the bar, how long the run's nodes have taken, added to as each one
ends, and standalone counting as one runs. Time paused, between nodes or
at a line of a node's code, is not counted. Show Run Time,
USER_PREF.RUN_TIME, turns it off.

Turned off with the Show Run Progress preference, see USER_PREF.RUN_PROGRESS,
none of it happens at all.
"""
# Builtin
import linecache
import logging
import os
import sys
import time

# External
from Qt import QtCore, QtGui, QtWidgets

# Internal
from nxt_editor import colors, theme
from nxt_editor.user_dir import USER_PREF, user_prefs

logger = logging.getLogger(__name__)

IDLE, RUNNING, PAUSED, DONE, STOPPED, FAILED = (
    'idle', 'running', 'paused', 'done', 'stopped', 'failed')
#: As wide as a digit, to pad numbers in a proportional font.
FIGURE_SPACE = ' '

DOT = 6
GAP = 8
#: The bar of how much of the run is done, after the count.
BAR_W = 96
BAR_H = 4
PATH_MAX = 480
#: How often a running node's seconds and line are drawn, in ms.
TICK_MS = 100
#: (file name, line): its code, see where_text. At most LINES_KEPT.
_LINES = {}
LINES_KEPT = 2000
#: The node the row is on, see RunProgress.node_state.
WAITING, NODE_RUNNING, NODE_DONE = 'waiting', 'node running', 'node done'
#: How long done and stopped stay before they fade, and the fade, in ms.
HOLD_MS = {DONE: 2000, STOPPED: 1000}
FADE_MS = 400


def shown():
    return bool(user_prefs.get(USER_PREF.RUN_PROGRESS, True))


def time_shown():
    return bool(user_prefs.get(USER_PREF.RUN_TIME, True))


def dot_color(state):
    """Green running, yellow paused, as the start point and the line a
    node's code is stopped at are drawn."""
    if state == RUNNING:
        return colors.START_COLOR.name()
    if state == PAUSED:
        return colors.PAUSED_LINE_COLOR.name()
    if state == FAILED:
        return theme.ERROR
    if state == STOPPED:
        return theme.TEXT_FAINT
    return theme.ACCENT


def count_text(number, count):
    """'3 of 40', the number padded to the count's width so it holds
    still."""
    return '{} of {}'.format(str(number).rjust(len(str(count)), FIGURE_SPACE),
                             count)


def node_frames(node_path, frames=None):
    """The frames running a node's code, the node's outermost, on any
    thread, leaving out this module's own, or [] when none are.

    :param frames: the innermost frame of each thread to look in, all of
        them when not given
    """
    if frames is None:
        frames = sys._current_frames().values()
    for frame in frames:
        stack = []
        while frame is not None:
            stack.append(frame)
            frame = frame.f_back
        stack.reverse()
        for index, frame in enumerate(stack):
            if frame.f_code.co_filename == node_path:
                chain = []
                for inner in stack[index:]:
                    if inner.f_code.co_filename == __file__:
                        break
                    chain.append(inner)
                return chain
    return []


def where_text(frames, own_line=None):
    """Where the node's code is, the innermost of its frames: the file
    and line, and the code on it when the file can be read, so a bar that
    stops moving says what the host is busy with, one of its own commands
    say. A line of the node's own code is its line number, as the code
    editor shows it.

    :param own_line: (node path, compiled line) -> line of the node's own
        code, see nxt.debugger.LineDebugger.own_line
    """
    if not frames:
        return ''
    frame = frames[-1]
    filename = frame.f_code.co_filename
    if len(frames) == 1:
        line = max(frame.f_lineno - 1, 1)
        if own_line is not None:
            try:
                line = own_line(filename, frame.f_lineno)
            except Exception:
                pass
        return 'line {}'.format(line)
    key = filename, frame.f_lineno
    code = _LINES.get(key)
    if code is None:
        if len(_LINES) > LINES_KEPT:
            _LINES.clear()
        # Once a line: a file that cannot be read is looked for along
        # sys.path each time.
        code = _LINES[key] = linecache.getline(filename,
                                               frame.f_lineno).strip()
    where = '{} {}'.format(os.path.basename(filename), frame.f_lineno)
    return '{}: {}'.format(where, code) if code else where


def seconds_text(seconds):
    if seconds < 10:
        return '{:.1f} s'.format(seconds)
    return '{} s'.format(int(round(seconds)))


def clock_text(seconds):
    """How long a run has taken: '4.2 s' and '42 s' under a minute,
    then '1:05' and '1:02:05'."""
    if seconds < 59.5:
        return seconds_text(seconds)
    whole = int(round(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return '{}:{:02d}:{:02d}'.format(hours, minutes, secs)
    return '{}:{:02d}'.format(minutes, secs)


#: The room kept for the run time, see clock_text: an hour and more
#: takes more.
CLOCK_ROOM = '00:00'


class RunProgress(QtWidgets.QWidget):

    def __init__(self, main_window=None, parent=None):
        super(RunProgress, self).__init__(parent)
        self.main_window = main_window
        self.model = None
        #: Whether the model's build signals are connected, see listen.
        self._listening = False
        self.state = IDLE
        self.number = 0
        self.count = 0
        self.node_path = ''
        self.note = ''
        self.opacity = 1.0
        #: WAITING before the node starts (or for a node skipped),
        #: NODE_RUNNING while it runs and NODE_DONE once it has.
        self.node_state = WAITING
        #: The line the node's code was on when last seen, see where_text.
        self.where = ''
        #: How long the run's nodes have taken, those done, and when the
        #: one running started or went on from a line it stopped at, None
        #: while none runs, see run_seconds.
        self.node_seconds = 0.0
        self.node_since = None
        self.setMouseTracking(True)
        self.tick = QtCore.QTimer(self)
        self.tick.setInterval(TICK_MS)
        self.tick.timeout.connect(self.on_tick)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                           QtWidgets.QSizePolicy.Fixed)
        self.hold = QtCore.QTimer(self)
        self.hold.setSingleShot(True)
        self.hold.timeout.connect(self.fade_out)
        self.fade = QtCore.QVariantAnimation(self)
        self.fade.setStartValue(1.0)
        self.fade.setEndValue(0.0)
        self.fade.setDuration(FADE_MS)
        self.fade.valueChanged.connect(self._set_opacity)
        self.fade.finished.connect(self.settle)
        self.setVisible(shown())
        user_prefs.signals.changed.connect(self.take_preference)

    # The model --------------------------------------------------------

    def _connections(self, model):
        return ((model.build_idx_changed, self.on_index),
                (model.node_started, self.on_node_started),
                (model.node_finished, self.on_node_finished),
                (model.line_paused, self.on_line_paused),
                (model.build_paused_changed, self.on_paused),
                (model.executing_changed, self.on_executing),
                (model.build_failed, self.on_failed),
                (model.destroyed, self.model_gone))

    def set_stage_model(self, model):
        if model is self.model:
            return
        self.listen(False)
        self.model = model
        self.listen(shown())

    def listen(self, on):
        """Follow the model's builds, or not at all: turned off, nothing
        about a build reaches here."""
        if self.model is not None and on != self._listening:
            for signal, slot in self._connections(self.model):
                try:
                    if on:
                        signal.connect(slot)
                    else:
                        signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
            self._listening = on
        self.settle()
        if on and self.model is not None and self.model.executing:
            self.on_executing(True)

    def model_gone(self, *_args):
        self.model = None
        self._listening = False
        self.settle()

    def on_executing(self, executing):
        model = self.model
        if executing:
            self.hold.stop()
            self.fade.stop()
            self.opacity = 1.0
            self.state = PAUSED if model.build_paused else RUNNING
            self.count = len(model.current_build_order or ())
            self.number = 0
            self.node_path = ''
            self.note = ''
            self.node_state = WAITING
            self.node_seconds = 0.0
            self.node_since = None
            self.on_index()
            return
        if self.node_state == NODE_RUNNING:
            self.on_node_finished(self.node_path)
        if self.state in (IDLE, FAILED):
            self.update()
            return
        if self.count and self.number >= self.count:
            self.state = DONE
            started = getattr(model, 'build_start_time', None)
            if started:
                self.note = 'Done' if time_shown() else 'Done in {}'.format(
                    seconds_text(max(0.0, time.time() - started)))
            else:
                self.note = 'Done'
        else:
            self.state = STOPPED
        self.update()
        self.hold.start(HOLD_MS[self.state])

    def on_index(self, *_args):
        """The build moved on to a node, which may be skipped rather than
        run."""
        model = self.model
        if model is None or self.state in (IDLE, FAILED):
            return
        # From the model: its signal is an int, which turns the None of a
        # build ending into 0, the first node.
        index = model.last_built_idx
        if index is None:
            return
        order = model.current_build_order or ()
        if not 0 <= index < len(order):
            return
        self.count = len(order)
        self.number = index + 1
        self.node_path = order[index]
        self.node_state = WAITING
        self.stop_ticks()
        self.update()

    def on_node_started(self, node_path):
        if self.state in (IDLE, FAILED) or self.isHidden():
            # Turned off: nothing is looked at.
            return
        self.node_path = node_path
        self.node_state = NODE_RUNNING
        self.where = ''
        self.node_since = time.time()
        self.start_ticks()
        self.update()

    def start_ticks(self):
        # Not in a host, see the module's notes.
        if not self.in_host():
            self.tick.start()

    def stop_ticks(self):
        self.tick.stop()

    def in_host(self):
        return not getattr(self.model, 'is_standalone', True)

    def on_node_finished(self, node_path):
        if self.node_state != NODE_RUNNING:
            return
        self.stop_ticks()
        self.stop_clock()
        self.node_state = NODE_DONE
        self.update()

    def on_line_paused(self, node_path, line):
        """Stopped at a line of the node's code, it is not looked at until
        the code goes on."""
        if self.node_state != NODE_RUNNING:
            return
        if line:
            self.stop_ticks()
            self.stop_clock()
        else:
            self.node_since = time.time()
            self.start_ticks()
        self.update()

    def stop_clock(self):
        """Add the time the node has run since it started or went on."""
        if self.node_since is not None:
            self.node_seconds += max(0.0, time.time() - self.node_since)
            self.node_since = None

    def run_seconds(self):
        """How long the run's nodes have taken, the one running so far."""
        seconds = self.node_seconds
        if self.node_since is not None:
            seconds += max(0.0, time.time() - self.node_since)
        return seconds

    # While a node runs -----------------------------------------------------

    def on_tick(self):
        if self.node_state == NODE_RUNNING:
            self.sample_code()
        self.update()

    def sample_code(self):
        """See where the node's code is, from the editor's thread while
        the node runs on its own: standalone only."""
        frames = node_frames(self.node_path)
        if frames:
            self.where = where_text(frames, self.own_line())

    def own_line(self):
        debugger = getattr(self.model, 'line_debugger', None)
        return getattr(debugger, 'own_line', None)

    def shown_state(self):
        """The state the dot is colored for: a node Step runs is running,
        though the build stays paused."""
        if self.state == PAUSED and self.node_state == NODE_RUNNING:
            return RUNNING
        return self.state

    def on_paused(self, paused):
        if self.state in (RUNNING, PAUSED):
            self.state = PAUSED if paused else RUNNING
            self.update()

    def on_failed(self, node_path):
        if self.state == IDLE:
            return
        if self.node_state == NODE_RUNNING:
            self.on_node_finished(self.node_path)
        self.state = FAILED
        self.node_path = node_path
        self.update()

    # Settling ---------------------------------------------------------

    def fade_out(self):
        self.fade.start()

    def _set_opacity(self, value):
        self.opacity = value
        self.update()

    def settle(self):
        """Nothing shown, its room kept."""
        self.hold.stop()
        self.fade.stop()
        self.stop_ticks()
        self.node_state = WAITING
        self.state = IDLE
        self.opacity = 1.0
        self.update()

    def take_preference(self, key):
        if key == USER_PREF.RUN_PROGRESS:
            on = shown()
            self.setVisible(on)
            self.listen(on)
        elif key == USER_PREF.RUN_TIME:
            self.updateGeometry()
            self.update()

    # Drawing ----------------------------------------------------------

    def sizeHint(self):
        metrics = QtGui.QFontMetrics(theme.font())
        return QtCore.QSize(self.minimumSizeHint().width() + PATH_MAX,
                            max(22, metrics.height() + 6))

    def minimumSizeHint(self):
        metrics = QtGui.QFontMetrics(theme.font())
        return QtCore.QSize(self.count_left(metrics) +
                            metrics.horizontalAdvance('0000 of 0000') +
                            GAP * 3 + BAR_W + self.clock_room(metrics),
                            max(22, metrics.height() + 6))

    def label(self):
        """What is said after the count, and its color."""
        if self.state == FAILED:
            return 'Failed at ' + self.node_path, theme.ERROR
        if self.state == STOPPED:
            return 'Stopped at ' + self.node_path, theme.TEXT_FAINT
        if self.state == DONE:
            return self.note, theme.TEXT_DIM
        return self.node_path, theme.TEXT

    @staticmethod
    def count_left(metrics):
        """Where the count starts: after the dot."""
        return DOT + GAP

    def bar_left(self, metrics):
        """Where the bar starts: after the widest count."""
        return (self.count_left(metrics) +
                metrics.horizontalAdvance(count_text(self.count,
                                                     self.count)) + GAP)

    def clock_room(self, metrics):
        """How wide the run time is, with the gap after it, or 0 when it
        is not shown."""
        if not time_shown():
            return 0
        return metrics.horizontalAdvance(CLOCK_ROOM) + GAP

    def clock_rect(self, metrics):
        """Where the run time is drawn, after the bar, the room it takes
        past an hour as well."""
        width = max(metrics.horizontalAdvance(CLOCK_ROOM),
                    metrics.horizontalAdvance(clock_text(self.run_seconds())))
        return QtCore.QRect(self.bar_left(metrics) + BAR_W + GAP, 0, width,
                            self.height())

    def after_count(self, metrics):
        """Where what follows the count, its bar and the run time
        starts."""
        left = self.bar_left(metrics) + BAR_W + GAP
        if time_shown():
            left = self.clock_rect(metrics).right() + 1 + GAP
        return left

    def done_fill(self):
        """How far through the run it is, 0 to 1, as the count says it:
        it moves on only as the build goes on to the next node, never while
        one runs, so it is drawn in a host as safely as the count."""
        if not self.count:
            return 0.0
        if self.state == DONE:
            return 1.0
        return min(1.0, max(0.0, self.number / float(self.count)))

    def path_rect(self):
        metrics = QtGui.QFontMetrics(theme.font())
        left = self.after_count(metrics)
        if self.shown_state() == PAUSED:
            left += metrics.horizontalAdvance('Paused') + GAP
        width = min(PATH_MAX, max(0, self.width() - left))
        return QtCore.QRect(left, 0, width, self.height())

    def paintEvent(self, event):
        if self.state == IDLE:
            return
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setOpacity(self.opacity)
        painter.setPen(QtCore.Qt.NoPen)
        middle = self.height() / 2.0
        state = self.shown_state()
        font = theme.font()
        painter.setFont(font)
        metrics = QtGui.QFontMetrics(font)
        # The dot, then the count it goes with
        painter.setBrush(theme.color(dot_color(state)))
        painter.drawEllipse(QtCore.QRectF(0, middle - DOT / 2.0, DOT, DOT))
        left = self.count_left(metrics)
        painter.setPen(theme.color(theme.TEXT_DIM))
        painter.drawText(QtCore.QRect(left, 0, self.width(), self.height()),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                         count_text(self.number, self.count))
        # The bar: its track, and the part of the run done
        bar = QtCore.QRectF(self.bar_left(metrics), middle - BAR_H / 2.0,
                            BAR_W, BAR_H)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(theme.color(theme.TEXT_FAINT, 0.25))
        painter.drawRoundedRect(bar, BAR_H / 2.0, BAR_H / 2.0)
        fill = self.done_fill()
        if fill:
            filled = QtCore.QRectF(bar)
            filled.setWidth(max(BAR_H, BAR_W * fill))
            painter.setBrush(theme.color(dot_color(state)))
            painter.drawRoundedRect(filled, BAR_H / 2.0, BAR_H / 2.0)
        if time_shown():
            # Right aligned, so the digits hold still as it counts.
            painter.setPen(theme.color(theme.TEXT_DIM))
            painter.drawText(self.clock_rect(metrics),
                             QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter,
                             clock_text(self.run_seconds()))
        if self.shown_state() == PAUSED:
            left = self.after_count(metrics)
            painter.setPen(theme.color(colors.PAUSED_LINE_COLOR.name()))
            painter.drawText(QtCore.QRect(left, 0, self.width(),
                                          self.height()),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                             'Paused')
        text, color = self.label()
        rect = self.path_rect()
        painter.setPen(theme.color(color))
        text = metrics.elidedText(text, QtCore.Qt.ElideMiddle, rect.width())
        painter.drawText(rect, QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                         text)
        if self.where and self.node_state == NODE_RUNNING:
            # Faint after the node: what its code is on.
            left = rect.left() + metrics.horizontalAdvance(text) + GAP * 2
            room = self.width() - left
            if room > GAP * 4:
                painter.setPen(theme.color(theme.TEXT_FAINT))
                painter.drawText(
                    QtCore.QRect(left, 0, room, self.height()),
                    QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                    metrics.elidedText(self.where, QtCore.Qt.ElideRight,
                                       room))
        painter.end()

    # Clicks -----------------------------------------------------------

    def over_node(self, pos):
        return (self.state not in (IDLE, DONE) and bool(self.node_path) and
                self.path_rect().contains(pos))

    def mouseMoveEvent(self, event):
        over = self.over_node(event.pos())
        self.setCursor(QtCore.Qt.PointingHandCursor if over or
                       self.state != IDLE else QtCore.Qt.ArrowCursor)
        if over:
            self.setToolTip('{}\nClick to select and frame it.'.format(
                self.node_path))
        elif self.state != IDLE:
            self.setToolTip('Click to show the Build')
        else:
            self.setToolTip('')
        super(RunProgress, self).mouseMoveEvent(event)

    def mousePressEvent(self, event):
        if event.button() != QtCore.Qt.LeftButton or self.state == IDLE:
            return super(RunProgress, self).mousePressEvent(event)
        if self.over_node(event.pos()):
            self.go_to_node()
        else:
            self.show_build()
        event.accept()

    def go_to_node(self):
        if self.model is not None:
            self.model.select_and_frame(self.node_path)
        if self.state == FAILED:
            window = self.main_window
            if window is not None:
                window.output_log.show()
                window.output_log.raise_()
            self.fade_out()

    def show_build(self):
        window = self.main_window
        if window is not None:
            window.build_view.show()
            window.build_view.raise_()
