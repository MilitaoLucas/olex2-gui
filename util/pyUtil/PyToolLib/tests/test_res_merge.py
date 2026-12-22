import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import res_merge as M

OWN = """TITL x
CELL 0.71073 7.772741 8.721603 10.863736 90 102.9832 90
SFAC C H O
UNIT 24 44 22

L.S. 2
BOND $H
acta
WGHT 0.026032 0.016491
FVAR 3.676755 0.51234
REM <olex2.extras>
REM </olex2.extras>

O20   3    10.316334  0.843817  0.212261  11.00000  0.01878  0.02462 =
 0.02739 -0.00740  0.00329  0.00274
AFIX 147
H20   2     0.273463  0.502031  0.605954  11.00000 -1.50000
AFIX 0
C11   1     0.485796  0.580809  0.300118  21.00000  0.02098
HKLF 4
END
Q1 1 0.5 0.3 0.2 11 0.05 0.16
"""
THEN = """TITL imported from CIF
CELL 0.71073 7.7727 8.7216 10.8637 90 102.983 90
SFAC C H O
UNIT 24 44 22

L.S. 2
WGHT 0.026032 0.016491
FVAR 3.676755 0.51234

O20   3     0.316330  0.843820  0.212260  11.00000  0.01880  0.02460 =
 0.02740 -0.00740  0.00330  0.00270
AFIX 147 1.003
H20   2     0.273000  0.502000  0.606000  11.00000  0.05620
AFIX 0
C11   1     0.485800  0.580800  0.300120  10.51234  0.02100
HKLF 4
END
"""


class ResMerge(unittest.TestCase):
  def merged(self, *pairs):
    now = THEN
    for a, b in pairs:
      self.assertIn(a, now)
      now = now.replace(a, b)
    return M.merge(THEN, now, OWN)

  def test_nothing_changed(self):
    self.assertEqual(M.merge(THEN, THEN.replace('imported', 'x'), OWN), OWN)

  def test_scale_reset(self):
    out = self.merged(('FVAR 3.676755', 'FVAR 1'))
    self.assertIn('FVAR 1 0.51234\n', out)
    self.assertIn('BOND $H\nacta\n', out)
    self.assertIn(' 10.316334  0.843817', out)
    self.assertIn('-1.50000', out)

  def test_deleted_atom(self):
    h = THEN[THEN.index('AFIX 147'):THEN.index('C11 ')]
    out = self.merged((h, ''))
    self.assertNotIn('H20', out)
    self.assertNotIn('AFIX', out)
    self.assertIn('C11   1     0.485796', out)
    self.assertTrue(out.endswith('Q1 1 0.5 0.3 0.2 11 0.05 0.16\n'))

  def test_renamed_atom_keeps_its_numbers(self):
    out = self.merged(('O20 ', 'O99 '))
    self.assertNotIn('O20 ', out)
    line = out[out.index('O99 '):].split('AFIX')[0].replace('=', ' ').split()
    self.assertEqual(line, ['O99', '3', '10.316334', '0.843817', '0.212261', '11.00000', '0.01878', '0.02462',
                            '0.02739', '-0.00740', '0.00329', '0.00274'])

  def test_isotropic_atom(self):
    out = self.merged(("0.01880  0.02460 =\n 0.02740 -0.00740  0.00330  0.00270", "0.02120"))
    self.assertIn('O20   3     0.316330  0.843820  0.212260  11.00000  0.02120\n', out)

  def test_restraint_and_part_added(self):
    out = self.merged(('WGHT', 'DFIX 1.5 C11 O20\nWGHT'), ('O20   3', 'PART 1\nO20   3'), ('AFIX 147', 'PART 0\nAFIX 147'))
    self.assertIn('DFIX 1.5 C11 O20\nWGHT', out)
    self.assertLess(out.index('PART 1'), out.index('O20   3    10.316334'))

  def test_restraint_removed(self):
    then = THEN.replace('WGHT', 'DFIX 1.5 C11 O20\nWGHT')
    own = OWN.replace('BOND', 'DFIX 1.5 C11 O20\nBOND')
    self.assertNotIn('DFIX', M.merge(then, THEN, own))

  def test_element_added(self):
    out = self.merged(('SFAC C H O\nUNIT 24 44 22', 'SFAC C H O N\nUNIT 22 44 22 2'))
    self.assertIn('SFAC C H O N\nUNIT 22 44 22 2\n', out)
    self.assertEqual(out.count('SFAC'), 1)

  def test_no_atoms_left(self):
    with self.assertRaises(ValueError):
      M.merge(THEN, THEN[:THEN.index('O20')] + 'HKLF 4\nEND\n', OWN)


if __name__ == '__main__':
  unittest.main()
