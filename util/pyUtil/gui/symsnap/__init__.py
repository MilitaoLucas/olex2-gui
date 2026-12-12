"""
gui/symsnap/__init__.py

Symmetry Snap: make selected atoms that are *nearly* symmetry-equivalent
exactly so, so that growing does not give slightly diverging copies.

  - Atoms of one element whose symmetry images lie within tol of each other
    are merged into the first of them (a.u. order): mean position, summed
    occupancy, the others deleted. Example: two half H atoms of a water on a
    2-fold axis, each nearly the image of the other, become one full H.
  - Every resulting atom close to a special position (its own image within
    tol) is moved onto it; the occupancy is kept.

The changed atoms are taken out of AFIX groups (afix 0), as a group built for
the old atoms no longer fits.

Pure-Python logic is in _core.py, testable without Olex2.

Public API (registered with Olex2 as spy.gui.symsnap.*)
-------------------------------------------------------
    snap(tol=0.5, dry=false)   on the selected atoms; dry: only report
    water(esd, angle, dry)     water H atoms that respect the O site symmetry
                               (selected O, else waters on special positions)
"""

from __future__ import annotations
import math
from ._core import DEFAULT_TOLERANCE, merge_plan

_TAG = "[symsnap]"


def _floats(text) -> tuple:
  return tuple(float(v) for v in str(text).replace(',', ' ').split())


def _selected_au_atoms(olex, olx) -> list:
  """Selected atoms as a.u. records, in a.u. order; a grown copy counts as its a.u. atom."""
  chosen = {name.split('_')[0] for name in olex.f('sel()').split()}
  atoms = []
  for i in range(int(olx.xf.au.GetAtomCount())):
    if olx.xf.au.IsAtomDeleted(i).lower() == 'true':
      continue
    label = olx.xf.au.GetAtomName(i)
    if label not in chosen:
      continue
    atoms.append({'id': i, 'label': label, 'element': olx.xf.au.GetAtomType(i),
                  'xyz': _floats(olx.xf.au.GetAtomCrd(i)),
                  'occu': float(olx.xf.au.GetAtomOccu(i)),
                  'afix': int(str(olx.xf.au.GetAtomAfix(i)) or 0)})
  return atoms


def _describe(step) -> str:
  what = f"{step['keep']}"
  if step['remove']:
    what += " + " + " + ".join(step['remove']) + f" -> {step['keep']}"
  site = "general position" if step['site'] == 1 else f"special position (site order {step['site']})"
  xyz = " ".join("%.6f" % v for v in step['xyz'])
  text = (f"{what}: {xyz}, occupancy {step['occu']:.4f}, {site}; "
          f"moved {step['moved']:.3f} A, members within {step['spread']:.3f} A")
  if step['overfull']:
    text += f"  WARNING: occupancy is above a full site ({1.0 / step['site']:.4f})"
  return text


def snap(tol=DEFAULT_TOLERANCE, dry=False) -> None:
  """
    Make the selected near-symmetry-equivalent atoms exactly equivalent.
    tol: A between an atom and a symmetry image that counts as the same.
    dry: true only prints what would be done.
    """
  try:
    import olex
    import olx
    import olex_core
    tol = float(tol)
    dry = str(dry).strip().lower() in ('true', '1', 'yes')
    atoms = _selected_au_atoms(olex, olx)
    if not atoms:
      print(f"{_TAG} Select the atoms to snap first (e.g. the two H atoms of a water)")
      return

    cell = _floats(olx.xf.au.GetCell())
    ops = [(tuple(tuple(row[:3]) for row in m), tuple(row[3] for row in m))
           for m in olex_core.SGInfo()['MatricesAll']]
    plan = merge_plan(cell, ops,
                      [(a['label'], a['element'], a['xyz'], a['occu']) for a in atoms], tol)
    if not plan:
      print(f"{_TAG} Nothing to do: no two selected atoms are within {tol} A of a symmetry "
            f"image of each other, and none is that close to a special position")
      return

    print(f"{_TAG} {'Would change' if dry else 'Changing'} (tolerance {tol} A):")
    for step in plan:
      print("  " + _describe(step))
    if dry:
      return

    by_label = {a['label']: a for a in atoms}
    in_afix = []
    for step in plan:
      kept = by_label[step['keep']]
      olx.xf.au.SetAtomCrd(kept['id'], *step['xyz'])
      olx.xf.au.SetAtomOccu(kept['id'], step['occu'])
      if any(by_label[label]['afix'] for label in [step['keep']] + step['remove']):
        in_afix.append(step['keep'])
    olx.xf.EndUpdate()

    removed = [label for step in plan for label in step['remove']]
    if removed:
      olex.m('kill ' + ' '.join(removed))
    if in_afix:
      olex.m('afix 0 ' + ' '.join(in_afix))
      print(f"{_TAG} Taken out of their AFIX group: {' '.join(in_afix)}")
    olx.Refresh()
    print(f"{_TAG} Done. Refine to settle; restraints (DFIX/DANG) as needed.")
  except Exception as e:
    print(f"{_TAG} snap failed: {e}")


_NOT_WATER_NEIGHBOURS = {'C', 'N', 'O', 'S', 'P', 'B', 'SI', 'SE', 'CL', 'F'}


def _all_au_atoms(olx) -> list:
  atoms = []
  for i in range(int(olx.xf.au.GetAtomCount())):
    if olx.xf.au.IsAtomDeleted(i).lower() == 'true' or olx.xf.au.IsPeak(i).lower() == 'true':
      continue
    atoms.append({'id': i, 'label': olx.xf.au.GetAtomName(i), 'element': olx.xf.au.GetAtomType(i),
                  'xyz': _floats(olx.xf.au.GetAtomCrd(i))})
  return atoms


def water(*args) -> None:
  """
    Place water H atoms with the site symmetry of the O taken into account.
    Works on the selected O atoms; with none selected, on every water O
    (no C/N/O/S/... within 1.7 A) that sits on a special position.
    Present H atoms of those waters are replaced.
    Arguments in any order, recognised by what they are:
      number < 10   DFIX e.s.d. (default 0.02; DANG e.s.d. twice that)
      number >= 10  H-O-H angle in degrees: placement aims for it, and with
                    two H atoms it is set with 'restrain angle' (olex2.refine)
                    instead of DANG
      true / dry    only print what would be done
    e.g. spy.gui.symsnap.water(0.001, 109)  or  spy.gui.symsnap.water(0.005, true)
    """
  try:
    import olex
    import olx
    import olex_core
    from ._water import place_water_h, environment
    esd, angle, dry = 0.02, None, False
    for arg in args:
      text = str(arg).strip().lower()
      if text in ('true', 'yes', 'dry'):
        dry = True
      elif text in ('false', 'no', ''):
        pass
      elif float(text) >= 10:
        angle = float(text)
      else:
        esd = float(text)
    cell = _floats(olx.xf.au.GetCell())
    ops = [(tuple(tuple(row[:3]) for row in m), tuple(row[3] for row in m))
           for m in olex_core.SGInfo()['MatricesAll']]
    atoms = _all_au_atoms(olx)
    triples = [(a['label'], a['element'], a['xyz']) for a in atoms]

    chosen = {name.split('_')[0] for name in olex.f('sel()').split()}
    targets = []
    for a in atoms:
      if a['element'].upper() != 'O':
        continue
      env = environment(cell, ops, a['xyz'], triples, 1.7)
      if chosen:
        if a['label'] not in chosen:
          continue
      else:
        if any(e[1] in _NOT_WATER_NEIGHBOURS for e in env):
          continue
      own_h = sorted({e[0] for e in env if e[1] == 'H' and sum(c * c for c in e[2]) < 1.2 ** 2})
      targets.append((a, own_h))
    if not targets:
      print(f"{_TAG} No water O found: select the O atoms to treat")
      return

    done = []
    for a, own_h in targets:
      res = place_water_h(cell, ops, a['xyz'], triples, own_h, angle or 104.5)
      if not chosen and res and res['site'] == 1:
        continue   # general position: HADD does this already
      if not res:
        print(f"{_TAG} {a['label']}: no free direction for H atoms, left alone")
        continue
      base = a['label'][1:] if a['label'][:1].upper() == 'O' else a['label']
      names = [f"H{base}" + ('' if len(res['h']) == 1 else 'ab'[i]) for i in range(len(res['h']))]
      site = "general position" if res['site'] == 1 else f"site symmetry order {res['site']}"
      print(f"{_TAG} {a['label']} ({site}): {len(res['h'])} unique H, {res['positions']} positions "
            f"around O, H-O-H {res['angle']:.1f}"
            + (f"; replaces {' '.join(own_h)}" if own_h else ""))
      for name, h in zip(names, res['h']):
        acc = f"H bond to {h['acceptor']}" if h['acceptor'] else "no H bond"
        print(f"    {name}: {' '.join('%.5f' % v for v in h['xyz'])}  occupancy {h['occu']:.4f}"
              f" (chemical {h['chem_occu']:.3f}), {acc}")
      done.append((a, own_h, names, res))
    if dry or not done:
      return

    for a, own_h, names, res in done:
      if own_h:
        olex.m('kill ' + ' '.join(own_h))
      u = 1.5 * float(olx.xf.au.GetAtomUiso(a['id']))
      for name, h in zip(names, res['h']):
        i = olx.xf.au.NewAtom(name, *h['xyz'])
        if str(i) == '-1':
          print(f"{_TAG} Could not create {name}")
          continue
        olx.xf.au.SetAtomU(i, "%.4f" % u)
        olx.xf.au.SetAtomOccu(i, "%.4f" % h['occu'])
        if res['site'] > 1:
          olx.xf.au.SetAtomPart(i, -1)
    olx.xf.EndUpdate()
    for a, own_h, names, res in done:
      olex.m(f"dfix 0.84 {esd:g} {a['label']} " + ' '.join(names))
      hh = 2 * 0.84 * math.sin(math.radians((angle or 104.5) / 2))
      if len(names) == 2 and angle:
        olex.m("sel -u")
        olex.m(f"sel {names[0]} {a['label']} {names[1]}")
        olex.m(f"restrain angle {angle:g}")
        olex.m("sel -u")
      elif len(names) == 2:
        olex.m(f"dang {hh:.2f} {2 * esd:g} {names[0]} {names[1]}")
      elif res['site'] > 1:
        print(f"{_TAG} {a['label']}: the second H is a symmetry copy of {names[0]}; grow, select "
              f"{names[0]}, {a['label']} and the copy, then 'restrain angle {angle or 104.5:g}' "
              f"(olex2.refine) or 'dang {hh:.2f} {2 * esd:g}'")
    olx.Refresh()
    print(f"{_TAG} Done. Uiso set to 1.5 Ueq(O); refine to settle.")
  except Exception as e:
    print(f"{_TAG} water failed: {e}")
    import sys
    if hasattr(sys, '_wing_debugger'):
      raise


# ===========================================================================
# Olex2 registration
# ===========================================================================

try:
  from olexFunctions import OV
  OV.registerFunction(snap, False, 'gui.symsnap')
  OV.registerFunction(water, False, 'gui.symsnap')
except ImportError:
  pass
