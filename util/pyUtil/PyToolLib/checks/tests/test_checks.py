"""Tests for the checking engine, outside Olex2:

  D:/Python38/python.exe -W ignore -m unittest discover -s util/pyUtil/PyToolLib/checks/tests

Test CIFs: data/sucrose.cif (P2_1, Fo/Fc + instructions embedded), data/malbac.cif (P-1). Each test
changes a copy of one in a temporary folder. The benchmark test at the end runs only where the
test case it uses exists (it is confidential and not part of the repository).
"""

import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _env
_env.setup()

import checks
from checks import instructions

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
SUCROSE = os.path.join(DATA, "sucrose.cif")
MALBAC = os.path.join(DATA, "malbac.cif")


def by_id(report, block=None):
  b = report.blocks[0] if block is None else report.block(block)
  return {f["id"]: f for f in b.findings}, b


class Changed(object):
  """A copy of a test CIF with text replaced and/or lines starting with given labels removed."""

  def __init__(self, src, replace=(), drop_labels=()):
    self.src, self.replace, self.drop = src, replace, set(drop_labels)

  def __enter__(self):
    self.dir = tempfile.mkdtemp(prefix="checks_test_")
    with open(self.src, encoding="utf8") as f:
      text = f.read()
    for a, b in self.replace:
      assert a in text, "test setup: %r not in %s" % (a, os.path.basename(self.src))
      text = text.replace(a, b, 1)
    if self.drop:
      text = "\n".join(l for l in text.splitlines() if not (l.split() and l.split()[0] in self.drop)) + "\n"
    self.path = os.path.join(self.dir, os.path.basename(self.src))
    with open(self.path, "w", encoding="utf8") as f:
      f.write(text)
    return self.path

  def __exit__(self, *a):
    shutil.rmtree(self.dir, ignore_errors=True)


class TestInstructions(unittest.TestCase):

  def test_shel_either_order(self):
    # SHELXL takes the two limits in either order; 'SHEL 0.85 41' was read as d_min = 41 A (2026-11-30)
    self.assertEqual(instructions.parse("SHEL 0.85 41\nHKLF 4\n")["shel"], (41.0, 0.85))
    self.assertEqual(instructions.parse("SHEL 41 0.85\nHKLF 4\n")["shel"], (41.0, 0.85))
    self.assertEqual(instructions.parse("SHEL 999\nHKLF 4\n")["shel"], (999.0, 0.0))

  def test_after_end(self):
    ins = instructions.parse("WGHT 0.1 1.8\nL.S. 99\nHKLF 4\nEND\nWGHT 0.2000 0.0000\n"
                             "Q1   1   0.1 0.2 0.3  11.0  0.05  0.72\n")
    self.assertEqual(instructions.weights(ins), ([0.1, 1.8], [0.2, 0.0]))
    self.assertEqual(ins["ls"], ("L.S.", 99))
    self.assertEqual(len(ins["peaks"]), 1)
    self.assertAlmostEqual(ins["peaks"][0]["height"], 0.72)

  def test_twin_and_omit(self):
    ins = instructions.parse("TWIN\nBASF 0.75\nOMIT -1 4 3\nOMIT 2 5 1\nOMIT -3 55\nHKLF 4\n")
    self.assertTrue(instructions.is_inversion(ins["twin"]["matrix"]))
    self.assertFalse(ins["twin"]["explicit"])
    self.assertEqual(ins["omit_hkl"], [(-1, 4, 3), (2, 5, 1)])
    self.assertEqual(ins["omit_s"], (-3.0, 55.0))

  def test_continuation(self):
    ins = instructions.parse("TWIN -1 0 0 =\n 0 -1 0 0 0 -1 2\nHKLF 4\n")
    self.assertTrue(ins["twin"]["explicit"])
    self.assertEqual(ins["twin"]["n"], 2)


class TestClean(unittest.TestCase):

  def test_sucrose(self):
    rep = checks.run(SUCROSE)
    f, b = by_id(rep)
    self.assertEqual(b.failed, {})
    self.assertEqual(f["missing_h"]["level"], "good")
    self.assertEqual(f["geometry"]["level"], "good")
    self.assertIn("r1", f)
    for x in rep.findings:  # every finding carries the fields tools rely on
      for k in ("id", "group", "level", "note", "values", "anchors", "block"):
        self.assertIn(k, x)
      self.assertIn(x["level"], checks.LEVELS)

  def test_block_and_blocks(self):
    self.assertEqual(checks.blocks(SUCROSE), ["sucrose"])
    with self.assertRaises(checks.CheckError):
      checks.run(SUCROSE, block="nonesuch")

  def test_limits_override(self):
    rep = checks.run(SUCROSE, limits=dict(r1_gt=(0.001, 0.002)), only=["publication"])
    f, _ = by_id(rep)
    self.assertEqual(f["r1"]["level"], "bad")


class TestHydrogens(unittest.TestCase):

  def test_missing(self):
    with Changed(SUCROSE, drop_labels=["H23", "H21", "H11", "H25"]) as p:
      f, _ = by_id(checks.run(p, only=["hydrogens"]))
    m = f["missing_h"]
    self.assertEqual(m["level"], "warn")
    self.assertEqual(set(m["anchors"]["atoms"]), {"O23", "O21", "C11", "C25"})

  def test_water_without_h(self):
    # an O atom with no neighbour: give O23 coordinates far from everything (and drop its H)
    with Changed(SUCROSE, drop_labels=["H23"]) as p:
      cf = checks.CifFile(p)
      cd = checks.CifData(cf)
      from checks import hydrogens, connectivity
      atoms = connectivity.build(cd)
      o23 = next(a for a in atoms if a.label == "O23")
      o23.nb[:] = []   # isolated
      missing, extra, water = hydrogens._analyse(cd)
      self.assertIn("O23", water)


AXIS_CIF = """data_axis
_cell_length_a 6
_cell_length_b 6
_cell_length_c 5
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 120
_space_group_name_H-M_alt 'P 3'
loop_
_space_group_symop_operation_xyz
'x, y, z'
'-y, x-y, z'
'-x+y, -x, z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_U_iso_or_equiv
_atom_site_occupancy
O1 O 0 0 0 0.02 1
S1 S 0.27 0 0 0.02 1
O2 O 0.395 0.25 0 0.02 1
"""


class TestGeometry(unittest.TestCase):

  def test_threefold_axis(self):
    # 9 Dec 2026: O1 on a threefold axis, S1 around it; O1...O2 through a turned image of S1 came out 0.8 A
    # (the image's bond vector to O2 was added unturned). Really O1-S1-O2 is 90 deg, O1...O2 2.08 A.
    d = tempfile.mkdtemp(prefix="checks_test_")
    try:
      p = os.path.join(d, "axis.cif")
      with open(p, "w") as f:
        f.write(AXIS_CIF)
      f, _ = by_id(checks.run(p, only=["geometry"]))
      self.assertEqual(f["geometry"]["level"], "good", f["geometry"].get("note"))
    finally:
      shutil.rmtree(d, ignore_errors=True)


class TestRefinement(unittest.TestCase):

  def test_twin_in_centric(self):
    with Changed(MALBAC, replace=[("\nL.S. 4\n", "\nL.S. 4\nTWIN\nBASF 0.74861\n")]) as p:
      f, _ = by_id(checks.run(p, only=["twin_centric"]))
    self.assertEqual(f["twin_centric"]["level"], "warn")
    self.assertIn("P -1", f["twin_centric"]["note"])

  def test_twin_acentric_is_info(self):
    with Changed(SUCROSE, replace=[("\nL.S. 4 0 0\n", "\nL.S. 4 0 0\nTWIN\nBASF 0.1\n")]) as p:
      f, _ = by_id(checks.run(p, only=["twin_centric"]))
    self.assertEqual(f["twin_centric"]["level"], "info")

  def test_weights_not_refined(self):
    # SHELXL .res: WGHT used in the header, the suggested one after END
    with Changed(MALBAC, replace=[("\nEND\n", "\nEND\nWGHT 0.2000 0.0000\n")]) as p:
      f, _ = by_id(checks.run(p, only=["weights"]))
    self.assertEqual(f["weights"]["level"], "warn")
    self.assertEqual(f["weights"]["values"]["suggested"], [0.2, 0.0])

  def test_weights_refined(self):
    with Changed(MALBAC, replace=[("\nEND\n", "\nEND\nWGHT 0.0706 0.7805\n")]) as p:
      f, _ = by_id(checks.run(p, only=["weights"]))
    self.assertEqual(f["weights"]["level"], "good")

  def test_ls_cycles(self):
    with Changed(MALBAC, replace=[("\nL.S. 4\n", "\nL.S. 99\n")]) as p:
      f, _ = by_id(checks.run(p, only=["ls_cycles"]))
    self.assertEqual(f["ls_cycles"]["level"], "info")
    self.assertEqual(f["ls_cycles"]["values"]["cycles"], 99)

  def test_reversed_shel_keeps_data(self):
    # fcalc filters the reflections by SHEL: reversed limits must not remove everything
    with Changed(SUCROSE, replace=[("\nSHEL 15 0.8\n", "\nSHEL 0.8 15\n")]) as p:
      cd = checks.CifData(p)
      self.assertEqual(cd.ins["shel"], (15.0, 0.8))


class TestPieces(unittest.TestCase):
  """Small parts that came over from the Dashboard (its tests moved here with the code, 2026-11-30)."""

  def test_parse_formula(self):
    from checks.elements import parse_formula, fmt_formula
    self.assertEqual(parse_formula("C60 H66 S6"), dict(C=60, H=66, S=6))
    self.assertEqual(parse_formula("C2 H6.5 O0.5 D"), dict(C=2, H=7.5, O=0.5))
    self.assertIsNone(parse_formula("2(C6 H6)"))
    self.assertEqual(fmt_formula(dict(O=1, H=2, C=1)), "C H2 O")

  def test_instruction_pieces(self):
    ri = instructions.parse("SFAC C H O\nSFAC Co 1 2 3 4 5 6 7 8 9 10 11\nUNIT 4 8 2 1\nOMIT 0 0 1\nOMIT -1 2 3\n"
                            "OMIT -3 50\nEADP O1 O2\nHKLF 4\nEND\nQ1   1   0.1 0.2 0.3  11.0 0.05 1.23\n")
    self.assertEqual(ri["sfac"], ["C", "H", "O", "Co"])
    self.assertEqual((len(ri["omit_hkl"]), ri["omit_s"][1], ri["eadp"]), (2, 50.0, ["O1 O2"]))
    self.assertEqual(ri["peaks"][0]["height"], 1.23)
    self.assertEqual(instructions.parse("SFAC C H BA SI CL")["sfac"], ["C", "H", "Ba", "Si", "Cl"])

  def test_real_resolution(self):
    from checks.practice import real_resolution
    sh = [dict(d_lo=d + 0.1, d_hi=d, i_sig=v) for d, v in ((1.2, 20), (1.0, 8), (0.9, 3), (0.8, 1), (0.7, 0.4))]
    d = real_resolution(sh)
    self.assertTrue(0.8 < d < 0.95, d)
    sh[-1]["i_sig"] = 2.5
    self.assertIsNone(real_resolution(sh))

  def test_mask_words_are_no_description(self):
    from checks.practice import _names_content
    self.assertFalse(_names_content("removed by SQUEEZE (Sluis and Spek, 1990) in PLATON98 (Spek, 1998)"))
    self.assertFalse(_names_content("TITL x.res\n# Solvent Accessible Volume = 2689"))  # PLATON's .sqf header
    self.assertTrue(_names_content("consistent with 0.8[C4H8O] per formula unit"))
    self.assertTrue(_names_content("two water molecules per void"))

  def test_squeeze_loop_in_fab(self):
    """SHELXL's .fab in _shelx_fab_file: hkl lines, then the void loop, then PLATON's .sqf listing (2026-12-02:
    the CIF reader stopped at the hkl lines, so a described mask looked like 'unlocated H atoms or a mask?')."""
    from checks.practice import _loop_from_text
    fab = ("\n   1   0   0   0.87   0.00\n  -1   5  42  -3.67   0.00\n# SQUEEZE RESULTS (Version =  60124)\n"
           "loop_\n  _platon_squeeze_void_nr\n  _platon_squeeze_void_average_x\n"
           "  _platon_squeeze_void_volume\n  _platon_squeeze_void_count_electrons\n  _platon_squeeze_void_content\n"
           "   1  0.028     34265      7601 ' '\n   2  0.110        10         0 ' '\n"
           "# Missing Reflections Below sin(th)/lambda = 0.25\nloop_\n  _platon_missing_refln_index_h\n    2\n"
           "_platon_squeeze_void_probe_radius                  1.20\n_platon_squeeze_details\n)\n"
           "TITL exp_8761         I 1 2/a 1    R = 0.15\nC101 0.501 0.298 0.243 !       2.05 eA-3\n")
    rows, details = _loop_from_text(fab, "_platon_squeeze_void_")
    self.assertEqual([(r[0], r[1]) for r in rows], [("1", "7601"), ("2", "0")])
    self.assertEqual(rows[0][2], " ")
    self.assertIsNone(details)


class TestResolution(unittest.TestCase):

  def test_cc_significance(self):
    from checks.practice import cc_significant
    self.assertIsNone(cc_significant(0.9, 20))        # too few reflections to tell
    self.assertFalse(cc_significant(-0.1, 1000))
    self.assertFalse(cc_significant(0.05, 1000))
    self.assertTrue(cc_significant(0.15, 1000))        # weak but significant with many reflections
    self.assertFalse(cc_significant(0.3, 60))

  def test_cc_half_with_unmerged_data(self):
    rep = checks.run(SUCROSE, only=["resolution_real"])
    v = by_id(rep)[0]["resolution_real"]["values"]
    self.assertTrue(v["cc_half_available"])
    self.assertIsNone(v["d_cc_half"])                  # signal to the edge
    self.assertGreater(v["outer_cc_half"], 0.9)
    self.assertEqual(len(v["shells"]), len([s for s in v["shells"] if s["cc_half"] is not None]))

  def test_no_cc_half_from_merged_data(self):
    rep = checks.run(MALBAC, only=["resolution_real"])
    f = by_id(rep)[0]["resolution_real"]
    self.assertFalse(f["values"]["cc_half_available"])
    self.assertIn("CC½ not available", f["detail"])


class TestDataQuality(unittest.TestCase):
  """stats.data_quality: R_meas, R_pim, CC1/2, CC*, CC_work and Bijvoet differences from the unmerged data."""

  def test_sucrose(self):
    from checks.cifdata import CifData
    from checks import stats
    q = stats.data_quality(CifData(SUCROSE))
    o = q["overall"]
    self.assertFalse(q["merged_input"])
    self.assertGreater(o["mult"], 2)
    self.assertTrue(o["rpim"] < o["rint"] < o["rmeas"])        # the order multiplicity > 1 forces
    self.assertTrue(o["cc_sig"] and 0.99 < o["cc_half"] < o["cc_star"] <= 1)
    self.assertGreater(o["cc_work"], 0.99)
    self.assertEqual(len(q["shells"]), 10)
    self.assertGreater(q["shells"][0]["i_sig"], q["shells"][-1]["i_sig"])
    self.assertAlmostEqual(q["reported"]["rint"], 0.0339, places=4)
    a = q["anomalous"]                                         # P2_1, light atoms: pairs measured, no signal
    self.assertGreater(a["n_pairs"], 1000)
    self.assertLess(a["ratio_calc"], 0.005)
    self.assertEqual(a["cc_sign"], 0)

  def test_merged_data(self):
    from checks.cifdata import CifData
    from checks import stats
    q = stats.data_quality(CifData(MALBAC))
    self.assertTrue(q["merged_input"])
    self.assertEqual(q["shells"], [])

  def test_list4_table_as_hkl(self):
    from checks.cifdata import CifData
    fixed = "   1   0   0   10.00    1.00   1\n   2   0   0   20.00    2.00   1\n"
    list4 = (" 1   0   0    26985.60    26715.33    407.80 o\n"
             "   2   0   0     5421.34     5642.50    100.29 o\n")
    for text, I, s in ((fixed, [10, 20], [1, 2]), (list4, [26715.33, 5642.5], [407.8, 100.29])):
      cd = CifData(SUCROSE)
      cd.text = lambda name, t=text: t if name == "_shelx_hkl_file" else None
      a = cd._read_shelx_hkl()
      self.assertEqual((list(a.data()), list(a.sigmas())), (I, s))
      self.assertEqual(cd.raw_skipped_lines, 0)

  def test_cc_star(self):
    from checks.stats import cc_star
    self.assertIsNone(cc_star(0))
    self.assertAlmostEqual(cc_star(1.0), 1.0)
    self.assertAlmostEqual(cc_star(0.143), 0.5, places=2)     # the usual 'CC1/2 = 0.143' cut-off: CC* = 0.5


class TestInstructionsMatch(unittest.TestCase):
  """The CIF's atoms against its embedded .res (2026-11-30: 0.006 A apart was 'bad'; residues were mismatched)."""
  ATOM = "O1    3     0.39121  0.59103  0.17118  11.00000"

  def level(self, new_atom_line=None):
    rep = [(self.ATOM, new_atom_line)] if new_atom_line else []
    with Changed(SUCROSE, replace=rep) as path:
      f = by_id(checks.run(path, only=["instructions_match"]))[0]["instructions_atoms"]
    return f["level"], f["detail"]

  def test_same_cycle_is_good(self):
    self.assertEqual(self.level()[0], "good")

  def test_another_cycle_within_su_is_info(self):
    lev, det = self.level("O1    3     0.39121  0.59103  0.17148  11.00000")   # 0.0033 A, about 1.7 su
    self.assertEqual(lev, "info", det)
    self.assertIn("not from the same refinement cycle", det)

  def test_large_shift_is_warn(self):
    lev, det = self.level("O1    3     0.39121  0.59103  0.17418  11.00000")   # 0.033 A, many su
    self.assertEqual(lev, "warn", det)
    self.assertIn("O1 moved", det)

  def test_other_atoms_are_bad(self):
    self.assertEqual(self.level("O1X   3     0.39121  0.59103  0.17118  11.00000")[0], "bad")

  def test_residue_labels(self):
    from checks.consistency import _cif_labels
    ins = "SFAC C O F\nUNIT 1 1 1\nC1 1 0 0 0 11\nRESI occf3 5\nO1 2 0 0 0 11\nF1 3 0 0 0 11\nRESI 6 occf3\n" \
          "O1 2 0 0 0 11\nRESI 0\nC2 1 0 0 0 11\nHKLF 4\nEND\n"
    self.assertEqual(_cif_labels(ins, ["C1", "O1", "F1", "O1", "C2"]), ["C1", "O1_5", "F1_5", "O1_6", "C2"])


class TestBenchmark(unittest.TestCase):
  """The test case the engine was first checked against (2026-11-30): a CIF with four structures (A-D).
  Confidential, so not in the repository: set CHECKS_BENCHMARK_CIF to its path to run this test."""
  CIF = os.environ.get("CHECKS_BENCHMARK_CIF", "")

  @unittest.skipUnless(CIF and os.path.isfile(CIF), "CHECKS_BENCHMARK_CIF not set (confidential test case)")
  def test_case(self):
    rep = checks.run(self.CIF)
    names = [b.name for b in rep.blocks]
    self.assertEqual(len(names), 4)
    for b in rep.blocks:
      self.assertEqual(b.failed, {}, b.name)
    fa, _ = by_id(rep, names[0])
    fc, _ = by_id(rep, names[2])
    fd, _ = by_id(rep, names[3])
    # A: the minor ester and tBu parts are impossible
    self.assertEqual(fa["geometry"]["level"], "warn")
    self.assertTrue({"C35B", "C36B", "O59A"} <= set(fa["geometry"]["anchors"]["atoms"]))
    self.assertEqual(fa["ls_cycles"]["level"], "info")
    # C: inversion twin in P-1, weights not refined, OMITs
    self.assertEqual(fc["twin_centric"]["level"], "warn")
    self.assertEqual(fc["weights"]["level"], "warn")
    self.assertEqual(fc["omits"]["values"]["n"], 96)
    self.assertEqual(fc["omits"]["level"], "warn")
    self.assertEqual(fc["resolution_real"]["level"], "bad")
    # its outer shells: <I/sigma> 0.5, yet CC1/2 0.49 and significant -- reported, not used to soften by default
    v = fc["resolution_real"]["values"]
    self.assertTrue(v["cc_half_available"])
    self.assertIsNone(v["d_cc_half"])
    soft = checks.run(self.CIF, block=names[2], only=["resolution_real"], limits=dict(cc_half_soften=0.45))
    self.assertEqual(by_id(soft)[0]["resolution_real"]["level"], "info")
    # D: weights, 198 OMITs
    self.assertEqual(fd["weights"]["level"], "warn")
    self.assertEqual(fd["omits"]["values"]["n"], 198)
    # all H atoms are there
    for b in rep.blocks:
      self.assertEqual(by_id(rep, b.name)[0]["missing_h"]["level"], "good", b.name)


if __name__ == "__main__":
  unittest.main()


class TestCifItems(unittest.TestCase):
  """cifitems.py and the additions moved from CifPlus (2026-11-30)."""

  def test_sucrose_clean(self):
    f, b = by_id(checks.run(SUCROSE))
    self.assertEqual(b.failed, {})
    for k in ("items_data", "items_refinement", "items_absorption", "items_cell", "items_crystal",
              "items_instrument", "absorption_needed", "ueq_range", "restraints", "weighting", "crystal_size"):
      self.assertIn(k, f)
      self.assertEqual(f[k]["level"], "good", (k, f[k]["note"]))
    self.assertEqual(f["weighting"]["values"], dict(a=0.0271, b=0.1519))
    self.assertNotIn("temperature", f)
    self.assertNotIn("shift_mean", f)

  def test_missing_and_superseded_items(self):
    with Changed(SUCROSE, replace=[("_diffrn_reflns_av_unetI/netI ", "_diffrn_reflns_av_sigmaI/netI ")],
                 drop_labels=["_cell_measurement_reflns_used", "_exptl_crystal_colour"]) as p:
      f, _ = by_id(checks.run(p, only=["items"]))
    self.assertEqual(f["items_data"]["level"], "good")        # the old item still counts
    self.assertEqual(f["items_superseded"]["level"], "info")
    self.assertEqual(f["items_cell"]["anchors"]["items"], ["_cell_measurement_reflns_used"])
    self.assertEqual(f["items_crystal"]["values"]["missing"], ["_exptl_crystal_colour"])

  def test_default_temperature_and_size(self):
    with Changed(SUCROSE, replace=[("_diffrn_ambient_temperature        120(2)", "_diffrn_ambient_temperature        293(2)"),
                                   ("_exptl_crystal_size_min            0.1", "_exptl_crystal_size_min            0.02")]) as p:
      f, _ = by_id(checks.run(p, only=["conditions"]))
    self.assertEqual(f["temperature"]["level"], "info")
    self.assertEqual(f["crystal_size"]["level"], "warn")
    self.assertIn("very small", f["crystal_size"]["note"])

  def test_absorption_needed(self):
    with Changed(SUCROSE, replace=[("_exptl_absorpt_coefficient_mu      0.142", "_exptl_absorpt_coefficient_mu      6.5")],
                 drop_labels=["_exptl_absorpt_correction_type"]) as p:
      f, _ = by_id(checks.run(p, only=["absorption_needed"]))
    self.assertEqual(f["absorption_needed"]["level"], "warn")
    self.assertIn("no absorption correction", f["absorption_needed"]["note"])

  def test_ueq_range_and_restraints(self):
    with Changed(SUCROSE, replace=[(" C13 C 0.5644(2) 0.3022(2) 0.28542(15) 0.0247(4)", " C13 C 0.5644(2) 0.3022(2) 0.28542(15) 0.0047(4)"),
                                   ("_refine_ls_number_restraints       1", "_refine_ls_number_restraints       12")]) as p:
      f, _ = by_id(checks.run(p, only=["ueq_range", "restraints"]))
    self.assertEqual(f["ueq_range"]["level"], "warn")
    self.assertEqual(f["ueq_range"]["values"]["small"], ["C13"])
    self.assertEqual(f["ueq_range"]["anchors"]["groups"], [["C13"]])
    self.assertEqual(f["restraints"]["level"], "warn")

  def test_weighting_forms(self):
    from checks.cifitems import weighting_ab, stripped_special_details
    self.assertEqual(weighting_ab("w=1/[\s^2^(Fo^2^)+(0.0393P)^2^+0.2715P] where P=(Fo^2^+2Fc^2^)/3"), (0.0393, 0.2715))
    self.assertEqual(weighting_ab("w=1/[\s^2^(Fo^2^)+3.5P] where P=(Fo^2^+2Fc^2^)/3"), (0.0, 3.5))
    self.assertEqual(weighting_ab("w=1/[\s^2^(Fo^2^)+(0.1P)^2^] where P=(Fo^2^+2Fc^2^)/3"), (0.1, 0.0))
    self.assertIsNone(weighting_ab("calc"))
    t = ("Refinement of F^2^ against ALL reflections.  The weighted R-factor wR and goodness of fit S are based on F^2^, "
         "and R-factors based on ALL data will be even larger.")
    self.assertEqual(stripped_special_details(t), "[SHELXL]")

  def test_mean_shift(self):
    with Changed(SUCROSE, replace=[("_refine_ls_shift/su_mean           0.0000", "_refine_ls_shift/su_mean           0.0300")]) as p:
      f, _ = by_id(checks.run(p, only=["publication"]))
    self.assertEqual(f["shift_mean"]["level"], "warn")

  def test_chk_precision_and_formula(self):
    from checks.platon import parse_chk
    text = ("# Data: x.cif - Type: CIF          Bond Precision  O- C = 0.0137 A\n"
            "#    SumFormula C6 H12 O6 [+ solvent]\n#      Reported C6 H12 O6\n"
            "#                 Reported P -1               -P 1                     triclinic\n")
    _, info = parse_chk(text)
    self.assertEqual(info["bond_precision"], dict(bond="O-C", value=0.0137))
    self.assertEqual(info["formula"], dict(calc="C6 H12 O6 [+ solvent]", reported="C6 H12 O6"))

  def test_twin_without_rint(self):
    """HKLF 5 data without R_int: not a missing item, an info note to say why."""
    with Changed(SUCROSE, replace=[("HKLF 4", "HKLF 5")], drop_labels=["_diffrn_reflns_av_R_equivalents"]) as p:
      f, _ = by_id(checks.run(p, only=["items"]))
    self.assertEqual(f["items_data"]["level"], "good", f["items_data"].get("note"))
    self.assertEqual(f["rint_twin"]["level"], "info")
    with Changed(SUCROSE, drop_labels=["_diffrn_reflns_av_R_equivalents"]) as p:   # not twinned: missing
      f, _ = by_id(checks.run(p, only=["items"]))
    self.assertEqual(f["items_data"]["values"]["missing"], ["_diffrn_reflns_av_R_equivalents"])
    self.assertNotIn("rint_twin", f)

  def test_platon_alert_codes_in_notes(self):
    """Findings taken from PLATON name the alert behind them."""
    from checks import platon
    fake = dict(alerts=[dict(code="PLAT340", type="3", level="B", text="Low Bond Precision on  C-C Bonds",
                             needs_reply=False, reply="x"),
                        dict(code="PLAT041", type="1", level="C", text="Calc. and Reported SumFormula  Strings Differ",
                             needs_reply=False, reply=None)],
                counts=dict(A=0, B=1, C=1, G=0), file="sucrose.chk", stale=False,
                bond_precision=dict(bond="C-C", value=0.0213), formula=dict(calc="C6 H12 O6", reported="C6 H10 O6"))
    real = platon.checkcif
    platon.checkcif = lambda cd, settings=None: fake
    try:
      f, _ = by_id(checks.run(SUCROSE, only=["checkcif"]))
    finally:
      platon.checkcif = real
    self.assertIn("PLATON PLAT340, B alert, answered", f["bond_precision"]["note"])
    self.assertIn("PLATON PLAT041, C alert", f["chk_formula"]["note"])
    note = f["checkcif"]["note"]   # each A/B alert named, with its reply or that it has none
    self.assertIn('PLAT340 (B) Low Bond Precision on C-C Bonds: reply "x"', note)
    self.assertEqual([a["code"] for a in f["checkcif"]["values"]["ab"]], ["PLAT340"])

  def test_entry_names_cut_by_platon(self):
    from checks.platon import entry_for
    entries = {"rdpm362": "A", "m_sc_y_bn_c2_col": "B", "cdpm80": "C"}
    self.assertEqual(entry_for(entries, "rdpm362"), "A")
    self.assertEqual(entry_for(entries, "m_sc_y_bn_c2_col1__twin1_hklf4"), "B")
    self.assertIsNone(entry_for(entries, "rdpm3"))                     # a shorter name never matches a longer entry
    self.assertIsNone(entry_for({"m_sc_y_bn_c2_col": "B", "M_SC_Y_BN_C2_COL": "D"}, "m_sc_y_bn_c2_col1_x"))  # ambiguous

  def test_r_percent_option(self):
    f, _ = by_id(checks.run(SUCROSE, only=["publication"]))
    self.assertTrue(f["r1"]["value"].endswith("%"), f["r1"]["value"])
    self.assertIn("5%", f["r1"]["limit"])
    f, _ = by_id(checks.run(SUCROSE, only=["publication"], options=dict(r_percent=False)))
    self.assertTrue(f["r1"]["value"].startswith("0."), f["r1"]["value"])
    self.assertIn("0.05", f["r1"]["limit"])

  def test_open_alerts_counted(self):
    from checks import platon
    fake = dict(alerts=[dict(code="PLAT340", level="B", text="Low Bond Precision on  C-C Bonds ......", reply="Noise.",
                             needs_reply=False),
                        dict(code="PLAT995", level="B", text="Can not Recreate .fcf from Embedded  .res & .hkl",
                             reply=None, needs_reply=True)],
                counts=dict(A=0, B=2, C=0, G=0), file="x.chk", stale=False)
    real = platon.checkcif
    platon.checkcif = lambda cd, settings=None: fake
    try:
      f, _ = by_id(checks.run(SUCROSE, only=["checkcif"]))
    finally:
      platon.checkcif = real
    note = f["checkcif"]["note"]
    self.assertIn("1 of 2 A/B alerts without a reply in the CIF: PLAT995", note)
    self.assertIn('PLAT340 (B) Low Bond Precision on C-C Bonds: reply "Noise."', note)
    self.assertIn("PLAT995 (B) Can not Recreate .fcf from Embedded .res & .hkl: no reply", note)


class TestPlatonFormula(unittest.TestCase):

  def test_multiples_and_solvent(self):
    from checks.platon import same_formula
    self.assertTrue(same_formula("C213 H312 Cl4 Ga4 N16 O4 Si4", "C53.25 H78 Cl Ga N4 O Si"))
    self.assertTrue(same_formula("C58 H67 Al2 B4 F56 N4 O6 Y [+ solvent]", "C58 H67 Al2 B4 F56 N4 O6 Y"))
    self.assertFalse(same_formula("C6 H12 O6", "C6 H10 O6"))
    self.assertFalse(same_formula("C6 H12 O6", "C6 H12 O6 N"))


class TestFileLabel(unittest.TestCase):
  """The form-factor note names the file, not the full path the CIF records (it widened the CifPlus panel)."""

  def test_path_to_name(self):
    from checks.consistency import file_label
    doubled = "C:" + "\\\\".join(["", "Users", "Horst", "RSC", "System_2", "x.tsc"])   # as NoSpherA2 writes it in the CIF
    self.assertEqual(file_label(doubled), "x.tsc")
    self.assertEqual(file_label("C:\\Users\\Horst\\x.tscb"), "x.tscb")
    self.assertEqual(file_label("/home/me/run/x.tsc"), "x.tsc")
    self.assertEqual(file_label("x.tsc"), "x.tsc")
    self.assertEqual(file_label(""), "")
