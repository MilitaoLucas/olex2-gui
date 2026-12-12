"""
PyToolLib/old_squeeze.py: the .hkl of an old PLATON SQUEEZE, made into what SQUEEZE writes today.

Before ABIN existed, SQUEEZE took the solvent out of the intensities. Its .hkl has 112 characters per line:

  hkl, I without the solvent, sigma (3I4,2F8) | blank | I as measured (81-88) | A, B of the solvent | 1.0

Olex2 cannot read that file (its batch column is blank), so a structure extracted from such a CIF has no
reflections: no map, no refinement. The last columns hold all that is needed to undo it:

  <name>.hkl  the reflections as measured        <name>.fab  A and B, one line per unique reflection
  ABIN in <name>.res                             <name>_old_squeeze.hkl  the file as it was

A and B are on a scale of their own, a .fab is on the absolute one: solvent_scale() finds the first from the file
(SQUEEZE wrote |sqrt(I measured) e^(i phi) - c (A + iB)|^2), and FVAR gives the second.

No Olex2 imports; cctbx only for the symmetry of the .fab.
"""
import math
import os
import re


def read(lines):
  """[(h, k, l, the plain HKLF 4 line as measured, A, B)], or None when this is not the .hkl of an old SQUEEZE."""
  out = []
  for line in lines:
    line = line.rstrip()
    if not line:
      continue
    if len(line) < 88 or line[28:80].strip():
      return None
    try:
      h, k, l = (int(line[i:i + 4]) for i in (0, 4, 8))
      float(line[12:20]), float(line[20:28]), float(line[80:88])
      a, b = (float(v) for v in line[88:].split()[:2])
    except ValueError:
      return None
    if h == k == l == 0:
      break
    out.append((h, k, l, line[:12] + line[80:88] + line[20:28], a, b))
  return out or None


def is_old_squeeze(path):
  """Only the first lines are looked at."""
  try:
    with open(path, errors='replace') as f:
      return read([line for line, _ in zip(f, range(20))]) is not None
  except (IOError, OSError):
    return False


def _f82(field):
  """As Fortran reads F8.2: without a point, the last two digits are decimals."""
  return float(field) if '.' in field else float(field) / 100


def solvent_scale(lines):
  """c of sqrt(I) and A, B, or None. |sqrt(I measured) - sqrt(I written)| is at most c |A + iB|: it is that where
  the phases agree, always with a centre of symmetry, often enough without."""
  found = []
  for line in lines:
    line = line.rstrip()
    if len(line) < 88:
      continue
    after, sigma, before = (_f82(line[i:i + 8]) for i in (12, 20, 80))
    a, b = (float(v) for v in line[88:].split()[:2])
    solvent = math.hypot(a, b)
    if before > max(sigma, 0) and after > 0 and solvent > 0:
      found.append((solvent, abs(math.sqrt(before) - math.sqrt(after)) / solvent))
  if len(found) < 100:
    return None
  found.sort(reverse=True)   # the largest contributions are known best: A and B have two decimals
  ratios = sorted(r for _, r in found[:max(100, len(found) // 10)])
  return ratios[int(len(ratios) * 0.95)] or None


def overall_scale(instructions):
  """The first FVAR of the instructions, or None."""
  m = re.search(r'^FVAR\s+(\d*\.?\d+)', instructions or '', re.M | re.I)
  return (float(m.group(1)) or None) if m else None


def unique(rows, symmetry, scale):
  """[(h, k, l, A, B)] times scale, with the mean of equivalent reflections (the file has them with small differences)."""
  from cctbx import miller
  from cctbx.array_family import flex
  # the solvent has no anomalous scattering: Friedel mates are conjugates
  ms = miller.set(symmetry, flex.miller_index([r[:3] for r in rows]), anomalous_flag=False)
  f = miller.array(ms, data=flex.complex_double([complex(r[4], r[5]) for r in rows])).map_to_asu()
  sums = {}
  for h, v in zip(f.indices(), f.data()):
    s = sums.setdefault(tuple(h), [0j, 0])
    s[0] += v
    s[1] += 1
  return [h + (scale * (s[0] / s[1]).real, scale * (s[0] / s[1]).imag) for h, s in sorted(sums.items())]


def add_abin(text):
  """The instructions with ABIN, before FVAR."""
  if re.search(r'^ABIN\b', text, re.M | re.I):
    return text
  return re.sub(r'^(?=FVAR\b)', 'ABIN\n', text, count=1, flags=re.M | re.I)


def convert(base, symmetry, instructions=None):
  """Converts <base>.hkl. symmetry: a cctbx crystal.symmetry, instructions: the .res/.ins that gets ABIN. Returns
  (number of reflections, whether a .fab was made), or None when there was nothing to convert."""
  hkl = base + '.hkl'
  if not is_old_squeeze(hkl):
    return None
  with open(hkl, errors='replace') as f:
    lines = f.readlines()
  rows = read(lines)
  if rows is None:
    return None
  text = ''
  if instructions:
    with open(instructions, errors='replace') as f:
      text = f.read()
  scale, osf = solvent_scale(lines), overall_scale(text)
  fab = unique(rows, symmetry, scale / osf) if scale and osf else None   # before any file is touched
  kept = base + '_old_squeeze.hkl'
  if os.path.exists(kept):
    os.remove(hkl)
  else:
    os.rename(hkl, kept)
  with open(hkl, 'w') as f:
    f.write('\n'.join(r[3] for r in rows) + '\n   0   0   0    0.00    0.00\n')
  if not fab:
    return len(rows), False
  with open(base + '.fab', 'w') as f:
    f.write('\n'.join('%4d%4d%4d %11.4f %11.4f' % r for r in fab) + '\n   0   0   0 0.0 0.0\n')
    f.write('REM from the A and B columns of an old SQUEEZE .hkl\n')
  with open(instructions, 'w') as f:
    f.write(add_abin(text))
  return len(rows), True
