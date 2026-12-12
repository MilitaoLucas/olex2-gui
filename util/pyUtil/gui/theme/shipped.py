"""Save the look on screen into a theme Olex2 ships.

"Olex2 classic" (the designer's start, nothing laid over the skin) and the
light look of the shipped Classic theme are both gui.params as it is: its
values ARE that look.  So saving them writes the changed values into
gui.params; the dark look and other shipped themes keep theirs in
etc/themes/<name>/theme.json.

Where it goes:
  dev checkout (BaseDir has .svn)  the shipped files themselves, so the change
                                   shows in svn diff and is committed with Olex2
  installed Olex2                  a copy of the theme in Olex2Data/themes/<name>
                                   (read before the shipped one; an update does
                                   not overwrite it, no write access needed)

Not written into gui.params: system font descriptions ('1;14;-19;...;Liberation
Mono', the console and label fonts), which name fonts of this machine; they
stay in the overlay.  spy.gui.theme.save_shipped([light|dark]).
"""
import json
import os
import re
import shutil
import sys

CLASSIC = 'Classic'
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


def set_defaults(text, values, root='gui'):
  """text (a phil file) with the values {'timage.h1.font_colour': '#333333'}
  of the root scope set in place; layout, comments, .type/.help lines and line
  ends stay.  Returns (new text, keys set, keys not found)."""
  lines = text.splitlines(True)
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
  """A wx system font description: names a font of this machine."""
  return isinstance(value, str) and value.startswith('1;') and value.count(';') >= 15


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
  'theme', 'look', 'copy': True for the user's copy}; None if name is not a
  shipped theme (None or '' means Olex2 classic)."""
  from olexFunctions import OV
  from gui.theme import themes
  entry = shipped_entry(name or CLASSIC)
  if entry is None:
    return None
  package = themes.read_package(entry['path']) or {}
  look = look if look in themes.LOOKS else 'light'
  dev = is_dev_checkout()
  if dev and is_gui_params_look(package, look):
    return {'kind': GUI_PARAMS, 'path': os.path.join(OV.BaseDir(), GUI_PARAMS),
            'theme': entry['name'], 'look': look, 'copy': False}
  folder = entry['dir'] if dev else os.path.join(themes.user_dir(), os.path.basename(entry['dir']))
  return {'kind': themes.FILE, 'path': os.path.join(folder, themes.FILE),
          'theme': entry['name'], 'look': look, 'copy': not dev, 'source': entry['dir']}


# --- saving ---------------------------------------------------------------------

def save_gui_params(path, values):
  """Write values into gui.params; (keys set, keys left: machine fonts and
  keys gui.params does not have)."""
  fonts = {k: v for k, v in values.items() if is_machine_font(v)}
  wanted = {k: v for k, v in values.items() if k not in fonts}
  with open(path, 'r', encoding='utf-8', newline='') as f:
    text = f.read()
  new, done, missing = set_defaults(text, wanted)
  if done and new != text:
    with open(path, 'w', encoding='utf-8', newline='') as f:
      f.write(new)
  return done, sorted(missing) + sorted(fonts)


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
  """{'description', 'author'} of a shipped theme (the user's copy in an
  installed Olex2 when there is one); None if name is not shipped."""
  from gui.theme import themes
  entry = shipped_entry(name or CLASSIC)
  if entry is None:
    return None
  package = None
  if not is_dev_checkout():
    copy = os.path.join(themes.user_dir(), os.path.basename(entry['dir']), themes.FILE)
    if os.path.isfile(copy):
      package = themes.read_package(copy)
  package = package or themes.read_package(entry['path']) or {}
  return {'description': str(package.get('description') or ''),
          'author': str(package.get('author') or '')}


def save_about(name=None, description=None, author=None):
  """Write description and/or author (None = keep) into a shipped theme's
  theme.json (the user's copy in an installed Olex2).  True if it changed."""
  from gui.theme import themes
  if description is None and author is None:
    return False
  t = target(name, 'light')
  if t is None:
    return False
  path = shipped_entry(name or CLASSIC)['path'] if t['kind'] == GUI_PARAMS else t['path']
  if t.get('copy') and not os.path.isfile(path):
    shutil.copytree(t['source'], os.path.dirname(path))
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
  the shipped theme name (default: Olex2 classic = Classic; look: the user's).
  description/author (not None: typed in the designer) go into its theme.json.
  Prints what was written where.  True if saved."""
  from olexFunctions import OV
  from gui.theme import overlay, themes
  if look is None and name in themes.LOOKS:
    name, look = None, name
  look = look or OV.GetParam('user.theme.look') or 'light'
  t = target(name, look)
  if t is None:
    print("'%s' is not a theme Olex2 ships" % name)
    return False
  values = overlay.values()
  try:
    if t['kind'] == GUI_PARAMS:
      done, left = save_gui_params(t['path'], values)
      # now they are the defaults: the overlay keeps only what gui.params did not take
      keep = {k: v for k, v in values.items() if k in left}
    else:
      done = save_look(t['path'], t['look'], values, t.get('source') if t['copy'] else None)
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
  print("Theme %s (%s): %i value(s) saved into %s%s" % (
    t['theme'], t['look'], len(done), t['path'], ' (your copy)' if t['copy'] else ''))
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
  elif t['copy']:
    where = 'your copy in Olex2Data/themes'
  else:
    where = 'etc/themes/%s' % os.path.basename(os.path.dirname(t['path']))
  return '%s %s -> %s' % (t['theme'], t['look'], where)
