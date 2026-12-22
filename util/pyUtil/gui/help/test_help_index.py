"""
Tests for gui/help/help_index.py -- run from util/pyUtil/gui/help:

    python -m unittest test_help_index
"""

import json
import os
import shutil
import tempfile
import unittest

import help_index as H


def _write(path, text):
  os.makedirs(os.path.dirname(path), exist_ok=True)
  with open(path, 'w', encoding='utf8') as f:
    f.write(text)


class HelpIndexTest(unittest.TestCase):

  def setUp(self):
    self.base = tempfile.mkdtemp()
    self.root = os.path.join(self.base, 'util', 'pyUtil')

  def tearDown(self):
    shutil.rmtree(self.base)

  def test_only_help_md_files(self):
    _write(os.path.join(self.root, 'gui', 'moiety', 'moiety.help.md'), "# Moiety\nText\n")
    _write(os.path.join(self.root, 'gui', 'moiety', 'README.md'), "# Notes\nnot help\n")
    _write(os.path.join(self.root, '_AC7d', 'x.help.md'), "# Copy\nskipped\n")
    _write(os.path.join(self.root, '.git', 'y.help.md'), "# Git\nskipped\n")
    index, dups = H.build_index(self.base)
    self.assertEqual(sorted(index['entries']), ['MOIETY'])
    self.assertEqual(index['entries']['MOIETY']['src'], 'util/pyUtil/gui/moiety/moiety.help.md')
    self.assertEqual(dups, [])

  def test_all_md_for_explicit_folders(self):
    _write(os.path.join(self.root, 'ACED', 'aced.md'), "# Aced\nText\n")
    self.assertEqual(len(H.find_help_files(os.path.join(self.root, 'ACED'))), 0)
    self.assertEqual(len(H.find_help_files(os.path.join(self.root, 'ACED'), all_md=True)), 1)

  def test_headings_preamble_and_subheadings(self):
    p = os.path.join(self.root, 'a.help.md')
    _write(p, "---\ntitle: x\n---\n[comment]: < note >\n"
              "# Peak Sliders\nIntro\n## Detail\nMore\n# Other Tool\nText\n")
    entries = dict(H.parse_help_file(p, self.base))
    self.assertEqual(sorted(entries), ['OTHER_TOOL', 'PEAK_SLIDERS'])
    self.assertIn('<h2>Detail</h2>', entries['PEAK_SLIDERS'])
    self.assertNotIn('<p>', entries['PEAK_SLIDERS'])

  def test_target_entries_are_raw(self):
    p = os.path.join(self.root, 'a.help.md')
    # the marker is the end of the heading: "# start-target"
    _write(p, "# start-target\nStart here!\n- Sample\n")
    self.assertEqual(dict(H.parse_help_file(p, self.base))['START-TARGET'], 'Start here!\n- Sample')

  def test_web_and_olex2_blocks(self):
    p = os.path.join(self.root, 'a.help.md')
    plain = "# Tool\nShared.\n\nBoth.\n"
    marked = ("# Tool\n[location]: < Work / Tools >\nShared.\n\n[web]: <>\n\nWeb only.\n\n## Web heading\n\n[/web]: <>\n\n"
              "[olex2]: <>\n\nBoth.\n\n[/olex2]: <>\n")
    _write(p, plain)
    before = H.parse_help_entries(p, self.base)[0]
    _write(p, marked)
    after = H.parse_help_entries(p, self.base)[0]
    self.assertNotIn('Web only', after[1])
    self.assertNotIn('Web heading', after[1])
    self.assertNotIn('olex2]', after[1])
    self.assertEqual(before[1], after[1])
    # translations are for the help box: web text does not make them stale
    self.assertEqual(before[2]['fp'], after[2]['fp'])

  def test_export_web_only_what_pages_use(self):
    moiety = os.path.join(self.root, 'gui', 'moiety')
    _write(os.path.join(moiety, 'moiety.help.md'),
           "[comment]: < x >\n# Moiety Formula\n![0.5 Tab](images/tab.png)\n## Sub\nText\n"
           "# Other\nUnused draft\n![x](images/other.png)\n")
    _write(os.path.join(moiety, 'images', 'tab.png'), "png")
    _write(os.path.join(moiety, 'images', 'other.png'), "png")
    _write(os.path.join(moiety, '_screenshots', 'Moiety_Formula_light.png'), "png")
    _write(os.path.join(moiety, '_screenshots', 'moiety_formula_dark.png'), "png")
    _write(os.path.join(moiety, '_screenshots', 'other.jpg'), "jpg")
    _write(os.path.join(moiety, 'DE', 'moiety.help.md'), "# Moiety Formula\nDeutsch\n")
    _write(os.path.join(self.root, 'PluginLib', 'plugin-X', 'x.help.md'), "# X Tool\nPrivate\n")
    site = os.path.join(self.base, 'site')
    _write(os.path.join(site, 'content', 'docs', 'moiety.md'),
           '---\ntitle: x\n---\n{{% olexhelp "MOIETY_FORMULA" %}}\n{{% olexhelp "NO_SUCH" %}}\n')
    _write(os.path.join(site, 'static', 'olex2-help', 'stale.png'), "old")
    entries, missing = H.export_web(self.base, site)
    self.assertEqual(entries, {'MOIETY_FORMULA': 'gui/moiety/moiety.help.md'})
    self.assertEqual(missing, {'NO_SUCH': ['content/docs/moiety.md']})
    text_dir = os.path.join(site, 'assets', 'olex2-help')
    with open(os.path.join(text_dir, 'gui', 'moiety', 'moiety.help.md'), encoding='utf8') as f:
      text = f.read()
    # only the entry asked for: no preamble, no other entry
    self.assertTrue(text.startswith('# Moiety Formula\n'))
    self.assertIn('## Sub\nText', text)
    self.assertNotIn('Unused draft', text)
    with open(os.path.join(text_dir, 'index.json'), encoding='utf8') as f:
      index = json.load(f)
    self.assertEqual(index['screenshots'], {
      'MOIETY_FORMULA': {'light': 'gui/moiety/_screenshots/Moiety_Formula_light.png',
                         'dark': 'gui/moiety/_screenshots/moiety_formula_dark.png'}})
    self.assertEqual(index['pages'], {'MOIETY_FORMULA': ['content/docs/moiety.md']})
    image_dir = os.path.join(site, 'static', 'olex2-help')
    found = sorted(os.path.relpath(os.path.join(d, f), image_dir).replace(os.sep, '/')
                   for d, _, fs in os.walk(image_dir) for f in fs)
    self.assertEqual(found, ['gui/moiety/_screenshots/Moiety_Formula_light.png',
                             'gui/moiety/_screenshots/moiety_formula_dark.png',
                             'gui/moiety/images/tab.png'])
    # a plugin entry is exported once a page asks for it
    _write(os.path.join(site, 'content', 'x.md'), '{{% olexhelp "X_TOOL" %}}\n')
    entries, missing = H.export_web(self.base, site)
    self.assertEqual(entries['X_TOOL'], 'PluginLib/plugin-X/x.help.md')

  def test_split_entries(self):
    self.assertEqual(H.split_entries("pre\n# A b\nx\n## s\n# C\ny\n"),
                     [('A_B', '# A b\nx\n## s\n'), ('C', '# C\ny\n')])

  def test_image_markers_relative_to_base(self):
    p = os.path.join(self.root, 'gui', 'moiety', 'moiety.help.md')
    _write(p, "# Moiety\n![0.5 The table](images/table.png)\n")
    html = dict(H.parse_help_file(p, self.base))['MOIETY']
    self.assertIn('{{HELPIMG|util/pyUtil/gui/moiety/images/table.png|0.5|The table}}', html)

  def test_language_folders(self):
    en = os.path.join(self.root, 'gui', 'help', 'gui', 'EN', 'work', 'naming.help.md')
    de = os.path.join(self.root, 'gui', 'help', 'gui', 'DE', 'work', 'naming.help.md')
    mod_de = os.path.join(self.root, 'gui', 'moiety', 'DE', 'moiety.help.md')
    _write(en, "# Naming\nName atoms\n")
    _write(de, "# Naming\nAtome benennen\n")
    _write(os.path.join(self.root, 'gui', 'moiety', 'moiety.help.md'), "# Moiety\nText\n")
    _write(mod_de, "# Moiety\nText DE\n")
    # the English help never sees translations
    index, dups = H.build_index(self.base)
    self.assertEqual(dups, [])
    self.assertIn('Name atoms', index['entries']['NAMING']['html'])
    self.assertEqual(sorted(H.core_help_files(self.base, 'DE')), sorted([de, mod_de]))
    self.assertEqual(H.core_help_files(self.base, 'FR'), [])
    entries = dict(H.parse_help_file(de, self.base))
    self.assertIn('Atome benennen', entries['NAMING'])

  def test_translation_uses_english_images(self):
    en_dir = os.path.join(self.root, 'gui', 'help', 'gui', 'EN', 'tools')
    _write(os.path.join(en_dir, 'images', 'x.png'), "png")
    de = os.path.join(self.root, 'gui', 'help', 'gui', 'DE', 'tools', 'x.help.md')
    _write(de, "# X\n![0.5 Bild](images/x.png)\n")
    html = dict(H.parse_help_file(de, self.base))['X']
    self.assertIn('{{HELPIMG|util/pyUtil/gui/help/gui/EN/tools/images/x.png|0.5|Bild}}', html)
    _write(os.path.join(self.root, 'gui', 'moiety', 'images', 'm.png'), "png")
    mod = os.path.join(self.root, 'gui', 'moiety', 'DE', 'moiety.help.md')
    _write(mod, "# Moiety\n![1 Bild](images/m.png)\n")
    html = dict(H.parse_help_file(mod, self.base))['MOIETY']
    self.assertIn('{{HELPIMG|util/pyUtil/gui/moiety/images/m.png|1.0|Bild}}', html)

  def test_dollar_escaping(self):
    p = os.path.join(self.root, 'a.help.md')
    _write(p, "# Tool\nCost $5, run $spy.x()\n")
    html = dict(H.parse_help_file(p, self.base))['TOOL']
    self.assertIn('\\$5', html)
    self.assertIn('$spy.x()', html)

  def test_rebuild_replaces_a_files_entries_and_reports_duplicates(self):
    a = os.path.join(self.root, 'a.help.md')
    b = os.path.join(self.root, 'b.help.md')
    _write(a, "# One\nx\n# Two\ny\n")
    _write(b, "# Two\nfrom b\n")
    entries, files, dups = H.build([a, b], self.base)
    self.assertEqual(dups, [('TWO', 'util/pyUtil/a.help.md', 'util/pyUtil/b.help.md')])
    _write(a, "# Three\nz\n")             # edited: One gone, Three new
    H.build([a], self.base, entries, files)
    self.assertNotIn('ONE', entries)
    self.assertIn('THREE', entries)
    self.assertEqual(entries['TWO']['src'], 'util/pyUtil/b.help.md')

  def test_index_round_trip(self):
    _write(os.path.join(self.root, 'a.help.md'), "# Tool\nText\n")
    index, _ = H.build_index(self.base)
    path = os.path.join(self.base, H.INDEX_NAME)
    H.write_index(index, path)
    self.assertEqual(H.read_index(path), index)
    self.assertIsNone(H.read_index(os.path.join(self.base, 'missing.json')))

  def test_refresh_compiles_only_new_changed_and_drops_gone(self):
    a = os.path.join(self.root, 'a.help.md')
    b = os.path.join(self.root, 'b.help.md')
    _write(a, "# One\nx\n")
    _write(b, "# Two\ny\n")
    index = {}
    self.assertEqual(H.refresh(index, H.core_help_files(self.base), self.base), (True, []))
    self.assertEqual(sorted(index['entries']), ['ONE', 'TWO'])
    # nothing changed: nothing compiled
    self.assertEqual(H.refresh(index, H.core_help_files(self.base), self.base), (False, []))
    # an update: a edited, b removed, c new
    _write(a, "# Uno\nx\n")
    os.utime(a, (1, 1))
    os.remove(b)
    _write(os.path.join(self.root, 'c.help.md'), "# Three\nz\n")
    changed, _ = H.refresh(index, H.core_help_files(self.base), self.base)
    self.assertTrue(changed)
    self.assertEqual(sorted(index['entries']), ['THREE', 'UNO'])
    self.assertNotIn('util/pyUtil/b.help.md', index['files'])
    self.assertEqual(index['version'], H.INDEX_VERSION)

  def test_draft_marker_per_entry(self):
    p = os.path.join(self.root, 'gui', 'x', 'x.help.md')
    _write(p, "# Reviewed\nText A\n"
              "# Drafted\n*Draft by Claude, written from the code - not yet reviewed.*\nText B\n")
    index, dups = H.build_index(self.base)
    e = index['entries']
    self.assertNotIn('draft', e['REVIEWED'])
    self.assertTrue(e['DRAFTED']['draft'])
    self.assertNotIn('Draft by Claude', e['DRAFTED']['html'])
    self.assertIn('Text B', e['DRAFTED']['html'])
    self.assertEqual(H.draft_ids(e), {'util/pyUtil/gui/x/x.help.md': ['DRAFTED']})

  def test_draft_marker_plain_line(self):
    p = os.path.join(self.root, 'y.help.md')
    _write(p, "# Tool\nDraft by Claude, written from the code - not yet reviewed\nBody\n")
    (hid, html, meta), = H.parse_help_entries(p, self.base)
    self.assertTrue(meta['draft'])
    self.assertEqual(html, 'Body')

  def test_translation_fingerprint_stamp_and_stale(self):
    en = os.path.join(self.root, 'gui', 'help', 'gui', 'EN', 'a.help.md')
    de = os.path.join(self.root, 'gui', 'help', 'gui', 'DE', 'a.help.md')
    pl_en = os.path.join(self.root, 'PluginLib', 'p', 'p.help.md')
    pl_de = os.path.join(self.root, 'PluginLib', 'p', 'p.DE.help.md')
    _write(en, "# Tool\nEnglish text\n# Draft Tool\n*Draft by Claude, written from the code - not yet reviewed.*\nX\n")
    _write(de, "# Tool\nDeutscher Text\n# Draft Tool\nY\n")
    _write(pl_en, "# Plug\nPlugin text\n")
    _write(pl_de, "# Plug\nPlugin-Text\n")
    # the suffix form is a translation, never English help
    self.assertNotIn(pl_de, H.find_help_files(self.root))
    self.assertIn(pl_de, H.find_help_files(self.root, lang='DE'))
    st = H.translation_status(self.base, 'DE')
    self.assertEqual([h for h, s in st['unstamped']], ['PLUG', 'TOOL'])
    self.assertEqual([h for h, s in st['drafts_translated']], ['DRAFT_TOOL'])
    self.assertEqual(H.stamp_translations(self.base, 'DE'), 2)   # drafts are not stamped
    st = H.translation_status(self.base, 'DE')
    self.assertEqual(st['unstamped'] + st['stale'], [])
    html = dict(H.parse_help_file(de, self.base))['TOOL']
    self.assertNotIn('en-fp', html)
    _write(en, "# Tool\nChanged English text\n")
    st = H.translation_status(self.base, 'DE')
    self.assertEqual([h for h, s in st['stale']], ['TOOL'])
    self.assertEqual(H.stamp_translations(self.base, 'DE', force=True), 1)
    self.assertEqual(H.translation_status(self.base, 'DE')['stale'], [])


if __name__ == '__main__':
  unittest.main()
