"""gui/lanes: the History Lanes panel (Work tab, etc/gui/history-lanes.htm).

One lane per way of refining (IAM / NoSpherA2 level, Kinematic / N-Beam, mask), under its solution and, when
the History holds more than one, its data set. One square per refinement, coloured by its R1; a click goes back
to it. The sorting is PyToolLib/history_lanes.py, which also says what "faded" means. Notes: README.md

  spy.gui.lanes.html()               the picture and its map
  spy.gui.lanes.toggle(what)         open / fold a solution, a lane, or the older solutions
  spy.gui.lanes.revert(entry)        go back to an entry
  spy.gui.lanes.keep()               name and star the current entry, or take the star away
  spy.gui.lanes.has_history(), current_text()
"""
import os
import time

import olx
import OlexVFS
from olexFunctions import OV

import history_lanes

IMAGE, MAP = 'history_lanes.png', 'history_lanes_map'
OLDER_SHOWN = 4        # solutions besides the open one, before "n older"
_info = {}             # entry name -> entry_info; entries never change
_sets = {}             # the stored sets of reflections -> history_lanes.data_sets of them
_state = {'of': None, 'open': {}}   # what the user opened or folded, for the History shown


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


def _entry_tip(e):
  node, i = e['node'], e['info']
  tip = [node.label] if node.label else []
  tip.append('R1 %s%%' % _pct(e['R1']) + ('' if e['wR2'] is None else ', wR2 %s%%' % _pct(e['wR2'])))
  tip.append(i['program'])
  if i['beams']:
    tip.append('%s beams' % i['beams'])
  if i['ed'].startswith('N-Beam-'):
    tip.append(i['ed'])
  if getattr(node, 'time', None):
    tip.append(time.strftime('%Y-%m-%d %H:%M', time.localtime(node.time)))
  if e['faded']:
    tip.append('left: later entries of this lane were not made from it')
  tip.append('the current entry' if e['active'] else 'click: go back to it')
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
    self.y, self.todo, self.areas = self.px(2), [], []
    self.probe = ImageDraw.Draw(Image.new('RGB', (4, 4)))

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
    entries = lane['entries']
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
      self._square(x, s, e, limits)
      x, col = x + s + gap, col + 1
    self.y += s + self.px(6)

  def _square(self, x, s, e, limits):
    y = self.y
    colour = self.dim if e['R1'] is None else self.grades[_grade(e['R1'], limits)]
    if e['faded']:
      colour = _mix(colour, self.bg, 0.3)
    b = self.px(2)

    def paint(d):
      d.rectangle([x, y, x + s, y + s], fill=colour)
      if e['active']:   # a ring around it, with a gap so that it shows on every colour
        d.rectangle([x - 1, y - 1, x + s + 1, y + s + 1], fill=self.hl)
        d.rectangle([x + b - 1, y + b - 1, x + s - b + 1, y + s - b + 1], fill=self.bg)
        d.rectangle([x + b, y + b, x + s - b, y + s - b], fill=colour)
      if e['kept']:
        d.polygon(_star(x + s / 2.0, y + s / 2.0, s * 0.42), fill=(255, 255, 255), outline=(60, 60, 60))
    self.todo.append(paint)
    self.area((x, y, x + s, y + s), 'spy.gui.lanes.revert(%s)' % e['node'].name, _entry_tip(e))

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


def _draw_solution(p, sol, limits, indent, di):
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
    right = 'not refined'
  p.line(left, right, indent, bold=sol['active'], fold=opened, href='spy.gui.lanes.toggle(%s)' % what,
         tip='%s - click: %s' % (sol['label'], 'fold' if opened else 'show its lanes'))
  if not opened:
    return
  p.line('go back to the start of %s' % sol['label'], '', indent + 12, dim=True,
         href='spy.gui.lanes.revert(%s)' % name, tip='click: the model before any refinement of this branch')
  for li, lane in enumerate(sol['lanes']):
    lw = 'l%d_%d_%s' % (di, li, name)
    p.line(lane['label'], 'best %s   last %s' % (_pct(lane['best']), _pct(lane['last'])), indent + 12,
           bold=lane['active'])
    p.squares(lane, limits, indent + 12, _is_open(lw, False), lw)


def _available_width():
  w = int(OV.GetParam('gui.htmlpanelwidth')) - int(OV.GetParam('gui.htmlpanelwidth_margin_adjust'))
  return max(120, w - int(OV.GetParam('gui.html.table_firstcol_width')) - 12)


def _scale():
  from gui.theme import scale
  return float(scale.current())


def draw(tree, width, scale):
  """(picture, areas to click) of a History."""
  if _state['of'] != tree.name:
    _state.update(of=tree.name, open={})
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
      _draw_solution(p, sol, limits, indent, di)
    if len(sols) > (1 if ds['active'] else 0) + OLDER_SHOWN:
      opened = n == len(sols)
      p.line('show fewer' if opened else '%d more' % (len(sols) - n), '', indent, dim=True, fold=opened,
             href='spy.gui.lanes.toggle(%s)' % what, tip='solutions and branches of this data set')
    p.y += p.px(3)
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


for _f in (html, toggle, revert, keep, has_history, current_text):
  OV.registerFunction(_f, False, 'gui.lanes')
