"""SHELX HKLF 5 reflections as a CIF loop (the IUCr twinning dictionary, category TWIN_REFLN), and back.

The direction Olex2 and the community take: reflections are a CIF loop, not an .hkl pasted into a text field
(_shelx_hkl_file). For HKLF 4 that loop is _diffrn_refln; for twinned data (HKLF 5) it is _twin_refln
(COMCIFS cif_twin.dic, https://github.com/COMCIFS/cif_twin):

  loop_
    _twin_refln_datum_id         one measured peak (several rows when twin individuals overlap)
    _twin_refln_individual_id    the twin individual these indices belong to (= |SHELX batch number|)
    _twin_refln_index_h          h k l in the cell of that individual
    _twin_refln_index_k
    _twin_refln_index_l
    _twin_refln_F_squared_meas   the peak's measured intensity (the same on every row of the peak)
    _twin_refln_F_squared_sigma  its su

SHELX HKLF 5: a peak is a run of lines whose batch numbers are negative, closed by one with a positive batch
number; |batch| is the twin component (1 = the reference individual). One line with a positive batch is a
peak with one contributor. So: datum = one such run, individual = |batch|, and the way back writes every row
of a datum with a negative batch number except its last.

DDL1 names (with underscores), like the _twin_individual_id / _twin_individual_mass_fraction_refined loop
Olex2 already writes; the dictionary's DDLm names (_twin_refln.datum_id ...) are the same items.

Olex2-free, Python 3.8+. Command line:  python twin_refln.py in.cif out.cif [--replace]
(adds the loop; --replace: the loop instead of the text field / _diffrn_refln loop; never overwrites in.cif)
"""

import re
import sys

TAGS = ('_twin_refln_datum_id', '_twin_refln_individual_id', '_twin_refln_index_h', '_twin_refln_index_k',
        '_twin_refln_index_l', '_twin_refln_F_squared_meas', '_twin_refln_F_squared_sigma')

_FIXED = re.compile(r'^[ \-\d]{4}[ \-\d]{4}[ \-\d]{4}[ \-+\d.eE]{8}[ \-+\d.eE]{8}[ \-\d]{4}')


class Hklf5Error(ValueError):
  pass


def read_hklf5(lines):
  """[(h, k, l, I, sigma, batch)] of HKLF 5 lines (I and sigma as the text in the file, so nothing is rounded),
  up to the 0 0 0 line. SHELX fixed columns (3I4, 2F8, I4) first, free format otherwise."""
  out = []
  for n, ln in enumerate(lines, 1):
    if not ln.strip():
      continue
    if _FIXED.match(ln):
      try:
        r = (int(ln[0:4]), int(ln[4:8]), int(ln[8:12]), ln[12:20].strip(), ln[20:28].strip(), int(ln[28:32]))
      except ValueError:
        r = None
    else:
      r = None
    if r is None:
      w = ln.split()
      try:
        r = (int(w[0]), int(w[1]), int(w[2]), w[3], w[4], int(w[5]))
      except (ValueError, IndexError):
        raise Hklf5Error("line %d is not an HKLF 5 reflection (h k l I sigma batch): %r" % (n, ln.strip()[:60]))
    if r[0] == 0 and r[1] == 0 and r[2] == 0:
      break
    if r[5] == 0:
      raise Hklf5Error("line %d has batch number 0; HKLF 5 needs the twin component there" % n)
    out.append(r)
  return out


def hklf5_to_rows(refl):
  """TWIN_REFLN rows (datum, individual, h, k, l, I, sigma) of read_hklf5() reflections."""
  rows = []
  datum = 1
  open_run = False
  for h, k, l, i, s, batch in refl:
    rows.append((datum, abs(batch), h, k, l, i, s))
    if batch > 0:
      datum += 1
      open_run = False
    else:
      open_run = True
  if open_run:
    raise Hklf5Error("the last peak is not closed: its last line has a negative batch number")
  return rows


def rows_to_hklf5(rows):
  """HKLF 5 lines (fixed format, with the 0 0 0 line) of TWIN_REFLN rows; the inverse of hklf5_to_rows."""
  out = []
  for n, r in enumerate(rows):
    last = n + 1 == len(rows) or rows[n + 1][0] != r[0]
    batch = int(r[1]) if last else -int(r[1])
    out.append('%4d%4d%4d%8s%8s%4d' % (int(r[2]), int(r[3]), int(r[4]), _f8(r[5]), _f8(r[6]), batch))
  out.append('%4d%4d%4d%8s%8s%4d' % (0, 0, 0, '0.00', '0.00', 0))
  return out


def _f8(v):
  v = str(v)
  if len(v) <= 8:
    return v
  return ('%8.2f' % float(v))[:8]


def loop_text(rows):
  """The _twin_refln loop as CIF text."""
  out = ['loop_'] + ['  ' + t for t in TAGS]
  out += ['%d %s %d %d %d %s %s' % r for r in rows]
  return '\n'.join(out) + '\n'


def loop_rows(tags, values):
  """TWIN_REFLN rows from a parsed loop (tags, flat values), whatever the tag style (DDL1 or DDLm names) and
  column order."""
  low = [t.lower().replace('.', '_') for t in tags]
  idx = []
  for want in TAGS:
    w = want.lower()
    if w not in low and w == '_twin_refln_f_squared_sigma':
      w = next((x for x in ('_twin_refln_f_squared_meas_su', '_twin_refln_f_squared_meas_sigma') if x in low), w)
    if w not in low:
      raise Hklf5Error("the _twin_refln loop has no %s" % want)
    idx.append(low.index(w))
  nc = len(tags)
  return [tuple(values[r * nc + i] for i in idx) for r in range(len(values) // nc)]


# ------------------------------------------------------------------------------------------- whole CIFs

# the text field, and the checksum line SHELXL writes right after it (it belongs to the text, so it goes too)
_FIELD = re.compile(r'^(_shelx_hkl_file|_iucr_refine_reflections_details)[ \t]*\n;(.*?)\n;[ \t]*\n'
                    r'(?:_shelx_hkl_checksum[ \t]+\S+[ \t]*\n)?', re.M | re.S)


def is_hklf5(text):
  """True when an .hkl text has negative batch numbers (overlapping twin contributions)."""
  for ln in text.split('\n'):
    if _FIXED.match(ln):
      b = ln[28:32].strip()
      if b.startswith('-') and b[1:].isdigit():
        return True
  return False


def rows_to_refl(rows):
  """(h, k, l, I, sigma, batch) of TWIN_REFLN rows, values as they are: the check that nothing changed."""
  out = []
  for n, r in enumerate(rows):
    last = n + 1 == len(rows) or rows[n + 1][0] != r[0]
    out.append((int(r[2]), int(r[3]), int(r[4]), str(r[5]), str(r[6]), int(r[1]) if last else -int(r[1])))
  return out


_DATA = re.compile(r'^data_\S*', re.M)
_HAS_LOOP = re.compile(r'^\s*_twin_refln[._]datum_id\b', re.M | re.I)
_REFLN_STOP = ('_', 'loop_', 'data_', 'save_', ';', '#')


def _diffrn_refln_hklf5(block):
  """(start, end, [(h, k, l, I, sigma, batch)]) of a _diffrn_refln loop in a block that holds HKLF 5 data: the
  SHELX batch in _diffrn_refln_scale_group_code (how Olex2's CifMerge writes it), negative for overlaps.
  None when there is no such loop. end is where the loop's last line ends."""
  lines = block.split('\n')
  pos = 0
  offsets = []
  for ln in lines:
    offsets.append(pos)
    pos += len(ln) + 1
  i, n = 0, len(lines)
  while i < n:
    if lines[i].strip().lower() == 'loop_' and i + 1 < n and \
        lines[i + 1].strip().lower().replace('.', '_').startswith('_diffrn_refln_'):
      tags = []
      j = i + 1
      while j < n and lines[j].strip().startswith('_'):
        tags.append(lines[j].strip().lower().replace('.', '_'))
        j += 1
      want = {}
      for key, names in (('h', ('_diffrn_refln_index_h',)), ('k', ('_diffrn_refln_index_k',)),
                         ('l', ('_diffrn_refln_index_l',)),
                         ('i', ('_diffrn_refln_intensity_net',)),
                         ('s', ('_diffrn_refln_intensity_u', '_diffrn_refln_intensity_net_su',
                                '_diffrn_refln_intensity_sigma')),
                         ('b', ('_diffrn_refln_scale_group_code',))):
        col = next((tags.index(x) for x in names if x in tags), None)
        if col is None:
          break
        want[key] = col
      first = j
      vals = []
      while j < n and lines[j].strip() and not lines[j].strip().lower().startswith(_REFLN_STOP):
        vals += lines[j].split()
        j += 1
      if len(want) < 6:
        i = j
        continue
      nc = len(tags)
      refl = []
      for r in range(len(vals) // nc):
        v = vals[r * nc:(r + 1) * nc]
        try:
          refl.append((int(v[want['h']]), int(v[want['k']]), int(v[want['l']]), v[want['i']], v[want['s']],
                       int(v[want['b']])))
        except ValueError:
          return None  # a scale group code that is no SHELX batch number: not HKLF 5
      if not any(r[5] < 0 for r in refl) or any(r[5] == 0 for r in refl):
        return None
      return offsets[i], offsets[j - 1] + len(lines[j - 1]) + 1 if j > first else offsets[j], refl
    i += 1
  return None


def _loop_for(refl, what):
  """(_twin_refln loop text, report) of HKLF 5 reflections, checked to give exactly these reflections back."""
  rows = hklf5_to_rows(refl)
  if rows_to_refl(rows) != [tuple(r) for r in refl]:
    raise Hklf5Error("%s: the _twin_refln loop would not give the same reflections back" % what)
  per_datum = {}
  for r in rows:
    per_datum[r[0]] = per_datum.get(r[0], 0) + 1
  return loop_text(rows), "%s -> _twin_refln loop: %d rows, %d measured peaks, %d of them overlapped" % (
    what, len(rows), len(per_datum), sum(1 for v in per_datum.values() if v > 1))


def _convert_block(block, keep):
  """(new block text, [what was done]) for one data block."""
  if _HAS_LOOP.search(block):
    return block, []  # done already (a CIF merged again)
  done = []
  pieces, pos = [], 0
  for m in _FIELD.finditer(block):
    if not is_hklf5(m.group(2)):
      continue
    loop, report = _loop_for(read_hklf5(m.group(2).split('\n')), m.group(1))
    pieces.append(block[pos:m.end()] if keep else block[pos:m.start()])
    pieces.append(loop)
    pos = m.end()
    done.append(report)
  if done:
    pieces.append(block[pos:])
    return ''.join(pieces), done
  found = _diffrn_refln_hklf5(block)
  if found is None:
    return block, []
  start, end, refl = found
  loop, report = _loop_for(refl, '_diffrn_refln (scale_group_code = HKLF 5 batch)')
  if keep:
    return block[:end] + loop + block[end:], [report]
  return block[:start] + loop + block[end:], [report]


def convert_cif_text(text, keep=True):
  """(new text, [what was done]): HKLF 5 reflections of each data block also as the _twin_refln loop.

  The source is an .hkl text field (_shelx_hkl_file, _iucr_refine_reflections_details) with negative batch
  numbers, or else the _diffrn_refln loop Olex2's CifMerge writes, with the batch in
  _diffrn_refln_scale_group_code. keep=True (Olex2's way for now): the source stays and the loop goes right after
  it -- hardly any program reads _twin_refln yet. keep=False: the loop replaces the source (a text field's
  _shelx_hkl_checksum goes with it). HKLF 4 data and blocks that already have the loop are left alone; the loop
  is checked to give the very same reflections back before anything changes."""
  marks = [m.start() for m in _DATA.finditer(text)]
  if not marks or marks[0] != 0:
    marks = [0] + marks
  marks.append(len(text))
  out, done = [], []
  for a, b in zip(marks, marks[1:]):
    new, d = _convert_block(text[a:b], keep)
    out.append(new)
    done += d
  return ''.join(out), done


def convert_cif_file(path, keep=True):
  """convert_cif_text() on a CIF on disk, written back in place (through a temporary file, so a failure never
  leaves half a CIF). Meant for the CIF Olex2 has just merged (ACTA/CifMerge). [what was done]."""
  import os
  with open(path, encoding='utf-8', errors='replace', newline='') as f:
    text = f.read()
  crlf = '\r\n' in text
  new, done = convert_cif_text(text.replace('\r\n', '\n'), keep)
  if done:
    tmp = path + '.twin_refln.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\r\n' if crlf else '\n') as f:
      f.write(new)
    os.replace(tmp, path)
  return done


_LOOP_END = ('_', 'loop_', 'data_', 'save_', ';', '#')


def hklf5_from_cif_text(text, block=None):
  """HKLF 5 lines (with the 0 0 0 line) from the _twin_refln loop of a CIF block (the first block with one when
  block is None), or None when there is no such loop. For refinement programs that need an .hkl on disk."""
  lines = text.replace('\r\n', '\n').split('\n')
  in_block = block is None
  i, n = 0, len(lines)
  while i < n:
    s = lines[i].strip()
    if s.lower().startswith('data_'):
      if block is not None:
        if in_block:
          return None
        in_block = s[5:].lower() == block.lower()
    elif in_block and s.lower() == 'loop_' and i + 1 < n and \
        lines[i + 1].strip().lower().replace('.', '_').startswith('_twin_refln_'):
      tags, vals = [], []
      j = i + 1
      while j < n and lines[j].strip().startswith('_'):
        tags.append(lines[j].strip())
        j += 1
      while j < n and lines[j].strip() and not lines[j].strip().lower().startswith(_LOOP_END):
        vals += lines[j].split()
        j += 1
      return rows_to_hklf5(loop_rows(tags, vals))
    i += 1
  return None


def main(argv=None):
  argv = sys.argv[1:] if argv is None else list(argv)
  keep = '--replace' not in argv
  argv = [a for a in argv if a != '--replace']
  if len(argv) != 2:
    print('\n'.join(__doc__.strip().split('\n')[-2:]))
    return 2
  src, dst = argv
  import os
  if os.path.abspath(src) == os.path.abspath(dst):
    print("Will not overwrite the input CIF; give another output name.")
    return 2
  with open(src, encoding='utf-8', errors='replace', newline='') as f:
    text = f.read().replace('\r\n', '\n')
  new, done = convert_cif_text(text, keep)
  if not done:
    print("No HKLF 5 reflections without a _twin_refln loop in %s; nothing written." % src)
    return 1
  with open(dst, 'w', encoding='utf-8', newline='\n') as f:
    f.write(new)
  for d in done:
    print(d)
  print("Written: %s" % dst)
  return 0


if __name__ == '__main__':
  sys.exit(main())
