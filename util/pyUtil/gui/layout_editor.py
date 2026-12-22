"""The tab layout editor: a pop-up in the style of the Help window (gui.db
form and colours) for the user's tab layouts (gui.layout).

One row per tool: shown (checkbox), the tab it is on (chooser), Up/Down.
Each tab has a name field; at the top, the layout chooser with Save as and
Delete.  Every change goes through gui.layout's commands, which apply it to
the panel at once and redraw this window (refresh()).

page() is plain Python (tests); editor() and refresh() need Olex2.
"""
import sys

try:
  from gui.db import form
except ImportError:   # tests: loaded without the gui package
  form = None

POP = 'tab-layouts'
DEFAULT = 'Default'
TAB_W, ARROW_W = 72, 20   # px: tab chooser, up/down arrow cells
COLUMNS = 'columns'       # store view value: tabs side by side
WIDTH = {'': 500, COLUMNS: 1250}   # px at scale 1, per view


def _report(what, err):
  print("Layout editor: %s: %s" % (what, err))
  if hasattr(sys, '_wing_debugger'):
    raise err


def _attr(text):
  """Text for an html attribute value inside double quotes."""
  return (text or '').replace('&', '&amp;').replace('"', '&quot;')


def _arg(text):
  """A spy argument: commas would split it, so names have none."""
  return (text or '').replace(',', ' ')


def _combo(name, items, value, onchange, p, f):
  return f.boxed(
    '<input type="combo" name="%s" width="100%%" height="$GetVar(HtmlComboHeight)"'
    ' items="%s" value="%s" readonly %s onchange="%s">'
    % (name, _attr(';'.join(items)), _attr(value), f._colours(p), onchange), p)


def _text(name, value, ondone, p, f):
  """A text box that acts on Enter or on leaving it (onchange fires on every
  key typed)."""
  if not ondone:
    return f.boxed(
      '<input type="text" name="%s" width="100%%" height="$GetVar(HtmlInputHeight)"'
      ' value="%s" %s>' % (name, _attr(value), f._colours(p)), p)
  return f.boxed(
    '<input type="text" name="%s" width="100%%" height="$GetVar(HtmlInputHeight)"'
    ' value="%s" %s onreturn="%s" onleave="%s">'
    % (name, _attr(value), f._colours(p), ondone, ondone), p)


def _checkbox(name, checked, oncheck, onuncheck, p):
  return ('<input type="checkbox" name="%s" %sbgcolor="%s" fgcolor="%s" height="20"'
          ' oncheck="%s" onuncheck="%s">'
          % (name, 'checked="true" ' if checked else '', p['panel'], p['font'],
             oncheck, onuncheck))


def _tool_row(i, tool, tabs, labels, p, f):
  """tool: dict name, short, tab, hidden, first, last."""
  n = _arg(tool['name'])
  cmd = 'spy.gui.layout.%s(' + n + ')'
  shown = _checkbox('show_%d' % i, not tool['hidden'], cmd % 'show', cmd % 'hide', p)
  label = tool['short'].replace('-', ' ')
  if tool['hidden']:
    label = '<font color="%s">%s</font>' % (p['muted'], label)
  where = _combo('tab_%d' % i, [labels[t] for t in tabs], labels[tool['tab']],
                 'spy.gui.layout.move(%s,html.GetValue(~name~))' % n, p, f)
  up = _arrow('up', cmd % 'up') if not tool['first'] else ''
  down = _arrow('down', cmd % 'down') if not tool['last'] else ''
  # fixed widths for the controls, so the rows line up; the name takes the
  # rest and may wrap
  return ('<tr><td width="22" valign="center">%s</td>'
          '<td valign="center">%s</td>'
          '<td width="%d" valign="center">%s</td>'
          '<td width="%d" align="center" valign="center">%s</td>'
          '<td width="%d" align="center" valign="center">%s</td></tr>\n'
          % (shown, label, TAB_W, where, ARROW_W, up, ARROW_W, down))


def _arrow(which, cmd):
  """The panel's up/down arrow images (up.png, down.png; themed) as links."""
  return '<a href="%s"><zimg src="%s.png"></a>' % (cmd, which)


def _view_switch(view, p, f):
  """List / Side by side, for the title line; the current one highlighted."""
  def b(value, key, width):
    return f.button(value, 'spy.gui.layout.view(%s)' % (key or 'list'), p,
                    name='view_%s' % (key or 'list'), primary=(view == key), width=width)
  return ('<table border="0" cellpadding="0" cellspacing="2"><tr><td>%s</td><td>%s</td>'
          '</tr></table>' % (b('List', '', 50), b('Side by side', COLUMNS, 100)))


def page(state, p, f=None):
  """state: {'layouts': [names], 'active': name or '', 'tabs': [tab keys],
  'labels': {tab: label}, 'tools': {tab: [tool dicts]}}."""
  f = f or form
  tabs = state['tabs']
  labels = state['labels']
  names = [DEFAULT] + list(state['layouts'])
  active = state['active'] or DEFAULT
  chooser = _combo('layout', names, active,
                   'spy.gui.layout.use(html.GetValue(~name~))', p, f)
  top = f.section("Layout", [
    f.row("Use", chooser, p, '25%'),
    f.row("Save as", '<table border="0" cellpadding="0" cellspacing="0" width="100%%"><tr>'
          '<td width="100%%">%s</td><td>&nbsp;</td><td>%s</td></tr></table>'
          % (_text('newname', '', '', p, f),
             f.button('Save', 'spy.gui.layout.save(html.GetValue(%s.newname))' % POP,
                      p, name='save', primary=True, width=70)), p, '25%'),
    f.hint("Alt+1 to Alt+9 switch to the layouts in this list, Alt+0 to the default. "
           "Changing the default first makes a copy called 'My layout'.", p),
  ], p)
  view = state.get('view') or ''
  if view == COLUMNS:
    # the Layout box keeps a sensible width; the tabs share the full width
    body = ('<table border="0" cellpadding="0" cellspacing="0" width="100%%"><tr>'
            '<td width="40%%" valign="top">%s</td><td width="60%%"></td></tr></table>\n' % top)
  else:
    body = top
  i = 0
  columns = []
  for tab in tabs:
    rows = [f.row("Name", _text('label_%s' % tab, labels[tab],
                                'spy.gui.layout.rename(%s,html.GetValue(~name~))' % tab, p, f),
                  p, '25%')]
    tools = state['tools'].get(tab, [])
    lines = ''.join(_tool_row(i + k, t, tabs, labels, p, f) for k, t in enumerate(tools))
    i += len(tools)
    if lines:
      rows.append(f.full_row('<table border="0" cellpadding="2" cellspacing="0" width="100%%">%s</table>'
                             % lines))
    else:
      rows.append(f.hint("No tools on this tab.", p))
    columns.append(f.section(tab.capitalize(), rows, p))
  if view == COLUMNS:
    share = 100 // max(len(columns), 1)
    cells = '<td width="6"></td>'.join('<td width="%d%%" valign="top">%s</td>' % (share, c)
                                       for c in columns)
    body += (f.spacer() + '<table border="0" cellpadding="0" cellspacing="0" width="100%%">'
             '<tr>%s</tr></table>\n' % cells)
  else:
    body += ''.join(f.spacer() + c for c in columns)
  delete = ([f.button('Delete', 'spy.gui.layout.delete(%s)' % _arg(active), p, name='delete')]
            if state['active'] else [])
  body += f.spacer() + f.buttons(delete, [f.button('Close', "html.Hide(%s)" % POP, p,
                                                    name='close', primary=True)])
  return f.page("Tab layouts", body, p, header_right=_view_switch(view, p, f), intro=(
    "Show, hide and order the tools of each tab, or move them to another tab. "
    "Changes show in the panel straight away."))


# -- Olex2 -------------------------------------------------------------------

def _state():
  from gui import layout as L
  L.refresh_pool()
  s = L.store()
  lay = L.full_layout(L.active(), L._pool)
  hidden = set(n.lower() for n in lay['hidden'])
  labels = dict((t, (lay.get('labels') or {}).get(t) or t.capitalize()) for t in L.TABS)
  tools = {}
  for t in L.TABS:
    names = lay['tabs'][t]
    shown = [n for n in names if n.lower() not in hidden]
    tools[t] = [{'name': n, 'short': L.short_name(n, L._pool.home[n]), 'tab': t,
                 'hidden': n.lower() in hidden,
                 'first': not shown or n == shown[0] or n.lower() in hidden,
                 'last': not shown or n == shown[-1] or n.lower() in hidden}
                for n in names]
  return {'layouts': s.names(), 'active': s.data['active'], 'tabs': list(L.TABS),
          'labels': labels, 'tools': tools, 'view': s.data.get('view') or ''}


def _view():
  from gui import layout as L
  v = L.store().data.get('view') or ''
  return v if v in WIDTH else ''


def _write():
  from olexFunctions import OV
  from gui.db import style
  page_name = '%s.htm' % POP
  OV.write_to_olex(page_name, page(_state(), style.current()))
  return page_name


def is_open():
  try:
    import olx
    return olx.html.IsPopup(POP) == 'true'
  except Exception as err:
    _report("is the window open", err)
    return False


def refresh():
  """After a change: draw the window again, if it is open."""
  if not is_open():
    return
  try:
    import olx
    _write()
    olx.html.Update(POP)
  except Exception as err:
    _report("could not redraw", err)


def editor():
  """spy.gui.layout.editor(): open the window."""
  import olx
  import gui
  from olexFunctions import OV
  from gui.theme import scale
  s = scale.current()
  w, h = int(WIDTH[_view()] * s), int((820 if _view() else 900) * s)
  try:
    size = olx.GetWindowSize().split(',')
    w = min(w, int(size[2]) - 40)
    h = min(h, int(size[3]) - 40)
  except (ValueError, IndexError) as err:
    print("Layout editor: Olex2 window size not read: %s" % err)
  x, y = gui.GetBoxPosition(w, h)
  page_name = _write()
  olx.Popup(POP, page_name, b="tc", t="Tab layouts", w=w, h=h, x=x, y=y)
  OV.SetPopBorder(POP, 0)


def view(which='list'):
  """spy.gui.layout.view(list|columns): switch how the editor shows the tabs
  (remembered in gui_layouts.json) and open it again at the matching width."""
  from gui import layout as L
  which = (which or '').strip().lower()
  which = COLUMNS if which in (COLUMNS, 'side', 'side by side') else ''
  s = L.store()
  if (s.data.get('view') or '') != which:
    s.data['view'] = which
    s.save()
  if is_open():   # a new size needs a new window
    import olx
    olx.html.Hide(POP)
  editor()


try:
  import olex as _olex_mod
except ImportError:   # tests
  _olex_mod = None

if _olex_mod is not None:
  _olex_mod.registerFunction(editor, False, 'gui.layout')
  _olex_mod.registerFunction(view, False, 'gui.layout')
