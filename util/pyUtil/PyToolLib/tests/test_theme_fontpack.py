"""
PyToolLib/tests/test_theme_fontpack.py: the fonts a theme brings
(gui/theme/fontpack.py): reading a font's names and licence, telling which
gui values name a font, packing files and licences into a theme's fonts/
folder, and keeping back fonts that may not be passed on.  Uses the fonts
shipped in etc/gui/fonts; no Olex2 needed.
"""
import importlib.util
import os
import shutil
import tempfile
import unittest

HERE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "gui", "theme"))
BASE = os.path.normpath(os.path.join(HERE, '..', '..', '..', '..'))
SHIPPED_FONTS = os.path.join(BASE, 'etc', 'gui', 'fonts')


def _load():
  spec = importlib.util.spec_from_file_location('fontpack_under_test', os.path.join(HERE, 'fontpack.py'))
  mod = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(mod)
  return mod


fontpack = _load()


class Names(unittest.TestCase):
  def test_shipped_font_names_and_licence(self):
    noto = os.path.join(SHIPPED_FONTS, 'NotoSans-Regular.ttf')
    self.assertEqual(fontpack.family_name(noto), 'Noto Sans')
    self.assertIn('noto sans', fontpack.families_of(noto))
    self.assertIn('notosans-regular', fontpack.families_of(noto))
    self.assertTrue(fontpack.is_free(fontpack.licence_of(noto)))

  def test_free_licences(self):
    self.assertTrue(fontpack.is_free('This Font Software is licensed under the SIL Open Font License, Version 1.1.'))
    self.assertTrue(fontpack.is_free('Licensed under the Apache License, Version 2.0'))
    self.assertFalse(fontpack.is_free('You may use this font as permitted by the EULA for the product.'))
    self.assertFalse(fontpack.is_free(''))


class Values(unittest.TestCase):
  def setUp(self):
    self._dirs = fontpack._olex2_dirs
    fontpack._olex2_dirs = lambda: [SHIPPED_FONTS]
    self._system = fontpack._system
    fontpack._system = []

  def tearDown(self):
    fontpack._olex2_dirs = self._dirs
    fontpack._system = self._system

  def test_which_values_name_fonts(self):
    values = {
      'console_font': '1;15;-20;0;0;0;400;0;0;0;0;3;2;1;34;Liberation Mono',
      'labels_font': '#olex2.fnt:frb_20',                 # Olex2's own: nothing to bring
      'timage.h1.font_name': 'NotoSans-Bold.ttf',
      'timage.tab.font_name': 'DefaultFont Bold',          # the skin's: nothing to bring
      'html.font_name': 'Fira Sans',
      'html.bg_colour': '#ffffff',
    }
    found = {k: (kind, name) for k, kind, name in fontpack.fonts_in(values)}
    self.assertEqual(found['console_font'], ('face', 'Liberation Mono'))
    self.assertEqual(found['timage.h1.font_name'], ('file', 'NotoSans-Bold.ttf'))
    self.assertEqual(found['html.font_name'], ('family', 'Fira Sans'))
    self.assertNotIn('labels_font', found)
    self.assertNotIn('timage.tab.font_name', found)
    self.assertNotIn('html.bg_colour', found)


class Pack(unittest.TestCase):
  def setUp(self):
    self.tmp = tempfile.mkdtemp()
    self.added = os.path.join(self.tmp, 'added')       # stands for DataDir/fonts
    self.shipped = os.path.join(self.tmp, 'shipped')   # stands for etc/gui/fonts
    self.theme = os.path.join(self.tmp, 'Theme', 'fonts')
    os.makedirs(self.added)
    os.makedirs(self.shipped)
    shutil.copyfile(os.path.join(SHIPPED_FONTS, 'Vera.ttf'), os.path.join(self.shipped, 'Vera.ttf'))
    for fn in ('NotoSans-Regular.ttf', 'NotoSans-Bold.ttf'):
      shutil.copyfile(os.path.join(SHIPPED_FONTS, fn), os.path.join(self.added, fn))
    self._saved = (fontpack._olex2_dirs, fontpack._shipped_dir, fontpack._system)
    fontpack._olex2_dirs = lambda: [self.added, self.shipped]
    fontpack._shipped_dir = lambda: self.shipped
    fontpack._system = []

  def tearDown(self):
    fontpack._olex2_dirs, fontpack._shipped_dir, fontpack._system = self._saved
    shutil.rmtree(self.tmp)

  def test_an_added_free_font_goes_with_the_theme(self):
    values = {'console_font': '1;15;-20;0;0;0;400;0;0;0;0;3;2;1;34;Noto Sans'}
    copied, left = fontpack.pack(self.theme, values)
    self.assertEqual(left, {})
    self.assertEqual(sorted(copied), ['NotoSans-Bold.ttf', 'NotoSans-Regular.ttf'])
    lic = os.path.join(self.theme, 'licences', 'Noto Sans', 'LICENCE.txt')
    self.assertTrue(os.path.isfile(lic))
    self.assertEqual(fontpack.missing(self.theme, values), {})
    # saving again copies nothing new
    self.assertEqual(fontpack.pack(self.theme, values), ([], {}))

  def test_a_kept_licence_file_goes_too(self):
    ld = os.path.join(self.added, 'licences', 'Noto Sans')
    os.makedirs(ld)
    with open(os.path.join(ld, 'OFL.txt'), 'w') as f:
      f.write('SIL Open Font License')
    fontpack.pack(self.theme, {'timage.h1.font_name': 'NotoSans-Regular.ttf'})
    self.assertTrue(os.path.isfile(os.path.join(self.theme, 'licences', 'Noto Sans', 'OFL.txt')))
    self.assertFalse(os.path.isfile(os.path.join(self.theme, 'licences', 'Noto Sans', 'LICENCE.txt')))

  def test_a_shipped_font_is_not_copied(self):
    copied, left = fontpack.pack(self.theme, {'timage.h1.font_name': 'Vera.ttf'})
    self.assertEqual((copied, left), ([], {}))
    self.assertFalse(os.path.isdir(self.theme))

  def test_a_font_that_may_not_go_stays_back(self):
    fontpack.licence_of_saved = fontpack.licence_of
    try:
      fontpack.licence_of = lambda path: 'Licensed for use with Windows only. All rights reserved.'
      copied, left = fontpack.pack(self.theme, {'console_font': '1;15;-20;0;0;0;400;0;0;0;0;3;2;1;34;Noto Sans'})
    finally:
      fontpack.licence_of = fontpack.licence_of_saved
    self.assertEqual(copied, [])
    self.assertIn('console_font', left)
    self.assertIn('stays on this computer', left['console_font'])

  def test_a_font_not_on_this_computer(self):
    copied, left = fontpack.pack(self.theme, {'html.font_name': 'No Such Family'})
    self.assertEqual(copied, [])
    self.assertIn('not on this computer', left['html.font_name'])


if __name__ == '__main__':
  unittest.main()
