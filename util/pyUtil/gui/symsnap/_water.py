"""
gui/symsnap/_water.py

Pure-Python placement of water H atoms that respects the site symmetry of the
O atom, testable without Olex2.

HADD puts two H atoms on a water as if the O were in a general position. When
the O sits on a symmetry element (2-fold, -4, mirror, ...) the site symmetry
copies those H atoms, and the result is too many H or overlapping ones. Here
the site-symmetry group of the O is used directly:

  - Option A: one unique H. Its images under the site group are the water's
    H atoms (2-fold: the two H of one water, occupancy 1; -4: four positions,
    two orientations, occupancy 1/2 each). Needs an image at a water angle.
  - Option B: two unique H at a water angle (the general-position case, or a
    site where no single H gives a water angle). Each is copied by the site
    group; the occupancy is 2 / (number of positions).

Directions are scored on hydrogen bonds to N/O/F/S/Cl/Br/I around the O,
symmetry images included; directions into other atoms are rejected.

Occupancies returned are SHELX style (number in the cell = occupancy x number
of general positions), i.e. chemical occupancy / site order of the H itself.
"""

from __future__ import annotations
import itertools
import math

from ._core import _apply, _toward, _with_identity, metric, length, snap_to_site

OH = 0.85            # A, X-ray O-H distance used to place the H
HOH = 104.5          # degrees, target water angle
HOH_TOL = 8.0        # degrees accepted around the target
ACCEPTORS = {'N', 'O', 'F', 'S', 'CL', 'BR', 'I'}
NEAR = 3.6           # A, environment radius around the O
N_DIRECTIONS = 4000


# ---------------------------------------------------------------------------
# geometry helpers
# ---------------------------------------------------------------------------

def ortho_matrix(cell) -> tuple:
  """Fractional -> Cartesian matrix (a along x, b in the xy plane)."""
  a, b, c = cell[:3]
  al, be, ga = [math.radians(v) for v in cell[3:6]]
  ca, cb, cg, sg = math.cos(al), math.cos(be), math.cos(ga), math.sin(ga)
  v = math.sqrt(max(0.0, 1 - ca * ca - cb * cb - cg * cg + 2 * ca * cb * cg))
  return ((a, b * cg, c * cb),
          (0.0, b * sg, c * (ca - cb * cg) / sg),
          (0.0, 0.0, c * v / sg))


def _mul(M, x) -> tuple:
  return tuple(sum(M[i][j] * x[j] for j in range(3)) for i in range(3))


def _inv3(M) -> tuple:
  (a, b, c), (d, e, f), (g, h, i) = M
  det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
  return (((e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det),
          ((f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det),
          ((d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det))


def _mm(A, B) -> tuple:
  return tuple(tuple(sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _sub(a, b):
  return tuple(a[i] - b[i] for i in range(3))


def _dot(a, b):
  return sum(a[i] * b[i] for i in range(3))


def _norm(a):
  return math.sqrt(_dot(a, a))


def _angle(u, v) -> float:
  c = _dot(u, v) / (_norm(u) * _norm(v))
  return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def fibonacci_sphere(n: int = N_DIRECTIONS) -> list:
  golden = math.pi * (3 - math.sqrt(5))
  out = []
  for i in range(n):
    z = 1 - 2 * (i + 0.5) / n
    r = math.sqrt(max(0.0, 1 - z * z))
    out.append((r * math.cos(golden * i), r * math.sin(golden * i), z))
  return out


# ---------------------------------------------------------------------------
# site symmetry and environment
# ---------------------------------------------------------------------------

def site_rotations(cell, ops, x, tol: float = 0.05) -> list:
  """Cartesian rotation matrices of the operators that map x onto itself."""
  G = metric(cell)
  M = ortho_matrix(cell)
  Mi = _inv3(M)
  rots = []
  for op in _with_identity(ops):
    y = _toward(_apply(op, x), x)
    if length(G, _sub(y, x)) < tol:
      R = _mm(_mm(M, op[0]), Mi)
      if not any(all(abs(R[i][j] - S[i][j]) < 1e-6 for i in range(3) for j in range(3)) for S in rots):
        rots.append(R)
  return rots


def environment(cell, ops, centre, atoms, radius: float = NEAR) -> list:
  """
    [(label, element, cartesian offset from centre)] of every atom image within
    radius of centre (fractional), the centre atom's own images left out.
    """
  M = ortho_matrix(cell)
  out = []
  ops = _with_identity(ops)
  for label, element, xyz in atoms:
    seen = []
    for op in ops:
      y0 = _toward(_apply(op, xyz), centre)
      for shift in itertools.product((-1, 0, 1), repeat=3):
        y = tuple(y0[i] + shift[i] for i in range(3))
        d = _mul(M, _sub(y, centre))
        r = _norm(d)
        if r < 0.3 or r > radius:
          continue
        if any(_norm(_sub(d, s)) < 0.05 for s in seen):
          continue
        seen.append(d)
        out.append((label, element.upper(), d))
  return out


# ---------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------

def _hbond(h, env) -> tuple:
  """(quality 0..1, acceptor label) of the best H bond from an H at offset h."""
  best = (0.0, None)
  for label, element, a in env:
    if element not in ACCEPTORS:
      continue
    d = _norm(_sub(a, h))
    if not 1.5 < d < 2.7:
      continue
    ang = _angle(_sub((0, 0, 0), h), _sub(a, h))   # O-H...A
    if ang < 110:
      continue
    q = max(0.0, 1 - ((d - 1.9) / 0.8) ** 2) * min(1.0, (ang - 110) / 50)
    if q > best[0]:
      best = (q, label)
  return best


def _clear(h, env) -> float:
  """Smallest distance from the H to a non-H atom (inf if none); H...H >= 1.8 else 0."""
  m = math.inf
  for _, element, a in env:
    d = _norm(_sub(a, h))
    if element == 'H':
      if d < 1.8:
        return 0.0
      continue
    m = min(m, d)
  return m


def _orbit(u, rots) -> list:
  out = []
  for R in rots:
    v = _mul(R, u)
    if not any(_dot(v, w) > 0.999 for w in out):
      out.append(v)
  return out


def place_water_h(cell, ops, o_xyz, atoms, own_h=(), hoh: float = HOH) -> dict:
  """
    Choose the H positions of the water at o_xyz (fractional).

    atoms: [(label, element, xyz)] of the structure (the O itself may be in it);
    own_h: labels of this water's present H atoms, ignored as environment.
    hoh: H-O-H angle to aim for, degrees.

    Returns {'site': order of the O site, 'option': 'A' or 'B',
             'h': [{'xyz', 'occu' (SHELX), 'chem_occu', 'acceptor', 'quality'}],
             'angle': H-O-H angle reached, 'positions': H positions around O}
    or {} if no direction is free.
    """
  M = ortho_matrix(cell)
  Mi = _inv3(M)
  rots = site_rotations(cell, ops, o_xyz)
  env = [e for e in environment(cell, ops, o_xyz, atoms) if e[0] not in own_h]

  cands = []
  for u in fibonacci_sphere():
    h = tuple(OH * c for c in u)
    clear = _clear(h, env)
    if clear < 1.9:
      continue
    q, acc = _hbond(h, env)
    cands.append({'u': u, 'q': q, 'acc': acc, 'clear': min(clear, 3.0),
                  'orbit': _orbit(u, rots)})
  if not cands:
    return {}

  def tie(c):
    return 0.01 * c['clear']

  best = None
  # Option A: a single unique H whose images give the water angle
  for c in cands:
    orb = c['orbit']
    if len(orb) < 2:
      continue
    dev = min(abs(_angle(orb[0], w) - hoh) for w in orb[1:])
    if dev > HOH_TOL:
      continue
    chem = 2.0 / len(orb)
    score = c['q'] - 0.02 * dev + 0.15 * chem + 0.05 + tie(c)
    if best is None or score > best[0]:
      best = (score, 'A', [c], _angle(orb[0], min(orb[1:], key=lambda w: abs(_angle(orb[0], w) - hoh))))

  # Option B: two unique H at a water angle
  top = sorted(cands, key=lambda c: c['q'] + tie(c), reverse=True)[:80]
  for c1, c2 in itertools.combinations(top, 2):
    ang = _angle(c1['u'], c2['u'])
    dev = abs(ang - hoh)
    if dev > HOH_TOL:
      continue
    if any(_dot(c2['u'], w) > 0.999 for w in c1['orbit']):
      continue
    n = len(c1['orbit']) + len(c2['orbit'])
    chem = 2.0 / n
    if chem > 1.0 + 1e-6:
      continue
    pos = [tuple(OH * x for x in w) for w in c1['orbit'] + c2['orbit']]
    if min(_norm(_sub(p, q)) for p, q in itertools.combinations(pos, 2)) < 1.0:
      continue
    score = (c1['q'] + c2['q']) / 2 - 0.02 * dev + 0.15 * chem + (tie(c1) + tie(c2)) / 2
    if best is None or score > best[0]:
      best = (score, 'B', [c1, c2], ang)

  if best is None:
    return {}
  _, option, chosen, ang = best
  positions = sum(len(c['orbit']) for c in chosen)
  chem = 2.0 / positions
  G = metric(cell)
  hs = []
  for c in chosen:
    frac = tuple(o_xyz[i] + v for i, v in enumerate(_mul(Mi, tuple(OH * x for x in c['u']))))
    frac, k = snap_to_site(G, ops, frac, 0.1)
    hs.append({'xyz': frac, 'occu': chem / k, 'chem_occu': chem,
               'acceptor': c['acc'], 'quality': c['q']})
  return {'site': len(rots), 'option': option, 'h': hs, 'angle': ang, 'positions': positions}
