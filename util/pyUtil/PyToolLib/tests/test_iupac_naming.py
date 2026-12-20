"""Tests for gui/naming/iupac.py: IUPAC-style atom labels from the bond graph.

Molecules are given as SMILES (graph only: aromaticity and bond orders are
ignored) for public, well-known compounds whose IUPAC numbering is certain.
Run from util/pyUtil:  python -m unittest PyToolLib.tests.test_iupac_naming
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'gui', 'naming'))
import iupac  # noqa: E402


def graph(smiles):
  """element, adj and hydrogens (implicit H counted from a simple valence
  table, bracket H as given) of a SMILES string; atoms are numbered 0, 1 ...
  in SMILES order, H atoms 'H<carrier>.<i>'."""
  tok = re.compile(r'(\[[^\]]+\]|Cl|Br|[BCNOSPFI]|[cnosp]|\(|\)|=|#|-|\.|%\d\d|\d)')
  element, adj, explicit_h, order_sum = {}, {}, {}, {}
  stack, prev, ring, bond = [], None, {}, 1
  for t in tok.findall(smiles):
    if t == '.':
      prev = None
    elif t == '(':
      stack.append(prev)
    elif t == ')':
      prev = stack.pop()
    elif t in '=#-':
      bond = {'=': 2, '#': 3, '-': 1}[t]
    elif t[0].isdigit() or t[0] == '%':
      if t in ring:
        a, b0 = ring.pop(t)
        adj[a].add(prev)
        adj[prev].add(a)
        order_sum[a] += max(bond, b0)
        order_sum[prev] += max(bond, b0)
      else:
        ring[t] = (prev, bond)
      bond = 1
    else:
      i = len(element)
      if t.startswith('['):
        m = re.match(r'\[([A-Za-z][a-z]?)(?:H(\d?))?', t)
        el = m.group(1)
        explicit_h[i] = (int(m.group(2) or 1) if m.group(2) is not None or 'H' in t[1:] else 0)
      else:
        el = t
      aromatic = el.islower()
      element[i] = el.capitalize()
      adj[i] = set()
      order_sum[i] = 1 if aromatic else 0   # an aromatic atom has one extra bond order
      if prev is not None:
        adj[i].add(prev)
        adj[prev].add(i)
        order_sum[i] += bond
        order_sum[prev] += bond
      prev, bond = i, 1
  valence = {'C': 4, 'N': 3, 'O': 2, 'S': 2, 'P': 3, 'B': 3, 'F': 1, 'Cl': 1, 'Br': 1, 'I': 1}
  hydrogens = {}
  for i, el in element.items():
    n = explicit_h[i] if i in explicit_h else max(0, valence.get(el, 0) - order_sum[i])
    if n:
      hydrogens[i] = ['H%d.%d' % (i, k) for k in range(n)]
  return element, adj, hydrogens


def name(smiles, **kw):
  el, adj, hs = graph(smiles)
  return iupac.labels(el, adj, hs, **kw)


class Parent(unittest.TestCase):

  def test_pyridine_n_is_1_and_substituent_low(self):
    # 3-methylpyridine (3-picoline): N1, the methyl on C3
    r = name('Cc1cccnc1')
    self.assertEqual(r.labels[5], 'N1')
    self.assertEqual(r.labels[1], 'C3')
    self.assertEqual(r.labels[0], 'C31')
    self.assertEqual(sorted(r.labels[h] for h in ('H0.0', 'H0.1', 'H0.2')), ['H31A', 'H31B', 'H31C'])
    self.assertFalse(r.problems)

  def test_benzene_lowest_locants(self):
    # 4-hydroxyacetanilide (paracetamol): the ring numbered from a substituted
    # atom, the two substituents on 1 and 4
    r = name('CC(=O)Nc1ccc(O)cc1')
    ring = {r.labels[i] for i in (4, 5, 6, 7, 9, 10)}
    self.assertEqual(ring, {'C1', 'C2', 'C3', 'C4', 'C5', 'C6'})
    subst = sorted(r.labels[i][1] for i in (4, 7))
    self.assertEqual(subst, ['1', '4'])
    # the N substituent (more senior first atom than O? O is senior: O on C1)
    self.assertEqual(r.labels[8], 'O11')
    self.assertEqual(r.labels[3], 'N41')
    self.assertEqual(r.labels[1], 'C42')     # the carbonyl C after the N
    self.assertEqual(r.labels[2], 'O43')

  def test_chain_parent(self):
    # butan-2-ol: chain C1-C4, the O on C2
    r = name('CC(O)CC')
    self.assertEqual(r.labels[2], 'O21')
    self.assertEqual(r.labels[1], 'C2')
    self.assertEqual({r.labels[i] for i in (0, 3, 4)}, {'C1', 'C3', 'C4'})

  def test_ring_before_chain(self):
    # hexylbenzene: the ring is the parent, the chain its substituent
    r = name('CCCCCCc1ccccc1')
    self.assertEqual(r.labels[6], 'C1')
    self.assertEqual([r.labels[i] for i in (5, 4, 3, 2, 1, 0)], ['C11', 'C12', 'C13', 'C14', 'C15', 'C16'])

  def test_nitrogen_ring_system_is_senior(self):
    # 4-phenylpyridine: pyridine (N) is the parent, the phenyl its substituent
    r = name('c1ccc(cc1)-c1ccncc1')
    self.assertEqual(r.labels[9], 'N1')
    self.assertEqual(r.labels[6], 'C4')
    self.assertEqual(r.labels[3], 'C41')
    self.assertEqual({r.labels[i] for i in (0, 1, 2, 3, 4, 5)},
                     {'C41', 'C42', 'C43', 'C44', 'C45', 'C46'})


class Fused(unittest.TestCase):

  def test_naphthalene_interior_atoms(self):
    # 2-methylnaphthalene: 4a / 8a interior, methyl on C2
    r = name('Cc1ccc2ccccc2c1')
    self.assertEqual(r.template, 'naphthalene')
    self.assertEqual(r.labels[1], 'C2')
    self.assertEqual(r.labels[0], 'C21')
    self.assertEqual({r.labels[4], r.labels[9]}, {'C4A', 'C8A'})

  def test_indole(self):
    # 3-methylindole (skatole): N1, methyl on C3, C3a / C7a
    r = name('Cc1c[nH]c2ccccc12')
    self.assertEqual(r.template, 'indole')
    self.assertEqual(r.labels[3], 'N1')
    self.assertEqual(r.labels[1], 'C3')
    self.assertEqual(r.labels[0], 'C31')
    self.assertEqual({r.labels[4], r.labels[9]}, {'C3A', 'C7A'})
    self.assertEqual(r.labels['H3.0'], 'H1')

  def test_caffeine_is_a_purine(self):
    # 1,3,7-trimethyl-3,7-dihydro-1H-purine-2,6-dione
    r = name('Cn1c(=O)c2c(ncn2C)n(C)c1=O')
    self.assertEqual(r.template, 'purine')
    lab = r.labels
    self.assertEqual(lab[1], 'N1')
    self.assertEqual(lab[0], 'C11')                       # 1-methyl
    self.assertEqual(lab[2], 'C6')                        # n1 c(=O) c2: the C=O next to C5
    self.assertEqual(lab[3], 'O61')                       # 6-oxo
    self.assertEqual(lab[13], 'O21')                      # 2-oxo
    self.assertEqual({lab[8], lab[9]}, {'N7', 'C71'})     # 7-methyl
    self.assertEqual({lab[10], lab[11]}, {'N3', 'C31'})   # 3-methyl
    self.assertFalse(r.problems)

  def test_tetrahydro_keeps_the_numbering(self):
    # 1,2,3,4-tetrahydroquinoline: graph only, so still quinoline numbering
    r = name('C1CNc2ccccc2C1')
    self.assertEqual(r.template, 'quinoline')
    self.assertEqual(r.labels[2], 'N1')

  def test_unknown_ring_system_is_reported(self):
    # adamantane: no template -> systematic order, with a note
    r = name('C1C2CC3CC1CC(C2)C3')
    self.assertIsNone(r.template)
    self.assertTrue(r.notes)
    self.assertEqual(len(set(r.labels.values())), len(r.labels))
    self.assertEqual(sum(1 for k in r.labels if isinstance(k, int)), 10)


class Labels(unittest.TestCase):

  def test_suffix_for_a_second_molecule(self):
    r = name('Cc1cccnc1', suffix='B')
    self.assertEqual(r.labels[5], 'N1B')
    self.assertEqual(r.labels[0], 'C31B')
    self.assertIn(r.labels['H0.0'], ('H31BA', 'H31BB', 'H31BC'))
    self.assertTrue(any('longer than 4' in p[2] for p in r.problems))   # H31BA: 5 characters

  def test_one_molecule_only(self):
    el, adj, hs = graph('CC.O')
    with self.assertRaises(ValueError):
      iupac.labels(el, adj, hs)

  def test_chain_into_a_ring(self):
    # 2-benzylpyridine: the CH2 is C21, the phenyl ring C22 ... C27 (from its ipso atom)
    r = name('c1ccnc(c1)Cc1ccccc1')
    self.assertEqual(r.labels[3], 'N1')
    self.assertEqual(r.labels[4], 'C2')
    self.assertEqual(r.labels[6], 'C21')
    self.assertEqual(r.labels[7], 'C22')
    self.assertEqual({r.labels[i] for i in range(7, 13)}, {'C2%d' % k for k in range(2, 8)})
    # a chain into a fused ring and a ring into a chain into a ring (2-[2-(naphthalen-2-yl)ethyl]-1H-indole ...)
    for smi in ('c1ccc2[nH]c(CCc3ccc4ccccc4c3)cc2c1', 'OCCN(CCc1ccccc1)Cc1ccncc1',
                'c1ccc(cc1)CCCC1CCCCC1'):
      r = name(smi)
      self.assertEqual(len(set(r.labels.values())), len(r.labels), smi)

  def test_labels_are_unique(self):
    for smi in ('CC(C)Cc1ccc(cc1)C(C)C(O)=O',              # ibuprofen
                'COc1ccc2[nH]c(C)c(CC(O)=O)c2c1',          # a 5-methoxyindole acetic acid
                'OC(=O)c1ccccc1OC(C)=O'):                  # aspirin
      r = name(smi)
      self.assertEqual(len(set(r.labels.values())), len(r.labels), smi)


if __name__ == '__main__':
  unittest.main()
