"""
Selection tool (Work > Select): quick picks and conditions built on
`sel atoms where ...` / `sel bonds where ...`.

  spy.gui.selection.pick(name)      run a quick pick (PICKS below)
  spy.gui.selection.by_value()      the 'Atoms where' row: property, operator, value
  spy.gui.selection.where(atoms|bonds)  the free condition in SELECT_CONDITION
  spy.gui.selection.set_add(true|false) Add box: keep the selection or replace it
  spy.gui.selection.row(group)      html cells of one row of quick-pick buttons

Each command that runs is echoed in the console, so the tool also teaches the
syntax (rules: dev-notes dev/olex2/reference/sel-where). The rules that matter
here, all tested in Olex2: '=' is not an operator, a quoted value must touch
its operator unless the whole condition is in double quotes, brackets only
inside double quotes, '&&'/'||' are read left to right, hidden atoms are
skipped, an atom condition may not contain the text 'bond' (and vice versa).
"""

import re

from olexFunctions import OV
import olex
import olx

# name: (button label, kind, condition, replaces the selection, hint)
# kind 'atoms'/'bonds' = sel <kind> where <condition>; 'cmd' = plain command.
# replaces=False: the pick works on the selection, so it never clears it.
PICKS = {
  'all': ("All", 'cmd', "sel -a", True, "Select all atoms and bonds"),
  'non_h': ("Non-H", 'atoms', "atom.type!='H'&&atom.type!='Q'", True,
            "All atoms but H and Q-peaks"),
  'metals': ("Metals", 'atoms', "atom.type=='$M'", True, "All metal atoms"),
  'halogens': ("Halogens", 'atoms', "atom.type=='$X'", True, "All halogen atoms"),

  'h_riding': ("Riding", 'atoms', "atom.type=='H'&&atom.afix!=0", True,
               "H atoms placed by AFIX (riding)"),
  'h_free': ("Free", 'atoms', "atom.type=='H'&&atom.afix==0", True,
             "Freely refined H atoms (AFIX 0)"),
  'h_methyl': ("Methyl", 'atoms', "atom.afix==137||atom.afix==33", True,
               "H atoms of methyl groups (AFIX 137 and 33)"),
  'h_lone': ("Unbonded", 'atoms', "atom.type=='H'&&atom.bc==0", True,
             "H atoms bonded to nothing"),

  'lone': ("Lone atoms", 'atoms', "atom.bc==0&&atom.type!='Q'&&atom.type!='H'", True,
           "Atoms bonded to nothing, e.g. water O without its H"),
  'peaks': ("Q-peaks", 'atoms', "atom.type=='Q'", True, "All visible Q-peaks"),
  'isot': ("Isotropic", 'cmd', "sel isot>>sel -u atoms where atom.type=='H'", True,
           "Isotropic atoms other than H"),
  'parts': ("Disordered", 'atoms', "atom.part!=0", True, "All atoms in a PART other than 0"),
  'minor': ("Minor part", 'atoms', "atom.part!=0&&atom.occu<0.5", True,
            "Disordered atoms with an occupancy below 0.5"),
  'au': ("Asymmetric unit", 'atoms', "atom.symm==1", True,
         "In a grown or packed picture: the atoms at their own position, not the symmetry copies"),

  'b_h': ("to H", 'bonds', "bond.b.bai.z==1", True, "All bonds to H atoms"),
  'b_metal': ("to metals", 'bonds', "bond.a.type=='$M'", True, "All bonds to metal atoms"),
  'b_of_sel': ("of selected atoms", 'bonds', "bond.a.selected==true||bond.b.selected==true",
               False, "Adds every bond of the selected atoms"),
  'b_between': ("between selected", 'bonds', "bond.a.selected==true&&bond.b.selected==true",
                False, "Adds the bonds that join two selected atoms"),
}

ROWS = {
  'elements': ('all', 'non_h', 'metals', 'halogens'),
  'hydrogen': ('h_riding', 'h_free', 'h_methyl', 'h_lone'),
  'check': ('lone', 'peaks', 'isot', 'parts', 'minor', 'au'),
  'bonds': ('b_h', 'b_metal', 'b_of_sel', 'b_between'),
}

# 'Atoms where' row: label -> (kind, property, extra condition)
PROPERTIES = (
  ("Ueq", 'atoms', "atom.uiso", "&&atom.type!='Q'"),
  ("Occupancy", 'atoms', "atom.occu", "&&atom.type!='Q'"),
  ("Q-peak height", 'atoms', "atom.peak", "&&atom.type=='Q'"),
  ("Number of bonds", 'atoms', "atom.bc", "&&atom.type!='Q'"),
  ("PART", 'atoms', "atom.part", "&&atom.type!='Q'"),
  ("AFIX", 'atoms', "atom.afix", "&&atom.type!='Q'"),
  ("Atomic number", 'atoms', "atom.bai.z", "&&atom.type!='Q'"),
  ("Bond length", 'bonds', "bond.length", ""),
)
OPERATORS = (">", ">=", "<", "<=", "==", "!=")

_ADD_VAR = 'gui_selection_add'


def _adding():
  return OV.GetVar(_ADD_VAR, 'false') in ('true', 'True', True)


def set_add(value='false'):
  OV.SetVar(_ADD_VAR, 'true' if str(value).lower() in ('true', '1', 'yes') else 'false')


def _selected():
  return olex.f('sel()').split()


def _run(kind, condition, replaces=True, hint_hidden=''):
  """Run sel <kind> where "<condition>", echo it, report what came of it."""
  if replaces and not _adding():
    olex.m('sel -u')
  before = len(_selected())
  if kind == 'cmd':
    cmds = condition.split('>>')
  else:
    cmds = ['sel %s where %s' % (kind, condition)]
  for cmd in cmds:  # olex.m runs one command: no '>>' chains
    cmd = cmd.strip()
    print(cmd)
    olex.m(cmd)
  after = _selected()
  added = len(after) - before
  if kind == 'bonds':
    added //= 2  # sel() lists a bond as its two atoms
  if added <= 0:
    msg = "Nothing new selected."
    if hint_hidden:
      msg += " " + hint_hidden
    print(msg)
  else:
    what = {'bonds': 'bond(s)', 'atoms': 'atom(s)'}.get(kind, 'object(s)')
    print("%d %s selected." % (added, what))


def _hidden_hint(condition):
  if "=='H'" in condition or 'afix' in condition or 'bai.z==1' in condition:
    return "(Hidden atoms are not searched: show the H atoms if they are off.)"
  if "=='Q'" in condition or 'peak' in condition:
    return "(Hidden atoms are not searched: show the Q-peaks if they are off.)"
  return ""


def pick(name):
  p = PICKS.get(name)
  if p is None:
    print("Selection: no quick pick '%s'" % name)
    return
  label, kind, condition, replaces, _hint = p
  _run(kind, condition, replaces, '' if kind == 'cmd' else _hidden_hint(condition))


def same_element():
  """Every atom of the element of the one selected atom."""
  sel = _selected()
  if len(sel) != 1:
    print("Same element: select one atom first.")
    return
  _run('atoms', 'atom.type == sel.a.type', replaces=False)


def fragment():
  """The whole fragment(s) of the selected atoms."""
  if not _selected():
    print("Fragment: select an atom of the fragment first.")
    return
  print('sel frag sel')
  olex.m('sel frag sel')


def by_value():
  """The 'Atoms where' row: SELECT_PROPERTY, SELECT_OPERATOR, SELECT_VALUE."""
  label = olx.html.GetValue('SELECT_PROPERTY')
  op = olx.html.GetValue('SELECT_OPERATOR')
  value = olx.html.GetValue('SELECT_VALUE').strip()
  prop = [p for p in PROPERTIES if p[0] == label]
  if not prop:
    print("Selection: choose a property.")
    return
  if op not in OPERATORS:
    print("Selection: choose a comparison.")
    return
  try:
    float(value)
  except ValueError:
    print("Selection: '%s' is not a number." % value)
    return
  _, kind, name, extra = prop[0]
  condition = "%s%s%s%s" % (name, op, value, extra)
  _run(kind, condition, True, _hidden_hint(condition))


_SINGLE_EQ = re.compile(r'(?<![=!<>])=(?!=)')


def normalise(condition, kind='atoms'):
  """(condition ready for the command, notes for the console, error or '')."""
  c = condition.strip()
  notes = []
  if c.lower().startswith('sel '):
    return c, notes, "Type only the condition, without 'sel atoms where'."
  if not c:
    return c, notes, "Type a condition, e.g. atom.type=='C'&&atom.bc>=4"
  if '"' in c:
    c = c.replace('"', "'")
  if _SINGLE_EQ.search(c):
    c = _SINGLE_EQ.sub('==', c)
    notes.append("'=' read as '=='.")
  if re.search(r'!\s*\(', c) or re.search(r'(^|[&|(])\s*!\s*[A-Za-z]', c):
    return c, notes, "'!' (not) does not work in Olex2: use '!=' instead."
  low = c.lower()
  if kind == 'atoms' and 'bond' in low:
    return c, notes, "An atom condition may not contain the word 'bond'."
  if kind == 'bonds' and 'atom' in low:
    return c, notes, ("A bond condition may not contain the word 'atom': "
                      "write bond.a.type, bond.b.part ...")
  c = c.replace('xatom.', 'atom.').replace('xbond.', 'bond.')
  return '"%s"' % c, notes, ''


def where(kind='atoms'):
  """Run the condition typed in SELECT_CONDITION for atoms or bonds."""
  kind = 'bonds' if str(kind).lower().startswith('b') else 'atoms'
  raw = olx.html.GetValue('SELECT_CONDITION')
  OV.SetVar('gui_selection_condition', raw)
  full = re.match(r'\s*sel\s+(atoms|bonds)\s+where\s+(.*)$', raw, re.I | re.S)
  if full:  # a whole command pasted: take its kind and condition
    kind, raw = full.group(1).lower(), full.group(2)
  condition, notes, error = normalise(raw, kind)
  for n in notes:
    print(n)
  if error:
    print("Selection: " + error)
    return
  _run(kind, condition, True, _hidden_hint(condition))


def _esc(t):
  return str(t).replace("&", "&amp;").replace("'", "&apos;")


def row(group):
  """Buttons of one quick-pick row, as html (wee buttons)."""
  from gui.tools import wee_button
  names = ROWS.get(group, ())
  out = []
  for n in names:
    label, _kind, _cond, _rep, hint = PICKS[n]
    out.append(wee_button(label, "spy.gui.selection.pick(%s)" % n, hint=hint,
                          name="SEL_PICK_%s" % n.upper()))
  return "&nbsp;".join(out)


def selection_buttons():
  from gui.tools import wee_button
  items = (
    ("Invert", "sel -i", "Select what is not selected, unselect what is"),
    ("Deselect", "sel -u", "Unselect everything (Esc)"),
    ("Previous", "selback", "Bring back the previous selection"),
    ("Same element", "spy.gui.selection.same_element()",
     "With one atom selected: all atoms of its element"),
    ("Fragment", "spy.gui.selection.fragment()", "The whole fragment(s) of the selected atoms"),
    ("Delete", "kill sel", "Delete the selected atoms (Ctrl+Z undoes it)"),
  )
  return "&nbsp;".join(wee_button(t, c, hint=h, name="SEL_DO_%d" % i)
                       for i, (t, c, h) in enumerate(items))


def property_items():
  return ";".join(p[0] for p in PROPERTIES)


def operator_items():
  return ";".join(OPERATORS)


# defaults for the html (GetVar fails on a variable that was never set)
if not OV.IsVar(_ADD_VAR):
  OV.SetVar(_ADD_VAR, 'false')
if not OV.IsVar('gui_selection_condition'):
  OV.SetVar('gui_selection_condition', "atom.type=='C'&&atom.bc>=4")

OV.registerFunction(pick, False, 'gui.selection')
OV.registerFunction(by_value, False, 'gui.selection')
OV.registerFunction(where, False, 'gui.selection')
OV.registerFunction(set_add, False, 'gui.selection')
OV.registerFunction(row, False, 'gui.selection')
OV.registerFunction(selection_buttons, False, 'gui.selection')
OV.registerFunction(same_element, False, 'gui.selection')
OV.registerFunction(fragment, False, 'gui.selection')
OV.registerFunction(property_items, False, 'gui.selection')
OV.registerFunction(operator_items, False, 'gui.selection')
