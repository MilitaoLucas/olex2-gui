"""Waiting for another program without Olex2 looking hung.

While a script of Olex2's main thread sleeps, Olex2 does not answer Windows. After 5 seconds Windows takes it for
hung, and its window can no longer be brought to the front (taskbar, Alt+Tab), moved or minimised.

  from patient_wait import sleep
  while p.poll() is None:
    sleep(0.5)            # instead of time.sleep(0.5)

Only what Windows itself asks (activate, minimise, size, "are you there?") is answered. Clicks, keys and timers stay
in the queue, so nobody can load another structure in the middle of a job; olx.Refresh() would let them through.
"""
import sys
import time

STEP = 0.05
_PM_NOREMOVE = 0
_peek = None

if sys.platform[:3] == 'win':
  import ctypes
  from ctypes import wintypes
  # PyDLL keeps Python's lock: what Windows asks for is answered by Olex2's own code, which may call Python
  _peek = ctypes.PyDLL('user32').PeekMessageW
  _peek.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT)
  _peek.restype = wintypes.BOOL


def answer_windows():
  """Looking into the queue, without taking anything out of it, is when Windows delivers its own questions."""
  if _peek is not None:
    _peek(ctypes.byref(wintypes.MSG()), None, 0, 0, _PM_NOREMOVE)


def sleep(seconds):
  end = time.monotonic() + seconds
  while True:
    answer_windows()
    left = end - time.monotonic()
    if left <= 0:
      return
    time.sleep(min(STEP, left))
