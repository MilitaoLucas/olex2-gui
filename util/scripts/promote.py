"""Promote an extension (plugin) that is already released on the dev to a
higher channel.  Nothing is pulled or compiled: the module folder that
plugin_update.py built for the dev is copied as it is.

  python3 promote.py ThemeBuilder alpha
  python3 promote.py ThemeBuilder release        # emergency: dev -> release
  python3 promote.py ThemeBuilder beta --from alpha
  python3 promote.py ThemeBuilder release --from alpha

plugin_update.py only ever builds the dev; everything reaches alpha and release
through this script.

Side channels (SIDE_TAGS: the AutoChem line, 1.5-ac7) are separate products:
they take a module only from the dev, and only if the ONLY_ON file names that
channel for it (see plugin_update.read_only_on).  A module named in ONLY_ON
goes nowhere else -- e.g. 'RODFolder = ac7' keeps RODFolder off alpha, beta
and release, and off the dev's available.xml (its entry is in restricted.xml).

  python3 promote.py RODFolder ac7
  python3 promote.py RODFolder --targets      # where may it go? (one line)

Compatibility guard (optional, per module): if the module entry in the
source available.xml has <min_revision>N</min_revision>, the target
channel's core revision (from CHANNELS, see below) must be >= N.  Without
<min_revision> the promote goes ahead after a warning.

API check: the target channel's update/api.txt (written by
util/scripts/olex2_api.py at build time) must contain every core name the
plugin uses; otherwise the promote is refused.  So must the channel's copy
of another plugin whose modules it imports.  If no api.txt is published
yet, this is a warning only.  Deploy olex2_api.py next to this script.

The core revision each channel runs is read from the distro on disk
(DISTRO_DIR/<tag>/update/version.txt), else over HTTP from
www2.olex2.org/olex2-distro/<tag>/update/version.txt (written by
unleash_olex2.py).  An optional CHANNELS file in --plugins-path
(lines like 'alpha=7902') overrides it, e.g. for testing.

A side channel has no distro on this server: its API list is read from
<plugins path>/api/<tag>.txt (olex2_api.py make <an install of it>).
"""
import os
import sys
import shutil
import xml.dom.minidom
from optparse import OptionParser

from plugin_update import query_yes_no, get_current_timestamp, read_only_on, RESTRICTED_XML

# channel name -> olex2 tag (folder name under --plugins-path)
CHANNEL_TAGS = {
  'dev': '1.5-dev',
  'alpha': '1.5-alpha',
  'beta': '1.5-beta',     # still served; to be retired
  'release': '1.5',
}
ORDER = ['dev', 'alpha', 'beta', 'release']
# separate product lines: reached from the dev only, and only by modules
# that name them in ONLY_ON
SIDE_TAGS = {
  'ac7': '1.5-ac7',
}
CHANNEL_TAGS.update(SIDE_TAGS)
MODULE_TAGS = ['module', 'internal_module']


def py_variants(plugins_path, tag):
  """Folder suffixes of the Python builds that exist for a tag: '' for the
  plain folder (py3.8 today), '-py313' etc. Found on disk, so retiring or
  adding a Python version needs no change here."""
  import re
  rx = re.compile(r'^%s(-py\d+)?$' % re.escape(tag))
  out = []
  for d in sorted(os.listdir(plugins_path)):
    m = rx.match(d)
    if m and os.path.isdir(os.path.join(plugins_path, d)):
      out.append(m.group(1) or '')
  return out


# The distros of the promote targets live on this server.  Files there are
# read from disk: the web front (Olex2-CDS) only serves files in its own
# index, so a file like api.txt is not reachable over HTTP.
DISTRO_DIR = '/var/distro/www'
DISTRO_URL = "http://www2.olex2.org/olex2-distro/%s/update/version.txt"


def distro_file(channel, name):
  """Local path of <tag>/update/<name>, or None if not on this server."""
  fp = os.path.join(DISTRO_DIR, CHANNEL_TAGS[channel], 'update', name)
  return fp if os.path.exists(fp) else None


def distro_revision(channel):
  """Core revision of a channel, as written by unleash_olex2.py into the
  published distro ('SVN Revision No. 7923'). None if unreachable."""
  fp = distro_file(channel, 'version.txt')
  if fp:
    try:
      with open(fp) as f:
        return int(f.read().split()[-1])
    except (OSError, ValueError, IndexError) as e:
      print("Could not read %s: %s" % (fp, e))
  import urllib.request
  url = DISTRO_URL % CHANNEL_TAGS[channel]
  try:
    with urllib.request.urlopen(url, timeout=15) as r:
      return int(r.read().decode('ascii', 'replace').split()[-1])
  except Exception as e:
    print("Could not read the %s core revision from %s: %s" % (channel, url, e))
    return None


def read_channels(plugins_path):
  """Core revision per channel: from the published distros, overridden by an
  optional CHANNELS file (channel=revision per line) in plugins_path."""
  d = {}
  for c in ORDER:
    r = distro_revision(c)
    if r:
      d[c] = r
  fp = os.path.join(plugins_path, 'CHANNELS')
  if not os.path.exists(fp):
    return d
  with open(fp) as f:
    for line in f:
      line = line.split('#')[0].strip()
      if '=' not in line:
        continue
      k, v = [x.strip() for x in line.split('=', 1)]
      try:
        d[k] = int(v)
      except ValueError:
        print("CHANNELS: ignoring bad line '%s'" % line)
  return d


def find_module(dom, name):
  for tag in MODULE_TAGS:
    for m in dom.getElementsByTagName(tag):
      n = m.getElementsByTagName('name')
      if n and n[0].firstChild and n[0].firstChild.wholeText.strip() == name:
        return m
  return None


def source_entry(src_root, m_name, restricted):
  """(entry, xml path) of a module in a source channel folder: from
  available.xml, or for a module restricted by ONLY_ON from restricted.xml.
  (None, path) if listed in neither."""
  files = ['available.xml'] + ([RESTRICTED_XML] if restricted else [])
  for fn in files:
    fp = os.path.join(src_root, fn)
    if os.path.exists(fp):
      m = find_module(xml.dom.minidom.parse(fp), m_name)
      if m is not None:
        return m, fp
  return None, os.path.join(src_root, files[-1])


def allowed_targets(plugins_path, m_name):
  """The channels a module may be promoted to."""
  only = read_only_on(plugins_path).get(m_name)
  if only:
    return [c for c in only if c in CHANNEL_TAGS and c != 'dev']
  return ORDER[1:]


def child_text(el, tag):
  c = el.getElementsByTagName(tag)
  if c and c[0].firstChild:
    return c[0].firstChild.wholeText.strip()
  return None


def set_child_text(dom, el, tag, text):
  c = el.getElementsByTagName(tag)
  if c:
    if c[0].firstChild:
      c[0].firstChild.replaceWholeText(text)
    else:
      c[0].appendChild(dom.createTextNode(text))
  else:
    n = dom.createElement(tag)
    n.appendChild(dom.createTextNode(text))
    el.appendChild(n)


def promote_one(plugins_path, src_tag, dst_tag, module, m_name, dry, restricted=False):
  src_root = os.path.join(plugins_path, src_tag)
  dst_root = os.path.join(plugins_path, dst_tag)
  src_dir = os.path.join(src_root, module)
  dst_dir = os.path.join(dst_root, module)
  if not os.path.isdir(src_dir):
    print("  %s: not on %s, skipped" % (module, src_tag))
    return True
  if not os.path.isdir(dst_root):
    print("  NOTE: %s does not exist on the server, so this Python build "
          "is not promoted (create the folder with an available.xml first)"
          % dst_root)
    return True

  dst_xml_p = os.path.join(dst_root, 'available.xml')
  dst_dom = xml.dom.minidom.parse(dst_xml_p)
  src_m, src_xml_p = source_entry(src_root, m_name, restricted)
  if src_m is None:
    print("  %s is not listed in %s" % (m_name, src_xml_p))
    return False
  stamp = child_text(src_m, 'release') or get_current_timestamp()

  def release_of(d):
    try:
      with open(os.path.join(d, 'release')) as f:
        return f.read().strip()
    except OSError:
      return None
  src_rel = release_of(src_dir)
  if src_rel and src_rel == release_of(dst_dir):
    print("  %s: release %s is already there, nothing to do" % (dst_tag, src_rel))
    return True
  print("  %s -> %s (release %s)" % (src_dir, dst_dir, stamp))
  if dry:
    return True

  # copy into a temp folder first, then swap, so a failed copy never leaves
  # a half-updated module behind
  tmp_dir = dst_dir + '.promote-tmp'
  if os.path.exists(tmp_dir):
    shutil.rmtree(tmp_dir)
  shutil.copytree(src_dir, tmp_dir,
                  ignore=shutil.ignore_patterns('.git', '.gitignore'))
  # keep what was there (one backup per plugin, .git included) so a promote
  # can be undone by renaming it back
  backup = dst_dir + '.before-promote'
  if os.path.exists(dst_dir):
    if os.path.exists(backup):
      shutil.rmtree(backup)
    os.rename(dst_dir, backup)
    print("  previous version kept as %s" % backup)
  os.rename(tmp_dir, dst_dir)

  dst_m = find_module(dst_dom, m_name)
  if dst_m is None:
    # new on this channel: take the whole entry from the source
    root = dst_dom.documentElement
    root.appendChild(dst_dom.importNode(src_m, True))
    print("  added %s to %s" % (m_name, dst_xml_p))
  else:
    set_child_text(dst_dom, dst_m, 'release', stamp)
    mr = child_text(src_m, 'min_revision')
    if mr:
      set_child_text(dst_dom, dst_m, 'min_revision', mr)
  shutil.copy2(dst_xml_p, dst_xml_p + '.before-promote')
  with open(dst_xml_p, 'w') as f:
    f.write(dst_dom.toxml())
  return True


API_URL = "http://www2.olex2.org/olex2-distro/%s/update/api.txt"


def _import_olex2_api():
  """olex2_api.py: next to this script (util/scripts in svn, and on the
  plugin server)."""
  here = os.path.dirname(os.path.abspath(__file__))
  for p in (here,):
    if os.path.exists(os.path.join(p, 'olex2_api.py')):
      if p not in sys.path:
        sys.path.insert(0, p)
      import olex2_api
      return olex2_api
  return None


def api_check(plugins_path, module, src, dst):
  """True = compatible, False = names missing, None = could not check."""
  olex2_api = _import_olex2_api()
  if olex2_api is None:
    print("WARNING: olex2_api.py not found next to promote.py; API not checked.")
    return None
  variants = py_variants(plugins_path, CHANNEL_TAGS[src])
  src_dir = None
  for sfx in variants:
    d = os.path.join(plugins_path, CHANNEL_TAGS[src] + sfx, module)
    if os.path.isdir(d):
      src_dir = d
      break
  if src_dir is None:
    return None
  url = distro_file(dst, 'api.txt')
  if not url:
    # a side channel has no distro here: its list is kept with the plugins
    fp = os.path.join(plugins_path, 'api', CHANNEL_TAGS[dst] + '.txt')
    url = fp if os.path.exists(fp) else API_URL % CHANNEL_TAGS[dst]
  try:
    olex2_api.load_api(url)
  except Exception as e:
    print("WARNING: no API list for %s (%s: %s); API not checked." % (dst, url, e))
    return None
  ok = olex2_api.check(src_dir, url)
  # modules of other plugins (StructureCheckingAddon runs on CifPlus)
  others = {}
  olex2_api.plugin_uses(src_dir, set(), others)
  for plugin, mod in sorted(others):
    there = os.path.join(plugins_path, CHANNEL_TAGS[dst], plugin, mod)
    if not any(os.path.exists(there + e) for e in ('.py', '.pyc', os.sep)):
      print("MISSING on %s: %s of %s; promote that plugin first" % (dst, mod, plugin))
      ok = False
  return ok


def promote(plugins_path, module, src, dst, yes=False, dry=False,
            ignore_api=False):
  if module.startswith('plugin-'):
    m_name = module[7:]
  else:
    m_name = module
    module = 'plugin-' + module
  for c in (src, dst):
    if c not in CHANNEL_TAGS:
      print("Unknown channel '%s' (use %s)" % (c, ', '.join(ORDER + sorted(SIDE_TAGS))))
      return False
  allowed = allowed_targets(plugins_path, m_name)
  restricted = m_name in read_only_on(plugins_path)
  if dst not in allowed:
    if dst in SIDE_TAGS:
      print("REFUSED: %s takes only modules that name it in ONLY_ON." % dst)
    else:
      print("REFUSED: %s may go only to %s (ONLY_ON)." % (m_name, ", ".join(allowed) or "nowhere"))
    return False
  if dst in SIDE_TAGS or src in SIDE_TAGS:
    if src != 'dev':
      print("A side channel takes modules from the dev only: %s -> %s" % (src, dst))
      return False
  elif ORDER.index(dst) <= ORDER.index(src):
    print("Can only promote upwards: %s -> %s" % (src, dst))
    return False

  # compatibility guard
  src_m, src_xml_p = source_entry(os.path.join(plugins_path, CHANNEL_TAGS[src]),
                                  m_name, restricted)
  if src_m is None:
    print("%s is not released on %s" % (m_name, src))
    return False
  min_rev = child_text(src_m, 'min_revision')
  core_rev = read_channels(plugins_path).get(dst)
  if min_rev and core_rev:
    if core_rev < int(min_rev):
      print("REFUSED: %s needs core revision %s, %s runs %s."
            % (m_name, min_rev, dst, core_rev))
      return False
    print("Compatible: needs core %s, %s runs %s." % (min_rev, dst, core_rev))
  elif not min_rev:
    pass  # optional; the API check below does the real work
  else:
    print("WARNING: no '%s' line in CHANNELS; cannot check against "
          "min_revision %s." % (dst, min_rev))

  # API check: does the target core have every core name the plugin uses?
  if ignore_api:
    print("API check skipped (--ignore-api).")
  else:
    api_ok = api_check(plugins_path, module, src, dst)
    if api_ok is False:
      print("REFUSED: the %s core lacks names %s uses (listed above). "
            "Use --ignore-api only if those uses are guarded." % (dst, m_name))
      return False

  print("Promote %s: %s -> %s%s" % (m_name, src, dst, " (dry run)" if dry else ""))
  if not dry and not yes and not query_yes_no("Continue?", "no"):
    return False
  ok = True
  for sfx in py_variants(plugins_path, CHANNEL_TAGS[src]):
    ok = promote_one(plugins_path, CHANNEL_TAGS[src] + sfx,
                     CHANNEL_TAGS[dst] + sfx, module, m_name, dry, restricted) and ok
  if ok and not dry:
    print("To undo (in each channel folder): move plugin-%s.before-promote back"
          " to plugin-%s and available.xml.before-promote back to"
          " available.xml." % (m_name, m_name))
  return ok


if __name__ == '__main__':
  parser = OptionParser(usage='promote.py module alpha|beta|release|ac7 [--from dev|alpha]\n'
                               '       promote.py module --targets')
  parser.add_option('--plugins-path', dest='plugins_path',
                    default="/var/www/plugins",
                    help='the directory that contains the channel folders')
  parser.add_option('--from', dest='src', default='dev',
                    help='channel to copy from (default: dev)')
  parser.add_option('-y', dest='yes', action='store_true', default=False,
                    help='do not ask before copying')
  parser.add_option('-n', '--dry-run', dest='dry', action='store_true',
                    default=False, help='show what would happen, change nothing')
  parser.add_option('--ignore-api', dest='ignore_api', action='store_true',
                    default=False,
                    help='promote even if the target core lacks names the '
                         'plugin uses (only for guarded uses)')
  parser.add_option('--targets', dest='targets', action='store_true',
                    default=False,
                    help='print the channels this module may go to (one line) and stop')
  options, args = parser.parse_args()
  if options.targets and len(args) == 1:
    name = args[0][7:] if args[0].startswith('plugin-') else args[0]
    print(' '.join(allowed_targets(options.plugins_path, name)))
    exit(0)
  if len(args) != 2:
    parser.print_usage()
    exit(1)
  exit(0 if promote(options.plugins_path, args[0], options.src, args[1],
                    options.yes, options.dry, options.ignore_api) else 1)
