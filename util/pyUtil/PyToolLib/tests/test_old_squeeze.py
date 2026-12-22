"""
PyToolLib/tests/test_old_squeeze.py: the .hkl of an old SQUEEZE made into .hkl + .fab (PyToolLib/old_squeeze.py).

  python -m unittest discover -s util/pyUtil/PyToolLib/tests -p test_old_squeeze.py
"""
import math
import os
import random
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import old_squeeze as S

LINE = '   2   0   0  501920  208449' + ' ' * 54 + '542636    7.12    0.00  1.0000'
RES = 'TITL x\nCELL 0.7 5 6 7 90 90 90\nWGHT 0.1\nFVAR       2.00000 0.5\nC1 1 0.1 0.2 0.3 11 0.05\nHKLF 4\nEND\n'


def made(n=400, c=0.4, centric=True):
  """The lines of a file with a known c."""
  rnd, out = random.Random(1), []
  for i in range(n):
    f, a = rnd.uniform(20, 60), rnd.uniform(1, 15)
    b = 0 if centric else rnd.uniform(1, 15)
    phi = 0 if centric else rnd.uniform(0, 2 * math.pi)
    after = abs(complex(f * math.cos(phi), f * math.sin(phi)) - c * complex(a, b)) ** 2
    out.append('%4d%4d%4d%8.0f%8.0f%s%8.0f%8.2f%8.2f%8.4f' % (i % 20 + 1, i // 20, 1, after * 100, 500, ' ' * 52,
                                                             f * f * 100, a, b, 1))
  return out


class OldSqueeze(unittest.TestCase):
  def test_read(self):
    self.assertEqual(S.read([LINE, '']), [(2, 0, 0, '   2   0   0  542636  208449', 7.12, 0.0)])

  def test_other_files_are_left_alone(self):
    for line in ('   2   0   0  501920  208449', '   2   0   0  501920  208449   1  0.7107', LINE.replace('542636', 'x42636'),
                 LINE[:40] + '1.0' + LINE[43:], 'data_x'):
      self.assertIsNone(S.read([line]), line)
    self.assertIsNone(S.read([]))

  def test_scale(self):
    self.assertAlmostEqual(S.solvent_scale(made()), 0.4, 2)
    self.assertAlmostEqual(S.solvent_scale(made(4000, centric=False)), 0.4, 2)
    self.assertIsNone(S.solvent_scale(made(50)))
    self.assertEqual(S.overall_scale(RES), 2.0)
    self.assertIsNone(S.overall_scale('TITL'))

  def test_abin(self):
    t = S.add_abin(RES)
    self.assertIn('WGHT 0.1\nABIN\nFVAR', t)
    self.assertEqual(S.add_abin(t), t)

  def test_convert(self):
    d = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, d, ignore_errors=True)
    base = os.path.join(d, 'I')
    old = '\n'.join(made())
    for e, t in (('.hkl', old), ('.res', RES)):
      with open(base + e, 'w') as f:
        f.write(t)
    read = lambda e: open(base + e).read()
    scales = []
    def unique(rows, symmetry, scale):
      scales.append(scale)
      return [r[:3] + (scale * r[4], scale * r[5]) for r in rows]
    with mock.patch.object(S, 'unique', unique):
      self.assertEqual(S.convert(base, None, base + '.res'), (400, True))
      self.assertIsNone(S.convert(base, None, base + '.res'))   # done already
    self.assertAlmostEqual(scales[0], 0.2, 2)
    self.assertEqual(read('_old_squeeze.hkl'), old)
    self.assertTrue(all(len(l) == 28 for l in read('.hkl').splitlines()))
    self.assertIn('ABIN', read('.res'))
    self.assertEqual(len(read('.fab').splitlines()), 402)


if __name__ == '__main__':
  unittest.main()
