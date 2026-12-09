"""Who is bonded to whom, from the atom sites of the CIF: symmetry and disorder parts respected.

Bonds come from distances (sum of covalent radii + a tolerance), not from the CIF's _geom_bond loop:
SHELXL leaves bonds to H out of that loop by default. Atoms of different non-zero disorder groups are
never bonded. An atom in a negative group (disorder about a special position) is not bonded to its own
symmetry copies.
"""

import math
import re

from cctbx import crystal
from cctbx.eltbx import covalent_radii

from . import elements

MAX_BOND = 3.2   # A: no covalent bond is longer (search radius)


def _radius(e):
  try:
    return covalent_radii.table(e).radius()
  except Exception:  # unknown element: no bonds
    return None


def _part(v):
  try:
    return int(str(v).strip())
  except ValueError:  # '.', '?', 'A' (letters are allowed in CIF): no group / its own group
    return 0 if str(v).strip() in (".", "?", "") else str(v).strip()


class Atom(object):
  __slots__ = ("i", "label", "el", "site", "part", "occ", "nb", "assembly", "special", "symdis")

  def __init__(self, i, label, el, site, part, occ, assembly=None):
    self.i, self.label, self.el, self.site, self.part, self.occ = i, label, el, site, part, occ
    self.assembly = assembly
    self.nb = []   # [Neighbour]
    self.special = False   # on a special position
    self.symdis = False    # bonded to a symmetry copy of a partly occupied atom: disorder across a symmetry element

  def __repr__(self):
    return "Atom(%s)" % self.label


class Neighbour(object):
  """A bonded atom: its image (sym, as x,y,z) and the bond vector (vec, Cartesian) from the atom. rot: the
  image's rotation in Cartesian space, which turns the image's own bond vectors into this frame (onward())."""
  __slots__ = ("atom", "d", "vec", "sym", "rot")

  def __init__(self, atom, d, vec, sym, rot=None):
    self.atom, self.d, self.vec, self.sym, self.rot = atom, d, vec, sym, rot


def onward(n1, n2):
  """The vector from an atom a to n2, a neighbour of a's neighbour n1 (n2 in n1.atom.nb): n2's bond vector is
  given for n1.atom's own position and must be turned by n1's symmetry image first (9 December 2026: O1...O2
  'both on Te1' 1.83 A, really 2.87 A, from adding an unturned vector of a Te1 on a threefold axis)."""
  v = n2.vec
  if n1.rot is not None:
    r = n1.rot
    v = [r[3 * k] * v[0] + r[3 * k + 1] * v[1] + r[3 * k + 2] * v[2] for k in range(3)]
  return [x + y for x, y in zip(n1.vec, v)]


def _cart_rot(uc, r):
  """O * R * O^-1 (row-major 9-tuples) for a fractional rotation R; None for the identity."""
  if tuple(r) == (1, 0, 0, 0, 1, 0, 0, 0, 1):
    return None
  o, f = uc.orthogonalization_matrix(), uc.fractionalization_matrix()
  mul = lambda a, b: [sum(a[3 * i + k] * b[3 * k + j] for k in range(3)) for i in range(3) for j in range(3)]
  return mul(mul(o, [float(x) for x in r]), f)


def _compatible(a, b):
  """Can a and b be present in the same unit cell at the same time? Group 0 goes with everything; two
  groups of one disorder (assembly) exclude each other; groups of different assemblies are independent."""
  pa, pb = a.part, b.part
  if pa == 0 or pb == 0 or pa == pb:
    return True
  return a.assembly is not None and b.assembly is not None and a.assembly != b.assembly


def build(cd, tolerance=0.45):
  """[Atom] with their neighbours (bonded atoms, with the bond vector from the atom). Cached on cd."""
  key = ("_connectivity", tolerance)
  cache = cd.__dict__.setdefault("_cache", {})
  if key not in cache:
    cache[key] = _build(cd, tolerance)
  return cache[key]


def _build(cd, tolerance):
  xs = cd.xs
  parts, assemblies = {}, {}
  lab = cd.block.get("_atom_site_label")
  grp = cd.block.get("_atom_site_disorder_group")
  asm = cd.block.get("_atom_site_disorder_assembly")
  if lab is not None and grp is not None:
    parts = {str(l): _part(g) for l, g in zip(lab, grp)}
  if lab is not None and asm is not None:
    assemblies = {str(l): (None if str(a).strip() in (".", "?", "") else str(a).strip()) for l, a in zip(lab, asm)}
  atoms = []
  for i, s in enumerate(xs.scatterers()):
    e = elements.el(s.scattering_type)
    atoms.append(Atom(i, s.label, e, s.site, parts.get(s.label, 0), s.occupancy, assemblies.get(s.label)))
  radii = [_radius(a.el) for a in atoms]
  sst = xs.site_symmetry_table()
  site_sym = {}
  for a in atoms:
    a.special = sst.is_special_position(a.i)
    if a.special:
      site_sym[a.i] = list(sst.get(a.i).matrices())
  uc = xs.unit_cell()
  asu = xs.asu_mappings(buffer_thickness=MAX_BOND)
  pat = crystal.pair_asu_table(asu)
  pat.add_all_pairs(distance_cutoff=MAX_BOND)
  table = pat.extract_pair_sym_table()
  for i, d_sym in enumerate(table):
    for j, ops in d_sym.items():
      a, b = atoms[i], atoms[j]
      if radii[i] is None or radii[j] is None or not _compatible(a, b):
        continue
      lim = radii[i] + radii[j] + tolerance
      for op in ops:
        d = uc.distance(a.site, op * b.site)
        if d < 0.4 or d > lim:
          continue
        _bond(uc, site_sym, a, b, op, d)
        _bond(uc, site_sym, b, a, op.inverse(), d)
  return atoms


def _bond(uc, site_sym, a, b, op, d):
  """b (moved by op) is bonded to a. The pair table lists one image per orbit of a's site symmetry: an atom on
  a special position gets the other images from its site symmetry operations."""
  for m in site_sym.get(a.i, (None,)):
    o = op if m is None else m.multiply(op)
    identity = o.is_unit_mx() and o.t().is_zero()
    # a negative group (disorder about a special position): no bonds to symmetry copies of that group
    if not identity and isinstance(a.part, int) and a.part < 0 and a.part == b.part:
      continue
    if not identity and a.occ < 0.95 and b.occ < 0.95 and a.part == b.part:
      a.symdis = b.symdis = True
    sj = o * b.site
    _add(a, Neighbour(b, d, uc.orthogonalize([sj[k] - a.site[k] for k in range(3)]), o.as_xyz(),
                      _cart_rot(uc, o.r().as_double())))


def _add(a, n):
  """Add a neighbour once (pairs of an atom with its own symmetry copies come in both directions)."""
  for m in a.nb:
    if m.atom is n.atom and all(abs(x - y) < 1e-3 for x, y in zip(m.vec, n.vec)):
      return
  a.nb.append(n)


def angle(v1, v2):
  n1 = math.sqrt(sum(x * x for x in v1))
  n2 = math.sqrt(sum(x * x for x in v2))
  c = sum(x * y for x, y in zip(v1, v2)) / (n1 * n2)
  return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def configurations(atom):
  """The neighbour sets of an atom, one per disorder group among its neighbours: [(group, [Neighbour])].

  An atom in group 0 bonded to atoms of groups 1 and 2 sees two configurations, {0, 1} and {0, 2}."""
  if isinstance(atom.part, int) and atom.part > 0 or isinstance(atom.part, str):
    return [(atom.part, atom.nb)]
  def key(n):
    # a negative group: each symmetry image is another orientation of the disordered molecule
    neg = isinstance(n.atom.part, int) and n.atom.part < 0
    return (n.atom.assembly, n.atom.part, n.sym if neg else None)
  groups = sorted({key(n) for n in atom.nb if n.atom.part != 0}, key=str)
  if not groups:
    return [(0, atom.nb)]
  # one configuration per group; with several assemblies around one atom this is a simplification
  # (no combinations), good enough for counting neighbours
  return [(g if a is None else "%s%s" % (a, g), [n for n in atom.nb if n.atom.part == 0 or key(n) == (a, g, s)])
          for a, g, s in groups]
