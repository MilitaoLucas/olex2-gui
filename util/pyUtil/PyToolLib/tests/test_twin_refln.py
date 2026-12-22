"""
PyToolLib/tests/test_twin_refln.py: SHELX HKLF 5 reflections as the _twin_refln loop of the IUCr twinning
dictionary, and back (twin_refln.py). The way back must give the HKLF 5 lines unchanged.

  D:/Python38/python.exe -m unittest discover -s util/pyUtil/PyToolLib/tests -p test_twin_refln.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import twin_refln as T

# two peaks with two contributors, one with only the reference, one with only individual 2
HKLF5 = [
  "   2   0   0 1431430   27515  -2",
  "   2   0   0 1431430   27515   1",
  "   3   0 -22     521     271  -2",
  "  -2   0  22     521     271   1",
  "   1   1   0   12.34    1.20   1",
  "   0   2   1    5.67    0.80   2",
]

# how Olex2's CifMerge writes HKLF 5 (svn 2026-12): _diffrn_refln with the SHELX batch as scale_group_code
OLEX2_LOOP = """data_x
_cell_length_a 10.0
loop_
  _diffrn_refln_index_h
  _diffrn_refln_index_k
  _diffrn_refln_index_l
  _diffrn_refln_intensity_net
  _diffrn_refln_intensity_u
  _diffrn_refln_scale_group_code
%s
_refine_ls_R_factor_gt 0.05
""" % "\n".join(" ".join(l.split()) for l in HKLF5)

CIF = """data_x
_cell_length_a 10.0
_shelx_hkl_file
;
%s
   0   0   0    0.00    0.00   0
;
_shelx_hkl_checksum                38143
_olex2_submission_special_instructions  'none'
""" % "\n".join(HKLF5)


class TestTwinRefln(unittest.TestCase):

  def test_rows(self):
    rows = T.hklf5_to_rows(T.read_hklf5(HKLF5))
    self.assertEqual([r[:2] for r in rows], [(1, 2), (1, 1), (2, 2), (2, 1), (3, 1), (4, 2)])
    self.assertEqual(rows[2][2:5], (3, 0, -22))   # each individual keeps its own indices
    self.assertEqual(rows[0][5:], ("1431430", "27515"))

  def test_round_trip_is_exact(self):
    rows = T.hklf5_to_rows(T.read_hklf5(HKLF5))
    self.assertEqual(T.rows_to_hklf5(rows)[:-1], HKLF5)
    self.assertEqual(T.rows_to_hklf5(rows)[-1].split()[:3], ["0", "0", "0"])

  def test_loop_text_reads_back(self):
    rows = T.hklf5_to_rows(T.read_hklf5(HKLF5))
    text = T.loop_text(rows).split("\n")
    tags = [l.strip() for l in text if l.startswith("  _")]
    vals = " ".join(l for l in text if l and not l.startswith(("loop_", "  _"))).split()
    self.assertEqual(tags, list(T.TAGS))
    self.assertEqual([tuple(str(x) for x in r) for r in rows], T.loop_rows(tags, vals))

  def test_ddlm_names_and_su_alias_are_read(self):
    tags = ["_twin_refln.individual_id", "_twin_refln.datum_id", "_twin_refln.index_h", "_twin_refln.index_k",
            "_twin_refln.index_l", "_twin_refln.F_squared_meas", "_twin_refln.F_squared_meas_su"]
    rows = T.loop_rows(tags, ["2", "1", "2", "0", "0", "10", "1"])
    self.assertEqual(rows, [("1", "2", "2", "0", "0", "10", "1")])

  def test_text_field_kept_loop_added(self):
    """Olex2's way for now: hardly anything reads _twin_refln, so the .hkl text stays and the loop follows it."""
    new, done = T.convert_cif_text(CIF)
    self.assertEqual(len(done), 1)
    self.assertIn("_shelx_hkl_file", new)
    self.assertIn("_shelx_hkl_checksum", new)
    self.assertLess(new.index("_shelx_hkl_checksum"), new.index("_twin_refln_datum_id"))
    self.assertEqual(T.hklf5_from_cif_text(new)[:-1], HKLF5)

  def test_cif_conversion_replacing(self):
    new, done = T.convert_cif_text(CIF, keep=False)
    self.assertEqual(len(done), 1)
    self.assertNotIn("_shelx_hkl_file", new)
    self.assertNotIn("_shelx_hkl_checksum", new)        # it belonged to the text that is gone
    self.assertIn("_olex2_submission_special_instructions", new)
    self.assertIn("4 2 0 2 1 5.67 0.80", new)

  def test_hklf4_is_left_alone(self):
    cif = CIF.replace("  -2\n", "   1\n")
    self.assertFalse(T.is_hklf5(cif))
    self.assertEqual(T.convert_cif_text(cif), (cif, []))
    loop4 = OLEX2_LOOP.replace(" -2\n", " 1\n")
    self.assertEqual(T.convert_cif_text(loop4), (loop4, []))

  def test_olex2_diffrn_refln_loop(self):
    """Olex2's CifMerge writes HKLF 5 as _diffrn_refln with the batch in scale_group_code: both loops stay."""
    new, done = T.convert_cif_text(OLEX2_LOOP)
    self.assertEqual(len(done), 1)
    self.assertIn("_diffrn_refln_scale_group_code", new)
    self.assertIn("_refine_ls_R_factor_gt 0.05", new)
    self.assertLess(new.index("_diffrn_refln_scale_group_code"), new.index("_twin_refln_datum_id"))
    self.assertLess(new.index("_twin_refln_datum_id"), new.index("_refine_ls_R_factor_gt"))
    self.assertEqual(T.hklf5_from_cif_text(new)[:-1], HKLF5)
    self.assertEqual(T.convert_cif_text(new), (new, []))   # merged again: no second loop
    replaced, _ = T.convert_cif_text(OLEX2_LOOP, keep=False)
    self.assertNotIn("_diffrn_refln_", replaced)
    self.assertIn("_twin_refln_datum_id", replaced)

  def test_only_blocks_without_the_loop(self):
    two = OLEX2_LOOP + OLEX2_LOOP.replace("data_x", "data_y")
    once, done = T.convert_cif_text(two)
    self.assertEqual(len(done), 2)
    self.assertEqual(T.hklf5_from_cif_text(once, "y")[:-1], HKLF5)

  def test_open_peak_is_an_error(self):
    with self.assertRaises(T.Hklf5Error):
      T.hklf5_to_rows(T.read_hklf5(HKLF5[:1]))

  def test_hkl_back_from_a_cif_block(self):
    new, _ = T.convert_cif_text("data_other\n_cell_length_a 5\n" + CIF)
    self.assertIsNone(T.hklf5_from_cif_text(new, "other"))
    self.assertEqual(T.hklf5_from_cif_text(new, "x")[:-1], HKLF5)
    self.assertEqual(T.hklf5_from_cif_text(new)[:-1], HKLF5)

  def test_cif_file_in_place_keeps_line_ends(self):
    import tempfile, shutil
    d = tempfile.mkdtemp()
    try:
      p = os.path.join(d, "x.cif")
      with open(p, "w", newline="\r\n") as f:
        f.write(CIF)
      self.assertEqual(len(T.convert_cif_file(p)), 1)
      with open(p, "rb") as f:
        raw = f.read()
      self.assertIn(b"_twin_refln_datum_id\r\n", raw)
      self.assertEqual(T.convert_cif_file(p), [])          # a second run changes nothing
      self.assertEqual(os.listdir(d), ["x.cif"])          # no temporary file left
    finally:
      shutil.rmtree(d, ignore_errors=True)

  def test_iotbx_reads_the_loop(self):
    try:
      sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "checks", "tests"))
      import _env
      _env.setup()
      import iotbx.cif
    except Exception as e:  # no cctbx next to this Olex2 tree
      self.skipTest("iotbx not available: %s" % e)
    for source in (CIF, OLEX2_LOOP):
      new, _ = T.convert_cif_text(source)
      model = iotbx.cif.reader(input_string=new).model()
      loop = model["x"].get_loop("_twin_refln")
      self.assertEqual(list(loop["_twin_refln_datum_id"]), ["1", "1", "2", "2", "3", "4"])


if __name__ == "__main__":
  unittest.main()
