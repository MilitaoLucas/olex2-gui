"""Finding the copies of a molecule for SAME (same_matching.match_copies); no Olex2 needed."""
import os
import sys
import types
import unittest

RESTRAINTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RESTRAINTS)
for name in ('olex', 'olx'):
  sys.modules.setdefault(name, types.ModuleType(name))
if 'olexFunctions' not in sys.modules:
  of = types.ModuleType('olexFunctions')
  of.OV = types.SimpleNamespace(registerFunction=lambda *a, **k: None, registerMacro=lambda *a, **k: None)
  sys.modules['olexFunctions'] = of
import same_matching as sm


def molecule(labels, elements, bonds):
  """(order, element, adj) of one or more molecules: bonds as pairs of indices into labels."""
  element = dict(zip(labels, elements))
  adj = {l: set() for l in labels}
  for i, j in bonds:
    adj[labels[i]].add(labels[j])
    adj[labels[j]].add(labels[i])
  return list(labels), element, adj


def combine(*mols):
  order, element, adj = [], {}, {}
  for o, e, a in mols:
    order += o
    element.update(e)
    adj.update(a)
  return order, element, adj


# an amide fragment, C1-C2-C3(=O4)-N5-C6, with O last in the file for the second copy
A = molecule(['C1', 'C2', 'C3', 'O4', 'N5', 'C6'], 'CCCONC', [(0, 1), (1, 2), (2, 3), (2, 4), (4, 5)])
B = molecule(['C12', 'C13', 'C14', 'N16', 'C17', 'O15'], 'CCCNCO', [(0, 1), (1, 2), (2, 5), (2, 3), (3, 4)])
# the same atoms, but N and O swapped on C3: another molecule
OTHER = molecule(['C21', 'C22', 'N23', 'C24', 'O25', 'C26'], 'CCNCOC', [(0, 1), (1, 2), (2, 3), (3, 4), (3, 5)])


class TestMatch(unittest.TestCase):
  def test_copy_with_other_labels_and_order(self):
    order, el, adj = combine(A, B)
    res = sm.match_copies(A[0], order, el, adj)
    self.assertEqual(len(res), 1)
    self.assertEqual(res[0], {'C1': 'C12', 'C2': 'C13', 'C3': 'C14', 'O4': 'O15', 'N5': 'N16', 'C6': 'C17'})

  def test_other_molecule_is_not_a_copy(self):
    order, el, adj = combine(A, OTHER)
    self.assertEqual(sm.match_copies(A[0], order, el, adj), [])

  def test_six_copies(self):
    mols = [A]
    for k in range(5):
      labels = ['%s_%d' % (l, k) for l in B[0]]
      mols.append(molecule(labels, 'CCCNCO', [(0, 1), (1, 2), (2, 5), (2, 3), (3, 4)]))
    order, el, adj = combine(*mols)
    res = sm.match_copies(A[0], order, el, adj)
    self.assertEqual(len(res), 5)
    for m in res:
      self.assertEqual(sorted(m), sorted(A[0]))
      for p, t in m.items():
        self.assertEqual(el[p], el[t])
        for q in A[2][p]:
          self.assertIn(m[q], adj[t])

  def test_bigger_molecule_holds_no_whole_copy(self):
    big = molecule(['C31', 'C32', 'C33', 'O34', 'N35', 'C36', 'C37'], 'CCCONCC',
                   [(0, 1), (1, 2), (2, 3), (2, 4), (4, 5), (5, 6)])
    order, el, adj = combine(A, big)
    self.assertEqual(sm.match_copies(A[0], order, el, adj), [])
    # a part of a molecule may be found inside a bigger one
    part = sm.match_copies(['C3', 'O4', 'N5'], order, el, adj)
    self.assertEqual(part, [{'C3': 'C33', 'O4': 'O34', 'N5': 'N35'}])

  def test_equivalent_groups_follow_file_order(self):
    # C7 with two O-C groups, alike by connectivity: O8 goes to O8B, not crosswise to O10B
    bonds = [(0, 1), (1, 2), (1, 4), (2, 3), (4, 5)]
    ref = molecule(['C6', 'C7', 'O8', 'C9', 'O10', 'C11'], 'CCOCOC', bonds)
    cpy = molecule(['C6B', 'C7B', 'O8B', 'C9B', 'O10B', 'C11B'], 'CCOCOC', bonds)
    order, el, adj = combine(ref, cpy)
    m = sm.match_copies(ref[0], order, el, adj)[0]
    self.assertEqual((m['O8'], m['C9'], m['O10'], m['C11']), ('O8B', 'C9B', 'O10B', 'C11B'))

  def test_unconnected_selection(self):
    order, el, adj = combine(A, B)
    self.assertIsNone(sm.match_copies(['C1', 'C6'], order, el, adj))


class CopyRestraints(unittest.TestCase):
  ATOMS = ['C1', 'C2', 'C3', 'O4', 'N5', 'C6', 'H5', 'C12', 'C13', 'C14', 'O15', 'N16', 'C17', 'H16']
  GROUPS = [['C2', 'C3', 'O4', 'N5', 'C6'], ['C13', 'C14', 'O15', 'N16', 'C17'], ['C2B', 'C3B', 'O4B', 'N5B', 'C6B']]

  def test_parse(self):
    self.assertEqual(sm.parse_restraint('FLAT 0.1 C2 C3 O4 N5 C6', self.ATOMS),
                     ('FLAT', ('0.1',), ['C2', 'C3', 'O4', 'N5', 'C6']))
    self.assertEqual(sm.parse_restraint('FLAT C2 > C6', self.ATOMS)[2], ['C2', 'C3', 'O4', 'N5', 'C6'])
    self.assertEqual(sm.parse_restraint('DFIX 1.33 0.02 C3 N5', self.ATOMS), ('DFIX', ('1.33', '0.02'), ['C3', 'N5']))
    for line in ('FLAT_MOL C2 C3', 'SAME C1 > C6', 'DFIX 1.5 C1 C2_$1', 'RIGU', 'AFIX 43', 'FVAR 1.0'):
      self.assertIsNone(sm.parse_restraint(line, self.ATOMS), line)

  def test_flat_goes_to_every_other_copy_once(self):
    flat = ('FLAT', ('0.1',), ['C2', 'C3', 'O4', 'N5', 'C6'])
    new, skipped = sm.map_restraints([flat], self.GROUPS, {}, {})
    self.assertEqual(new, ['FLAT 0.1 C13 C14 O15 N16 C17', 'FLAT 0.1 C2B C3B O4B N5B C6B'])
    self.assertEqual(skipped, 0)
    # a second call with the copies in the file adds nothing
    have = [flat] + [sm.parse_restraint(l, self.ATOMS + ['C2B', 'C3B', 'O4B', 'N5B', 'C6B']) for l in new]
    self.assertEqual(sm.map_restraints(have, self.GROUPS, {}, {})[0], [])

  def test_from_any_copy_and_with_h(self):
    flat = ('FLAT', (), ['C13', 'C14', 'O15', 'N16', 'C17', 'H16'])
    parent = {'H5': 'N5', 'H16': 'N16'}
    children = {'N5': ['H5'], 'N16': ['H16']}
    new, skipped = sm.map_restraints([flat], self.GROUPS, parent, children)
    self.assertEqual(new, ['FLAT C2 C3 O4 N5 C6 H5'])   # the third copy has no H on N: not copied
    self.assertEqual(skipped, 1)

  def test_across_copies_not_copied(self):
    sadi = ('SADI', ('0.02',), ['C3', 'N5', 'C14', 'N16'])
    self.assertEqual(sm.map_restraints([sadi], self.GROUPS, {}, {}), ([], 0))


class AllMatch(unittest.TestCase):
  COPIES = [{'C3': 'C14', 'N5': 'N16'}, {'C3': 'C3B', 'N5': 'N5B'}]

  def test_every_copy(self):
    lines, there = sm.plan_allmatch('dfix', ['1.33', '0.02'], ['C3', 'N5'], self.COPIES, [])
    self.assertEqual(lines, ['DFIX 1.33 0.02 C3 N5', 'DFIX 1.33 0.02 C14 N16', 'DFIX 1.33 0.02 C3B N5B'])
    self.assertEqual(there, 0)

  def test_already_there_is_left_out(self):
    existing = [('DFIX', ('1.330', '0.02'), ['N16', 'C14'])]
    lines, there = sm.plan_allmatch('DFIX', ['1.33', '0.02'], ['C3', 'N5'], self.COPIES, existing)
    self.assertEqual(lines, ['DFIX 1.33 0.02 C3 N5', 'DFIX 1.33 0.02 C3B N5B'])
    self.assertEqual(there, 1)
    # Olex2 saves DFIX 1.33 0.02 as DFIX 1.33: the default esd is filled in
    saved = [('DFIX', ('1.33',), ['C3', 'N5'])]
    self.assertEqual(sm.plan_allmatch('DFIX', ['1.33', '0.02'], ['C3', 'N5'], self.COPIES, saved)[1], 1)
    # another value is another restraint
    self.assertEqual(len(sm.plan_allmatch('DFIX', ['1.35'], ['C3', 'N5'], self.COPIES, existing)[0]), 3)


if __name__ == '__main__':
  unittest.main()
