"""Element symbols, formulae and the few element properties the checks need."""

import re

from cctbx.eltbx import tiny_pse

# not metals for the purpose of the checks: their bonds count as covalent bonds
NON_METALS = frozenset("H He B C N O F Ne Si P S Cl Ar Ge As Se Br Kr Sb Te I Xe At Rn".split())


def el(t):
  """Element of a type symbol / SFAC entry / label: 'Co', 'CO', 'O2-', 'Cl1A' ('CA1' reads as Ca). D -> H."""
  m = re.match(r"([A-Za-z])([A-Za-z]?)", t or "")
  if not m:
    return None
  two = (m.group(1) + m.group(2)).capitalize()
  e = two if m.group(2) and z(two) else m.group(1).upper()
  return "H" if e == "D" else e


def z(e):
  try:
    return tiny_pse.table(e).atomic_number()
  except Exception:  # unknown symbol (Q, dummy atoms)
    return None


def weight(e):
  try:
    return tiny_pse.table(e).weight()
  except Exception:
    return None


def is_metal(e):
  return bool(e) and e not in NON_METALS


def parse_formula(s):
  """'C60 H66 S6' -> {'C': 60, 'H': 66, 'S': 6}; None when unreadable."""
  if not s:
    return None
  out = {}
  for tok in s.replace(",", " ").split():
    m = re.fullmatch(r"([A-Z][a-z]?)(\d*\.?\d*)", tok)
    if not m:
      return None
    e = "H" if m.group(1) == "D" else m.group(1)
    out[e] = out.get(e, 0.0) + (float(m.group(2)) if m.group(2) not in ("", ".") else 1.0)
  return out or None


def fmt_formula(f):
  def n(v):
    return "" if abs(v - 1) < 1e-6 else ("%d" % round(v) if abs(v - round(v)) < 0.005 else "%.2f" % v)
  order = sorted(f, key=lambda e: (e != "C", e != "H", e)) if "C" in f else sorted(f)
  return " ".join("%s%s" % (e, n(f[e])) for e in order if f[e] > 1e-6)


def electrons(f):
  try:
    return sum(n * z(e) for e, n in f.items())
  except TypeError:
    return None


def heaviest_z(xs):
  zz = 0
  for t in set(s.scattering_type for s in xs.scatterers()):
    zz = max(zz, z(el(t)) or 0)
  return zz or None
