"""patient_wait.sleep: as long as asked, and Windows' questions answered meanwhile."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import patient_wait


class Sleep(unittest.TestCase):
  def test_time_and_answers(self):
    calls, real = [], patient_wait.answer_windows
    patient_wait.answer_windows = lambda: (calls.append(1), real())
    try:
      start = time.monotonic()
      patient_wait.sleep(0.3)
      took = time.monotonic() - start
    finally:
      patient_wait.answer_windows = real
    self.assertTrue(0.29 <= took < 0.6, took)
    self.assertGreaterEqual(len(calls), 4)


if __name__ == '__main__':
  unittest.main()
