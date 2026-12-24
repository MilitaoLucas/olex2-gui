"""One data block of a CIF: read it, change it, write it back -- and nothing else in the file.

For refining a structure straight from its CIF (in place, with the History as the safety net): after a
refinement the block of that structure is replaced, the other blocks of the file stay byte for byte as they
were, and the file is written through a temporary file, so a failure never leaves half a CIF.

The pieces a refinement and the History need from a block:
  embedded_res / set_embedded_res     the instructions (.res) kept in the block
  reflections / set_reflections       the reflection data (loop or .hkl text field), as stored text
  reflections_digest                  a digest of that data, the same whatever the line endings

Plain text work, no CIF model: a CIF parser would rewrite (reformat) the whole file. Olex2-free, Python 3.8+.
"""

import hashlib
import os
import re

# the instructions in a block: Olex2 writes the first, SHELXL the second
RES_TAGS = ('_iucr_refine_instructions_details', '_shelx_res_file')
# the checksum SHELXL writes after a text field: it is wrong once the text changes, so it goes with it
_CHECKSUM = {'_shelx_res_file': '_shelx_res_checksum', '_shelx_hkl_file': '_shelx_hkl_checksum',
             '_iucr_refine_instructions_details': None, '_iucr_refine_reflections_details': None}
# reflection data, first found wins: loops by their first tags, then text fields
_REFLN_LOOPS = (('_diffrn_refln_', ('_diffrn_refln_intensity_net', '_diffrn_refln_intensity_u')),
                ('_twin_refln_', ('_twin_refln_f_squared_meas',)))
_REFLN_FIELDS = ('_shelx_hkl_file', '_iucr_refine_reflections_details')
_DATA = re.compile(r'data_(\S*)', re.I)


class CifBlockError(ValueError):
  pass


# --------------------------------------------------------------------------------------------- lines

def _lines(text):
  """[(start offset, line without its line end)] of a text; offsets count in the text as it is."""
  out = []
  pos = 0
  for ln in text.splitlines(True):
    out.append((pos, ln.rstrip('\r\n')))
    pos += len(ln)
  return out


def _outside_fields(lines):
  """The same lines, each with a flag: True when it is outside a ;-text field (where tags and data_ count)."""
  inside = False
  out = []
  for start, ln in lines:
    if ln.startswith(';'):
      out.append((start, ln, False))   # the opening or closing ; line itself belongs to the field
      inside = not inside
      continue
    out.append((start, ln, not inside))
  return out


# -------------------------------------------------------------------------------------------- blocks

def blocks(text):
  """[(name, start, end)] of the data blocks, end exclusive; a block runs to the next data_ line (outside text
  fields) or to the end of the file. What comes before the first block is no block."""
  heads = []
  for start, ln, outside in _outside_fields(_lines(text)):
    if outside:
      m = _DATA.match(ln)
      if m:
        heads.append((m.group(1), start))
  return [(name, start, heads[i + 1][1] if i + 1 < len(heads) else len(text))
          for i, (name, start) in enumerate(heads)]


def find_block(text, name):
  """(start, end) of the block called name (case does not matter, as in CIF); CifBlockError if it is missing
  or there twice."""
  found = [(s, e) for n, s, e in blocks(text) if n.lower() == name.lower()]
  if not found:
    raise CifBlockError("there is no data_%s in this CIF" % name)
  if len(found) > 1:
    raise CifBlockError("data_%s is in this CIF %d times" % (name, len(found)))
  return found[0]


def get_block(text, name):
  s, e = find_block(text, name)
  return text[s:e]


def replace_block(text, name, new_block):
  """The text with block name replaced by new_block (which must be that block: data_<name> first). The text
  before and after it is kept exactly."""
  first = new_block.lstrip().split('\n', 1)[0].strip()
  m = _DATA.match(first)
  if not m or m.group(1).lower() != name.lower():
    raise CifBlockError("the new text is not data_%s (it starts with %r)" % (name, first[:40]))
  s, e = find_block(text, name)
  nl = '\r\n' if '\r\n' in text else '\n'
  new_block = new_block.replace('\r\n', '\n').replace('\n', nl)
  if e < len(text) and not new_block.endswith(nl):
    new_block += nl   # the next block keeps its own line
  return text[:s] + new_block + text[e:]


def read_cif(path):
  with open(path, encoding='utf-8', errors='surrogateescape', newline='') as f:
    return f.read()


def write_block(path, name, new_block):
  """Replace block name in the CIF at path with new_block, in place. The other blocks are checked to be byte
  for byte what they were before the file is swapped in (temporary file, os.replace)."""
  text = read_cif(path)
  new = replace_block(text, name, new_block)
  old_rest = [(n, text[s:e]) for n, s, e in blocks(text) if n.lower() != name.lower()]
  new_rest = [(n, new[s:e]) for n, s, e in blocks(new) if n.lower() != name.lower()]
  if old_rest != new_rest or len(blocks(new)) != len(blocks(text)):
    raise CifBlockError("writing data_%s would change other blocks of %s; nothing written" % (name, path))
  tmp = path + '.block.tmp'
  with open(tmp, 'w', encoding='utf-8', errors='surrogateescape', newline='') as f:
    f.write(new)
  os.replace(tmp, path)
  return new


# ------------------------------------------------------------------------------------- text fields

def _field(block, tags):
  """(tag, start, end, value) of the first ;-text field under one of tags: start..end spans the tag line,
  the field and a checksum line after it; value is the text between the ; lines. None when there is none."""
  lines = _outside_fields(_lines(block))
  low = [t.lower() for t in tags]
  for i, (start, ln, outside) in enumerate(lines):
    if not outside:
      continue
    tag = ln.strip().lower()
    if tag not in low or i + 1 >= len(lines) or not lines[i + 1][1].startswith(';'):
      continue
    j = i + 2
    while j < len(lines) and not lines[j][1].startswith(';'):
      j += 1
    if j >= len(lines):
      raise CifBlockError("the text field %s is never closed" % ln.strip())
    value = block[lines[i + 1][0] + 1:lines[j][0]]   # after the ;  (text may follow it on the same line)
    if not lines[i + 1][1][1:].strip():
      value = value[2:] if value.startswith('\r\n') else value[1:]
    end_line = j + 1
    real = tags[low.index(tag)]
    cks = _CHECKSUM.get(real)
    if cks and end_line < len(lines) and lines[end_line][1].strip().lower().startswith(cks):
      end_line += 1
    end = lines[end_line][0] if end_line < len(lines) else len(block)
    return real, start, end, value.replace('\r\n', '\n').rstrip('\n')
  return None


def _field_text(tag, value, nl):
  return '\n'.join([tag, ';', value.replace('\r\n', '\n').rstrip('\n'), ';']).replace('\n', nl) + nl


def embedded_res(block):
  """The instructions (.res text) kept in the block, or None."""
  f = _field(block, RES_TAGS)
  return None if f is None else f[3]


def set_embedded_res(block, res):
  """The block with its instructions replaced by res (a SHELXL checksum after them goes: it no longer fits).
  A block without instructions gets them at its end, under Olex2's tag."""
  nl = '\r\n' if '\r\n' in block else '\n'
  f = _field(block, RES_TAGS)
  if f is None:
    tail = block if block.endswith(nl) else block + nl
    return tail + nl + _field_text(RES_TAGS[0], res, nl)
  tag, s, e, _ = f
  return block[:s] + _field_text(tag, res, nl) + block[e:]


# --------------------------------------------------------------------------------------- reflections

def _loop_span(block, prefix, need):
  """(start, end) of the loop whose tags start with prefix and that has all tags in need; None if none."""
  lines = _outside_fields(_lines(block))
  i, n = 0, len(lines)
  while i < n:
    start, ln, outside = lines[i]
    if outside and ln.strip().lower() == 'loop_':
      j = i + 1
      tags = []
      while j < n and lines[j][2] and lines[j][1].strip().startswith('_'):
        tags.append(lines[j][1].strip().lower().replace('.', '_'))
        j += 1
      while j < n and not (lines[j][2] and lines[j][1].strip().lower().startswith(('_', 'loop_', 'data_', 'save_'))):
        j += 1
      while j > i + 1 + len(tags) and (not lines[j - 1][1].strip() or lines[j - 1][1].lstrip().startswith('#')):
        j -= 1   # blank and comment lines after a loop are not part of it
      values = ' '.join(ln for _, ln, _ in lines[i + 1 + len(tags):j]).split()
      if tags and tags[0].startswith(prefix) and all(t in tags for t in need) and \
          any(v not in ('?', '.') for v in values):   # a placeholder loop of ? holds no data
        return start, lines[j][0] if j < n else len(block)
      i = j
      continue
    i += 1
  return None


def _reflection_span(block):
  """(kind, start, end) of the block's reflection data; None if it has none."""
  for prefix, need in _REFLN_LOOPS:
    span = _loop_span(block, prefix, need)
    if span:
      return prefix.rstrip('_'), span[0], span[1]
  f = _field(block, _REFLN_FIELDS)
  if f:
    return f[0], f[1], f[2]
  return None


def reflections(block):
  """(kind, text) of the block's reflection data as stored text (the loop, or the tag with its text field),
  with \\n line ends; None if the block has none. kind: _diffrn_refln, _twin_refln or the text field tag."""
  span = _reflection_span(block)
  if span is None:
    return None
  kind, s, e = span
  return kind, block[s:e].replace('\r\n', '\n').rstrip('\n') + '\n'


def reflections_digest(block):
  """md5 of the reflection data (whatever the line ends, trailing blanks ignored); None if there is none."""
  r = reflections(block)
  if r is None:
    return None
  text = '\n'.join(ln.rstrip() for ln in r[1].split('\n'))
  return hashlib.md5(text.encode('utf-8', 'surrogateescape')).hexdigest()


def set_reflections(block, stored):
  """The block with its reflection data replaced by stored text from reflections(); a block without any gets
  it at its end."""
  nl = '\r\n' if '\r\n' in block else '\n'
  stored = stored.replace('\r\n', '\n').rstrip('\n').replace('\n', nl) + nl
  span = _reflection_span(block)
  if span is None:
    tail = block if block.endswith(nl) else block + nl
    return tail + nl + stored
  _, s, e = span
  return block[:s] + stored + block[e:]


def _f8(raw):
  """A CIF number in 8 columns with its decimal point: the text itself when it fits, else rounded as little as
  possible. None if it is no number."""
  raw = re.sub(r'\(\d+\)$', '', raw)
  if re.match(r'^[-+]?(\d+\.\d*|\.\d+)$', raw) and len(raw) <= 8:
    return raw.rjust(8)
  if re.match(r'^[-+]?\d+$', raw) and len(raw) <= 7:
    return (raw + '.').rjust(8)
  try:
    v = float(raw)
  except ValueError:
    return None
  for n in range(6, -1, -1):
    s = '%.*f' % (n, v) if n else '%.0f.' % v
    if len(s) <= 8:
      return s.rjust(8)
  return None


def hkl_text(block):
  """The block's reflections as the text of an .hkl file, with the numbers the CIF has: Olex2's own export puts
  large intensities on another scale, which the model's scale factor, extinction and weights know nothing of.
  None for what is not a plain list (twin data, a value that does not fit): take the export then."""
  r = reflections(block)
  if r is None:
    return None
  kind, text = r
  if kind != '_diffrn_refln':
    f = _field(block, (kind,)) if kind in _REFLN_FIELDS else None
    if f is None:
      return None
    body = f[3].replace('\r\n', '\n').strip('\n')
    return body + '\n' if re.match(r'\s*-?\d+\s*-?\d+\s*-?\d+', body) else None
  tags, rows = [], []
  for ln in text.split('\n')[1:]:
    t = ln.split()
    if not t or t[0].startswith('#'):
      continue
    if t[0].startswith('_'):
      tags.append(t[0].lower())
    else:
      rows.append(t)
  p = '_diffrn_refln_'
  try:
    col = [tags.index(p + x) for x in ('index_h', 'index_k', 'index_l', 'intensity_net')]
    col.append(tags.index(p + 'intensity_u') if p + 'intensity_u' in tags else tags.index(p + 'intensity_sigma'))
  except ValueError:
    return None
  batch = tags.index(p + 'scale_group_code') if p + 'scale_group_code' in tags else None
  out = []
  for t in rows:
    if len(t) != len(tags):
      return None
    i, s = _f8(t[col[3]]), _f8(t[col[4]])
    if i is None or s is None or not all(re.match(r'^[-+]?\d{1,3}$', t[c]) for c in col[:3]):
      return None
    ln = '%4d%4d%4d%s%s' % (int(t[col[0]]), int(t[col[1]]), int(t[col[2]]), i, s)
    if batch is not None:
      if not re.match(r'^-?\d{1,3}$', t[batch]):
        return None
      ln += '%4d' % int(t[batch])
    out.append(ln)
  return '\n'.join(out + ['%4d%4d%4d%8.2f%8.2f' % (0, 0, 0, 0, 0)]) + '\n' if out else None


def audit_creation_method(block):
  """The block's _audit_creation_method (first line of it), or ''."""
  lines = _outside_fields(_lines(block))
  for i, (start, ln, outside) in enumerate(lines):
    if outside and ln.strip().lower().startswith('_audit_creation_method'):
      rest = ln.strip()[len('_audit_creation_method'):].strip()
      if rest:
        return rest.strip('\'"')
      if i + 1 < len(lines):
        nxt = lines[i + 1][1]
        if nxt.startswith(';') and i + 2 < len(lines):
          return lines[i + 2][1].strip()
        return nxt.strip().strip('\'"')
  return ''


def made_by_olex2(block):
  """True when Olex2 wrote this block (its _audit_creation_method says so)."""
  return 'olex2' in audit_creation_method(block).lower()


# the line that stands for the reflection data in a block kept without it (History nodes)
REFLECTIONS_MARK = '#olex2_history: reflections stored separately'


def split_reflections(block):
  """(block with the reflection data replaced by REFLECTIONS_MARK, the data as reflections() gives it); the
  data is None (and the block unchanged) when there is none. For the History: the block is kept per
  refinement, the reflections once."""
  span = _reflection_span(block)
  if span is None:
    return block, None
  kind, s, e = span
  nl = '\r\n' if '\r\n' in block else '\n'
  data = block[s:e].replace('\r\n', '\n').rstrip('\n') + '\n'
  return block[:s] + REFLECTIONS_MARK + nl + block[e:], data


def join_reflections(block, data):
  """The inverse of split_reflections."""
  if data is None:
    return block
  nl = '\r\n' if '\r\n' in block else '\n'
  mark = REFLECTIONS_MARK + nl
  if block.count(mark) != 1:
    raise CifBlockError("the kept block has %d reflection marks, not 1" % block.count(mark))
  return block.replace(mark, data.rstrip('\n').replace('\n', nl) + nl)


# ------------------------------------------------------------------- one block carrying on from another

# what a refinement works out anew: never taken over from the block before it
_DERIVED = ('_refine_', '_refln', '_atom_site', '_geom_', '_shelx_', '_iucr_refine', '_olex2_refine', '_smtbx',
            '_diffrn_refln_', '_twin_refln', '_audit_creation_')
# these look like results but are written by hand, or say how the structure was solved
_NOT_DERIVED = re.compile(r'_special_details$|^_atom_sites_solution_')
_EMPTY = ('', '?', '.')


def _measured_refln(tags):
  """Whether a _refln_ loop holds measured data (unmerged intensities with frame and tilt angles, as PETS writes
  them) and nothing calculated: it cannot be worked out again."""
  return any(re.match(r'_refln_(intensity|f_squared|f)_meas$', t) for t in tags) and \
      not any('_calc' in t for t in tags)


def items(block):
  """[(tags, start, end, value)] of the block's items, in order: a single tag with its value (text field
  included), or a loop with all its tags (value None). Comments and blank lines between items belong to none."""
  lines = _outside_fields(_lines(block))
  out, i, n = [], 0, len(lines)

  def starts(j):
    return lines[j][2] and lines[j][1].strip().lower().startswith(('_', 'loop_', 'data_', 'save_'))
  while i < n:
    text = lines[i][1].strip()
    if not starts(i) or text.lower().startswith(('data_', 'save_')):
      i += 1
      continue
    j = i + 1
    if text.lower().startswith('loop_'):
      tags, value = [], None
      while j < n and lines[j][2] and (lines[j][1].strip().startswith('_') or not lines[j][1].strip()):
        if lines[j][1].strip():
          tags.append(lines[j][1].split()[0].lower())
        j += 1
    else:
      tags, value = [text.split()[0].lower()], text[len(text.split()[0]):].strip()
    while j < n and not starts(j):
      j += 1
    end = j
    while end > i + 1 and lines[end - 1][2] and (not lines[end - 1][1].strip() or
                                                 lines[end - 1][1].lstrip().startswith('#')):
      end -= 1
    stop = lines[end][0] if end < n else len(block)
    if value is not None and not value:
      value = block[lines[i + 1][0]:stop].strip().strip(';').strip() if end > i + 1 else ''
    out.append((tuple(tags), lines[i][0], stop, value))
    i = j
  return out


def carry_over(old, new):
  """The refined block new with what only the block before it (old) has: items of the structure's description,
  publication and the like that are missing or '?' in new. What a refinement works out is never taken over."""
  nl = '\r\n' if '\r\n' in new else '\n'

  def text_of(s, e):
    return old[s:e].replace('\r\n', '\n').rstrip('\n').replace('\n', nl) + nl
  have = {}
  for tags, s, e, value in items(new):
    for t in tags:
      have[t] = (s, e, value)
  swap, add = [], []
  for tags, s, e, value in items(old):
    if value is None and _measured_refln(tags):
      # a block has room for one _refln_ loop: the calculated one gives way
      swap.extend((s2, e2, '') for tags2, s2, e2, v2 in items(new)
                  if v2 is None and any(t.startswith('_refln_') for t in tags2))
      add.append(text_of(s, e))
      continue
    if any(t.startswith(_DERIVED) and not _NOT_DERIVED.search(t) for t in tags) or \
        (value is not None and value.strip('\'"') in _EMPTY):
      continue
    known = [have[t] for t in tags if t in have]
    if not known:
      add.append(text_of(s, e))
    elif len(tags) == 1 and value is not None and known[0][2] is not None and \
        known[0][2].strip('\'"') in _EMPTY:
      swap.append(known[0][:2] + (text_of(s, e),))
  for s, e, text in sorted(swap, reverse=True):
    new = new[:s] + text + new[e:]
  if add:
    new = (new if new.endswith(nl) else new + nl) + nl + ''.join(add)
  return new


def refined_block(old, new, name):
  """The block to write after a refinement: new (from the refinement's own CIF) under the structure's name, the
  reflections exactly as in old, and what only old has (carry_over)."""
  new = re.sub(r'\A\s*data_\S*', lambda m: 'data_' + name, new, count=1, flags=re.I)
  refl = reflections(old)
  if refl is not None:
    new = set_reflections(new, refl[1])
  return carry_over(old, new)
