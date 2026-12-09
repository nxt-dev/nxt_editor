"""The picture shown while the editor opens fills while the start-up lasts.

It is nxt's mark: the N whole from the start, and the frame around it
faint, showing itself under a water line that rises with the clock toward
nearly full, and the rest of the way when the editor is ready.
"""
# Builtin
import sys
import threading
import time
import unittest
from unittest import mock

# External
from Qt import QtWidgets

import nxt_editor

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from nxt_editor import main_window, splash  # noqa: E402
from nxt_editor.splash import StartupSplash  # noqa: E402


def strong_pixels(image, letter=False):
    """How much of the frame is at full strength, or of the N inside it."""
    left, top, width, height = splash.LETTER
    count = 0
    for x in range(0, image.width(), 4):
        for y in range(0, splash.MARK_PX, 4):
            inside = left <= x < left + width and top <= y < top + height
            if inside == letter and image.pixelColor(x, y).alpha() > 200:
                count += 1
    return count


class HowFullItIs(unittest.TestCase):

    def test_it_starts_empty_and_only_rises(self):
        seen = [splash.waiting_progress(s / 10.0, expected=3.0)
                for s in range(0, 200)]
        self.assertEqual(seen[0], 0.0)
        self.assertEqual(seen, sorted(seen))

    def test_it_is_most_of_the_way_when_the_editor_is_on_time(self):
        self.assertGreater(splash.waiting_progress(3.0, expected=3.0), 0.75)

    def test_it_is_never_full_while_the_editor_is_starting(self):
        late = splash.waiting_progress(600.0, expected=3.0)
        self.assertLessEqual(late, splash.WAITING_FULL)
        self.assertLess(late, 1.0)

    def test_it_is_still_rising_when_the_editor_is_late(self):
        self.assertGreater(splash.waiting_progress(5.0, expected=3.0),
                           splash.waiting_progress(4.0, expected=3.0))

    def test_the_water_is_under_the_mark_when_empty_and_over_when_full(self):
        self.assertGreater(splash.water_level(0.0), splash.MARK_PX)
        self.assertLess(splash.water_level(1.0), 0)


class ThePicture(unittest.TestCase):

    def setUp(self):
        self.screen = StartupSplash(stages=4, expected=3.0)

    def test_the_frame_starts_empty(self):
        picture = self.screen.picture(seconds=0.0, progress=0.0)
        self.assertEqual(strong_pixels(picture), 0)

    def test_the_letter_is_whole_from_the_start(self):
        empty = strong_pixels(self.screen.picture(0.0, 0.0), letter=True)
        full = strong_pixels(self.screen.picture(0.0, 1.0), letter=True)
        self.assertGreater(empty, 0)
        self.assertEqual(empty, full)

    def test_more_of_the_frame_shows_as_it_fills(self):
        seen = [strong_pixels(self.screen.picture(0.0, part / 4.0))
                for part in range(5)]
        self.assertEqual(seen, sorted(seen))
        self.assertGreater(seen[-1], seen[1])

    def test_the_water_moves_with_the_clock(self):
        self.assertNotEqual(self.screen.picture(0.0, 0.5),
                            self.screen.picture(0.4, 0.5))

    def test_what_is_being_done_is_one_line(self):
        self.screen.say('Restoring \nfont \nsize...')
        self.assertEqual(self.screen.message, 'Restoring font size...')

    def test_stages_are_counted(self):
        for message in ('one', 'two'):
            self.screen.advance(message)
        self.assertEqual(self.screen.stage, 2)
        self.assertEqual(self.screen.message, 'two')


class WhenTheEditorIsReady(unittest.TestCase):

    def test_finishing_fills_it(self):
        screen = StartupSplash(stages=3, expected=3.0)
        self.assertLess(screen.progress, 1.0)
        with mock.patch.object(splash, 'remember_seconds') as remember:
            screen.finish(QtWidgets.QWidget())
        self.assertEqual(screen.progress, 1.0)
        self.assertTrue(remember.called)

    def test_it_rises_the_rest_of_the_way_rather_than_jumping(self):
        screen = StartupSplash(stages=3, expected=3.0)
        screen.finished_from = 0.5
        screen.finished_at = 100.0
        middle = screen.progress_at(100.0 + splash.FINISH_SECONDS / 2)
        self.assertGreater(middle, 0.5)
        self.assertLess(middle, 1.0)
        self.assertEqual(screen.progress_at(100.0 + splash.FINISH_SECONDS),
                         1.0)

    def test_how_long_it_took_is_what_the_next_one_expects(self):
        from nxt_editor import user_dir
        before = user_dir.user_prefs.get(splash.SECONDS_PREF)
        try:
            splash.remember_seconds(7.25)
            self.assertEqual(splash.remembered_seconds(), 7.25)
            self.assertEqual(StartupSplash().expected, 7.25)
        finally:
            if before is None:
                user_dir.user_prefs.pop(splash.SECONDS_PREF)
            else:
                user_dir.user_prefs[splash.SECONDS_PREF] = before

    def test_a_time_out_of_all_reason_is_not_believed(self):
        with mock.patch.object(splash, 'EXPECTED_SECONDS', 3.0):
            from nxt_editor import user_dir
            before = user_dir.user_prefs.get(splash.SECONDS_PREF)
            try:
                user_dir.user_prefs[splash.SECONDS_PREF] = 100000
                self.assertEqual(splash.remembered_seconds(), 60.0)
            finally:
                if before is None:
                    user_dir.user_prefs.pop(splash.SECONDS_PREF)
                else:
                    user_dir.user_prefs[splash.SECONDS_PREF] = before


class TheEditorShowsItFromTheStart(unittest.TestCase):

    def test_the_editor_opens_with_it_and_leaves_it_full(self):
        started = time.time()
        window = main_window.MainWindow()
        try:
            screen = window.splash_screen
            self.assertIsInstance(screen, StartupSplash)
            self.assertEqual(screen.stage, main_window.STARTUP_STAGES)
            # Full, or on a desktop about to be.
            self.assertIsNotNone(screen.finished_at)
            self.assertEqual(screen.progress_at(
                screen.finished_at + splash.FINISH_SECONDS), 1.0)
            self.assertNotIn(screen, splash._showing)
            self.assertLess(screen.started - started, 0.5)
            self.assertFalse(window.windowIcon().isNull())
        finally:
            window.close()


class FakeOwnWindow(object):
    """Stands in for the thread and its window."""
    failed = False

    def __init__(self, screen):
        self.screen = screen
        self.settled = threading.Event()
        self.settled.set()
        self.stopped = False

    def start(self):
        pass

    def stop(self):
        self.stopped = True


class FailingOwnWindow(FakeOwnWindow):
    failed = True


class ShownByItsOwnThread(unittest.TestCase):

    def setUp(self):
        can = mock.patch.object(splash, 'can_show_by_itself',
                                return_value=True)
        can.start()
        self.addCleanup(can.stop)
        self.addCleanup(splash.abandon)

    def test_a_start_up_that_fails_takes_the_picture_down(self):
        with mock.patch.object(splash, '_OwnWindow', FakeOwnWindow):
            screen = StartupSplash()
            screen.show()
        shown_by = screen.shown_by
        self.assertIsInstance(shown_by, FakeOwnWindow)
        self.assertFalse(screen.isVisible())
        self.assertIn(screen, splash._showing)
        failing = mock.patch.object(main_window, 'MainWindow',
                                    side_effect=RuntimeError('no editor'))
        with failing, self.assertRaises(RuntimeError):
            nxt_editor.show_new_editor()
        self.assertTrue(shown_by.stopped)
        self.assertIsNone(screen.shown_by)
        self.assertNotIn(screen, splash._showing)

    def test_without_a_window_of_its_own_it_is_a_splash_screen(self):
        with mock.patch.object(splash, '_OwnWindow', FailingOwnWindow):
            screen = StartupSplash()
            screen.show()
        self.assertIsNone(screen.shown_by)
        self.assertTrue(screen.isVisible())
        screen.abandon()
        self.assertFalse(screen.isVisible())

    def test_a_splash_screen_goes_when_the_window_shows(self):
        with mock.patch.object(splash, '_OwnWindow', FailingOwnWindow):
            screen = StartupSplash(expected=3.0)
            screen.show()
        window = QtWidgets.QWidget()
        started = time.time()
        with mock.patch.object(splash, 'remember_seconds'):
            screen.finish(window)
        # Qt's own finish waits a second for a window not shown yet.
        self.assertLess(time.time() - started, 0.5)
        self.assertTrue(screen.isVisible())
        self.assertEqual(screen.progress, 1.0)
        window.show()
        app.processEvents()
        self.assertFalse(screen.isVisible())
        window.close()

    def test_finishing_does_not_wait_for_it(self):
        with mock.patch.object(splash, '_OwnWindow', FakeOwnWindow):
            screen = StartupSplash(expected=3.0)
            screen.show()
        started = time.time()
        with mock.patch.object(splash, 'remember_seconds'):
            screen.finish(QtWidgets.QWidget())
        self.assertLess(time.time() - started, splash.FINISH_SECONDS / 2)
        # Still rising, for the thread to draw.
        self.assertLess(screen.progress_at(screen.finished_at), 1.0)
        self.assertFalse(screen.done_at(screen.finished_at))
        self.assertTrue(screen.done_at(
            screen.finished_at + splash.FINISH_SECONDS))

    def test_a_picture_nobody_finishes_gives_up(self):
        screen = StartupSplash(expected=3.0)
        wait = max(3.0 * splash.GIVE_UP_TIMES, splash.GIVE_UP_SECONDS)
        self.assertFalse(screen.done_at(screen.started + wait - 1))
        self.assertTrue(screen.done_at(screen.started + wait + 1))

    def test_the_switch_interval_is_put_back_after_the_last_one(self):
        before = sys.getswitchinterval()
        self.addCleanup(sys.setswitchinterval, before)
        sys.setswitchinterval(0.005)
        splash._Switching.lower()
        splash._Switching.lower()
        self.assertEqual(sys.getswitchinterval(), splash.SWITCH_SECONDS)
        splash._Switching.restore()
        self.assertEqual(sys.getswitchinterval(), splash.SWITCH_SECONDS)
        splash._Switching.restore()
        self.assertEqual(sys.getswitchinterval(), 0.005)
        # One more than was lowered changes nothing.
        splash._Switching.restore()
        self.assertEqual(sys.getswitchinterval(), 0.005)

    def test_a_time_as_good_as_the_one_kept_is_not_written(self):
        from nxt_editor import user_dir
        before = user_dir.user_prefs.get(splash.SECONDS_PREF)
        try:
            splash.remember_seconds(7.25)
            splash.remember_seconds(7.25 + splash.REMEMBER_STEP / 2)
            self.assertEqual(user_dir.user_prefs[splash.SECONDS_PREF], 7.25)
            splash.remember_seconds(7.25 + splash.REMEMBER_STEP * 2)
            self.assertNotEqual(user_dir.user_prefs[splash.SECONDS_PREF],
                                7.25)
        finally:
            if before is None:
                user_dir.user_prefs.pop(splash.SECONDS_PREF)
            else:
                user_dir.user_prefs[splash.SECONDS_PREF] = before


@unittest.skipUnless(splash.can_show_by_itself(),
                     'Needs a Windows desktop, not the offscreen platform.')
class OnAWindowsDesktop(unittest.TestCase):
    """The real thread and window, for a moment in the middle of the
    screen."""

    def busy(self, seconds):
        # Python code that never sleeps, as building the editor is.
        end = time.time() + seconds
        count = 0
        while time.time() < end:
            count += len(str(count))

    def test_it_moves_while_this_thread_is_busy_and_cleans_up(self):
        interval = sys.getswitchinterval()
        screen = StartupSplash(expected=1.0)
        screen.show()
        shown_by = screen.shown_by
        self.assertIsNotNone(shown_by)
        self.assertFalse(screen.isVisible())
        self.assertEqual(sys.getswitchinterval(), splash.SWITCH_SECONDS)
        self.busy(0.6)
        self.assertGreater(shown_by.frames, 10)
        with mock.patch.object(splash, 'remember_seconds'):
            screen.finish(QtWidgets.QWidget())
        self.busy(splash.FINISH_SECONDS + 0.3)
        shown_by.join(1.0)
        self.assertFalse(shown_by.is_alive())
        self.assertFalse(shown_by.failed)
        self.assertEqual(sys.getswitchinterval(), interval)

    def test_abandoned_it_goes_at_once(self):
        interval = sys.getswitchinterval()
        screen = StartupSplash(expected=5.0)
        screen.show()
        shown_by = screen.shown_by
        self.assertIsNotNone(shown_by)
        splash.abandon()
        self.assertFalse(shown_by.is_alive())
        self.assertEqual(sys.getswitchinterval(), interval)


if __name__ == '__main__':
    unittest.main()
