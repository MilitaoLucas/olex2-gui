"""SAME on every copy of a molecule: click one atom, one call (spy.gui.same_matching).

What people want when a structure holds several copies of one molecule (Z' > 1, or disorder parts) is one thing:
restrain all copies to the same geometry. Olex2's 'SAME -all' matches only exactly what is selected, keeps any
SAME already there (the copies are then restrained twice), and finds nothing once H atoms are on: HADD gives the
copies different H (it goes by each copy's geometry) and its matching counts them. Here:

  1. one atom selected: its whole molecule; several: those atoms. H atoms (and Q peaks) never take part.
  2. the copies are found by connectivity over the non-H atoms (direct bonds in the asymmetric unit, elements
     compared; the labels may differ, disorder parts included).
  3. SAME instructions that are only about these copies (pairwise ones made before) are replaced; when the model
     has SAME for other atoms too, everything is kept and the console says so.
  4. 'SAME n <reference> <copy 2> ...' with the atoms in matching order: Olex2 writes it as SHELXL's SAME list
     before the reference. One line in the console says what was done.

  5. restraints that are about atoms of one copy only (FLAT on an amide, DFIX, SADI, ISOR, ...) are copied to
     every other copy that does not have them yet: put one on any copy, click the button again. That is what
     RESI is used for, without residues.

No residues (RESI) are needed: SAME with atom lists works on any labels, in olex2.refine and in SHELXL (which
ignores H atoms in SAME). Checked on g1a100K (six copies in PART 1/2, 2026-12-15): SHELXL's restraint list pairs
the same distances across all six copies.
"""
import os
import re

import olex
import olx
from olexFunctions import OV

_LIGHT = ('H', 'D', 'Q')


def _selected_labels():
  """The selected atom labels, in order, without repeats (sel() lists bonds as pairs of labels as well)."""
  seen, out = set(), []
  for t in (olex.f('sel()') or '').split():
    if t not in seen:
      seen.add(t)
      out.append(t)
  return out


def _graph():
  """(order, element, adjacency) over the non-H atoms of the asymmetric unit, keyed by the label Olex2 takes on
  the command line (with _n in a numbered residue). Bonds to symmetry copies are left out: they join copies.
  The neighbour numbers are the atoms' tag (their place among the atoms not deleted), not aunit_id: the two
  differ as soon as an atom was deleted (2026-12-15: every bond after the gap pointed to the wrong atom)."""
  import olex_core
  rm = olex_core.GetRefinementModel(True)
  by_id, order, element = {}, [], {}
  for r in rm['aunit']['residues']:
    num = r.get('number')
    for a in r['atoms']:
      if a['type'] in _LIGHT:
        continue
      name = a['label'] if num is None else "%s_%s" % (a['label'], num)
      by_id[a['tag']] = (name, a)
      order.append(name)
      element[name] = a['type']
  adj = {n: set() for n in order}
  for name, a in by_id.values():
    for nb in a['neighbours']:
      if isinstance(nb, int) and nb in by_id:
        other = by_id[nb][0]
        adj[name].add(other)
        adj[other].add(name)
  return order, element, adj


def _component(start, adj):
  seen, todo = {start}, [start]
  while todo:
    for n in adj[todo.pop()]:
      if n not in seen:
        seen.add(n)
        todo.append(n)
  return seen


def match_copies(pattern, order, element, adj):
  """For the atoms `pattern` (connected), one mapping {pattern atom: atom} into every other molecule that holds
  the same bonded arrangement, by element; a whole molecule is matched only to a molecule of the same size.
  Pure Python, for tests: order = all atom names, element = {name: element}, adj = {name: set(names)}."""
  pattern = [p for p in order if p in set(pattern)]
  pset = set(pattern)
  whole = _component(pattern[0], adj) == pset
  # search order: breadth first from the first atom, so every atom after the first has a mapped neighbour
  first = pattern[0]
  bfs, seen = [first], {first}
  for p in bfs:
    for n in sorted(adj[p] & pset, key=order.index):
      if n not in seen:
        seen.add(n)
        bfs.append(n)
  if len(bfs) != len(pattern):
    return None   # not connected
  p_adj = {p: adj[p] & pset for p in pattern}
  done = set(pset)
  for other in _component(first, adj):
    done.add(other)
  results = []
  for start in order:
    if start in done:
      continue
    comp = _component(start, adj)
    done |= comp
    if len(comp) < len(pattern) or (whole and (len(comp) != len(pattern) or
                                               sum(len(adj[c]) for c in comp) != sum(len(p_adj[p]) for p in pattern))):
      continue
    rank = {c: i for i, c in enumerate(n for n in order if n in comp)}
    m = _embed(bfs, p_adj, element, adj, comp, whole, rank, {p: i for i, p in enumerate(pattern)})
    if m:
      results.append(m)
  return results


def _embed(bfs, p_adj, element, adj, comp, whole, rank, p_rank):
  """One mapping of the pattern atoms (in bfs order) onto atoms of comp. Where atoms are equivalent by
  connectivity (two OMe groups on one C), the atom at the same place in the file order is tried first, as the
  copies are usually listed alike."""
  mapping, used = {}, set()

  def step(i):
    if i == len(bfs):
      return True
    p = bfs[i]
    done_nb = [q for q in p_adj[p] if q in mapping]
    cands = adj[mapping[done_nb[0]]] & comp if done_nb else comp
    for c in sorted(cands, key=lambda c: (abs(rank[c] - p_rank[p]), rank[c])):
      if c in used or element[c] != element[p]:
        continue
      if whole and len(adj[c] & comp) != len(p_adj[p]):
        continue
      if any(mapping[q] not in adj[c] for q in done_nb):
        continue
      mapping[p] = c
      used.add(c)
      if step(i + 1):
        return True
      del mapping[p]
      used.discard(c)
    return False

  return dict(mapping) if step(0) else None


def _old_same_atoms(path):
  """The atom names in the SAME lines of the saved .ins/.res, and those lines. A '>' range counts by its end
  points and everything listed in the file between them."""
  try:
    with open(path, 'r', errors='replace') as f:
      text = f.read().splitlines()
  except OSError as e:
    print("SAME: cannot read %s (%s)" % (os.path.basename(path), e))
    return None, []
  atoms = [l.split()[0] for l in text if l[:1].isalpha() and len(l.split()) >= 6 and l.split()[1].isdigit()]
  index = {a.upper(): i for i, a in enumerate(atoms)}
  names, lines = set(), []
  for l in text:
    w = l.split()
    if not w or not w[0].upper().startswith('SAME'):
      continue
    lines.append(l.strip())
    words = [x for x in w[1:] if not re.match(r'^[-+.\d]+$', x)]
    for i, x in enumerate(words):
      if x in ('>', '<'):
        continue
      names.add(x.upper())
      if i + 2 < len(words) and words[i + 1] in ('>', '<'):
        a, b = index.get(x.upper()), index.get(words[i + 2].upper())
        if a is not None and b is not None:
          for j in range(min(a, b), max(a, b) + 1):
            names.add(atoms[j].upper())
  return names, lines


def same_matching():
  if olx.IsFileType('ires') != 'true':
    print("SAME on matching copies: works on a .ins/.res (load or export one first)")
    return
  sel = _selected_labels()
  if not sel:
    print("SAME on matching copies: select one atom of one copy of the molecule first")
    return
  order, element, adj = _graph()
  heavy = [l for l in sel if l in element]
  if not heavy:
    print("SAME on matching copies: select a non-H atom")
    return
  if len(heavy) == 1:
    heavy = [n for n in order if n in _component(heavy[0], adj)]
  if len(heavy) < 3:
    print("SAME on matching copies: %d non-H atoms selected; a molecule needs at least 3" % len(heavy))
    return
  copies = match_copies(heavy, order, element, adj)
  if copies is None:
    print("SAME on matching copies: the selected atoms are not bonded to each other; select one atom")
    return
  if not copies:
    print("SAME on matching copies: no other copy of %s ... (%d atoms) in the structure; nothing changed"
          % (heavy[0], len(heavy)))
    return
  ref = [n for n in order if n in set(heavy)]
  groups = [ref] + [[m[p] for p in ref] for m in copies]
  # the SAME instructions are only readable from the file: save the model as it is (what every refinement does),
  # else a second call before refining would not see the first one's and double them
  olex.m('file')
  involved = set(n.upper() for g in groups for n in g)
  old, old_lines = _old_same_atoms(OV.FileFull())
  if old is not None:
    known = set(n.upper() for n in order)
    old = set(n for n in old if n in known)
  note = ""
  if old_lines:
    if old is not None and old <= involved:
      olex.m('sel -u')   # with atoms selected, DelIns only takes what is about them
      olex.m('DelIns SAME')
      note = "; %d earlier SAME on these copies replaced" % len(old_lines)
    else:
      note = ("; the %d SAME already in the model are kept (some are about other atoms): check for doubles "
              "with Edit" % len(old_lines))
  olex.m('sel -u')
  olex.m('SAME %d %s' % (len(groups), " ".join(" ".join(g) for g in groups)))
  added, skipped = _copy_restraints(groups, OV.FileFull())
  if added:
    olex.m('sel -u')
    for line in added:
      olex.m('AddIns %s' % line)
    counts = {}
    for line in added:
      counts[line.split()[0]] = counts.get(line.split()[0], 0) + 1
    note += "; copied to the other copies: %s" % ", ".join(
      "%s x%d" % (k, counts[k]) for k in sorted(counts))
  if skipped:
    note += "; %d not copied (the H atoms differ between copies)" % skipped
  print("SAME on matching copies: %d copies of %d atoms, reference %s, the others %s%s" % (
    len(groups), len(ref), ref[0], " ".join(g[0] for g in groups[1:]), note))


# restraints (and the two atom constraints) that are about atoms of one copy only and mean the same on any copy
_COPYABLE = ('DFIX', 'DANG', 'SADI', 'FLAT', 'CHIV', 'DELU', 'SIMU', 'RIGU', 'ISOR', 'EADP', 'EXYZ')


def _ins_lines(path):
  """The instruction lines of the saved file, continuation lines (' =' at the end) joined, and the atom names
  in file order (for '>' ranges)."""
  try:
    with open(path, 'r', errors='replace') as f:
      raw = f.read().splitlines()
  except OSError as e:
    print("SAME: cannot read %s (%s)" % (os.path.basename(path), e))
    return [], []
  lines, cur = [], ""
  for l in raw:
    cur = (cur + " " + l.strip()) if cur else l.strip()
    if cur.endswith('='):
      cur = cur[:-1].rstrip()
      continue
    lines.append(cur)
    cur = ""
  if cur:
    lines.append(cur)
  atoms = [l.split()[0] for l in lines if l[:1].isalpha() and len(l.split()) >= 6 and l.split()[1].isdigit()]
  return lines, atoms


def parse_restraint(line, atoms):
  """(command, numbers, atom names in the order given) of a copyable restraint line, '>' ranges spelled out;
  None for anything else (other instructions, residue forms such as FLAT_MOL, symmetry or residue references)."""
  w = line.split()
  if not w or w[0].upper() not in _COPYABLE:
    return None
  nums, names = [], []
  index = {a.upper(): i for i, a in enumerate(atoms)}
  for x in w[1:]:
    if re.match(r'^[-+]?(\d+\.?\d*|\.\d+)$', x):
      if names:
        return None   # a number after the atoms: not a form handled here
      nums.append(x)
    elif x in ('>', '<'):
      names.append(x)
    elif '$' in x or '_' in x or x.startswith('$'):
      return None
    else:
      names.append(x)
  out = []
  for i, x in enumerate(names):
    if x in ('>', '<'):
      continue
    if i >= 2 and names[i - 1] in ('>', '<'):
      a, b = index.get(names[i - 2].upper()), index.get(x.upper())
      if a is None or b is None:
        return None
      step = 1 if b >= a else -1
      out.extend(atoms[j] for j in range(a + step, b + step, step))
    else:
      out.append(x)
  if not out:
    return None   # DELU/SIMU/RIGU without atoms: about every atom already
  return w[0].upper(), tuple(nums), out


def _hydrogens():
  """{H name: parent name} and {parent name: [its H in file order]}, upper case, direct bonds only."""
  import olex_core
  rm = olex_core.GetRefinementModel(True)
  label = {}
  for r in rm['aunit']['residues']:
    num = r.get('number')
    for a in r['atoms']:
      label[a['tag']] = (a['label'] if num is None else "%s_%s" % (a['label'], num)).upper()
  parent, children = {}, {}
  for r in rm['aunit']['residues']:
    for a in r['atoms']:
      if a['type'] not in ('H', 'D'):
        continue
      nbs = [n for n in a['neighbours'] if isinstance(n, int) and n in label]
      if len(nbs) == 1:
        h = label[a['tag']]
        parent[h] = label[nbs[0]]
        children.setdefault(label[nbs[0]], []).append(h)
  return parent, children


def map_restraints(restraints, groups, h_parent, h_children):
  """The restraints (command, numbers, atoms) that lie inside one copy, put on every other copy where they are not
  there yet. groups = the matched atom lists (same order in each). H atoms go with their parent: the n-th H of an
  atom maps to the n-th H of its partner, if both carry the same number of H. Returns (new lines, skipped)."""
  pos = {}
  for k, g in enumerate(groups):
    for i, n in enumerate(g):
      pos[n.upper()] = (k, i)
  key = restraint_key
  have = set(key(*r) for r in restraints)
  new, skipped = [], 0
  for cmd, nums, names in restraints:
    where = set()
    for n in names:
      u = n.upper()
      p = pos.get(u) or pos.get(h_parent.get(u, ''))
      if p is None:
        where = None
        break
      where.add(p[0])
    if not where or len(where) != 1:
      continue
    k = where.pop()
    for j, g in enumerate(groups):
      if j == k:
        continue
      mapped = []
      for n in names:
        u = n.upper()
        if u in pos:
          mapped.append(g[pos[u][1]])
          continue
        par = h_parent[u]
        other = g[pos[par][1]].upper()
        mine, theirs = h_children.get(par, []), h_children.get(other, [])
        if len(mine) != len(theirs):
          mapped = None
          break
        mapped.append(theirs[mine.index(u)])
      if mapped is None:
        skipped += 1
        continue
      kk = key(cmd, nums, mapped)
      if kk in have:
        continue
      have.add(kk)
      new.append(" ".join([cmd] + list(nums) + mapped))
  return new, skipped


def _copy_restraints(groups, path):
  lines, atoms = _ins_lines(path)
  restraints = [r for r in (parse_restraint(l, atoms) for l in lines) if r]
  if not restraints:
    return [], 0
  h_parent, h_children = _hydrogens()
  return map_restraints(restraints, groups, h_parent, h_children)


# SHELXL's default values, which Olex2 leaves out when it writes the file (DFIX 1.33 0.02 is saved as DFIX 1.33);
# None: the first value has no default (the target distance)
_DEFAULTS = {'DFIX': (None, 0.02), 'DANG': (None, 0.04), 'SADI': (0.02,), 'FLAT': (0.1,), 'CHIV': (0.0, 0.1),
             'DELU': (0.01, 0.01), 'SIMU': (0.04, 0.08, 2.0), 'RIGU': (0.004, 0.004), 'ISOR': (0.1, 0.2),
             'EADP': (), 'EXYZ': ()}


def restraint_key(cmd, nums, names):
  """What makes two restraints the same: command, values (0.01 = 0.010, defaults filled in) and the atom set."""
  cmd = cmd.upper()
  vals = [float(x) for x in nums]
  defaults = _DEFAULTS.get(cmd, ())
  vals += [d for d in defaults[len(vals):] if d is not None]
  return (cmd, tuple(vals), frozenset(n.upper() for n in names))


_NUMBER = re.compile(r'^[-+]?(\d+\.?\d*|\.\d+)$')


def plan_allmatch(cmd, nums, atoms, copies, existing):
  """The restraint lines for `allmatch`: the atoms as given, then the matching atoms of every copy (copies =
  match_copies mappings), leaving out any that is already in the model (existing = parsed restraints).
  Returns (lines, how many were there already)."""
  have = set(restraint_key(*r) for r in existing)
  groups = [list(atoms)] + [[m[a] for a in atoms] for m in copies]
  lines, there = [], 0
  for g in groups:
    k = restraint_key(cmd, nums, g)
    if k in have:
      there += 1
      continue
    have.add(k)
    lines.append(" ".join([cmd.upper()] + list(nums) + g))
  return lines, there


def allmatch(*args):
  """Macro 'allmatch flat 0.01' (also 'match_all'): put a restraint on the selected atoms (or the atoms named after
  the values) and on the matching atoms of every other copy of that molecule, shown or not. H atoms are left out
  of it altogether. 'allmatch dfix 1.33 0.02 C3 N5' works without a selection."""
  # macro arguments come as bytes
  words = [a.decode('utf-8', 'replace') if isinstance(a, bytes) else str(a) for a in args]
  words = [w.strip() for w in words if w and w.strip()]
  if not words:
    print("allmatch: give a restraint, e.g. 'allmatch flat 0.01' with atoms selected, or 'allmatch dfix 1.33 C3 N5'"
          " (any of %s)" % " ".join(_COPYABLE))
    return
  cmd = words[0].upper()
  if cmd not in _COPYABLE:
    print("allmatch: %s is not one of %s" % (words[0], " ".join(_COPYABLE)))
    return
  if olx.IsFileType('ires') != 'true':
    print("allmatch: works on a .ins/.res (load or export one first)")
    return
  order, element, adj = _graph()
  heavy = {n.upper(): n for n in order}
  nums, named = [], []
  for w in words[1:]:
    if _NUMBER.match(w) and not named:
      nums.append(w)
    else:
      named.append(w)
  given = named or _selected_labels()
  unknown = [a for a in given if a.upper() not in heavy and not a[:1].upper() in ('H', 'D', 'Q')]
  if unknown:
    print("allmatch: %s: not an atom of the model" % " ".join(unknown))
    return
  atoms = [heavy[a.upper()] for a in given if a.upper() in heavy]
  light = len(given) - len(atoms)
  if not atoms:
    print("allmatch: select the atoms first (H atoms are left out)")
    return
  mol = _component(atoms[0], adj)
  if any(a not in mol for a in atoms):
    print("allmatch: the atoms must all be in one molecule")
    return
  copies = match_copies([n for n in order if n in mol], order, element, adj) or []
  olex.m('file')   # the restraints already there are read from the saved file
  lines, file_atoms = _ins_lines(OV.FileFull())
  existing = [r for r in (parse_restraint(l, file_atoms) for l in lines) if r]
  new, there = plan_allmatch(cmd, nums, atoms, copies, existing)
  olex.m('sel -u')
  for line in new:
    olex.m(line)
  note = ""
  if there:
    note += "; %d already there" % there
  if light:
    note += "; %d H atom(s) left out" % light
  if not copies:
    note += "; no other copy of this molecule found"
  print("allmatch: %s on %d of %d copies (%s ...)%s" % (
    " ".join([cmd] + nums), len(new), len(copies) + 1, " ".join(atoms), note))


OV.registerFunction(same_matching, False, 'gui')
OV.registerMacro(allmatch, '')   # 'spy.allmatch flat 0.01'; macro.xld 'allmatch' and 'match_all' call it
