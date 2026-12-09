"""Hydrogen atoms: missing, too many, water without H; and impossible geometry (often in disorder models).

The number of H atoms an atom needs is judged from its geometry, per disorder configuration
(connectivity.configurations): the number of non-H neighbours, the bond lengths and the angles.
Only clear cases are reported; an atom bonded to a metal is left alone (Cp rings, hydrides, alkoxides
make the count unreliable).
"""

import math

from .core import check, Skip
from . import connectivity as conn
from . import elements

SRC = ["practice"]

# X-O single bond to an OH group at least this long (X = neighbour element); shorter: X=O / X-O(-).
# Only C and N: long S-O and P-O bonds are far more often poorly modelled (disordered) sulfonates,
# sulfates and phosphates than acids.
OH_BOND = {"C": 1.37, "N": 1.36}


def _bad_bond(a, n):
  return a.el in "CNO" and n.atom.el in ("C", "N", "O") and not BOND_CNO[0] <= n.d <= BOND_CNO[1]


def _angles(nbs):
  return [conn.angle(nbs[i].vec, nbs[j].vec) for i in range(len(nbs)) for j in range(i + 1, len(nbs))]


def expected_h(atom, heavy, lim):
  """(n H expected, at least n, what it looks like) or None when the geometry does not tell."""
  n = len(heavy)
  d = sorted(x.d for x in heavy)
  if atom.el == "C":
    if n >= 4:
      return 0, False, "4 neighbours"
    if n == 3:
      s = sum(_angles(heavy))
      return (1, False, "pyramidal CH (angle sum %.0f°)" % s) if s < lim["planar_sum"] else (0, False, "planar")
    if n == 2:
      a = _angles(heavy)[0]
      if a > 160:
        return 0, False, "linear"
      if a < lim["sp3_angle"] and d[0] > 1.45:
        return 2, False, "CH2 (angle %.0f°, bonds %.2f/%.2f Å)" % (a, d[0], d[1])
      if a >= lim["sp3_angle"] + 3 and d[0] < 1.45:
        return 1, False, "sp2 CH (angle %.0f°)" % a
      return None
    if n == 1:
      if d[0] < 1.25:
        return None   # C#C-H or isocyanide: can't tell
      if d[0] < 1.42:
        return 2, False, "=CH2, or a ring atom missing a neighbour (C-X %.2f Å, 1 neighbour)" % d[0]
      return 3, False, "CH3 (C-X %.2f Å)" % d[0]
    return None
  if atom.el == "N":
    if n >= 3:
      return 0, False, "3 neighbours"
    if n == 2:
      a = _angles(heavy)[0]
      if d[0] >= 1.44 and a <= 116:
        return 1, False, "amine NH (angle %.0f°, bonds %.2f/%.2f Å)" % (a, d[0], d[1])
      if 1.31 <= d[0] <= 1.38 and d[1] >= 1.43 and 116 <= a <= 130:
        return 1, False, "amide NH (bonds %.2f/%.2f Å, angle %.0f°)" % (d[0], d[1], a)
      return None
    if n == 1:
      if d[0] < 1.22:
        return 0, False, "nitrile"
      if d[0] >= 1.30:
        return (2 if d[0] >= 1.42 else 1), d[0] < 1.42, "NH2 / NH (N-X %.2f Å)" % d[0]
      return None
    return None
  if atom.el == "O":
    if n >= 2:
      return 0, False, "2 neighbours"
    if n == 1:
      x = heavy[0].atom.el
      if x == "N" and sum(1 for m in heavy[0].atom.nb if m.atom.el == "O") > 1:
        return None   # nitrate / nitro: long N-O bonds there are disorder, not N-OH
      if x in OH_BOND and d[0] >= OH_BOND[x]:
        return 1, False, "OH (%s-O %.2f Å)" % (x, d[0])
      return None
    return None
  return None


def _config_text(g):
  return "" if g == 0 else " [group %s]" % g


def analyse(cd):
  """(missing, extra, water) for the structure; cached on cd."""
  cache = cd.__dict__.setdefault("_cache", {})
  if "_hydrogens" not in cache:
    cache["_hydrogens"] = _analyse(cd)
  return cache["_hydrogens"]


def h_lacking(cd):
  """Labels of the atoms whose geometry asks for more H atoms than they have."""
  return {m["atom"] for m in analyse(cd)[0]}


@check("hydrogens", "hydrogens", order=40)
def check_hydrogens(cd, out):
  atoms = conn.build(cd, cd.limits["bond_tolerance"])
  if not any(a.el == "H" for a in atoms) and not any(a.el == "C" for a in atoms):
    raise Skip("no C and no H atoms")
  missing, extra, water = analyse(cd)
  _report(out, missing, extra, water)


def _h_count(a, hs):
  """H atoms on a, weighted by occupancy relative to a's own: 6 half H atoms of a rotating methyl count 3."""
  occ = a.occ if a.occ > 0 else 1.0
  return sum(min(1.0, h.atom.occ / occ) for h in hs)


def _analyse(cd):
  lim = cd.limits
  atoms = conn.build(cd, lim["bond_tolerance"])
  missing, extra, water = [], [], []
  for a in atoms:
    if a.el not in ("C", "N", "O") or any(elements.is_metal(n.atom.el) for n in a.nb):
      continue
    if a.symdis or any(n.atom.symdis for n in a.nb):
      continue   # occupancies and symmetry copies make the count unreliable here
    # H atoms: all that can coexist with a, whatever disorder group they were put in (the H are often put
    # atoms of a disordered region into other groups than the heavy atoms), weighted by occupancy
    hs = [n for n in a.nb if n.atom.el == "H"]
    n_h = _h_count(a, hs)
    found = int(round(n_h))
    valence = {"C": 4, "N": 4, "O": 3}[a.el]   # O: oxonium / bridging water
    short, crowded, isolated = [], [], True
    for g, nbs in conn.configurations(a):
      heavy = [n for n in nbs if n.atom.el != "H"]
      if heavy:
        isolated = False
      if any(_bad_bond(a, n) for n in heavy) or any(
          _bad_bond(n.atom, m) for n in heavy for m in n.atom.nb if conn._compatible(a, m.atom)):
        short = None   # the geometry is broken here or next door (the geometry check reports it): no H count
        break
      n_h_g = _h_count(a, [n for n in nbs if n.atom.el == "H"])
      if len(heavy) > valence or len(heavy) + n_h_g > valence + 0.75:
        crowded.append((g, heavy, n_h_g))
        continue
      e = expected_h(a, heavy, lim)
      if e is None:
        short = None   # one configuration the geometry can't judge: don't report the atom
        break
      want, at_least, what = e
      ok = n_h >= (1 if at_least else want) - 0.25
      if ok:
        short = None   # enough H atoms for at least one configuration
        break
      short.append(dict(atom=a.label, group=g, found=found, want=want, what=what))
    if crowded:
      g, heavy, n_h_g = crowded[0]
      extra.append((a.label + _config_text(g), "%d neighbours: %s" % (
        len(heavy) + round(n_h_g), ", ".join("%s %.2f Å" % (n.atom.label, n.d) for n in sorted(heavy, key=lambda n: n.d)))
        + (" + %g H" % round(n_h_g, 1) if n_h_g else "")))
    if a.el == "O" and isolated and not hs:
      water.append(a.label)
      continue
    if short:
      missing.append(short[0])
  return missing, extra, water


def _report(out, missing, extra, water):
  if missing:
    # one atom in several configurations: report it once
    seen, rows = set(), []
    for m in missing:
      if m["atom"] in seen:
        continue
      seen.add(m["atom"])
      rows.append(m)
    txt = ["%s%s: %s, %d H found" % (m["atom"], _config_text(m["group"]), m["what"], m["found"]) for m in rows]
    out.add("missing_h", "H atoms missing", "%d atom%s" % (len(rows), "s" * (len(rows) != 1)),
            "every C, N and O carries the H atoms its geometry asks for", "warn", SRC,
            "; ".join(txt[:8]) + (" ..." if len(txt) > 8 else ""),
            "Add the missing H atoms (or say in _refine_special_details why they are not in the model, and include "
            "them in the formula).",
            note="H missing? " + "; ".join(txt[:6]) + (" ..." if len(txt) > 6 else ""),
            values=dict(atoms=rows), anchors=dict(atoms=[m["atom"] for m in rows], groups=[[m["atom"]] for m in rows]))
  else:
    out.add("missing_h", "H atoms missing", "none found", "every C, N and O carries the H atoms its geometry asks for",
            "good", SRC, note="no missing H atoms found")
  if extra:
    out.add("too_many_neighbours", "Atoms with too many neighbours", ", ".join(x[0] for x in extra[:8]),
            "C and N at most 4, O at most 2 bonded atoms", "warn", SRC, "; ".join("%s: %s" % x for x in extra[:6]),
            "Too many atoms bonded: H atoms placed twice, a disorder part missing, or atoms too close.",
            note="too many neighbours: " + "; ".join("%s %s" % x for x in extra[:6]),
            anchors=dict(atoms=[x[0].split(" ")[0] for x in extra], groups=[[x[0].split(" ")[0]] for x in extra]))
  if water:
    out.add("water_h", "O atoms without any neighbour or H", ", ".join(water[:8]) + (" ..." if len(water) > 8 else ""),
            "water H atoms located or the reason given", "info", SRC, "",
            "Water (or OH-) without H atoms: try to locate them in the difference map; if not possible, say so and "
            "include them in the formula.",
            note="O without H or neighbours (water H not modelled?): " + ", ".join(water[:8]),
            anchors=dict(atoms=[w.split(" ")[0] for w in water], groups=[[w.split(" ")[0]] for w in water]))


# ---------------------------------------------------------------------------------------------- geometry
BOND_CNO = (1.10, 1.70)  # A: a bond between two of C, N, O outside this range is impossible
TETRA = 109.5
TETRA_DEV = 20.0        # angles at a 4-connected C / N / Si further from 109.5 than this
CLOSE = 1.9             # A: non-bonded C/N/O pairs of one configuration (1,3) closer than this
SHARP = 85.0            # degrees: an angle X-Y-Z at a non-metal Y below this (outside 3- and 4-membered rings)


@check("geometry", "model", order=41)
def check_geometry(cd, out):
  atoms = conn.build(cd, cd.limits["bond_tolerance"])
  bad_angles, close, bad_bonds = [], [], []
  for a in atoms:
    if a.el in ("C", "N", "O"):
      for n in a.nb:
        if _bad_bond(a, n) and a.label < n.atom.label:
          bad_bonds.append(("%s-%s" % (a.label, n.atom.label), n.d))
    if a.el in ("C", "N", "Si"):
      for g, nbs in conn.configurations(a):
        if len(nbs) != 4 or any(elements.is_metal(n.atom.el) for n in nbs):
          continue
        for i in range(4):
          for j in range(i + 1, 4):
            ang = conn.angle(nbs[i].vec, nbs[j].vec)
            if abs(ang - TETRA) > TETRA_DEV and "H" not in (nbs[i].atom.el, nbs[j].atom.el):
              bad_angles.append(("%s-%s-%s" % (nbs[i].atom.label, a.label, nbs[j].atom.label), ang, g))
  # 1,3 pairs within one configuration: too close, or a sharp angle at a non-metal centre that is not
  # part of a 3- or 4-membered ring (chelate bite angles at metals are normal)
  seen = set()
  for a in atoms:
    if a.el not in ("C", "N", "O"):
      continue
    bonded = {n.atom.i for n in a.nb}
    for n1 in a.nb:
      if elements.is_metal(n1.atom.el) or n1.atom.el == "H":
        continue
      for n2 in n1.atom.nb:
        b = n2.atom
        if b.i == a.i or b.i in bonded or b.el not in ("C", "N", "O") or not conn._compatible(a, b):
          continue
        if not conn._compatible(n1.atom, b) or not conn._compatible(a, n1.atom):
          continue
        key = tuple(sorted((a.label, b.label)))
        if key in seen:
          continue
        v = conn.onward(n1, n2)
        d = math.sqrt(sum(x * x for x in v))
        ang = conn.angle(n1.vec, [x - y for x, y in zip(n1.vec, v)])   # at n1: towards a and towards b
        in_small_ring = bool({m.atom.i for m in b.nb} & bonded - {n1.atom.i})
        if d < CLOSE or (ang < SHARP and not in_small_ring):
          seen.add(key)
          close.append((key, d, n1.atom.label))
  if bad_angles or close or bad_bonds:
    bb = sorted(bad_bonds, key=lambda b: min(abs(b[1] - x) for x in BOND_CNO), reverse=True)[:5]
    ba = sorted(bad_angles, key=lambda x: -abs(x[1] - TETRA))[:5]
    bc = sorted(close, key=lambda x: x[1])[:5]
    parts = ["%s %.2f Å" % b for b in bb]
    parts += ["%s %.1f°%s" % (t, ang, _config_text(g)) for t, ang, g in ba]
    parts += ["%s...%s %.2f Å (both on %s)" % (k[0], k[1], d, via) for k, d, via in bc]
    # one atom group per item of the note, in the note's order (a tool can offer 'select these atoms')
    groups = [t.split("-") for t, _ in bb] + [t.split("-") for t, _, _ in ba] + [[k[0], via, k[1]] for k, _, via in bc]
    atoms_l = sorted({lab for t, _, _ in bad_angles for lab in t.split("-")} | {x for k, _, _ in close for x in k}
                     | {lab for t, _ in bad_bonds for lab in t.split("-")})
    out.add("geometry", "Impossible geometry", "%d bond%s, %d angle%s, %d close pair%s" % (
              len(bad_bonds), "s" * (len(bad_bonds) != 1),
              len(bad_angles), "s" * (len(bad_angles) != 1), len(close), "s" * (len(close) != 1)),
            "C/N/O bonds %.2f-%.2f Å; angles at tetrahedral C/N within %g° of 109.5°; no non-bonded C/N/O pair closer "
            "than %.1f Å or at an angle below %g°" % (BOND_CNO[0], BOND_CNO[1], TETRA_DEV, CLOSE, SHARP),
            "warn", SRC, "; ".join(parts),
            "Check the model here (often the minor part of a disorder): restraints (SADI/SAME/RIGU), a better split, "
            "or a different disorder model.",
            note="geometry: " + "; ".join(parts), values=dict(bonds=bad_bonds, angles=bad_angles, close=close),
            anchors=dict(atoms=atoms_l, groups=groups))
  else:
    out.add("geometry", "Impossible geometry", "none", "tetrahedral angles and 1,3 distances plausible", "good", SRC,
            note="no impossible geometry found")
