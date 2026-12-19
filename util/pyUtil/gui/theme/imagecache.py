"""The GUI images of a look, kept for the next time it is shown.

A look switch clears Olex2's virtual file system and redraws about 1900 images
(tabs, buttons, toolbar icons), although the other look was on screen a moment
ago.  drawn() keeps what a drawing function put into the virtual file system,
in DataDir/gui_image_cache/set-<name>-<key>.bin, and puts it back when the
same images are wanted again.  The key covers all they are drawn from: the gui
parameters, sizes, fonts, language and drawing code (gui.tools._timage_key),
the icon set with its colours, and the source pictures.  Anything else gives
another key, so an old set is never shown; the KEEP newest sets stay on disk.

The headings of tools and plugins have files of their own there
(gui.tools.make_single_gui_image), one per look.
"""
import glob
import hashlib
import marshal
import os
import sys
import threading

KEEP = 6  # sets of each name: the two looks of three themes or sizes


def _report(what, err):
  print("Image cache: %s: %s" % (what, err))
  if hasattr(sys, '_wing_debugger'):
    raise err


def folder():
  from olexFunctions import OV
  return os.path.join(OV.DataDir(), 'gui_image_cache')


def _stat(path):
  try:
    st = os.stat(path)
  except OSError:
    return '%s missing' % path
  return '%s %d %d' % (path, st.st_mtime_ns, st.st_size)


def key(name, extra=()):
  """What the images of this set are drawn from, or None (do not keep them)."""
  from gui.tools import _timage_key
  from gui.theme import icons
  from ImageTools import IT
  from olexFunctions import OV
  common = _timage_key('set-' + name, '%s %s' % (IT.skin_width, IT.skin_width_table))
  if not common:
    return None
  base = OV.BaseDir()
  out = [common, repr(list(extra)), icons.current(), _stat(icons.sprite_path() or ''), _stat(__file__),
         _stat(icons.__file__), _stat(icons.flaticons.__file__),
         _stat(os.path.join(base, 'etc', 'news', 'news-%s.png' % OV.GetBaseTag())),
         _stat(os.path.join(base, 'etc', 'gui', 'images', 'advertise_as_new.txt'))]
  for d in ('src', 'action', 'player'):
    d = os.path.join(base, 'etc', 'gui', 'images', d)
    if os.path.isdir(d):
      out += [_stat(e.path) for e in sorted(os.scandir(d), key=lambda e: e.name) if e.is_file()]
  return hashlib.sha1('\n'.join(out).encode('utf-8', 'surrogatepass')).hexdigest()


def record(draw):
  """Run draw() and return the files it wrote: [(name, data, persistence)]."""
  import olex
  files = {}
  write, me = olex.writeImage, threading.get_ident()

  def recorder(name, data, persistence=0):
    if threading.get_ident() == me:  # not what a download thread writes meanwhile
      files.pop(str(name), None)
      files[str(name)] = (bytes(data), int(persistence))
    return write(name, data, persistence)

  olex.writeImage = recorder
  try:
    draw()
  finally:
    olex.writeImage = write
  return [(name, data, persistence) for name, (data, persistence) in files.items()]


def _path(name, k):
  return os.path.join(folder(), 'set-%s-%s.bin' % (name, k[:16]))


def read(name, k):
  """(files, state) kept for this key, or None."""
  try:
    with open(_path(name, k), 'rb') as f:
      kept_key, files, state = marshal.load(f)
  except FileNotFoundError:
    return None
  except (OSError, EOFError, ValueError, TypeError) as err:  # damaged: draw it again
    _report("cannot read the %s images" % name, err)
    return None
  return (files, state) if kept_key == k else None


def write(name, k, files, state=None):
  path = _path(name, k)
  try:
    os.makedirs(folder(), exist_ok=True)
    tmp = '%s.%d' % (path, os.getpid())
    with open(tmp, 'wb') as f:
      marshal.dump((k, files, state), f)
    os.replace(tmp, path)
    old = sorted(glob.glob(os.path.join(glob.escape(folder()), 'set-%s-*.bin' % name)),
                 key=os.path.getmtime, reverse=True)[KEEP:]
    for p in old:
      os.remove(p)
  except OSError as err:
    _report("cannot keep the %s images" % name, err)


def drawn(name, draw, extra=(), state=None):
  """Put the images draw() makes into the virtual file system: read from the
  cache if they were drawn before, else draw() is run.  True if it was read.

  state: for a draw() that also leaves something in memory; state() returns
  it (what marshal can write) and state(value) puts it back."""
  import olex
  try:
    k = key(name, extra)
  except Exception as err:
    _report("no key for the %s images" % name, err)
    k = None
  if not k:
    draw()
    return False
  kept = read(name, k)
  if kept is not None:
    files, value = kept
    if state:
      state(value)
    for fname, data, persistence in files:
      olex.writeImage(fname, data, persistence)
    try:  # in use: not the next to go
      os.utime(_path(name, k))
    except OSError as err:
      _report("cannot mark the %s images as used" % name, err)
    return True
  files = record(draw)
  # what it was drawn from may have been settled while drawing (the dpi scale)
  if files and key(name, extra) == k:
    write(name, k, files, state() if state else None)
  return False
