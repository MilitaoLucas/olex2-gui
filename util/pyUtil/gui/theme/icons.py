"""The icon set of the theme: classic (etc/gui/images/src/icons.png) or flat.

user.icon_set = classic|flat.  The flat icons are drawn as SVG in
etc/gui/images/src/icons/, built into icons_flat.png (build_icons.py in the DevTools plugin;
a theme package may carry its own icons_flat.png, see sprite_path()) and
painted here in the skin colours (flaticons.py, gui.icons.* in gui.params).
Anything the flat set has not drawn yet comes from the classic set.

PilTools keeps the classic drawing and asks this module at four places:
  load()                          open_icon_source: read the sheet and palette
  toolbar_cell(key)               icon_items: the flat cell, or None for classic
  toolbar_border(border, state)   icon_items: the frame round an icon
  make_action_and_player_images() end of make_icon_items
  make_fb_images(fresh=True)      end of make_images_from_fb_png
"""
import io
import os

import olex
import OlexVFS
from olexFunctions import OV
from PIL import Image

from . import flaticons

SETS = ('classic', 'flat')
# toolbar names that share one flat drawing
ALIASES = {'mask_same': 'mask', 'mask_ok': 'mask'}
# toolbar names whose colour carries a state, as role overrides: the solvent
# mask button is red while the formula ignores the masked content
# (gui.tools, toolbar-mask_same) and green when it is fine (toolbar-mask_ok).
# The classic set tints these with PilTools 'colourise'; a flat icon is
# painted in the colour instead (tinted() tells icon_items to skip that).
TINTS = {
  'mask_same': {'ink': 'red', 'acc': 'red', 'sec': 'red'},
  'mask_ok': {'ink': 'green', 'acc': 'green', 'sec': 'green'},
}

_sheet = None    # flaticons.IconSheet, or None with the classic set
_palette = None


def current():
  return OV.GetParam('user.icon_set', 'classic')


SPRITE = 'icons_flat.png'


def core_sprite_path():
  return os.path.join(OV.BaseDir(), 'etc', 'gui', 'images', 'src', SPRITE)


def theme_sprite_path():
  """icons_flat.png in the folder of the theme in use, or None.  A theme
  package may bring its own flat icons (same cells as the core sheet, built
  with build_icons.py --theme); without one the core sheet is used."""
  from . import themes
  name, _ = themes.current()
  if not name:
    return None
  entry = themes.find(themes.available(), name)
  if not entry or entry['kind'] != 'package':
    return None
  path = os.path.join(entry['dir'], SPRITE)
  return path if os.path.isfile(path) else None


def sprite_path():
  """The flat sheet to paint: the theme's own, else the core one."""
  return theme_sprite_path() or core_sprite_path()


def load():
  """Read the flat sheet and paint palette for the current set and skin."""
  global _sheet, _palette
  _sheet = _palette = None
  _mark_weights.clear()
  if current() != 'flat':
    return
  path = sprite_path()
  if not os.path.exists(path):
    print("Flat icon set not found (%s), using the classic icons" % path)
    return
  _sheet = flaticons.IconSheet(path)
  _palette = flaticons.palette_from_params(OV.GuiParams())


def flat_icon(key, state='off', size=None):
  """The flat icon 'key' as RGBA, or None if the flat set is off or lacks it."""
  overrides = dict(flaticons.STATE_OVERRIDES.get(state) or {})
  overrides.update(TINTS.get(key, {}))
  key = ALIASES.get(key, key)
  if not (_sheet and _sheet.has(key)):
    return None
  im = _sheet.icon(key, _palette, overrides)
  if size:
    im = im.resize(size, Image.LANCZOS)
  return im


def toolbar_cell(key):
  """64 px cell for PilTools.icon_items, or None to use the classic one."""
  return flat_icon(key) if key else None


def tinted(key):
  """True if the flat cell for 'key' already carries its state colour."""
  return key in TINTS and bool(_sheet) and _sheet.has(ALIASES.get(key, key))


def toolbar_border(border, state):
  """With the flat set and gui.icons.border off, the frame only shows the state."""
  if border and _sheet and not OV.GetParam('gui.icons.border', True):
    return state in ('hover', 'on', 'highlight', 'hoveron')
  return border


def make_action_and_player_images():
  """action-<which>_<state>.png (gui.images.get_action_button_html) and
  player-<which>.png (crystal image player) in the VFS, from the current set."""
  base = OV.BaseDir()
  action_dir = OV.GetParam("gui.GuiImages.action") or "%s/etc/gui/images/action" % base
  for which in ('up', 'down', 'delete', 'edit'):
    for state in ('off', 'on', 'hover'):
      im = flat_icon(which, state, size=(64, 64))
      if im is None:
        # the buttons show transparent pixels white: put the icon on the panel colour
        im = Image.open("%s/%s_%s.png" % (action_dir, which, state)).convert('RGBA')
        bg = Image.new('RGBA', im.size, OV.GetParam('gui.html.table_bg_colour').hexadecimal)
        im = Image.alpha_composite(bg, im).convert('RGB')
      OlexVFS.save_image_to_olex(im, "action-%s_%s.png" % (which, state), 2)
  size = int(OV.GetParam('gui.skin.icon_size'))
  for which in ('back', 'forward', 'play', 'stop'):
    im = flat_icon('player-%s' % which, size=(size, size))
    if im is None:
      im = Image.open("%s/etc/gui/images/player/%s.png" % (base, which))
    OlexVFS.save_image_to_olex(im, "player-%s.png" % which, 2)


# icons PilTools.make_images_from_fb_png cuts from images.png: VFS name -> flat
# icon.  With the flat set they are replaced at the size the classic one has,
# on its background if that is opaque; the classic image is kept to go back.
FB_IMAGES = {
  'next.png': 'circle-arrow-right', 'right.png': 'circle-arrow-right',
  'previous.png': 'circle-arrow-left',
  'up.png': 'circle-arrow-up', 'up_raw.png': 'circle-arrow-up',
  'down.png': 'circle-arrow-down', 'down_raw.png': 'circle-arrow-down',
  'delete.png': 'delete', 'delete_small.png': 'delete',
  'settings_small.png': 'settings',
  'warning.png': 'warning', 'warning_big.png': 'warning',
  'info_tiny.png': 'info',
}
_classic_fb = {}  # VFS name -> PNG bytes of the classic image
_mark_weights = {}  # flat icon key -> role coverages


def mark_layers(name):
  """The open/close mark (up_raw.png, down_raw.png) in two layers, so the
  ring and the arrow can be painted apart (ImageTools.create_arrows):
  {'ring': L, 'arrow': L, 'ring_colour': rgba, 'arrow_colour': rgba},
  coverages at the size of the drawing.  The classic mark (one white glyph)
  is split at a radius: the ring outside, the arrow inside; both sets are
  painted in the flat palette of the skin.  None if there is no mark."""
  key = FB_IMAGES.get(name)
  if not key:
    return None
  if current() == 'flat' and _sheet is None:
    load()
  if _sheet and _palette and _sheet.has(key):
    if key not in _mark_weights:
      _mark_weights[key] = flaticons.role_weights(_sheet.cell(key))
    w = _mark_weights[key]
    return {'ring': w['ink'], 'arrow': w['sec'],
            'ring_colour': _palette['ink'], 'arrow_colour': _palette['sec']}
  data = OlexVFS.read_from_olex(name)
  if not data:
    return None
  split = classic_mark_split(Image.open(io.BytesIO(bytes(data))))
  if split is None:
    return None
  palette = _palette or flaticons.palette_from_params(OV.GuiParams())
  ring, arrow = split
  return {'ring': ring, 'arrow': arrow,
          'ring_colour': palette['ink'], 'arrow_colour': palette['sec']}


def classic_mark_split(im, inner=0.72):
  """(ring, arrow) coverages of a round classic mark: its alpha outside and
  inside a circle of 'inner' times its radius.  None if it is empty."""
  from PIL import ImageChops, ImageDraw
  alpha = im.convert('RGBA').split()[3]
  box = alpha.point(lambda v: 255 if v > 128 else 0).getbbox()
  if not box:
    return None
  big = 4
  w, h = alpha.size
  cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
  r = max(box[2] - box[0], box[3] - box[1]) / 2.0 * inner
  mask = Image.new('L', (w * big, h * big), 0)
  ImageDraw.Draw(mask).ellipse(((cx - r) * big, (cy - r) * big, (cx + r) * big, (cy + r) * big), fill=255)
  mask = mask.resize((w, h), Image.LANCZOS)
  arrow = ImageChops.multiply(alpha, mask)
  return ImageChops.subtract(alpha, arrow), arrow


def _fit(icon, size, bg):
  """The square icon, as large as fits, centred on a size canvas."""
  w, h = size
  side = max(1, min(w, h))
  im = icon.resize((side, side), Image.LANCZOS)
  out = Image.new('RGBA', size, bg or (0, 0, 0, 0))
  out.alpha_composite(im, ((w - side) // 2, (h - side) // 2))
  return out


def classic_copies(copies=None):
  """The classic images kept by make_fb_images; given: use these.  They belong
  to the images of a look (gui/theme/imagecache.py)."""
  if copies is not None:
    _classic_fb.clear()
    _classic_fb.update(copies)
  return dict(_classic_fb)


def make_fb_images(fresh=False):
  """Put the flat drawings in place of the images.png icons (FB_IMAGES), or
  the classic ones back.  fresh: PilTools has just made the classic images
  (skin change), so keep those as the classic copies."""
  if fresh:
    _classic_fb.clear()
  if current() == 'flat' and _sheet is None:
    load()
  for name, key in FB_IMAGES.items():
    if name not in _classic_fb:
      data = OlexVFS.read_from_olex(name)
      if not data:
        continue  # not made in this Olex2 (yet)
      _classic_fb[name] = bytes(data)
    classic = Image.open(io.BytesIO(_classic_fb[name])).convert('RGBA')
    icon = flat_icon(key)
    if icon is None:
      OlexVFS.save_image_to_olex(classic, name, 2)
      continue
    corner = classic.getpixel((0, 0))
    bg = corner if corner[3] == 255 else None
    OlexVFS.save_image_to_olex(_fit(icon, classic.size, bg), name, 2)


def rebuild():
  """Redraw the toolbar, action and player icons after a set or colour change."""
  from PilTools import TI
  TI.params = OV.GuiParams()
  TI.basedir = OV.BaseDir()
  TI.no_need_to_refresh_image_type.pop('icons', None)
  from gui.theme import imagecache
  load()  # the icon colours, also when nothing is drawn
  imagecache.drawn('icons', TI.make_icon_items)
  make_fb_images()
  olex.m('html.Update')


def set_icon_set(name=''):
  """spy.gui.theme.set_icon_set([classic|flat]): switch the toolbar and button
  icons; without an argument it toggles.  Kept in user.icon_set (the user scope
  survives a skin change, which resets the gui scope)."""
  if not name:
    name = 'flat' if current() == 'classic' else 'classic'
  if name not in SETS:
    print("Unknown icon set '%s': use 'classic' or 'flat'" % name)
    return
  OV.SetParam('user.icon_set', name)
  olex.m('spy.SaveUserParams()')
  rebuild()
  print("Icon set: %s" % name)
