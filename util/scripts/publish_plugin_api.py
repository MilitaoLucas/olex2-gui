"""Publish update/api.txt for an Olex2 distro channel (used by promote.py).

Adds ONE file, <web_directory>/<tag>/update/api.txt, and touches nothing
else.  The list is made from the Python files the channel really ships:
<tag>/update/ is an Olex2 root (util/pyUtil, version.txt), and that tree
is scanned as it is.

Do NOT trust version.txt for the code: in Nov 2026 the release and alpha
said "SVN Revision No. 7903" but shipped a much older util/pyUtil (no
gui/disorder).  A list made from svn r7903 then let a plugin through
that broke on the release.  --from-svn (the old way: export that
revision of util/pyUtil from svn and scan it) is kept for comparison only.

  python3 publish_plugin_api.py 1.5-alpha 1.5-beta 1.5     (one or more tags)
  python3 publish_plugin_api.py 1.5 -n                     (dry run)

Re-running is cheap and harmless: the list is made again and written only
when it differs from the one there.  Run it after every unleash (or from
cron).  Set WEB_DIRECTORY below once for the server, or pass
--web_directory.

Needs: olex2_api.py next to this script (and svn only for --from-svn).
"""
# on the plugin server, next to /var/www/plugins; holds 1.5-alpha, 1.5, ...
# (the dev distro is published elsewhere; it is never a promote target)
WEB_DIRECTORY = '/var/distro/www'
SVN_URL = 'https://svn.olex2.org/olex2-gui/trunk'

import os
import sys
import shutil
import subprocess
import tempfile
from optparse import OptionParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import olex2_api


def published_revision(update_dir):
  fp = os.path.join(update_dir, 'version.txt')
  with open(fp) as f:
    return int(f.read().split()[-1])


def read_lines(fp):
  try:
    with open(fp, encoding='utf-8') as f:
      return f.read().splitlines()
  except OSError:
    return None


def lines_from_svn(svn_url, rev):
  url = svn_url.rstrip('/') + '/util/pyUtil'
  tmp = tempfile.mkdtemp(prefix='olex2api-')
  try:
    root = os.path.join(tmp, 'r%d' % rev)
    os.makedirs(os.path.join(root, 'util'))
    print("  exporting %s@%d ..." % (url, rev))
    subprocess.check_call(['svn', 'export', '-q', '-r', str(rev), url,
                           os.path.join(root, 'util', 'pyUtil')])
    with open(os.path.join(root, 'version.txt'), 'w') as f:
      f.write('SVN Revision No. %d' % rev)
    return olex2_api.make_api(root)
  finally:
    shutil.rmtree(tmp, ignore_errors=True)


def publish(web_directory, svn_url, tag, dry, from_svn):
  update_dir = os.path.join(web_directory, tag, 'update')
  if not os.path.isdir(update_dir):
    print("%s: no folder %s, skipped" % (tag, update_dir))
    return True
  try:
    rev = published_revision(update_dir)
  except (OSError, ValueError, IndexError) as e:
    print("%s: cannot read version.txt (%s), skipped" % (tag, e))
    return False

  if from_svn:
    source = 'svn r%d (NOT the shipped files)' % rev
    lines = lines_from_svn(svn_url, rev)
  else:
    if not os.path.isdir(os.path.join(update_dir, 'util', 'pyUtil')):
      print("%s: no util/pyUtil in %s, skipped" % (tag, update_dir))
      return False
    source = 'shipped files in %s' % update_dir
    lines = olex2_api.make_api(update_dir)
  # line 1 stays '# revision N' (read by promote.py / olex2_api.load_api)
  lines.insert(1 if lines and lines[0].startswith('# revision') else 0,
               '# source: ' + source)

  target = os.path.join(update_dir, 'api.txt')
  old = read_lines(target)
  if old == lines:
    print("%s: api.txt unchanged (%d names, revision %d)"
          % (tag, len(lines), rev))
    return True
  if old is None:
    what = 'create'
  else:
    o, n = set(old), set(lines)
    what = 'replace: %d names gone, %d new' % (
      len([l for l in o - n if not l.startswith('#')]),
      len([l for l in n - o if not l.startswith('#')]))
  print("%s: %d names from %s -> %s [%s]"
        % (tag, len(lines), source, target, what))
  if dry:
    print("%s: dry run, nothing written" % tag)
    return True
  # write next to the target, then rename: never a half-written api.txt
  part = target + '.part'
  with open(part, 'w', encoding='utf-8') as f:
    f.write('\n'.join(lines) + '\n')
  os.replace(part, target)
  print("%s: written" % tag)
  return True


if __name__ == '__main__':
  parser = OptionParser(usage='publish_plugin_api.py [options] tag [tag ...]')
  parser.add_option('--web_directory', dest='web_directory',
                    default=WEB_DIRECTORY,
                    help='folder that holds the channel folders (default %default)')
  parser.add_option('--svn_url', dest='svn_url', default=SVN_URL,
                    help='svn root, only for --from-svn (default %default)')
  parser.add_option('--from-svn', dest='from_svn', action='store_true',
                    default=False,
                    help='make the list from svn at the version.txt revision '
                         'instead of the shipped files (for comparison only)')
  parser.add_option('-n', '--dry-run', dest='dry', action='store_true',
                    default=False, help='write nothing, show what would happen')
  parser.add_option('-f', '--force', dest='force', action='store_true',
                    default=False, help='ignored (kept for old command lines)')
  options, tags = parser.parse_args()
  if not tags:
    parser.print_help()
    sys.exit(2)
  ok = True
  for t in tags:
    try:
      ok = publish(os.path.expanduser(options.web_directory),
                   options.svn_url, t, options.dry,
                   options.from_svn) and ok
    except subprocess.CalledProcessError as e:
      print("%s: svn failed: %s" % (t, e))
      ok = False
  sys.exit(0 if ok else 1)
