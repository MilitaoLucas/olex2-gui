"""The fonts a theme brings: their files and licences go with it when it is saved.

A theme names fonts in four ways (its gui values):
  console_font, labels_font   a wx font description '1;15;-20;...;Liberation Mono'
                              (the face is the last field); '#olex2.fnt:...' is
                              Olex2's own bitmap font and needs nothing
  *.font_name with a file     'Signika-Regular.ttf' or 'JetBrainsMono-Regular'
  html.font_name and others   a family the operating system draws: 'Bahnschrift'
  DefaultFont, Arial Bold...  keys of the image font table (FontInstances): the
                              skin's own, nothing to bring

pack(dest, values) finds the files behind those names in the font folders
(fontfiles.font_dirs) and the system's, and copies them into dest (a theme's
fonts/, or etc/gui/fonts for the Classic light look, which is gui.params) with
their licence into dest/licences/<family>/, the layout DataDir/fonts has.  A
font goes with a theme only if it may be passed on:
  - a licence file is kept for its family (ThemeBuilder: added with the font), or
  - the licence the font file carries (name table, IDs 13 and 14) is one that
    allows redistribution: SIL Open Font Licence, Apache, Bitstream Vera, ...
    That text is written as dest/licences/<family>/LICENCE.txt.
Fonts that may not go (Segoe, Consolas, Bahnschrift: the system's own) stay on
this computer.  The theme still names them, as on screen -- a computer that has
the font shows it, others fall back -- and the console says which they are.
"""
import os
import re
import shutil
import struct
import sys

FONT_EXTS = ('.ttf', '.otf')
# licence texts that allow passing a font on
FREE = re.compile(r'open font licen[cs]e|\bOFL\b|scripts\.sil\.org|apache licen[cs]e|'
                  r'apache\.org/licenses|bitstream vera|gust font licen[cs]e|'
                  r'ubuntu font licen[cs]e|font exception|public domain|'
                  r'creativecommons\.org/publicdomain|\bCC0\b', re.I)
# image font table keys: the skin's fonts, not files a theme brings
ALIASES = re.compile(r'^(DefaultFont|Vera|Signika|Notosans|Optane|HelveticaMedCd|'
                     r'Courier|Times|Arial|Verdana|Pottery|Crystallography|HDZB)', re.I)
LICENCES = 'licences'

_names = {}       # path -> (mtime, {name id: text})
_system = None    # [(path, families)] of the system's font folders, read once


def _report(what, err):
  print("Theme fonts: could not %s: %s" % (what, err))
  if hasattr(sys, '_wing_debugger'):
    raise err


# --- reading a font file ----------------------------------------------------------

def name_table(path):
  """{name id: text} of a .ttf/.otf (Windows Unicode names first); {} if unreadable."""
  try:
    mtime = os.path.getmtime(path)
  except OSError:
    return {}
  hit = _names.get(path)
  if hit and hit[0] == mtime:
    return hit[1]
  out = {}
  try:
    with open(path, 'rb') as f:
      data = f.read()
    if data[:4] == b'ttcf':
      data_off = struct.unpack('>I', data[12:16])[0]  # the first font of a collection
    else:
      data_off = 0
    num = struct.unpack('>H', data[data_off + 4:data_off + 6])[0]
    for i in range(num):
      rec = data_off + 12 + 16 * i
      tag = data[rec:rec + 4]
      if tag != b'name':
        continue
      off = struct.unpack('>I', data[rec + 8:rec + 12])[0]
      count, strings = struct.unpack('>HH', data[off + 2:off + 6])
      for j in range(count):
        r = off + 6 + 12 * j
        pid, eid, lid, nid, length, soff = struct.unpack('>HHHHHH', data[r:r + 12])
        raw = data[off + strings + soff:off + strings + soff + length]
        if pid == 3 or pid == 0:
          text = raw.decode('utf-16-be', 'replace')
          if pid == 3 and lid != 0x409 and nid in out:
            continue  # keep the US English name
        elif pid == 1 and nid not in out:
          text = raw.decode('latin-1', 'replace')
        else:
          continue
        out[nid] = text
      break
  except (OSError, struct.error, IndexError) as err:
    print("Theme fonts: cannot read the names of %s: %s" % (path, err))
  _names[path] = (mtime, out)
  return out


def families_of(path):
  """The family names a font file answers to, lower case: its family (ID 1),
  typographic family (ID 16) and the file name without extension."""
  n = name_table(path)
  out = {os.path.splitext(os.path.basename(path))[0].lower()}
  for nid in (1, 16):
    if n.get(nid):
      out.add(n[nid].strip().lower())
  return out


def family_name(path):
  """The family a font file belongs to (typographic family before family)."""
  n = name_table(path)
  return (n.get(16) or n.get(1) or os.path.splitext(os.path.basename(path))[0]).strip()


def licence_of(path):
  """The licence the font file carries: copyright, licence text and URL."""
  n = name_table(path)
  return '\n\n'.join(n[i].strip() for i in (0, 13, 14) if n.get(i))


def is_free(text):
  return bool(text and FREE.search(text))


# --- where fonts are -----------------------------------------------------------------

def system_dirs():
  out = []
  if sys.platform == 'win32':
    for base in (os.environ.get('WINDIR'), os.environ.get('LOCALAPPDATA')):
      if base:
        out.append(os.path.join(base, 'Fonts') if base == os.environ.get('WINDIR')
                   else os.path.join(base, 'Microsoft', 'Windows', 'Fonts'))
  elif sys.platform == 'darwin':
    out += ['/System/Library/Fonts', '/Library/Fonts', os.path.expanduser('~/Library/Fonts')]
  else:
    out += ['/usr/share/fonts', '/usr/local/share/fonts', os.path.expanduser('~/.local/share/fonts'),
            os.path.expanduser('~/.fonts')]
  return out


def _font_files(d, deep=False):
  if not d or not os.path.isdir(d):
    return []
  out = []
  for root, dirs, files in os.walk(d):
    out += [os.path.join(root, fn) for fn in sorted(files) if os.path.splitext(fn)[1].lower() in FONT_EXTS]
    if not deep:
      break
    dirs[:] = [x for x in dirs if x != LICENCES]
  return out


def _olex2_dirs():
  from gui.theme import fontfiles
  return fontfiles.font_dirs()


def _shipped_dir():
  from gui.theme import fontfiles
  return fontfiles.shipped_font_dir()


def _system_files():
  global _system
  if _system is None:
    _system = [p for d in system_dirs() for p in _font_files(d, deep=sys.platform != 'win32')]
  return _system


def files_of_family(family, dirs=None):
  """The files of a family, from the first folder that has it (Olex2's folders,
  then the system's); [] if it is nowhere."""
  want = family.strip().lower()
  for d in (dirs if dirs is not None else _olex2_dirs()):
    hits = [p for p in _font_files(d) if want in families_of(p)]
    if hits:
      return hits
  if dirs is None:
    return [p for p in _system_files() if want in families_of(p)]
  return []


def file_named(name):
  """A font file called name (with or without .ttf/.otf) in Olex2's font
  folders or the system's; None if there is none."""
  if os.path.isabs(name):
    return name if os.path.isfile(name) else None
  low = name.lower()
  wanted = {low} if low.endswith(FONT_EXTS) else {low + e for e in FONT_EXTS}
  for p in [p for d in _olex2_dirs() for p in _font_files(d)] + _system_files():
    if os.path.basename(p).lower() in wanted:
      return p
  return None


# --- which fonts a theme names -----------------------------------------------------

def is_face(value):
  """A wx font description ('1;15;-20;...;Face')."""
  return isinstance(value, str) and value.startswith('1;') and value.count(';') >= 15


def fonts_in(values):
  """[(key, kind, name)] for the gui values that name a font: kind 'face' (a wx
  description, name = its face), 'file' (a font file) or 'family'."""
  out = []
  for key, value in sorted(values.items()):
    if not isinstance(value, str) or not value.strip() or value.startswith('#'):
      continue
    if is_face(value):
      out.append((key, 'face', value.split(';')[-1].strip()))
    elif key.split('.')[-1].endswith('font_name') or key.endswith(('_font', 'font_name_bold', 'font_name_italic')):
      v = value.strip().strip('"\'')
      if v.lower().endswith(FONT_EXTS) or file_named(v):
        out.append((key, 'file', v))
      elif not ALIASES.match(v):
        out.append((key, 'family', v))
  return out


# --- licences --------------------------------------------------------------------

def _safe(family):
  return ''.join(c if c.isalnum() or c in ' -_' else '_' for c in family).strip()


def kept_licences(family):
  """Licence files kept for a family in Olex2's font folders (licences/<family>/)."""
  out = []
  for d in _olex2_dirs():
    ld = os.path.join(d, LICENCES, _safe(family))
    if os.path.isdir(ld):
      out += [os.path.join(ld, fn) for fn in sorted(os.listdir(ld))
              if os.path.isfile(os.path.join(ld, fn))]
  return out


def _licences_next_to(path):
  """Licence files beside a shipped font file: 'NotoSans-OFL.txt' next to NotoSans-*.ttf."""
  d = os.path.dirname(path)
  stem = os.path.splitext(os.path.basename(path))[0].split('-')[0].lower()
  return [os.path.join(d, fn) for fn in sorted(os.listdir(d))
          if fn.lower().startswith(stem) and fn.lower().endswith(('.txt', '.md'))
          and ('ofl' in fn.lower() or 'licen' in fn.lower())]


def may_ship(files):
  """(True, licence files) if the font may go with a theme, else (False, why)."""
  family = family_name(files[0])
  kept = kept_licences(family) or _licences_next_to(files[0])
  if kept:
    return True, kept
  text = licence_of(files[0])
  if is_free(text):
    return True, []
  return False, ("its licence does not allow passing it on" if text
                 else "it carries no licence and none is kept for it")


# --- packing ------------------------------------------------------------------------

def _inside(path, d):
  try:
    return os.path.normcase(os.path.dirname(os.path.abspath(path))) == os.path.normcase(os.path.abspath(d))
  except (TypeError, ValueError):
    return False


def pack(dest, values):
  """Copy the fonts the gui values name into dest (with licences/<family>/).
  Returns (copied file names, {key: why} for values whose font does not go
  with it: the value stays, other computers need that font installed)."""
  shipped = _shipped_dir()
  copied, left, done = [], {}, {}
  for key, kind, name in fonts_in(values):
    if name.lower() in done:
      if done[name.lower()]:
        left[key] = done[name.lower()]
      continue
    if kind == 'file':
      p = file_named(name)
      files = [p] if p else []
    else:
      files = files_of_family(name)
    if not files:
      why = "the font '%s' is not on this computer" % name
      left[key] = done[name.lower()] = why
      continue
    if all(_inside(p, dest) or _inside(p, shipped) for p in files):
      done[name.lower()] = None  # already where it is needed
      continue
    ok, lic = may_ship(files)
    if not ok:
      why = "the font '%s' stays on this computer: %s" % (name, lic)
      left[key] = done[name.lower()] = why
      continue
    family = family_name(files[0])
    try:
      os.makedirs(dest, exist_ok=True)
      for p in files:
        target = os.path.join(dest, os.path.basename(p))
        if not os.path.isfile(target):
          shutil.copyfile(p, target)
          copied.append(os.path.basename(p))
      ld = os.path.join(dest, LICENCES, _safe(family))
      os.makedirs(ld, exist_ok=True)
      if lic:
        for p in lic:
          t = os.path.join(ld, os.path.basename(p))
          if not os.path.isfile(t):
            shutil.copyfile(p, t)
      elif not os.listdir(ld):
        with open(os.path.join(ld, 'LICENCE.txt'), 'w', encoding='utf-8') as f:
          f.write("Licence of %s, as the font file carries it:\n\n%s\n" % (family, licence_of(files[0])))
    except OSError as err:
      _report("copy the font %s into %s" % (family, dest), err)
      left[key] = done[name.lower()] = "the font '%s' could not be copied: %s" % (name, err)
      continue
    done[name.lower()] = None
  return copied, left


def missing(theme_fonts_dir, values):
  """{key: name} for the fonts the values name that are neither in the theme's
  fonts folder nor shipped in etc/gui/fonts (the test of a shipped theme)."""
  dirs = ([theme_fonts_dir] if theme_fonts_dir else []) + [_shipped_dir()]
  out = {}
  for key, kind, name in fonts_in(values):
    if kind == 'file':
      low = name.lower()
      wanted = {low} if low.endswith(FONT_EXTS) else {low + e for e in FONT_EXTS}
      found = any(os.path.basename(p).lower() in wanted for d in dirs for p in _font_files(d))
    else:
      found = bool(files_of_family(name, dirs))
    if not found:
      out[key] = name
  return out
