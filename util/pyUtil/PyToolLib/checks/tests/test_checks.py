"""Tests for the checking engine, outside Olex2:

  D:/Python38/python.exe -W ignore -m unittest discover -s util/pyUtil/PyToolLib/checks/tests

Test CIFs: data/sucrose.cif (P2_1, Fo/Fc + instructions embedded), data/malbac.cif (P-1). Each test
changes a copy of one in a temporary folder. The benchmark test at the end runs only where the
referee case it uses exists (it is confidential and not part of the repository).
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
    from checks.referee import real_resolution
    sh = [dict(d_lo=d + 0.1, d_hi=d, i_sig=v) for d, v in ((1.2, 20), (1.0, 8), (0.9, 3), (0.8, 1), (0.7, 0.4))]
    d = real_resolution(sh)
    self.assertTrue(0.8 < d < 0.95, d)
    sh[-1]["i_sig"] = 2.5
    self.assertIsNone(real_resolution(sh))

  def test_mask_words_are_no_description(self):
    from checks.referee import _names_content
    self.assertFalse(_names_content("removed by SQUEEZE (Sluis and Spek, 1990) in PLATON98 (Spek, 1998)"))
    self.assertFalse(_names_content("TITL x.res\n# Solvent Accessible Volume = 2689"))  # PLATON's .sqf header
    self.assertTrue(_names_content("consistent with 0.8[C4H8O] per formula unit"))
    self.assertTrue(_names_content("two water molecules per void"))


class TestResolution(unittest.TestCase):

  def test_cc_significance(self):
    from checks.referee import cc_significant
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
  """The referee case the engine was first checked against (2026-11-30): a CIF with four structures (A-D).
  Confidential, so not in the repository: set CHECKS_BENCHMARK_CIF to its path to run this test."""
  CIF = os.environ.get("CHECKS_BENCHMARK_CIF", "")

  @unittest.skipUnless(CIF and os.path.isfile(CIF), "CHECKS_BENCHMARK_CIF not set (confidential referee case)")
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
