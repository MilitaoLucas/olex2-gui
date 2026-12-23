"""Read one CIF and everything it embeds. No numbers are derived here."""

import io
import os
import re

import iotbx.cif
from cctbx import miller
from cctbx.array_family import flex

from .core import CheckError, LIMITS
from . import instructions as _ins


def _strip_su(v):
  return re.sub(r"\(.*\)", "", v)


class CifFile(object):
  """A CIF read once; CifData objects for its structures share it (a CCDC download can hold many)."""

  def __init__(self, path):
    if not path or not os.path.isfile(path):
      raise CheckError("No CIF at %s." % path)
    self.path = os.path.abspath(path)
    self.mtime = os.path.getmtime(self.path)
    with open(self.path, encoding="utf8", errors="replace") as f:
      self.text_all = f.read()
    try:
      self.reader = iotbx.cif.reader(input_string=self.text_all)
    except Exception as e:
      raise CheckError("Could not read %s: %s" % (self.path, e))
    self.model = self.reader.model()
    # data blocks that hold a structure (atom sites), in file order
    self.structure_blocks = [k for k in self.model.keys() if self.model[k].get("_atom_site_label") is not None]


class CifData(object):
  """One structure (data block) of a CIF and its embedded parts.

  fcf, instructions and raw are None when the CIF does not embed them; checks that need them skip.
  `cif` is a path or a CifFile.
  """

  def __init__(self, cif, block=None):
    cf = cif if isinstance(cif, CifFile) else CifFile(cif)
    self.file = cf
    self.path, self.mtime, self.text_all = cf.path, cf.mtime, cf.text_all
    self.folder = os.path.dirname(self.path)
    self._reader = cf.reader
    names = cf.structure_blocks
    if not names:
      raise CheckError("%s has no atom sites, so there is no structure to check." % self.path)
    # a CIF with several structures: the one asked for, else the first
    want = [k for k in names if block and k.lower() == str(block).lower()]
    if block and not want:
      raise CheckError("%s has no structure data_%s (it has %s)" % (os.path.basename(self.path), block, ", ".join(names)))
    self.name = want[0] if want else names[0]
    self.structure_blocks = names
    self.model = cf.model
    self.block = self.model[self.name]
    try:
      self.xs = self._reader.build_crystal_structures(data_block_name=self.name)
    except TypeError:
      self.xs = self._reader.build_crystal_structures()[self.name]
    self.unit_cell = self.xs.unit_cell()
    self.limits = dict(LIMITS)   # run_checks replaces them with the limits of the run
    self.fcf = self._read_fcf()
    self.instructions = self.text("_iucr_refine_instructions_details") or self.text("_shelx_res_file")
    self.ins = _ins.parse(self.instructions)
    self.raw = self._read_raw()
    self._fcf_done = self.fcf is not None
    self.no_fcf_reason = None

  def model_fcf(self):
    """The Fo/Fc list: the CIF's own, else one made from the model and the raw reflections (fcalc, source
    'model'); None with the reason in no_fcf_reason. Computed on first use (structure factors take time)."""
    if not self._fcf_done:
      self._fcf_done = True
      from .fcalc import fcf_from_model
      self.fcf, self.no_fcf_reason = fcf_from_model(self)
    return self.fcf

  # -- plain access ---------------------------------------------------------
  def text(self, key):
    v = self.block.get(key)
    if v is None:
      return None
    s = str(v).strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
      s = s[1:-1]
    return None if s in ("?", ".") else s

  def num(self, key):
    s = self.text(key)
    if s is None:
      return None
    try:
      return float(_strip_su(s))
    except ValueError:
      return None

  def loop(self, *keys):
    cols = [self.block.get(k) for k in keys]
    if any(c is None for c in cols):
      return None
    return list(zip(*[list(c) for c in cols]))

  @property
  def probe(self):
    p = (self.text("_diffrn_radiation_probe") or "x-ray").lower()
    return "electron" if p.startswith("electron") else ("neutron" if p.startswith("neutron") else "x-ray")

  # -- embedded parts --------------------------------------------------------
  def _read_fcf(self):
    t = self.text("_iucr_refine_fcf_details") or self.text("_shelx_fcf_file")
    if not t:
      return None
    m = iotbx.cif.reader(input_string=t).model()
    b = m[list(m.keys())[0]]
    need = ["_refln_index_h", "_refln_index_k", "_refln_index_l", "_refln_F_squared_calc",
            "_refln_F_squared_meas", "_refln_F_squared_sigma"]
    if any(b.get(k) is None for k in need):
      return None
    idx = flex.miller_index([(int(h), int(k), int(l)) for h, k, l in
                             zip(b["_refln_index_h"], b["_refln_index_k"], b["_refln_index_l"])])
    d = dict(
      indices=idx,
      fc2=flex.double([float(v) for v in b["_refln_F_squared_calc"]]),
      fo2=flex.double([float(v) for v in b["_refln_F_squared_meas"]]),
      sig=flex.double([float(v) for v in b["_refln_F_squared_sigma"]]),
      w_list=None, source="cif")
    if b.get("_refln_F_squared_weight") is not None:
      d["w_list"] = flex.double([float(v) for v in b["_refln_F_squared_weight"]])
    d["set"] = miller.set(self.xs.crystal_symmetry(), idx, anomalous_flag=True)
    return d

  def _read_raw(self):
    rows = self.loop("_diffrn_refln_index_h", "_diffrn_refln_index_k", "_diffrn_refln_index_l",
                     "_diffrn_refln_intensity_net", "_diffrn_refln_intensity_u")
    self.raw_source = "_diffrn_refln"
    if not rows:
      return self._read_shelx_hkl()
    idx = flex.miller_index([(int(r[0]), int(r[1]), int(r[2])) for r in rows])
    I = flex.double([float(r[3]) for r in rows])
    s = flex.double([float(r[4]) for r in rows])
    return miller.array(miller.set(self.xs.crystal_symmetry(), idx, anomalous_flag=False), I, s) \
      .set_observation_type_xray_intensity()

  def _read_shelx_hkl(self):
    """The unmerged reflections of a SHELXL CIF: the embedded .hkl (_shelx_hkl_file), HKLF 4 only.

    HKLF 5 (twin components) and an HKLF matrix that changes the indices are not read: the
    indices would not be those of this cell."""
    self.raw_source = None
    t = self.text("_shelx_hkl_file")
    if not t:
      return None
    m = re.search(r"^\s*HKLF\s+(.*)$", self.text("_shelx_res_file") or "", re.M | re.I)
    if m:
      parts = m.group(1).split("!")[0].split()
      if parts and parts[0] != "4":
        return None
      try:
        matrix = [float(x) for x in parts[2:11]]
      except ValueError:
        return None
      if matrix and matrix != [1, 0, 0, 0, 1, 0, 0, 0, 1]:
        return None
    hkl, I, s = [], [], []
    self.raw_skipped_lines = 0
    for line in t.splitlines():
      if not line.strip():
        continue
      f = line.split()
      if len(f) == 7 and re.match(r"[^\d.]$", f[6]) and all("." in x for x in f[3:6]):
        # SHELXL LIST 4 table (COD 7221143): h k l Fc^2 Fo^2 sigma status, drop Fc^2 and the status
        line = " ".join(f[:3] + f[4:6])
      try:  # SHELX format 3I4,2F8 (a batch number may follow); free format as a fallback
        h, k, l, i, si = int(line[0:4]), int(line[4:8]), int(line[8:12]), float(line[12:20]), float(line[20:28])
      except ValueError:
        f = line.split()
        try:
          h, k, l, i, si = int(f[0]), int(f[1]), int(f[2]), float(f[3]), float(f[4])
        except (ValueError, IndexError):
          # not a reflection: e.g. CSD downloads put CIF items into the .hkl text field
          self.raw_skipped_lines += 1
          continue
      if h == k == l == 0:
        break
      hkl.append((h, k, l)); I.append(i); s.append(si)
    if not hkl:
      return None
    self.raw_source = "_shelx_hkl_file"
    return miller.array(miller.set(self.xs.crystal_symmetry(), flex.miller_index(hkl), anomalous_flag=False),
                        flex.double(I), flex.double(s)).set_observation_type_xray_intensity()

  def twinned(self):
    """True for a twin refinement: TWIN or HKLF 5 in the embedded instructions, or refined twin fractions in the
    CIF (programs other than SHELXL)."""
    ins = self.instructions or ""
    return bool(re.search(r"^\s*TWIN\b", ins, re.M | re.I) or re.search(r"^\s*HKLF\s+5\b", ins, re.M | re.I)
                or self.text("_twin_individual_mass_fraction_refined"))

  def hklf5(self):
    """True for HKLF 5 data (a non-merohedral twin): merged equivalents, and with them R_int, are often not
    available. An inversion or merohedral twin (TWIN with HKLF 4) has an R_int like any structure."""
    return bool(re.search(r"^\s*HKLF\s+5\b", self.instructions or "", re.M | re.I))

  def instruction_structure(self):
    """The model in the embedded instructions, or None."""
    if not self.instructions:
      return None
    from cctbx import xray
    try:
      return xray.structure.from_shelx(file=io.StringIO(self.instructions), strictly_shelxl=False)
    except Exception:
      return None

  def nsa2_settings(self):
    """Attributes of the NoSpherA2 block in the embedded instructions (REM lines joined)."""
    if not self.instructions:
      return {}
    joined = "".join(line[4:].rstrip("\r\n") if line.startswith("REM ") else "\n"
                     for line in self.instructions.splitlines(True))
    m = re.search(r"<NoSpherA2\b(.*?)(?:<HklSrc|</olex2.extras>|$)", joined, re.S)
    if not m:
      return {}
    return {k: v.strip() for k, v in re.findall(r'\b([A-Za-z_][\w]*)="([^"]*)"', m.group(1))}

  def special_details(self):
    """KEY: VALUE pairs from _refine_special_details (NoSpherA2 writes them there)."""
    t = self.text("_refine_special_details") or ""
    return {k.strip().upper(): v.strip() for k, v in re.findall(r"([A-Z][A-Z ]+):\s*([^;]+)", t)}
