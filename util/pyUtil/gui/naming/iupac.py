"""
Atom labels that follow the IUPAC numbering of a molecule, from its bond graph
alone (no bond orders, no coordinates): pure Python, no Olex2 imports.

  labels(element, adj, hydrogens=None, suffix='', max_len=4) -> Result

element: {atom: 'C'}, adj: {atom: set(atoms)} over the non-H atoms of ONE
molecule; hydrogens: {carrier atom: [its H atoms]} (optional).

What it does, and how closely it follows IUPAC (P-25, P-31.1.4, P-44 of the
2013 recommendations):

1. Parent hydride. Ring systems (fused, bridged or spiro: the atoms joined by
   ring bonds) come before chains. Among ring systems, by seniority: one with
   nitrogen, one with any heteroatom, more rings, more ring atoms, more
   heteroatoms, then heteroatoms by seniority (O > S > Se > Te > N > P > As >
   Sb > Bi > Si > Ge > Sn > Pb > B > Hg). Without rings: the longest carbon
   chain.
2. Numbering of the parent.
   - Fused systems with a fixed IUPAC numbering (naphthalene, quinoline,
     indole, purine, carbazole, acridine ... see TEMPLATES) are matched by
     their graph, so hydro derivatives match as well. Interior atoms get the
     'a' locants (4a, 8a), written C4A, C8A as usual in crystallography.
   - Monocycles: the most senior heteroatom is 1, then lowest locants for the
     heteroatoms (as a set, then in order of seniority), then for the
     substituted ring atoms.
   - Chains: lowest locants for the substituted chain atoms.
   - Every orientation the rules allow is tried; ties go to lowest locants
     for the substituents, then to the substituent whose first atom is the
     more senior element (a stand-in for the principal characteristic group:
     bond orders are not known).
   - A ring system without a template is numbered in a systematic order (from
     its most senior heteroatom, around the rings) and reported in `notes`.
3. Substituents (CSD / Acta Cryst. style): the atoms of a substituent on
   parent locant L are numbered L1, L2 ... in order: its main chain (or its
   ring, from the attachment atom, in the direction giving its own branches
   the lowest numbers), then its branches in the order they hang on. A
   methoxy O on C4 is O41, its methyl C42; a phenyl on C3 is C31 ... C36.
4. Hydrogen atoms take their carrier's number: H41, or H41A, H41B, H41C
   when there are several.
5. suffix ('B' for a second molecule of the asymmetric unit ...) goes after
   the number: C41B, H41B; several H: H1BA, H1BB.

Labels longer than max_len (4 for SHELX files), and any label used twice, are
listed in `problems`; the caller decides (the Olex2 side keeps the old label
for those atoms).
"""

from collections import namedtuple

Result = namedtuple('Result', 'labels locants parent template notes problems')

SENIORITY = ('O', 'S', 'SE', 'TE', 'N', 'P', 'AS', 'SB', 'BI', 'SI', 'GE', 'SN', 'PB', 'B', 'HG')


def _rank(el):
  """Lower is more senior; carbon and anything not listed after all of them."""
  el = el.upper()
  return SENIORITY.index(el) if el in SENIORITY else len(SENIORITY) + (0 if el == 'C' else 1)


def _is_hetero(el):
  return el.upper() != 'C'


# ---------------------------------------------------------------- templates
# Fused ring systems with a fixed IUPAC numbering: the peripheral atoms in
# locant order (a closed cycle), the interior bonds, and the heteroatoms
# (all other atoms carbon). The numbering is the one IUPAC gives the fully
# unsaturated system; its hydro derivatives keep it.

def _t(periphery, interior=(), hetero=None):
  locs = periphery.split()
  bonds = [(locs[i], locs[(i + 1) % len(locs)]) for i in range(len(locs))]
  bonds += [tuple(b.split('-')) for b in interior]
  return dict(locants=locs, bonds=bonds, hetero=dict(hetero or {}))


_NAPH = '1 2 3 4 4a 5 6 7 8 8a'
_IND = '1 2 3 3a 4 5 6 7 7a'
_ANTH = '1 2 3 4 4a 10 10a 5 6 7 8 8a 9 9a'
_CARB = '1 2 3 4 4a 4b 5 6 7 8 8a 9 9a'

TEMPLATES = {
  'naphthalene': _t(_NAPH, ['4a-8a']),
  'quinoline': _t(_NAPH, ['4a-8a'], {'1': 'N'}),
  'isoquinoline': _t(_NAPH, ['4a-8a'], {'2': 'N'}),
  'quinazoline': _t(_NAPH, ['4a-8a'], {'1': 'N', '3': 'N'}),
  'quinoxaline': _t(_NAPH, ['4a-8a'], {'1': 'N', '4': 'N'}),
  'cinnoline': _t(_NAPH, ['4a-8a'], {'1': 'N', '2': 'N'}),
  'phthalazine': _t(_NAPH, ['4a-8a'], {'2': 'N', '3': 'N'}),
  '1,8-naphthyridine': _t(_NAPH, ['4a-8a'], {'1': 'N', '8': 'N'}),
  'pteridine': _t(_NAPH, ['4a-8a'], {'1': 'N', '3': 'N', '5': 'N', '8': 'N'}),
  '2H-chromene': _t(_NAPH, ['4a-8a'], {'1': 'O'}),
  '1H-indene': _t(_IND, ['3a-7a']),
  'indole': _t(_IND, ['3a-7a'], {'1': 'N'}),
  'isoindole': _t(_IND, ['3a-7a'], {'2': 'N'}),
  'indazole': _t(_IND, ['3a-7a'], {'1': 'N', '2': 'N'}),
  'benzimidazole': _t(_IND, ['3a-7a'], {'1': 'N', '3': 'N'}),
  'benzofuran': _t(_IND, ['3a-7a'], {'1': 'O'}),
  'benzothiophene': _t(_IND, ['3a-7a'], {'1': 'S'}),
  'benzoxazole': _t(_IND, ['3a-7a'], {'1': 'O', '3': 'N'}),
  'benzothiazole': _t(_IND, ['3a-7a'], {'1': 'S', '3': 'N'}),
  '1,3-benzodioxole': _t(_IND, ['3a-7a'], {'1': 'O', '3': 'O'}),
  'indolizine': _t('1 2 3 4 5 6 7 8 8a', ['4-8a'], {'4': 'N'}),
  'purine': _t('1 2 3 4 9 8 7 5 6', ['4-5'], {'1': 'N', '3': 'N', '7': 'N', '9': 'N'}),
  'anthracene': _t(_ANTH, ['4a-9a', '8a-10a']),
  'acridine': _t(_ANTH, ['4a-9a', '8a-10a'], {'10': 'N'}),
  'phenanthrene': _t('1 2 3 4 4a 4b 5 6 7 8 8a 9 10 10a', ['4a-10a', '4b-8a']),
  'fluorene': _t(_CARB, ['4a-9a', '4b-8a']),
  'carbazole': _t(_CARB, ['4a-9a', '4b-8a'], {'9': 'N'}),
  'dibenzofuran': _t(_CARB, ['4a-9a', '4b-8a'], {'5': 'O'}),
}
# dibenzofuran is numbered 1-4, 4a, 5 (O), 5a, 6-9, 9a, 9b: its own periphery
TEMPLATES['dibenzofuran'] = _t('1 2 3 4 4a 5 5a 6 7 8 9 9a 9b', ['4a-9b', '9a-9b'], {'5': 'O'})


def _locant_key(loc):
  """'4' < '4a' < '4b' < '5' < '10'."""
  n = ''.join(ch for ch in loc if ch.isdigit())
  return (int(n), loc[len(n):])


# ---------------------------------------------------------------- graph helpers

def _components(nodes, adj):
  seen, out = set(), []
  for s in nodes:
    if s in seen:
      continue
    comp, todo = {s}, [s]
    seen.add(s)
    while todo:
      for n in adj[todo.pop()]:
        if n in nodes and n not in seen:
          seen.add(n)
          comp.add(n)
          todo.append(n)
    out.append(comp)
  return out


def _bridges(adj):
  """The bonds in no ring (iterative Tarjan)."""
  disc, low, out, t = {}, {}, set(), [0]
  for root in adj:
    if root in disc:
      continue
    disc[root] = low[root] = t[0]
    t[0] += 1
    stack = [(root, None, iter(sorted(adj[root], key=str)))]
    while stack:
      v, parent, it = stack[-1]
      for w in it:
        if w == parent:
          continue
        if w in disc:
          low[v] = min(low[v], disc[w])
        else:
          disc[w] = low[w] = t[0]
          t[0] += 1
          stack.append((w, v, iter(sorted(adj[w], key=str))))
          break
      else:
        stack.pop()
        if parent is not None:
          low[parent] = min(low[parent], low[v])
          if low[v] > disc[parent]:
            out.add(frozenset((parent, v)))
  return out


def ring_systems(adj):
  """[(atoms, ring bonds)] of every ring system (atoms joined by ring bonds)."""
  br = _bridges(adj)
  rbonds = {frozenset((a, b)) for a in adj for b in adj[a] if frozenset((a, b)) not in br}
  ratoms = {a for b in rbonds for a in b}
  radj = {a: {b for b in adj[a] if frozenset((a, b)) in rbonds} for a in ratoms}
  return [(c, {b for b in rbonds if b <= c}) for c in _components(ratoms, radj)]


def _isomorphisms(sys_atoms, sys_adj, element, tmpl):
  """Every mapping template locant -> atom that is a graph isomorphism of the
  ring system onto the template, heteroatoms matching."""
  locs = tmpl['locants']
  tadj = {l: set() for l in locs}
  for a, b in tmpl['bonds']:
    tadj[a].add(b)
    tadj[b].add(a)
  if len(locs) != len(sys_atoms) or sum(len(v) for v in tadj.values()) != sum(len(sys_adj[a]) for a in sys_atoms):
    return []
  want = {l: tmpl['hetero'].get(l, 'C').upper() for l in locs}
  out, m, used = [], {}, set()

  def ok(l, a):
    if element[a].upper() != want[l] or len(sys_adj[a]) != len(tadj[l]):
      return False
    return all(m[n] in sys_adj[a] for n in tadj[l] if n in m)

  def go(i):
    if i == len(locs):
      out.append(dict(m))
      return
    l = locs[i]   # the periphery order: each locant (after the first) has a mapped neighbour
    prev = [m[n] for n in tadj[l] if n in m]
    cand = sys_adj[prev[0]] if prev else sys_atoms
    for a in sorted(cand, key=str):
      if a not in used and ok(l, a):
        m[l] = a
        used.add(a)
        go(i + 1)
        used.discard(a)
        del m[l]
  go(0)
  return out


def _cycle_order(atoms, sys_adj):
  """A monocycle's atoms in ring order."""
  start = min(atoms, key=str)
  order, prev = [start], None
  while len(order) < len(atoms):
    nxt = [n for n in sorted(sys_adj[order[-1]], key=str) if n != prev and n not in order]
    prev = order[-1]
    order.append(nxt[0])
  return order


# ---------------------------------------------------------------- the parent

def _ring_key(atoms, bonds, element):
  het = [element[a] for a in atoms if _is_hetero(element[a])]
  nrings = len(bonds) - len(atoms) + 1
  by_rank = tuple(sorted(_rank(e) for e in het))
  return (any(e.upper() == 'N' for e in het), bool(het), nrings, len(atoms), len(het),
          tuple(-r for r in by_rank))


def _longest_carbon_chain(adj, element, atoms):
  carbons = {a for a in atoms if element[a].upper() == 'C'}
  if not carbons:
    return [min(atoms, key=str)]
  cadj = {a: adj[a] & carbons for a in carbons}
  best = []
  for comp in _components(carbons, cadj):
    def far(s):
      prev, todo, last = {s: None}, [s], s
      while todo:
        nxt = []
        for v in todo:
          for w in sorted(cadj[v], key=str):
            if w not in prev:
              prev[w] = v
              nxt.append(w)
        if nxt:
          last = nxt[-1]
        todo = nxt
      path = [last]
      while prev[path[-1]] is not None:
        path.append(prev[path[-1]])
      return path
    p = far(far(min(comp, key=str))[0])
    if len(p) > len(best):
      best = p
  return best


def _orientation_key(numbering, element, adj, parent):
  """Lower is better: heteroatom locants, then substituted positions, then
  the substituents' first atoms by seniority. numbering: [(locant, atom)]."""
  locs = [(_locant_key(l), a) for l, a in numbering]
  het = [(_rank(element[a]), lk) for lk, a in locs if _is_hetero(element[a])]
  subs = []
  for lk, a in locs:
    for n in adj[a]:
      if n not in parent:
        subs.append((lk, _rank(element[n])))
  return (sorted(lk for _r, lk in het), [lk for _r, lk in sorted(het)],
          sorted(lk for lk, _r in subs), [r for _lk, r in sorted(subs)])


def number_parent(adj, element, atoms):
  """(parent atoms, [(locant, atom)], template name or None, notes)."""
  notes = []
  systems = ring_systems({a: adj[a] & atoms for a in atoms})
  if not systems:
    chain = _longest_carbon_chain(adj, element, atoms)
    parent = set(chain)
    opts = [list(zip(map(str, range(1, len(chain) + 1)), c)) for c in (chain, chain[::-1])]
    return parent, min(opts, key=lambda o: _orientation_key(o, element, adj, parent)), None, notes
  sys_atoms, bonds = max(systems, key=lambda s: _ring_key(s[0], s[1], element))
  sys_adj = {a: {b for b in adj[a] if frozenset((a, b)) in bonds} for a in sys_atoms}
  nrings = len(bonds) - len(sys_atoms) + 1
  if nrings == 1:
    cyc = _cycle_order(sys_atoms, sys_adj)
    n = len(cyc)
    opts = []
    for i in range(n):
      for d in (1, -1):
        order = [cyc[(i + d * k) % n] for k in range(n)]
        opts.append(list(zip(map(str, range(1, n + 1)), order)))
    het = [a for a in sys_atoms if _is_hetero(element[a])]
    if het:   # the most senior heteroatom is 1
      top = min(_rank(element[a]) for a in het)
      opts = [o for o in opts if _is_hetero(element[o[0][1]]) and _rank(element[o[0][1]]) == top]
    return sys_atoms, min(opts, key=lambda o: _orientation_key(o, element, adj, sys_atoms)), None, notes
  found = []
  for name, tmpl in TEMPLATES.items():
    for m in _isomorphisms(sys_atoms, sys_adj, element, tmpl):
      found.append((name, [(l, m[l]) for l in tmpl['locants']]))
  if found:
    name, best = min(found, key=lambda f: _orientation_key(f[1], element, adj, sys_atoms))
    return sys_atoms, best, name, notes
  # no template: a systematic order, from the most senior heteroatom (else the
  # atom with the fewest ring bonds) around the rings
  start = min(sys_atoms, key=lambda a: (_rank(element[a]) if _is_hetero(element[a]) else 99,
                                        len(sys_adj[a]), str(a)))
  order, todo, seen = [], [start], {start}
  while todo:   # depth first: along the rings rather than across them
    v = todo.pop()
    order.append(v)
    for w in sorted(sys_adj[v], key=lambda x: (len(sys_adj[x]), str(x)), reverse=True):
      if w not in seen:
        seen.add(w)
        todo.append(w)
  notes.append('ring system of %d atoms / %d rings without a known IUPAC numbering: numbered in a systematic order'
               % (len(sys_atoms), nrings))
  return sys_atoms, list(zip(map(str, range(1, len(order) + 1)), order)), None, notes


# ---------------------------------------------------------------- substituents

def _substituent_order(root, came_from, adj, element, taken):
  """The atoms of the substituent starting at root (not crossing `taken`), in
  label order: its ring (from root, the direction giving its branches the
  lower numbers) or its longest chain first, then each branch in turn."""
  sub = {root}
  todo = [root]
  while todo:
    for w in adj[todo.pop()]:
      if w not in sub and w not in taken and w != came_from:
        sub.add(w)
        todo.append(w)
  sadj = {a: adj[a] & sub for a in sub}
  systems = ring_systems(sadj)
  ring = next((s for s in systems if root in s[0]), None)
  if ring and len(ring[1]) == len(ring[0]):   # root in a monocycle
    cyc = _cycle_order(ring[0], {a: {b for b in sadj[a] if frozenset((a, b)) in ring[1]} for a in ring[0]})
    i = cyc.index(root)
    n = len(cyc)
    opts = [[cyc[(i + d * k) % n] for k in range(n)] for d in (1, -1)]
    def key(o):
      return sorted(k for k, a in enumerate(o) for w in sadj[a] if w not in ring[0])
    main = min(opts, key=key)
  elif ring:   # a fused / bridged substituent ring: depth first from root
    main, seen, todo = [], {root}, [root]
    while todo:
      v = todo.pop()
      main.append(v)
      for w in sorted(sadj[v] & ring[0], key=str, reverse=True):
        if w not in seen:
          seen.add(w)
          todo.append(w)
  else:   # a chain: the longest path from root, not into rings (a ring it reaches is a branch, numbered
    # from its attachment atom); outside the rings every bond is a bridge, so the paths are those of a tree
    in_ring = set().union(*(s[0] for s in systems)) if systems else set()
    def depth(v, frm):
      best = [v]
      for w in sorted(sadj[v], key=str):
        if w != frm and w not in in_ring:
          p = [v] + depth(w, v)
          if len(p) > len(best) or (len(p) == len(best) and _rank(element[p[-1]]) < _rank(element[best[-1]])):
            best = p
      return best
    main = depth(root, None)
  order = list(main)
  done = set(order) | set(taken)
  for a in list(main):
    for w in sorted(sadj[a] - done, key=lambda x: (_rank(element[x]), str(x))):
      if w in done:
        continue
      part = _substituent_order(w, a, adj, element, done)
      order += part
      done |= set(part)
  return order


# ---------------------------------------------------------------- labels

def labels(element, adj, hydrogens=None, suffix='', max_len=4):
  atoms = set(element)
  hydrogens = hydrogens or {}
  if not atoms:
    return Result({}, {}, [], None, [], [])
  if len(_components(atoms, adj)) > 1:
    raise ValueError("labels(): one molecule at a time (the atoms given are not all bonded together)")
  parent, numbering, template, notes = number_parent(adj, element, atoms)
  locant = {a: l for l, a in numbering}
  out = {}
  for l, a in numbering:
    out[a] = '%s%s%s' % (element[a].capitalize(), l.upper(), suffix)
  taken = set(parent)
  for l, a in sorted(numbering, key=lambda x: _locant_key(x[0])):
    for root in sorted(adj[a] - taken, key=lambda x: (_rank(element[x]), str(x))):
      if root in taken:
        continue
      seq = _substituent_order(root, a, adj, element, taken)
      for k, s in enumerate(seq, 1):
        out[s] = '%s%s%d%s' % (element[s].capitalize(), l.upper(), k, suffix)
        locant[s] = '%s.%d' % (l, k)
      taken |= set(seq)
  rest = atoms - set(out)
  if rest:   # cannot happen for one bonded molecule; kept as a guard
    notes.append('%d atoms not reached from the parent' % len(rest))
  for c, hs in hydrogens.items():
    if c not in out:
      continue
    num = out[c][len(element[c]):]          # '41' or '41B'
    if len(hs) == 1:
      out[hs[0]] = 'H' + num
    else:
      for i, h in enumerate(hs):
        out[h] = 'H%s%s' % (num, chr(ord('A') + i))
  problems = []
  seen = {}
  for a, lab in sorted(out.items(), key=lambda x: str(x[0])):
    if max_len and len(lab) > max_len:
      problems.append((a, lab, 'longer than %d characters' % max_len))
    if lab.upper() in seen:
      problems.append((a, lab, 'also given to %s' % seen[lab.upper()]))
    seen.setdefault(lab.upper(), a)
  return Result(out, locant, [a for _l, a in numbering], template, notes, problems)
