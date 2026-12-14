"""Save the look on screen into a theme Olex2 ships.

The light look of the shipped default theme Olex2 (also the designer's start,
nothing laid over the skin) is gui.params as it is: its values ARE that look.
So saving it writes the changed values into gui.params; its dark look and the
other shipped themes keep theirs in etc/themes/<name>/theme.json.  Olex2
evolves; Classic, the original look, does not: before gui.params changes,
freeze_classic() writes the values it had into Classic's theme.json, so
Classic still shows what it always showed.

Where it goes: only in a dev checkout (BaseDir has .svn), into the shipped
files themselves, so the change shows in svn diff and is committed with Olex2.
An installed Olex2 does not save into a shipped theme: a copy in Olex2Data/themes
would hide every later update of it (removed 2026-12-13); Save as... makes a
theme of the user's own.

Fonts are saved like every other value, and their files go with the theme
(fontpack.py): into the theme's fonts/ folder, or into etc/gui/fonts for the
look that is gui.params.  A font whose licence does not allow passing it on
stays on this computer: the theme still names it, and the console says which
fonts other computers need installed.  spy.gui.theme.save_shipped([light|dark]).
"""
import json
import os
import re
import shutil
import sys

DEFAULT = 'Olex2'  # the shipped default theme: its light look is gui.params
CLASSIC = DEFAULT  # older callers (ThemeBuilder before 2026-12-13) meant the default
ORIGINAL = 'Classic'  # the original look, kept as it was
GUI_PARAMS = 'gui.params'


def _report(what, err):
  print("Theme: could not %s: %s" % (what, err))
  if hasattr(sys, '_wing_debugger'):
    raise err


# --- gui.params, edited in place ----------------------------------------------

_PARAM = re.compile(r'^(\s*)([A-Za-z0-9_]+)(\s*=\s*)(.*?)(\s*)$')
_SCOPE = re.compile(r'^([A-Za-z0-9_]*)\s*\{$')
_NAME = re.compile(r'^[A-Za-z0-9_]+$')
_BARE = re.compile(r'^[#\w.+\-]+$')


def phil_value(value):
  """A value as gui.params writes it: colours and words bare, the rest quoted."""
  if value is None:
    return 'None'
  if isinstance(value, bool):
    return 'True' if value else 'False'
  if isinstance(value, (int, float)):
    return str(value)
  if isinstance(value, (list, tuple)):
    return ' '.join(phil_value(v) for v in value)
  text = str(value)
  if _BARE.match(text):
    return text
  return ('"%s"' % text) if "'" in text else ("'%s'" % text)


def _parse(text):
  """A phil value as Python: None, True/False, a number, else the text."""
  text = text.strip()
  if len(text) > 1 and text[0] == text[-1] and text[0] in '\'"':
    return text[1:-1]
  if text == 'None':
    return None
  if text in ('True', 'False'):
    return text == 'True'
  for kind in (int, float):
    try:
      return kind(text)
    except ValueError:
      pass
  return text


def get_defaults(text, keys, root='gui'):
  """{key: value} of the keys (of the root scope) a phil text has."""
  lines = text.splitlines()
  index = _index(lines, root)
  out = {}
  for key in keys:
    i = index.get(key)
    if i is not None:
      out[key] = _parse(_PARAM.match(lines[i].rstrip('\r\n')).group(4))
  return out


def _index(lines, root):
  """{dotted key: line number} of the values in the root scope."""
  stack = []
  pending = None  # a scope name on its own line, its { on the next
  index = {}
  for i, line in enumerate(lines):
    stripped = line.strip()
    if not stripped or stripped.startswith('#') or stripped.startswith('.'):
      continue
    m = _SCOPE.match(stripped)
    if m:
      stack.append(m.group(1) or pending)
      pending = None
      continue
    if stripped == '}':
      if stack:
        stack.pop()
      continue
    m = _PARAM.match(line.rstrip('\r\n'))
    if m:
      if stack and stack[0] == root:
        index['.'.join(stack[1:] + [m.group(2)])] = i
      pending = None
    elif _NAME.match(stripped):
      pending = stripped
  return index


def freeze_classic(params_path, keys, classic_path):
  """Before gui.params changes the keys: write the values they have now into
  Classic's theme.json where Classic does not set them itself (shared values
  into base, colours into each look that lacks them), so the original look
  stays as it was.  The keys written."""
  from gui.theme import themes
  if not classic_path or not os.path.isfile(classic_path):
    return []
  with open(params_path, 'r', encoding='utf-8', newline='') as f:
    old = get_defaults(f.read(), keys)
  package = themes.read_package(classic_path)
  if package is None:
    return []
  base = package.setdefault('base', {})
  base_gui = base.setdefault('gui', {})
  written = []
  for key, value in old.items():
    if themes.is_colour_value(key, value):
      for look in themes.LOOKS:
        part = package.get(look)
        if isinstance(part, dict) and key not in (part.get('gui') or {}):
          part.setdefault('gui', {})[key] = value
          written.append(key)
    elif key not in base_gui:
      base_gui[key] = value
      written.append(key)
  if written:
    write_package(classic_path, package)
  return sorted(set(written))


def save_params_keeping_classic(path, values):
  """save_gui_params, Classic frozen first (only values that change)."""
  with open(path, 'r', encoding='utf-8', newline='') as f:
    now = get_defaults(f.read(), values)
  changing = [k for k, v in values.items() if k in now and now[k] != v]
  original = shipped_entry(ORIGINAL)
  if changing and original:
    kept = freeze_classic(path, changing, original['path'])
    if kept:
      print("Theme %s keeps its values of: %s" % (ORIGINAL, ', '.join(kept)))
  return save_gui_params(path, values)


def set_defaults(text, values, root='gui'):
  """text (a phil file) with the values {'timage.h1.font_colour': '#333333'}
  of the root scope set in place; layout, comments, .type/.help lines and line
  ends stay.  Returns (new text, keys set, keys not found)."""
  lines = text.splitlines(True)
  index = _index(lines, root)
  done, missing = [], []
  for key, value in values.items():
    i = index.get(key)
    if i is None:
      missing.append(key)
      continue
    line = lines[i]
    end = line[len(line.rstrip('\r\n')):]
    m = _PARAM.match(line.rstrip('\r\n'))
    lines[i] = m.group(1) + m.group(2) + m.group(3) + phil_value(value) + end
    done.append(key)
  return ''.join(lines), done, missing


def is_machine_font(value):
  """A wx system font description (kept for older callers; see fontpack)."""
  return isinstance(value, str) and value.startswith('1;') and value.count(';') >= 15


def fonts_dir_of(t):
  """Where the font files of a save target go."""
  from gui.theme import fontfiles
  if t['kind'] == GUI_PARAMS:
    return fontfiles.shipped_font_dir()
  return os.path.join(os.path.dirname(t['path']), 'fonts')


# --- where to save --------------------------------------------------------------

def is_dev_checkout(base_dir=None):
  if base_dir is None:
    from olexFunctions import OV
    base_dir = OV.BaseDir()
  return os.path.isdir(os.path.join(base_dir, '.svn'))


def shipped_entry(name):
  """The scanned entry of the shipped package called name (any case), None if
  name is not a theme Olex2 ships."""
  from gui.theme import themes
  if not name:
    return None
  entry = themes.find(themes.scan([themes.shipped_dir()]), name)
  return entry if entry and entry['kind'] == 'package' else None


def is_gui_params_look(package, look):
  """True if this look of the package is gui.params as it is (the default
  skin, no gui values of its own): Classic light."""
  base = package.get('base') or {}
  part = package.get(look) or {}
  return ((base.get('skin') or 'default') == 'default' and not base.get('extension')
          and not base.get('gui') and not part.get('gui'))


def target(name, look):
  """What saving would write: {'kind': 'gui.params'|'theme.json', 'path',
  'theme', 'look'}; None if name is not a shipped theme (None or '' means the
  default, Olex2) or this is not a dev checkout."""
  from olexFunctions import OV
  from gui.theme import themes
  entry = shipped_entry(name or CLASSIC)
  if entry is None:
    return None
  if not is_dev_checkout():
    return None
  package = themes.read_package(entry['path']) or {}
  look = look if look in themes.LOOKS else 'light'
  if entry['name'].lower() == DEFAULT.lower() and is_gui_params_look(package, look):
    return {'kind': GUI_PARAMS, 'path': os.path.join(OV.BaseDir(), GUI_PARAMS),
            'theme': entry['name'], 'look': look}
  return {'kind': themes.FILE, 'path': os.path.join(entry['dir'], themes.FILE),
          'theme': entry['name'], 'look': look}


# --- saving ---------------------------------------------------------------------

def save_gui_params(path, values):
  """Write values into gui.params; (keys set, keys gui.params does not have)."""
  wanted = dict(values)
  with open(path, 'r', encoding='utf-8', newline='') as f:
    text = f.read()
  new, done, missing = set_defaults(text, wanted)
  if done and new != text:
    with open(path, 'w', encoding='utf-8', newline='') as f:
      f.write(new)
  return done, sorted(missing)


def save_look(path, look, values, source=None):
  """Write the gui values of a look into a theme.json (only those that differ
  from the theme's shared 'base' values); a user copy is made from source
  first.  The keys written."""
  from gui.theme import themes
  if source and not os.path.isfile(path):
    shutil.copytree(source, os.path.dirname(path))
  package = themes.read_package(path)
  if package is None:
    raise ValueError("%s is not a theme" % path)
  base_gui = (package.get('base') or {}).get('gui') or {}
  part = package.setdefault(look, {})
  gui = dict(part.get('gui') or {})
  written = []
  for key, value in values.items():
    if key in base_gui and base_gui[key] == value:  # a None of its own is kept
      gui.pop(key, None)
    else:
      gui[key] = value
      written.append(key)
  part['gui'] = gui
  write_package(path, package)
  return written


def save_split(path, look, shared, colours):
  """Write a look into a theme.json the way themes are built: the shared
  values (fonts, sizes...) into 'base', the colours into the look; neither
  look keeps a shared value of its own.  The keys written."""
  from gui.theme import themes
  package = themes.read_package(path)
  if package is None:
    raise ValueError("%s is not a theme" % path)
  base = package.setdefault('base', {})
  base['gui'] = dict(base.get('gui') or {}, **shared)
  strip_shared(package)
  part = package.setdefault(look, {})
  part['gui'] = dict(part.get('gui') or {}, **colours)
  write_package(path, package)
  return sorted(shared) + sorted(colours)


def strip_shared(package):
  """Take the shared gui values out of the looks of a package (in place)."""
  from gui.theme import themes
  for look in themes.LOOKS:
    part = package.get(look)
    if isinstance(part, dict):
      part['gui'] = themes.split_gui(part.get('gui'))[1]
  return package


def write_package(path, package):
  """Write a theme.json, keeping the line ends it has (LF in svn)."""
  try:
    with open(path, 'rb') as f:
      eol = '\r\n' if b'\r\n' in f.read() else '\n'
  except OSError:  # a new file
    eol = '\n'
  with open(path, 'w', encoding='utf-8', newline=eol) as f:
    json.dump(package, f, indent=1)
    f.write('\n')


def about(name=None):
  """{'description', 'author'} of a shipped theme; None if name is not shipped."""
  from gui.theme import themes
  entry = shipped_entry(name or CLASSIC)
  if entry is None:
    return None
  package = themes.read_package(entry['path']) or {}
  return {'description': str(package.get('description') or ''),
          'author': str(package.get('author') or '')}


def save_about(name=None, description=None, author=None):
  """Write description and/or author (None = keep) into a shipped theme's
  theme.json (dev checkout only).  True if it changed."""
  from gui.theme import themes
  if description is None and author is None:
    return False
  t = target(name, 'light')
  if t is None:
    return False
  path = shipped_entry(name or CLASSIC)['path'] if t['kind'] == GUI_PARAMS else t['path']
  package = themes.read_package(path)
  if package is None:
    raise ValueError("%s is not a theme" % path)
  changed = False
  for key, value in (('description', description), ('author', author)):
    if value is not None and str(package.get(key) or '') != value:
      package[key] = value
      changed = True
  if changed:
    write_package(path, package)
  return changed


def save_shipped(name=None, look=None, description=None, author=None):
  """spy.gui.theme.save_shipped([name][, light|dark]): the look on screen into
  the shipped theme name (default: Olex2; look: the user's).
  description/author (not None: typed in the designer) go into its theme.json.
  Prints what was written where.  True if saved."""
  from olexFunctions import OV
  from gui.theme import overlay, themes
  if look is None and name in themes.LOOKS:
    name, look = None, name
  look = look or OV.GetParam('user.theme.look') or 'light'
  if name and str(name).lower() == ORIGINAL.lower():
    print("%s keeps the original Olex2 look and is not saved into: save a theme of your "
          "own, or change the Olex2 theme." % ORIGINAL)
    return False
  t = target(name, look)
  if t is None:
    if shipped_entry(name or CLASSIC) and not is_dev_checkout():
      print("The themes Olex2 ships change only with Olex2 itself: Save as... keeps "
            "this look as a theme of your own.")
    else:
      print("'%s' is not a theme Olex2 ships" % name)
    return False
  values = overlay.values()
  try:
    from gui.theme import fontpack
    copied, unshippable = fontpack.pack(fonts_dir_of(t), values)
    if copied:
      print("Theme %s: font files saved with it: %s" % (t['theme'], ', '.join(copied)))
    for key in sorted(unshippable):
      print("Theme %s: %s -- %s; other computers need it installed" % (t['theme'], key, unshippable[key]))
    from gui.theme import themes
    shared, colours = themes.split_gui(values)
    classic = shipped_entry(t['theme'])
    package = themes.read_package(classic['path']) if classic else None
    # in a checkout, gui.params is Olex2's shared part (its light look is gui.params as it is)
    params_shared = (is_dev_checkout() and package is not None
                     and t['theme'].lower() == DEFAULT.lower()
                     and is_gui_params_look(package, 'light'))
    if t['kind'] == GUI_PARAMS:
      done, left = save_params_keeping_classic(t['path'], values)
      # now they are the defaults: the overlay keeps only what gui.params did not take
      keep = {k: v for k, v in values.items() if k in left}
      write_package(classic['path'], strip_shared(package))  # the dark look takes the shared ones too
    elif params_shared:
      done, left = save_params_keeping_classic(os.path.join(OV.BaseDir(), GUI_PARAMS), shared)
      done += save_split(t['path'], t['look'], {}, colours)
      keep = {k: v for k, v in values.items() if k in colours or k in left}
    else:
      done = save_split(t['path'], t['look'], shared, colours)
      left, keep = [], values
    if save_about(t['theme'], description, author):
      print("Theme %s: description and author saved" % t['theme'])
  except (OSError, ValueError) as err:
    _report("save into %s" % t['path'], err)
    return False
  overlay.replace(OV.GetParam('gui.skin.name', 'default') or 'default', keep,
                  t['theme'], overlay.background(),
                  {'named': overlay.section('named'),
                   'text_materials': overlay.section('text_materials')})
  OV.SetParam('user.theme.name', t['theme'])
  OV.SetParam('user.theme.look', t['look'])
  try:
    import olex
    olex.m('spy.SaveUserParams()')
  except Exception as err:
    _report("save the user settings", err)
  print("Theme %s (%s): %i value(s) saved into %s" % (t['theme'], t['look'], len(done), t['path']))
  if left:
    print("  kept in your own settings, not in %s: %s" % (os.path.basename(t['path']), ', '.join(left)))
  return True


def describe(name=None, look=None):
  """Where saving would go, for a button hint; '' if name is not shipped."""
  from olexFunctions import OV
  look = look or OV.GetParam('user.theme.look') or 'light'
  t = target(name, look)
  if t is None:
    return ''
  if t['kind'] == GUI_PARAMS:
    where = 'gui.params'
  else:
    where = 'etc/themes/%s' % os.path.basename(os.path.dirname(t['path']))
  return '%s %s -> %s' % (t['theme'], t['look'], where)
