"""Bond lengths against typical values: which bonds look unusual, and by how much.

Pure Python (no cctbx), so it is tested without Olex2. Meant as a pointer for the
chemist, not a verdict: the reference values are rough averages and the bonding
environment is guessed from the bond list in the CIF.

Each bond is scored as  z = (d - d_ref) / sqrt(sigma_ref^2 + su^2).

d_ref, sigma_ref, in this order of preference:
  1. the table below (averages after Allen et al., 1987, International Tables C 9.5).
     An atom's environment is its number of neighbours that are not metals
     (4 ~ sp3, 3 ~ sp2, 2 ~ sp for carbon), counted for one disorder alternative
     (PART 0 plus the PART with most neighbours); bonds inside a planar 5- or 6-ring of
     three-connected atoms use the aromatic entries. Several entries can fit one
     bond (C=C and conjugated C-C are both C3-C3): the nearest one is taken.
  2. X-H: nuclear distances (neutron, Allen & Bruno 2010) for aspherical (NoSpherA2),
     neutron and electron refinements; the shorter apparent X-ray distances for
     spherical atoms. H atoms whose positions are constrained (riding, AFIX) are not judged.
  3. anything else (metals, rare pairs): the sum of covalent radii (Cordero et al.,
     2008) with a wide spread. Rough on purpose.
"""

import math
import re

# element+environment  element+environment  d  sigma  description
# environment: digits = allowed numbers of non-metal neighbours (C34 = 3 or 4), none = any
_TABLE = """
C4 C4 1.530 0.015 C(sp3)–C(sp3)
C4 C3 1.507 0.015 C(sp3)–C(sp2)
C4 C2 1.466 0.015 C(sp3)–C(sp)
C3 C3 1.470 0.020 C(sp2)–C(sp2) single
C3 C3 1.331 0.013 C=C
C3 C2 1.430 0.020 C(sp2)–C(sp)
C3 C2 1.310 0.020 C=C (allene)
C2 C2 1.183 0.015 C≡C
C2 C2 1.380 0.020 C(sp)–C(sp) single
C4 N3 1.469 0.014 C(sp3)–N
C4 N4 1.499 0.015 C(sp3)–N⁺
C4 N2 1.465 0.020 C(sp3)–N=
C3 N3 1.380 0.030 C(sp2)–N
C3 N3 1.334 0.014 C–N (amide)
C3 N2 1.279 0.010 C=N
C3 N2 1.410 0.030 C(sp2)–N=
C3 N2 1.330 0.025 C–N= (delocalised)
C3 N4 1.470 0.020 C(sp2)–N⁺
C2 N1 1.136 0.010 C≡N
C2 N2 1.150 0.020 C≡N (isocyanide)
C2 N3 1.350 0.030 C(sp)–N
C1 N1 1.150 0.020 C≡N (cyanide)
C1 O1 1.140 0.020 C≡O (carbonyl ligand)
C4 O2 1.432 0.018 C(sp3)–O
C3 O2 1.362 0.015 C(sp2)–O (enol, aryl ether)
C3 O2 1.336 0.015 C–O (ester, acid)
C3 O1 1.210 0.012 C=O
C3 O1 1.231 0.012 C=O (amide)
C3 O1 1.254 0.015 C–O (carboxylate)
C2 O1 1.160 0.020 C=O (ketene, CO₂)
C4 S2 1.817 0.015 C(sp3)–S
C3 S2 1.760 0.020 C(sp2)–S
C3 S1 1.671 0.020 C=S
C4 S3 1.810 0.020 C(sp3)–S (sulfoxide)
C3 S3 1.790 0.020 C(sp2)–S (sulfoxide)
C4 S4 1.779 0.015 C(sp3)–S (sulfone)
C3 S4 1.763 0.015 C(sp2)–S (sulfone)
C4 F 1.399 0.020 C(sp3)–F
C4 F 1.335 0.015 C–F (CF₂, CF₃)
C3 F 1.355 0.015 C(sp2)–F
C4 Cl 1.780 0.020 C(sp3)–Cl
C3 Cl 1.735 0.015 C(sp2)–Cl
C4 Br 1.950 0.025 C(sp3)–Br
C3 Br 1.895 0.015 C(sp2)–Br
C4 I 2.150 0.030 C(sp3)–I
C3 I 2.095 0.015 C(sp2)–I
C P 1.800 0.030 C–P
C Si 1.860 0.020 C–Si
C B 1.580 0.030 C–B
C Se 1.930 0.030 C–Se
N3 N3 1.420 0.030 N–N
N N 1.400 0.040 N–N single
N2 N2 1.240 0.020 N=N
N2 N3 1.360 0.030 N–N=
N1 N2 1.130 0.020 N=N (azide, terminal)
N3 O1 1.220 0.015 N–O (nitro)
N3 O1 1.300 0.020 N–O (N-oxide)
N3 O1 1.250 0.020 N–O (nitrate)
N3 O2 1.400 0.030 N–O
N2 O2 1.400 0.030 N–O (oxime)
N2 O1 1.200 0.030 N=O
S4 O1 1.436 0.015 S=O (sulfone)
S4 O1 1.470 0.020 S–O (sulfate, sulfonate)
S3 O1 1.497 0.015 S=O (sulfoxide)
S4 O2 1.580 0.030 S–O (ester)
S4 N3 1.633 0.020 S–N (sulfonamide)
S4 N2 1.570 0.030 S=N
S N 1.700 0.040 S–N
S2 S2 2.048 0.020 S–S
P4 O1 1.489 0.020 P=O
P4 O1 1.520 0.030 P–O (phosphate)
P O2 1.590 0.030 P–O
P N 1.660 0.040 P–N
P4 S1 1.950 0.020 P=S
P S2 2.100 0.040 P–S
P F 1.570 0.030 P–F
B F 1.380 0.030 B–F
B3 O 1.370 0.030 B(trigonal)–O
B4 O 1.470 0.030 B(tetrahedral)–O
B N 1.560 0.050 B–N
B B 1.750 0.070 B–B
Si O 1.630 0.020 Si–O
Si N 1.740 0.030 Si–N
Si Si 2.350 0.020 Si–Si
O O 1.470 0.020 O–O
Cl O 1.430 0.020 Cl–O (perchlorate)
"""

# bonds inside an aromatic ring (6- or 5-membered)
_RING = """
6 C C 1.384 0.013 C–C (aromatic)
6 C N 1.337 0.015 C–N (aromatic)
6 N N 1.340 0.020 N–N (aromatic)
5 C C 1.400 0.030 C–C (5-ring, aromatic)
5 C N 1.350 0.030 C–N (5-ring, aromatic)
5 C O 1.360 0.020 C–O (5-ring, aromatic)
5 C S 1.710 0.020 C–S (5-ring, aromatic)
5 N N 1.350 0.030 N–N (5-ring, aromatic)
5 N O 1.400 0.030 N–O (5-ring, aromatic)
5 N S 1.630 0.030 N–S (5-ring, aromatic)
"""

# X-H: element+environment  d  sigma
_H_NUCLEAR = """
C4 1.090 0.015
C3 1.083 0.012
C2 1.055 0.020
N 1.020 0.025
O 0.980 0.030
S 1.338 0.020
B 1.190 0.050
Si 1.480 0.030
P 1.400 0.040
"""
_H_XRAY = """
C4 0.980 0.040
C3 0.950 0.040
C2 0.930 0.040
N 0.880 0.050
O 0.840 0.060
S 1.200 0.080
B 1.100 0.080
"""

# Cordero et al. (2008) covalent radii, Å (low-spin values for Mn, Fe, Co)
_RADII = dict(
  H=0.31, He=0.28, Li=1.28, Be=0.96, B=0.84, C=0.76, N=0.71, O=0.66, F=0.57, Ne=0.58, Na=1.66, Mg=1.41,
  Al=1.21, Si=1.11, P=1.07, S=1.05, Cl=1.02, Ar=1.06, K=2.03, Ca=1.76, Sc=1.70, Ti=1.60, V=1.53, Cr=1.39,
  Mn=1.39, Fe=1.32, Co=1.26, Ni=1.24, Cu=1.32, Zn=1.22, Ga=1.22, Ge=1.20, As=1.19, Se=1.20, Br=1.20,
  Kr=1.16, Rb=2.20, Sr=1.95, Y=1.90, Zr=1.75, Nb=1.64, Mo=1.54, Tc=1.47, Ru=1.46, Rh=1.42, Pd=1.39,
  Ag=1.45, Cd=1.44, In=1.42, Sn=1.39, Sb=1.39, Te=1.38, I=1.39, Xe=1.40, Cs=2.44, Ba=2.15, La=2.07,
  Ce=2.04, Pr=2.03, Nd=2.01, Pm=1.99, Sm=1.98, Eu=1.98, Gd=1.96, Tb=1.94, Dy=1.92, Ho=1.92, Er=1.89,
  Tm=1.90, Yb=1.87, Lu=1.87, Hf=1.75, Ta=1.70, W=1.62, Re=1.51, Os=1.44, Ir=1.41, Pt=1.36, Au=1.36,
  Hg=1.32, Tl=1.45, Pb=1.46, Bi=1.48, Po=1.40, At=1.50, Th=2.06, Pa=2.00, U=1.96, Np=1.90, Pu=1.87,
  D=0.31)
RADII_SIGMA = 0.10

NON_METALS = {"H", "D", "B", "C", "N", "O", "F", "Si", "P", "S", "Cl", "As", "Se", "Br", "Te", "I",
              "He", "Ne", "Ar", "Kr", "Xe"}

REFERENCES = dict(
  table="Allen, F. H., Kennard, O., Watson, D. G., Brammer, L., Orpen, A. G. & Taylor, R. (1987). "
        "J. Chem. Soc. Perkin Trans. 2, S1–S19.",
  h_nuclear="Allen, F. H. & Bruno, I. J. (2010). Acta Cryst. B66, 380–386.",
  radii="Cordero, B., Gómez, V., Platero-Prats, A. E., Revés, M., Echeverría, J., Cremades, E., "
        "Barragán, F. & Alvarez, S. (2008). Dalton Trans., 2832–2838.")


def _tok(t):
  m = re.match(r"^([A-Z][a-z]?)(\d*)$", t)
  return m.group(1), (set(int(c) for c in m.group(2)) if m.group(2) else None)


def _parse_pairs(text):
  out = []
  for line in text.strip().splitlines():
    p = line.split(None, 4)
    out.append((_tok(p[0]), _tok(p[1]), float(p[2]), float(p[3]), p[4]))
  return out


def _parse_ring(text):
  out = []
  for line in text.strip().splitlines():
    p = line.split(None, 5)
    out.append((int(p[0]), p[1], p[2], float(p[3]), float(p[4]), p[5]))
  return out


def _parse_h(text):
  out = []
  for line in text.strip().splitlines():
    p = line.split()
    out.append((_tok(p[0]), float(p[1]), float(p[2])))
  return out


PAIRS = _parse_pairs(_TABLE)
RING = _parse_ring(_RING)
H_NUCLEAR = _parse_h(_H_NUCLEAR)
H_XRAY = _parse_h(_H_XRAY)


def split_su(s):
  """'1.4030(15)' -> (1.4030, 0.0015); '1.0030' -> (1.003, None)."""
  s = str(s).strip()
  m = re.match(r"^([-+]?\d*\.?\d+)(?:\((\d+)\))?$", s)
  if not m:
    raise ValueError("not a number: %r" % s)
  v = float(m.group(1))
  if not m.group(2):
    return v, None
  dec = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
  return v, int(m.group(2)) / 10.0 ** dec


def _is_h(el):
  return el in ("H", "D")


def _is_unique(sym):
  return sym in (".", "?", None, "")


def _rings(adj, sizes=(5, 6)):
  """Rings of the given sizes as frozensets of labels (each found from its smallest label)."""
  found = set()
  for start in adj:
    stack = [(start, [start])]
    while stack:
      node, path = stack.pop()
      for nb in adj[node]:
        if nb == start and len(path) in sizes:
          found.add(frozenset(path))
        elif nb not in path and len(path) < max(sizes) and nb > start:
          stack.append((nb, path + [nb]))
  return found


def _aromatic_rings(rings, el, cn):
  """Planar-looking rings: C three-connected, N two/three-connected, O/S only in 5-rings."""
  ok = []
  for r in rings:
    good = True
    for a in r:
      e = el[a]
      if e == "C":
        good = cn[a] == 3
      elif e == "N":
        good = cn[a] in (2, 3)
      elif e in ("O", "S"):
        good = len(r) == 5 and cn[a] == 2
      else:
        good = False
      if not good:
        break
    if good and sum(1 for a in r if el[a] == "C") >= 2:
      ok.append(r)
  return ok


def _match(tok, e, n):
  return tok[0] == e and (tok[1] is None or n in tok[1])


def _candidates(e1, n1, e2, n2):
  out = []
  for t1, t2, d, s, desc in PAIRS:
    if (_match(t1, e1, n1) and _match(t2, e2, n2)) or (_match(t1, e2, n2) and _match(t2, e1, n1)):
      out.append((d, s, desc, "table"))
  return out


def _part(atom):
  return atom[2] if len(atom) > 2 else 0


def _coordination(neighbours):
  """Neighbours in PART 0 plus those of the disorder PART with most of them."""
  by_part = {}
  for _l, _s, p in neighbours:
    by_part[p] = by_part.get(p, 0) + 1
  return by_part.pop(0, 0) + max(by_part.values() or [0])


def _env_name(e, n):
  if e == "C":
    return {4: "C(sp3)", 3: "C(sp2)", 2: "C(sp)"}.get(n, "C")
  return e


def analyse(atoms, bonds, h_mode="x-ray", limit=3.0):
  """atoms: {label: (element, h_constrained, part)}; bonds: [(label1, label2, distance string, symmetry)].

  h_mode: 'nuclear' (aspherical, neutron, electron) or 'x-ray' (spherical atoms).
  Returns plain data for the page: every judged bond with its reference and z, largest |z| first.
  """
  el = {k: v[0] for k, v in atoms.items()}
  nbrs = {k: set() for k in atoms}  # non-metal neighbours (label, symmetry, part), symmetry bonds too
  adj = {k: set() for k in atoms}   # graph within the asymmetric unit, for rings
  for a, b, _d, sym in bonds:
    if a not in atoms or b not in atoms:
      continue
    if el[b] in NON_METALS:
      nbrs[a].add((b, sym, _part(atoms[b])))
    if el[a] in NON_METALS:
      nbrs[b].add((a, "inv" + str(sym), _part(atoms[a])))
    if _is_unique(sym):
      adj[a].add(b)
      adj[b].add(a)
  cn = {k: _coordination(v) for k, v in nbrs.items()}
  ring_of = {}
  for r in _aromatic_rings(_rings(adj), el, cn):
    for a in r:
      for b in adj[a] & r:
        if a < b:
          ring_of[(a, b)] = min(ring_of.get((a, b), 9), len(r))

  out, skipped_h = [], 0
  h_table = H_NUCLEAR if h_mode == "nuclear" else H_XRAY
  h_name = "neutron" if h_mode == "nuclear" else "X-ray"
  for a, b, ds, sym in bonds:
    if a not in atoms or b not in atoms:
      continue
    try:
      d, su = split_su(ds)
    except ValueError:
      continue
    e1, e2 = el[a], el[b]
    cands = []
    if _is_h(e1) or _is_h(e2):
      h, x = (a, b) if _is_h(e1) else (b, a)
      if atoms[h][1]:
        skipped_h += 1
        continue
      if not _is_h(el[x]):
        cands = [(dd, s, "%s–H (%s)" % (_env_name(el[x], cn[x]), h_name),
                  "h_nuclear" if h_mode == "nuclear" else "h_xray")
                 for t, dd, s in h_table if _match(t, el[x], cn[x])]
    else:
      size = ring_of.get((min(a, b), max(a, b))) if _is_unique(sym) else None
      if size:
        cands = [(dd, s, desc, "table") for n, t1, t2, dd, s, desc in RING
                 if n == size and sorted((t1, t2)) == sorted((e1, e2))]
      if not cands:
        cands = _candidates(e1, cn[a], e2, cn[b])
    if not cands:
      if e1 in _RADII and e2 in _RADII:
        cands = [(_RADII[e1] + _RADII[e2], RADII_SIGMA, "covalent radii %s + %s" % (e1, e2), "radii")]
      else:
        continue
    best = None
    for dd, s, desc, src in cands:
      z = (d - dd) / math.sqrt(s * s + (su or 0.0) ** 2)
      if best is None or abs(z) < abs(best[0]):
        best = (z, dd, s, desc, src)
    z, dd, s, desc, src = best
    out.append(dict(a=a, b=b, sym="" if _is_unique(sym) else sym, d=ds, ref=dd, sigma=s,
                    dev=round(d - dd, 4), z=round(z, 2), cls=desc, src=src, flag=abs(z) > limit))
  out.sort(key=lambda r: -abs(r["z"]))
  used = set(r["src"] for r in out)
  refs = []
  if used & {"table", "h_xray"}:
    refs.append(REFERENCES["table"])
  if "h_nuclear" in used:
    refs.append(REFERENCES["h_nuclear"])
  if "radii" in used:
    refs.append(REFERENCES["radii"])
  return dict(limit=limit, h_mode=h_mode, n=len(out), n_flagged=sum(1 for r in out if r["flag"]),
              skipped_h=skipped_h, n_radii=sum(1 for r in out if r["src"] == "radii"), bonds=out, references=refs)


def h_constrained(posn_flag, calc_flag):
  """True when the CIF marks the H position as constrained (riding, rigid group, calculated)."""
  p = (posn_flag or "").strip().upper()
  c = (calc_flag or "").strip().lower()
  return any(ch in p for ch in "RG") or c in ("c", "calc", "dfix", "riding")


def _element(t):
  m = re.match(r"[A-Za-z][a-z]?", str(t))
  return m.group(0).capitalize() if m else "?"


def from_cif(cd, limit=3.0, aspherical=False):
  """The analysis for a CifData (anything with .block, .loop and .probe). None without a bond list."""
  rows = cd.loop("_geom_bond_atom_site_label_1", "_geom_bond_atom_site_label_2", "_geom_bond_distance")
  if not rows:
    return None
  blk = cd.block
  labels = [str(l) for l in blk.get("_atom_site_label")]
  n = len(labels)

  def col(key):
    v = blk.get(key)
    return [str(x) for x in v] if v is not None else [""] * n

  types = blk.get("_atom_site_type_symbol")
  types = [str(t) for t in types] if types is not None else labels
  atoms = {}
  for l, t, p, c, g in zip(labels, types, col("_atom_site_refinement_flags_posn"), col("_atom_site_calc_flag"),
                           col("_atom_site_disorder_group")):
    e = _element(t)
    try:
      part = int(g)
    except ValueError:  # '.' or '?': no disorder group
      part = 0
    atoms[l] = (e, _is_h(e) and h_constrained(p, c), part)
  sym = blk.get("_geom_bond_site_symmetry_2")
  syms = [str(s) for s in sym] if sym is not None else ["."] * len(rows)
  bonds = [(str(a), str(b), str(d), s) for (a, b, d), s in zip(rows, syms)]
  probe = getattr(cd, "probe", "x-ray")
  h_mode = "nuclear" if (aspherical or probe in ("neutron", "electron")) else "x-ray"
  return analyse(atoms, bonds, h_mode=h_mode, limit=limit)


# --------------------------------------------------------------------- the check
def judged(cd):
  """from_cif for this structure with the run's limit (bond_sigma), once per limit; None without a bond list."""
  limit = cd.limits["bond_sigma"]
  cache = cd.__dict__.setdefault("_cache", {})
  key = ("bondref", limit)
  if key not in cache:
    cache[key] = from_cif(cd, limit=limit, aspherical=cd.nsa2_settings().get("use_aspherical") == "True")
  return cache[key]


def _register():
  from .core import check, Skip

  @check("bond_lengths", "model", order=44)
  def check_bond_lengths(cd, out):
    r = judged(cd)
    if not r or not r["n"]:
      raise Skip("the CIF has no bond list (_geom_bond loop)")
    flagged = [b for b in r["bonds"] if b["flag"]]
    txt = ["%s-%s%s %s Å (%s %.3f, z %+.1f)" % (b["a"], b["b"], " [%s]" % b["sym"] if b["sym"] else "", b["d"],
                                                 b["cls"], b["ref"], b["z"]) for b in flagged]
    out.add("bond_lengths", "Unusual bonds", "%d of %d" % (len(flagged), r["n"]),
            "within %gσ of typical values (Allen et al. 1987; Allen & Bruno 2010; Cordero et al. 2008)" % r["limit"],
            "warn" if flagged else "good", ["practice"], "; ".join(txt[:6]) + (" ..." if len(txt) > 6 else ""),
            "Look at these bonds: wrong element, disorder, or a real feature worth a sentence in the paper."
            if flagged else "",
            note=("unusual bonds: " + "; ".join(txt[:6]) + (" ..." if len(txt) > 6 else "")) if flagged else
            "bond lengths within %gσ of typical values (%d bonds)" % (r["limit"], r["n"]),
            values=dict(n=r["n"], n_flagged=len(flagged), limit=r["limit"], h_mode=r["h_mode"]),
            anchors=dict(atoms=sorted({x for b in flagged for x in (b["a"], b["b"])}),
                         groups=[[b["a"], b["b"]] for b in flagged]))


_register()
