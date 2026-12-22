"""Fetch the latest olex2.dll from the build server and install it as the dev
binary, but only when the server build differs from the local one.

  python olex2-from-server.py            compare, replace when different
  python olex2-from-server.py --check    compare only, change nothing
                                         (exit 0 same, 2 different, 1 failed)
  python olex2-from-server.py --force    replace even when the builds match

The build stamp (git hash + date, as olx.GetCompilationInfo() reports it) is
read from the binaries themselves: it is stored as '<8 hex>\\0...<yyyy.mm.dd>\\0'.
olex2_dev.exe is a copy of olex2.dll.

The server builds against Python 3.8. When this tree runs the 3.13 build
(olex2_dev.exe from Olex2-next, see olex2-from-next.py), the server build is
compared with and installed as olex2_dev38.exe only, so it never replaces the
3.13 olex2.dll / olex2_dev.exe.
"""
import sys, os
import platform
import re
import socket
import zipfile

src_folder = 'distro@10.8.0.1:/var/distro/bin_dir_trunk/'

if platform.architecture()[0][:2] == '64':
  fn = "olex2-win64.zip"
else:
  fn = "olex2-win32-sse2.zip"

if sys.platform[:3] == 'win':
  downloader = r'"C:\Program Files\PuTTY\pscp.exe"'
  tmp_dir = "c:/temp"
else:
  downloader = r'scp'
  tmp_dir = "/tmp"

base_dir = os.path.dirname(os.path.abspath(__file__))
dll_name = "olex2.dll"
dev_name = "olex2_dev.exe"
dev38_name = "olex2_dev38.exe"

stamp_re = re.compile(rb'([0-9a-f]{8})\x00+(\d{4}\.\d{2}\.\d{2})\x00')


def build_stamp(data):
  """(hash, date) of an olex2 binary, or None when no stamp is found."""
  m = stamp_re.search(data)
  if m is None:
    return None
  return m.group(1).decode('ascii'), m.group(2).decode('ascii')


def file_stamp(path):
  if not os.path.exists(path):
    return None
  with open(path, 'rb') as f:
    return build_stamp(f.read())


def links_python38(path):
  """True when the binary at path is a Python 3.8 build (or is missing)."""
  if not os.path.exists(path):
    return True
  with open(path, 'rb') as f:
    return re.search(rb'python38\.dll', f.read(), re.I) is not None


def describe(stamp):
  if stamp is None:
    return "unknown"
  return "%s (built %s)" % (stamp[0], stamp[1])


def install(data, path):
  try:
    with open(path, 'wb') as f:
      f.write(data)
  except PermissionError:
    print("Could not write %s: it is in use. Close Olex2 and run again." % path)
    return False
  return True


if __name__ == '__main__':
  check_only = '--check' in sys.argv[1:]
  force = '--force' in sys.argv[1:]

  dll_path = os.path.join(base_dir, dll_name)
  dev_path = os.path.join(base_dir, dev_name)
  if links_python38(dev_path):
    targets = [dll_path, dev_path]
  else:  # tree runs the 3.13 build: the 3.8 server build goes aside
    dev_name = dev38_name
    dev_path = os.path.join(base_dir, dev38_name)
    targets = [dev_path]
  local = file_stamp(dev_path)
  print("Local  %-14s %s" % (dev_name, describe(local)))
  local_dll = file_stamp(dll_path) if dll_path in targets else local
  if local_dll != local:
    print("Local  %-14s %s" % (dll_name, describe(local_dll)))

  host = src_folder.split('@')[-1].split(':')[0]
  try:
    socket.create_connection((host, 22), timeout=3).close()
  except OSError as err:
    print("Build server %s not reachable (VPN off?): %s" % (host, err))
    sys.exit(1)

  if not os.path.isdir(tmp_dir):
    os.makedirs(tmp_dir)
  zip_path = os.path.join(tmp_dir, fn)
  # -batch: fail instead of waiting for a password or host key prompt
  batch = " -batch" if sys.platform[:3] == 'win' else ""

  # Skip the 13 MB download when the server zip (size + date in a listing)
  # is the one already sitting in tmp_dir from the last run.
  listing, listing_path = None, zip_path + ".listing"
  if sys.platform[:3] == 'win':
    out = os.popen('%s%s -ls %s' % (downloader, batch, src_folder)).read()
    for line in out.splitlines():
      parts = line.split()
      if parts and parts[-1] == fn and len(parts) >= 9:
        listing = " ".join(parts[4:8])  # size, month, day, time/year
        break
  cached = None
  if os.path.exists(listing_path):
    with open(listing_path) as f:
      cached = f.read().strip()
  reuse = (listing is not None and listing == cached
           and os.path.exists(zip_path)
           and str(os.path.getsize(zip_path)) == listing.split()[0])
  if reuse:
    print("Server %-14s unchanged since the last download (%s)" % (fn, listing))
  else:
    download_str = "%s%s %s%s %s" % (downloader, batch, src_folder, fn, tmp_dir)
    sys.stdout.flush()  # local lines before pscp's progress output
    if os.system(download_str):
      print("Failed to download new ZIP file")
      sys.exit(1)
    if listing is not None:
      with open(listing_path, 'w') as f:
        f.write(listing)
  with zipfile.ZipFile(zip_path, "r") as zf:
    server_data = zf.read(dll_name)
  server = build_stamp(server_data)
  print("Server %-14s %s" % (dll_name, describe(server)))

  same = server is not None and server == local and local_dll == local
  if same and not force:
    print("Up to date, nothing changed.")
    sys.exit(0)
  if server is not None and local is not None and server[1] < local[1]:
    print("Note: the server build is OLDER than the local one.")
  if check_only:
    print("Different builds; run without --check to install the server build.")
    sys.exit(2)

  ok = all(install(server_data, t) for t in targets)
  if not ok:
    sys.exit(1)
  print("Installed %s as %s in %s" % (describe(server),
    " and ".join(os.path.basename(t) for t in targets), base_dir))
  print("Restart Olex2 to use it.")
