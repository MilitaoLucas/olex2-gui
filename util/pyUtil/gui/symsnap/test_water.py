"""
gui/symsnap/test_water.py

Fixtures:
  - RA-ART-11-2026-012053 (I-42d): O2W at 1/2,1/2,0 and O3W at 1/2,1/2,1/2,
    both on -4 axes; O1W in a general position, H bond N2-H...O1W.
  - CC-COM-11-2026-007207 (I2/a): O1 on a 2-fold axis.
"""

from ._core import metric, length
from ._water import place_water_h, site_rotations, ortho_matrix, _mul, _angle, OH
from .test_symsnap import CELL as I2A_CELL, _i2a_ops

CELL = (19.5457, 19.5457, 7.7109, 90.0, 90.0, 90.0)

ATOMS = [
  ('C1', 'C', (0.772411, 0.307674, 0.155647)),
  ('C2', 'C', (0.702800, 0.309616, 0.154697)),
  ('C3', 'C', (0.664841, 0.250000, 0.125000)),
  ('C4', 'C', (0.590453, 0.250000, 0.125000)),
  ('C5', 'C', (0.484624, 0.282749, 0.155811)),
  ('Cl1', 'Cl', (0.912672, 0.145196, 0.260820)),
  ('Cl2', 'Cl', (1.029671, 0.250000, 0.125000)),
  ('N1', 'N', (0.808085, 0.250000, 0.125000)),
  ('N2', 'N', (0.550921, 0.302031, 0.172260)),
  ('H1', 'H', (0.803623, 0.345178, 0.173226)),
  ('H2', 'H', (0.684251, 0.349506, 0.182148)),
  ('H5', 'H', (0.446437, 0.305903, 0.154335)),
  ('H2a', 'H', (0.559631, 0.344752, 0.195971)),
  ('O1W', 'O', (0.582982, 0.434648, 0.255527)),
  ('O2W', 'O', (0.5, 0.5, 0.0)),
  ('O3W', 'O', (0.5, 0.5, 0.5)),
  ('Pt1', 'Pt', (0.911993, 0.250000, 0.125000)),
]


def _i42d_ops():
  rows = [((1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, 0)),
          ((-1, 0, 0), (0, -1, 0), (0, 0, 1), (0, 0, 0)),
          ((0, 1, 0), (-1, 0, 0), (0, 0, -1), (0, 0, 0)),
          ((0, -1, 0), (1, 0, 0), (0, 0, -1), (0, 0, 0)),
          ((-1, 0, 0), (0, 1, 0), (0, 0, -1), (0.5, 0, 0.75)),
          ((1, 0, 0), (0, -1, 0), (0, 0, -1), (0.5, 0, 0.75)),
          ((0, -1, 0), (-1, 0, 0), (0, 0, 1), (0.5, 0, 0.75)),
          ((0, 1, 0), (1, 0, 0), (0, 0, 1), (0.5, 0, 0.75))]
  base = [((r[0], r[1], r[2]), r[3]) for r in rows]
  return base + [(rot, tuple(t + 0.5 for t in tr)) for rot, tr in base]


def _check_geometry(cell, o, res):
  G = metric(cell)
  for h in res['h']:
    d = length(G, [h['xyz'][i] - o[i] for i in range(3)])
    assert abs(d - OH) < 0.01, d
  assert abs(res['angle'] - 104.5) < 8.0, res['angle']


def test_site_of_o3w_is_minus_4():
  assert len(site_rotations(CELL, _i42d_ops(), (0.5, 0.5, 0.5))) == 4
  assert len(site_rotations(CELL, _i42d_ops(), (0.5, 0.5, 0.0))) == 4
  assert len(site_rotations(CELL, _i42d_ops(), ATOMS[13][2])) == 1


def test_o3w_one_half_h():
  o = (0.5, 0.5, 0.5)
  res = place_water_h(CELL, _i42d_ops(), o, ATOMS)
  assert res['site'] == 4 and res['option'] == 'A', res
  assert len(res['h']) == 1 and res['positions'] == 4
  assert abs(res['h'][0]['occu'] - 0.5) < 1e-9
  _check_geometry(CELL, o, res)


def test_o2w_one_half_h():
  o = (0.5, 0.5, 0.0)
  res = place_water_h(CELL, _i42d_ops(), o, ATOMS)
  assert res['option'] == 'A' and len(res['h']) == 1, res
  assert abs(res['h'][0]['occu'] - 0.5) < 1e-9
  _check_geometry(CELL, o, res)


def test_o1w_general_two_full_h():
  o = ATOMS[13][2]
  res = place_water_h(CELL, _i42d_ops(), o, ATOMS)
  assert res['site'] == 1 and res['option'] == 'B', res
  assert [round(h['occu'], 6) for h in res['h']] == [1.0, 1.0]
  _check_geometry(CELL, o, res)


def test_twofold_water_one_full_h():
  o = (0.25, 0.326996, 0.5)
  res = place_water_h(I2A_CELL, _i2a_ops(), o, [('O1', 'O', o)])
  assert res['site'] == 2 and res['option'] == 'A', res
  assert abs(res['h'][0]['occu'] - 1.0) < 1e-9
  _check_geometry(I2A_CELL, o, res)


if __name__ == '__main__':
  import sys
  for name, fn in list(globals().items()):
    if name.startswith('test_'):
      fn()
      print('ok', name)
  sys.exit(0)
