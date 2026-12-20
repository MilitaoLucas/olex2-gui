"""
gui/disorder/fixiso.py

Disorder modelling in one step: PART, occupancy and a fixed Uiso together.

  fixiso [U]                       selected atoms isotropic, U fixed (user.parts.fix_u_value)
  fixiso off                       U refined again (selection, or all atoms in a PART)
  dpart n [occupancy] [fixiso [U]] PART, occupancy and fixed U for the selection
  fitsplit [same] [rigu] [fixiso [U]]   'mode fit -s'; U is fixed when the mode ends

Occupancy is 'free', or a number as in the .ins file: 21, -21 (free variable 2),
0.5 (refined, starts at 0.5), 10.5 (fixed at 0.5).

H atoms never get a fixed U.  They ride on their parent atom (-1.2 or -1.5), so
they follow it when 'anis' releases everything later.  That needs care after a
split: the core's 'mode fit -s' gives the new H atoms a U, but no parent.

The atoms are named '#c<id>' in all commands: labels can occur twice, e.g. in
residues.  The macros in macro.xld only call the functions here.
"""

from __future__ import annotations

H_TYPES = ('H', 'D')
NOT_ATOMS = ('Q',)
DEFAULT_U = 0.05
MAX_U = 1.0

VAR_UISO = 5   # catom_var_name_Uiso in the core's catom.h

_fit = None    # what start_fit saw, for fit_done


class BadInput(ValueError):
  """The command as typed makes no sense; the message is for the user."""


# ===========================================================================
# Pure Python: arguments
# ===========================================================================

def words(args) -> list[str]:
  """Macro arguments (bytes or str, unused ones empty) -> lower case words."""
  out = []
  for a in args:
    if isinstance(a, bytes):
      a = a.decode()
    out.extend(str(a).lower().split())
  return out


def _number(word):
  try:
    return float(word)
  except ValueError:
    return None


def check_u(value: float) -> float:
  if not 0 < value < MAX_U:
    raise BadInput("U must be between 0 and %g, not %g" % (MAX_U, value))
  return value


def take_fixiso(items: list[str], default_u: float):
  """Split off 'fixiso [U]': (other words, U or None)."""
  if 'fixiso' not in items:
    return items, None
  i = items.index('fixiso')
  rest = items[i + 1:]
  u = default_u
  if rest and _number(rest[0]) is not None:
    u = _number(rest.pop(0))
  return items[:i] + rest, check_u(u)


def parse_occupancy(word: str):
  """('free', None, None), ('start', 0.5, None), ('fix', 0.5, None) or
  ('var', coefficient, +-variable), read as SHELXL reads an sof."""
  if word == 'free':
    return 'free', None, None
  v = _number(word)
  if v is None:
    raise BadInput("'%s' is not an occupancy: use free, 21, -21, 0.5 ..." % word)
  var = int((abs(v) + 5) // 10)
  p = round(abs(v) - 10 * var, 6)
  if p <= 0 or (var < 2 and (v < 0 or p > 1)):
    raise BadInput("'%s' is not an occupancy: use free, 21, -21, 0.5 ..." % word)
  if var == 0:
    return 'start', p, None
  if var == 1:
    return 'fix', p, None
  return 'var', p, var if v > 0 else -var


def parse_dpart(items: list[str], default_u: float):
  """(part, occupancy or None, U or None)"""
  items, u = take_fixiso(items, default_u)
  if not items:
    raise BadInput("which PART? E.g. dpart 1 21 fixiso")
  try:
    part = int(items[0])
  except ValueError:
    raise BadInput("'%s' is not a PART number" % items[0])
  if len(items) > 2:
    raise BadInput("not understood: %s" % ' '.join(items[2:]))
  return part, parse_occupancy(items[1]) if len(items) == 2 else None, u


def parse_fitsplit(items: list[str], default_u: float):
  """(restraints, U or None)"""
  items, u = take_fixiso(items, default_u)
  unknown = [w for w in items if w not in ('same', 'rigu')]
  if unknown:
    raise BadInput("not understood: %s (use same, rigu, fixiso)" % ' '.join(unknown))
  return items, u


# ===========================================================================
# Pure Python: which atoms
# ===========================================================================
# atoms: {tag: dict(id, tag, label, type, part, uiso, iso, owner, nb, fixed,
# afixed)}.  'tag' is the place among the atoms not deleted: neighbours,
# owners, AFIX groups and variables use it.  'id' is what '#c' takes.

def heavy(atoms: dict, tags) -> list[int]:
  return [t for t in tags if atoms[t]['type'] not in H_TYPES + NOT_ATOMS]


def parent_of(atoms: dict, h: int):
  """The only atom an H is bonded to, or None."""
  nb = [n for n in atoms[h]['nb'] if n in atoms and atoms[n]['type'] not in NOT_ATOMS]
  return nb[0] if len(nb) == 1 and atoms[nb[0]]['type'] not in H_TYPES else None


def attached_h(atoms: dict, tags) -> list[int]:
  """The H atoms bonded to these atoms (and only to them)."""
  wanted = set(tags)
  return [t for t in atoms if atoms[t]['type'] in H_TYPES and parent_of(atoms, t) in wanted]


def loose_h(atoms: dict, tags) -> list[tuple[int, float]]:
  """[(H atom, 1.2 or 1.5)] for the H atoms on these atoms whose U should ride
  and does not: it is fixed, or the atom is placed by AFIX.  An H atom refined
  freely (no AFIX, U not fixed) is the user's choice and is left alone."""
  out = []
  for h in attached_h(atoms, tags):
    a = atoms[h]
    if a['owner'] is not None or not a['iso'] or not (a['fixed'] or a['afixed']):
      continue
    parent = parent_of(atoms, h)
    count = sum(1 for n in atoms[parent]['nb'] if n in atoms and atoms[n]['type'] in H_TYPES)
    kind = atoms[parent]['type']
    out.append((h, 1.5 if kind == 'O' or (kind in ('C', 'N') and count >= 3) else 1.2))
  return out


def split_atoms(atoms: dict, ids_before, ids_selected) -> list[int]:
  """After 'mode fit -s': the new atoms and the ones they were made from."""
  new = [t for t, a in atoms.items() if a['id'] not in ids_before and a['part'] != 0]
  if not new:
    return []
  old = [t for t, a in atoms.items() if a['id'] in ids_selected and a['part'] != 0]
  return old + new


# ===========================================================================
# Olex2
# ===========================================================================

def _read_model() -> dict:
  import olex_core
  rm = olex_core.GetRefinementModel(True)
  atoms = {}
  for r in rm['aunit']['residues']:
    number = r.get('number')
    for a in r['atoms']:
      owner = a.get('uisoOwner')
      atoms[a['tag']] = dict(
        id=a['aunit_id'], tag=a['tag'], type=a['type'], part=a['part'],
        label=a['label'] if number is None else '%s_%s' % (a['label'], number),
        iso='uiso' in a, uiso=a['uiso'][0] if 'uiso' in a else None,
        owner=owner['id'] if owner else None,
        nb=[n for n in a['neighbours'] if isinstance(n, int)],   # tuples: symmetry
        fixed=False, afixed=False)
  variables = rm['variables']['variables']
  if variables:
    for ref in variables[0]['references']:
      if ref['index'] == VAR_UISO and ref['id'] in atoms:
        atoms[ref['id']]['fixed'] = True
  for group in rm['afix']:
    for t in group['dependent']:
      if t in atoms:
        atoms[t]['afixed'] = True
  return atoms


def _selection(atoms: dict) -> list[int]:
  import olex
  names = {n.upper() for n in (olex.f('sel(a)') or '').split()}
  return [t for t, a in atoms.items() if a['label'].upper() in names]


def _run(command: str, atoms: dict, tags) -> None:
  import olex
  if tags and not olex.m('%s %s' % (command, ' '.join('#c%i' % atoms[t]['id'] for t in tags))):
    raise RuntimeError("'%s' failed" % command)


def _reselect(ids) -> None:
  import olex
  olex.m('sel -u')
  if ids:
    olex.m('sel atoms ' + ' '.join('#c%i' % i for i in ids))


def _default_u() -> float:
  from olexFunctions import OV
  return float(OV.GetParam('user.parts.fix_u_value', DEFAULT_U) or DEFAULT_U)


def _ride(tags) -> int:
  """Let the H atoms on these atoms ride again; how many were changed."""
  atoms = _read_model()
  todo = loose_h(atoms, [t for t in tags if t in atoms])
  for k in (1.2, 1.5):
    _run('fix uiso -%g' % k, atoms, [h for h, scale in todo if scale == k])
  return len(todo)


def _fix_u(atoms: dict, tags, u: float) -> str:
  tags = heavy(atoms, tags)
  if not tags:
    raise BadInput("no atoms to fix: select atoms other than H")
  _run('isot', atoms, tags)
  _run('fix uiso %g' % u, atoms, tags)
  n = _ride(tags)
  return "U fixed at %g for %i atom%s%s" % (
    u, len(tags), '' if len(tags) == 1 else 's', _h_text(n))


def _h_text(n: int) -> str:
  return "; U of %i H atom%s rides again" % (n, '' if n == 1 else 's') if n else ''


def _guarded(name: str, function) -> None:
  """Typing mistakes: one line.  Anything else is a fault: show where."""
  try:
    function()
  except BadInput as e:
    print("%s: %s" % (name, e))
  except Exception:
    import sys
    import traceback
    traceback.print_exc()
    if hasattr(sys, '_wing_debugger'):
      raise


def _need_selection(atoms: dict) -> list[int]:
  tags = _selection(atoms)
  if not tags:
    raise BadInput("select the atoms first")
  return tags


def fixiso(*args) -> None:
  """Macro 'fixiso [U]' / 'fixiso off' (see the top of this file)."""
  def run():
    items = words(args)
    atoms = _read_model()
    if items == ['off']:
      selected = _selection(atoms)
      tags = [t for t in heavy(atoms, selected or [t for t in atoms if atoms[t]['part'] != 0])]
      fixed = [t for t in tags if atoms[t]['iso'] and atoms[t]['fixed']]
      ids = [atoms[t]['id'] for t in selected]
      _run('free uiso', atoms, fixed)
      n = _ride(tags)
      _reselect(ids)
      print("fixiso: U refined again for %i atom%s%s" % (
        len(fixed), '' if len(fixed) == 1 else 's', _h_text(n)))
      return
    rest, u = take_fixiso(['fixiso'] + items, _default_u())
    if rest:
      raise BadInput("not understood: %s (use fixiso, fixiso 0.04 or fixiso off)" % ' '.join(rest))
    tags = _need_selection(atoms)
    text = _fix_u(atoms, tags, u)
    _reselect([atoms[t]['id'] for t in tags])
    print("fixiso: " + text)
  _guarded('fixiso', run)


def dpart(*args) -> None:
  """Macro 'dpart n [occupancy] [fixiso [U]]' (see the top of this file)."""
  def run():
    part, occupancy, u = parse_dpart(words(args), _default_u())
    atoms = _read_model()
    selected = _need_selection(atoms)
    main = heavy(atoms, selected)
    # the attached H atoms go with their parent, selected or not
    tags = sorted(set(main) | set(attached_h(atoms, main)) |
                  {t for t in selected if atoms[t]['type'] in H_TYPES})
    if not tags:
      raise BadInput("select atoms, not only Q peaks")
    _run('part %i' % part, atoms, tags)
    text = ["PART %i" % part]
    if occupancy:
      kind, p, var = occupancy
      if kind in ('start', 'fix'):
        _run('fix occu %g' % p, atoms, tags)
      if kind in ('start', 'free'):
        # without the H atoms: 'free occu' then links them to their parent
        _run('free occu', atoms, main or tags)
        text.append("occupancy refined")
      elif kind == 'fix':
        text.append("occupancy fixed at %g" % p)
      else:
        _run('fvar %i %g' % (var, p), atoms, tags)
        text.append("occupancy from %sfree variable %i" % ('' if var > 0 else '1 minus ', abs(var)))
    if u is not None and main:
      text.append(_fix_u(atoms, main, u))
    _reselect([atoms[t]['id'] for t in selected])
    print("dpart: " + ", ".join(text))
  _guarded('dpart', run)


def start_fit(restraints=(), u=None, options='') -> None:
  """'mode fit -s' on the selection; fit_done runs when the mode is left.  Also
  without a U to fix: the new H atoms have to ride in any case."""
  global _fit
  import olex
  from olexFunctions import OV
  atoms = _read_model()
  selected = _need_selection(atoms)
  _fit = dict(file=OV.FileFull(), u=u,
              before={a['id'] for a in atoms.values()},
              selected={atoms[t]['id'] for t in selected})
  olex.m(' '.join(['mode fit -s', *restraints, options, '-e=spy.fitsplit_done']))


def fitsplit(*args) -> None:
  """Macro 'fitsplit [same] [rigu] [fixiso [U]]' (see the top of this file)."""
  def run():
    restraints, u = parse_fitsplit(words(args), _default_u())
    start_fit(restraints, u)
  _guarded('fitsplit', run)


def fitsplit_done(*args) -> None:
  """Runs when the mode started by start_fit ends."""
  global _fit
  fit, _fit = _fit, None
  if not fit:
    return
  def run():
    from olexFunctions import OV
    if OV.FileFull() != fit['file']:
      return
    atoms = _read_model()
    tags = split_atoms(atoms, fit['before'], fit['selected'])
    if not tags:
      print("fitsplit: nothing was moved, so nothing was split")
      return
    if fit['u'] is not None and heavy(atoms, tags):
      print("fitsplit: " + _fix_u(atoms, tags, fit['u']))
    else:
      n = _ride(heavy(atoms, tags))
      if n:
        print("fitsplit: U of %i H atom%s rides on the parent atom" % (n, '' if n == 1 else 's'))
  _guarded('fitsplit', run)


def register() -> None:
  from olexFunctions import OV
  for macro in (fixiso, dpart, fitsplit, fitsplit_done):
    OV.registerMacro(macro, '')
