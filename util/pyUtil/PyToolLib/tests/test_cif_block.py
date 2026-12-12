"""
PyToolLib/tests/test_cif_block.py: cif_block.py, one data block of a CIF read, changed and written back,
the rest of the file untouched.

  D:/Python38/python.exe -m unittest discover -s util/pyUtil/PyToolLib/tests -p test_cif_block.py
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cif_block as B

RES = "TITL x in P-1\nCELL 0.71073 5 6 7 90 90 90\nFVAR 1.0\nHKLF 4\nEND"

BLOCK_X = """data_x
_audit_creation_method
;
Olex2 1.5
(compiled 2026.12.09)
;
_cell_length_a 5
loop_
  _diffrn_refln_index_h
  _diffrn_refln_index_k
  _diffrn_refln_index_l
  _diffrn_refln_intensity_net
  _diffrn_refln_intensity_u
 1 0 0 10.5 1.2
 0 1 0 20.25 2.1

_iucr_refine_instructions_details
;
%s
;
_refine_ls_R_factor_gt 0.05
""" % RES

# a block whose text field has a line starting with data_: it must not split the block
BLOCK_Y = """data_y
_publ_section_comment
;
data_not_a_block is just text here
;
_cell_length_a 7
"""

PREAMBLE = "#\\#CIF_2.0\n# made for a test\n"
CIF = PREAMBLE + BLOCK_X + BLOCK_Y


class Blocks(unittest.TestCase):

  def test_blocks_and_text_fields(self):
    names = [n for n, s, e in B.blocks(CIF)]
    self.assertEqual(names, ['x', 'y'])
    self.assertEqual(B.get_block(CIF, 'X'), BLOCK_X)   # names compare without case, as in CIF
    self.assertEqual(B.get_block(CIF, 'y'), BLOCK_Y)

  def test_missing_and_double_blocks(self):
    with self.assertRaises(B.CifBlockError):
      B.find_block(CIF, 'z')
    with self.assertRaises(B.CifBlockError):
      B.find_block(CIF + BLOCK_Y, 'y')

  def test_replace_keeps_everything_else(self):
    new_x = BLOCK_X.replace('_cell_length_a 5', '_cell_length_a 5.001(2)')
    out = B.replace_block(CIF, 'x', new_x)
    self.assertTrue(out.startswith(PREAMBLE))
    self.assertEqual(B.get_block(out, 'y'), BLOCK_Y)
    self.assertIn('5.001(2)', B.get_block(out, 'x'))
    # the last block, without a final line end
    out = B.replace_block(CIF, 'y', BLOCK_Y.rstrip('\n'))
    self.assertEqual(B.get_block(out, 'x'), BLOCK_X)

  def test_replace_refuses_another_block(self):
    with self.assertRaises(B.CifBlockError):
      B.replace_block(CIF, 'x', BLOCK_Y)

  def test_write_block_in_place_crlf(self):
    d = tempfile.mkdtemp()
    try:
      p = os.path.join(d, 'a.cif')
      with open(p, 'w', newline='\r\n') as f:
        f.write(CIF)
      with open(p, 'rb') as f:
        before = f.read()
      y_before = B.get_block(before.decode(), 'y')
      B.write_block(p, 'x', BLOCK_X.replace('0.05', '0.0412'))
      with open(p, 'rb') as f:
        after = f.read()
      self.assertNotIn(b'\n', after.replace(b'\r\n', b''))   # the file's CRLF is kept, also in the new block
      self.assertEqual(B.get_block(after.decode(), 'y'), y_before)
      self.assertIn(b'0.0412', after)
      self.assertEqual(os.listdir(d), ['a.cif'])           # no temporary file left
    finally:
      shutil.rmtree(d, ignore_errors=True)


class Pieces(unittest.TestCase):

  def test_embedded_res(self):
    self.assertEqual(B.embedded_res(BLOCK_X), RES)
    self.assertIsNone(B.embedded_res(BLOCK_Y))
    new = B.set_embedded_res(BLOCK_X, RES.replace('FVAR 1.0', 'FVAR 0.98'))
    self.assertEqual(B.embedded_res(new), RES.replace('FVAR 1.0', 'FVAR 0.98'))
    self.assertIn('_refine_ls_R_factor_gt 0.05', new)
    self.assertEqual(new.count('_iucr_refine_instructions_details'), 1)
    # a block without instructions gets them
    self.assertEqual(B.embedded_res(B.set_embedded_res(BLOCK_Y, RES)), RES)

  def test_shelx_res_and_its_checksum(self):
    shelx = "data_s\n_shelx_res_file\n;\n%s\n;\n_shelx_res_checksum 12345\n_cell_length_a 3\n" % RES
    self.assertEqual(B.embedded_res(shelx), RES)
    new = B.set_embedded_res(shelx, RES + "\nREM changed")
    self.assertNotIn('_shelx_res_checksum', new)          # it no longer fits the text
    self.assertIn('_cell_length_a 3', new)
    self.assertTrue(B.embedded_res(new).endswith('REM changed'))

  def test_text_on_the_opening_line(self):
    blk = "data_t\n_iucr_refine_instructions_details\n;TITL t\nEND\n;\n"
    self.assertEqual(B.embedded_res(blk), "TITL t\nEND")

  def test_reflections_and_digest(self):
    kind, text = B.reflections(BLOCK_X)
    self.assertEqual(kind, '_diffrn_refln')
    self.assertTrue(text.startswith('loop_\n'))
    self.assertTrue(text.rstrip().endswith('0 1 0 20.25 2.1'))
    d = B.reflections_digest(BLOCK_X)
    self.assertEqual(B.reflections_digest(BLOCK_X.replace('\n', '\r\n')), d)
    self.assertNotEqual(B.reflections_digest(BLOCK_X.replace('20.25', '20.26')), d)
    self.assertIsNone(B.reflections(BLOCK_Y))

  def test_set_reflections(self):
    _, text = B.reflections(BLOCK_X)
    changed = BLOCK_X.replace('20.25', '99.99')
    back = B.set_reflections(changed, text)
    self.assertEqual(B.reflections_digest(back), B.reflections_digest(BLOCK_X))
    self.assertIn('_iucr_refine_instructions_details', back)
    self.assertEqual(B.embedded_res(back), RES)

  def test_placeholder_loop_and_trailing_comments(self):
    empty = ("data_e\nloop_\n_twin_refln_datum_id\n_twin_refln_F_squared_meas\n? ?\n\n"
             "####\n# downloaded from somewhere\n")
    self.assertIsNone(B.reflections(empty))
    full = BLOCK_X.replace("_iucr_refine", "#####\n# a comment\n_iucr_refine", 1)
    kind, text = B.reflections(full)
    self.assertNotIn('#', text)
    self.assertEqual(B.set_reflections(full, text), full)

  def test_hkl_text_field(self):
    blk = "data_h\n_shelx_hkl_file\n;\n   1   0   0   10.50    1.20\n;\n_shelx_hkl_checksum 9\n_cell_length_a 4\n"
    kind, text = B.reflections(blk)
    self.assertEqual(kind, '_shelx_hkl_file')
    self.assertIn('_shelx_hkl_checksum', text)

  def test_made_by_olex2(self):
    self.assertTrue(B.made_by_olex2(BLOCK_X))
    self.assertFalse(B.made_by_olex2(BLOCK_Y))
    self.assertTrue(B.made_by_olex2("data_q\n_audit_creation_method 'Olex2 1.5'\n"))
    self.assertFalse(B.made_by_olex2("data_q\n_audit_creation_method SHELXL-2018/3\n"))


class HklText(unittest.TestCase):
  LOOP = """data_x
loop_
  _diffrn_refln_index_h
  _diffrn_refln_index_k
  _diffrn_refln_index_l
  _diffrn_refln_intensity_net
  _diffrn_refln_intensity_u
  _diffrn_refln_scale_group_code
 0 0 -2 36527.1 717.583 1
 0 0 -3 -0.69894 613.657 1
 0 0 4 951638 8112.68 1
 -3 11 4 1234567.891 12345.6789 2
"""

  def test_numbers_are_the_cifs(self):
    self.assertEqual(B.hkl_text(self.LOOP).split('\n')[:5], [
      '   0   0  -2 36527.1 717.583   1',
      '   0   0  -3-0.69894 613.657   1',
      '   0   0   4 951638. 8112.68   1',
      '  -3  11   41234568.12345.68   2',
      '   0   0   0    0.00    0.00'])

  def test_text_field_as_it_is(self):
    hkl = '   1   0   0   10.00    1.00\n   0   0   0    0.00    0.00\n'
    self.assertEqual(B.hkl_text('data_x\n_shelx_hkl_file\n;\n%s;\n' % hkl), hkl)

  def test_what_is_left_to_the_export(self):
    self.assertIsNone(B.hkl_text('data_x\n_cell_length_a 1\n'))
    self.assertIsNone(B.hkl_text(self.LOOP.replace(' 951638 ', ' ? ')))
    self.assertIsNone(B.hkl_text(self.LOOP.replace(' 951638 ', ' 1e12 ')))


class CarryOver(unittest.TestCase):
  CALC = "loop_\n  _refln_index_h\n  _refln_F_squared_meas\n  _refln_F_squared_calc\n 1 5.0 5.1\n"
  MEAS = "loop_\n  _refln_index_h\n  _refln_intensity_meas\n  _refln_frame_id\n 1 11873.04 4\n 2 53952.21 4\n"

  def test_measured_refln_loop_stays(self):
    out = B.carry_over("data_x\n_cell_length_a 1\n" + self.MEAS,
                               "data_x\n_cell_length_a 2\n" + self.CALC + "_exptl_crystal_colour red\n")
    self.assertIn(self.MEAS, out)
    self.assertNotIn('_refln_F_squared_calc', out)
    self.assertNotIn(' 1 5.0 5.1', out)
    self.assertIn('_exptl_crystal_colour red', out)

  def test_calculated_refln_loop_is_the_new_one(self):
    out = B.carry_over("data_x\n" + self.CALC, "data_x\n" + self.CALC.replace('5.1', '5.0'))
    self.assertEqual(out.count('_refln_index_h'), 1)
    self.assertNotIn('5.1', out)
    self.assertNotIn('_refln_', B.carry_over("data_x\n" + self.CALC, "data_x\n_cell_length_a 2\n"))

  def test_hand_written_items_stay(self):
    old = ("data_x\n_audit_contact_author_name 'A, B'\n_audit_creation_date 2020-01-01\n"
           "_refine_special_details 'by hand'\n_atom_sites_solution_primary dual\n_refine_diff_density_max 0.5\n")
    out = B.carry_over(old, "data_x\n_cell_length_a 2\n")
    for t in ('_audit_contact_author_name', '_refine_special_details', '_atom_sites_solution_primary'):
      self.assertIn(t, out)
    for t in ('_audit_creation_date', '_refine_diff_density_max'):
      self.assertNotIn(t, out)

  OLD = """data_x
_audit_creation_method 'SHELXL'
_exptl_crystal_colour  yellow
_exptl_crystal_description ?
_publ_note
;
by the author
_not_a_tag 1
;
_cell_length_a 5.1
_refine_ls_R_factor_gt 0.09
loop_
 _publ_author_name
 'A, B'
loop_
 _geom_bond_distance
 1.5
loop_
  _diffrn_refln_index_h
  _diffrn_refln_index_k
  _diffrn_refln_index_l
  _diffrn_refln_intensity_net
  _diffrn_refln_intensity_u
 1 0 0 10.5 1.2
"""
  NEW = """data_work
_audit_creation_method 'Olex2 1.5'
_exptl_crystal_colour ?
_exptl_crystal_description block
_cell_length_a 5.2
_refine_ls_R_factor_gt 0.03

loop_
  _diffrn_refln_index_h
  _diffrn_refln_index_k
  _diffrn_refln_index_l
  _diffrn_refln_intensity_net
  _diffrn_refln_intensity_u
 1 0 0 100.0 12.0

_refine_ls_wR_factor_ref 0.1
"""

  def test_refined_block(self):
    for nl in ('\n', '\r\n'):
      new = B.refined_block(self.OLD.replace('\n', nl), self.NEW.replace('\n', nl), 'x')
      self.assertNotIn('\r', new.replace('\r\n', '') if nl == '\r\n' else new)
      got = {t: v for tags, _, _, v in B.items(new) for t in tags}
      self.assertTrue(new.startswith('data_x'))
      self.assertEqual(got['_exptl_crystal_colour'], 'yellow')          # ? in the new one
      self.assertEqual(got['_exptl_crystal_description'], 'block')
      self.assertEqual(got['_cell_length_a'], '5.2')                    # the new one wins
      self.assertEqual(got['_refine_ls_r_factor_gt'], '0.03')
      self.assertIn('by the author', got['_publ_note'])
      self.assertIn("'A, B'", new)
      self.assertNotIn('_geom_bond_distance', new)                      # worked out anew, never taken over
      self.assertEqual(B.reflections(new), B.reflections(self.OLD))   # exactly as they were
      self.assertEqual(new.lower().count('_publ_author_name'), 1)


if __name__ == '__main__':
  unittest.main()
