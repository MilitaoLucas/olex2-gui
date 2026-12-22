"""
gui/help/help_index.py

Builds and reads the help index: help ID -> HTML, compiled from help
markdown files. Plain Python (no Olex2 imports). Olex2 builds it itself
on the first help lookup and caches it in DataDir() (gui.help); it is not
shipped or kept in svn. From the command line (checks, tests):

    python util/pyUtil/gui/help/help_index.py <Olex2 BaseDir>
    python util/pyUtil/gui/help/help_index.py <Olex2 BaseDir> --check
        (list the 'i' buttons in the GUI files that have no help)
    python util/pyUtil/gui/help/help_index.py <Olex2 BaseDir> --export-web=<website folder>
        (the help entries the website pages use, see export_web())

Help files
----------
Only files named  *.help.md  are help. They live anywhere under
util/pyUtil -- next to the code they describe (e.g.
gui/moiety/moiety.help.md) or in the central gui/help/gui/EN tree. READMEs
and other notes are plain .md files and never become help.

Each top-level heading starts one help entry; its ID is the heading in
upper case with spaces as underscores ("# Moiety" -> MOIETY, which the
'i' button of tool h3-moiety looks up). Images are referenced relative to
the help file (![0.5 caption](images/x.png): optional leading number = width
as a fraction of the help box) and should sit next to it.

Translations
------------
A translated help file has the same name in a folder named by the language
code: gui/help/gui/DE/work/naming.help.md for gui/help/gui/EN/work/naming.help.md,
gui/moiety/DE/moiety.help.md for gui/moiety/moiety.help.md.  Top-level
headings are IDs and stay in English; everything else is translated.  In
that language its entries replace the English ones by ID; anything not
translated stays English.  Images not next to the translation are taken
from the English file's folder.  Two-capital folders other than EN are
language folders and never part of the English help.

An entry whose heading ends in "-target" (e.g. "# start-target") is raw
text, not markdown -- kept from the original format. Text before the first
heading (YAML front matter, [comment]: <...> lines) is ignored.

Index
-----
DataDir()/help_index.json (the command line writes it next to this file):
    {"version": 1,
     "entries": {ID: {"html": ..., "src": path relative to BaseDir}},
     "files": {path relative to BaseDir: mtime}}
Image tags are stored as markers {{HELPIMG|src|width_fraction|alt}} with
src relative to BaseDir; they are turned into HTML when shown (the width
depends on the window), see gui.help.
"""

import json
import os
import re
import sys

HELP_SUFFIX = '.help.md'

# Help files from before the *.help.md convention (relative to util/pyUtil),
# mostly in modules / plugins maintained elsewhere. They are compiled like
# *.help.md; remove an entry once its file has been renamed.
LEGACY_HELP_FILES = (
  'AC7/AC.md',
  'AC7d/AC.md',
  'ACED/ACED.md',
  'ACEDd/ACED.md',
  'ACED7d/ACED.md',
  'DispRadial/DispRadial.md',
  'FragmentDB/fragmentdb.md',
  'NoSpherA2/harp.md',
  'PluginLib/plugin-DrawPlus/drawplus.md',
  'PluginLib/plugin-SISYPHOS/sisyphos.md',
)
INDEX_NAME = 'help_index.json'
INDEX_VERSION = 4   # 2: 'draft'; 3: 'fp' / 'en_fp' (translation up to date?); 4: paragraph breaks kept
SKIP_DIRS = {'.git', '.svn', '__pycache__'}

_here = os.path.dirname(os.path.abspath(__file__))


def _markdown2():
  try:
    from . import markdown2
  except (ImportError, ValueError):  # run as a script (Python 2 raises ValueError)
    if _here not in sys.path:
      sys.path.insert(0, _here)
    import markdown2
  return markdown2


def legacy_help_files(base_dir, under=None):
  """The LEGACY_HELP_FILES that exist (only those below `under` if given)."""
  root = os.path.join(base_dir, 'util', 'pyUtil')
  out = []
  for rel in LEGACY_HELP_FILES:
    p = os.path.normpath(os.path.join(root, rel))
    if os.path.isfile(p) and (under is None or
        os.path.normcase(p).startswith(os.path.normcase(os.path.normpath(under)) + os.sep)):
      out.append(p)
  return out


def is_language_dir(name):
  """A folder of translated help: two capitals other than EN (DE, FR, ...)."""
  return len(name) == 2 and name.isalpha() and name.isupper() and name != 'EN'


_LANG_SUFFIX = re.compile(r'\.([A-Z]{2})' + re.escape(HELP_SUFFIX) + '$')


def file_language(name):
  """'DE' for a translation named like plugin.DE.help.md (the form plugins
  use, next to plugin.help.md), else None."""
  m = _LANG_SUFFIX.search(name)
  return m.group(1) if m and m.group(1) != 'EN' else None


def find_help_files(root, all_md=False, lang=None, follow_links=False):
  """Help files under root (*.help.md; every *.md with all_md=True).
  lang=None: the English help; language folders and *.XX.help.md skipped.
  lang='DE': the translations only -- files inside DE folders and files
  named *.DE.help.md.
  follow_links=True: also look inside linked folders (the plugins a
  development tree has as junctions in PluginLib)."""
  out = []
  for folder, dirs, files in os.walk(root, followlinks=follow_links):
    dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith('_')
               and (not is_language_dir(d) or d == lang)]
    in_lang_dir = bool(lang) and lang in os.path.normpath(folder).split(os.sep)
    for f in files:
      fl = file_language(f)
      if lang:
        if not (fl == lang or (in_lang_dir and fl is None and f.endswith(HELP_SUFFIX))):
          continue
      elif fl:
        continue
      if f.endswith(HELP_SUFFIX) or (all_md and f.endswith('.md')):
        out.append(os.path.join(folder, f))
  return sorted(out)


def _english_dir(md_dir):
  """The folder of the English original of a translated help file:
  .../gui/DE/work -> .../gui/EN/work; .../moiety/DE -> .../moiety."""
  parts = os.path.normpath(md_dir).split(os.sep)
  for i in range(len(parts) - 1, -1, -1):
    if is_language_dir(parts[i]):
      en = parts[:i] + ['EN'] + parts[i + 1:]
      if os.path.isdir(os.sep.join(en)):
        return os.sep.join(en)
      return os.sep.join(parts[:i] + parts[i + 1:])
  return None


def help_id(heading):
  return heading.strip().lstrip('#').strip().replace(' ', '_').upper()


_IMG = re.compile(r'<img[^>]*\bsrc="([^"]+)"[^>]*\balt="([^"]*)"[^>]*>')


def _image_markers(html, md_dir, base_dir):
  """<img> -> {{HELPIMG|src rel. to base_dir|width fraction|alt}}."""
  def repl(m):
    src, alt = m.group(1), m.group(2)
    width = 1.0
    first = alt.split(' ', 1)
    if len(first) == 2:
      try:
        width = float(first[0])
        alt = first[1]
      except ValueError:
        pass
    path = os.path.normpath(os.path.join(md_dir, src))
    if not os.path.exists(path):   # a translation: the English file's images
      en = _english_dir(md_dir)
      if en and os.path.exists(os.path.join(en, src)):
        path = os.path.normpath(os.path.join(en, src))
    rel = os.path.relpath(path, base_dir).replace(os.sep, '/')
    return '{{HELPIMG|%s|%s|%s}}' % (rel, width, alt.replace('|', ' '))
  return _IMG.sub(repl, html)


# An entry written by Claude from the code and not yet reviewed has this line
# right under its heading.  Deleting the line approves the entry.
DRAFT_MARKER = 'Draft by Claude, written from the code - not yet reviewed'
_DRAFT_LINE = re.compile(r'^[ \t]*[*_]?[ \t]*' + re.escape(DRAFT_MARKER) + r'\.?[ \t]*[*_]?[ \t]*$',
                         re.IGNORECASE | re.MULTILINE)


# A translated entry records the English it was made from: the line
#   [comment]: < en-fp: 1a2b3c4d >
# right under its heading, with the fingerprint (fingerprint()) of the English
# entry.  When the English changes, the translation is out of date.
_FP_LINE = re.compile(r'^[ \t]*\[comment\]:[ \t]*<[ \t]*en-fp:[ \t]*([0-9a-f]{8})[ \t]*>[ \t]*$',
                      re.MULTILINE)


# The same help file is also shown on the OlexSys website (export_web()).
# Parts that belong to only one of the two are marked with lines that are
# invisible in any markdown viewer (empty link definitions):
#   [web]: <>      ...   [/web]: <>      website only, dropped here
#   [olex2]: <>    ...   [/olex2]: <>    help box only, dropped on the website
# The markers stand on lines of their own, with blank lines around them.
_WEB_BLOCK = re.compile(r'^[ \t]*\[web\]:[ \t]*<>[ \t]*\n.*?^[ \t]*\[/web\]:[ \t]*<>[ \t]*(\n|\Z)',
                        re.MULTILINE | re.DOTALL)
_OLEX2_MARK = re.compile(r'^[ \t]*\[/?olex2\]:[ \t]*<>[ \t]*(\n|\Z)', re.MULTILINE)
# Where the tool is in Olex2, for the website byline (one line under the
# heading, '/' between the levels):  [location]: < Work / Toolbox Work / Finishing >
_LOCATION_LINE = re.compile(r'^[ \t]*\[location\]:[ \t]*<[^\n]*>[ \t]*(\n|\Z)', re.MULTILINE)


def strip_web(text):
  """The text as the help box shows it: website-only blocks and location
  lines removed, help-only markers taken out (their content stays)."""
  text = text.replace('\r\n', '\n')
  return _LOCATION_LINE.sub('', _OLEX2_MARK.sub('', _WEB_BLOCK.sub('', text)))


def fingerprint(body):
  """8 hex digits for the text of an entry (markers removed, whitespace
  ignored): what a translation records as its en-fp.  Website-only text is
  not part of it -- translations are for the help box."""
  import hashlib
  body = _FP_LINE.sub('', _DRAFT_LINE.sub('', strip_web(body)))
  norm = ' '.join(body.replace('@@', '##').split())
  return hashlib.sha1(norm.encode('utf-8')).hexdigest()[:8]


def parse_help_file(path, base_dir):
  """[(ID, html)] for one help file."""
  return [(hid, html) for hid, html, meta in parse_help_entries(path, base_dir)]


def parse_help_entries(path, base_dir):
  """[(ID, html, meta)] for one help file.  meta: 'fp' (fingerprint of the
  entry), 'draft' (True if it carries DRAFT_MARKER), 'en_fp' (the en-fp line
  of a translation, or None); both marker lines are taken out of the html."""
  md = _markdown2()
  with open(path, encoding='utf8', errors='ignore') as f:
    text = strip_web(f.read())
  md_dir = os.path.dirname(path)
  # protect sub-headings, then split on top-level headings
  text = text.replace('####', '@@@@').replace('###', '@@@').replace('##', '@@')
  out = []
  # chunk 0 is whatever precedes the first heading (YAML front matter,
  # [comment] lines, ...): a preamble, never a help entry
  for item in ('\n' + text).split('\n#')[1:]:
    item = item.strip()
    if not item:
      continue
    lines = item.split('\n')
    hid = help_id(lines[0])
    if not hid:
      continue
    body = '\n'.join(lines[1:])
    meta = {'fp': fingerprint(body), 'draft': bool(_DRAFT_LINE.search(body)), 'en_fp': None}
    m = _FP_LINE.search(body)
    if m:
      meta['en_fp'] = m.group(1)
    if meta['draft'] or m:
      body = _FP_LINE.sub('', _DRAFT_LINE.sub('', body))
      item = lines[0] + '\n' + body
    if '-target\n' in item:
      html = item.split('-target\n', 1)[1].strip()
    else:
      body = body.replace('@@@@', '####').replace('@@@', '###').replace('@@', '##').replace('|', '||')
      html = md.markdown(body, extras=['wiki-tables', 'fenced-code-blocks'])
      html = _image_markers(html, md_dir, base_dir)
      html = html.replace('\\$', '$').replace('$', '\\$').replace('\\$spy', '$spy')
    # a paragraph break as <br><br>: format_html drops the newlines, so
    # without it every paragraph after the first ran into the one before
    html = re.sub(r'</p>\s*<p>', '<br><br>', html.strip())
    html = html.replace('<p>', '').replace('</p>', '')
    html = html.replace('<table><tbody><tr><td>',
                        "<table width='100%%'><tbody><tr><td width='25%%'>")
    out.append((hid, html, meta))
  return out


def build(paths, base_dir, entries=None, files=None):
  """
  Add the help in `paths` to entries/files (new dicts if None).
  Returns (entries, files, duplicates): duplicates lists
  (ID, earlier src, later src) -- the later one wins.
  """
  entries = {} if entries is None else entries
  files = {} if files is None else files
  duplicates = []
  for path in paths:
    rel = os.path.relpath(path, base_dir).replace(os.sep, '/')
    # entries from an earlier version of this file are replaced
    for hid in [k for k, v in entries.items() if v['src'] == rel]:
      del entries[hid]
    for hid, html, meta in parse_help_entries(path, base_dir):
      if hid in entries and entries[hid]['src'] != rel:
        duplicates.append((hid, entries[hid]['src'], rel))
      entries[hid] = {'html': html, 'src': rel, 'fp': meta['fp']}
      if meta['draft']:
        entries[hid]['draft'] = True
      if meta['en_fp']:
        entries[hid]['en_fp'] = meta['en_fp']
    files[rel] = os.path.getmtime(path)
  return entries, files, duplicates


def refresh(index, paths, base_dir):
  """
  Bring index ({'entries', 'files'}) up to date with the help files `paths`:
  files that are new or changed (by mtime) are compiled, entries of files no
  longer in `paths` are dropped.  Returns (changed, duplicates).
  """
  entries, files = index.setdefault('entries', {}), index.setdefault('files', {})
  by_rel = {os.path.relpath(p, base_dir).replace(os.sep, '/'): p for p in paths}
  gone = [rel for rel in files if rel not in by_rel]
  for rel in gone:
    del files[rel]
    for hid in [k for k, v in entries.items() if v['src'] == rel]:
      del entries[hid]
  stale = [p for rel, p in by_rel.items() if files.get(rel) != os.path.getmtime(p)]
  dups = build(stale, base_dir, entries, files)[2] if stale else []
  index['version'] = INDEX_VERSION
  return bool(gone or stale), dups


def core_help_files(base_dir, lang=None):
  """The *.help.md (and legacy help) files of Olex2 itself; with lang, its
  translations into that language."""
  root = os.path.join(base_dir, 'util', 'pyUtil')
  if lang:
    return find_help_files(root, lang=lang)
  return find_help_files(root) + legacy_help_files(base_dir)


def build_index(base_dir):
  """Index of all *.help.md under util/pyUtil of an Olex2 BaseDir."""
  root = os.path.join(base_dir, 'util', 'pyUtil')
  paths = find_help_files(root) + legacy_help_files(base_dir)
  entries, files, dups = build(paths, base_dir)
  return {'version': INDEX_VERSION, 'entries': entries, 'files': files}, dups


# ---------------------------------------------------------------------------
# Help files for the website
# ---------------------------------------------------------------------------

WEB_INDEX_NAME = 'index.json'
WEB_TEXT_DIR = os.path.join('assets', 'olex2-help')    # read by the build, not published
WEB_IMAGE_DIR = os.path.join('static', 'olex2-help')   # published as /olex2-help/...
_MD_IMAGE = re.compile(r'!\[[^\]]*\]\(\s*([^)\s]+)')
_ENTRY_START = re.compile(r'^#[ \t]+(.+?)[ \t]*#*[ \t]*$', re.MULTILINE)
_SITE_HELP_ID = re.compile(r'\{\{[%<]\s*olexhelp\s+"([^"]+)"')


def site_help_ids(site_dir):
  """{ID: [page paths]} of the help entries the website pages ask for with
  {{% olexhelp "ID" %}}."""
  out = {}
  content = os.path.join(site_dir, 'content')
  for folder, dirs, files in os.walk(content):
    dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
    for f in files:
      if f.endswith(('.md', '.html')):
        p = os.path.join(folder, f)
        with open(p, encoding='utf8', errors='ignore') as fh:
          for hid in _SITE_HELP_ID.findall(fh.read()):
            out.setdefault(hid, []).append(os.path.relpath(p, site_dir).replace(os.sep, '/'))
  return out


def split_entries(text):
  """[(ID, text of the entry incl. its heading)] of a help file, in order."""
  text = text.replace('\r\n', '\n')
  starts = [(m.start(), help_id(m.group(1))) for m in _ENTRY_START.finditer(text)]
  return [(hid, text[a:b].rstrip() + '\n')
          for (a, hid), (b, _) in zip(starts, starts[1:] + [(len(text), None)])]


def export_web(base_dir, site_dir):
  """Put the help entries that the website's pages use into the website:
  their text in <site>/assets/olex2-help (only those entries, each file at its
  path relative to util/pyUtil), their images and screenshots in
  <site>/static/olex2-help, and assets/olex2-help/index.json:
  {"entries": {ID: path}, "screenshots": ..., "revisions": ..., "pages": ...}.
  Nothing else leaves Olex2: a page asking for an entry is the decision to
  publish it.  Both folders are rewritten from scratch.
  Returns (entries, missing IDs)."""
  import shutil
  if not os.path.isdir(os.path.join(site_dir, 'content')):
    raise ValueError("not a Hugo site (no content folder): %s" % site_dir)
  root = os.path.join(base_dir, 'util', 'pyUtil')
  wanted = site_help_ids(site_dir)
  found = {}    # ID -> (rel path, entry text, md_dir); the first file wins (core before plugins)
  # follow_links: plugins kept in their own repositories are junctions in PluginLib
  for path in find_help_files(root, follow_links=True) + legacy_help_files(base_dir):
    with open(path, encoding='utf8', errors='ignore') as f:
      entries = split_entries(f.read())
    for hid, text in entries:
      if hid in wanted and hid not in found:
        found[hid] = (os.path.relpath(path, root).replace(os.sep, '/'), text,
                      os.path.dirname(path))
  text_dir = os.path.join(site_dir, WEB_TEXT_DIR)
  image_dir = os.path.join(site_dir, WEB_IMAGE_DIR)
  for d in (text_dir, image_dir):
    if os.path.isdir(d):
      shutil.rmtree(d)
    os.makedirs(d)
  files, screenshots, images = {}, {}, set()
  for hid, (rel, text, md_dir) in sorted(found.items()):
    files.setdefault(rel, []).append(text)
    for src in _MD_IMAGE.findall(text):
      if '://' not in src and not src.startswith('/'):
        img = os.path.normpath(os.path.join(md_dir, src))
        if os.path.isfile(img):
          images.add(img)
    shots = find_screenshots(md_dir, hid)
    if shots:
      images.update(shots.values())
      screenshots[hid] = {k: os.path.relpath(v, root).replace(os.sep, '/')
                          for k, v in shots.items()}
  for rel, texts in files.items():
    dest = os.path.join(text_dir, rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, 'w', encoding='utf8', newline='\n') as f:
      f.write('\n'.join(texts))
  for img in images:
    dest = os.path.join(image_dir, os.path.relpath(img, root))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copyfile(img, dest)
  entries = {hid: v[0] for hid, v in found.items()}
  with open(os.path.join(text_dir, WEB_INDEX_NAME), 'w', encoding='utf8') as f:
    json.dump({'entries': entries, 'screenshots': screenshots,
               'revisions': svn_revisions(root, sorted(files)),
               'pages': {hid: wanted[hid] for hid in entries}},
              f, indent=1, sort_keys=True)
  missing = {hid: pages for hid, pages in wanted.items() if hid not in found}
  return entries, missing


SCREENSHOT_DIR = '_screenshots'   # '_': sorts apart from the language folders
_SCREENSHOT_EXT = ('.png', '.jpg', '.jpeg', '.webp')


def find_screenshots(md_dir, hid):
  """Screenshots of help entry `hid` for the website, in a
  folder next to its help file (_screenshots), named after the entry in lower case:
  moiety_formula_light.png and moiety_formula_dark.png (one per theme), or
  moiety_formula.png (for both).  Returns {'light': path, 'dark': path},
  {'any': path} or {}."""
  folder = os.path.join(md_dir, SCREENSHOT_DIR)
  if not os.path.isdir(folder):
    return {}
  names = {f.lower(): f for f in os.listdir(folder)}
  out = {}
  for key, suffix in (('light', '_light'), ('dark', '_dark'), ('any', '')):
    for ext in _SCREENSHOT_EXT:
      name = names.get(hid.lower() + suffix + ext)
      if name:
        out[key] = os.path.join(folder, name)
        break
  if 'light' in out or 'dark' in out:
    out.pop('any', None)
  return out


def svn_revisions(root, rels):
  """{rel: {'rev': last-changed svn revision or None, 'state': svn status
  ('normal', 'modified', 'unversioned', ...)}} for files below root, so that
  the website knows which version of the help it shows.  {} without svn."""
  import subprocess
  import xml.etree.ElementTree as ET
  if not rels:
    return {}
  out = {r: {'rev': None, 'state': 'unversioned'} for r in rels}
  def run(*args):
    return subprocess.run(['svn'] + list(args) + ['--xml'] + rels, cwd=root,
                          capture_output=True, text=True).stdout
  try:
    info, status = run('info'), run('status', '-v')
  except OSError as e:
    print("help_index: no svn revisions for the website help (%s)" % e)
    return {}
  if '<entry' not in info:
    return {}   # not an svn working copy (an export, the tests)
  def key(path):
    return os.path.relpath(os.path.join(root, path), root).replace(os.sep, '/')
  try:
    for entry in ET.fromstring(info).iter('entry'):
      commit = entry.find('commit')
      k = key(entry.get('path'))
      if k in out and commit is not None:
        out[k]['rev'] = int(commit.get('revision'))
    for entry in ET.fromstring(status).iter('entry'):
      k, wc = key(entry.get('path')), entry.find('wc-status')
      if k in out and wc is not None:
        out[k]['state'] = wc.get('item')
  except ET.ParseError as e:   # not a working copy, svn error text
    print("help_index: could not read svn output for the website help (%s)" % e)
    return {}
  return out


def write_index(index, path):
  tmp = path + '.tmp'
  with open(tmp, 'w', encoding='utf8') as f:
    json.dump(index, f, indent=0, sort_keys=True, ensure_ascii=False)
  os.replace(tmp, path)


def read_index(path):
  """The index at path, or None if missing / another version."""
  try:
    with open(path, encoding='utf8') as f:
      index = json.load(f)
  except (OSError, ValueError):
    return None
  if index.get('version') != INDEX_VERSION:
    return None
  return index


# ---------------------------------------------------------------------------
# Which 'i' buttons have no help?
# ---------------------------------------------------------------------------

_BUTTON_EXT = re.compile(r'help_ext=([^;>]+?)\s*;([^>]*)')
_BUTTON_H3 = re.compile(r'tool-h3[^;]*;image=(h3-[^;#]+);([^>]*)')
_TAB_PREFIXES = ('work-', 'view-', 'info-', 'tools-', 'aio-', 'home-')


def lookup_ids(name, scope=None):
  """The IDs the help box tries for a button name (as gui.help does)."""
  for pre in _TAB_PREFIXES:
    if name.startswith(pre):
      name = name[len(pre):]
      break
  hid = name.replace('h3-', '').upper().replace('-', '_').replace(' ', '_')
  hid = re.sub(r'_?%\(N\)S$', '_1', hid)      # numbered rows made at run time
  out = ['%s_%s' % (scope.upper(), hid)] if scope else []
  out.append(hid)
  m = re.match(r'^(.*)_\d+$', hid)
  if m:
    out.append(m.group(1))
  return out


def check_buttons(base_dir, entries):
  """{gui file: [IDs]} of 'i' buttons in etc/gui and util/pyUtil without help."""
  missing = {}
  for root in (os.path.join(base_dir, 'etc', 'gui'), os.path.join(base_dir, 'util', 'pyUtil')):
    for folder, dirs, files in os.walk(root):
      dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith('_')]
      for f in files:
        if not f.endswith(('.htm', '.html')):
          continue
        path = os.path.join(folder, f)
        with open(path, encoding='utf8', errors='ignore') as fh:
          text = fh.read()
        for m in list(_BUTTON_EXT.finditer(text)) + list(_BUTTON_H3.finditer(text)):
          name = m.group(1).strip().strip("'\"")
          if name.startswith('#'):
            continue
          scope = re.search(r'scope=(\w+)', m.group(2).split('-->')[0])
          ids = lookup_ids(name, scope.group(1) if scope else None)
          if not any(i in entries for i in ids):
            rel = os.path.relpath(path, base_dir)
            if ids[0] not in missing.setdefault(rel, []):
              missing[rel].append(ids[0])
  return missing


def _english_and_translation(base_dir, lang):
  english = build_index(base_dir)[0]['entries']
  trans = build(core_help_files(base_dir, lang), base_dir)[0]
  return english, trans


def translation_status(base_dir, lang):
  """{'stale': [(ID, file)], 'unstamped': [(ID, file)], 'missing': [ID],
  'drafts_translated': [(ID, file)]} for one language: stale = the English
  changed since the translation (en-fp differs); unstamped = no en-fp line;
  missing = reviewed English entries without translation."""
  english, trans = _english_and_translation(base_dir, lang)
  st = {'stale': [], 'unstamped': [], 'missing': [], 'drafts_translated': []}
  for hid, t in sorted(trans.items()):
    e = english.get(hid)
    if e is None:
      continue
    if e.get('draft'):
      st['drafts_translated'].append((hid, t['src']))
    elif not t.get('en_fp'):
      st['unstamped'].append((hid, t['src']))
    elif t['en_fp'] != e['fp']:
      st['stale'].append((hid, t['src']))
  st['missing'] = sorted(h for h, e in english.items() if h not in trans and not e.get('draft'))
  return st


def stamp_translations(base_dir, lang, force=False):
  """Write the en-fp line under each heading of the lang translations that
  has none (force: replace existing ones too -- after a translation has been
  brought up to date).  Returns the number of entries stamped."""
  english = build_index(base_dir)[0]['entries']
  n = 0
  for path in core_help_files(base_dir, lang):
    with open(path, encoding='utf8') as f:
      lines = f.read().split('\n')
    out, changed, i = [], False, 0
    while i < len(lines):
      line = lines[i]
      out.append(line)
      i += 1
      if line.startswith('#') and not line.startswith('##'):
        e = english.get(help_id(line))
        has = i < len(lines) and _FP_LINE.match(lines[i])
        if e is None or e.get('draft') or (has and not force):
          continue
        stamp = '[comment]: < en-fp: %s >' % e['fp']
        if has:
          if lines[i] != stamp:
            lines[i] = stamp
            changed, n = True, n + 1
        else:
          out.append(stamp)
          changed, n = True, n + 1
    if changed:
      with open(path, 'w', encoding='utf8', newline='') as f:
        f.write('\n'.join(out))
  return n


def draft_ids(entries):
  """{help file: [IDs]} of the entries that still carry DRAFT_MARKER."""
  out = {}
  for hid, e in sorted(entries.items()):
    if e.get('draft'):
      out.setdefault(e['src'], []).append(hid)
  return out


def main(argv):
  if sys.version_info[0] < 3:
    # old release scripts still call this with Python 2; the index is no
    # longer part of a release (Olex2 builds it in DataDir()), so succeed
    print("help_index.py: Python 3 needed; nothing to do (Olex2 builds the help index itself).")
    return 0
  check = '--check' in argv
  status = [a.split('=', 1)[1] for a in argv if a.startswith('--status=')]
  stamp = [a.split('=', 1)[1] for a in argv if a.startswith('--stamp=')]
  force = '--force' in argv
  web = [a.split('=', 1)[1] for a in argv if a.startswith('--export-web=')]
  argv = [a for a in argv if not a.startswith('--')]
  if web and len(argv) == 1:
    entries, missing = export_web(os.path.abspath(argv[0]), os.path.abspath(web[0]))
    print("website help: %i entries -> %s" % (len(entries), web[0]))
    for hid in sorted(entries):
      print("  %s  (%s)" % (hid, entries[hid]))
    for hid, pages in sorted(missing.items()):
      print("  NOT FOUND: %s, asked for by %s" % (hid, ', '.join(pages)))
    return 1 if missing else 0
  if (status or stamp) and len(argv) == 1:
    base_dir = os.path.abspath(argv[0])
    for lang in stamp:
      print("%s: %i entries stamped" % (lang, stamp_translations(base_dir, lang, force)))
    for lang in status:
      st = translation_status(base_dir, lang)
      print("%s: %i out of date, %i without en-fp, %i not translated, %i translated drafts"
            % (lang, len(st['stale']), len(st['unstamped']), len(st['missing']),
               len(st['drafts_translated'])))
      for key in ('stale', 'unstamped', 'drafts_translated'):
        for hid, src in st[key]:
          print("  %s %s (%s)" % (key, hid, src))
    return 0
  if len(argv) != 1:
    print(__doc__)
    return 1
  base_dir = os.path.abspath(argv[0])
  index, dups = build_index(base_dir)
  if check:
    missing = check_buttons(base_dir, index['entries'])
    print("'i' buttons without help: %i" % sum(len(v) for v in missing.values()))
    for rel in sorted(missing):
      print("  %s: %s" % (rel, ', '.join(missing[rel])))
    drafts = draft_ids(index['entries'])
    print("Drafts not yet reviewed: %i" % sum(len(v) for v in drafts.values()))
    for rel in sorted(drafts):
      print("  %s: %s" % (rel, ', '.join(drafts[rel])))
    return 0
  out = os.path.join(base_dir, 'util', 'pyUtil', 'gui', 'help', INDEX_NAME)
  write_index(index, out)
  print("help index: %i entries from %i files -> %s" % (
    len(index['entries']), len(index['files']), out))
  for hid, a, b in dups:
    print("  duplicate help ID %s: %s overridden by %s" % (hid, a, b))
  return 0


if __name__ == '__main__':
  sys.exit(main(sys.argv[1:]))
