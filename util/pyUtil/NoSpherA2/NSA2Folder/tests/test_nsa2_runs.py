import datetime
import math
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nsa2_runs as R

ORCA_LOG = """
                                 * O   R   C   A *
                         Program Version 6.1.0  -  RELEASE   -
                                       INPUT FILE
|  1> ! NoPop MiniPrint 3-21G r2SCAN DefGrid1 def2/J RIJCOSX CPCM(Water)
|  6> %coords
|  8>   charge -1
|  9>   mult 2
FINAL SINGLE POINT ENERGY     -10.5
FINAL SINGLE POINT ENERGY     -12.25
"""
PTB_LOG = """
       |                 P T B                      |
       Version 3.7, 08. Mar 2024
 nalpha           68
 nbeta            68
 nopen             0
 gaps (1st,2nd, eV)        :     3.642    3.905
"""
PTB_HEADER = ["origin: pTB", "source: pTB", "method: B3LYP", "basis_name: def2-SVP",
              "charge: 0", "multiplicity: 1", "ORCA_USE_CRYSTAL_QMMM: True"]


def _table(path, header, body):
  with open(path, "wb") as f:
    f.write(b"\t  SCATTERER_IDS\n")
    for h in header:
      f.write(("NSA2_%s\n" % h).encode())
    f.write(b"SOURCE_LABELS: O1 C1\n" + body)


class Base(unittest.TestCase):
  name = "s"

  def setUp(self):
    self.dir = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, self.dir)

  def add_run(self, when, header, log, wfn_ext, body):
    stamp = when.strftime("%Y-%m-%d_%H-%M-%S")
    d = os.path.join(R.history_root(self.dir), "%s_%s" % (self.name, stamp))
    os.makedirs(d)
    self._write(d, header, log, wfn_ext, body, when)
    return d

  def add_live(self, when, header, log, wfn_ext, body):
    self._write(self.dir, header, log, wfn_ext, body, when)

  def _write(self, d, header, log, wfn_ext, body, when):
    t = time.mktime(when.timetuple())
    _table(os.path.join(d, self.name + ".tscb"), header, body)
    with open(os.path.join(d, self.name + ".wfnlog"), "w") as f:
      f.write(log)
    with open(os.path.join(d, self.name + wfn_ext), "wb") as f:
      f.write(body * 2)
    for e in (".tscb", ".wfnlog", wfn_ext):
      os.utime(os.path.join(d, self.name + e), (t, t))


class TestReading(Base):

  def test_header(self):
    p = os.path.join(self.dir, "t.tscb")
    _table(p, PTB_HEADER, b"\x00\x01binary NSA2_fake: no")
    h = R.read_table_header(p)
    self.assertEqual(h["source"], "pTB")
    self.assertEqual(h["ORCA_USE_CRYSTAL_QMMM"], "True")
    self.assertNotIn("fake", h)

  def test_orca_log(self):
    p = os.path.join(self.dir, "o.wfnlog")
    with open(p, "w") as f:
      f.write(ORCA_LOG)
    info = R.read_wfnlog(p)
    self.assertEqual(info["program"], "ORCA")
    self.assertEqual(info["version"], "6.1.0")
    self.assertEqual(info["method"], "r2SCAN")
    self.assertEqual(info["basis_name"], "3-21G")
    self.assertEqual(info["charge"], "-1")
    self.assertEqual(info["multiplicity"], "2")
    self.assertEqual(info["energy"], "-12.25")

  def test_own_basis_block_wins_over_the_placeholder(self):
    """NoSpherA2's ORCA input: 3-21G on the ! line, the real basis set in a %basis block. The run is filed under
    the header's basis set (sucrose, def2-SVP, 14 December 2026: was 3-21G)."""
    log = ("                                 * O   R   C   A *\n"
           "|  1> ! NoPop MiniPrint 3-21G  3-21G MOL-CRYSTAL-QMMM r2SCAN DefGrid1 LooseSCF def2/J RIJCOSX\n"
           "|  6>         charge 0\n|  7>         mult 1\n"
           "|1994> %basis\n|1995> newgto C\n|2015> newgto H\n"
           "Number of basis functions                   ...    432\n"
           "FINAL SINGLE POINT ENERGY     -1290.5\n")
    p = os.path.join(self.dir, "b.wfnlog")
    with open(p, "w") as f:
      f.write(log)
    self.assertNotIn("basis_name", R.read_wfnlog(p))
    when = datetime.datetime(2026, 12, 14, 20, 51, 20)
    self.add_live(when, ["source: ORCA 6.1", "method: r2SCAN", "basis_name: def2-SVP", "charge: 0",
                         "multiplicity: 1", "ORCA_USE_CRYSTAL_QMMM: True"], log, ".gbw", b"\x00\x01data")
    run = R._make_run(self.dir, self.name, "now", when)
    self.assertEqual((run["method"], run["basis_name"], run["nbf"]), ("r2SCAN", "def2-SVP", "432"))

  def test_ptb_log(self):
    p = os.path.join(self.dir, "p.wfnlog")
    with open(p, "w") as f:
      f.write(PTB_LOG)
    info = R.read_wfnlog(p)
    self.assertEqual(info["program"], "pTB")
    self.assertEqual(info["version"], "3.7")
    self.assertEqual(info["multiplicity"], "1")
    self.assertEqual(info["gap"], "3.642")
    self.assertNotIn("energy", info)

  def test_program_name(self):
    self.assertEqual(R.program_name("ORCA 6.1"), "ORCA")
    self.assertEqual(R.program_name("discambMATTS2021"), "DiSCaMB")
    self.assertEqual(R.program_name(""), "")


def _run(program="ORCA", mult="1", energy="", gap="", method="r2SCAN", basis="def2-SVP", charge="0"):
  return dict(program=program, method=method, basis_name=basis, charge=charge,
              multiplicity=mult, qmmm=False, relativistic=False, solvation="",
              parts=0, energy=energy, gap=gap)


class TestDescribe(unittest.TestCase):

  def test_spin_states(self):
    """pTB first shot, then ORCA m=1 (iterative), m=3, m=5: one series each,
    the changed setting on each, energies compared within ORCA/r2SCAN/def2-SVP"""
    runs = ([_run("pTB", gap="3.6", method="", basis="")] * 2
            + [_run(mult="1", energy="-100.0"), _run(mult="1", energy="-100.01")]
            + [_run(mult="3", energy="-100.02")]
            + [_run(mult="5", energy="-99.9")])
    s = R.describe(R.group(runs))
    self.assertEqual([len(x["runs"]) for x in s], [2, 2, 1, 1])
    self.assertEqual(s[0]["changes"], ["q=0", "m=1"])
    self.assertEqual(s[0]["gap"], 3.6)
    self.assertIsNone(s[0]["delta_kj"])
    self.assertEqual(s[1]["changes"], ["q=0", "m=1", "r2SCAN/def2-SVP"])
    self.assertEqual(s[1]["energy"], -100.01)  # the last cycle's
    self.assertEqual(s[2]["changes"], ["m=3"])
    self.assertTrue(s[2]["lowest"])
    self.assertAlmostEqual(s[1]["delta_kj"], 0.01 * R.HARTREE_KJ, 3)
    self.assertFalse(s[3]["lowest"])

  def test_other_charge_not_compared(self):
    a, b = _run(energy="-3914.8"), _run(mult="3", energy="-3917.3")
    a["nbf"], b["nbf"] = "567", "1145"   # both say 3-21G: one has another basis set on the metal
    self.assertEqual([x["delta_kj"] for x in R.describe(R.group([a, b]))], [None, None])
    s = R.describe(R.group([_run(energy="-100.0"), _run(charge="1", energy="-99.0")]))
    self.assertEqual(s[1]["changes"], ["q=1"])
    self.assertIsNone(s[0]["delta_kj"])
    self.assertIsNone(s[1]["delta_kj"])


class TestScan(Base):

  def setUp(self):
    super(TestScan, self).setUp()
    t0 = datetime.datetime(2026, 7, 1, 9, 2, 18)
    self.add_run(t0, [], ORCA_LOG, ".gbw", b"orca")
    t1 = datetime.datetime(2026, 10, 20, 14, 23, 56)
    for i in range(3):
      self.add_run(t1 + datetime.timedelta(seconds=14 * i), PTB_HEADER, PTB_LOG,
                   ".xtb", b"ptb%d" % i)
    self.live_time = t1 + datetime.timedelta(seconds=200)
    self.add_live(self.live_time, PTB_HEADER, PTB_LOG, ".xtb", b"ptbL")

  def test_scan_and_group(self):
    runs = R.scan(self.dir, self.name)
    self.assertEqual(len(runs), 5)
    self.assertEqual(runs[0]["program"], "ORCA")
    self.assertFalse(runs[0]["header"])
    self.assertEqual(runs[0]["basis_name"], "3-21G")
    # pTB: the header's B3LYP/def2-SVP is the GUI's, not what ran
    self.assertEqual(runs[1]["method"], "")
    self.assertEqual(runs[1]["basis_name"], "")
    self.assertTrue(runs[1]["qmmm"])
    self.assertTrue(runs[-1].get("live"))
    # the iterative pTB refinement stays one series across the pause before
    # the latest run; only a change of settings starts a new one
    self.assertEqual([len(g) for g in R.group(runs)], [1, 4])
    self.assertEqual([len(g) for g in R.group(runs, gap=60)], [1, 3, 1])

  def test_switch_and_back(self):
    runs = R.scan(self.dir, self.name)
    table = R.switch_to(self.dir, self.name, runs[0])
    self.assertEqual(os.path.basename(table), "s.tscb")
    self.assertTrue(os.path.exists(os.path.join(self.dir, "s.gbw")))
    self.assertFalse(os.path.exists(os.path.join(self.dir, "s.xtb")))
    # the live run went into the history, named as NoSpherA2 would name it
    live_dir = os.path.join(R.history_root(self.dir),
                            "s_" + self.live_time.strftime("%Y-%m-%d_%H-%M-%S"))
    self.assertTrue(os.path.exists(os.path.join(live_dir, "s.xtb")))
    runs = R.scan(self.dir, self.name)
    self.assertEqual(len(runs), 5)
    self.assertFalse(any(r.get("live") for r in runs))
    self.assertEqual(R.active_index(runs, self.dir, self.name), 0)
    # switching on: the copies of run 0 are removed, nothing is lost
    R.switch_to(self.dir, self.name, runs[2])
    runs = R.scan(self.dir, self.name)
    self.assertEqual(len(runs), 5)
    self.assertEqual(R.active_index(runs, self.dir, self.name), 2)
    self.assertEqual(sorted(os.listdir(runs[0]["folder"])), ["s.gbw", "s.tscb", "s.wfnlog"])
    self.assertFalse(os.path.exists(os.path.join(self.dir, "s.gbw")))

  def test_relabelled_table_is_still_the_run(self):
    """Olex2 rewrites a table it takes up (labels to the current model): the
    run switched to is still known by its logs, and switching away keeps the
    history's original table."""
    runs = R.scan(self.dir, self.name)
    original = open(os.path.join(runs[0]["folder"], "s.tscb"), "rb").read()
    table = R.switch_to(self.dir, self.name, runs[0])
    _table(table, [], b"relabelled, longer than before")
    runs = R.scan(self.dir, self.name)
    self.assertEqual(len(runs), 5)
    self.assertFalse(any(r.get("live") for r in runs))
    self.assertEqual(R.active_index(runs, self.dir, self.name), 0)
    R.switch_to(self.dir, self.name, runs[1])
    runs = R.scan(self.dir, self.name)
    self.assertEqual(len(runs), 5)
    self.assertEqual(open(os.path.join(runs[0]["folder"], "s.tscb"), "rb").read(), original)

  def test_rearchived_copy_shown_once(self):
    """NoSpherA2 archives a switched-to run (relabelled table, new time) into
    a new folder: the same logs, so one chip."""
    runs = R.scan(self.dir, self.name)
    R.switch_to(self.dir, self.name, runs[0])
    dup = os.path.join(R.history_root(self.dir), "s_2026-10-25_07-17-41")
    os.makedirs(dup)
    for f in os.listdir(self.dir):
      if R.belongs(f, "s"):
        shutil.move(os.path.join(self.dir, f), os.path.join(dup, f))
    self.assertEqual(len(R.scan(self.dir, self.name)), 5)


class TestDisorder(Base):
  """Disorder: one wavefunction and log per part, <name>_part<N>.ext."""

  def add_parts(self, d, when, wfn_ext, body):
    t = time.mktime(when.timetuple())
    for p in (1, 2):
      for e, text in ((".wfnlog", PTB_LOG.encode()), (wfn_ext, body)):
        f = os.path.join(d, "%s_part%d%s" % (self.name, p, e))
        with open(f, "wb") as fh:
          fh.write(text)
        os.utime(f, (t, t))

  def setUp(self):
    super(TestDisorder, self).setUp()
    t0 = datetime.datetime(2026, 10, 24, 6, 24, 40)
    d = os.path.join(R.history_root(self.dir), "s_2026-10-24_06-24-40")
    os.makedirs(d)
    _table(os.path.join(d, "s.tscb"), [], b"old")
    self.add_parts(d, t0, ".gbw", b"orca")
    self.live_time = datetime.datetime(2026, 10, 25, 7, 9, 0)
    _table(os.path.join(self.dir, "s.tscb"), [], b"new")
    t = time.mktime(self.live_time.timetuple())
    os.utime(os.path.join(self.dir, "s.tscb"), (t, t))
    self.add_parts(self.dir, self.live_time, ".xtb", b"ptb")

  def test_belongs(self):
    self.assertTrue(R.belongs("s_part2.xtb", "s"))
    self.assertTrue(R.belongs("s.tscb", "s"))
    self.assertFalse(R.belongs("s_partly.xtb", "s"))
    self.assertFalse(R.belongs("s2.tscb", "s"))

  def test_parts_read(self):
    runs = R.scan(self.dir, self.name)
    self.assertEqual([r["parts"] for r in runs], [2, 2])
    self.assertEqual([r["program"] for r in runs], ["pTB", "pTB"])

  def test_switch_moves_part_files(self):
    runs = R.scan(self.dir, self.name)
    R.switch_to(self.dir, self.name, runs[0])
    top = sorted(f for f in os.listdir(self.dir) if R.belongs(f, "s"))
    self.assertEqual(top, ["s.tscb", "s_part1.gbw", "s_part1.wfnlog",
                           "s_part2.gbw", "s_part2.wfnlog"])
    live_dir = os.path.join(R.history_root(self.dir),
                            "s_" + self.live_time.strftime("%Y-%m-%d_%H-%M-%S"))
    self.assertEqual(sorted(os.listdir(live_dir)),
                     ["s.tscb", "s_part1.wfnlog", "s_part1.xtb",
                      "s_part2.wfnlog", "s_part2.xtb"])


def _binary_table(path, header_lines, data):
  """A .tscb as written: 4-byte header length, header, binary data straight after."""
  header = "\n".join("NSA2_%s" % h for h in header_lines).encode()
  with open(path, "wb") as f:
    f.write(len(header).to_bytes(4, "little") + header + data)


XHQE = ["source: XHARPy-QE", "origin: XHARPy-QE xharpy-qe-0.1.0",
        "XHARPY.functional: r2scan", "XHARPY.family: nc", "XHARPY.ecutwfc: 80.0",
        "XHARPY.ecutrho: 320.0", "XHARPY.kpoints: gamma"]


class TestXHARPyQE(Base):
  """A periodic generator: no log, no wavefunction, settings only in the header."""

  def add(self, when, partition):
    stamp = when.strftime("%Y-%m-%d_%H-%M-%S")
    d = os.path.join(R.history_root(self.dir), "%s_%s" % (self.name, stamp))
    os.makedirs(d)
    _binary_table(os.path.join(d, self.name + ".tscb"),
                  XHQE + ["XHARPY.partition: %s" % partition],
                  b"\x18\x00\x00\x00O1 C2\xc3!\x00binary")

  def test_last_line_does_not_run_into_the_data(self):
    p = os.path.join(self.dir, "t.tscb")
    _binary_table(p, XHQE + ["XHARPY.partition: mbis"], b"\x18\x00binary")
    self.assertEqual(R.read_table_header(p)["XHARPY.partition"], "mbis")

  def test_runs_and_series(self):
    t0 = datetime.datetime(2026, 11, 16, 14, 0, 0)
    self.add(t0, "embis_fixed_core")
    self.add(t0 + datetime.timedelta(minutes=5), "embis_fixed_core")
    self.add(t0 + datetime.timedelta(minutes=10), "mbis")
    runs = R.scan(self.dir, self.name)
    self.assertEqual([r["program"] for r in runs], ["XHARPy-QE"] * 3)
    self.assertEqual((runs[0]["method"], runs[0]["basis_name"], runs[0]["extra"]),
                     ("r2scan", "NC", "fc-EMBIS 80Ry"))
    series = R.describe(R.group(runs))
    self.assertEqual(len(series), 2)
    self.assertEqual(series[0]["changes"], ["r2scan/NC", "fc-EMBIS 80Ry"])
    self.assertEqual(series[1]["changes"], ["MBIS 80Ry"])

  def test_leftover_orca_files_are_not_its_own(self):
    # an ORCA run's .wfnlog and .gbw left beside an XHARPy-QE table
    _binary_table(os.path.join(self.dir, "s.tscb"), XHQE + ["XHARPY.partition: mbis"], b"\x00data")
    with open(os.path.join(self.dir, "s.wfnlog"), "w") as f:
      f.write(ORCA_LOG)
    with open(os.path.join(self.dir, "s.gbw"), "wb") as f:
      f.write(b"gbw")
    run = R._make_run(self.dir, "s", "live", datetime.datetime(2026, 11, 16, 16, 4))
    self.assertEqual(run["program"], "XHARPy-QE")
    self.assertEqual((run["energy"], run["log"], run["wfn"]), ("", None, None))


ORCA_GEOMETRY = """
---------------------------------
CARTESIAN COORDINATES (ANGSTROEM)
---------------------------------
  O      2.708898    5.157754    8.774070
  H      3.883597    4.588133   10.900940
  C      2.289285    5.065313    7.408816

----------------------------
CARTESIAN COORDINATES (A.U.)
"""
WFN = """GAUSSIAN              10 MOL ORBITALS    100 PRIMITIVES        2 NUCLEI
  O    1    (CENTRE  1)   1.00000000  0.00000000  0.00000000  CHARGE =  8.0
  CL   2    (CENTRE  2)   0.00000000  2.00000000  0.00000000  CHARGE = 17.0
CENTRE ASSIGNMENTS    1  1
"""

# P2(1), monoclinic: fractional -> cartesian (A), and its two operations
_A, _B, _C, _BETA = 7.77, 8.72, 10.86, math.radians(102.98)
ORTH = ((_A, 0.0, _C * math.cos(_BETA)), (0.0, _B, 0.0), (0.0, 0.0, _C * math.sin(_BETA)))
P21 = [(((1, 0, 0), (0, 1, 0), (0, 0, 1)), (0, 0, 0)),
       (((-1, 0, 0), (0, 1, 0), (0, 0, -1)), (0, 0.5, 0))]
MODEL = [(8, (0.10, 0.20, 0.30)), (8, (0.30, 0.25, 0.10)), (6, (0.20, 0.40, 0.25)),
         (1, (0.05, 0.10, 0.35)), (1, (0.35, 0.15, 0.05))]


def _screw(f):
  return (-f[0], f[1] + 0.5, -f[2])


class TestPositions(unittest.TestCase):

  def test_orca_log(self):
    pos = R._orca_positions(ORCA_GEOMETRY)
    self.assertEqual([e for e, _p in pos], ["O", "H", "C"])
    self.assertEqual(pos[2][1], (2.289285, 5.065313, 7.408816))

  def test_wfn_is_in_bohr(self):
    pos = R._wfn_positions(WFN)
    self.assertEqual([e for e, _p in pos], ["O", "CL"])
    self.assertAlmostEqual(pos[1][1][1], 2 * R.BOHR)

  def test_run_without_positions(self):
    d = tempfile.mkdtemp()
    try:
      log = os.path.join(d, "x.wfnlog")
      with open(log, "w") as f:
        f.write(PTB_LOG)
      self.assertIsNone(R.run_positions(dict(log=log, folder=d, table=os.path.join(d, "x.tscb"))))
      with open(os.path.join(d, "x.wfn"), "w") as f:
        f.write(WFN)
      self.assertEqual(len(R.run_positions(dict(log=log, folder=d, table=os.path.join(d, "x.tscb")))), 2)
    finally:
      shutil.rmtree(d)


class TestAlign(unittest.TestCase):

  def test_in_place(self):
    cols = [(z, f) for z, f in reversed(MODEL)]          # another column order
    placed, worst = R.align_columns(cols, MODEL, P21, ORTH)
    self.assertEqual([j for j, _f in placed], [4, 3, 2, 1, 0])
    self.assertAlmostEqual(worst, 0.0)

  def test_other_origin_and_symmetry_image(self):
    # as the sucrose runs: the model taken as its screw image, the origin
    # shifted along the polar axis, small refinement shifts on top
    cols = []
    for k, (z, f) in enumerate(MODEL):
      g = _screw(f)
      cols.append((z, (g[0] + 0.004 * k, g[1] + 0.37, g[2] - 1.0)))
    placed, worst = R.align_columns(cols, MODEL, P21, ORTH)
    self.assertEqual([j for j, _f in placed], [0, 1, 2, 3, 4])
    self.assertLess(worst, 0.5)
    # each column keeps its own geometry: only one shift for all of them
    s = [a - b for a, b in zip(placed[0][1], cols[0][1])]
    for (j, f), (_z, c) in zip(placed, cols):
      d = [a - b - t for a, b, t in zip(f, c, s)]
      self.assertTrue(all(abs(x - round(x)) < 1e-9 for x in d))

  def test_another_model_is_refused(self):
    cols = [(z, f) for z, f in MODEL]
    cols[2] = (6, (0.70, 0.40, 0.75))                    # one atom elsewhere
    self.assertIsNone(R.align_columns(cols, MODEL, P21, ORTH))

  def test_unknown_element_is_refused(self):
    cols = [(z, f) for z, f in MODEL]
    cols[0] = (17, cols[0][1])
    self.assertIsNone(R.align_columns(cols, MODEL, P21, ORTH))


class TestTidy(TestScan):

  def test_sizes(self):
    runs = R.scan(self.dir, self.name)
    self.assertGreater(R.run_size(runs[0]), 0)
    self.assertEqual(R.run_size(runs[-1]), 0)          # live: not in the history
    self.assertEqual(R.human_size(512), "512 B")
    self.assertEqual(R.human_size(3 * 1024 * 1024), "3.0 MB")

  def test_delete(self):
    runs = R.scan(self.dir, self.name)
    gone = R.delete_run(self.dir, runs[1])
    self.assertEqual(len(gone), 1)
    self.assertFalse(os.path.exists(runs[1]["folder"]))
    self.assertEqual(len(R.scan(self.dir, self.name)), 4)

  def test_never_the_live_run_or_elsewhere(self):
    runs = R.scan(self.dir, self.name)
    with self.assertRaises(ValueError):
      R.delete_run(self.dir, runs[-1])
    stray = dict(runs[0], folders=[self.dir])         # not a history folder
    with self.assertRaises(ValueError):
      R.delete_run(self.dir, stray)
    self.assertTrue(os.path.isdir(self.dir))

  def test_copies_go_with_the_run_shown(self):
    runs = R.scan(self.dir, self.name)
    # the same logs archived again under a later name: shown once
    src = runs[0]["folder"]
    dup = src[:-2] + "59"
    shutil.copytree(src, dup)
    runs = R.scan(self.dir, self.name)
    self.assertEqual(len(runs), 5)
    self.assertEqual(len(runs[0]["folders"]), 2)
    R.delete_run(self.dir, runs[0])
    self.assertFalse(os.path.exists(src) or os.path.exists(dup))


if __name__ == "__main__":
  unittest.main()
