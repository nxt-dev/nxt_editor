# Built-in
import codecs
import contextlib
import logging
import re
from code import InteractiveConsole
from functools import partial
import sys
import os
import time

# External
from Qt import QtWidgets, QtGui, QtCore

# Internal
import nxt_editor
from nxt_editor import theme, user_dir, vector_icons
from nxt_editor.constants import FONTS, ZoomedFont
from nxt_editor.dockwidgets.dock_widget_base import DockWidgetBase
from nxt import nxt_log
from nxt_editor import LoggingSignaler, colors

logger = logging.getLogger(nxt_editor.LOGGER_NAME)

#: The longest line the logs show. A longer one is broken into lines this
#: long as it is written. The logs lay out only the lines on show, but a
#: line is laid out whole, so one very long line, a big dictionary printed
#: say, made each repaint and resize of the log take a fifth of a second
#: or more.
LONGEST_LINE = 1000
# A tag or an entity in the rich log's html, never broken.
_HTML_TOKEN = re.compile(r'(<[^>]*>|&#?\w+;)')


def break_long_lines(text, column=0, html=False, longest=LONGEST_LINE):
    """The text with a line break put in any line longer than longest, after
    a space or comma near its end where there is one.

    :param column: how long the line the text goes on the end of already is
    :param html: never break inside a tag or entity, nor count a tag
    :return: the text, and the length of its last line
    :rtype: (str, int)
    """
    out = []
    run = column
    for token in (_HTML_TOKEN.split(text) if html else (text,)):
        if html and _HTML_TOKEN.match(token):
            if token.startswith('&'):
                if run >= longest:
                    out.append('\n')
                    run = 0
                run += 1
            out.append(token)
            continue
        for index, line in enumerate(token.split('\n')):
            if index:
                out.append('\n')
                run = 0
            pos = 0
            while len(line) - pos > longest - run:
                if run >= longest:
                    out.append('\n')
                    run = 0
                    continue
                end = pos + longest - run
                near = max(pos, end - longest // 4)
                cut = max(line.rfind(' ', near, end),
                          line.rfind(',', near, end))
                cut = cut + 1 if cut >= 0 else end
                out.append(line[pos:cut])
                out.append('\n')
                pos = cut
                run = 0
            out.append(line[pos:])
            run += len(line) - pos
    return ''.join(out), run


def _line_length(text_edit):
    """How long the last line of a log is."""
    return text_edit.document().lastBlock().length() - 1


def _alive(qobject):
    """Whether the Qt object behind a wrapper still exists."""
    try:
        qobject.objectName()
    except RuntimeError:
        return False
    return True


class VisualLogHandler(logging.Handler):
    def __init__(self, output_log):
        logging.Handler.__init__(self)
        self.setFormatter(nxt_log.nxt_formatter)
        self.signaller = LoggingSignaler()
        self.signaller.signal.connect(self.update)
        self.target_output_log = output_log

    @staticmethod
    def format_links(message, links):
        """Given a message string and a list of links, replace every occurance
        of each given link in the message with a link.

        :param message: string containing unformatted links
        :type message: str
        :param links: list of strings to format into links
        :type links: list
        :return: message with links replacing original text
        :rtype: str
        """
        # Determine max length and sort links by length
        links_by_length = {}
        max_length = 0
        for link_str in links:
            length = len(link_str)
            links_by_length.setdefault(length, [])
            links_by_length[length].append(link_str)
            if length > max_length:
                max_length = length
        # search_message is always length of original string. When searching,
        # found link_str are replaced with % to prevent links within links.
        search_message = str(message)
        out_mesage = ''
        # Gather matches list that is ordered from left to right
        matches = []
        for i in reversed(range(max_length + 1)):
            for link_str in links_by_length.get(i, []):
                length = len(link_str)
                new_search = search_message
                for new_match in re.finditer(link_str, search_message):
                    start = new_match.start()
                    end = new_match.end()
                    filler = length*'%'
                    new_search = new_search[:start] + filler + new_search[end:]
                    # Order matches from left to right based on start index
                    if len(matches) == 0:
                        matches.append(new_match)
                    else:
                        for m in matches:
                            if start < m.start():
                                matches.insert(0, new_match)
                                break
                        else:
                            matches.append(new_match)
                search_message = new_search
        # assemble formatted message using indices of matches.
        prev_idx = 0
        for match in matches:
            out_mesage += message[prev_idx:match.start()]
            out_mesage += nxt_log.make_link(match.re.pattern)
            prev_idx = match.end()
        out_mesage += message[prev_idx:]

        return out_mesage

    def format(self, record):
        if isinstance(record.msg, tuple):
            text = record.msg[0]
            original_msg = record.msg
            multi = True
        else:
            text = record.msg
            original_msg = text
            multi = False
        try:
            links = record.links
        except AttributeError:
            links = []
        if links:
            text = self.format_links(text, links)
        msg = '<font face="{}" color="white">{}</font>'.format(FONTS.MONOSPACE, text)
        if multi:
            replacement = (msg, record.msg[1])
        else:
            replacement = msg
        record.msg = replacement
        formatted = super(VisualLogHandler, self).format(record)
        record.msg = original_msg
        return formatted

    def emit(self, record):
        self.signaller.signal.emit(record)

    def update(self, record):
        # A failure here was handed to the editor's excepthook, which logs
        # it, back to here, until the stack ran out and took the host down.
        # It is reported the way logging reports a failed handler, outside
        # the log, and a log whose window is gone stops being written to.
        try:
            # Printed output from before the record goes above it.
            self.target_output_log.flush_output(until=record.created)
            text = self.format(record)
            text += '\n'
            self.target_output_log.write_rich_output(text,
                                                     level=record.levelno)
            if record.levelno == nxt_log.EXECINFO:
                self.target_output_log.draw_while_running()
        except Exception:
            if not _alive(self.target_output_log):
                logging.getLogger('nxt').removeHandler(self)
                return
            self.handleError(record)


class WriteDuper(QtCore.QObject):
    message_written = QtCore.Signal(str, float)

    def __init__(self, orig_obj):
        """Given an object to wrap, and a method to use as write. Produces an
        object that can be used as a proxy for the original to duplicate
        write calls both to given write function as well as to original object.

        Designed for wrapping sys.stdout and sys.stderr to duplicate output.

        :param orig_obj: Object to produce wrapper for
        :type orig_obj: object
        """
        super(WriteDuper, self).__init__()
        self._orig_obj = orig_obj

    def __getattr__(self, attr):
        if attr in self.__dict__:
            return getattr(self, attr)
        return getattr(self._orig_obj, attr)

    def write(self, val):
        self.message_written.emit(val, time.time())
        self._orig_obj.write(val)


class FileTailingThread(QtCore.QThread):
    """A QThread to continuously monitor a file path and signal when text
    is added. On initial start, if the watched file has existing text, the
    the first signal will contain all the initial text.
    """
    new_text = QtCore.Signal(str)

    def __init__(self, path):
        """Watch given path

        :param path: [description]
        :type path: [type]
        """
        super(FileTailingThread, self).__init__()
        self.watch_path = path
        self.last_mtime = 0
        # In bytes, not characters: a character outside English can take
        # several, and seeking by a character count lands mid-line.
        self.last_read_pos = 0
        # Holds the start of a character a write has only half finished,
        # until the rest of it arrives.
        self.decoder = codecs.getincrementaldecoder('utf-8')('replace')

    def run(self):
        while not self.isInterruptionRequested():
            # Consider using a QTimer instead of a thread... -LB
            time.sleep(.2)
            try:
                current_mtime = os.path.getmtime(self.watch_path)
            except OSError:
                # We consume this error because we're watching a file path
                # and the file may be deleted and re-created at any moment.
                continue
            if current_mtime == self.last_mtime:
                continue
            self.last_mtime = current_mtime
            with open(self.watch_path, 'rb') as fp:
                fp.seek(self.last_read_pos)
                new_bytes = fp.read()
            self.last_read_pos += len(new_bytes)
            new_text = self.decoder.decode(new_bytes)
            if new_text:
                self.new_text.emit(new_text)


class OutputLog(DockWidgetBase):
    write_raw = QtCore.Signal(str, float)
    #: Lines each log keeps. Older ones are dropped from the top.
    MAX_LINES = 10000
    #: How long printed output gathers before it is written to the logs, in
    #: ms. A print is several writes, and each write laid the logs out
    #: again, so a node that printed a line at a time ran hundreds of times
    #: slower in the editor than on its own.
    FLUSH_MS = 50

    def __init__(self, graph_model=None, parent=None):
        super(OutputLog, self).__init__('Output Log', graph_model=graph_model,
                                        minimum_height=100, parent=parent)
        self.main_frame = QtWidgets.QFrame(self)
        theme.style(self.main_frame, 'background-color: {RAISED}; border-radius: 0px;')
        self.main_layout = QtWidgets.QVBoxLayout()
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)
        self.setWidget(self.main_frame)
        self.main_frame.setLayout(self.main_layout)

        # Rich Output
        self.rich_output_textedit = OutputTextBrowser(self)
        self.log_filter_button = LogFilterButton()
        self.clear_rich_button = QtWidgets.QPushButton('Clear Log')
        self.clear_rich_button.pressed.connect(self.rich_output_textedit.clear)

        self.running_label = RunningLabel(self)

        self.buttons_layout = QtWidgets.QHBoxLayout()
        self.buttons_layout.addWidget(self.log_filter_button)
        self.buttons_layout.addWidget(self.running_label, stretch=1)
        self.buttons_layout.addWidget(self.clear_rich_button)

        self.rich_output_layout = QtWidgets.QVBoxLayout()
        self.rich_output_layout.setContentsMargins(0, 0, 0, 0)
        self.rich_output_layout.setSpacing(0)
        self.rich_output_layout.addWidget(self.rich_output_textedit)
        self.rich_output_layout.addSpacing(3)
        self.rich_output_layout.addLayout(self.buttons_layout)
        self.rich_output_page = QtWidgets.QWidget()
        self.rich_output_page.setLayout(self.rich_output_layout)
        # Raw Output
        self.raw_output_textedit = OutputTextEdit(self)
        console_locals = {'main_window': parent}
        self.python_edit = PythonConsoleLineEdit(locals=console_locals)

        self.python_layout = QtWidgets.QHBoxLayout()
        self.python_layout.addWidget(QtWidgets.QLabel("Python: "))
        self.python_layout.addWidget(self.python_edit, stretch=1)
        self.clear_raw_button = QtWidgets.QPushButton('Clear Log')
        self.clear_raw_button.pressed.connect(self.raw_output_textedit.clear)
        self.python_layout.addWidget(self.clear_raw_button)

        self.raw_output_layout = QtWidgets.QVBoxLayout()
        self.raw_output_layout.setContentsMargins(0, 0, 0, 0)
        self.raw_output_layout.setSpacing(0)
        self.raw_output_layout.addWidget(self.raw_output_textedit)
        self.raw_output_layout.addSpacing(3)
        self.raw_output_layout.addLayout(self.python_layout)
        self.raw_output_page = QtWidgets.QWidget()
        self.raw_output_page.setLayout(self.raw_output_layout)
        self.write_raw.connect(self.write_raw_output)
        # Tabs
        self.tabs_widget = QtWidgets.QTabWidget()
        self.tabs_widget.addTab(self.rich_output_page, 'Rich Output')
        self.tabs_widget.addTab(self.raw_output_page, 'Raw Output')

        self.main_layout.addWidget(self.tabs_widget)

        # The logs keep only their last MAX_LINES lines, and wrapping can be
        # turned off. See LogView for how a long wrapped log resizes fast.
        for text_edit in self.text_edits():
            text_edit.document().setMaximumBlockCount(self.MAX_LINES)
        self.wrap_action = QtWidgets.QAction('Wrap Lines', self)
        self.wrap_action.setCheckable(True)
        self.wrap_action.setToolTip('Wrap long lines to the width of the '
                                    'log.')
        wrap = user_dir.user_prefs.get(user_dir.USER_PREF.OUTPUT_LOG_WRAP,
                                       True)
        self.wrap_action.setChecked(bool(wrap))
        self.wrap_action.toggled.connect(self.set_wrap_lines)
        self.set_wrap_lines(self.wrap_action.isChecked(), save=False)

        # Output waiting to be written, see write_raw_output.
        self.pending_output = []
        self.flush_timer = QtCore.QTimer(self)
        self.flush_timer.setSingleShot(True)
        self.flush_timer.setInterval(self.FLUSH_MS)
        self.flush_timer.timeout.connect(self.flush_output)
        self.log_watcher = None
        self.wrapped_stdout = None
        self.wrapped_stderr = None
        self.removed_stderr_handler = None
        self.replaced_stderr_handler = None
        self.wrap_std_streams_for_raw_output()

        # Catch-up visual log to file log
        with open(self.parent().nxt.log_file, 'r', encoding='utf-8',
                  errors='replace') as fp:
            catch_up = fp.read()
        catch_up = catch_up.rstrip()  # removing hanging newlines.
        self.rich_output_textedit.appendPlainText(
            break_long_lines(catch_up)[0])

        # Install visual handler to output nxt logging to rich log
        self.visual_handler = VisualLogHandler(self)
        self.visual_handler.addFilter(self.log_filter_button.level_filter)
        nxt_logger = logging.getLogger('nxt')
        nxt_logger.addHandler(self.visual_handler)

    def text_edits(self):
        """The rich and the raw log."""
        return self.rich_output_textedit, self.raw_output_textedit

    def set_wrap_lines(self, wrap, save=True):
        """Wrap long lines in both logs to their width, or not at all.

        :param wrap: True to wrap
        :type wrap: bool
        :param save: remember it in the user preferences
        :type save: bool
        """
        for text_edit in self.text_edits():
            text_edit.set_wrap(wrap)
        if save:
            user_dir.user_prefs[user_dir.USER_PREF.OUTPUT_LOG_WRAP] = bool(wrap)

    def add_menu_actions(self, menu, text_edit):
        """What both logs add to their right click menus."""
        vector_icons.dress_standard_menu(menu)
        menu.addAction(vector_icons.svg('delete'), 'Clear', text_edit.clear)
        menu.addAction(self.parent().app_actions.clear_logs_action)
        menu.addSeparator()
        menu.addAction(self.wrap_action)

    def wrap_std_streams_for_raw_output(self):
        if self.log_watcher:
            self.log_watcher.requestInterruption()
        if self.wrapped_stderr or self.wrapped_stdout:
            logger.debug("std streams already wrapped, not re-wrapping")
            return
        # Make our "Raw Output" log stand in for stdout and stderr
        self.wrapped_stdout = WriteDuper(sys.stdout)
        self.wrapped_stdout.message_written.connect(self.write_raw_output)
        sys.stdout = self.wrapped_stdout
        self.wrapped_stderr = WriteDuper(sys.stderr)
        self.wrapped_stderr.message_written.connect(self.write_raw_output)
        sys.stderr = self.wrapped_stderr

        # Nxt log maintainence
        # nxt's logging goes out stderr and has started before output log,
        # replace existing nxt stdout/err handlers.
        nxt_logger = logging.getLogger('nxt')
        replace_handler = None
        for handler in nxt_logger.handlers:
            if not isinstance(handler, logging.StreamHandler):
                continue
            if handler.stream == sys.__stderr__:
                replace_handler = handler
                break
        if replace_handler:
            self.removed_stderr_handler = replace_handler
            nxt_logger.removeHandler(handler)

            stderr_handler = logging.StreamHandler(self.wrapped_stderr)
            stderr_handler.setLevel(replace_handler.level)
            self.replaced_stderr_handler = stderr_handler
            stderr_handler.setFormatter(nxt_log.nxt_formatter)
            nxt_logger.addHandler(stderr_handler)

    def unwrap_std_streams(self):
        if not (self.wrapped_stdout and self.wrapped_stderr):
            # Not wrapped
            return
        # Wrapping
        sys.stdout = self.wrapped_stdout._orig_obj
        sys.stderr = self.wrapped_stderr._orig_obj
        # Nxt log maintainence
        if self.replaced_stderr_handler:
            nxt_logger = logging.getLogger('nxt')
            nxt_logger.removeHandler(self.replaced_stderr_handler)
            self.replaced_stderr_handler = None
        if self.removed_stderr_handler:
            nxt_logger.addHandler(self.removed_stderr_handler)
            self.removed_stderr_handler = None

    def write_raw_output(self, val, msg_time=0.):
        """Write text to the raw output textedit. May write to the rich out
        if there is a stage model and its current runtime layer is actively
        running.
        The use of the word write here is specific, no newlines are
        added implicitly, must be added
        via input.
        :param msg_time: Optional time when the message was processed,
        if no is given the val will never be logged to the rich log.
        :param val: Text to add to textedit
        :type val: str
        """
        # Gathered and written together, see flush_output.
        self.pending_output.append((val, msg_time))
        if not self.flush_timer.isActive():
            self.flush_timer.start()

    def flush_output(self, until=None):
        """Write the output gathered by write_raw_output to the logs, all of
        it at once.

        :param until: only what was written up to this time, so that a log
            record written next goes after it and before the rest
        :type until: float
        """
        pending = self.pending_output
        if not pending:
            return
        cut = len(pending)
        if until is not None:
            while cut and pending[cut - 1][1] > until:
                cut -= 1
        now, self.pending_output = pending[:cut], pending[cut:]
        if not self.pending_output:
            self.flush_timer.stop()
        if not now:
            return
        self._write_raw_output(''.join(val for val, _ in now))
        if not self.stage_model:
            return
        curr_rt_layer = self.stage_model.current_rt_layer
        if not curr_rt_layer:
            return
        if not self.log_filter_button.level_filter.shows(nxt_log.NODEOUT):
            return
        during = curr_rt_layer.cache_layer.was_during_node_exec
        node_output = []
        for val, msg_time in now:
            if during(msg_time):
                node_output.append(val)
            elif node_output:
                self._write_node_output(''.join(node_output))
                node_output = []
        if node_output:
            self._write_node_output(''.join(node_output))

    def set_stage_model(self, stage_model):
        # Gathered output is told apart by the runs of the model it was
        # gathered under.
        self.flush_output()
        super(OutputLog, self).set_stage_model(stage_model)

    def set_stage_model_connections(self, model, connect):
        self.model_signal_connections = [
            (model.about_to_execute, self.on_about_to_execute),
            (model.build_idx_changed, self.running_label.refresh),
            (model.executing_changed, self.running_label.refresh),
            (model.build_paused_changed, self.running_label.refresh),
        ]
        super(OutputLog, self).set_stage_model_connections(model, connect)
        self.running_label.refresh()

    def on_about_to_execute(self, *_args):
        # Output gathered from the last run is told apart by that run's
        # node times, before a new run takes their place.
        self.flush_output()

    def draw_while_running(self):
        """Draw the log now when a host is running a node.

        A host runs nodes on the thread that draws, so a line logged as a
        node starts, its "Executing:" among them, showed only once the node
        was done. Only build lines are drawn this way, one or two a node,
        so a node that logs a lot is not slowed by it.
        """
        model = self.stage_model
        if (model is None or model.is_standalone or
                not getattr(model, '_running_node', False)):
            return
        self.rich_output_textedit.viewport().repaint()

    def _write_node_output(self, text):
        # Intentionally breaking html syntax here. Printing type(object)
        # was being interpreted as html. <class 'type'>
        self.write_rich_output(text.replace('<', '&lt;'))

    def _write_raw_output(self, val):
        """Write text to the raw output textedit. Dose NOT write to the rich
        output. The use of the word write here is specific, no newlines are
        added implicitly, must be added via input.
        :param val: Text to add to textedit
        :type val: str
        """
        with self.raw_output_textedit.stick_to_bottom.writing():
            self.raw_output_textedit.moveCursor(QtGui.QTextCursor.End)
            val = break_long_lines(
                val, _line_length(self.raw_output_textedit))[0]
            self.raw_output_textedit.insertPlainText(val)

    def write_rich_output(self, val, level=None):
        """Neighbor to write_raw_output. Use of write as naming is specific,
        no newlines created from thin air, must come form input.

        :param val: text to add
        :type val: str
        :param level: logging level to color text as, defaults to None
        :type level: int, optional
        """
        rich = self.rich_output_textedit
        with rich.stick_to_bottom.writing():
            rich.moveCursor(QtGui.QTextCursor.End)
            if val == '\n':
                rich.appendPlainText('')
            else:
                final_newline = False
                if val.endswith('\n'):
                    final_newline = True
                    text = val[:-1]
                else:
                    text = val
                text = break_long_lines(text, _line_length(rich),
                                        html=True)[0]
                color = colors.LOGGING_COLORS.get(level, 'white')
                html = '<font face="{}" color="{}">'.format(FONTS.MONOSPACE,
                                                            color)
                style = ("<style type='text/css'> "
                         "pre {margin: 0; font-family: '%s';} "
                         "</style>" % (FONTS.DEFAULT_FAMILY,))
                text = style + ("<pre>{}</pre>".format(text))
                html += text + '</font>'
                rich.textCursor().insertHtml(html)
                if final_newline:
                    rich.appendPlainText('')

    def tail_file_for_raw_output(self, file_path):
        """Treats the given file as what should be displayed in "raw output"
        Spawns a thread that continually watches given file for modifictions
        and appends new lines to the end of raw output. If this has not been
        called before, and nxt log has wrapped stdout, stdout will be restored
        to default and given file will be appended below. If this has been
        called before, successive calls will replace existing file, and
        continue to append below existing log.

        :param file_path: file to treat as raw output
        :type file_path: str
        """
        self.unwrap_std_streams()
        if self.log_watcher:
            self.log_watcher.requestInterruption()
        self.log_watcher = FileTailingThread(file_path)
        self.log_watcher.new_text.connect(self.write_raw_output)
        self.log_watcher.start()

    def link_clicked(self, link):
        view = self.parent().get_current_view()
        if not view:
            return
        model = view.model
        link = link.toString()
        model.select_and_frame(link)

    def detach_from_logging(self):
        """Stop the nxt logger writing into this log.

        The logger is process wide and outlives the window. Left attached,
        every window ever opened keeps a handler on it, and once one is
        deleted the next message is written into freed widgets, which
        corrupts the heap rather than raising anything.

        The std streams are not unwrapped here. With two windows open each
        wraps the other's wrapper, so putting back what one found would
        take the other's away too.
        """
        visual_handler = getattr(self, 'visual_handler', None)
        if visual_handler is not None:
            logging.getLogger('nxt').removeHandler(visual_handler)

    def showEvent(self, event):
        # Back after a close, which detached it.
        visual_handler = getattr(self, 'visual_handler', None)
        nxt_logger = logging.getLogger('nxt')
        if visual_handler is not None and                 visual_handler not in nxt_logger.handlers:
            nxt_logger.addHandler(visual_handler)
        super(OutputLog, self).showEvent(event)

    def closeEvent(self, event):
        self.flush_output()
        if self.log_watcher:
            self.log_watcher.requestInterruption()
        self.detach_from_logging()
        super(OutputLog, self).closeEvent(event)


#: As wide as a digit, to pad numbers in a proportional font.
FIGURE_SPACE = '\u2007'


class RunningLabel(QtWidgets.QLabel):
    """The node a build is running, beside the log's filter, while it runs.

    Click the node to select and frame it.
    """

    def __init__(self, output_log):
        super(RunningLabel, self).__init__()
        self.output_log = output_log
        self.setTextFormat(QtCore.Qt.RichText)
        self.setTextInteractionFlags(QtCore.Qt.LinksAccessibleByMouse)
        self.setContentsMargins(8, 0, 8, 0)
        self.linkActivated.connect(self.go_to)

    def state(self):
        """What the build is doing, as (verb, node path, number, count), or
        None when no node is running or waiting."""
        model = self.output_log.stage_model
        if model is None or not model.executing:
            return None
        order = model.current_build_order or ()
        idx = model.last_built_idx
        if idx is None or not 0 <= idx < len(order):
            return None
        verb = 'Paused after' if model.build_paused else 'Running'
        return verb, order[idx], idx + 1, len(order)

    def refresh(self, *_args):
        state = self.state()
        if state is None:
            self.clear()
            self.setToolTip('')
            return
        verb, node_path, number, count = state
        # Green running, yellow paused, as the start point and the line a
        # node's code is stopped at are drawn.
        paused = verb != 'Running'
        tint = (colors.PAUSED_LINE_COLOR if paused else
                colors.START_COLOR).name()
        # The count before the rest, its number padded with figure spaces to the
        # count's width, so it holds still while the node name changes.
        padded = str(number).rjust(len(str(count)), FIGURE_SPACE)
        self.setText(
            '<span style="color:{tint}">&#9679;</span> '
            '<span style="color:{dim}">{number} of {count}</span> '
            '<span style="color:{tint}">{verb}</span> '
            '<a href="{path}" style="color:{text}">{path}</a>'.format(
                tint=tint, verb=verb, path=node_path, number=padded,
                count=count, text=theme.TEXT, dim=theme.TEXT_DIM))
        self.setToolTip('Click to select and frame {}'.format(node_path))

    def go_to(self, node_path):
        model = self.output_log.stage_model
        if model is not None:
            model.select_and_frame(node_path)


class StickToBottom(QtCore.QObject):
    """Keeps a log scrolled to the bottom while the user leaves it there.

    Whether to follow new text used to be decided by comparing the scroll
    bar to its maximum just before each write. Resizing the log re-wraps
    its lines, which moves the maximum without moving the bar, so after a
    resize the bar no longer looked like it was at the bottom and the log
    stopped following. Now the decision is only changed by the bar moving,
    and whenever the range changes, a log that was at the bottom is put
    back there.
    """

    def __init__(self, text_edit):
        super(StickToBottom, self).__init__(text_edit)
        self.text_edit = text_edit
        self.bar = text_edit.verticalScrollBar()
        #: Whether the log follows new text to the bottom.
        self.stuck = True
        self.busy = False
        self.bar.valueChanged.connect(self.on_value_changed)
        self.bar.rangeChanged.connect(self.on_range_changed)

    def on_value_changed(self, value):
        if self.busy:
            return
        self.stuck = value >= self.bar.maximum()

    def on_range_changed(self, minimum, maximum):
        if self.stuck:
            self.set_value(maximum)

    def set_value(self, value):
        """Move the bar without it counting as the user scrolling."""
        busy = self.busy
        self.busy = True
        try:
            self.bar.setValue(value)
        finally:
            self.busy = busy

    @contextlib.contextmanager
    def writing(self):
        """Wrap a write: follows it to the bottom if the log was there,
        otherwise leaves the view where the user scrolled it, even though
        writing moves the text cursor to the end.
        """
        stuck = self.stuck
        value = self.bar.value()
        self.busy = True
        try:
            yield
        finally:
            self.busy = False
            self.stuck = stuck
            self.set_value(self.bar.maximum() if stuck else value)


class LogView(ZoomedFont):
    """What the rich and the raw log have in common: following new text to
    the bottom, their right click menu and wrapping.

    Both are plain text views, which lay out and draw only the lines on
    show. A rich text view lays out every line, so with a long log each
    step of a resize re-wrapped all of it, a fifth of a second or more,
    and dragging a splitter or the window beside it crawled. Here a resize
    costs the same with a full log as with an empty one. Colors and links
    are kept as the text's formats.
    """

    def setup_log_view(self, parent):
        self._parent = parent
        self.stick_to_bottom = StickToBottom(self)
        theme.style(self, '{EDITOR_SHEET}')
        self.setReadOnly(True)
        self.zoom_font()

    @property
    def wraps(self):
        return self.lineWrapMode() == QtWidgets.QPlainTextEdit.WidgetWidth

    def set_wrap(self, wrap):
        """Wrap long lines to the log's width, or not at all."""
        self.setLineWrapMode(QtWidgets.QPlainTextEdit.WidgetWidth if wrap
                             else QtWidgets.QPlainTextEdit.NoWrap)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        self._parent.add_menu_actions(menu, self)
        menu.exec_(event.globalPos())


class OutputTextEdit(LogView, QtWidgets.QPlainTextEdit):
    def __init__(self, parent):
        super(OutputTextEdit, self).__init__(parent=parent)
        self.setup_log_view(parent)


class OutputTextBrowser(LogView, QtWidgets.QPlainTextEdit):
    """The rich log: the text the nxt logger writes, in color, with node
    paths that select and frame their node when clicked."""
    anchorClicked = QtCore.Signal(QtCore.QUrl)

    def __init__(self, parent):
        super(OutputTextBrowser, self).__init__(parent=parent)
        self.setup_log_view(parent)
        self.setMouseTracking(True)
        self.anchorClicked.connect(self.parent().link_clicked)
        self._pressed_link = ''

    def anchorAt(self, pos):
        """The link of the text under a point in the viewport, or ''."""
        cursor = self.cursorForPosition(pos)
        # A cursor's format is the character's before it, and the cursor
        # goes to whichever side of a character is nearer the point.
        if pos.x() >= self.cursorRect(cursor).left():
            cursor.movePosition(QtGui.QTextCursor.NextCharacter)
        return cursor.charFormat().anchorHref()

    def mouseMoveEvent(self, event):
        super(OutputTextBrowser, self).mouseMoveEvent(event)
        over = bool(self.anchorAt(event.pos()))
        self.viewport().setCursor(QtCore.Qt.PointingHandCursor if over
                                  else QtCore.Qt.IBeamCursor)

    def mousePressEvent(self, event):
        self._pressed_link = (self.anchorAt(event.pos()) if
                              event.button() == QtCore.Qt.LeftButton else '')
        super(OutputTextBrowser, self).mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super(OutputTextBrowser, self).mouseReleaseEvent(event)
        link, self._pressed_link = self._pressed_link, ''
        # A click, not the end of selecting some text.
        if (link and link == self.anchorAt(event.pos()) and
                not self.textCursor().hasSelection()):
            self.anchorClicked.emit(QtCore.QUrl(link))


class LevelFilter(logging.Filter):
    """The log levels the Output Log shows, as a logging filter.

    Plain Python rather than part of the window: the nxt logger is
    process wide and can ask it after the window and its menu are gone.
    """

    def __init__(self):
        super(LevelFilter, self).__init__()
        self.hidden = set()

    def set_shown(self, lvl, shown):
        if shown:
            self.hidden.discard(lvl)
        else:
            self.hidden.add(lvl)

    def shows(self, lvl):
        return lvl not in self.hidden

    def filter(self, record):
        return self.shows(record.levelno)


class LogFilterButton(QtWidgets.QPushButton):
    VISUAL_LOG_LEVELS = [
        logging.DEBUG,
        logging.INFO,
        logging.WARNING,
        logging.ERROR,
        logging.CRITICAL,
        nxt_log.NODEOUT,
        nxt_log.COMPINFO,
        nxt_log.EXECINFO,
        nxt_log.GRAPHERROR,
        nxt_log.SOCKET
    ]
    PREF_KEY = user_dir.USER_PREF.LOG_FILTERS

    def __init__(self, *args, **kwargs):
        super(LogFilterButton, self).__init__('Filter Log', *args, **kwargs)
        self.menu = QtWidgets.QMenu(self)
        self.lvl_actions = {}
        # What the menu shows, for the log's handler to filter with.
        self.level_filter = LevelFilter()
        for lvl in self.VISUAL_LOG_LEVELS:
            lvl_name = logging.getLevelName(lvl)
            new_action = self.menu.addAction(lvl_name)
            new_action.setCheckable(True)
            new_action.setChecked(True)
            self.lvl_actions[lvl] = new_action
            new_action.toggled.connect(partial(self.level_filter.set_shown,
                                               lvl))
        self.all_action = self.menu.addAction('All')
        self.all_action.setCheckable(True)
        self.all_action.setChecked(True)
        self.setMenu(self.menu)
        self.load_filters_from_pref()
        self.menu.triggered.connect(self.action_triggered)

    def load_filters_from_pref(self):
        pref_filters = user_dir.user_prefs.get(self.PREF_KEY)
        if not pref_filters:
            return
        for lvl, checked in pref_filters.items():
            lvl = int(lvl)
            action = self.lvl_actions.get(lvl)
            if not action:
                continue
            action.setChecked(checked)

    def action_triggered(self, action):
        if action == self.all_action:
            for other_action in self.lvl_actions.values():
                # don't want to recurse this method.
                other_action.setChecked(action.isChecked())
        self.save_filters_to_pref()

    def save_filters_to_pref(self):
        """Saves filter settings to a user preference.
        """
        output = {}
        for lvl, action in self.lvl_actions.items():
            output[lvl] = action.isChecked()
        user_dir.user_prefs[self.PREF_KEY] = output


class PythonConsoleLineEdit(QtWidgets.QLineEdit):
    def __init__(self, locals=None):
        super(PythonConsoleLineEdit, self).__init__('')
        self.console = InteractiveConsole(locals or {}, '<nxt console>')
        self.returnPressed.connect(self.on_return)

    def on_return(self):
        try:
            need_more = self.console.push(self.text())
            if not need_more:
                self.clear()
        except:
            pass


class QtLogStreamHandler(nxt_log.LogRecordStreamHandler):
    """Handles logs by emitting the log record to a QtCore.Signal"""
    @classmethod
    def get_handler(cls, signal):
        """Get the QtLogStreamHandler class with the provided signal
        assigned to it. Meant to only be called once per UI session.
        :param signal: QtCore.Signal that takes a logging.LogRecord
        :return: QtLogStreamHandler
        """
        cls.new_log = signal
        return cls

    def handle_log_record(self, record):
        self.new_log.emit(record)
