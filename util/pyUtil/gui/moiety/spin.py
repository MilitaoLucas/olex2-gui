"""
gui/moiety/spin.py

Spin multiplicity of what is displayed, from the charges the moiety tool has
worked out. For a wavefunction (NoSpherA2) the charge alone is not enough: the
number of unpaired electrons is needed as well.

  electrons      = sum of Z over the displayed atoms - charge
  parity         : an odd count needs an even multiplicity (2, 4, ...)
  per metal      : d (or f) electron count from its oxidation state, then the
                   unpaired electrons from simple ligand-field rules (below)
  several metals : the spins couple; every total from the lowest (paired as far
                   as possible, antiferromagnetic) to the highest (all parallel,
                   ferromagnetic) is possible, in steps of one pair

The rules (one metal centre):
  d0, d10                 0
  d1-d3, d9               n (d9: 1)
  d8, 3d                  2; square planar four-coordinate (tau4 < 0.4): 0
  d8, 4d/5d               0 (square planar: Pd(II), Pt(II), Au(III), Rh(I), Ir(I))
  d4-d7, 3d               high spin, unless a carbon donor (CN-, CO, carbene,
                          aryl) or Co(III): low spin. Both are possible.
  d4-d7, 4d/5d            low spin
  f elements              Hund's rule (f7: 7 unpaired), no ligand field effect

The guess for several centres is the high-spin (ferromagnetic) state: it is the
one a single-determinant calculation describes, and the usual choice for a
wavefunction in Hirshfeld atom refinement. The antiferromagnetic ground state
that many bridged complexes have needs a broken-symmetry calculation; its
multiplicity is listed among the possible ones.

No Olex2 import here, so all of this can be tested outside Olex2.
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Optional

# Transition metals: (row, group). d count of M(q) = group - q.
_D_BLOCK = {}
for _row, _symbols in ((3, 'Sc Ti V Cr Mn Fe Co Ni Cu Zn'),
                       (4, 'Y Zr Nb Mo Tc Ru Rh Pd Ag Cd'),
                       (5, 'La Hf Ta W Re Os Ir Pt Au Hg')):
  for _group, _sym in enumerate(_symbols.split(), start=3):
    _D_BLOCK[_sym] = (_row, _group)
del _D_BLOCK['La']   # La is counted with the lanthanides (4f0 as La(III))

# f count of Ln(q) = Z - 54 - q, An(q) = Z - 86 - q
_LANTHANIDES = {s: z for z, s in enumerate(
    'La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu'.split(), start=57)}
_ACTINIDES = {s: z for z, s in enumerate(
    'Ac Th Pa U Np Pu Am Cm Bk Cf'.split(), start=89)}

# donors that make a 3d metal low spin
_STRONG_FIELD_DONORS = frozenset(('C',))

# typical charge of a single-atom ligand in a metal-centred ion (CrO4 2-, CoCl4 2-)
_LIGAND_CHARGE = {'O': -2, 'S': -2, 'Se': -2, 'F': -1, 'Cl': -1, 'Br': -1, 'I': -1, 'N': -3}

SQUARE_PLANAR_TAU4 = 0.4


def is_open_shell_metal(sym: str) -> bool:
  return sym in _D_BLOCK or sym in _LANTHANIDES or sym in _ACTINIDES


def electron_count(sym: str, oxidation: int) -> Optional[tuple[str, int]]:
  """('d', n) or ('f', n) for a metal in an oxidation state; None if that makes no sense."""
  if sym in _D_BLOCK:
    n = _D_BLOCK[sym][1] - oxidation
    return ('d', n) if 0 <= n <= 10 else None
  if sym in _LANTHANIDES:
    n = _LANTHANIDES[sym] - 54 - oxidation
    return ('f', n) if 0 <= n <= 14 else None
  if sym in _ACTINIDES:
    n = _ACTINIDES[sym] - 86 - oxidation
    return ('f', n) if 0 <= n <= 14 else None
  return None


def tau4(angles: list[float]) -> Optional[float]:
  """Houser's tau4 of a four-coordinate centre from its six L-M-L angles (degrees):
  0 square planar, 1 tetrahedral."""
  if len(angles) != 6:
    return None
  a, b = sorted(angles)[-2:]
  return (360.0 - a - b) / (360.0 - 2 * 109.5)


def unpaired(sym: str, oxidation: int, environment: Optional[dict] = None):
  """
  Unpaired electrons of one metal centre: (likely, possible values, why).
  environment: {'cn': coordination number, 'donors': set of donor elements,
  'tau4': for four-coordinate centres}, or None if not known.
  Returns None for a metal this does not apply to, or an impossible oxidation state.
  """
  count = electron_count(sym, oxidation)
  if count is None:
    return None
  shell, n = count
  env = environment or {}
  label = f"{sym}({_roman(oxidation)}) {shell}{n}"

  if shell == 'f':
    u = n if n <= 7 else 14 - n
    return u, [u], label

  heavy = _D_BLOCK[sym][0] > 3
  if n in (0, 10):
    return 0, [0], label
  if n in (1, 9):
    return 1, [1], label
  if n in (2, 3):
    return n, [n], label
  if n == 8:
    if heavy:
      return 0, [0], f"{label}, square planar"
    t = env.get('tau4')
    if env.get('cn') == 4 and t is not None and t < SQUARE_PLANAR_TAU4:
      return 0, [0, 2], f"{label}, square planar (tau4 {t:.2f})"
    return 2, [0, 2] if env.get('cn') == 4 else [2], label
  # d4-d7
  high = {4: 4, 5: 5, 6: 4, 7: 3}[n]
  low = {4: 2, 5: 1, 6: 0, 7: 1}[n]
  if heavy:
    return low, [low], f"{label}, low spin"
  strong = env.get('donors', set()) & _STRONG_FIELD_DONORS
  if strong:
    return low, sorted({low, high}), f"{label}, low spin (C donor)"
  if sym == 'Co' and oxidation == 3:
    return low, sorted({low, high}), f"{label}, low spin"
  return high, sorted({low, high}), f"{label}, high spin"


def _roman(q: int) -> str:
  if q <= 0:
    return str(q)
  vals = ((10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I'))
  out = ''
  for v, s in vals:
    while q >= v:
      out += s
      q -= v
  return out


def ion_oxidation(elements: dict, charge: int) -> Optional[tuple[str, int]]:
  """(metal, oxidation state) of a single-metal ion with single-atom ligands, such as
  Cr O4 2- -> ('Cr', 6) or Co Cl4 2- -> ('Co', 2); None otherwise."""
  metals = [s for s in elements if is_open_shell_metal(s)]
  if len(metals) != 1 or elements[metals[0]] != 1:
    return None
  rest = 0
  for s, n in elements.items():
    if s == metals[0]:
      continue
    if s not in _LIGAND_CHARGE:
      return None
    rest += _LIGAND_CHARGE[s] * n
  return metals[0], charge - rest


def couple(spins: list[int]) -> list[int]:
  """All totals of unpaired electrons that the centres can couple to, lowest first:
  two centres with a and b give |a-b|, |a-b|+2, ..., a+b."""
  totals = {0}
  for s in spins:
    totals = {t for x in totals for t in range(abs(x - s), x + s + 1, 2)}
  return sorted(totals)


def estimate(fragments, electrons, environments=None) -> dict:
  """
  Multiplicity of a set of fragments (charges known).

  fragments    : MoietyFragment-like objects (elements, count, charge)
  electrons    : electrons of the displayed atoms (sum of Z minus the charge), or None
  environments : {element: [environment dict per metal atom]}, see unpaired()

  Returns {
    'electrons': int or None, 'multiplicity': guess or None,
    'possible': [multiplicities], 'centres': [(count, label, likely unpaired)],
    'notes': [text], }
  """
  environments = environments or {}
  notes = []
  centres = []          # (count, label, likely, options)
  for f in fragments:
    elements = f.elements
    metals = [s for s in elements if is_open_shell_metal(s)]
    if not metals:
      continue
    count = f.count
    if f.charge is None:
      notes.append(f"{f.formula_string}: charge unknown, its unpaired electrons are not counted")
      continue
    if len(elements) == 1:
      sym, oxidation = metals[0], f.charge
    else:
      ion = ion_oxidation(elements, f.charge)
      if ion is None:
        notes.append(f"{f.formula_string}: metal in a fragment, its oxidation state is not known")
        continue
      sym, oxidation = ion
    envs = environments.get(sym) or [None]
    results = [unpaired(sym, oxidation, e) for e in envs]
    results = [r for r in results if r is not None]
    if not results:
      notes.append(f"{sym} {oxidation:+d} is not a possible oxidation state")
      continue
    # several atoms of one element in different surroundings: the most common answer
    if isinstance(count, Fraction) or int(count) != count:
      notes.append(f"{count}({sym}): not a whole number of metal atoms displayed, not counted")
      continue
    likely = max({r[0] for r in results}, key=lambda u: sum(1 for r in results if r[0] == u))
    options = sorted({o for r in results for o in r[1]})
    label = next(r[2] for r in results if r[0] == likely)
    centres.append((int(count), label, likely, options))

  if electrons is not None and (isinstance(electrons, float) and not electrons.is_integer()):
    notes.append("the displayed atoms do not add up to whole electrons (partly occupied sites)")
    electrons = None
  if electrons is not None:
    electrons = int(electrons)

  spins = [likely for n, _, likely, _ in centres for _ in range(n)]
  likely_total = couple(spins)
  # every combination of the centres' possible states
  possible_unpaired = {0}
  for n, _, _, options in centres:
    for _ in range(n):
      possible_unpaired = {t for x in possible_unpaired for o in options
                           for t in range(abs(x - o), x + o + 1, 2)}

  guess = max(likely_total) if likely_total else 0
  if electrons is not None and (guess % 2) != (electrons % 2):
    # the metals' count does not fit the electrons: a radical (ligand), or a charge is wrong
    if centres:
      notes.append(f"{electrons} electrons do not fit the metal centres' {guess} unpaired electrons: "
                   "a radical ligand, or check the charges")
    else:
      notes.append(f"{electrons} electrons, an odd number: a radical, or check the charges")
    possible_unpaired = {u + d for u in possible_unpaired for d in (-1, 1) if u + d >= 0}
    guess += 1
  if electrons is not None:
    possible_unpaired = {u for u in possible_unpaired if u % 2 == electrons % 2}

  possible = sorted(u + 1 for u in possible_unpaired)
  return {
      'electrons': electrons,
      'multiplicity': guess + 1,
      'lowest': min(likely_total) + 1 if likely_total and len(spins) > 1 else None,
      'possible': possible,
      'centres': [(n, label, likely) for n, label, likely, _ in centres],
      'notes': notes,
  }


# ---------------------------------------------------------------------------
# Metal surroundings from the refinement model
# ---------------------------------------------------------------------------

def cell_matrix(cell):
  """Fractional -> Cartesian (columns a, b, c), from a, b, c, alpha, beta, gamma."""
  a, b, c, al, be, ga = (float(v) for v in cell)
  al, be, ga = (math.radians(x) for x in (al, be, ga))
  v = math.sqrt(1 - math.cos(al) ** 2 - math.cos(be) ** 2 - math.cos(ga) ** 2
                + 2 * math.cos(al) * math.cos(be) * math.cos(ga))
  return ((a, b * math.cos(ga), c * math.cos(be)),
          (0.0, b * math.sin(ga), c * (math.cos(al) - math.cos(be) * math.cos(ga)) / math.sin(ga)),
          (0.0, 0.0, c * v / math.sin(ga)))


def _cart(m, f):
  return tuple(sum(m[i][k] * f[k] for k in range(3)) for i in range(3))


def _angle(u, v):
  nu = math.sqrt(sum(x * x for x in u))
  nv = math.sqrt(sum(x * x for x in v))
  if not nu or not nv:
    return 0.0
  c = sum(x * y for x, y in zip(u, v)) / (nu * nv)
  return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def metal_environments(model, cell) -> dict:
  """
  {element: [{'cn', 'donors', 'tau4'} per metal atom]} from olex_core.GetRefinementModel(True).
  A neighbour is an atom index, or (index, distance, (row, row, row, translation)) for a
  symmetry copy.
  Q peaks and H atoms are not donors (an agostic or hydride H would not change the rules).
  """
  atoms = []
  for residue in model['aunit']['residues']:
    for a in residue['atoms']:
      atoms.append(a)
  m = cell_matrix(cell)
  out = {}
  for a in atoms:
    sym = str(a['type']).capitalize()
    if not is_open_shell_metal(sym):
      continue
    centre = tuple(float(v) for v in a['crd'][0])
    vectors, donors = [], set()
    for b in a.get('neighbours', ()):
      if isinstance(b, tuple):
        nb = atoms[b[0]]
        rows, t = b[2][:3], b[2][3]   # three rotation rows, then the translation (as connectivity.py reads it)
        crd = tuple(float(v) for v in nb['crd'][0])
        f = tuple(sum(float(rows[i][k]) * crd[k] for k in range(3)) + float(t[i]) for i in range(3))
      else:
        nb = atoms[b]
        f = tuple(float(v) for v in nb['crd'][0])
      t = str(nb['type']).capitalize()
      if t in ('Q', 'H', 'D'):
        continue
      donors.add(t)
      vectors.append(_cart(m, tuple(f[i] - centre[i] for i in range(3))))
    angles = [_angle(vectors[i], vectors[j])
              for i in range(len(vectors)) for j in range(i + 1, len(vectors))]
    out.setdefault(sym, []).append({
        'cn': len(vectors),
        'donors': donors,
        'tau4': tau4(angles) if len(vectors) == 4 else None,
    })
  return out


def summary_text(result: dict) -> str:
  """One line: 'multiplicity 4 (3 x Cu(II) d9 ...); possible 2, 4'."""
  if not result['centres'] and result['electrons'] is None:
    return "multiplicity: not known"
  parts = [f"{n} x {label}" if n > 1 else label for n, label, _ in result['centres']]
  why = f" ({'; '.join(parts)})" if parts else (" (closed shell)" if result['multiplicity'] == 1 else "")
  text = f"multiplicity {result['multiplicity']}{why}"
  others = [p for p in result['possible'] if p != result['multiplicity']]
  if others:
    text += "; possible " + ", ".join(str(p) for p in result['possible'])
  return text
