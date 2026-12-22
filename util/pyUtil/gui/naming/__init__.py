"""
spy.gui.naming.iupac([apply]): atom labels that follow the IUPAC numbering of
the molecule (rules in iupac.py).

  spy.gui.naming.iupac()        preview: the new labels in the console
  spy.gui.naming.iupac(apply)   rename

Which molecules: with an atom selected, its molecule; otherwise the largest
molecule of the asymmetric unit and its copies (Z' > 1: the same elements and
the same number of bonds), the copies with a suffix B, C ... Other molecules
(solvent ...) are left as they are and listed. Atoms of numbered residues
(RESI) are not renamed.

Renaming goes in two steps through temporary labels (element + 99 + n), so a
new label that another atom still has (C1 <-> C3) never clashes. Labels the
rules cannot give within SHELX's 4 characters keep theirs; the console says
which. H atoms are then named by Olex2 itself (FixHL, 'Automatic Hydrogen
Naming' in Work > Naming, on by default).
"""

import sys

from olexFunctions import OV
import olex
import olx

from . import iupac as rules

_LIGHT = ('H', 'D', 'Q')
_last = {}


def _model():
  """(element, adj, hydrogens) over the atoms of the asymmetric unit that are
  not in a numbered residue; bonds to symmetry copies left out. Keys: labels
  as Olex2 has them."""
  import olex_core
  rm = olex_core.GetRefinementModel(True)
  by_tag, element, hyd_of, skipped = {}, {}, {}, 0
  for r in rm['aunit']['residues']:
    if r.get('number') is not None:
      skipped += len(r['atoms'])
      continue
    for a in r['atoms']:
      by_tag[a['tag']] = a
  adj = {}
  for a in by_tag.values():
    if a['type'] in _LIGHT:
      continue
    element[a['label']] = a['type']
    adj[a['label']] = set()
  for a in by_tag.values():
    nbs = [by_tag[n] for n in a['neighbours'] if isinstance(n, int) and n in by_tag]
    if a['type'] in ('H', 'D'):
      heavy = [n for n in nbs if n['type'] not in _LIGHT]
      if len(heavy) == 1:
        hyd_of.setdefault(heavy[0]['label'], []).append(a['label'])
    elif a['type'] not in _LIGHT:
      for n in nbs:
        if n['type'] not in _LIGHT:
          adj[a['label']].add(n['label'])
          adj[n['label']].add(a['label'])
  return element, adj, hyd_of, skipped


def _signature(mol, element, adj):
  return (tuple(sorted(element[a].upper() for a in mol)), sum(len(adj[a]) for a in mol))


def _selected():
  return [t for t in (olex.f('sel()') or '').split()]


def max_length():
  """user.naming.max_label_length (4 for SHELX files); 4 whenever the refinement program is SHELXL."""
  try:
    n = int(OV.GetParam('user.naming.max_label_length') or 4)
  except (TypeError, ValueError):
    n = 4
  prg = (OV.GetParam('snum.refinement.program') or '').lower()
  if n > 4 and 'shelx' in prg:
    print("IUPAC labels: %s takes 4 characters at most, so 4 it is (Max. length %d is for olex2.refine)" % (
      OV.GetParam('snum.refinement.program'), n))
    n = 4
  return max(4, n)


def plan():
  """{old label: new label}, report lines."""
  element, adj, hyd, skipped = _model()
  limit = max_length()
  mols = sorted(rules._components(set(element), adj), key=lambda m: (-len(m), sorted(m)[0]))
  report = []
  if skipped:
    report.append("%d atoms in numbered residues (RESI) are left as they are" % skipped)
  sel = [s for s in _selected() if s in element]
  if sel:
    chosen = [(m, '') for m in mols if sel[0] in m]
  else:
    main = _signature(mols[0], element, adj) if mols else None
    chosen, others, k = [], [], 0
    for m in mols:
      if _signature(m, element, adj) == main:
        chosen.append((m, '' if k == 0 else chr(ord('A') + k)))
        k += 1
      else:
        others.append(m)
    if others:
      report.append("left as they are (other molecules): %s" % "; ".join(
        " ".join(sorted(m)[:4]) + (" ..." if len(m) > 4 else "") for m in others))
  new = {}
  for mol, suffix in chosen:
    # H atoms: Olex2's own hydrogen naming (FixHL) after the renaming, as before a refinement
    try:
      r = rules.labels({a: element[a] for a in mol}, {a: adj[a] for a in mol}, None, suffix=suffix,
                       max_len=limit)
    except Exception as err:   # one molecule the rules cannot number: the others are still named
      report.append("molecule with %s ... could not be numbered (%s: %s): left as it is"
                    % (sorted(mol)[0], type(err).__name__, err))
      if hasattr(sys, '_wing_debugger'):
        raise
      continue
    bad = {a for a, _l, _w in r.problems}
    for a, lab, why in r.problems:
      report.append("%s keeps its label: %s would be %s" % (a, lab, why))
    for n in r.notes:
      report.append(n)
    if r.template:
      report.append("molecule%s: parent %s (%s numbering)" % (" " + suffix if suffix else "", r.template, "IUPAC"))
    for a, lab in r.labels.items():
      if a not in bad and a != lab:
        new[a] = lab
  # a new label must not be one that an atom keeping its label has
  keep = (set(element) | {h for hs in hyd.values() for h in hs}) - set(new)
  clash = [a for a, lab in new.items() if lab.upper() in {k.upper() for k in keep}]
  for a in clash:
    report.append("%s keeps its label: %s is used by an atom that is not renamed" % (a, new.pop(a)))
  return new, report


def _rename(pairs):
  """Two steps: old -> temporary -> new, so no new label clashes with an old one."""
  taken = {a.upper() for a in pairs} | {b.upper() for b in pairs.values()}
  temp, i = {}, 0
  for old in pairs:
    # the element stays: Cl12 -> Cl991, C12 -> C991 (Olex2 reads the element from the label)
    el = old[:2] if len(old) > 1 and old[1].isalpha() and old[1].islower() else old[:1]
    while True:
      i += 1
      t = '%s99%d' % (el, i)
      if t.upper() not in taken:
        break
    temp[old] = t
    taken.add(t.upper())
  for old, t in temp.items():
    olx.Name(old, t)
  for old, t in temp.items():
    olx.Name(t, pairs[old])


def iupac(*args):
  apply = any(str(a).lower() == 'apply' for a in args)
  new, report = plan()
  _last.clear()
  _last.update(new)
  element, _adj, hyd, _s = _model()
  heavy = {a: b for a, b in new.items() if a in element}
  print("IUPAC labels: %d atoms to rename%s" % (len(new), "" if apply else " (preview; spy.gui.naming.iupac(apply) renames)"))
  for line in report:
    print("  " + line)
  if not apply:
    for a, b in sorted(heavy.items(), key=lambda x: rules._locant_key(''.join(ch for ch in x[1] if ch.isdigit()) or '0')):
      print("  %-6s -> %s" % (a, b))
    return
  if not new:
    return
  _rename(new)
  if OV.GetParam('snum.auto_hydrogen_naming'):
    olx.FixHL()   # the H atoms after their atoms, as Olex2 names them before every refinement
  else:
    print("IUPAC labels: H atoms not renamed (Automatic Hydrogen Naming is off, Work > Naming)")
  print("IUPAC labels: renamed %d atoms (Ctrl+Z undoes it step by step)" % len(new))


OV.registerFunction(iupac, False, 'gui.naming')
