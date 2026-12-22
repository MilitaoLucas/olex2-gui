"""Bond lengths against typical values (checks.bondref; came from the Dashboard with its code, 2026-11-30)."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _env  # noqa: E402
_env.setup()

from checks import bondref as br  # noqa: E402

SUCROSE = os.path.join(HERE, "data", "sucrose_nsa2.cif")


def simple_loops(text):
  """{tag: [values]} for the plain loops of a CIF (enough for atom sites and bonds)."""
  out, lines, i = {}, text.splitlines(), 0
  while i < len(lines):
    if lines[i].strip() != "loop_":
      i += 1
      continue
    tags, vals = [], []
    i += 1
    while i < len(lines) and lines[i].strip().startswith("_"):
      tags.append(lines[i].strip())
      i += 1
    while i < len(lines) and lines[i].strip() and not lines[i].strip().startswith(("_", "loop_", ";", "data_")):
      vals += lines[i].split()
      i += 1
    if tags and len(vals) % len(tags) == 0:
      for k, t in enumerate(tags):
        out.setdefault(t, vals[k::len(tags)])
  return out


class FakeCif(object):
  def __init__(self, block, probe="x-ray"):
    self.block, self.probe = block, probe

  def loop(self, *keys):
    cols = [self.block.get(k) for k in keys]
    return None if any(c is None for c in cols) else list(zip(*cols))


def benzene_ring(d="1.390(2)"):
  atoms = {"C%d" % i: ("C", False, 0) for i in range(1, 7)}
  atoms.update({"H%d" % i: ("H", True, 0) for i in range(1, 7)})
  bonds = [("C%d" % i, "C%d" % (i % 6 + 1), d, ".") for i in range(1, 7)]
  bonds += [("C%d" % i, "H%d" % i, "0.9500", ".") for i in range(1, 7)]
  return atoms, bonds


class BondRefTest(unittest.TestCase):

  def test_split_su(self):
    self.assertEqual(br.split_su("1.4030(15)"), (1.403, 0.0015))
    self.assertEqual(br.split_su("1.0030"), (1.003, None))
    v, su = br.split_su("2.21(2)")
    self.assertAlmostEqual(su, 0.02)
    with self.assertRaises(ValueError):
      br.split_su("?")

  def test_h_constrained(self):
    self.assertTrue(br.h_constrained("R", ""))
    self.assertTrue(br.h_constrained("GR", ""))
    self.assertTrue(br.h_constrained("", "calc"))
    self.assertFalse(br.h_constrained(".", "d"))

  def test_sucrose_all_typical_riding_h_skipped(self):
    with open(SUCROSE, encoding="utf8") as f:
      cd = FakeCif(simple_loops(f.read()))
    r = br.from_cif(cd)
    self.assertEqual(r["n_flagged"], 0)
    self.assertEqual(r["n"], 24)  # C-C and C-O
    self.assertEqual(r["skipped_h"], 22)  # every H rides (flags R / GR)
    self.assertTrue(all(b["cls"] in ("C(sp3)–C(sp3)", "C(sp3)–O") for b in r["bonds"]))
    self.assertEqual(r["bonds"], sorted(r["bonds"], key=lambda b: -abs(b["z"])))

  def test_aromatic_ring_and_outlier(self):
    atoms, bonds = benzene_ring()
    bonds[0] = ("C1", "C2", "1.300(3)", ".")
    r = br.analyse(atoms, bonds)
    self.assertEqual(r["n"], 6)
    self.assertTrue(all(b["cls"] == "C–C (aromatic)" for b in r["bonds"]))
    top = r["bonds"][0]
    self.assertEqual((top["a"], top["b"], top["flag"]), ("C1", "C2", True))
    self.assertAlmostEqual(top["dev"], -0.084)
    self.assertEqual(r["n_flagged"], 1)

  def test_disorder_does_not_add_neighbours(self):
    # N bonded to C1 and to the two disorder alternatives C2 (PART 1) / C2A (PART 2), plus C3
    atoms = {"N1": ("N", False, 0), "C1": ("C", False, 0), "C3": ("C", False, 0),
             "C2": ("C", False, 1), "C2A": ("C", False, 2)}
    for c in ("C1", "C2", "C2A", "C3"):
      for k in range(3):
        atoms["H%s%d" % (c, k)] = ("H", True, atoms[c][2])
    bonds = [("N1", c, "1.465(3)", ".") for c in ("C1", "C2", "C2A", "C3")]
    bonds += [(c, "H%s%d" % (c, k), "0.98", ".") for c in ("C1", "C2", "C2A", "C3") for k in range(3)]
    r = br.analyse(atoms, bonds)
    self.assertTrue(all(b["cls"] == "C(sp3)–N" for b in r["bonds"]), [b["cls"] for b in r["bonds"]])

  def test_free_h_against_neutron_or_xray(self):
    atoms = {"O1": ("O", False, 0), "H1": ("H", False, 0), "C1": ("C", False, 0)}
    bonds = [("O1", "H1", "0.97(2)", "."), ("O1", "C1", "1.430(2)", ".")]
    nuc = br.analyse(atoms, bonds, h_mode="nuclear")
    xr = br.analyse(atoms, bonds, h_mode="x-ray")
    oh = lambda r: next(b for b in r["bonds"] if "H1" in (b["a"], b["b"]))
    self.assertEqual(oh(nuc)["ref"], 0.98)
    self.assertEqual(oh(xr)["ref"], 0.84)
    self.assertIn(br.REFERENCES["h_nuclear"], nuc["references"])

  def test_metal_falls_back_to_covalent_radii(self):
    atoms = {"Pd1": ("Pd", False, 0), "P1": ("P", False, 0)}
    r = br.analyse(atoms, [("Pd1", "P1", "2.2088(8)", ".")])
    b = r["bonds"][0]
    self.assertEqual(b["src"], "radii")
    self.assertAlmostEqual(b["ref"], 1.39 + 1.07)
    self.assertFalse(b["flag"])
    self.assertEqual(r["n_radii"], 1)

  def test_no_bond_list(self):
    self.assertIsNone(br.from_cif(FakeCif({"_atom_site_label": ["C1"]})))

  def test_limit(self):
    atoms, bonds = benzene_ring("1.420(2)")  # +2.4 sigma
    self.assertEqual(br.analyse(atoms, bonds, limit=3)["n_flagged"], 0)
    self.assertEqual(br.analyse(atoms, bonds, limit=2)["n_flagged"], 6)


if __name__ == "__main__":
  unittest.main()
