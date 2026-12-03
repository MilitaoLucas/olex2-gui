"""User layouts of the five tabs (Home, Work, View, Tools, Info).

Each tab's content is the file etc/gui/blocks/index-<tab>.htm: one
'<!-- #include NAME ... -->' (or '#includeif COND NAME ...') line per tool.
Olex2 reads these files from its virtual file system, where plugins add their
own line at start-up (gui.tools.add_tool_to_index).  A layout rewrites those
in-memory copies: per tab an ordered list of tool names, a set of hidden
tools, and a label for each tab.  The shipped files on disk are never touched.

A tool keeps its name wherever it goes, so Olex2 keeps its open/closed state
(remembered by name) and its #includeif condition.

Layouts are kept per user in DataDir/gui_layouts.json:
  {"active": "<name or ''>", "layouts": [{"name": ..., "labels": {tab: text},
   "tabs": {tab: [tool, ...]}, "hidden": [tool, ...]}, ...]}
'' (or 'Default') is the shipped arrangement.  The order of the list gives the
keys: Alt+1 is the first layout, Alt+0 the default.

A tool no layout mentions (a new plugin, a new core tool) goes to the end of
the tab it came with; a hidden tool stays in its place in the layout, so
showing it again puts it back where it was.

Commands (spy.gui.layout.*; spy arguments are plain strings):
  list()                     the layouts and what is where
  use(n|name)                switch: 0 or Default, 1..9, or a name
  save(name)                 keep the current arrangement under this name
  delete(name)
  move(tool, tab[, where])   where: end (default), top, or a tool to go before
  up(tool) / down(tool)
  hide(tool) / show(tool)
  rename(tab[, label])       no label: back to the built-in name
Tools can be given by their full name (h2-tools-twinning) or the short one
(twinning).  Editing while the default is active first makes a copy of it
called 'My layout'.
"""
import json
import os
import re
import sys

TABS = ('home', 'work', 'view', 'tools', 'info')
DEFAULT = 'Default'
EDIT_COPY = 'My layout'

_INCLUDE = re.compile(r'^\s*<!--\s*#include(if)?\s+(.*)$')


def _report(what, err):
  print("Layout: %s: %s" % (what, err))
  if hasattr(sys, '_wing_debugger'):
    raise err


# -- the index files ---------------------------------------------------------

def tool_name(line):
  """The include name of an active tool line, or None ('<!-- -#include' and
  other lines are not tools)."""
  m = _INCLUDE.match(line)
  if not m:
    return None
  toks = m.group(2).split()
  i = 1 if m.group(1) else 0
  if len(toks) <= i:
    return None
  return toks[i]


def parse_index(text):
  """([(name, line), ...], [other lines]) of one index file."""
  tools, other = [], []
  seen = set()
  for line in text.splitlines():
    name = tool_name(line)
    if name and name.lower() not in seen:
      seen.add(name.lower())
      tools.append((name, line.rstrip()))
    elif not name:
      other.append(line.rstrip())
  # leading blank lines of the footer carry no meaning
  while other and not other[0].strip():
    other.pop(0)
  return tools, other


def compose_index(lines, footer):
  """The text of one index file: the tool lines, then the other lines."""
  out = list(lines)
  if footer:
    out.append('')
    out += footer
  return '\n'.join(out) + '\n'


def short_name(name, tab):
  """h2-tools-twinning -> twinning (level and home tab taken off)."""
  n = name
  m = re.match(r'^h\d-', n)
  if m:
    n = n[m.end():]
  if n.lower().startswith(tab + '-'):
    n = n[len(tab) + 1:]
  return n


class Pool(object):
  """Every tool line seen in the five index files, with the tab it came with
  and the shipped order (what the default layout shows)."""

  def __init__(self):
    self.reset()

  def reset(self):
    self.line = {}       # name -> include line
    self.home = {}       # name -> tab it came with
    self.original = {}   # tab -> [names] in the shipped order
    self.footer = {}     # tab -> lines that are not tools
    self.placed = set()  # names we put into the files on the last write

  def update(self, texts):
    """Take in the current index files ({tab: text}).  New tools join the tab
    they were found in, after the tool they follow there.  A tool we had put
    in a file and nobody has now was removed by its owner: it goes."""
    found = set()
    for tab in TABS:
      text = texts.get(tab)
      if text is None:
        continue
      tools, other = parse_index(text)
      if tab not in self.original:
        self.original[tab] = []
        self.footer[tab] = other
      order = self.original[tab]
      prev = None
      for name, line in tools:
        key = name.lower()
        found.add(key)
        known = self._key(name)
        if known is None:
          self.line[name] = line
          self.home[name] = tab
          if prev is None:
            order.insert(0, name)
          elif prev in order:
            order.insert(order.index(prev) + 1, name)
          else:
            order.append(name)
          prev = name
        else:
          self.line[known] = line
          prev = known if self.home[known] == tab else prev
    for name in list(self.line):
      if name.lower() in self.placed and name.lower() not in found:
        self.drop(name)

  def drop(self, name):
    tab = self.home.pop(name)
    self.line.pop(name)
    if name in self.original.get(tab, []):
      self.original[tab].remove(name)

  def _key(self, name):
    if name in self.line:
      return name
    low = name.lower()
    for n in self.line:
      if n.lower() == low:
        return n
    return None

  def resolve(self, given):
    """The tool's full name from a full or short name, or None."""
    n = self._key(given)
    if n:
      return n
    low = given.lower()
    hits = [n for n in self.line if short_name(n, self.home[n]).lower() == low]
    if len(hits) == 1:
      return hits[0]
    hits = [n for n in self.line if n.lower().endswith('-' + low)]
    if len(hits) == 1:
      return hits[0]
    return None


def default_layout(pool):
  return {'name': DEFAULT, 'labels': {},
          'tabs': dict((t, list(pool.original.get(t, []))) for t in TABS),
          'hidden': []}


def arrangement(layout, pool):
  """{tab: [names]} for this layout and these tools: hidden and unknown
  names left out, tools the layout does not mention at the end of their own
  tab, every tool once."""
  hidden = set(n.lower() for n in layout.get('hidden', []))
  tabs = layout.get('tabs', {})
  out = dict((t, []) for t in TABS)
  seen = set()
  for tab in TABS:
    for given in tabs.get(tab, []):
      n = pool._key(given)
      if n is None or n.lower() in seen:
        continue
      seen.add(n.lower())
      if n.lower() not in hidden:
        out[tab].append(n)
  for tab in TABS:
    for n in pool.original.get(tab, []):
      if n.lower() not in seen:
        seen.add(n.lower())
        if n.lower() not in hidden:
          out[tab].append(n)
  return out


def full_layout(layout, pool):
  """A copy of the layout with every tool written out (hidden ones kept in
  place), ready to edit."""
  hidden = set(n.lower() for n in layout.get('hidden', []))
  shown = dict(layout)
  shown['hidden'] = []
  arr = arrangement(shown, pool)
  return {'name': layout.get('name', ''),
          'labels': dict(layout.get('labels', {})),
          'tabs': arr,
          'hidden': [n for t in TABS for n in arr[t] if n.lower() in hidden]}


def index_texts(layout, pool):
  """{tab: text} of the five index files for this layout."""
  arr = arrangement(layout, pool)
  return dict((t, compose_index([pool.line[n] for n in arr[t]], pool.footer.get(t, [])))
              for t in TABS)


# -- editing (pure: layout dicts in, layout dicts out) ------------------------

def find_tool(layout, name):
  for tab in TABS:
    for i, n in enumerate(layout['tabs'][tab]):
      if n.lower() == name.lower():
        return tab, i
  return None, None


def move(layout, name, tab, where='end'):
  old, i = find_tool(layout, name)
  if old is not None:
    layout['tabs'][old].pop(i)
  dest = layout['tabs'][tab]
  w = (where or 'end').strip()
  if w.lower() == 'top':
    dest.insert(0, name)
  elif w.lower() == 'end':
    dest.append(name)
  else:
    for j, n in enumerate(dest):
      if n.lower() == w.lower():
        dest.insert(j, name)
        break
    else:
      dest.append(name)


def step(layout, name, delta):
  """Move a tool up (-1) or down (+1) among the tools shown in its tab."""
  hidden = set(n.lower() for n in layout.get('hidden', []))
  tab, i = find_tool(layout, name)
  if tab is None:
    return False
  lst = layout['tabs'][tab]
  j = i + delta
  while 0 <= j < len(lst) and lst[j].lower() in hidden:
    j += delta
  if not 0 <= j < len(lst):
    return False
  lst.insert(j, lst.pop(i))
  return True


def set_hidden(layout, name, hide):
  rest = [n for n in layout.get('hidden', []) if n.lower() != name.lower()]
  if hide:
    rest.append(name)
  layout['hidden'] = rest


# -- the store ---------------------------------------------------------------

class Store(object):
  def __init__(self, path):
    self.path = path
    # view: how the editor shows the tabs ('' = list, 'columns' = side by side)
    self.data = {'active': '', 'layouts': [], 'view': ''}
    self.load()

  def load(self):
    if not os.path.exists(self.path):
      return
    try:
      with open(self.path, encoding='utf-8') as f:
        d = json.load(f)
    except (IOError, OSError, ValueError) as err:
      _report("could not read %s" % self.path, err)
      return
    if isinstance(d, dict) and isinstance(d.get('layouts'), list):
      self.data = {'active': d.get('active') or '', 'layouts': d['layouts'],
                   'view': d.get('view') or ''}

  def save(self):
    tmp = self.path + '.%d' % os.getpid()
    try:
      with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(self.data, f, indent=1)
      os.replace(tmp, self.path)
    except (IOError, OSError) as err:
      _report("could not write %s" % self.path, err)

  def names(self):
    return [l.get('name', '') for l in self.data['layouts']]

  def get(self, name):
    for l in self.data['layouts']:
      if l.get('name', '').lower() == (name or '').lower():
        return l
    return None

  def put(self, layout):
    for i, l in enumerate(self.data['layouts']):
      if l.get('name', '').lower() == layout['name'].lower():
        self.data['layouts'][i] = layout
        return
    self.data['layouts'].append(layout)

  def remove(self, name):
    self.data['layouts'] = [l for l in self.data['layouts']
                            if l.get('name', '').lower() != name.lower()]
    if self.data['active'].lower() == name.lower():
      self.data['active'] = ''

  def by_key(self, key):
    """A layout name from 0..9, a name or Default; '' for the default; None
    when there is no such layout."""
    k = str(key).strip()
    if k in ('', '0') or k.lower() == DEFAULT.lower():
      return ''
    if k.isdigit():
      i = int(k) - 1
      names = self.names()
      return names[i] if i < len(names) else None
    l = self.get(k)
    return l['name'] if l else None


# -- Olex2 -------------------------------------------------------------------

_pool = Pool()
_store = [None]
_drawn_labels = [{}]


def _olex():
  import olex
  import olx
  from olexFunctions import OV
  return olex, olx, OV


def index_path(tab):
  # the same name gui.tools.add_tool_to_index writes to
  _, _, OV = _olex()
  return (r'%s/etc/gui/blocks/index-%s.htm'
          % (OV.BaseDir().replace(r"//", "/"), tab)).replace(r"//", "/")


def _read(tab):
  import OlexVFS
  p = index_path(tab)
  t = OlexVFS.read_from_olex(p)
  if t:
    return t.decode('utf-8') if isinstance(t, bytes) else t
  try:
    with open(p, encoding='utf-8') as f:
      return f.read()
  except (IOError, OSError) as err:
    _report("could not read %s" % p, err)
    return None


def store():
  if _store[0] is None:
    _, _, OV = _olex()
    _store[0] = Store(os.path.join(OV.DataDir(), 'gui_layouts.json'))
  return _store[0]


def refresh_pool():
  _pool.update(dict((t, _read(t)) for t in TABS))
  return _pool


def active():
  """The active layout (the default one when none is set or it is gone)."""
  s = store()
  l = s.get(s.data['active']) if s.data['active'] else None
  return l or default_layout(_pool)


def tab_label(tab):
  """The label of a tab: the active layout's, else the built-in name."""
  try:
    s = store()
    l = s.get(s.data['active']) if s.data['active'] else None
    if l:
      return (l.get('labels') or {}).get(tab) or tab
  except Exception as err:
    _report("tab label for %s" % tab, err)
  return tab


def tab_of(name):
  """The tab a tool is on now (for code that opens a tool)."""
  try:
    refresh_pool()
    n = _pool.resolve(name)
    if n:
      arr = arrangement(active(), _pool)
      for t in TABS:
        if n in arr[t]:
          return t
      return _pool.home.get(n)
  except Exception as err:
    _report("tab of %s" % name, err)
  m = re.match(r'^h\d-([a-z]+)-', name or '')
  return m.group(1) if m else 'home'


def apply(update=True):
  """Write the active layout into the index files (and the tab labels)."""
  import OlexVFS
  olex, olx, OV = _olex()
  refresh_pool()
  layout = active()
  texts = index_texts(layout, _pool)
  arr = arrangement(layout, _pool)
  for tab in TABS:
    OlexVFS.write_to_olex(index_path(tab), texts[tab], 0)
  _pool.placed = set(n.lower() for t in TABS for n in arr[t])
  labels = dict((t, (layout.get('labels') or {}).get(t) or t) for t in TABS)
  if labels != _drawn_labels[0]:
    if _drawn_labels[0] or any(labels[t] != t for t in TABS):
      draw_tabs()
    _drawn_labels[0] = labels
  if update:
    olex.m('html.Update')
    from gui import layout_editor
    layout_editor.refresh()


def draw_tabs():
  try:
    import PilTools
    _, _, OV = _olex()
    TI = PilTools.TI
    TI.params = OV.GuiParams()
    TI.scale = OV.GetParam('gui.internal_scale')
    TI.make_tab_items()
  except Exception as err:
    _report("could not draw the tab labels", err)


# False while Olex2 starts and while a skin change puts the plugins' lines
# back: the files are not complete then, and must not be taken as shipped
_live = [False]
_started = [False]


def _needs_writing():
  return _live[0] and (bool(store().data['active']) or bool(_pool.placed))


def startup():
  """Once all start-up tools are in: apply a saved layout."""
  try:
    _started[0] = _live[0] = True
    _pool.reset()
    refresh_pool()
    if store().data['active']:
      apply(update=False)
      _, olx, _ = _olex()
      olx.Schedule(1, 'html.Update', g=True)
  except Exception as err:
    _report("could not apply the layout at start-up", err)


def tool_added():
  """gui.tools.add_tool_to_index has written a line: keep the layout."""
  try:
    if _needs_writing():
      apply(update=False)
  except Exception as err:
    _report("could not keep the layout after a new tool", err)


def before_vfs_restore():
  """A skin change cleared the virtual file system; the plugins' lines are
  about to go back into fresh copies of the shipped files."""
  _live[0] = False
  _pool.reset()
  _drawn_labels[0] = {}


def after_vfs_clear():
  """The plugins' lines are back in the shipped files: start over (from
  startup() on; the skin set while Olex2 starts is left to it)."""
  if not _started[0]:
    return
  try:
    _live[0] = True
    _pool.reset()
    refresh_pool()
    if store().data['active']:
      apply(update=False)
  except Exception as err:
    _report("could not apply the layout after the skin change", err)


def _editable():
  """The active layout, written out in full; a copy of the default first
  when that is active."""
  s = store()
  refresh_pool()
  l = s.get(s.data['active']) if s.data['active'] else None
  if l is None:
    name = EDIT_COPY
    i = 2
    while s.get(name):
      name = '%s %d' % (EDIT_COPY, i)
      i += 1
    l = default_layout(_pool)
    l['name'] = name
    print("Layout: editing a copy of the default called '%s'" % name)
  l = full_layout(l, _pool)
  return l


def _commit(layout):
  s = store()
  s.put(layout)
  s.data['active'] = layout['name']
  s.save()
  apply()


def _tool(given):
  n = _pool.resolve(given or '')
  if n is None:
    print("Layout: no tool '%s' (spy.gui.layout.list() shows them)" % given)
  return n


def _tab(given):
  t = (given or '').strip().lower()
  if t in TABS:
    return t
  for tab in TABS:
    if tab_label(tab).lower() == t:
      return tab
  print("Layout: no tab '%s' (one of %s)" % (given, ', '.join(TABS)))
  return None


def cmd_list():
  refresh_pool()
  s = store()
  act = s.data['active'] or DEFAULT
  print("Layouts (Alt+0 %s%s)" % (DEFAULT, ' *' if act == DEFAULT else ''))
  for i, n in enumerate(s.names()):
    print("  %s%s%s" % ('Alt+%d ' % (i + 1) if i < 9 else '', n, ' *' if n == act else ''))
  l = full_layout(active(), _pool)
  hidden = set(n.lower() for n in l['hidden'])
  for t in TABS:
    label = (l.get('labels') or {}).get(t)
    print("%s%s:" % (t, ' ("%s")' % label if label else ''))
    for n in l['tabs'][t]:
      print("  %-28s %s%s" % (short_name(n, _pool.home[n]), n,
                              '  (hidden)' if n.lower() in hidden else ''))


def cmd_use(key='0'):
  s = store()
  name = s.by_key(key)
  if name is None:
    print("Layout: no layout '%s'" % key)
    return
  s.data['active'] = name
  s.save()
  apply()
  print("Layout: %s" % (name or DEFAULT))


def clean_name(text, *rest):
  """A name or label as typed: spy split it at commas, and ';' separates
  combo items, so both become spaces."""
  text = ','.join([text or ''] + list(rest))
  return ' '.join(text.replace(',', ' ').replace(';', ' ').split())


def cmd_save(name='', *rest):
  name = clean_name(name, *rest)
  if not name or name.lower() == DEFAULT.lower():
    print("Layout: give a name other than '%s'" % DEFAULT)
    return
  refresh_pool()
  l = full_layout(active(), _pool)
  l['name'] = name
  _commit(l)
  print("Layout: saved as '%s'" % name)


def cmd_delete(name='', *rest):
  s = store()
  name = clean_name(name, *rest) or s.data['active']
  if not s.get(name):
    print("Layout: no layout '%s'" % name)
    return
  s.remove(name)
  s.save()
  apply()


def cmd_move(tool='', tab='', where='end'):
  refresh_pool()
  n, t = _tool(tool), _tab(tab)
  if n is None or t is None:
    return
  if where in ('', 'end') and tab_of(n) == t:
    return  # the chooser was set to the tab it is on
  l = _editable()
  if where not in ('', 'end', 'top'):
    w = _pool.resolve(where)
    where = w or where
  move(l, n, t, where)
  _commit(l)


def cmd_up(tool=''):
  l = _editable()
  n = _tool(tool)
  if n and step(l, n, -1):
    _commit(l)


def cmd_down(tool=''):
  l = _editable()
  n = _tool(tool)
  if n and step(l, n, 1):
    _commit(l)


def cmd_hide(tool=''):
  l = _editable()
  n = _tool(tool)
  if n:
    set_hidden(l, n, True)
    _commit(l)


def cmd_show(tool=''):
  l = _editable()
  n = _tool(tool)
  if n:
    set_hidden(l, n, False)
    _commit(l)


def cmd_rename(tab='', label='', *rest):
  t = _tab(tab)
  if t is None:
    return
  label = clean_name(label, *rest)
  # the editor shows built-in names capitalised: leaving the field unchanged
  # must not start an edit (that would copy the default)
  if label.lower() == tab_label(t).lower() or (not label and tab_label(t) == t):
    return
  l = _editable()
  labels = l.setdefault('labels', {})
  if label and label.lower() != t:
    labels[t] = label
  else:
    labels.pop(t, None)
  _commit(l)


try:
  import olex as _olex_mod
except ImportError:  # outside Olex2 (tests): the pure functions above only
  _olex_mod = None

if _olex_mod is not None:
  for _f, _n in ((cmd_list, 'list'), (cmd_use, 'use'), (cmd_save, 'save'),
                 (cmd_delete, 'delete'), (cmd_move, 'move'), (cmd_up, 'up'),
                 (cmd_down, 'down'), (cmd_hide, 'hide'), (cmd_show, 'show'),
                 (cmd_rename, 'rename'), (tab_of, 'tab_of')):
    _f.__name__ = _n
    _olex_mod.registerFunction(_f, False, 'gui.layout')
  from gui import layout_editor  # spy.gui.layout.editor()
