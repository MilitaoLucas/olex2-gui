"""A History sorted into lanes, for the History Lanes panel (gui/lanes).

  data set  >  solution  >  lane  >  entry

A lane is one way of refining the structure: IAM or NoSpherA2 (with its level: program, method, basis set,
charge, multiplicity), Kinematic or N-Beam for electron data, with or without solvent mask. Going back to a way
used before continues its lane. Nothing is stored for this: the lanes are worked out from what every entry keeps
(its .res and its settings), so that old histories have them, too.

An entry is faded when the latest entry of its lane was not made from it: the user went back to an earlier entry
and refined from there.

Works on the HistoryTree / Node objects of History.py, only through their attributes. Olex2-free, Python 3.8+.
"""

import datetime
import hashlib
import os
import re
import sys
import zlib

_TABLE_ENDINGS = ('.tsc', '.tscb', '.tshb')
# what an entry's settings do not say is the default of NoSpherA2.phil (only differences are kept)
_NSA2_DEFAULTS = {'source': 'OCC', 'method': 'B3LYP', 'basis_name': 'def2-SVP', 'charge': '0',
                  'multiplicity': '0'}
ELECTRON_WAVELENGTH = 0.1   # A: anything shorter is an electron beam


def nsa2_runs():
  """The module that reads the NoSpherA2 runs, or None when its folder is not there."""
  if 'nsa2_runs' not in sys.modules:
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'NoSpherA2', 'NSA2Folder')
    if not os.path.exists(os.path.join(folder, 'nsa2_runs.py')):
      return None
    if folder not in sys.path:
      sys.path.append(folder)
  import nsa2_runs as module
  return module


def _text(data):
  """An entry's compressed text; '' when there is none."""
  if not data:
    return ''
  if isinstance(data, str):   # entries of Python 2 times
    data = data.encode('latin1')
  return zlib.decompress(data).decode('utf-8', 'replace')


# ------------------------------------------------------------------------------------- what an entry says

def phil_value(phil, name):
  """The value of a setting in an entry's settings text, None when it is not there (= the default)."""
  m = re.search(r'^\s*%s\s*=\s*(.*?)\s*$' % re.escape(name), phil, re.M)
  if not m:
    return None
  v = m.group(1)
  if '*' in v:   # a choice: the chosen one carries the star
    c = re.search(r"'\*([^']*)'|\"\*([^\"]*)\"|(?:^|\s)\*(\S+)", v)
    if c:
      return next(g for g in c.groups() if g is not None)
  return v.strip('"\'').strip()


def _phil_scope(phil, scope):
  """The text of one scope of the settings ('NoSpherA2 { ... }'), '' when it is not there."""
  m = re.search(r'^\s*%s\s*\{' % re.escape(scope), phil, re.M)
  if not m:
    return ''
  depth, i = 1, m.end()
  while i < len(phil) and depth:
    depth += {'{': 1, '}': -1}.get(phil[i], 0)
    i += 1
  return phil[m.end():i - 1]


def _extras(res):
  """The <olex2.extras> block of a .res as one line (Olex2 wraps it with REM, also inside words)."""
  s, e = res.find('<olex2.extras>'), res.find('</olex2.extras>')
  if s < 0 or e < s:
    return ''
  return re.sub(r'\r?\nREM ?', '', res[s:e])


def _header(res, scope):
  """The settings of one scope (<scope a="1" b="2" ...) of the .res header; {} when it is not there."""
  m = re.search(r'<%s\b([^<>]*)' % scope, _extras(res))
  return dict(re.findall(r'([\w.]+)="([^"]*)"', m.group(1))) if m else {}


def ed_method(res):
  """(method, number of beams) of the dynamical refinement stored in a .res: ('Kinematic', None) without."""
  fields = _header(res, 'refinement')
  method = fields.get('method', 'Kinematic')
  return method, fields.get('beam_n') if method.startswith('N-Beam') else None


N_DEFAULT = P_DEFAULT = '10'   # Olex2 writes N and P into the .res only when they are not the default


def ed_settings(res):
  """{'edt', 'edt_refined', 'n', 'p', 'n_default', 'p_default'} of a dynamical refinement; None for any other."""
  method, n = ed_method(res)
  if not method.startswith('N-Beam'):
    return None
  m = re.search(r'<thickness\s+"([^"]*)"', _extras(res))
  p = _header(res, 'int').get('n_points')
  return dict(edt=_float(m.group(1)) if m else None, edt_refined=_header(res, 'thickness').get('grad') == 'true',
              n=n or N_DEFAULT, p=p or P_DEFAULT, n_default=not n, p_default=not p)


def z_header(res):
  """(Z score, R gap in %) in the header of a .res, or None. They belong to the model the test was made with, and
  not when it refined both hands: then nothing says which of those entries was kept."""
  z = _header(res, 'z')
  m = re.search(r'<z\s+"([^"]*)"', _extras(res))
  value = _float(m.group(1)) if m else None
  if not value or z.get('refine_after_inversion') == 'true':
    return None
  return value, _float(z.get('deltaR1'))


def reflections_used(res):
  """The number of reflections behind the R1 of all data, as olex2.refine and SHELXL note it; None without."""
  m = re.search(r'for all\s+(\d+)\s+data', res)
  return int(m.group(1)) if m else None


def _places(res):
  return {m.group(1).upper(): tuple(float(v) % 10 for v in m.groups()[1:]) for m in
          re.finditer(r'^([A-Za-z]{1,2}\w*)\s+\d+\s+(-?\d*\.\d+)\s+(-?\d*\.\d+)\s+(-?\d*\.\d+)\s', res, re.M)}


def inverted(a, b):
  """True when the model in the .res b is not where it is in a: the Z test took the other hand."""
  a, b = _places(a), _places(b)
  off = sorted(max(abs(x - y) for x, y in zip(a[k], b[k])) for k in a if k in b)
  return bool(off) and off[len(off) // 2] > 0.02


def z_result(table, node, info_of):
  """dict(z, gap, inverted) of the Z test made with this entry, or None. Olex2 makes the test after it stored the
  entry: new entries have it in node.ed_z (History.note_z), older ones only in the header of the next one."""
  if getattr(node, 'ed_z', None):
    return node.ed_z
  own = info_of(node)['z']
  for i in node._children:
    child = table[i]
    found = None if child.is_solution else info_of(child)['z']
    if found and found != own:
      return dict(z=found[0], gap=found[1], inverted=inverted(_text(node.res), _text(child.res)))
  return None


def wavelength(res):
  m = re.search(r'^CELL\s+(\S+)', res, re.M | re.I)
  try:
    return float(m.group(1)) if m else None
  except ValueError:
    return None


def _atoms_in(res, scope):
  """[(atom, its text)] of a block of the .res header that lists atoms: <scope <Fe1 "..."> <Br1 Cijk="...">>"""
  m = re.search(r'<%s\b((?:[^<>]|<[^<>]*>)*)>' % scope, _extras(res))
  return re.findall(r'<([^\s<>]+)([^<>]*)>', m.group(1)) if m else []


def model_extras(res):
  """What makes no lane of its own but is part of the model: 'EXTI off, anharmonic: Pr01, DISP refined: Fe05'."""
  def names(atoms):
    return ' '.join(a for a, _ in atoms[:4]) + (' +%d' % (len(atoms) - 4) if len(atoms) > 4 else '')
  ext = re.search(r'^(EXTI|SWAT)\b', res, re.M | re.I) or re.search(r'^(EXTI|SWAT)(?=[\d.-])', res, re.M | re.I)
  anh, disp = _atoms_in(res, 'anharmonics'), _atoms_in(res, 'dispersion')
  return ', '.join(['%s on' % ext.group(1).upper() if ext else 'EXTI off',
                    'anharmonic: ' + names(anh) if anh else 'anharmonic off',
                    'DISP refined: ' + names(disp) if disp else 'DISP not refined'])


def features(extras):
  """{'EXTI', 'anharmonic', 'DISP'}: what is on, from the text of model_extras."""
  return frozenset(name for name, off in (('EXTI', 'EXTI off'), ('anharmonic', 'anharmonic off'),
                                          ('DISP', 'DISP not refined')) if off not in extras)


PART = 0.9      # fewer of the lane's latest reflections than this: not compared with the others
LOOP_MAX = 5   # a longer one is work on the structure, not a trial


def side_loops(entries):
  """[(first, last, 'EXTI')] positions in a lane of what was tried and taken off again: up to LOOP_MAX entries with
  EXTI, anharmonic or DISP on, then off again with R1 back where it was. In 3290 real lanes 268 times something was
  switched on and off again; those that are longer or end at another R1 hold real work and are no side loops."""
  on, out, i = [features(e['info']['extras']) for e in entries], [], 1
  while i < len(entries):
    if on[i] > on[i - 1]:
      j = next((j for j in range(i + 1, min(i + LOOP_MAX + 1, len(entries))) if not on[j] > on[i - 1]), None)
      if j is not None and on[j] == on[i - 1]:
        before, after = entries[i - 1]['R1'], entries[j]['R1']
        if before is not None and after is not None and abs(after - before) <= max(0.001, 0.02 * before) and \
            not any(e['kept'] for e in entries[i:j]):
          tried = frozenset().union(*on[i:j]) - on[i - 1]
          out.append((i, j - 1, ' + '.join(n for n in ('EXTI', 'anharmonic', 'DISP') if n in tried)))
          i = j
    i += 1
  return out


def unrefined(tree, spare=()):
  """Solutions that can go: solved here, never refined, not the current one, not kept, not named in spare. The
  first one never goes, 'Revert to original' needs it."""
  out = []
  for i in tree._children[1:]:
    n = tree.link_table[i]
    if n.is_solution and not n._children and n is not tree.active_node and not getattr(n, 'kept', False) and \
        n.name not in spare and solved_by(n):
      out.append(n)
  return out


def space_group(res):
  """As the TITL line has it (Olex2 and SHELXT write '... in P2(1)/c'); '' when it does not."""
  m = re.search(r'^TITL\b.*\bin\s+([PABCIFRH][-\d()/a-zA-Z]*)', res, re.M)
  return m.group(1).replace('(', '').replace(')', '') if m else ''


def uses_nosphera2(phil, res):
  """Whether NoSpherA2 was on. Olex2 keeps its settings in the .res header, too, where they come first; older
  entries have them in the settings only."""
  v = _header(res, 'NoSpherA2').get('use_aspherical')
  return (v if v is not None else phil_value(_phil_scope(phil, 'NoSpherA2'), 'use_aspherical')) == 'True'


def nsa2_level(phil, res='', table=None):
  """The level of theory of a NoSpherA2 entry: dict(program, method, basis_name, charge, multiplicity). From
  the table it was refined against when the entry says so (Node.tsc), else from its settings. Settings that
  point to a ready-made table tell at most the program that made it: 'ORCA table', or just 'table'."""
  if table and table.get('level'):
    return dict(table['level'])
  scope = _phil_scope(phil, 'NoSpherA2')
  head = _header(res, 'electron_density_generator')
  v = {k: head.get(k, phil_value(scope, k)) for k in _NSA2_DEFAULTS}
  v = {k: (_NSA2_DEFAULTS[k] if v[k] is None else v[k]) for k in v}
  source = v.pop('source')
  runs = nsa2_runs()
  if source.lower().endswith(_TABLE_ENDINGS):
    origin = _header(res, 'table_of_form_factors').get('origin', '')
    origin = runs.program_name(origin) if runs and not origin.lower().endswith(_TABLE_ENDINGS) else ''
    if origin and not runs.uses_basis(origin):
      return _level(origin)   # pTB, xTB ...: the program is the level
    return _level(('%s table' % origin).strip())
  program = runs.program_name(source) if runs else source
  if runs and not runs.uses_basis(program) and program != 'OCC':
    v['method'] = v['basis_name'] = ''
  return _level(program, **v)


def _level(program, method='', basis_name='', charge='', multiplicity=''):
  # multiplicity 0 = not set
  return dict(program=program, method=method, basis_name=basis_name, charge=str(charge),
              multiplicity='' if str(multiplicity) == '0' else str(multiplicity))


# multiplicity -> 'HS', 'LS', 'IS' or '' for the structure shown; set by the
# History Lanes panel (needs the model), None here (and in the tests)
spin_state = None


def level_text(level):
  if level['program'].endswith('table'):
    return 'ready-made %s' % level['program']
  bits = [level['program'], '/'.join(x for x in (level['method'], level['basis_name']) if x)]
  if level['charge'] not in ('', '0'):
    bits.append('q=' + level['charge'])
  if level['multiplicity']:
    bits.append('m=' + level['multiplicity'])
    if spin_state is not None:
      try:
        bits.append(spin_state(level['multiplicity']))
      except Exception as err:   # the label without it
        print('History lanes: no spin state for m=%s (%s)' % (level['multiplicity'], err))
  return ' '.join(b for b in bits if b)


def entry_info(node):
  """What one History entry says about how it was made: a plain dict."""
  res, phil = _text(getattr(node, 'res', None)), _text(getattr(node, 'phil', None))
  program = getattr(node, 'program', None) or 'Unknown'
  own = program.startswith('olex2.refine')   # only olex2.refine can do N-Beam and NoSpherA2
  method, beams = ed_method(res) if own else ('Kinematic', None)
  wl = wavelength(res)
  nsa2 = None
  if own and uses_nosphera2(phil, res):
    nsa2 = nsa2_level(phil, res, getattr(node, 'tsc', None))
  hkl = re.search(r'<HklSrc "([^"]*)"', _extras(res))
  # HklSrc may carry more than the path (..."data.hkl) cell ..."): the file name is enough
  hkl = re.split(r'[\\/]+', hkl.group(1))[-1] if hkl else ''
  return dict(electrons=wl is not None and wl < ELECTRON_WAVELENGTH, ed=method, beams=beams,
              mask=bool(re.search(r'^ABIN\b', res, re.M)) or phil_value(phil, 'use_solvent_mask') == 'True',
              dyn=ed_settings(res) if own else None, z=z_header(res) if own else None, used=reflections_used(res),
              nsa2=nsa2, space_group=space_group(res), hkl=hkl, program=program, extras=model_extras(res))


def solved_by(node):
  """'olex2.solve FLINT' for an entry that is a structure solution; '' for a start that was not solved here: a
  branch, a CIF, or the model that was there when the History began."""
  label = getattr(node, 'first_label', None) or node.label or ''   # the user may have named it
  if not re.match(r'Solution \d+$', label):
    return ''
  solved = getattr(node, 'solved', None)
  if solved is None:   # made before this was noted: the first one may be a model from elsewhere
    solved = label != 'Solution 1'
  program, method = (getattr(node, a, None) or '' for a in ('program', 'method'))
  if not solved or program in ('', 'Unknown', 'Auto'):
    return ''
  return (program + ' ' + ('' if method == 'Unknown' else method)).strip()


def lane_key(info):
  level = info['nsa2']
  # R2SCAN and r2SCAN are the same
  level = tuple(sorted((k, v.lower()) for k, v in level.items())) if level else None
  return info['ed'].startswith('N-Beam'), level, info['mask']


def lane_label(info):
  bits = []
  if info['electrons']:
    bits.append('N-Beam' if info['ed'].startswith('N-Beam') else 'Kinematic')
  if info['nsa2']:
    bits.append('NoSpherA2 ' + level_text(info['nsa2']))
  elif not info['electrons']:
    bits.append('IAM')
  if info['mask']:
    bits.append('mask')
  return ' + '.join(bits)


# --------------------------------------------------------------------------------------------- the lanes

def _float(v):
  try:
    v = float(v)
    return v if v == v else None
  except (TypeError, ValueError):
    return None


def _solution_of(table, i, known):
  """Index of the solution an entry belongs to: itself or the nearest one above it."""
  path = []
  while i is not None and i not in known:
    path.append(i)
    if getattr(table[i], 'is_solution', False):
      known[i] = i
      break
    i = table[i]._primary_parent_node
  found = known.get(i)
  for p in path:
    known[p] = found
  return found


def build(tree, info_of=entry_info, goes_by=None):
  """The data sets of a History, in the order they came in:

    [dict(digest, name, active, solutions=
      [dict(node, label, space_group, best, best_entry, active, count, lanes=
        [dict(key, label, best, last, best_entry, active, loops, entries=
          [dict(node, R1, wR2, info, z, faded, active, kept)])])])]

  info_of: entry_info, or a version of it that remembers. goes_by: from data_sets(), so that one measurement
  on two scales is one data set. Walks the table of nodes, never the tree itself:
  a long refinement is a chain deeper than Python's recursion limit."""
  table = tree.link_table
  active = tree.active_node
  data, known, reachable = {}, {}, _reachable(tree)
  for i in reachable:
    node = table[i]
    sol_i = _solution_of(table, i, known)
    if sol_i is None:
      continue
    info = info_of(node)
    digest = tree.hklFilesMap.get(node.hkl, node.hkl) if getattr(node, 'hkl', None) else None
    digest = (goes_by or {}).get(digest, digest)
    ds = data.setdefault(digest, dict(digest=digest, name='', active=False, solutions={}))
    if not ds['name']:
      ds['name'] = info['hkl']
    sol = ds['solutions'].get(sol_i)
    if sol is None:
      s = table[sol_i]
      sol = ds['solutions'][sol_i] = dict(node=s, label=s.label or 'Solution', space_group='', best=None, best_entry=None,
                                          active=False, count=0, lanes={})
    if info['space_group']:
      sol['space_group'] = info['space_group']   # the latest: it may change during the refinement
    if node is active:
      ds['active'] = sol['active'] = True
    if node.is_solution:
      continue
    key = lane_key(info)
    lane = sol['lanes'].setdefault(key, dict(key=key, label=lane_label(info), best=None, last=None, active=False,
                                             entries=[]))
    r1 = _float(node.R1)
    lane['entries'].append(dict(node=node, index=i, R1=r1, wR2=_float(node.wR2), info=info, faded=False,
                                z=z_result(table, node, info_of) if info['dyn'] else None,
                                active=node is active, kept=bool(getattr(node, 'kept', False))))
    lane['active'] = lane['active'] or node is active
    sol['count'] += 1
  out = []
  for ds in data.values():
    ds['solutions'] = list(ds['solutions'].values())
    for sol in ds['solutions']:
      sol['lanes'] = list(sol['lanes'].values())
      for lane in sol['lanes']:
        _finish(table, lane)
      r = [l['best_entry'] for l in sol['lanes'] if l['best_entry']]
      sol['best_entry'] = min(r, key=lambda e: e['R1']) if r else None
      sol['best'] = sol['best_entry']['R1'] if r else None
    out.append(ds)
  return out


def _reachable(tree):
  """Indices of the nodes that hang in the tree, in the order they were made. A node taken out may still be in
  the table."""
  table, seen, todo = tree.link_table, set(), list(tree._children)
  while todo:
    i = todo.pop()
    if i not in seen:
      seen.add(i)
      todo.extend(table[i]._children)
  return sorted(seen)


def _finish(table, lane):
  """Fade what the lane's latest entry was not made from; find the side loops; best and last R1 of the others. The
  best needs about as many reflections as the latest."""
  line, i = set(), lane['entries'][-1]['index']
  while i is not None and i not in line:
    line.add(i)
    i = table[i]._primary_parent_node
  for e in lane['entries']:
    e['faded'] = e['index'] not in line
  lane['loops'], aside = side_loops(lane['entries']), set()
  for a, b, _ in lane['loops']:
    if not any(e['active'] for e in lane['entries'][a:b + 1]):
      aside.update(range(a, b + 1))
  r = [e for n, e in enumerate(lane['entries']) if e['R1'] is not None and not e['faded'] and n not in aside]
  used = r[-1]['info']['used'] if r else None
  for e in lane['entries']:   # R1 of a part of the data is no better model
    e['part'] = used if used and (e['info']['used'] or used) < PART * used else None
  best = min([e for e in r if not e['part']], key=lambda e: (e['R1'], -e['index'])) if r else None
  lane['best_entry'] = best
  lane['best'], lane['last'] = (best['R1'], r[-1]['R1']) if r else (None, None)


def reflections(data):
  """[(h, k, l, intensity)] of a stored set: .hkl text up to its 0 0 0 line, or a CIF loop."""
  out = []
  for ln in data.splitlines():
    try:
      r = int(ln[0:4]), int(ln[4:8]), int(ln[8:12]), float(ln[12:20])
    except ValueError:
      p = ln.split()
      try:   # a row of a CIF loop
        r = int(p[0]), int(p[1]), int(p[2]), float(p[3].split('(')[0])
      except (ValueError, IndexError):
        if out and ln.strip():
          break
        continue
    if r[0] == r[1] == r[2] == 0:
      break
    out.append(r)
  return out


def same_measurement(a, b):
  """Two sets (from reflections()) of one measurement: the same indices, and intensities that differ by one
  factor only. Programs write an .hkl again on another scale, rounded, or without batch numbers; that is no
  new data reduction. In 216 such pairs of real histories the factor is constant to 0.1 % (204) or scatters by
  3 % and more (12, really reduced again)."""
  if len(a) != len(b) or not a:
    return False
  sa, sb = {}, {}
  for rows, sums in ((a, sa), (b, sb)):
    for h, k, l, i in rows:
      n, s = sums.get((h, k, l), (0, 0.0))
      sums[(h, k, l)] = n + 1, s + i
  if any(sb.get(k, (0,))[0] != n for k, (n, _) in sa.items()):
    return False
  strong = sorted(sa, key=lambda k: -sa[k][1])[:max(20, len(sa) // 10)]
  ratios = sorted(sb[k][1] / sa[k][1] for k in strong if sa[k][1] > 0)
  if not ratios or ratios[len(ratios) // 2] <= 0:
    return sa == sb
  low, high = ratios[int(len(ratios) * 0.05)], ratios[int(len(ratios) * 0.95)]
  return (high - low) / ratios[len(ratios) // 2] < 0.01


def data_sets(hkl_files):
  """({digest: the digest its data set goes by}, {digest: number of reflections}) of the sets a History holds
  (HistoryTree.hklFiles)."""
  goes_by, counts, firsts = {}, {}, []
  for digest, data in hkl_files.items():
    r = reflections(_text(data))
    counts[digest] = len(r)
    first = next((d for d, x in firsts if same_measurement(x, r)), None)
    if first is None:
      firsts.append((digest, r))
    goes_by[digest] = first or digest
  return goes_by, counts


# ------------------------------------------------------------------- the NoSpherA2 table of an entry (Node.tsc)

def describe_table(struct_dir, name):
  """What an entry keeps of the NoSpherA2 table in use (Node.tsc): enough to find its run again after
  NoSpherA2 has moved it into its history, and its level of theory. The table itself is not kept (tables have
  up to some 100 MB). None when there is no table. Plain types only: it is pickled into the .hist6."""
  runs = nsa2_runs()
  if runs is None:
    return None
  top = [os.path.join(struct_dir, name + e) for e in runs.TABLE_ENDINGS]
  top = [t for t in top if os.path.exists(t)]
  if not top:
    return None
  st = os.stat(top[0])
  when = datetime.datetime.fromtimestamp(st.st_mtime)
  # the folder NoSpherA2 will move it to at the start of its next run is named after the table's time
  r = runs._make_run(struct_dir, name, '%s_%s' % (name, when.strftime(runs._STAMP)), when)
  charge = r['charge'] if r['charge'] or r['multiplicity'] else ''
  return dict(file=os.path.basename(r['table']), size=st.st_size, mtime=st.st_mtime,
              tail='' if r['fp'] else _tail_digest(r['table']), run=r['label'], fp=[list(f) for f in r['fp']],
              level=_level(r['program'], r['method'], r['basis_name'], charge, r['multiplicity']))


def _tail_digest(path):
  """Digest of the end of a table, where the numbers are. Olex2 rewrites the atom ids at its start (and so its
  time, sometimes its size) when it takes a table up, even after the refinement's History entry is made."""
  size = os.path.getsize(path)
  with open(path, 'rb') as f:
    f.seek(size - (1 << 16) if size > 1 << 17 else size // 2)
    return hashlib.md5(f.read()).hexdigest()


def find_run(table, found):
  """The run (one of nsa2_runs.scan) an entry's table came from, or None when it is gone."""
  fp = tuple(tuple(f) for f in table.get('fp') or ())
  if fp:   # logs and wavefunctions are never rewritten: the surest sign
    for r in found:
      if r['fp'] == fp:
        return r
    return None
  for r in found:
    if table.get('run') and r['label'] == table['run']:
      return r
  # no logs (XHARPy, a table from elsewhere): archived a second time it may be under another name
  for r in found:
    if not r['fp'] and table.get('tail') and _tail_digest(r['table']) == table['tail']:
      return r
  return None


def res_facts(res):
  """What olex2.refine notes at the end of a .res: {'R1_all', 'GOOF', 'Parameters', 'Reflections_all', 'Peak',
  'Hole', 'Shift_max', 'Flack' ...} as text; SHELXL's line for the peaks as well. {} without."""
  out = dict(re.findall(r'^\s*REM (\w+) = (\S+)\s*$', res, re.M))
  m = re.search(r'Highest difference peak\s+([\d.-]+),\s+deepest hole\s+([\d.-]+)', res)
  if m:
    out.setdefault('Peak', m.group(1))
    out.setdefault('Hole', m.group(2))
  return {k: v for k, v in out.items() if v not in ('n/a', 'None')}


SAME_GEOMETRY = 0.1   # Eh of nuclear repulsion


def wavefunctions(lanes, found):
  """The best refinement of every lane (its latest without R values) with the wavefunction behind its table:
  [dict(entry, lane, run, energy, delta_kj, geometry, gap, s2, s2_ideal, spin_ok)]. delta_kj: above the lowest of
  those that can be compared (one level of theory, basis set and charge; the multiplicity may differ); geometry:
  False when it was computed for another geometry than that lowest one, which changes an energy by far more than
  the spin state does. spin_ok: <S**2> is near what the multiplicity asks for (None: not said)."""
  rows, same, runs = [], {}, nsa2_runs()
  for lane in lanes:
    e = lane.get('best_entry') or lane['entries'][-1]
    table = getattr(e['node'], 'tsc', None)
    run = find_run(table, found) if table else None
    row = dict(entry=e, lane=lane, run=run, delta_kj=None, geometry=True, spin_ok=None)
    for k in ('energy', 'gap', 's2', 's2_ideal', 'repulsion'):
      row[k] = _float((run or {}).get(k))
    if row['s2'] is not None and row['s2_ideal'] is not None:
      row['spin_ok'] = abs(row['s2'] - row['s2_ideal']) <= max(0.1, 0.1 * row['s2_ideal'])
    if row['energy'] is not None:
      same.setdefault(runs._comparable(run), []).append(row)
    rows.append(row)
  for group in same.values():
    if len(group) > 1:
      low = min(group, key=lambda r: r['energy'])
      for r in group:
        r['delta_kj'] = (r['energy'] - low['energy']) * runs.HARTREE_KJ
        r['geometry'] = None in (r['repulsion'], low['repulsion']) or \
            abs(r['repulsion'] - low['repulsion']) <= SAME_GEOMETRY
  return rows


def entries_of_run(tree, run):
  """The History entries refined against this run's table: they lose it when the run is deleted."""
  table = tree.link_table
  return [table[i] for i in _reachable(tree)
          if getattr(table[i], 'tsc', None) and find_run(table[i].tsc, [run]) is not None]
