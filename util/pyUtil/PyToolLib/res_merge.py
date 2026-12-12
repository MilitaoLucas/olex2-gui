"""Changes made to a model while its CIF is loaded, put into the instructions (.res) the CIF has.

With a CIF loaded the Olex2 core can write two things, and neither is enough alone:
  export   the CIF's own instructions, exact and complete, but without any change made since loading
  file     the model as it is now, but rounded as in the CIF's tables, riding U values and fixed parameters as plain
           numbers, and without the instructions it does not hold (BOND, ACTA, FMAP, ...)

merge(then, now, own): then and now are 'file' just after loading and now, own is the export. Every value that is
the same in then and now is taken from own. No Olex2 imports.
"""

_HEAD_END = ('HKLF', 'END')
_COMMANDS = set('''ABIN ACTA AFIX ANIS ANSC ANSR BASF BIND BLOC BOND BUMP CELL CGLS CHIV CONF CONN DAMP DANG DEFS DELU
DFIX DISP EADP END EQIV EXTI EXYZ FEND FLAT FMAP FRAG FREE FVAR GRID HFIX HKLF HTAB ILSF ISOR L.S. LATT LAUE LIST LONE
MERG MORE MOVE MPLA NCSY NEUT OMIT PART PLAN PRIG REM RESI RIGU RTAB SADI SAME SFAC SHEL SIMU SIZE SPEC STIR SUMP SWAT
SYMM TEMP TIME TITL TWIN TWST UNIT WGHT WIGL WPDB XNPD ZERR'''.split())
_SKIP = ('TITL', 'REM', 'CELL', 'ZERR')


def _word(line):
  t = line.split()
  return t[0].upper().split('_')[0] if t else ''


def _logical(text):
  """Lines with their = continuations joined to them."""
  out, more = [], False
  for ln in text.replace('\r\n', '\n').split('\n'):
    if more:
      out[-1] += '\n' + ln
    else:
      out.append(ln)
    more = ln.rstrip().endswith('=') and _word(ln) not in ('REM', 'TITL')
  return out


def _tokens(line):
  return [t for t in line.split() if t != '=']


def _is_atom(line):
  t = _tokens(line)
  return len(t) >= 5 and bool(line[:1].strip()) and _word(line) not in _COMMANDS and t[1].isdigit()


def _split(text):
  """(instructions before the first atom, atoms with what stands between them, rest from HKLF on)"""
  lines = _logical(text)
  first = next((i for i, ln in enumerate(lines) if _is_atom(ln)), None)
  if first is None:
    raise ValueError("no atoms in the instructions")
  # AFIX, PART and RESI directly before the first atom belong to it
  while first and _word(lines[first - 1]) in ('AFIX', 'PART', 'RESI'):
    first -= 1
  last = next((i for i, ln in enumerate(lines) if i > first and _word(ln) in _HEAD_END), len(lines))
  return lines[:first], lines[first:last], lines[last:]


def _atoms(lines):
  """[(key, line)] of the atoms; key: (residue, label)."""
  out, resi = [], ''
  for ln in lines:
    if _word(ln) == 'RESI':
      resi = ' '.join(_tokens(ln)[1:]).upper()
      resi = '' if resi == '0' else resi
    elif _is_atom(ln):
      out.append(((resi, _tokens(ln)[0].upper()), ln))
  return out


def _pair(then, own):
  """For each atom of then its line in own (the same occurrence of the same name), or None."""
  have = {}
  for k, ln in own:
    have.setdefault(k, []).append(ln)
  return [have[k].pop(0) if have.get(k) else None for k, _ in then]


def _wrap(tokens):
  head, rest = tokens[:2], tokens[2:]
  first = '%-4s  %s  %s' % (head[0], head[1], ' '.join('%10s' % t for t in rest[:6]))
  return first + (' =\n ' + ' '.join('%10s' % t for t in rest[6:]) if len(rest) > 6 else '')


def _values(then, now, own):
  """now's tokens, own's where then and now agree; None if the three do not correspond."""
  t, n, o = _tokens(then), _tokens(now), _tokens(own)
  if len(t) != len(n) or len(t) != len(o):
    return None
  return [o[i] if t[i] == n[i] else n[i] for i in range(len(n))]


def _norm(line):
  return ' '.join(_tokens(line)).upper()


def _merge_atoms(then, now, own):
  t_atoms, n_atoms = _atoms(then), _atoms(now)
  partner = _pair(t_atoms, _atoms(own))
  free = list(range(len(t_atoms)))
  names = set(k for k, _ in n_atoms)

  def find(key, line):
    same = [i for i in free if t_atoms[i][0] == key]
    for i in same:
      if t_atoms[i][1] == line:
        return i
    if same:
      return same[0]
    for i in free:   # renamed: everything but the name is the same
      if t_atoms[i][0] not in names and _tokens(t_atoms[i][1])[1:] == _tokens(line)[1:]:
        return i
    return None
  out, resi = [], ''
  for ln in now:
    if _word(ln) == 'RESI':
      resi = ' '.join(_tokens(ln)[1:]).upper()
      resi = '' if resi == '0' else resi
    if not _is_atom(ln):
      out.append(ln)
      continue
    i = find((resi, _tokens(ln)[0].upper()), ln)
    if i is not None:
      free.remove(i)
      if partner[i] is not None:
        if t_atoms[i][1] == ln:
          ln = partner[i]
        else:
          v = _values(t_atoms[i][1], ln, partner[i])
          ln = _wrap(v) if v else ln
    out.append(ln)
  return out


def _merge_head(then, now, own):
  """own with what was added, removed or changed between then and now."""
  def lines(part):
    return [ln for ln in part if ln.strip() and _word(ln) not in _SKIP and not ln.startswith(' ')]
  t, n = lines(then), lines(now)
  gone, new = list(t), []
  for ln in n:
    if ln in gone:
      gone.remove(ln)
    else:
      new.append(ln)
  out = list(own)

  def where(line):
    for i, ln in enumerate(out):
      if _norm(ln) == _norm(line):
        return i
    same = [i for i, ln in enumerate(out) if _word(ln) == _word(line)]
    return same[0] if len(same) == 1 and [_word(x) for x in t].count(_word(line)) == 1 else None
  for old in gone:
    at = where(old)
    by = next((x for x in new if _word(x) == _word(old)), None)
    if at is None:
      continue
    if by is None:
      del out[at]
      continue
    new.remove(by)
    v = _values(old, by, out[at])
    out[at] = ' '.join(v) if v else by
  at = next((i for i, ln in enumerate(out) if _word(ln) in ('WGHT', 'FVAR')), len(out))
  return out[:at] + new + out[at:]


def _without_comments(text):
  return [ln for ln in _logical(text) if ln.strip() and _word(ln) not in ('REM', 'TITL')]


def changed(then, now):
  return _without_comments(then) != _without_comments(now)


def merge(then, now, own):
  """The instructions own with the changes made between then and now. ValueError if there are no atoms left."""
  if not changed(then, now):
    return own
  t, n, o = _split(then), _split(now), _split(own)
  return '\n'.join(_merge_head(t[0], n[0], o[0]) + _merge_atoms(t[1], n[1], o[1]) + o[2])
