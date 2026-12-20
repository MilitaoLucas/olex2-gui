"""
gui/disorder/__init__.py

Disorder modelling and display tools for the Olex2 GUI.

This module is the sole Olex2 interface for the disorder package.
Pure-Python helpers live in _core.py and are fully testable without Olex2.

Public API (registered with Olex2 as spy.gui.disorder.*)
---------------------------------------------------------
    get_existing_fvar_dropdown_items()
    set_part_colour([part])
    set_palette(name)
    part_material(part)
    set_pC()
    set_pA_or_pB(part)
    set_mode_fit()
    has_disorder([num_return])
    show_parts([parts])
    sp [parts ...]   (macro: spy.sp 0 1 2 3; 'sp' in macro.xld)
    show_unique_only(), make_unique()   (back-compat no-ops)
    sel_part(part [,sel_bonds])
    set_part_display(parts, part)
    make_disorder_quicktools([scope, show_options])
    get_clear_all_parts_cmds()
    clear_all_parts()

Back-compat registrations under spy.gui.*
-----------------------------------------
    get_html_colour_from_material(mat)
    clear_all_parts()
"""

from __future__ import annotations
from ._core import _parse_atom_table
from . import palette
from . import fixiso as _fixiso


# All GUI templating goes through the one shared mechanism in
# gui/tools/tmpl.py: make_template_getter() binds a get_template(name)
# to this package's own templates.htm and to the olex2.dev_mode flag
# (so template edits show up live in dev mode).  It is imported lazily
# because gui/__init__.py loads this package before gui.tools has
# finished importing.
_get_template = None

def get_template(name: str) -> str:
  """Fetch a named template from this package's templates.htm."""
  global _get_template
  if _get_template is None:
    from gui.tools.tmpl import make_template_getter
    _get_template = make_template_getter(__file__)
  return _get_template(name)


# ---------------------------------------------------------------------------
# Module-level state
# ---------------------------------------------------------------------------

_known_materials: dict[str, str] = {}  # cache: material string -> HTML colour


# ===========================================================================
# FVAR queries
# ===========================================================================

def get_existing_fvar_dropdown_items() -> str:
  """
    Return a semicolon-separated string of existing FVAR indices
    suitable for an Olex2 input-combo dropdown.

    FVARs are 1-indexed in SHELX; the dropdown shows indices starting
    from 2 (FVAR 1 is the overall scale factor, not a disorder FVAR).
    Returns e.g. '2;3;4' if three FVARs are defined.
    """
  try:
    from olexFunctions import OV
    fvar_num = 0
    while OV.GetFVar(fvar_num) is not None:
      fvar_num += 1
    return ';'.join(str(i + 1) for i in range(fvar_num))
  except Exception as e:
    print(f"[disorder] Could not get FVAR list: {e}")
    return ''


# ===========================================================================
# Atom info
# ===========================================================================

def get_selected_atom_info() -> dict[str, dict[str, str]]:
  """
    Return info for currently selected atoms by running the Olex2
    'info' command and parsing its output.

    Returns {atom_name: {header: value, ...}, ...}.
    Returns {} if nothing is selected or the command fails.
    """
  try:
    import gui.tools as gt
    lines = gt.scrub('info')[1:]
    return _parse_atom_table(lines)
  except Exception as e:
    print(f"[disorder] Could not get atom info: {e}")
    return {}


# ===========================================================================
# Part manipulation
# ===========================================================================

def _get_controls() -> tuple[str, str, str]:
  """Read the three disorder GUI control values."""
  from olexFunctions import OV
  val_parts      = OV.GetControlValue('SPLIT_PARTS',      None)
  val_fvars      = OV.GetControlValue('SPLIT_FVARS',      None)
  val_restraints = OV.GetControlValue('SPLIT_RESTRAINTS', None)
  return val_parts, val_fvars, val_restraints


def _use_palette() -> None:
  """Follow user.parts.palette, which the user may have changed."""
  from olexFunctions import OV
  palette.use(OV.GetParam('user.parts.palette', 'contrast'))


def part_material(part) -> str:
  """The Olex2 material of a PART, from the palette."""
  _use_palette()
  return palette.material(int(part))


def part_button_colours(part) -> tuple[str, str]:
  """(background, text) of a PART's button."""
  _use_palette()
  part = int(part)
  return palette.html(part), palette.text_colour(part)


def set_palette(name: str = '') -> None:
  """spy.gui.disorder.set_palette(name): colour the PARTs with another palette
  (contrast, blues, greens, warm, berry, earth); kept in user.parts.palette."""
  from olexFunctions import OV
  import olex
  name = str(name).strip().lower()
  if name not in palette.PALETTES:
    print("Palettes: %s" % ', '.join(
      '%s (%s)' % (n, palette.DESCRIPTIONS[n]) for n in palette.PALETTES))
    return
  OV.SetParam('user.parts.palette', name)
  olex.m('spy.SaveUserParams()')
  print("PART palette: %s" % name)
  if OV.GetParam('user.parts.colour') and OV.ListParts():
    set_part_colour()
  OV.UpdateHtml()


def part_palette(name: str = '') -> None:
  """Macro 'spy.part_palette <name>': set_palette for the help buttons."""
  set_palette(name)


def _part_dict(part) -> dict:
  part = int(part)
  return {'part': part, 'coll': palette.collection(part), 'mat': part_material(part)}


def set_part_colour(part=None) -> None:
  """
    Set colours for disorder parts.

    If part is None, colours all parts currently in the model.
    Runs the 'set_part_colour_cmds' template via OV.runCommands.
    Does nothing if user.parts.colour is not set.
    """
  from olexFunctions import OV
  if not OV.GetParam('user.parts.colour'):
    return
  try:
    import olex
    if part in (None, ''):
      # no 'sp'/ShowP here: that undid a uniq view.  'sel part' takes the
      # atoms on screen; hidden PARTs are coloured when their button shows them
      parts = OV.ListParts() or ()
      olex.m('freeze true')
      for p in palette.order(parts):
        OV.runCommands(cmds=(get_template('set_part_colour_cmds') % _part_dict(p)).split('\n'))
      olex.m('freeze false')
    else:
      OV.runCommands(cmds=(get_template('set_part_colour_cmds') % _part_dict(part)).split('\n'))
  except Exception as e:
    print(f"[disorder] set_part_colour failed: {e}")


def set_pC() -> None:
  """
    Set part C (the common/shared part) for selected atoms.
    Runs the 'set_pC' template via OV.runCommands.
    """
  try:
    from olexFunctions import OV
    OV.runCommands(cmds=get_template('set_pC').split('\n'))
  except Exception as e:
    print(f"[disorder] set_pC failed: {e}")


def set_pA_or_pB(part: str) -> None:
  """
    Set selected atoms to disorder part A or B.

    part : 'A' or 'B'

    Reads GUI control values for parts, FVARs, and restraints, then
    runs the 'set_pA_or_pB' template. Q-peaks are renamed to C.
    """
  try:
    import olx
    from olexFunctions import OV

    val_parts, val_fvars, val_restraints = _get_controls()
    selected_atoms = get_selected_atom_info()
    d = {}

    if val_restraints != '--':
      d['restraints'] = val_restraints

        # Part assignment
    if val_parts != 'auto':
      idx = 0 if part == 'A' else 1
      p = val_parts.split('/')[idx].strip()
    else:
      p = '1' if part == 'A' else '2'
    d.update(_part_dict(p))

        # FVAR assignment
    if val_fvars != 'auto':
      d['fvar'] = val_fvars if part == 'A' else f'-{val_fvars}'
    else:
      d['fvar'] = '2' if part == 'A' else '-2'

    for atom in selected_atoms:
      olx.Sel(atom)
    OV.runCommands(cmds=(get_template('set_pA_or_pB') % d).split('\n'))

    for atom in selected_atoms:
      olx.Sel(atom)
      if atom.startswith('Q'):
        olx.Name('C')

  except Exception as e:
    print(f"[disorder] set_pA_or_pB failed: {e}")


def set_mode_fit() -> None:
  """
    Enter Olex2 'mode fit' for the selected atoms, respecting
    the current GUI control values for parts, FVARs, and restraints, and
    the 'Fix U' box (user.parts.fix_u): see fixiso.py.
    """
  try:
    from olexFunctions import OV
    val_parts, val_fvars, val_restraints = _get_controls()

    options = []
    if val_parts != 'auto':
      options.append(f'-p={val_parts.split("/")[0].strip()}')
    if val_fvars != 'auto':
      options.append(f'-v={val_fvars}')
    u = _fixiso._default_u() if OV.GetParam('user.parts.fix_u') else None

    _fixiso.start_fit([val_restraints] if val_restraints != '--' else [],
                      u, ' '.join(options))
  except Exception as e:
    print(f"[disorder] set_mode_fit failed: {e}")


# ===========================================================================
# Disorder detection
# ===========================================================================

def has_disorder(num_return: bool = False):
  """
    Return True (or 1) if the current model has real disorder parts.

    A model with only part 0 is not considered disordered.
    If num_return is True, returns 1 or 0 instead of True/False.
    """
  try:
    import olexex
    parts = olexex.OlexRefinementModel().disorder_parts()
    sp = set(parts) if parts else set()
    has = bool(sp and not (len(sp) == 1 and 0 in sp))
  except Exception:
    has = False
  return (1 if has else 0) if num_return else has


# ===========================================================================
# PART views inside a 'uniq' view
# ===========================================================================
# Until 2026-12 this kept its own list of atom labels (_unique_selection),
# filled from 'sel -a' on every PART click and never cleared: the first click
# on a full view stored every atom, so every later uniq was undone, and the
# list leaked into the next structure.  Now the fragment in view is whatever
# is on screen.  ShowP -v cannot keep it: the core finds fragments through
# asymmetric-unit connectivity, and in a K/borate polymer such as rdpm362 that
# joins nearly everything (uniq on C1: 49 atoms; ShowP 0 1 -v: 145).  So the
# atoms on screen that stay on screen (PART 0, or a PART that is kept) are
# selected, plain ShowP runs, and uniq on that selection brings back their
# fragments only -- the right symmetry copies too, since the selection holds
# the displayed atoms themselves.  Tested live on rdpm362, 2026-12-01.
# The core gaps are in hugo dev-notes 'ShowP and uniq'.

def _visible_atom_labels() -> list[str]:
  """Names of the atoms on screen.  Goes through the selection and leaves
  it empty: putting it back by name is wrong (sel() gives bonds as atom
  pairs), and show_parts, the only caller, changes the view anyway."""
  import olex
  olex.m('sel -a')
  labels = olex.f('sel(a)').split()
  olex.m('sel -u')
  return labels


def _uniq_in_effect() -> bool:
  import olexex
  from ._core import uniq_in_effect
  atoms = [(a['label'], a.get('part', 0), a.get('type', ''))
           for a in olexex.OlexRefinementModel(False).atoms()]
  return uniq_in_effect(_visible_atom_labels(), atoms)


def _part_list(parts) -> list[int]:
  """'0 1', '0,1', b'1', ('0', '2'), 'all' -> PART numbers; [] = all PARTs."""
  if isinstance(parts, (list, tuple)):
    items = parts
  else:
    items = [parts]
  out = []
  for item in items:
    if isinstance(item, bytes):
      item = item.decode()
    for word in str(item).replace(',', ' ').split():
      if word.lower() in ('all', 'main'):
        return []
      try:
        n = int(word)
      except ValueError:
        print(f"[disorder] '{word}' is not a PART number, ignored")
        continue
      if n not in out:
        out.append(n)
  return out


def _show_in_view(parts: list[int]) -> bool:
  """Switch PARTs inside the fragment(s) on screen.  False if no atom on
  screen stays on screen, so there is nothing to hold on to."""
  import olex
  anchor_parts = sorted(set(parts) | {0}) if parts else []
  olex.m('sel -u')
  olex.m('sel part ' + ' '.join(map(str, anchor_parts)) if anchor_parts else 'sel -a')
  if not olex.f('sel(a)').strip():
    return False
  olex.m(('ShowP %s -m' % ' '.join(map(str, anchor_parts))).replace('  ', ' '))
  olex.m('uniq')                 # the fragments of the selected atoms
  olex.m('sel -u')
  if parts and 0 not in parts:   # PART 0 was only the handle
    olex.m('sel part 0')
    if olex.f('sel(a)').strip():
      olex.m('hide -b')
    olex.m('sel -u')
  return True


def show_parts(parts='') -> None:
  """
    spy.gui.disorder.show_parts(0 1): ShowP that stays inside a uniq view.

    parts : PART numbers (space or comma separated); '' or all for all

    With user.parts.keep_unique set and a uniq in effect, only the
    fragment(s) on screen change PART; otherwise plain ShowP, as typed.
    """
  from olexFunctions import OV
  import olex
  numbers = _part_list(parts)
  plain = ('ShowP ' + ' '.join(map(str, numbers))).strip()
  if not OV.GetParam('user.parts.keep_unique'):
    olex.m(plain)
    return
  try:
    scoped = _uniq_in_effect()
  except Exception as e:
    # without the check, plain ShowP is the safe choice: it hides nothing
    print(f"[disorder] uniq check failed, showing all fragments: {e}")
    scoped = False
  if not scoped:
    olex.m(plain)
    return
  # The selection is not put back afterwards: sel() lists bonds as atom
  # pairs, so 'sel <that>' selected atoms -- hidden ones and PART 0 ones
  # too -- and the Col step then gave them the PART material, which
  # recoloured every C atom (ito227c, 2026-12-03).  ShowP drops it anyway.
  if not _show_in_view(numbers):
    print("[disorder] no atom on screen is in PART 0 or %s: showing all fragments"
          % ' '.join(map(str, numbers)))
    olex.m(plain)


def _colour_and_select(parts: list[int]) -> None:
  """What the 0|n buttons do after the switch: colour and select the
  PARTs, as user.parts.colour / user.parts.select say."""
  from olexFunctions import OV
  import olex
  shown = [p for p in parts if p != 0]
  if OV.GetParam('user.parts.colour'):
    if shown:
      for p in shown:
        set_part_colour(p)
    else:
      set_part_colour()
  if OV.GetParam('user.parts.select') and shown:
    olex.m('sel part ' + ' '.join(map(str, shown)))
    olex.m('sel atom bonds -a')


def sp(*parts) -> None:
  """
    Macro 'spy.sp 0 1 2 3' (and 'sp ...' from macro.xld): show these
    PARTs, any number of them, with the same settings as the 0|n buttons
    (Unique, Col, Sel).  No numbers: all PARTs.
    """
  import olex
  try:
    numbers = _part_list(parts)
    olex.m('freeze true')
    try:
      show_parts(numbers)
      _colour_and_select(numbers)
    finally:
      olex.m('freeze false')
  except Exception as e:
    print(f"[disorder] sp failed: {e}")


def show_unique_only() -> None:
  """Back-compat no-op: show_parts keeps the uniq view now.  Still called
  from older DrawPlus templates."""


def make_unique(add_to: bool = False) -> None:
  """Back-compat no-op (see show_unique_only)."""


# ===========================================================================
# Part selection and display
# ===========================================================================

def sel_part(part, sel_bonds: bool = True) -> None:
  """
    Select atoms in the given disorder part.
    Does nothing if user.parts.select is not set.
    If sel_bonds is True, also selects bonds connected to selected atoms.
    """
  try:
    from olexFunctions import OV
    import olex
    if not OV.GetParam('user.parts.select'):
      return
    olex.m(f'sel part {part}')
    if sel_bonds:
      olex.m('sel bonds where xbond.a.selected==true||xbond.b.selected==true')
  except Exception as e:
    print(f"[disorder] sel_part failed: {e}")


def set_part_display(parts, part) -> None:
  """
    Show the specified disorder parts and optionally colour and select them.

    parts : 'all' to show everything, or a space-separated part string
    part  : the specific part for colour/selection highlighting
    """
  try:
    from olexFunctions import OV
    import olex
    if parts in ('all', 'main'):
      show_parts()
      part = ''
    else:
      show_parts(f"0 {parts}")

    if OV.GetParam('user.parts.colour'):
      set_part_colour(part)

    if OV.GetParam('user.parts.select'):
      olex.m(f'sel part {parts}')
      olex.m('sel atom bonds -a')
  except Exception as e:
    print(f"[disorder] set_part_display failed: {e}")


# ===========================================================================
# Colour helpers
# ===========================================================================

def get_html_colour_from_material(mat) -> str | None:
  """
    Convert an Olex2 material parameter to an HTML hex colour string.

    If mat contains no ';', it is treated as a named colour scheme entry
    and looked up via drawplus.colour_schemes. Otherwise it is unpacked
    from a packed integer RGBA value.

    Results are cached in _known_materials.
    Returns None if conversion fails.
    """
  global _known_materials
  try:
    from olexFunctions import OV
    from ImageTools import IT
    import struct

    mat = str(mat)

    if ';' not in mat:
      scheme = OV.GetParam('drawplus.group_colour_scheme')
      mat = OV.GetParam(f'drawplus.colour_schemes.{scheme}.{mat}')
      if mat in _known_materials:
        return _known_materials[mat]
      return None

    if mat in _known_materials:
      return _known_materials[mat]

    packed = int(mat.split(';')[1])
    rgba   = struct.unpack('4B', struct.pack('>I', packed))
    rgb    = (rgba[3], rgba[2], rgba[1])
    html   = IT.RGBToHTMLColor(rgb)
    _known_materials[mat] = html
    return html

  except Exception as e:
    print(f"[disorder] get_html_colour_from_material failed: {e}")
    return None


# ===========================================================================
# Clear all parts
# ===========================================================================

def get_clear_all_parts_cmds() -> str:
  """
    Build the command string for resetting all disorder parts.
    Uses the 'reset_all_parts_cmds' template, passing even-numbered parts
    (the B/C parts that get removed when clearing disorder).
    """
  try:
    import olexex
    parts = set(olexex.OlexRefinementModel().disorder_parts())
    even_parts = ' '.join(
            str(p) for p in sorted(parts)
            if p != 0 and p % 2 == 0
        )
    return get_template('reset_all_parts_cmds') % even_parts
  except Exception as e:
    print(f"[disorder] get_clear_all_parts_cmds failed: {e}")
    return ''


def clear_all_parts() -> None:
  """
    Prompt the user then remove all disorder parts, resetting the structure.
    """
  try:
    import olx
    from olexFunctions import OV
    if olx.Alert('Run',
                 'PARTS will be removed and your structure will be reset. Continue?',
                 'NY') == 'N':
      return
    OV.runCommands(cmds=get_clear_all_parts_cmds().split('\n'))
  except Exception as e:
    print(f"[disorder] clear_all_parts failed: {e}")


# ===========================================================================
# Disorder quicktools HTML panel
# ===========================================================================

def make_disorder_quicktools(scope: str = 'main',
                             show_options: bool = True) -> str:
  """
    Generate and return the HTML for the disorder quicktools panel.

    scope        : panel scope string (default 'main')
    show_options : whether to show the options section (checkboxes, label combo)
    """
  try:
    import olexex
    from olexFunctions import OV

    if 'scope' in str(scope):
      scope = str(scope).split('scope=')[1]

    parts = set(olexex.OlexRefinementModel().disorder_parts())
    parts_display = ''

    for item in palette.order(parts):
      if item == 0:
        continue
      if OV.GetParam('user.parts.colour'):
        bg_colour, fg_colour = part_button_colours(item)
      else:
        bg_colour = OV.GetVar('linkButton.bgcolor')
        fg_colour = OV.GetVar('linkButton.fgcolor')

      d = {
        'part':         item,
        'parts':        item,
        'control':      palette.control(item),
        'scope':        scope,
        'show_options': show_options,
        'bg_colour':    bg_colour,
        'fg_colour':    fg_colour,
      }
      parts_display += get_template('part_0_and_n') % d

    clear_parts = get_template('reset_all_parts') % 'spy.gui.disorder.clear_all_parts()'

    dd = {
      'parts_display': parts_display,
      'scope':         scope,
      'show_options':  show_options,
      'clear_parts':   clear_parts,
    }

    template = 'disorder_quicktool' if show_options else 'disorder_quicktool_no_options'
    return get_template(template) % dd

  except Exception as e:
    print(f"[disorder] make_disorder_quicktools failed: {e}")
    return ''


# ===========================================================================
# Back-compat shims
# ===========================================================================
# Before the refactor these lived on gui/tools and were called as
# spy.gui.tools.hasDisorder / spy.gui.tools.make_disorder_quicktools.
# Several plugin .htm files (DrawPlus, ContextPlus, CifPlus/StructureChecking)
# still use those names, so keep them registered under the old scope.

def hasDisorder(num_return: bool = False):
  """Back-compat alias for has_disorder (old spy.gui.tools name)."""
  return has_disorder(num_return)


# ===========================================================================
# Olex2 registration
# ===========================================================================

try:
  from olexFunctions import OV
    # Modelling
  OV.registerFunction(get_existing_fvar_dropdown_items, False, 'gui.disorder')
  OV.registerFunction(set_part_colour,                  False, 'gui.disorder')
  OV.registerFunction(part_material,                    False, 'gui.disorder')
  OV.registerFunction(set_palette,                      False, 'gui.disorder')
    # also as the macro 'spy.part_palette blues': help buttons cannot hold '()'
  OV.registerMacro(part_palette, '')
  OV.registerFunction(set_pC,                           False, 'gui.disorder')
  OV.registerFunction(set_pA_or_pB,                     False, 'gui.disorder')
  OV.registerFunction(set_mode_fit,                     False, 'gui.disorder')
    # Display
  OV.registerFunction(has_disorder,                     False, 'gui.disorder')
  OV.registerFunction(show_parts,                       False, 'gui.disorder')
  OV.registerMacro(sp, '')    # 'spy.sp 0 1 2 3'; macro.xld 'sp' calls it
  _fixiso.register()          # fixiso, dpart, fitsplit (macro.xld calls them)
  OV.registerFunction(show_unique_only,                 False, 'gui.disorder')
  OV.registerFunction(make_unique,                      False, 'gui.disorder')
  OV.registerFunction(sel_part,                         False, 'gui.disorder')
  OV.registerFunction(set_part_display,                 False, 'gui.disorder')
  OV.registerFunction(make_disorder_quicktools,         False, 'gui.disorder')
  OV.registerFunction(get_clear_all_parts_cmds,         False, 'gui.disorder')
  OV.registerFunction(clear_all_parts,                  False, 'gui.disorder')
    # Back-compat: these were originally registered under 'gui' scope
  OV.registerFunction(get_html_colour_from_material,    True,  'gui')
  OV.registerFunction(clear_all_parts,                  True,  'gui')
    # Back-compat: old names still used by some plugin .htm files
  OV.registerFunction(hasDisorder,                      False, 'gui.tools')
  OV.registerFunction(make_disorder_quicktools,         False, 'gui.tools')
except ImportError:
  pass
