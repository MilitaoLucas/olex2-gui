"""gui/lanes: the History Lanes panel (Work tab, etc/gui/history-lanes.htm).

One lane per way of refining (IAM / NoSpherA2 level, Kinematic / N-Beam, mask), under its solution and, when
the History holds more than one, its data set. One square per refinement, coloured by its R1; a click goes back
to it. The sorting is PyToolLib/history_lanes.py, which also says what "faded" means. Notes: README.md

  spy.gui.lanes.html()               the picture and its map
  spy.gui.lanes.toggle(what)         open / fold a solution, a lane, or the older solutions
  spy.gui.lanes.revert(entry)        go back to an entry
  spy.gui.lanes.colours(range)       0: fixed R1 limits; 1: green is the best R1, red 1 % above it
  spy.gui.lanes.click_shows(yes)     a click on a square shows its details instead of going back to it
  spy.gui.lanes.show(entry)          the details of an entry, below the lanes
  spy.gui.lanes.keep()               name and star the current entry, or take the star away
  spy.gui.lanes.has_history(), current_text()
"""
import os
import time

import olx
import OlexVFS
from olexFunctions import OV

import history_lanes
from gui import toolphil

IMAGE, MAP = 'history_lanes.png', 'history_lanes_map'
OLDER_SHOWN = 4        # solutions besides the open one, before "n older"
RANGES = (0, 5, 1, 0.2)   # offered in the colour line; 0 is the fixed limits
_info = {}             # entry name -> entry_info; entries never change
_sets = {}             # the stored sets of reflections -> history_lanes.data_sets of them
_runs = {'key': None, 'found': []}   # the NoSpherA2 runs of the structure
_state = {'of': None, 'open': {}, 'show': None}   # what the user opened or folded, for the History shown


def _tree():
  import History
  return History.tree


def has_history():
  t = _tree()
  return bool(t and t.active_node is not None and len(t.link_table) > 1)


def _info_of(node):
  key = (node.name, bool(getattr(node, 'tsc', None)))
  if key not in _info:
    _info[key] = history_lanes.entry_info(node)
  return _info[key]


def _is_open(what, default):
  return _state['open'].get(what, default)


def toggle(what):
  what = str(what)
  _state['open'][what] = not _state['open'].get(what, _state['shown'].get(what, False))
  OV.UpdateHtml()


def colours(span):
  toolphil.set('lanes', 'colour_range', float(span))
  OV.UpdateHtml()


def click_shows(yes):
  toolphil.set('lanes', 'click_shows', OV.get_bool_from_any(yes))
  _state['show'] = None
  OV.UpdateHtml()


def show(name):
  _state['show'] = None if _state['show'] == str(name) else str(name)
  OV.UpdateHtml()


def _found_runs():
  """The NoSpherA2 runs in the folder of the structure (nsa2_runs.scan), read again only when they changed."""
  runs, folder, name = history_lanes.nsa2_runs(), OV.FilePath(), OV.FileName()
  if runs is None or not folder or not name or not os.path.isdir(folder):
    return []
  def stamp(p):
    return (os.path.getmtime(p), os.path.getsize(p)) if os.path.exists(p) else None
  key = (folder, name, stamp(runs.history_root(folder))) + tuple(
    stamp(os.path.join(folder, name + e)) for e in runs.TABLE_ENDINGS)
  if key != _runs['key']:
    _runs.update(key=key, found=runs.scan(folder, name))
  return _runs['found']


def revert(name):
  from History import hist
  hist.revert_history(str(name))
  OV.UpdateHtml()


def keep():
  """Name and star the current entry; a second time takes the star (not the name) away."""
  from History import hist
  t = _tree()
  node = t.active_node if t else None
  if node is None:
    return
  if getattr(node, 'kept', False):
    node.kept = False
  else:
    label = OV.GetUserInput(1, "Keep this entry as", node.label or OV.describe_refinement())
    if not label or not label.strip():
      return
    node.label, node.kept = label.strip(), True
  hist.saveHistory()
  OV.UpdateHtml()


def _pct(r1):
  return '-' if r1 is None else '%.2f' % (r1 * 100)


def current_text():
  t = _tree()
  node = t.active_node if t else None
  if node is None:
    return ''
  text = node.label or history_lanes.lane_label(_info_of(node))
  solver = history_lanes.solved_by(node) if node.is_solution else ''
  if solver:
    text += ': ' + solver
  if getattr(node, 'kept', False):
    text = 'Kept: <b>%s</b>' % text
  r1 = history_lanes._float(node.R1)
  return text if r1 is None else '%s&nbsp; R1 %s%%' % (text, _pct(r1))


def _data_sets(tree):
  key = tuple(sorted(tree.hklFiles))
  if len(key) < 2:   # nothing to compare, and no heading that needs a number
    return {}, {}
  if key not in _sets:
    _sets.clear()
    _sets[key] = history_lanes.data_sets(tree.hklFiles)
  return _sets[key]


# ------------------------------------------------------------------------------------------- drawing

def _rgb(name, default):
  c = OV.GetParam(name)
  return tuple(getattr(c, 'rgb', default))


def _mix(a, b, share):
  return tuple(int(round(x * share + y * (1 - share))) for x, y in zip(a, b))


def _font(size, bold=False):
  from PIL import ImageFont
  path = os.path.join(OV.BaseDir(), 'etc', 'gui', 'fonts', 'VeraBd.ttf' if bold else 'Vera.ttf')
  try:
    return ImageFont.truetype(path, size)
  except (IOError, OSError):
    return ImageFont.load_default()


def _tw(draw, text, font):
  if hasattr(draw, 'textbbox'):   # Pillow 7 has none
    return draw.textbbox((0, 0), text, font=font)[2]
  return font.getsize(text)[0]


def _fit(draw, text, font, w):
  if _tw(draw, text, font) <= w:
    return text
  while text and _tw(draw, text + '...', font) > w:
    text = text[:-1]
  return text + '...'


def _thresholds(electrons):
  scope = 'user.diagnostics%s.refinement.R1.grade%%d' % ('_ed' if electrons else '')
  return [float(OV.GetParam(scope % i)) for i in (1, 2, 3)]


def _grade(r1, limits):
  """0 best ... 3 worst, as the R1 box of the refinement indicators."""
  return sum(1 for l in limits if r1 > l)


def _loop_tip(lane, loop, opened):
  a, b, what = loop
  r = [_pct(lane['entries'][i]['R1']) for i in (a - 1, b, b + 1)]
  return '%s tried in %d refinement%s: R1 %s to %s%%, after taking it off %s%% - click: %s' % (
    what, b - a + 1, '' if a == b else 's', r[0], r[1], r[2], 'fold' if opened else 'show')


def _when(node):
  t = getattr(node, 'time', None)
  return time.strftime('%Y-%m-%d %H:%M', time.localtime(t)) if t else ''


def _compare_tip(r):
  run, tip = r['run'], [r['lane']['label']]
  if run is None:
    tip.append('its run is no longer in the NoSpherA2 history')
  if r['energy'] is not None:
    tip.append('E = %.6f Eh' % r['energy'])
  if r['delta_kj']:
    tip.append('%.1f kJ/mol above the lowest' % r['delta_kj'])
  if not r['geometry']:
    tip.append('for another geometry than the lowest: do not compare these energies, calculate both for one model')
  if r['energy'] is not None and r['delta_kj'] is None:
    tip.append('nothing to compare it with (same method, basis set and charge)')
  if r['gap'] is not None:
    tip.append('HOMO-LUMO gap %.3f eV; pTB gives no energy, a small gap hints at a wrong spin state' % r['gap'])
  if r['s2'] is not None:
    tip.append('S2 is %.3f, %.3f expected%s' % (r['s2'], r['s2_ideal'], '' if r['spin_ok'] else
                                                ': not a clean spin state'))
  return ' - '.join(tip)


def _details(e, row):
  """[(what, value)] of one entry. e: from history_lanes.build; row: its line of wavefunctions(), or None."""
  node, i = e['node'], e['info']
  f = history_lanes.res_facts(history_lanes._text(getattr(node, 'res', None)))
  pct = lambda v: '-' if v is None else '%.2f%%' % (v * 100)
  join = lambda *bits: ', '.join(b for b in bits if b)
  out = [('Refinement', join(node.label or '', history_lanes.lane_label(i), i['program'], _when(node))),
         ('R values', join('R1 ' + pct(e['R1']), 'wR2 ' + pct(e['wR2']),
                           'R1 all ' + pct(history_lanes._float(f['R1_all'])) if 'R1_all' in f else '',
                           'GooF ' + f['GOOF'] if 'GOOF' in f else ''))]
  if 'Peak' in f:
    out.append(('Peak / hole', join('%s / %s' % (f['Peak'], f.get('Hole', '-')),
                                    'max shift ' + f['Shift_max'] if 'Shift_max' in f else '')))
  if 'Parameters' in f:
    out.append(('Parameters', join('%s for %s reflections' % (f['Parameters'], f.get('Reflections_all', '?')),
                                   'Flack ' + f['Flack'] if 'Flack' in f else '')))
  out.append(('Model', join(i['space_group'], i['extras'], i['beams'] + ' beams' if i['beams'] else '')))
  if row and row['run']:
    r = row['run']
    out.append(('Wavefunction', join('E %.6f Eh' % row['energy'] if row['energy'] is not None else '',
                                     '%+.1f kJ/mol' % row['delta_kj'] if row['delta_kj'] is not None else '',
                                     'gap %.3f eV' % row['gap'] if row['gap'] is not None else '',
                                     'S2 %.3f (%.3f expected)' % (row['s2'], row['s2_ideal'])
                                     if row['s2'] is not None and row['s2_ideal'] is not None else '',
                                     r['nbf'] + ' basis functions' if r.get('nbf') else '')
                or 'nothing about energy in its log'))
  elif i['nsa2']:
    out.append(('Wavefunction', 'its run is no longer in the NoSpherA2 history'))
  return out


def _entry_tip(e):
  node, i = e['node'], e['info']
  tip = [node.label] if node.label else []
  tip.append('R1 %s%%' % _pct(e['R1']) + ('' if e['wR2'] is None else ', wR2 %s%%' % _pct(e['wR2'])))
  tip.append(i['program'])
  if i['beams']:
    tip.append('%s beams' % i['beams'])
  if i['ed'].startswith('N-Beam-'):
    tip.append(i['ed'])
  tip.append(i['extras'])
  if _when(node):
    tip.append(_when(node))
  if e['faded']:
    tip.append('left: later entries of this lane were not made from it')
  tip.append('the current entry' if e['active'] else 'click: show details' if OV.GetParam('user.lanes.click_shows', False)
             else 'click: go back to it')
  return ' - '.join(tip)


class _Painter(object):
  """Draws the rows from top to bottom; keeps the areas to click."""

  def __init__(self, width, scale):
    from PIL import Image, ImageDraw
    self.Image, self.ImageDraw = Image, ImageDraw
    self.w, self.k = width, scale
    self.bg = _rgb('gui.html.table_bg_colour', (255, 255, 255))
    self.fg = _rgb('gui.html.font_colour', (0, 0, 0))
    self.dim = _mix(self.fg, self.bg, 0.6)
    self.hl = _rgb('gui.html.highlight_colour', (255, 165, 0))
    self.grades = [_rgb('gui.skin.diagnostics.colour_grade%d' % i, d) for i, d in
                   ((1, (40, 150, 60)), (2, (150, 180, 40)), (3, (230, 150, 30)), (4, (200, 40, 30)))]
    self.font, self.bold = _font(self.px(10)), _font(self.px(10), True)
    self.span, self.best = float(OV.GetParam('user.lanes.colour_range', 0) or 0), None
    self.shows = OV.GetParam('user.lanes.click_shows', False) is True
    self.y, self.todo, self.areas = self.px(2), [], []
    self.probe = ImageDraw.Draw(Image.new('RGB', (4, 4)))

  def colour(self, r1, limits):
    """By the fixed limits, or (colour_range) by how far R1 is above the best of its solution."""
    if r1 is None:
      return self.dim
    if not self.span or self.best is None:
      return self.grades[_grade(r1, limits)]
    return self.shade((r1 - self.best) * 100 / self.span)

  def shade(self, t):
    t = min(max(t, 0.0), 1.0) * 3
    i = min(int(t), 2)
    return _mix(self.grades[i + 1], self.grades[i], t - i)

  def chips(self, title, items):
    """A line 'title [a] [b]' to choose from: items (label, chosen, href, tip). Returns where it ends."""
    y, s = self.y, self.px(12)
    self.text(self.px(2), title, dim=True)
    x = self.px(2) + _tw(self.probe, 'Colours', self.font) + self.px(8)
    for label, on, href, tip in items:
      w = _tw(self.probe, label, self.font) + self.px(8)
      box = [x, y, x + w, y + s + self.px(1)]
      self.todo.append(lambda d, box=box, on=on: d.rectangle(box, outline=self.hl if on else self.dim))
      self.text(x + self.px(4), label, dim=not on)
      self.area(box, href, tip)
      x += w + self.px(4)
    return x

  def wavefunctions(self, rows, indent):
    """The table that puts the spin states and levels of theory side by side."""
    heads = ('R1', 'wR2', 'kJ/mol', 'gap eV', 'S2')
    ends = [self.w - self.px(4 + 48 * i) for i in range(len(heads) - 1, -1, -1)]
    for x, h in zip(ends, heads):
      self.text(x, h, dim=True, right=True)
    self.line('Compare', indent=indent, dim=True)

    best = {k: min([r['entry'][k] for r in rows if r['entry'][k] is not None] or [None]) for k in ('R1', 'wR2')}
    bad = self.grades[3]
    for r in rows:
      e, y = r['entry'], self.y
      cells = [('%.3f' % (e[k] * 100) if e[k] is not None else '-', len(rows) > 1 and e[k] == best[k], None)
               for k in ('R1', 'wR2')]
      cells.append(('-', False, None) if r['delta_kj'] is None else
                   ('lowest', True, None) if r['delta_kj'] == 0 else
                   ('%s+%.0f' % ('' if r['geometry'] else '~', r['delta_kj']), False, None if r['geometry'] else bad))
      cells.append(('-' if r['gap'] is None else '%.2f' % r['gap'], False, None))
      cells.append(('-' if r['s2'] is None else '%.2f' % r['s2'], False, bad if r['spin_ok'] is False else None))
      for x, (text, bold, colour) in zip(ends, cells):
        font = self.bold if bold else self.font
        x -= _tw(self.probe, text, font)
        self.todo.append(lambda d, x=x, y=y, text=text, font=font, colour=colour:
                         d.text((x, y), text, font=font, fill=colour or self.fg))
      name = history_lanes.level_text(e['info']['nsa2'])
      end = ends[0] - self.px(44)
      x = self.px(2 + indent)
      self.text(x, _fit(self.probe, name, self.font, end - x), bold=False)
      self.area((0, y, self.w, y + self.px(15)), self.href(e['node'].name), _compare_tip(r))
      self.y += self.px(15)
    self.y += self.px(4)

  def href(self, name):
    return 'spy.gui.lanes.%s(%s)' % ('show' if self.shows else 'revert', name)

  def details(self, lines, name):
    """The small dashboard of one entry: (what, value) lines, and a chip to load it."""
    self.y += self.px(2)
    y = self.y
    self.todo.append(lambda d: d.line([0, y, self.w, y], fill=self.dim))
    self.y += self.px(4)
    for what, value in lines:
      x = self.px(2 + 84)
      self.text(self.px(2), what, dim=True)
      self.text(x, _fit(self.probe, value, self.font, self.w - x - self.px(4)))
      self.area((0, self.y, self.w, self.y + self.px(15)), 'spy.gui.lanes.show(%s)' % name, value)
      self.y += self.px(15)
    self.y += self.px(2)
    self.chips('', [('load it', True, 'spy.gui.lanes.revert(%s)' % name, 'go back to this refinement'),
                    ('close', False, 'spy.gui.lanes.show(%s)' % name, 'close the details')])
    self.y += self.px(18)

  def legend(self, limits):
    """The last line: which colours, to click, and what they mean."""
    self.y += self.px(4)
    self.chips('Click', [('loads', not self.shows, 'spy.gui.lanes.click_shows(False)',
                          'a click on a square goes back to that refinement'),
                         ('shows', self.shows, 'spy.gui.lanes.click_shows(True)',
                          'a click on a square shows its details; the model stays as it is')])
    self.y += self.px(17)
    y, s = self.y, self.px(12)
    x = self.chips('Colours', [
      ('+%g%%' % r if r else 'fixed', r == self.span, 'spy.gui.lanes.colours(%g)' % r,
       'green is the best R1 of the solution, red is %g%% above it' % r if r else
       'the fixed R1 limits of the refinement indicators')
      for r in sorted(set(RANGES) | {self.span}, key=lambda v: (v > 0, -v))])
    ends = ('best', '+%g%%' % self.span) if self.span else ('R1 %g' % (limits[0] * 100), '%g%%' % (limits[2] * 100))
    x1 = self.text(self.w - self.px(4), ends[1], dim=True, right=True) - self.px(4)
    x0 = x1 - self.px(48)
    if x0 - self.px(6) - _tw(self.probe, ends[0], self.font) > x:
      self.text(x0 - self.px(4), ends[0], dim=True, right=True)

    def bar(d):
      for i in range(x0, x1):
        t = (i - x0) / float(x1 - x0)
        d.line([i, y + 2, i, y + s], fill=self.shade(t) if self.span else self.grades[min(int(t * 4), 3)])
    if x0 > x:
      self.todo.append(bar)
    self.y += s + self.px(6)

  def px(self, n):
    return int(round(n * self.k))

  def text(self, x, text, bold=False, dim=False, right=False):
    font = self.bold if bold else self.font
    if right:
      x -= _tw(self.probe, text, font)
    y, fill = self.y, self.dim if dim else self.fg
    self.todo.append(lambda d: d.text((x, y), text, font=font, fill=fill))
    return x

  def area(self, box, href, tip):
    self.areas.append(tuple(int(v) for v in box) + (href, tip))

  def line(self, left, right='', indent=0, bold=False, dim=False, fold=None, href=None, tip=''):
    """A line of text: left (cut to fit), right-aligned right; fold: True open, False folded."""
    h, x = self.px(15), self.px(2 + indent)
    if fold is not None:
      s, y = self.px(4), self.y + self.px(6)
      tri = ([(x, y - s // 2), (x + 2 * s, y - s // 2), (x + s, y + s)] if fold else
             [(x + s // 2, y - s), (x + s // 2, y + s), (x + s // 2 + s, y)])
      self.todo.append(lambda d: d.polygon(tri, fill=self.dim))
      x += self.px(12)
    end = self.text(self.w - self.px(4), right, dim=True, right=True) if right else self.w
    font = self.bold if bold else self.font
    self.text(x, _fit(self.probe, left, font, end - x - self.px(6)), bold=bold, dim=dim)
    if href:
      self.area((0, self.y, self.w, self.y + h), href, tip)
    self.y += h

  def squares(self, lane, limits, indent, opened, what):
    s, gap = self.px(12), self.px(3)
    x0 = self.px(2 + indent)
    per_row = max(4, (self.w - x0 - self.px(4)) // (s + gap))
    entries = self._items(lane)   # entries, and one item for a folded side loop
    more = 0
    if not opened and len(entries) > per_row:
      room = per_row - 3   # the pill takes the place of three
      more = len(entries) - room
      # the latest, and the current entry is never among the hidden ones
      hidden = entries[:more]
      entries = entries[more:]
      if any(e['active'] for e in hidden):
        entries = [next(e for e in hidden if e['active'])] + entries[1:]
    x, col = x0, 0
    if more or (opened and len(entries) > per_row):
      w = 3 * (s + gap) - gap
      label, box = ('+%d' % more if more else 'fold'), [x, self.y, x + w, self.y + s]
      tx = x + (w - _tw(self.probe, label, self.font)) // 2
      ty = self.y
      self.todo.append(lambda d: (d.rectangle(box, outline=self.dim),
                                  d.text((tx, ty), label, font=self.font, fill=self.dim)))
      self.area(box, 'spy.gui.lanes.toggle(%s)' % what,
                'show all %d entries' % len(lane['entries']) if more else 'show only the latest')
      x, col = x + w + gap, 3
    for e in entries:
      if col >= per_row:
        x, col = x0, 0
        self.y += s + gap
      if 'loop' in e:
        self._loop(x, s, e)
      else:
        self._square(x, s, e, limits)
      x, col = x + s + gap, col + 1
    self.y += s + self.px(6)

  @staticmethod
  def _items(lane):
    out, at = [], 0
    for loop in lane['loops']:
      a, b, what = loop
      entries = lane['entries'][a:b + 1]
      name = 'x' + entries[0]['node'].name
      opened = _is_open(name, any(e['active'] for e in entries))
      _state['shown'][name] = opened
      out += lane['entries'][at:a]
      out.append(dict(loop=what, name=name, opened=opened, active=False, tip=_loop_tip(lane, loop, opened)))
      out += entries if opened else []
      at = b + 1
    return out + lane['entries'][at:]

  def _loop(self, x, s, e):
    """The mark of a side loop: an empty square with E, A or D in it (more than one thing tried: +)."""
    letter, y = '+' if ' + ' in e['loop'] else e['loop'][0].upper(), self.y
    tx = x + (s + 1 - _tw(self.probe, letter, self.font)) // 2
    self.todo.append(lambda d: (d.rectangle([x, y, x + s, y + s], outline=self.fg if e['opened'] else self.dim),
                                d.text((tx, y), letter, font=self.font, fill=self.fg)))
    self.area((x, y, x + s, y + s), 'spy.gui.lanes.toggle(%s)' % e['name'], e['tip'])

  def start(self, node, r1, limits, indent, current, tip):
    """The one square of a solution itself; grey when the method gave no R1."""
    s = self.px(12)
    self._square(self.px(2 + indent), s, dict(node=node, R1=r1, faded=False, active=current,
                                              kept=bool(getattr(node, 'kept', False))), limits, tip)
    self.y += s + self.px(6)

  def _square(self, x, s, e, limits, tip=None):
    y = self.y
    colour = self.colour(e['R1'], limits)
    if e['faded']:
      colour = _mix(colour, self.bg, 0.3)
    b = self.px(2)

    def paint(d):
      d.rectangle([x, y, x + s, y + s], fill=colour)
      if e['active']:   # a ring around it, with a gap so that it shows on every colour
        d.rectangle([x - 1, y - 1, x + s + 1, y + s + 1], fill=self.hl)
        d.rectangle([x + b - 1, y + b - 1, x + s - b + 1, y + s - b + 1], fill=self.bg)
        d.rectangle([x + b, y + b, x + s - b, y + s - b], fill=colour)
      if e['node'].name == _state['show']:
        d.rectangle([x - 2, y - 2, x + s + 2, y + s + 2], outline=self.fg)
      if e['kept']:
        d.polygon(_star(x + s / 2.0, y + s / 2.0, s * 0.42), fill=(255, 255, 255), outline=(60, 60, 60))
    self.todo.append(paint)
    self.area((x, y, x + s, y + s), self.href(e['node'].name),
              tip or _entry_tip(e))

  def image(self):
    im = self.Image.new('RGB', (self.w, self.y + self.px(2)), self.bg)
    d = self.ImageDraw.Draw(im)
    for f in self.todo:
      f(d)
    return im


def _star(cx, cy, r):
  import math
  return [(cx + (r if i % 2 == 0 else r * 0.45) * math.sin(math.pi * i / 5),
           cy - (r if i % 2 == 0 else r * 0.45) * math.cos(math.pi * i / 5)) for i in range(10)]


def _draw_solution(p, tree, sol, limits, indent, di):
  name = sol['node'].name
  what = 's%d_%s' % (di, name)
  opened = _is_open(what, sol['active'])
  _state['shown'][what] = sol['active']
  left = sol['label'] + ('   ' + sol['space_group'] if sol['space_group'] else '')
  if opened:
    right = ''
  elif sol['count']:
    right = '%d entr%s   best %s' % (sol['count'], 'y' if sol['count'] == 1 else 'ies', _pct(sol['best']))
  else:
    r1 = history_lanes._float(sol['node'].R1)
    right = ', '.join(x for x in (history_lanes.solved_by(sol['node']), 'not refined') if x) if r1 is None else \
        '%s   R1 %s' % (history_lanes.solved_by(sol['node']), _pct(r1))
  p.line(left, right, indent, bold=sol['active'], fold=opened, href='spy.gui.lanes.toggle(%s)' % what,
         tip='%s - click: %s' % (sol['label'], 'fold' if opened else 'show its lanes'))
  if not opened:
    return
  p.best = sol['best']
  solver, current = history_lanes.solved_by(sol['node']), sol['node'] is tree.active_node
  r1, wr2 = history_lanes._float(sol['node'].R1), history_lanes._float(sol['node'].wR2)
  p.line('Solved with %s' % solver if solver else 'Start',
         'R1 %s' % _pct(r1) if r1 is not None else '' if sol['lanes'] else 'not refined yet', indent + 12, bold=current)
  tip = [sol['label'], solver, '' if r1 is None else 'R1 %s%%' % _pct(r1) +
         ('' if wr2 is None else ', wR2 %s%%' % _pct(wr2)), _when(sol['node']),
         'the current entry' if current else 'click: go back to it, before any refinement']
  p.start(sol['node'], r1, limits, indent + 12, current, ' - '.join(t for t in tip if t))
  for li, lane in enumerate(sol['lanes']):
    lw = 'l%d_%d_%s' % (di, li, name)
    p.line(lane['label'], 'best %s   last %s' % (_pct(lane['best']), _pct(lane['last'])), indent + 12,
           bold=lane['active'])
    p.squares(lane, limits, indent + 12, _is_open(lw, False), lw)
  if any(l['entries'][-1]['info']['nsa2'] for l in sol['lanes']):
    rows = history_lanes.wavefunctions(sol['lanes'], _found_runs())
    if len(rows) > 1:
      p.wavefunctions(rows, indent + 12)
  for lane in sol['lanes']:
    for e in lane['entries']:
      if e['node'].name == _state['show']:
        row = None
        if e['info']['nsa2']:
          row = history_lanes.wavefunctions([dict(lane, entries=[e])], _found_runs())[0]
        p.details(_details(e, row), e['node'].name)


def _available_width():
  w = int(OV.GetParam('gui.htmlpanelwidth')) - int(OV.GetParam('gui.htmlpanelwidth_margin_adjust'))
  return max(120, w - int(OV.GetParam('gui.html.table_firstcol_width')) - 12)


def _scale():
  from gui.theme import scale
  return float(scale.current())


def draw(tree, width, scale):
  """(picture, areas to click) of a History."""
  if _state['of'] != tree.name:
    _state.update(of=tree.name, open={}, show=None)
  _state['shown'] = {}
  p = _Painter(width, scale)
  goes_by, counts = _data_sets(tree)
  data = history_lanes.build(tree, _info_of, goes_by)
  electrons = _info_of(tree.active_node)['electrons']
  limits = _thresholds(electrons)
  many = len(data) > 1
  data = sorted(enumerate(data), key=lambda x: not x[1]['active'])   # the current data set first
  for di, ds in data:
    indent = 0
    if many:
      n = counts.get(ds['digest'], 0)
      p.line('Data set: %s' % (ds['name'] or 'unnamed'), '%d reflections' % n if n else '', bold=ds['active'])
      indent = 8
    # newest first; those never refined come last, then everything beyond a few behind "older"
    sols = sorted(reversed(ds['solutions']), key=lambda s: (not s['active'], not s['count']))
    what = 'o%d' % di
    n = len(sols) if _is_open(what, False) else (1 if ds['active'] else 0) + OLDER_SHOWN
    for sol in sols[:n]:
      _draw_solution(p, tree, sol, limits, indent, di)
    if len(sols) > (1 if ds['active'] else 0) + OLDER_SHOWN:
      opened = n == len(sols)
      p.line('show fewer' if opened else '%d more' % (len(sols) - n), '', indent, dim=True, fold=opened,
             href='spy.gui.lanes.toggle(%s)' % what, tip='solutions and branches of this data set')
    p.y += p.px(3)
  p.legend(limits)
  return p.image(), p.areas


def html():
  if not has_history():
    return ''
  im, areas = draw(_tree(), _available_width(), _scale())
  OlexVFS.save_image_to_olex(im, IMAGE, 1)
  out = ['<zimg border="0" src="%s" usemap="%s" width="%d" height="%d">' % ((IMAGE, MAP) + im.size),
         '<map name="%s">' % MAP]
  out += ['<area shape="rect" coords="%d,%d,%d,%d" href="%s" target="%s">'
          % (a[:5] + (a[5].replace('"', "'"),)) for a in areas]
  out.append('</map>')
  return '\n'.join(out)


toolphil.load(__file__, 'lanes')
for _f in (html, toggle, colours, click_shows, show, revert, keep, has_history, current_text):
  OV.registerFunction(_f, False, 'gui.lanes')
