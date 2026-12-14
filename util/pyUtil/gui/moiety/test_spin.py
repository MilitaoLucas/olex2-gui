"""
gui/moiety/test_spin.py

Run from parent directory:  python -m pytest moiety/test_spin.py -v
"""

from .parser import parse_moiety_string
from .charges import infer_charges, best_guess
from .spin import (electron_count, unpaired, couple, estimate, tau4, ion_oxidation,
                   metal_environments, summary_text)


def frags(s):
  return best_guess(infer_charges(parse_moiety_string(s)))


# ---------------------------------------------------------------------------
# One centre
# ---------------------------------------------------------------------------

def test_d_counts():
  assert electron_count('Cu', 2) == ('d', 9)
  assert electron_count('Fe', 3) == ('d', 5)
  assert electron_count('Pt', 2) == ('d', 8)
  assert electron_count('Cr', 6) == ('d', 0)
  assert electron_count('Zn', 2) == ('d', 10)
  assert electron_count('Fe', 9) is None

def test_f_counts():
  assert electron_count('Gd', 3) == ('f', 7)
  assert electron_count('Eu', 2) == ('f', 7)
  assert electron_count('La', 3) == ('f', 0)
  assert electron_count('Lu', 3) == ('f', 14)
  assert electron_count('U', 4) == ('f', 2)

def test_simple_centres():
  assert unpaired('Cu', 2)[0] == 1
  assert unpaired('Cr', 3)[0] == 3
  assert unpaired('Zn', 2)[0] == 0
  assert unpaired('Gd', 3)[0] == 7
  assert unpaired('Dy', 3)[0] == 5

def test_high_and_low_spin():
  assert unpaired('Mn', 2)[:2] == (5, [1, 5])
  assert unpaired('Fe', 3)[0] == 5
  assert unpaired('Fe', 3, {'cn': 6, 'donors': {'C'}})[0] == 1     # ferricyanide
  assert unpaired('Fe', 2, {'cn': 6, 'donors': {'C'}})[0] == 0     # ferrocyanide
  assert unpaired('Co', 3)[0] == 0
  assert unpaired('Co', 2)[0] == 3
  assert unpaired('Ru', 2)[0] == 0                                 # 4d: low spin

def test_d8():
  assert unpaired('Ni', 2, {'cn': 6, 'donors': {'N'}})[:2] == (2, [2])
  assert unpaired('Ni', 2, {'cn': 4, 'donors': {'N'}, 'tau4': 0.05})[:2] == (0, [0, 2])
  assert unpaired('Ni', 2, {'cn': 4, 'donors': {'Cl'}, 'tau4': 0.95})[0] == 2
  assert unpaired('Pd', 2)[0] == 0
  assert unpaired('Pt', 2)[0] == 0

def test_tau4():
  assert abs(tau4([90, 90, 90, 90, 180, 180])) < 1e-9
  assert abs(tau4([109.5] * 6) - 1) < 1e-9

def test_ion_oxidation():
  assert ion_oxidation({'Cr': 1, 'O': 4}, -2) == ('Cr', 6)
  assert ion_oxidation({'Co': 1, 'Cl': 4}, -2) == ('Co', 2)
  assert ion_oxidation({'C': 6, 'Fe': 1, 'N': 6}, -3) is None


# ---------------------------------------------------------------------------
# Coupling
# ---------------------------------------------------------------------------

def test_couple():
  assert couple([1, 1]) == [0, 2]
  assert couple([1, 1, 1]) == [1, 3]
  assert couple([5, 5]) == [0, 2, 4, 6, 8, 10]
  assert couple([]) == [0]


# ---------------------------------------------------------------------------
# Whole structures
# ---------------------------------------------------------------------------

def test_three_copper_ii():
  # ef3078, grown: 3 Cu(II), 2 terephthalate, 2 neutral N4 ligands; charge +2, 505 electrons
  f = frags("3(Cu), 2(C8 H4 O4), 2(C14 H14 N4)")
  for x in f:
    if x.formula_string == 'Cu':
      x.charge, x.charge_confidence = 2, 'user'
    if x.formula_string == 'C14 H14 N4':
      x.charge = 0
  r = estimate(f, 505)
  assert r['multiplicity'] == 4
  assert r['lowest'] == 2
  assert r['possible'] == [2, 4]
  assert r['notes'] == []
  assert 'Cu(II) d9' in summary_text(r)

def test_organic_closed_shell():
  r = estimate(frags("C6 H6"), 42)
  assert r['multiplicity'] == 1
  assert r['possible'] == [1]
  assert summary_text(r) == "multiplicity 1 (closed shell)"

def test_odd_electrons_without_metal():
  r = estimate(frags("C6 H5"), 41)
  assert r['multiplicity'] == 2
  assert r['notes']

def test_charge_unknown_metal_is_noted():
  f = parse_moiety_string("Fe, C6 H6")
  r = estimate(f, None)
  assert any('charge unknown' in n for n in r['notes'])

def test_parity_mismatch():
  # one Cu(II) but an even electron count: a radical ligand, or a wrong charge
  f = frags("Cu, 2(Cl)")
  r = estimate(f, 29 + 34 + 1)          # pretend one more electron
  assert r['multiplicity'] % 2 == 1     # odd multiplicity for an even count
  assert r['notes']

def test_chromate_closed_shell():
  r = estimate(frags("2(K), Cr O4"), 2 * 19 + 24 + 32 - 0)
  assert r['multiplicity'] == 1


# ---------------------------------------------------------------------------
# Surroundings from a model
# ---------------------------------------------------------------------------

def _model(atoms):
  return {'aunit': {'residues': [{'number': 0, 'class': 'default', 'atoms': atoms}]}}

def test_square_planar_from_model():
  # Ni at the origin of a 10 A cubic cell, four N in a square
  pos = [(0.2, 0, 0), (-0.2, 0, 0), (0, 0.2, 0), (0, -0.2, 0)]
  atoms = [{'label': 'Ni1', 'type': 'Ni', 'crd': [(0, 0, 0)], 'neighbours': [1, 2, 3, 4]}]
  atoms += [{'label': f'N{i}', 'type': 'N', 'crd': [p], 'neighbours': [0]} for i, p in enumerate(pos, 1)]
  env = metal_environments(_model(atoms), (10, 10, 10, 90, 90, 90))
  e = env['Ni'][0]
  assert e['cn'] == 4 and e['donors'] == {'N'}
  assert e['tau4'] < 0.01
  assert unpaired('Ni', 2, e)[0] == 0

def test_symmetry_neighbour_from_model():
  # the second N is the inverted copy of the first: matrix -x,-y,-z
  inv = ((-1, 0, 0), (0, -1, 0), (0, 0, -1), (0, 0, 0))
  atoms = [{'label': 'Cu1', 'type': 'Cu', 'crd': [(0, 0, 0)], 'neighbours': [1, (1, 2.0, inv)]},
           {'label': 'N1', 'type': 'N', 'crd': [(0.2, 0, 0)], 'neighbours': [0]}]
  env = metal_environments(_model(atoms), (10, 10, 10, 90, 90, 90))
  assert env['Cu'][0]['cn'] == 2
