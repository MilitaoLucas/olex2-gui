"""Waiting for another program without Olex2 looking hung.

While a script of Olex2's main thread sleeps, Olex2 does not answer Windows. After 5 seconds Windows takes it for
hung, and its window can no longer be brought to the front (taskbar, Alt+Tab), moved or minimised.

  from patient_wait import sleep
  while p.poll() is None:
    sleep(0.5)            # instead of time.sleep(0.5)

Only what Windows itself asks (activate, minimise, size, "are you there?") is answered. Clicks and keys that arrive
while Olex2 waits are taken out of the queue and dropped: left there unread, they kept Windows from bringing Olex2 to
the front again (Alt+Tab, taskbar; 2026-12-14), and nothing acts on them, so nobody can load another structure in the
middle of a job. Timers and everything else stay in the queue; olx.Refresh() would let them through. Pause/Break is
read with GetAsyncKeyState, which does not use the queue.
"""
import sys
import time

STEP = 0.05
_PM_NOREMOVE = 0
_PM_REMOVE = 1
# PM_QS_INPUT: only mouse, keyboard, raw input, touch and pointer messages
_PM_QS_INPUT = 0x1C07 << 16
# at most this many input messages are dropped per look, so a flood cannot hold the wait
_MAX_DROP = 200
_peek = None

if sys.platform[:3] == 'win':
  import ctypes
  from ctypes import wintypes
  # PyDLL keeps Python's lock: what Windows asks for is answered by Olex2's own code, which may call Python
  _peek = ctypes.PyDLL('user32').PeekMessageW
  _peek.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT)
  _peek.restype = wintypes.BOOL


def drop_input():
  """Take the clicks and keys out of the queue without acting on them; returns how many."""
  if _peek is None:
    return 0
  msg = wintypes.MSG()
  n = 0
  while n < _MAX_DROP and _peek(ctypes.byref(msg), None, 0, 0, _PM_REMOVE | _PM_QS_INPUT):
    n += 1
  return n


def answer_windows():
  """Looking into the queue, without taking anything out of it, is when Windows delivers its own questions; the
  clicks and keys are dropped first, so that a switch to Olex2 is not held up behind them."""
  if _peek is not None:
    drop_input()
    _peek(ctypes.byref(wintypes.MSG()), None, 0, 0, _PM_NOREMOVE)


def sleep(seconds):
  end = time.monotonic() + seconds
  while True:
    answer_windows()
    left = end - time.monotonic()
    if left <= 0:
      return
    time.sleep(min(STEP, left))
