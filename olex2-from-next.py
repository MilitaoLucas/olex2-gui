"""Install the Python 3.13 core binaries of the Olex2-next install into this
dev tree, so the svn Python code runs on the current 3.13 build.

  python olex2-from-next.py            compare, copy when different
  python olex2-from-next.py --check    compare only, change nothing
                                       (exit 0 same, 2 different, 1 failed)
  python olex2-from-next.py --force    copy even when the builds match

Olex2-next (OLEX2_NEXT_DIR, default C:\\Program Files\\Olex2-next\\Olex2-1.5-dev)
is kept up to date by its own updater with Oleg's latest 3.13 build. Its
Python\\ and cctbx\\ are used in place (PYTHONHOME and OLEX2_CCTBX_DIR in
Olex2-1.5-dev-svn.bat); only the binaries that must sit next to the exe are
copied here.

The first time a Python 3.8 olex2_dev.exe is replaced, it is kept as
olex2_dev38.exe (start with: Olex2-1.5-dev-svn.bat py38).
"""
import os
import re
import shutil
import sys

base_dir = os.path.dirname(os.path.abspath(__file__))
next_dir = os.environ.get('OLEX2_NEXT_DIR',
  r"C:\Program Files\Olex2-next\Olex2-1.5-dev")

# (source in next_dir, target in base_dir)
files = [
  ("olex2.dll", "olex2.dll"),
  ("olex2.dll", "olex2_dev.exe"),
  ("olex2c.dll", "olex2c.dll"),
  ("python313.dll", "python313.dll"),
  ("_ac7util.pyd", "_ac7util.pyd"),
  ("ac7util.dll", "ac7util.dll"),
  ("pyl.exe", "pyl.exe"),
  # extension (plugin) loader; svn-ignored, version-specific like the rest
  (r"util\pyUtil\misc\_plgl.pyd", r"util\pyUtil\misc\_plgl.pyd"),
]
dev_name = "olex2_dev.exe"
dev38_name = "olex2_dev38.exe"

stamp_re = re.compile(rb'([0-9a-f]{8})\x00+(\d{4}\.\d{2}\.\d{2})\x00')
python_re = re.compile(rb'python3\d+\.dll', re.I)


def read(path):
  if not os.path.exists(path):
    return None
  with open(path, 'rb') as f:
    return f.read()


def describe(data):
  """'hash (built date), pythonXY.dll' of an olex2 binary."""
  if data is None:
    return "missing"
  m = stamp_re.search(data)
  stamp = "%s (built %s)" % (m.group(1).decode(), m.group(2).decode()) \
    if m else "unknown build"
  pys = sorted(set(x.decode().lower() for x in python_re.findall(data)))
  return "%s, %s" % (stamp, "/".join(pys) or "no python dll")


def links_python38(data):
  return data is not None and re.search(rb'python38\.dll', data, re.I) is not None


if __name__ == '__main__':
  args = sys.argv[1:]
  check_only = '--check' in args
  force = '--force' in args

  if not os.path.isfile(os.path.join(next_dir, "olex2.dll")):
    print("Olex2-next not found in %s (set OLEX2_NEXT_DIR)" % next_dir)
    sys.exit(1)

  local_dev = read(os.path.join(base_dir, dev_name))
  next_dll = read(os.path.join(next_dir, "olex2.dll"))
  print("Local  %-14s %s" % (dev_name, describe(local_dev)))
  print("Next   %-14s %s" % ("olex2.dll", describe(next_dll)))

  todo = []
  for src, dst in files:
    s = os.path.join(next_dir, src)
    d = os.path.join(base_dir, dst)
    if not os.path.isfile(s):
      print("  not in Olex2-next, skipped: %s" % src)
      continue
    if force or read(s) != read(d):
      todo.append((s, d))
  if not todo:
    print("Up to date, nothing changed.")
    sys.exit(0)
  if check_only:
    print("Different: %s" % ", ".join(os.path.basename(d) for s, d in todo))
    print("Run without --check to copy them from Olex2-next.")
    sys.exit(2)

  dev38 = os.path.join(base_dir, dev38_name)
  if links_python38(local_dev) and not os.path.exists(dev38):
    with open(dev38, 'wb') as f:
      f.write(local_dev)
    print("Kept the Python 3.8 build as %s" % dev38_name)

  failed = False
  for s, d in todo:
    try:
      shutil.copyfile(s, d)
      print("  copied %s" % os.path.basename(d))
    except PermissionError:
      print("  could not write %s: in use. Close Olex2 and run again." % d)
      failed = True
  if failed:
    sys.exit(1)
  print("Restart Olex2 to use it.")
