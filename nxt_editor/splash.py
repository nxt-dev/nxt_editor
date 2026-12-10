"""The picture shown while the editor opens: nxt's mark, the frame around
its N filling like water for as long as the editor takes to start.

The editor is built in one go on the thread that paints, so a window of
Qt's can not move while that happens: it is drawn once and sits there
until the editor is up. On Windows the picture is therefore put on screen
by a thread of its own, in a window of the system's, and keeps moving
whatever the editor is busy with. Elsewhere it is a Qt splash screen,
drawn again each time the start-up says what it is doing.

The thread ends by itself: when the picture is full, when the start-up
fails (see abandon), and at the latest some time after a start-up would
have been over. It takes its window with it and puts Python's switch
interval back.

How full it is goes by the clock rather than by the stages: nearly all of
a start-up is spent in two or three of them, so counting stages left the
water still for most of it. It rises toward nearly full over the time the
last start-up took, and the rest of the way when the editor is ready.
"""
# Builtin
import ctypes
import logging
import math
import os
import sys
import threading
import time

# External
from Qt import QtCore, QtGui, QtWidgets

logger = logging.getLogger('nxt.nxt_editor')

MARK = ':icons/icons/nxt.svg'
# Side of the mark, and the room under it for what is being done.
MARK_PX = 216
MESSAGE_PX = 34
MESSAGE_FONT_PX = 13
# The N in the middle of the mark, which is there from the start: the part
# of the picture inside the frame, as left, top, width, height.
LETTER = (40, 40, 136, 136)
# How faint the frame is where the water has not reached.
EMPTY_OPACITY = 0.22
# The water's surface: how high its waves are, how long, and how many
# lengths a second they travel. Two waves of different lengths, so the
# surface does not look like a ruler's edge sliding sideways.
WAVE_HEIGHT = 5.0
WAVE_LENGTH = 92.0
WAVE_SPEED = 0.55
# The surface is drawn as a line of this many points across the mark.
WAVE_POINTS = 48
# A pulse of light rises through the water this often, in seconds, and the
# light on the surface swells and fades with it.
PULSE_SECONDS = 1.25
PULSE_HEIGHT = 26.0
# How full the frame gets while the editor is still starting, and how long
# the rest takes to rise once it is ready.
WAITING_FULL = 0.9
FINISH_SECONDS = 0.28
# How long a start-up is taken to last before one has been timed, and
# where the time the last one took is kept between sessions.
EXPECTED_SECONDS = 3.0
SECONDS_PREF = 'startup_seconds'
# A start-up this close to the time already kept is not written again.
REMEMBER_STEP = 0.3
# A picture nobody finishes, because the start-up failed, goes by itself
# after this many times the expected start-up, and no sooner than this.
GIVE_UP_TIMES = 4.0
GIVE_UP_SECONDS = 30.0
# How long the thread that shows the picture is given to put its window
# up before a splash screen is shown instead.
OWN_WINDOW_SECONDS = 0.5
# Pictures a second from the thread that shows it.
FRAMES = 40.0
# How often Python lets another thread have a turn while the picture is
# up, in seconds. Its usual 5 ms, taken once for each of the calls a
# picture is made of, left the water moving a few times a second.
SWITCH_SECONDS = 0.0005
# Set to anything to have Qt's splash screen on Windows too.
PLAIN_ENV_VAR = 'NXT_PLAIN_SPLASH'


def water_level(progress, side=MARK_PX, wave=WAVE_HEIGHT):
    """How far down from the top of the mark the still water would be.

    Empty leaves the surface just under the mark and full just over it,
    so the waves do not show at either end.

    :param progress: 0.0 to 1.0
    :rtype: float
    """
    progress = min(max(progress, 0.0), 1.0)
    return (side + wave) - progress * (side + 2 * wave)


def water_path(progress, seconds, side=MARK_PX):
    """The shape of the water in the mark: everything under a surface that
    is at the height progress gives and has moved on with the clock.

    :param progress: 0.0 to 1.0
    :param seconds: the time the surface is drawn for
    :rtype: QtGui.QPainterPath
    """
    level = water_level(progress, side)
    phase = seconds * WAVE_SPEED * 2 * math.pi
    path = QtGui.QPainterPath()
    path.moveTo(0, side + WAVE_HEIGHT * 2)
    for index in range(WAVE_POINTS + 1):
        x = side * index / float(WAVE_POINTS)
        turn = 2 * math.pi * x / WAVE_LENGTH
        y = level + WAVE_HEIGHT * (0.65 * math.sin(turn + phase) +
                                   0.35 * math.sin(turn * 2.3 - phase * 1.7))
        path.lineTo(x, y)
    path.lineTo(side, side + WAVE_HEIGHT * 2)
    path.closeSubpath()
    return path


def waiting_progress(seconds, expected=EXPECTED_SECONDS):
    """How full the frame is this long into a start-up that is expected to
    take so long. Quick at first and ever slower, so it is most of the way
    there when the editor comes up on time and still rising when it is
    late, and never full before the editor is ready.

    :rtype: float
    """
    if seconds <= 0:
        return 0.0
    part = seconds / max(float(expected), 0.2)
    return WAITING_FULL * (1.0 - math.exp(-2.3 * part))


def render(mark, progress, seconds, message='', scale=1.0, font=None):
    """One picture of the start-up: the N whole, its frame faint above the
    water and itself under it, light pulsing up through the water, and
    what is being done written underneath.

    Made of images only, so any thread may call it.

    :param mark: nxt's mark as a QImage, MARK_PX * scale on a side
    :param progress: how full the frame is, 0.0 to 1.0
    :param seconds: the time the water is drawn for
    :param message: what is written under the mark
    :param scale: device pixels to a pixel of the picture
    :param font: the font of the message, made on the main thread. One is
        made here when not given, which only the main thread should do.
    :rtype: QtGui.QImage
    """
    image = QtGui.QImage(int(round(MARK_PX * scale)),
                         int(round((MARK_PX + MESSAGE_PX) * scale)),
                         QtGui.QImage.Format_ARGB32_Premultiplied)
    image.fill(QtCore.Qt.transparent)
    whole = QtCore.QRectF(0, 0, MARK_PX, MARK_PX)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
    painter.scale(scale, scale)
    painter.setOpacity(EMPTY_OPACITY)
    painter.drawImage(whole, mark)
    painter.setOpacity(1.0)
    painter.save()
    water = water_path(progress, seconds)
    painter.setClipPath(water)
    painter.drawImage(whole, mark)
    # Light, on the mark only: drawn over what is already there, where
    # it is there.
    painter.setCompositionMode(QtGui.QPainter.CompositionMode_SourceAtop)
    level = water_level(progress)
    beat = (seconds % PULSE_SECONDS) / PULSE_SECONDS
    swell = 0.5 + 0.5 * math.sin(2 * math.pi * beat)
    glow = QtGui.QLinearGradient(0, level - WAVE_HEIGHT,
                                 0, level + WAVE_HEIGHT * 5)
    glow.setColorAt(0.0, QtGui.QColor(255, 255, 255, int(70 + 70 * swell)))
    glow.setColorAt(1.0, QtGui.QColor(255, 255, 255, 0))
    painter.fillPath(water, glow)
    # The pulse: a band of light that leaves the bottom and fades as it
    # reaches the surface.
    bottom = MARK_PX + PULSE_HEIGHT
    middle = bottom - beat * (bottom - level)
    strength = int(95 * (1.0 - beat) ** 0.6)
    pulse = QtGui.QLinearGradient(0, middle - PULSE_HEIGHT,
                                  0, middle + PULSE_HEIGHT)
    pulse.setColorAt(0.0, QtGui.QColor(255, 255, 255, 0))
    pulse.setColorAt(0.5, QtGui.QColor(255, 255, 255, strength))
    pulse.setColorAt(1.0, QtGui.QColor(255, 255, 255, 0))
    painter.fillRect(QtCore.QRectF(0, middle - PULSE_HEIGHT, MARK_PX,
                                   PULSE_HEIGHT * 2), pulse)
    painter.restore()
    # The N, whole whatever the water is doing.
    painter.save()
    painter.setCompositionMode(QtGui.QPainter.CompositionMode_Source)
    painter.setClipRect(QtCore.QRectF(*LETTER))
    painter.drawImage(whole, mark)
    painter.restore()
    if message:
        if font is None:
            font = QtGui.QFont()
            font.setPixelSize(MESSAGE_FONT_PX)
        painter.setFont(font)
        metrics = QtGui.QFontMetrics(font)
        width = min(metrics.horizontalAdvance(message) + 24, MARK_PX)
        plate = QtCore.QRectF((MARK_PX - width) / 2.0, MARK_PX + 8,
                              width, MESSAGE_PX - 10)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(24, 24, 24, 215))
        painter.drawRoundedRect(plate, 6, 6)
        painter.setPen(QtGui.QColor(240, 240, 240))
        painter.drawText(plate, QtCore.Qt.AlignCenter, metrics.elidedText(
            message, QtCore.Qt.ElideRight, int(width - 12)))
    painter.end()
    return image


def remembered_seconds():
    """How long the last start-up took, or the time one is taken to last.

    :rtype: float
    """
    try:
        from nxt_editor import user_dir
        seconds = float(user_dir.user_prefs.get(SECONDS_PREF,
                                                EXPECTED_SECONDS))
    except Exception:
        return EXPECTED_SECONDS
    return min(max(seconds, 0.5), 60.0)


def remember_seconds(seconds):
    """Keep how long this start-up took, for the next one to fill
    against. Not written when it is as good as what is already kept."""
    try:
        from nxt_editor import user_dir
        seconds = round(float(seconds), 2)
        kept = user_dir.user_prefs.get(SECONDS_PREF)
        if (isinstance(kept, (int, float)) and
                abs(kept - seconds) < REMEMBER_STEP):
            return
        user_dir.user_prefs[SECONDS_PREF] = seconds
    except Exception:
        logger.debug('Could not keep how long the start-up took.',
                     exc_info=True)


def can_show_by_itself():
    """Whether the picture can have a thread and a window of its own: on
    Windows, with a desktop to show it on.

    :rtype: bool
    """
    if sys.platform != 'win32' or os.environ.get(PLAIN_ENV_VAR):
        return False
    app = QtWidgets.QApplication.instance()
    return bool(app) and app.platformName() == 'windows'


class _Switching(object):
    """How often Python lets another thread run, lowered while a picture
    is shown by its own thread and put back when the last of them is gone.

    The thread building the editor holds on to the interpreter for the
    usual five thousandths of a second at a time, which leaves the picture
    a frame every now and then.
    """
    lock = threading.Lock()
    users = 0
    before = None

    @classmethod
    def lower(cls):
        with cls.lock:
            if not cls.users:
                cls.before = sys.getswitchinterval()
                if cls.before > SWITCH_SECONDS:
                    sys.setswitchinterval(SWITCH_SECONDS)
            cls.users += 1

    @classmethod
    def restore(cls):
        with cls.lock:
            if not cls.users:
                return
            cls.users -= 1
            if not cls.users and cls.before is not None:
                sys.setswitchinterval(cls.before)
                cls.before = None


#: The pictures on screen now, to take down if the start-up fails.
_showing = set()


def abandon():
    """Take down every start-up picture at once: the editor did not come
    up, so nothing will say it is ready."""
    for screen in list(_showing):
        screen.abandon()


class StartupSplash(QtWidgets.QSplashScreen):
    """nxt's mark, its frame filling with water while the editor starts.

    :param stages: how many times advance will be called before the
        editor is ready
    :param expected: how long the start-up is expected to take in
        seconds, the time the last one took when not given
    """

    def __init__(self, stages=1, expected=None):
        self.stages = max(int(stages), 1)
        self.stage = 0
        self.message = ''
        self.expected = expected or remembered_seconds()
        self.started = time.time()
        # Set when the editor is ready: when, and how full it was then.
        self.finished_at = None
        self.finished_from = 0.0
        # The sharpest screen's, so the mark is sharp on whichever one
        # the picture is shown.
        self.scale = 1.0
        for screen in QtWidgets.QApplication.screens():
            self.scale = max(self.scale, float(screen.devicePixelRatio()))
        side = int(round(MARK_PX * self.scale))
        self.mark = QtGui.QIcon(MARK).pixmap(
            QtCore.QSize(side, side)).toImage().scaled(
                side, side, QtCore.Qt.IgnoreAspectRatio,
                QtCore.Qt.SmoothTransformation)
        # Made here, on the thread that may ask the application for its
        # font.
        self.font = QtGui.QFont()
        self.font.setPixelSize(MESSAGE_FONT_PX)
        self.shown_by = None
        # The window a splash screen stays up for, see finish.
        self.waiting_for = None
        # What Qt paints first. Clear, so only what is drawn here shows,
        # and with transparency, which is what makes Qt let the desktop
        # show through the window.
        ground = QtGui.QPixmap(MARK_PX, MARK_PX + MESSAGE_PX)
        ground.fill(QtCore.Qt.transparent)
        super(StartupSplash, self).__init__(ground)

    @property
    def progress(self):
        """How full the frame is now, 0.0 to 1.0."""
        return self.progress_at(time.time())

    def progress_at(self, now):
        if self.finished_at is None:
            return waiting_progress(now - self.started, self.expected)
        part = (now - self.finished_at) / FINISH_SECONDS
        # All but there is there: the sum of two times is not exact.
        if part >= 1.0 - 1e-6:
            return 1.0
        # Eased, so it settles rather than stops.
        part = 1.0 - (1.0 - max(part, 0.0)) ** 2
        return self.finished_from + (1.0 - self.finished_from) * part

    def done_at(self, now):
        """Whether the picture has nothing left to show: it is full, or
        the editor never said it was ready.

        :rtype: bool
        """
        if self.finished_at is not None:
            return now >= self.finished_at + FINISH_SECONDS
        return now - self.started > max(self.expected * GIVE_UP_TIMES,
                                        GIVE_UP_SECONDS)

    def show(self):
        _showing.add(self)
        if can_show_by_itself():
            try:
                shown_by = _OwnWindow(self)
                shown_by.start()
                # Its window is up, or it could not make one.
                shown_by.settled.wait(OWN_WINDOW_SECONDS)
                if shown_by.failed:
                    raise RuntimeError('No window of its own.')
                self.shown_by = shown_by
                return
            except Exception:
                logger.debug('The start-up picture falls back to a splash '
                             'screen.', exc_info=True)
                self.shown_by = None
        super(StartupSplash, self).show()

    def advance(self, message=None):
        """The start-up has got one stage further, and says what it is
        doing now.
        """
        self.stage = min(self.stage + 1, self.stages)
        self.say(message)

    def say(self, message=None):
        """Change what is written under the mark."""
        if message is not None:
            self.message = ' '.join(message.split())
        if self.shown_by is None and self.isVisible():
            self.repaint()
            # Only to get it painted: a click or a key now would reach
            # an editor that is half built.
            QtWidgets.QApplication.processEvents(
                QtCore.QEventLoop.ExcludeUserInputEvents)

    def picture(self, seconds=None, progress=None, scale=None):
        """The picture as it is now.

        :param seconds: the time to draw the water for, the time since
            the picture came up when not given
        :param progress: how full to draw it, as full as it is now when
            not given
        :param scale: device pixels to a pixel of the picture, the
            sharpest screen's when not given
        :rtype: QtGui.QImage
        """
        now = time.time()
        if seconds is None:
            seconds = now - self.started
        if progress is None:
            progress = self.progress_at(now)
        return render(self.mark, progress, seconds, self.message,
                      scale or self.scale, self.font)

    def drawContents(self, painter):
        image = self.picture()
        image.setDevicePixelRatio(self.scale)
        painter.drawImage(0, 0, image)

    def finish(self, window):
        """The editor is ready: the water rises the rest of the way, and
        the picture gives way to the window.

        The editor is not held up for it. A picture shown by its own
        thread fills over the window as that comes up and then goes; a
        splash screen is drawn full once and goes when the window shows.
        """
        now = time.time()
        if self.finished_at is None:
            remember_seconds(now - self.started)
            self.finished_from = self.progress_at(now)
            self.finished_at = now
        _showing.discard(self)
        if self.shown_by is not None:
            return
        # Full from here on, whoever asks.
        self.finished_at -= FINISH_SECONDS * 2
        if not self.isVisible():
            return
        self.repaint()
        # QSplashScreen.finish would wait here for the window to be on
        # screen, a second at most, and the window is only shown after
        # this returns. So the picture goes when the window comes.
        if window is None or window.isVisible():
            self.close()
        else:
            self.waiting_for = window
            window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if (watched is self.waiting_for and
                event.type() == QtCore.QEvent.Show):
            watched.removeEventFilter(self)
            self.waiting_for = None
            self.close()
        return False

    def abandon(self):
        """Take the picture down now, the editor ready or not."""
        _showing.discard(self)
        shown_by, self.shown_by = self.shown_by, None
        if shown_by is not None:
            shown_by.stop()
        self.close()


class _OwnWindow(threading.Thread):
    """Shows the picture in a window of the system's, from this thread, so
    it moves while the thread that builds the editor is busy.

    The window takes no clicks and no focus. It comes up in front, as any
    new window does, and is not kept above the others. It goes by itself
    once the picture is full, or when the editor has not said it is ready
    in several times as long as a start-up takes.
    """
    WS_POPUP = 0x80000000
    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_NOACTIVATE = 0x08000000
    # Above the window in front, as a splash screen is, since it never
    # takes the focus to come to the front.
    WS_EX_TOPMOST = 0x00000008
    SW_SHOWNOACTIVATE = 4
    ULW_ALPHA = 2
    PM_REMOVE = 1
    MONITOR_DEFAULTTOPRIMARY = 1
    MDT_EFFECTIVE_DPI = 0

    def __init__(self, screen):
        super(_OwnWindow, self).__init__(name='nxt start-up picture')
        self.daemon = True
        self.screen = screen
        self.stopping = threading.Event()
        #: Set once the window is up or could not be made, see failed.
        self.settled = threading.Event()
        self.failed = False
        self.frames = 0
        self._bind()

    def stop(self):
        self.stopping.set()
        if threading.current_thread() is not self:
            self.join(1.0)

    def _bind(self):
        """Say what the system's functions take and give: left to guess,
        ctypes cuts a handle to 32 bits.
        """
        from ctypes import wintypes
        self.wintypes = wintypes
        user = self.user = ctypes.WinDLL('user32', use_last_error=True)
        gdi = self.gdi = ctypes.WinDLL('gdi32', use_last_error=True)
        handle = ctypes.c_void_p
        user.CreateWindowExW.restype = handle
        user.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
            wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, handle, handle, handle, handle]
        user.DestroyWindow.argtypes = [handle]
        user.ShowWindow.argtypes = [handle, ctypes.c_int]
        user.GetForegroundWindow.restype = handle
        user.GetWindowThreadProcessId.restype = wintypes.DWORD
        user.GetWindowThreadProcessId.argtypes = [
            handle, ctypes.POINTER(wintypes.DWORD)]
        user.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user.MonitorFromWindow.restype = handle
        user.MonitorFromWindow.argtypes = [handle, wintypes.DWORD]
        user.MonitorFromPoint.restype = handle
        user.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user.GetMonitorInfoW.argtypes = [handle, ctypes.c_void_p]
        user.GetDC.restype = handle
        user.GetDC.argtypes = [handle]
        user.ReleaseDC.argtypes = [handle, handle]
        user.UpdateLayeredWindow.argtypes = [
            handle, handle, ctypes.c_void_p, ctypes.c_void_p, handle,
            ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
            wintypes.DWORD]
        user.PeekMessageW.argtypes = [ctypes.c_void_p, handle, wintypes.UINT,
                                      wintypes.UINT, wintypes.UINT]
        user.TranslateMessage.argtypes = [ctypes.c_void_p]
        user.DispatchMessageW.argtypes = [ctypes.c_void_p]
        gdi.CreateCompatibleDC.restype = handle
        gdi.CreateCompatibleDC.argtypes = [handle]
        gdi.CreateDIBSection.restype = handle
        gdi.CreateDIBSection.argtypes = [
            handle, ctypes.c_void_p, wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p), handle, wintypes.DWORD]
        gdi.SelectObject.restype = handle
        gdi.SelectObject.argtypes = [handle, handle]
        gdi.DeleteObject.argtypes = [handle]
        gdi.DeleteDC.argtypes = [handle]

    def run(self):
        _Switching.lower()
        try:
            self._show()
        except Exception:
            self.failed = True
            logger.debug('The start-up picture stopped.', exc_info=True)
        finally:
            _Switching.restore()
            self.settled.set()
            _showing.discard(self.screen)

    def _monitor(self):
        """The screen to show on: the one this program's window in front
        is on, in a host say, or else the one the mouse is on.
        """
        wintypes = self.wintypes
        user = self.user
        front = user.GetForegroundWindow()
        if front:
            process = wintypes.DWORD(0)
            user.GetWindowThreadProcessId(front, ctypes.byref(process))
            if process.value == os.getpid():
                return user.MonitorFromWindow(
                    front, self.MONITOR_DEFAULTTOPRIMARY)
        point = wintypes.POINT()
        user.GetCursorPos(ctypes.byref(point))
        return user.MonitorFromPoint(point, self.MONITOR_DEFAULTTOPRIMARY)

    def _scale(self, monitor):
        """Device pixels to a pixel of the picture on a screen."""
        try:
            core = ctypes.WinDLL('shcore', use_last_error=True)
            core.GetDpiForMonitor.argtypes = [
                ctypes.c_void_p, ctypes.c_int,
                ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint)]
            across, down = ctypes.c_uint(0), ctypes.c_uint(0)
            if core.GetDpiForMonitor(monitor, self.MDT_EFFECTIVE_DPI,
                                     ctypes.byref(across),
                                     ctypes.byref(down)) == 0 and across.value:
                return min(max(across.value / 96.0, 1.0), self.screen.scale)
        except Exception:
            pass
        return self.screen.scale

    def _area(self, monitor):
        """A screen's left, top, right and bottom, or None."""
        wintypes = self.wintypes

        class MonitorInfo(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD),
                        ('rcMonitor', wintypes.RECT),
                        ('rcWork', wintypes.RECT),
                        ('dwFlags', wintypes.DWORD)]
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(MonitorInfo)
        if not self.user.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        area = info.rcMonitor
        return area.left, area.top, area.right, area.bottom

    def _show(self):
        wintypes = self.wintypes
        user, gdi = self.user, self.gdi

        class BitmapHeader(ctypes.Structure):
            _fields_ = [('biSize', wintypes.DWORD),
                        ('biWidth', wintypes.LONG),
                        ('biHeight', wintypes.LONG),
                        ('biPlanes', wintypes.WORD),
                        ('biBitCount', wintypes.WORD),
                        ('biCompression', wintypes.DWORD),
                        ('biSizeImage', wintypes.DWORD),
                        ('biXPelsPerMeter', wintypes.LONG),
                        ('biYPelsPerMeter', wintypes.LONG),
                        ('biClrUsed', wintypes.DWORD),
                        ('biClrImportant', wintypes.DWORD)]

        class Blend(ctypes.Structure):
            _fields_ = [('BlendOp', ctypes.c_ubyte),
                        ('BlendFlags', ctypes.c_ubyte),
                        ('SourceConstantAlpha', ctypes.c_ubyte),
                        ('AlphaFormat', ctypes.c_ubyte)]
        monitor = self._monitor()
        scale = self._scale(monitor)
        first = self.screen.picture(scale=scale)
        width, height = first.width(), first.height()
        area = self._area(monitor)
        if area is None:
            left, top = 200, 200
        else:
            left = area[0] + (area[2] - area[0] - width) // 2
            top = area[1] + (area[3] - area[1] - height) // 2
        style = (self.WS_EX_LAYERED | self.WS_EX_TRANSPARENT |
                 self.WS_EX_TOOLWINDOW | self.WS_EX_NOACTIVATE |
                 self.WS_EX_TOPMOST)
        window = screen_dc = memory = bitmap = previous = None
        try:
            # One of the system's own kinds of window, so none of this
            # thread's code is called back by it.
            window = user.CreateWindowExW(
                style, 'Static', None, self.WS_POPUP, left, top, width,
                height, None, None, None, None)
            if not window:
                raise ctypes.WinError(ctypes.get_last_error())
            screen_dc = user.GetDC(None)
            memory = gdi.CreateCompatibleDC(screen_dc)
            if not screen_dc or not memory:
                raise ctypes.WinError(ctypes.get_last_error())
            header = BitmapHeader()
            header.biSize = ctypes.sizeof(BitmapHeader)
            header.biWidth = width
            # Negative: the first row is the top one, as in a QImage.
            header.biHeight = -height
            header.biPlanes = 1
            header.biBitCount = 32
            bits = ctypes.c_void_p()
            bitmap = gdi.CreateDIBSection(memory, ctypes.byref(header), 0,
                                          ctypes.byref(bits), None, 0)
            if not bitmap or not bits:
                raise ctypes.WinError(ctypes.get_last_error())
            previous = gdi.SelectObject(memory, bitmap)
            size = wintypes.SIZE(width, height)
            where = wintypes.POINT(left, top)
            origin = wintypes.POINT(0, 0)
            blend = Blend(0, 0, 255, 1)
            message = wintypes.MSG()
            count = width * height * 4
            picture = first
            while not self.stopping.is_set():
                # The same bytes the system wants: blue, green, red and
                # alpha, the colors already multiplied by it.
                ctypes.memmove(bits, bytes(picture.constBits())[:count],
                               count)
                user.UpdateLayeredWindow(
                    window, screen_dc, ctypes.byref(where),
                    ctypes.byref(size), memory, ctypes.byref(origin), 0,
                    ctypes.byref(blend), self.ULW_ALPHA)
                if not self.frames:
                    user.ShowWindow(window, self.SW_SHOWNOACTIVATE)
                    self.settled.set()
                self.frames += 1
                while user.PeekMessageW(ctypes.byref(message), window, 0, 0,
                                        self.PM_REMOVE):
                    user.TranslateMessage(ctypes.byref(message))
                    user.DispatchMessageW(ctypes.byref(message))
                if self.screen.done_at(time.time()):
                    break
                self.stopping.wait(1.0 / FRAMES)
                picture = self.screen.picture(scale=scale)
        finally:
            if window:
                user.DestroyWindow(window)
            if previous:
                gdi.SelectObject(memory, previous)
            if bitmap:
                gdi.DeleteObject(bitmap)
            if memory:
                gdi.DeleteDC(memory)
            if screen_dc:
                user.ReleaseDC(None, screen_dc)
