#import functools
import gui
import os
import copy
import shutil
import hashlib
import re
import time
import patient_wait  # PyToolLib: Olex2 stays reachable while it waits
import olx
import olex
import olexex
import olex_core
import sys
import subprocess
import signal
import time
from olexFunctions import OV
from variableFunctions import nsa2_get_param, nsa2_set_param
#import OlexVFS
#from PIL import ImageDraw, Image
from ImageTools import IT
#from PilTools import timage
from cctbx import adptbx
from cctbx.array_family import flex
from decors import run_with_bitmap
import numpy as np
import io
import locale

def ri_fit_args():
  # NoSpherA2 knows "auto_aux" (ORCA AutoAux with its own beta table), not "auto" plus a beta
  basis = nsa2_get_param('auxiliary_basis')
  if basis in (None, "", "auto"):
    basis = "auto_aux"
  args = ["-RI_FIT", basis]
  restraint = nsa2_get_param('RI_restraint')
  if restraint and restraint != "Off":
    args += ["-multipole_moments", restraint, str(nsa2_get_param('RI_restraint_lmax'))]
  return args

def open(file, mode="r", *args, **kwargs):
  """open() that does not depend on the machine's code page.

  Without an explicit encoding Python decodes with the ANSI code page, so an
  ORCA, pTB or NoSpherA2 output file containing a single non-ASCII byte either
  raises UnicodeDecodeError or is silently mangled on a machine with a
  non-western locale. Everything we parse is ASCII, so UTF-8 reads those files
  byte for byte, and errors="replace" keeps a stray byte from aborting a
  refinement. Binary modes are passed through untouched.
  """
  if "b" not in mode:
    kwargs.setdefault("encoding", "utf-8")
    kwargs.setdefault("errors", "replace")
  return io.open(file, mode, *args, **kwargs)

class stream_decoder(object):
  """Decodes a byte stream that is consumed one byte at a time.

  NoSpherA2 draws its progress bar without newlines, so its output has to be
  read byte-wise. Decoding every single byte on its own raises for any
  non-ASCII character, so incomplete UTF-8 sequences are buffered here until
  they are complete. Anything that is not valid UTF-8 at all - a path in the
  ANSI code page on a machine with a non-western locale, for example - falls
  back to that locale instead of aborting the run.
  """
  def __init__(self):
    self.buffer = b""

  def decode(self, byte):
    self.buffer += byte
    try:
      text = self.buffer.decode("utf-8")
    except UnicodeDecodeError as error:
      if "end of data" in error.reason and len(self.buffer) < 4:
        return ""  # start of a multi-byte character, wait for the rest
      text = self.buffer.decode(locale.getpreferredencoding(False), errors="replace")
    self.buffer = b""
    return text

ELEMENTS = {
  1: "H", 2: "He", 3: "Li", 4: "Be", 5: "B", 6: "C", 7: "N", 8: "O", 9: "F", 10: "Ne",
  11: "Na", 12: "Mg", 13: "Al", 14: "Si", 15: "P", 16: "S", 17: "Cl", 18: "Ar",
  19: "K", 20: "Ca", 21: "Sc", 22: "Ti", 23: "V", 24: "Cr", 25: "Mn", 26: "Fe",
  27: "Co", 28: "Ni", 29: "Cu", 30: "Zn", 31: "Ga", 32: "Ge", 33: "As", 34: "Se",
  35: "Br", 36: "Kr", 37: "Rb", 38: "Sr", 39: "Y", 40: "Zr", 41: "Nb", 42: "Mo",
  43: "Tc", 44: "Ru", 45: "Rh", 46: "Pd", 47: "Ag", 48: "Cd", 49: "In", 50: "Sn",
  51: "Sb", 52: "Te", 53: "I", 54: "Xe", 55: "Cs", 56: "Ba", 57: "La", 58: "Ce",
  59: "Pr", 60: "Nd", 61: "Pm", 62: "Sm", 63: "Eu", 64: "Gd", 65: "Tb", 66: "Dy",
  67: "Ho", 68: "Er", 69: "Tm", 70: "Yb", 71: "Lu", 72: "Hf", 73: "Ta", 74: "W",
  75: "Re", 76: "Os", 77: "Ir", 78: "Pt", 79: "Au", 80: "Hg", 81: "Tl", 82: "Pb",
  83: "Bi", 84: "Po", 85: "At", 86: "Rn", 87: "Fr", 88: "Ra", 89: "Ac", 90: "Th",
  91: "Pa", 92: "U", 93: "Np", 94: "Pu", 95: "Am", 96: "Cm", 97: "Bk", 98: "Cf",
  99: "Es", 100: "Fm", 101: "Md", 102: "No", 103: "Lr", 104: "Rf", 105: "Db",
  106: "Sg", 107: "Bh", 108: "Hs", 109: "Mt", 110: "Ds", 111: "Rg", 112: "Cn",
  113: "Nh", 114: "Fl", 115: "Mc", 116: "Lv", 117: "Ts", 118: "Og"
}

ELEMENTS_BY_SYMBOL = {symbol: z for z, symbol in ELEMENTS.items()}

_interrupt_requested = False
_interrupt_handlers_installed = False
_interrupt_ignore_until = 0.0
_nsa2_hash_mismatch_ignored = set()

def _signal_interrupt_handler(signum, frame):
  global _interrupt_requested
  _interrupt_requested = True

def _install_interrupt_handlers_once():
  global _interrupt_handlers_installed
  if _interrupt_handlers_installed:
    return
  for sig_name in ("SIGINT", "SIGTERM"):
    sig = getattr(signal, sig_name, None)
    if sig is None:
      continue
    try:
      signal.signal(sig, _signal_interrupt_handler)
    except Exception:
      pass
  _interrupt_handlers_installed = True

def reset_interrupt_request():
  global _interrupt_requested
  _interrupt_requested = False

def consume_interrupt_request(cooldown_s=0.6):
  global _interrupt_ignore_until
  reset_interrupt_request()
  _interrupt_ignore_until = time.time() + max(0.0, float(cooldown_s))
  if sys.platform[:3] == 'win':
    try:
      import ctypes
      ctypes.windll.user32.GetAsyncKeyState(0x13)
    except Exception:
      pass

def is_pause_break_pressed():
  _install_interrupt_handlers_once()
  if time.time() < _interrupt_ignore_until:
    return False
  if sys.platform[:3] != 'win':
    return _interrupt_requested
  try:
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x13) & 0x1)
  except Exception:
    return False

def terminate_process_tree(process):
  if process is None or process.poll() is not None:
    return
  try:
    if sys.platform[:3] == 'win':
      subprocess.run(
        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
      )
    else:
      try:
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
      except Exception:
        process.terminate()
  except Exception:
    try:
      process.kill()
    except Exception:
      pass

def _get_occ_fchk_candidates_from_toml(toml_path):
  base_dir = os.path.dirname(toml_path)
  base_name = os.path.splitext(os.path.basename(toml_path))[0]
  return [
    os.path.join(base_dir, base_name + ".owf.fchk"),
    os.path.join(base_dir, "experimental.owf.fchk"),
  ]

def _collect_occ_fchk_outputs(wfn_file, folder, name):
  if isinstance(wfn_file, list):
    found = []
    for toml_path in wfn_file:
      if not str(toml_path).lower().endswith(".toml"):
        continue
      candidates = _get_occ_fchk_candidates_from_toml(toml_path)
      for candidate in candidates:
        if os.path.exists(candidate):
          found.append(candidate)
          break
    return found

  wfn_job_dir = os.path.join(folder, "olex2", "Wfn_job")
  fallback_candidates = [
    os.path.join(wfn_job_dir, name + ".owf.fchk"),
    os.path.join(wfn_job_dir, "experimental.owf.fchk"),
  ]
  if str(wfn_file).lower().endswith(".toml"):
    fallback_candidates = _get_occ_fchk_candidates_from_toml(wfn_file) + fallback_candidates

  for candidate in fallback_candidates:
    if os.path.exists(candidate):
      return [candidate]
  return []

def _copy_occ_fchk_outputs_to_workspace(fchk_files, folder, name):
  for index, source in enumerate(fchk_files, start=1):
    source_dir = os.path.basename(os.path.dirname(source))
    if source_dir.startswith("Part_"):
      suffix = "_part_" + source_dir.split("Part_", 1)[1]
    elif len(fchk_files) > 1:
      suffix = "_part_%d" % index
    else:
      suffix = ""
    destination = os.path.join(folder, name + suffix + ".owf.fchk")
    shutil.copy(source, destination)

def scrub(cmd):
  log = gui.tools.LogListen()
  olex.m(cmd)
  return log.endListen()

def _hklf5_twin_laws(hkl_src):
  """The rotation the HKLF5 macro fits for every negative batch of the file, each as
  nine strings row-major; empty when the file has no batch numbers or no overlaps"""
  laws, rows = [], None
  try:
    lines = scrub("HKLF5 -e '%s'" % hkl_src)
  except Exception as e:
    print("There is a problem with the HKLF5 file: %s" % e)
    return laws
  for line in lines:
    if line.startswith("Twin rotation matrix for batch"):
      rows = []
      continue
    parts = line.split()
    if len(parts) == 3 and rows is not None:
      try:
        rows += [str(float(p)) for p in parts]
      except ValueError:
        continue
      if len(rows) == 9:
        laws.append(rows)
        rows = None
  return laws

def twin_law_args():
  """One -twin per law of the current model (row-major, h' = R h as on the TWIN card); NoSpherA2 adds R h
  to the table. HKLF 5 laws come off the hkl file, else from the TWIN card. Shared by the tsc and XCW routes"""
  args = []
  model = OV.GetRefinementModel(False)
  if model['hklf']['value'] >= 5:
    laws = _hklf5_twin_laws(OV.HKLSrc())
    if not laws:
      olx.Echo("No twin law could be read off the HKLF 5 file - the table covers the first domain only", m="warning")
    for law in laws:
      args += ["-twin"] + law
  elif 'twin' in model:
    from cctbx_olex_adapter import twin_laws_from_model
    for law in twin_laws_from_model(model['twin']):
      m = law.as_double()  # cctbx orientation is the transpose of the card
      args += ["-twin"] + [str(m[j * 3 + i]) for i in range(3) for j in range(3)]
  return args

def write_merged_hkl():
  folder = OV.FilePath()
  name = OV.ModelSrc()
  fn = os.path.join(folder, name + "_merged.hkl")
  print("Writing " + fn)
  from cctbx_olex_adapter import OlexCctbxAdapter
  cctbx_adaptor = OlexCctbxAdapter()
  with open(fn, "w") as out:
    f_sq_obs = cctbx_adaptor.reflections.f_sq_obs_merged
    f_sq_obs.export_as_shelx_hklf(out, normalise_if_format_overflow=True)
  print("Done!")
OV.registerFunction(write_merged_hkl, False, "NoSpherA2")

def _mask_completion_hkl_bounds():
  """When solvent-mask set completion is enabled, the mask's F_calc step (structure_factors()
  in cctbx_olex_adapter.py, via smtbx.masks.mask.complete_set = fo2.complete_set()) evaluates
  NoSpherA2's table at every index of the complete theoretical sphere out to fo2's resolution
  limit, not just the measured reflections. For a low-symmetry cell this complete sphere can
  need much larger individual h/k/l bounds than any actual dataset shows (e.g. large |k| in a
  very oblique triclinic cell), so the tsc/tscb table must be generated wide enough to cover
  it or the mask calculation fails with "index not found in table" (table_based.h assertion).

  Returns ((h_min, h_max), (k_min, k_max), (l_min, l_max)) or None if no mask/set-completion
  is in play (in which case the caller should just use the measured-file bounds as before).
  """
  if not (OV.GetParam('snum.refinement.use_solvent_mask') and OV.GetParam('snum.masks.use_set_completion')):
    return None
  try:
    from cctbx_olex_adapter import OlexCctbxAdapter
    cctbx_adaptor = OlexCctbxAdapter()
    fo2 = cctbx_adaptor.reflections.f_sq_obs_merged.average_bijvoet_mates()
    complete_set = fo2.complete_set()
    (h_min, k_min, l_min), (h_max, k_max, l_max) = complete_set.min_max_indices()
    return (h_min, h_max), (k_min, k_max), (l_min, l_max)
  except Exception as e:
    olx.Echo(f"Could not compute mask set-completion index bounds for the NoSpherA2 table: {e}", m="warning")
    return None

def _file_d_min():
  """d_min over every reflection of the current hkl file (HKLF-matrix transformed, no SHEL/OMIT
  or sigma filter, so unlike GetHklStat()['MinD'] it covers the whole file). Sent to NoSpherA2 as
  -dmin next to -hkl_min_max: with both, NoSpherA2 keeps from the resolution sphere only the
  symmetry images of the index box, the smallest table from which cctbx's tsc reader resolves
  every measured index (generate_hkl in Src/core/scattering_factors.cpp). The box alone expands
  its corners beyond the measured resolution, the sphere alone can reach far outside a partial
  dataset's box. Returns None when the file cannot be read, and the caller falls back to the box."""
  try:
    from cctbx_olex_adapter import OlexCctbxAdapter
    return OlexCctbxAdapter().reflections.f_sq_obs.d_min()
  except Exception as e:
    olx.Echo(f"Could not read the hkl file's d_min for the NoSpherA2 table: {e}", m="warning")
    return None

@run_with_bitmap('Partitioning')
def cuqct_tsc(wfn_file, cif, groups: list, hkl_file=None, save_k_pts=False, read_k_pts=False, parts=None, tshb=True):
  """parts: the PART number of each wavefunction in wfn_file (Hybrid mode reads
  the per-part settings by that number; without it they are taken as 1..n).
  tshb: False when the table is merged with another afterwards, which a .tshb cannot be (NoSpherA2 writes a
  .tshb instead of the table when asked).
  A modulated structure (spy.modulation with q) gets one NoSpherA2 call for both tables, split into <name>.tscm and
  the ordinary m = 0 table; if that call fails or does not hold every requested row (a NoSpherA2 without
  -hkl_scale), the ordinary call runs instead and there is no satellite table."""
  given = copy.deepcopy(groups)
  joint = {}
  try:
    res = _cuqct_tsc(wfn_file, cif, groups, hkl_file, save_k_pts, read_k_pts, parts, joint, tshb)
    if not joint or _split_joint(joint["req"]):
      return res
  except NameError:
    if OV.GetVar('NoSpherA2-Error') == "Wfn-Interrupted":
      raise
    # NoSpherA2 (to master 6395ccc2) stops on a -mtc -tshb part whose atoms the SALTED model all drops, a lone ion
    # in its own PART (COD 2018514); without -tshb the parts are streamed and that atom gets its spherical rows
    log = OV.ModelSrc() + ".partitionlog"
    if tshb and isinstance(wfn_file, list) and os.path.exists(log) and "0 asym atoms" in open(log).read():
      print("NoSpherA2 could not write a .tshb for these parts; the table instead")
      return _cuqct_tsc(wfn_file, cif, given, hkl_file, save_k_pts, read_k_pts, parts, None, False)
    if not joint:
      raise
  for f in ("experimental.tsc", "experimental.tscb", "experimental.tshb"):
    if os.path.exists(f):
      os.remove(f)
  print("modulation: the joint NoSpherA2 call did not work out (see %s.partitionlog_old); the ordinary m = 0 table "
        "instead, no satellite table" % OV.ModelSrc())
  return _cuqct_tsc(wfn_file, cif, given, hkl_file, save_k_pts, read_k_pts, parts, None, tshb)


def _joint_request(box, d_min, ed):
  try:
    import Modulation
    return Modulation.satellite_request(box, d_min, ed)
  except Exception as e:
    print("modulation: no satellite table (%s)" % e)
    return None


def _split_joint(req):
  """<name>.tscm takes the whole table, experimental.tsc(b) its main rows as the ordinary m = 0 table; False when
  the table does not hold exactly the requested rows."""
  import hklm_util
  out = "experimental.tscb" if os.path.exists("experimental.tscb") else "experimental.tsc"
  if not os.path.exists(out):
    return False
  rows, main = hklm_util.split_tsc_main(out, req[1], out + ".m0")
  if (rows, main) != (req[3], req[4]):
    print("modulation: the table holds %d rows, %d of them main, of %d and %d requested" % (rows, main, req[3], req[4]))
    os.remove(out + ".m0")
    return False
  os.replace(out, req[2])
  os.replace(out + ".m0", out)
  print("modulation: %s (%d rows) and the m = 0 table (%d rows) from one NoSpherA2 call"
        % (os.path.basename(req[2]), rows, main))
  return True


# Exit codes of a NoSpherA2 that could not run on this machine: Popen.returncode is the unsigned NTSTATUS on Windows
# and minus the signal on POSIX. 86 is NoSpherA2's own start-up check of the instruction set it was built for
# (NoSpherA2 app/isa_check.c); an illegal instruction without it is the same mismatch, or rarely a trap in the code.
_NOS_ISA = ("was built for newer CPU instructions (AVX/AVX2) than this computer has. Use the SSE4.2 build of the "
            "NoSpherA2 download for Olex2, or build NoSpherA2 on this machine")
_NOS_EXIT = {
  86: _NOS_ISA,
  0xC000001D: "stopped on an instruction this CPU does not have: it most likely " + _NOS_ISA,
  -4: "stopped on an instruction this CPU does not have: it most likely " + _NOS_ISA,
  0xC0000135: "could not start: a DLL it needs is missing (Visual C++ redistributable, OpenMP or CUDA runtime)",
  0xC0000139: "could not start: a DLL next to it or on PATH is the wrong version (entry point not found)",
  0xC0000142: "could not start: a DLL it needs failed to initialise",
  0xC000007B: "could not start: the exe or one of its DLLs is for another architecture (32/64 bit, x64/ARM64)",
  127: "could not start: a shared library is missing or too old (run it with -h in a terminal to see which)",
  0xC0000005: "crashed (access violation)",
  -11: "crashed (segmentation fault)",
  0xC00000FD: "crashed (stack overflow)",
  0xC0000409: "crashed (fast fail)",
  -6: "aborted (on macOS also a missing library: 'Library not loaded')",
  -7: "crashed (bus error)",
  -9: "was killed, usually for running out of memory",
}

def nos_failure(rc):
  """A sentence on why NoSpherA2 stopped with exit code rc; None for 0, a running process and a plain error exit,
  whose own message is in its log."""
  why = _NOS_EXIT.get(rc)
  if why is None:
    return None
  return ("NoSpherA2 %s (exit code %s). If that does not help, send this message and the NoSpherA2 log to "
          "florian@olexsys.org" % (why, hex(rc) if rc > 0xFFFF else rc))


def _cuqct_tsc(wfn_file, cif, groups, hkl_file, save_k_pts, read_k_pts, parts, joint, tshb=True):
  """The body of cuqct_tsc; joint receives the joint request when one is made (None: never make one)."""
  # several wavefunctions (disorder parts) make one joint .tshb, as they make one table
  tshb = tshb and nsa2_get_param('use_tshb')
  basis_name = nsa2_get_param('basis_name')
  folder = OV.FilePath()
  name = OV.ModelSrc()
  final_log_name = name + ".partitionlog"
  if not isinstance(wfn_file, list):
    gui.get_default_notification(
        txt="Calculating .tsc file from Wavefunction <b>%s</b>..."%os.path.basename(wfn_file),
        txt_col='black_text')
    if OV.HasGUI():
      OV.UpdateHtml()
      olx.Refresh()
  # a .tshb wins over the table it comes with, so one left by an earlier run that died must not be taken for this
  # run's: a NoSpherA2 without -tshb (it ignores the option) or a partition that writes none falls back to the table
  if os.path.exists("experimental.tshb"):
    os.remove("experimental.tshb")
  ncpus = nsa2_get_param('ncpus')
  if os.path.isfile(os.path.join(folder, final_log_name)):
    shutil.move(os.path.join(folder, final_log_name), os.path.join(folder, final_log_name + "_old"))
  args = []
  NoSpherA2 = OV.GetVar("NoSpherA2")
  args.append(NoSpherA2)
  args.append("-tsc_labels")
  if software() == "SALTED":
    salted_model_dir = str(nsa2_get_param('selected_salted_model') or '').strip()
    if not salted_model_dir:
      # launch() normally catches this before reaching the calculator.  Keep
      # this guard for direct calls to cuqct_tsc(), too, so no invalid command
      # line containing an empty SALTED model path is launched.
      message = ("No SALTED model is selected. Select a SALTED model in the "
                 "SALTED settings before calculating the TSC file.")
      print("Error: " + message)
      if OV.HasGUI():
        olx.Alert("SALTED model required", message, "O", False)
      OV.SetVar('NoSpherA2-Error', "No SALTED model selected")
      return False
    from salted_models import model_dir
    args.append("-SALTED")
    args.append(model_dir(salted_model_dir) or salted_model_dir)
    if tshb:
      args.append("-tshb")
  if hkl_file is not None:
    if not os.path.exists(hkl_file):
      from cctbx_olex_adapter import OlexCctbxAdapter
      cctbx_adaptor = OlexCctbxAdapter()
      f_sq_obs = cctbx_adaptor.reflections.f_sq_obs_merged
      with open(hkl_file, "w") as out:
        f_sq_obs = f_sq_obs.complete_array(d_min_tolerance=0.01, d_min=f_sq_obs.d_min() * 0.95, d_max=f_sq_obs.d_max_min()[0], new_data_value=-1, new_sigmas_value=-1)
        f_sq_obs.export_as_shelx_hklf(out, normalise_if_format_overflow=True)
  if (int(ncpus) >= 1):
    args.append('-cpus')
    args.append(ncpus)
  if nsa2_get_param('NoSpherA2_debug'):
    args.append('-v')
  is_ED = bool(nsa2_get_param('NoSpherA2_ED'))
  if not is_ED:
    is_ED = float(olx.xf.exptl.Radiation()) < 0.1
  if is_ED:
    args.append('-ED')
  if (nsa2_get_param('becke_accuracy') != "Normal"):
    args.append('-acc')
    if (nsa2_get_param('becke_accuracy') == "Low"):
      args.append('1')
    elif (nsa2_get_param('becke_accuracy') == "High"):
      args.append('3')
    elif (nsa2_get_param('becke_accuracy') == "Max"):
      args.append('4')
  if(save_k_pts):
    args.append('-skpts')
  if(read_k_pts):
    args.append('-rkpts')
  soft = software()
  if "xTB" in soft or "pTB" in soft:
    args.append("-ECP")
    mode = nsa2_get_param('NoSpherA2_ECP')
    if "xTB" in soft:
      args.append(str(2))
    elif "pTB" in soft:
      args.append(str(3))
  elif "ECP" in basis_name:
    args.append("-ECP")
    mode = nsa2_get_param('NoSpherA2_ECP')
    args.append(str(mode))
  if nsa2_get_param('NoSpherA2_Partition') == "RI-Fit":
    if is_orca_new() or soft == "OCC" or ".gbw" in soft:
      args += ri_fit_args()
      mem = float(nsa2_get_param('mem')) * 1000 #Mem in MB
      args.append("-mem")
      args.append(str(mem))
      if tshb:
        args.append("-tshb")
    else:
      olx.Echo("RI-FIT currently only works with OCC, ORCA 5.0 and newer or a .gbw file! Please change the wavefunction source!", m="warning")
      print("Performing refinement without RI fit!")
  elif nsa2_get_param('NoSpherA2_Partition') == "TFVC":
    args.append("-TFVC")
  elif nsa2_get_param('NoSpherA2_Partition') == "Becke":
    args.append("-Becke")
  elif nsa2_get_param('NoSpherA2_Partition') == "MBIS":
    args.append("-MBIS")
  elif nsa2_get_param('NoSpherA2_Partition') == "EMBIS":
    args.append("-EMBIS")

  args += twin_law_args()
  original_hklsrc = OV.GetParam('snum.masks.original_hklsrc')
  if original_hklsrc and OV.HKLSrc() != original_hklsrc:
    # A solvent mask is active: OV.HKLSrc() currently points at the temporary
    # "<name>-mask.hkl" file used to feed mask-corrected intensities into refinement
    # (see make-masked-hkl.py), which is built from the SHEL/OMIT-restricted "current
    # range" reflections (get_fo_sq_fc(filtered=True)) and can therefore cover a
    # narrower h,k,l range than the true original measured hkl file. NoSpherA2's
    # tsc/tscb must still cover the full original range, so read the file stats from
    # the original hkl file instead, restoring the active source immediately after.
    current_hklsrc = OV.HKLSrc()
    OV.HKLSrc(original_hklsrc)
    try:
      d2 = olex_core.GetHklStat()
      file_d_min = _file_d_min()
    finally:
      OV.HKLSrc(current_hklsrc)
  else:
    d2 = olex_core.GetHklStat()
    file_d_min = _file_d_min()
  hkl_min = list(d2['FileMinIndices'])
  hkl_max = list(d2['FileMaxIndices'])
  mask_bounds = _mask_completion_hkl_bounds()
  if mask_bounds is not None:
    for i in range(3):
      hkl_min[i] = min(hkl_min[i], mask_bounds[i][0])
      hkl_max[i] = max(hkl_max[i], mask_bounds[i][1])
  args.append("-hkl_min_max")
  args.append(str(hkl_min[0]))
  args.append(str(hkl_max[0]))
  args.append(str(hkl_min[1]))
  args.append(str(hkl_max[1]))
  args.append(str(hkl_min[2]))
  args.append(str(hkl_max[2]))
  # -dmin next to the box (see _file_d_min). NoSpherA2 keeps a 1e-3 margin inside dmin itself,
  # so the file's own d_min is sent unscaled. For ED the dynamical calculation needs every beam
  # to min(top_up_d, measured d_min)/2 (smtbx/ED/n_beam.h); NoSpherA2 generates that sphere
  # from -dmin and ignores the box under -ED.
  d_min = file_d_min
  if OV.IsEDRefinement():
    try:
      top_up_d = float(OV.GetACI().EDI.get_stored_param("refinement.top_up_d"))
      d_min = top_up_d if d_min is None else min(d_min, top_up_d)
    except:
      olx.Echo("Failed to read top_up_d for the TSC resolution", m="error")
  if d_min is not None:
    args.append("-dmin")
    args.append(str(d_min))
  # a .tshb (and its table) is keyed by scatterer id: CIF residue labels (N_A:1) match no model label (A:N_1)
  if "-tshb" in args:
    args.remove("-tsc_labels")
  # twinned data keep the ordinary call: smtbx.modulation does not refine them
  req = None
  if joint is not None and "-twin" not in args and d_min is not None:
    req = _joint_request((hkl_min, hkl_max), d_min, is_ED)
  if req:
    joint["req"] = req
    # rows (h k l) / scale: the satellites S = h + m q and the m = 0 box, read as they are; columns by scatterer id
    if "-tsc_labels" in args:
      args.remove("-tsc_labels")
    if "-tshb" in args:  # the split needs the table itself
      args.remove("-tshb")
    i = args.index("-hkl_min_max")
    del args[i:i + 7]
    i = args.index("-dmin")
    del args[i:i + 2]
    args += ["-hkl", req[0], "-hkl_scale", str(req[1])]
  if isinstance(wfn_file, list):
    if isinstance(cif, list):
      args.append("-cmtc")
      if len(wfn_file) != len(groups) or len(wfn_file) != len(groups):
        olx.Echo("Inconsistent size of parameters!", m="error")
        return
      for i in range(len(wfn_file)):
        args.append(wfn_file[i])
        args.append(cif[i])
        for j in range(len(groups[i])):
          groups[i][j] = str(groups[i][j])
        args.append(','.join(groups[i]))
    else:
      args.append("-cif")
      args.append(cif)
      args.append("-mtc")
      if len(wfn_file) != len(groups):
        olx.Echo("Inconsistent size of parameters!", m="error")
        return
      for i in range(len(wfn_file)):
        args.append(wfn_file[i])
        for j in range(len(groups[i])):
          groups[i][j] = str(groups[i][j])
        args.append(','.join(groups[i]))
    if soft == "Hybrid":
      # one entry per wavefunction handed over, read from that wavefunction's
      # own PART: a discambMATTS part has no wavefunction and is not in the
      # list, so position and PART number differ as soon as one precedes a
      # wavefunction part (pTB in PART 2 behind discamb in PART 1 used to be
      # given PART 1's ECP flag, 0, and lost its core electrons)
      if parts is None:
        parts = list(range(1, len(groups) + 1))
      parts = [int(p) for p in parts][:len(groups)]
      args.append("-mtc_mult")
      for i in parts:
        m =  nsa2_get_param('Hybrid.multiplicity_Part%d' % i)
        if m is None or m == 'None':
          m = 1
        args.append(str(m))
      args.append("-mtc_charge")
      for i in parts:
        c = int(nsa2_get_param('Hybrid.charge_Part%d' % i))
        if c < 0:
          args.append("n"+str(c))
        else:
          args.append(str(c))
      args.append("-mtc_ECP")
      for i in parts:
        ECP_m_C = 0
        sftw = nsa2_get_param('Hybrid.software_Part%d' % i).lstrip()
        if sftw == "xTB":
          ECP_m_C = 2
        elif sftw == "pTB":
          ECP_m_C = 3
        args.append(str(ECP_m_C))
    else:
      args.append("-mtc_mult")
      for i in range(len(groups)):
        m =  nsa2_get_param('multiplicity')
        if m is None or m == 'None':
          m = 1
        args.append(str(m))
      args.append("-mtc_charge")
      for i in range(len(groups)):
        c = int(nsa2_get_param('charge'))
        if c < 0:
          args.append("n"+str(c))
        else:
          args.append(str(c))
      args.append("-mtc_ECP")
      for i in range(len(groups)):
        if soft == "xTB":
          args.append("2")
        elif soft == "pTB":
          args.append("3")
        elif "ECP" in basis_name:
          args.append("1")
        else:
          args.append("0")

    if any(".xyz" in f for f in wfn_file):
      Cations = nsa2_get_param('Thakkar_Cations')
      if Cations != "" and Cations is not None:
        args.append("-Cations")
        args.append(Cations)
      Anions = nsa2_get_param('Thakkar_Anions')
      if Anions != "" and Anions is not None:
        args.append("-Anions")
        args.append(Anions)
  else:
    if soft == "OCC":
      args.append("-occ")
      args.append(wfn_file)
    else:
      args.append("-wfn")
      args.append(wfn_file)
    args.append("-cif")
    args.append(cif)
    args.append("-mult")
    m = nsa2_get_param('multiplicity')
    if m == 0:
      m = 1
    if m is None:
      m = 1
    args.append(str(m))
    args.append("-charge")
    c = nsa2_get_param('charge')
    args.append(str(c))
    # Only emit -group together with a valid value.  Olex2 can represent the
    # default, non-disordered part as an empty entry; passing that resulted in
    # a bare -group command-line flag and an empty argv value for NoSpherA2.
    valid_groups = []
    for group in groups or []:
      if group is None or str(group).strip() == "":
        continue
      try:
        group = int(group)
      except (TypeError, ValueError):
        continue
      if group != -1000:
        valid_groups.append(group)
    # Group 0 is implicit in SHELX/Olex and must accompany any explicit PART.
    if 0 not in valid_groups:
      valid_groups.insert(0, 0)
    args.append('-group')
    for group in valid_groups:
      if group < 0:
        args.append("+" + str(abs(group)))
      else:
        args.append(str(group))
    if ".xyz" in wfn_file:
      Cations = nsa2_get_param('Thakkar_Cations')
      if Cations != "" and Cations is not None:
        args.append("-Cations")
        args.append(Cations)
      Anions = nsa2_get_param('Thakkar_Anions')
      if Anions != "" and Anions is not None:
        args.append("-Anions")
        args.append(Anions)

  env = dict(os.environ)
  if soft == "OCC":
    env["OCC_DATA_PATH"] = occ_data_path(NoSpherA2)
  print("NoSpherA2 command line: " + " ".join(args))

  out_fn = "NoSpherA2.log"
  # one left by an earlier run would be streamed and judged as this run's
  if os.path.exists(out_fn):
    os.remove(out_fn)
  p = None
  if sys.platform[:3] == 'win':
    startinfo = subprocess.STARTUPINFO()
    startinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startinfo.wShowWindow = 0
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen(args, startupinfo=startinfo, creationflags=creationflags, env=env)
  else:
    p = subprocess.Popen(args, env=env)

  occ_log_fn = "NoSpherA2_OCC.log"
  wfn_log_fn = name + ".wfnlog"

  # 2 s was too short on a loaded machine: NoSpherA2 had not written its log
  # yet and was left running while the refinement failed (as in cubes_maps)
  start_time = time.monotonic()
  while not os.path.exists(out_fn):
    if OV.GetVar("stop_current_process") or is_pause_break_pressed():
      print("Partitioning aborted by INTERRUPT before log creation!")
      terminate_process_tree(p)
      OV.SetVar("stop_current_process", False)
      consume_interrupt_request()
      OV.SetVar('NoSpherA2-Error', "Wfn-Interrupted")
      raise NameError('NoSpherA2/partitioning aborted by user.')
    if p.poll() is None:
      patient_wait.sleep(0.2)
      if time.monotonic() - start_time >= 120:
        terminate_process_tree(p)
        olx.Echo("Failed to locate the output file", m="error")
        OV.SetVar('NoSpherA2-Error',"NoSpherA2-Output not found!")
        raise NameError('NoSpherA2-Output not found!')
    else:
      why = nos_failure(p.returncode) or "NoSpherA2 ended unexpectedly (exit code %s)!" % p.returncode
      print("process ended before the output file was found: " + why)
      olx.Echo(why, m="error")
      OV.SetVar('NoSpherA2-Error', why)
      raise NameError(why)
  with open(out_fn, "r") as stdout:
    occ_stdout = None
    if os.path.exists(occ_log_fn):
      occ_stdout = open(occ_log_fn, "r")
    try:
      aborted_by_user = False
      while p.poll() is None:
        x = stdout.read()
        if x:
          print(x, end='')
        if occ_stdout:
          y = occ_stdout.read()
          if y:
            print(y, end='')
        if OV.GetVar("stop_current_process") or is_pause_break_pressed():
          print("Calculation aborted by INTERRUPT!")
          terminate_process_tree(p)
          OV.SetVar("stop_current_process", False)
          consume_interrupt_request()
          aborted_by_user = True
          break
        else:
          patient_wait.sleep(0.1)
      # The last lines before an exit, often the error message itself, land
      # after the final poll
      x = stdout.read()
      if x:
        print(x, end='')
    finally:
      if occ_stdout:
        occ_stdout.close()
  if aborted_by_user:
    OV.SetVar('NoSpherA2-Error', "Wfn-Interrupted")
    raise NameError('NoSpherA2/partitioning aborted by user.')

  sucess = False
  shutil.move(out_fn, final_log_name)
  if os.path.exists(occ_log_fn):
    shutil.move(occ_log_fn, wfn_log_fn)
  # a crash after "Writing tsc file..." would otherwise pass as success with a cut table
  why = nos_failure(p.returncode)
  if why:
    olx.Echo(why, m="error")
    OV.SetVar('NoSpherA2-Error', why)
    raise NameError(why)
  with open(final_log_name, "r") as f:
    lines = f.readlines()
    if "Writing tsc file...  ... done!\n" in lines or "Writing tsc file...\n" in lines:
      sucess = True

  if sucess:
    if soft == "OCC":
      occ_fchk_files = _collect_occ_fchk_outputs(wfn_file, folder, name)
      if not occ_fchk_files:
        OV.SetVar('NoSpherA2-Error', "NoFchk")
        raise NameError('OCC run did not generate an fchk file during cuQCT call!')
      # occ writes the fchk and the table from the last iteration even when the SCF failed
      if os.path.exists(wfn_log_fn) and 'SCF did not converge' in open(wfn_log_fn).read():
        OV.SetVar('NoSpherA2-Error', "SCF")
        raise NameError('OCC reports an unconverged SCF - see %s' % wfn_log_fn)
      _copy_occ_fchk_outputs_to_workspace(occ_fchk_files, folder, name)

      tsc_candidates = [
        os.path.join(folder, name + ".tsc"),
        os.path.join(folder, name + ".tscb"),
        os.path.join(folder, "experimental.tsc"),
        os.path.join(folder, "experimental.tscb"),
        os.path.join(folder, "experimental.tshb"),
      ]
      has_tsc = any(os.path.exists(f) for f in tsc_candidates)
      if not has_tsc:
        OV.SetVar('NoSpherA2-Error', "NoTsc")
        raise NameError('OCC run did not generate a .tsc/.tscb file during cuQCT call!')
    print("\n.tsc calculation ended!")
  else:
    print ("\nERROR during tsc calculation!")
    raise NameError('NoSpherA2-Output not complete!\nPlease check the NoSpherA2.log/<name>.partitionlog file for details!')

def get_nmo():
  line = ""
  if not os.path.isfile(os.path.join(OV.FilePath(),OV.ModelSrc()+".wfn")):
    part_log_path =  os.path.join(OV.FilePath(),OV.ModelSrc()+".partitionlog")
    if os.path.exists(part_log_path):
      with open(part_log_path) as partlog:
        while "Number of MOs:" not in line:
          line = partlog.readline()
      values = line.split(":")
      return int(values[2])
    else:
      return -1
  else:
    with open(os.path.join(OV.FilePath(),OV.ModelSrc()+".wfn")) as wfn:
      while "MOL ORBITAL" not in line:
        line = wfn.readline()
    values = line.split()
    return int(values[1])

def get_ncen():
  if not os.path.isfile(os.path.join(OV.FilePath(),OV.ModelSrc()+".wfn")):
    return -1
  wfn = open(os.path.join(OV.FilePath(),OV.ModelSrc()+".wfn"))
  line = ""
  while "MOL ORBITAL" not in line:
    line = wfn.readline()
  values = line.split()
  return values[6]

OV.registerFunction(get_nmo, False, 'NoSpherA2')
OV.registerFunction(get_ncen, False, 'NoSpherA2')

@run_with_bitmap("Combining .tsc")
def combine_tscs(match_phrase="_part_", no_check=False):
  gui.get_default_notification(txt="Combining .tsc files", txt_col='black_text')
  args = []
  NSP2_exe = OV.GetVar("NoSpherA2")
  args.append(NSP2_exe)
  if (no_check):
    args.append("-merge_nocheck")
  else:
    args.append("-merge")

  print("Combinging the .tsc files of disorder parts... Please wait...")
  sfc_name = OV.ModelSrc()

  tsc_dst = os.path.join(OV.FilePath(), sfc_name + "_total.tsc")
  if os.path.exists(tsc_dst):
    backup = os.path.join(OV.FilePath(), "tsc_backup")
    if not os.path.exists(backup):
      os.mkdir(backup)
    i = 1
    while (os.path.exists(os.path.join(backup,sfc_name + ".tsc") + "_%d"%i)):
      i = i + 1
    try:
      shutil.move(tsc_dst,os.path.join(backup,sfc_name + ".tsc") + "_%d"%i)
    except:
      pass

  own = []
  if match_phrase != "":
    from os import walk
    _, _, filenames = next(walk(OV.FilePath()))
    for f in filenames:
      if match_phrase in f and (".tsc" in f or ".tscb" in f) :
        args.append(os.path.join(OV.FilePath(), f))
        if "_part_999." in f:
          own.append(args[-1])
    # an atom two tables share (PART 0) is NoSpherA2's own (_part_999), not discamb's: older
    # versions of -merge take it from the last file, newer ones from the first
    args[2:2] = own
  else:
    olx.Echo("Please make sure there is a match phrase to look for tscs!", m="error")
    return False
  startinfo = None

  if sys.platform[:3] == 'win':
    startinfo = subprocess.STARTUPINFO()
    startinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startinfo.wShowWindow = subprocess.SW_HIDE
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

  decoder = stream_decoder()
  if startinfo is None:
    with subprocess.Popen(args, stdout=subprocess.PIPE) as p:
      for c in iter(lambda: p.stdout.read(1), b''):
        string = decoder.decode(c)
        sys.stdout.write(string)
        sys.stdout.flush()
  else:
    with subprocess.Popen(args, stdout=subprocess.PIPE, startupinfo=startinfo, creationflags=creationflags) as p:
      for c in iter(lambda: p.stdout.read(1), b''):
        string = decoder.decode(c)
        sys.stdout.write(string)
        sys.stdout.flush()
  why = nos_failure(p.returncode)
  if why:
    olx.Echo(why, m="error")
    return False

  if os.path.exists("combined.tsc"):
    tsc_dst = sfc_name + "_total.tsc"
    shutil.move("combined.tsc", tsc_dst)
  elif os.path.exists("combined.tscb"):
    tsc_dst = sfc_name + "_total.tscb"
    shutil.move("combined.tscb", tsc_dst)
  elif os.path.exists("experimental.tscb"):
    tsc_dst = sfc_name + "_total.tscb"
    shutil.move("experimental.tscb", tsc_dst)

  try:
    nsa2_adopt_tsc_file(tsc_dst, "NoSpherA2 -merge", settings=nsa2_settings_header("NoSpherA2 -merge"))
    OV.SetControlValue('SNUM_REFINEMENT_NSFF_TSC_FILE', os.path.basename(tsc_dst))
  except:
    pass
  if OV.HasGUI():
    OV.UpdateHtml()
  return True

OV.registerFunction(combine_tscs, False, 'NoSpherA2')

def _write_part_xyz(fn, group):
  # showp is a GUI macro; olex2c has none, and File then wrote every PART into every part's xyz
  if OV.HasGUI():
    olex.m("showp " + " ".join(group))
    olx.File(fn, p=8)
    olex.m("showp")
    return
  # a grown model (a dimer on an inversion centre): the displayed atoms, each kept when the asymmetric-unit atom it is
  # an image of belongs to the group - as the GUI's showp does
  if olx.xf.latt.IsGrown() == 'true':
    from Wfn_Job import _xyz_site_labels
    olx.Kill("$Q")
    olx.File(fn, p=10)
    part_of = {}
    for i in range(int(olx.xf.au.GetAtomCount())):
      part_of[olx.xf.au.GetAtomlabel(i)] = str(olx.xf.au.GetAtomPart(i))
    lines = open(fn).read().splitlines()
    atoms = lines[2:2 + int(lines[0])]
    keep = [a for a, l in zip(atoms, _xyz_site_labels(fn)) if l is not None and part_of.get(l) in group]
    with open(fn, "w") as f:
      f.write("%d\nExported from Olex2\n%s\n" % (len(keep), "\n".join(keep)))
    return
  rows = []
  for i in range(int(olx.xf.au.GetAtomCount())):
    if olx.xf.au.IsAtomDeleted(i).lower() == "true" or olx.xf.au.GetAtomType(i) == "Q":
      continue
    if str(olx.xf.au.GetAtomPart(i)) not in group:
      continue
    x, y, z = [float(v) for v in olx.xf.au.Orthogonalise(olx.xf.au.GetAtomCrd(i)).replace(",", " ").split()]
    rows.append("%s %10.4f%10.4f%10.4f" % (olx.xf.au.GetAtomType(i), x, y, z))
  with open(fn, "w") as f:
    f.write("%d\nExported from Olex2\n%s\n" % (len(rows), "\n".join(rows)))

def deal_with_parts():
  parts = OV.ListParts()
  if not parts:
    return
  grouped_parts = read_disorder_groups()
  if grouped_parts is None:
    # read_disorder_groups has already explained the invalid configuration.
    # Do not let an incomplete user grouping silently omit atoms from all
    # generated wavefunction calculations.
    return None, None
  if grouped_parts == []:
    groups = []
    for part in parts:
      if part == 0:
        continue
      groups.append(["0",str(part)])
      _write_part_xyz("%s_part_%s.xyz" %(OV.ModelSrc(), part), groups[-1])
    return list(parts), groups
  else:
    result = []
    groups = []
    longest = 0
    for i in range(len(grouped_parts)):
      if len(grouped_parts[i]) > longest:
        longest = i

    for i in range(len(grouped_parts[longest])):
      groups.append(["0"])
      result.append(i+1)
      for j in range(len(grouped_parts)):
        if i >= len(grouped_parts[j]):
          groups[i].append(str(grouped_parts[j][0]))
        else:
          groups[i].append(str(grouped_parts[j][i]))
      _write_part_xyz("%s_part_%s.xyz" %(OV.ModelSrc(), i+1), groups[i])
    # I will return only a simple sequence which maps onto the calculations to be done
    return result, groups
OV.registerFunction(deal_with_parts, False, 'NoSpherA2')

def check_for_matching_wfn():
  p = OV.FilePath()
  name = OV.ModelSrc()
  wfn = os.path.join(p, name + '.wfn')
  wfx = os.path.join(p, name + '.wfx')
  gbw = os.path.join(p, name + '.gbw')
  ffn = os.path.join(p, name + '.ffn')
  xtb = os.path.join(p, name + '.xtb')
  if os.path.exists(wfn):
    return True
  elif os.path.exists(wfx):
    return True
  elif os.path.exists(gbw):
    return True
  elif os.path.exists(ffn):
    return True
  elif os.path.exists(xtb):
    return True
  else:
    return False
OV.registerFunction(check_for_matching_wfn, False, 'NoSpherA2')

def read_disorder_groups():
  inp = nsa2_get_param('Disorder_Groups')
  if inp is None or inp == "":
    return []
  groups = inp.split(';')
  result = []
  for i in range(len(groups)):
    result.append([])
    for part in groups[i].split(','):
      if '-' in part:
        if len(part) > 2:
          a, b = part.split('-')
          result[i].extend(list(range(int(a),int(b)+1)))
        else:
          result[i].append(int(part))
      else:
        result[i].append(int(part))

  # A custom grouping replaces the default PART handling completely.  Thus an
  # omitted PART would otherwise vanish from every generated model and produce
  # a chemically meaningless, but apparently successful, refinement.
  model_parts = OV.ListParts()
  if model_parts:
    model_parts = set(model_parts)
    assigned_parts = set(part for group in result for part in group)
    missing_parts = sorted(model_parts - assigned_parts)
    if missing_parts:
      missing_text = ', '.join(str(part) for part in missing_parts)
      message = (
        "WARNING: Disorder_Groups does not assign model PART(s) %s. "
        "NoSpherA2 has stopped before generating incomplete disorder models. "
        "Assign every PART listed in the model exactly once in Disorder_Groups "
        "(or clear Disorder_Groups to use the default handling)." % missing_text)
      print(message)
      try:
        olx.Alert(message)
      except Exception:
        pass
      return None
  return result
OV.registerFunction(read_disorder_groups, False, 'NoSpherA2')

def dev_features():
  # the experimental sources and blocks: debug mode, or spy.NoSpherA2.set_guru_mode()
  return OV.IsDebugging() or OV.GetParam('user.NoSpherA2.guru_mode') == True

def is_disordered():
  parts = OV.ListParts()
  if not parts:
    return False
  else:
    return True
OV.registerFunction(is_disordered, False, 'NoSpherA2')

def software():
  t = nsa2_get_param('source')
  t = t.lstrip().rstrip()
  return t


def reset_unused_generator_flags(selected_source=None):
  """Clear stale generator-specific flags after switching density source.

  This keeps source-specific tuning parameters from leaking into unrelated
  generators and confusing the run output.
  """
  source = selected_source if selected_source is not None else software()
  source = str(source or '').strip().lower()

  is_tonto = 'tonto' in source
  is_pyscf = 'pyscf' in source
  is_orca = 'orca' in source or 'fraghar' in source  # fragHAR runs ORCA
  is_gaussian = 'gaussian' in source

  # Tonto-only DIIS threshold.
  if is_tonto:
    if str(nsa2_get_param('DIIS', '') or '').strip() == '':
      nsa2_set_param('DIIS', '0.01')
    if str(nsa2_get_param('cluster_radius', '') or '').strip() == '':
      nsa2_set_param('cluster_radius', '0')
  else:
    nsa2_set_param('DIIS', '')
    nsa2_set_param('cluster_radius', '')

  # pySCF-only damping parameter.
  if is_pyscf:
    if str(nsa2_get_param('pySCF_Damping', '') or '').strip() == '':
      nsa2_set_param('pySCF_Damping', '0.6')
  else:
    nsa2_set_param('pySCF_Damping', '')
  
  if is_orca:
    if str(nsa2_get_param('ORCA_SCF_Conv', '') or '').strip() == '':
      nsa2_set_param('ORCA_SCF_Conv', 'SloppySCF')
    if str(nsa2_get_param('ORCA_SCF_Strategy', '') or '').strip() == '':
      nsa2_set_param('ORCA_SCF_Strategy', 'EasyConv')
    if str(nsa2_get_param('ORCA_Solvation', '') or '').strip() == '':
      nsa2_set_param('ORCA_Solvation', 'Water')
    if str(nsa2_get_param('ORCA_CRYSTAL_QMMM', '') or '').strip() == '':
      nsa2_set_param('ORCA_CRYSTAL_QMMM', 'False')
    if str(nsa2_get_param('ORCA_use_broken_sym', '') or '').strip() == '':
      nsa2_set_param('ORCA_use_broken_sym', 'False')
  else:
    nsa2_set_param('ORCA_SCF_Conv', '')
    nsa2_set_param('ORCA_SCF_Strategy', '')
    nsa2_set_param('ORCA_Solvation', '')
    nsa2_set_param('ORCA_CRYSTAL_QMMM', '')
    nsa2_set_param('ORCA_use_broken_sym', '')


OV.registerFunction(reset_unused_generator_flags, False, 'NoSpherA2')

def org_min():
  nsa2_set_param('basis_name',"3-21G")
  if "Tonto" in software():
    nsa2_set_param('method', "B3LYP")
  elif "ORCA" in software():
    if is_orca_new():
      nsa2_set_param('method', "r2SCAN")
    else:
      nsa2_set_param('method', "PBE")
  else:
    nsa2_set_param('method', "PBE")
  nsa2_set_param('becke_accuracy',"Low")
  nsa2_set_param('ORCA_SCF_Conv',"SloppySCF")
  nsa2_set_param('ORCA_SCF_Strategy',"EasyConv")
  nsa2_set_param('cluster_radius',0)
  nsa2_set_param('DIIS',"0.01")
  nsa2_set_param('pySCF_Damping',"0.6")
  nsa2_set_param('ORCA_Solvation',"Water")
  nsa2_set_param('Relativistic',False)
  nsa2_set_param('full_HAR',False)
  nsa2_set_param('PTB_PREREFINE',True)
  olex.m("html.Update()")
OV.registerFunction(org_min, False, "NoSpherA2")

def org_small():
  nsa2_set_param('basis_name',"def2-SVP")
  if "Tonto" in software():
    nsa2_set_param('method', "B3LYP")
  elif "ORCA" in software():
    if is_orca_new():
      nsa2_set_param('method', "r2SCAN")
    else:
      nsa2_set_param('method', "PBE")
  else:
    nsa2_set_param('method', "PBE")
  nsa2_set_param('becke_accuracy',"Low")
  nsa2_set_param('ORCA_SCF_Conv',"NoSpherA2SCF")
  nsa2_set_param('ORCA_SCF_Strategy',"EasyConv")
  nsa2_set_param('cluster_radius',0)
  nsa2_set_param('DIIS',"0.001")
  nsa2_set_param('pySCF_Damping',"0.6")
  nsa2_set_param('ORCA_Solvation',"Water")
  nsa2_set_param('Relativistic',False)
  nsa2_set_param('full_HAR',False)
  nsa2_set_param('PTB_PREREFINE',True)
  olex.m("html.Update()")
OV.registerFunction(org_small, False, "NoSpherA2")

def org_final():
  nsa2_set_param('basis_name',"cc-pVTZ")
  if "Tonto" in software():
    nsa2_set_param('method', "B3LYP")
  elif "ORCA" in software():
    if is_orca_new():
      nsa2_set_param('method', "r2SCAN")
    else:
      nsa2_set_param('method', "PBE")
  else:
    nsa2_set_param('method', "PBE")
  nsa2_set_param('becke_accuracy',"Normal")
  nsa2_set_param('ORCA_SCF_Conv',"StrongSCF")
  nsa2_set_param('ORCA_SCF_Strategy',"EasyConv")
  nsa2_set_param('cluster_radius',0)
  nsa2_set_param('DIIS',"0.0001")
  nsa2_set_param('pySCF_Damping',"0.6")
  nsa2_set_param('ORCA_Solvation',"Water")
  nsa2_set_param('Relativistic',False)
  nsa2_set_param('full_HAR',True)
  nsa2_set_param('PTB_PREREFINE',False)
  olex.m("html.Update()")
OV.registerFunction(org_final, False, "NoSpherA2")

def light_min():
  nsa2_set_param('basis_name',"3-21G")
  if "Tonto" in software():
    nsa2_set_param('method', "B3LYP")
  elif "ORCA" in software():
    if is_orca_new():
      nsa2_set_param('method', "r2SCAN")
    else:
      nsa2_set_param('method', "PBE")
  else:
    nsa2_set_param('method', "PBE")
  nsa2_set_param('becke_accuracy',"Low")
  nsa2_set_param('ORCA_SCF_Conv',"SloppySCF")
  nsa2_set_param('ORCA_SCF_Strategy',"SlowConv")
  nsa2_set_param('cluster_radius',0)
  nsa2_set_param('DIIS',"0.01")
  nsa2_set_param('pySCF_Damping',"0.85")
  nsa2_set_param('ORCA_Solvation',"Water")
  nsa2_set_param('Relativistic',False)
  nsa2_set_param('full_HAR',False)
  nsa2_set_param('PTB_PREREFINE',True)
  olex.m("html.Update()")
OV.registerFunction(light_min, False, "NoSpherA2")

def light_small():
  nsa2_set_param('basis_name',"def2-SVP")
  if "Tonto" in software():
    nsa2_set_param('method', "B3LYP")
  elif "ORCA" in software():
    if is_orca_new():
      nsa2_set_param('method', "r2SCAN")
    else:
      nsa2_set_param('method', "PBE")
  else:
    nsa2_set_param('method', "PBE")
  nsa2_set_param('becke_accuracy',"Low")
  nsa2_set_param('ORCA_SCF_Conv',"NoSpherA2SCF")
  nsa2_set_param('ORCA_SCF_Strategy',"SlowConv")
  nsa2_set_param('cluster_radius',0)
  nsa2_set_param('DIIS',"0.001")
  nsa2_set_param('pySCF_Damping',"0.85")
  nsa2_set_param('ORCA_Solvation',"Water")
  nsa2_set_param('Relativistic',False)
  nsa2_set_param('full_HAR',False)
  nsa2_set_param('PTB_PREREFINE',True)
  olex.m("html.Update()")
OV.registerFunction(light_small, False, "NoSpherA2")

def light_final():
  nsa2_set_param('basis_name',"def2-TZVP")
  if "Tonto" in software():
    nsa2_set_param('method', "B3LYP")
  elif "ORCA" in software():
    if is_orca_new():
      nsa2_set_param('method', "r2SCAN")
    else:
      nsa2_set_param('method', "PBE")
  else:
    nsa2_set_param('method', "PBE")
  nsa2_set_param('becke_accuracy',"Normal")
  nsa2_set_param('ORCA_SCF_Conv',"StrongSCF")
  nsa2_set_param('ORCA_SCF_Strategy',"SlowConv")
  nsa2_set_param('cluster_radius',0)
  nsa2_set_param('DIIS',"0.0001")
  nsa2_set_param('pySCF_Damping',"0.85")
  nsa2_set_param('ORCA_Solvation',"Water")
  nsa2_set_param('Relativistic',False)
  nsa2_set_param('full_HAR',True)
  nsa2_set_param('PTB_PREREFINE',False)
  olex.m("html.Update()")
OV.registerFunction(light_final, False, "NoSpherA2")

def heavy_min():
  nsa2_set_param('basis_name',"x2c-SVP")
  if "Tonto" in software():
    nsa2_set_param('method', "B3LYP")
  elif "ORCA" in software():
    if is_orca_new():
      nsa2_set_param('method', "r2SCAN")
    else:
      nsa2_set_param('method', "PBE")
  else:
    nsa2_set_param('method', "PBE")
  nsa2_set_param('becke_accuracy',"Low")
  nsa2_set_param('ORCA_SCF_Conv',"SloppySCF")
  nsa2_set_param('ORCA_SCF_Strategy',"SlowConv")
  nsa2_set_param('cluster_radius',0)
  nsa2_set_param('DIIS',"0.01")
  nsa2_set_param('pySCF_Damping',"0.85")
  nsa2_set_param('ORCA_Solvation',"Water")
  nsa2_set_param('Relativistic',True)
  nsa2_set_param('full_HAR',False)
  nsa2_set_param('PTB_PREREFINE',True)
  olex.m("html.Update()")
OV.registerFunction(heavy_min, False, "NoSpherA2")

def heavy_small():
  nsa2_set_param('basis_name',"jorge-DZP-DKH")
  if "Tonto" in software():
    nsa2_set_param('method', "B3LYP")
  elif "ORCA" in software():
    if is_orca_new():
      nsa2_set_param('method', "r2SCAN")
    else:
      nsa2_set_param('method', "PBE")
  else:
    nsa2_set_param('method', "PBE")
  nsa2_set_param('becke_accuracy',"Low")
  nsa2_set_param('ORCA_SCF_Conv',"NoSpherA2SCF")
  nsa2_set_param('ORCA_SCF_Strategy',"SlowConv")
  nsa2_set_param('cluster_radius',0)
  nsa2_set_param('DIIS',"0.001")
  nsa2_set_param('pySCF_Damping',"0.85")
  nsa2_set_param('ORCA_Solvation',"Water")
  nsa2_set_param('Relativistic',True)
  nsa2_set_param('full_HAR',False)
  nsa2_set_param('PTB_PREREFINE',True)
  olex.m("html.Update()")
OV.registerFunction(heavy_small, False, "NoSpherA2")

def heavy_final():
  nsa2_set_param('basis_name',"x2c-TZVP")
  if "Tonto" in software():
    nsa2_set_param('method', "B3LYP")
  elif "ORCA" in software():
    if is_orca_new():
      nsa2_set_param('method', "r2SCAN")
    else:
      nsa2_set_param('method', "PBE")
  else:
    nsa2_set_param('method', "PBE")
  nsa2_set_param('becke_accuracy',"Normal")
  nsa2_set_param('ORCA_SCF_Conv',"StrongSCF")
  nsa2_set_param('ORCA_SCF_Strategy',"SlowConv")
  nsa2_set_param('cluster_radius',0)
  nsa2_set_param('DIIS',"0.0001")
  nsa2_set_param('pySCF_Damping',"0.85")
  nsa2_set_param('ORCA_Solvation',"Water")
  nsa2_set_param('Relativistic',True)
  nsa2_set_param('full_HAR',True)
  nsa2_set_param('PTB_PREREFINE',False)
  olex.m("html.Update()")
OV.registerFunction(heavy_final, False, "NoSpherA2")

def make_quick_button_gui():
  import olexex

  max_Z, heaviest_element_in_formula = olexex.FindZOfHeaviestAtomInFormula()
  d = {}
  if max_Z < 10:
    d.setdefault('type', 'org')
    d.setdefault('description', 'Organic Molecule (Z &lt; 10) ')
  elif max_Z < 36:
    d.setdefault('type', 'light')
    d.setdefault('description', 'Light metal (Z &lt; 35) ')
  else:
    d.setdefault('type', 'heavy')
    d.setdefault('description', 'Heavy metal (Z  &gt; 35) ')

  buttons = ""
  base_col = OV.GetVar('gui.action_colour')
  if not base_col:
    base_col = OV.GetVar('HtmlTableFirstcolColour')
  if not base_col:
    base_col = '#4a6a89'
  for item in [("min", IT.adjust_colour(base_col, luminosity=1.0, as_format='hex'), "Test"),
               ("small", IT.adjust_colour(base_col, luminosity=0.9, as_format='hex'), "Work"),
               ("final", IT.adjust_colour(base_col, luminosity=0.8, as_format='hex'), "Final")]:
    d["qual"]=item[0]
    d["col"]=item[1]
    d["value"]=item[2]
    buttons += '''
    <td width="20%%">
      <input
        type="button"
        name="nosphera2_quick_button_%(type)s_%(qual)s"
        value="%(value)s"
        height="GetVar(HtmlComboHeight)"
        onclick="spy.NoSpherA2.%(type)s_%(qual)s()"
        bgcolor="%(col)s"
        fgcolor="#ffffff"
        fit="false"
        flat="GetVar(linkButton.flat)"
        hint=""
        disabled="false"
        custom="GetVar(custom_button)"
      >
    </td>''' % d

  d["buttons"]=buttons

  t='''
<td width="40%%" align='left'>
<b>%(description)s</b>
</td>
%(buttons)s
''' % d
  return t
OV.registerFunction(make_quick_button_gui, False, "NoSpherA2")

def calculate_number_of_electrons():
  ne = -int(nsa2_get_param('charge'))
  model = olexex.OlexRefinementModel()
  for sc in model._atoms:
    t = sc['type']
    if t == 'Q':
      continue
    Z = ELEMENTS_BY_SYMBOL.get(t, 0)
    ne += Z
  return ne, model

def source_is_tsc():
  source = software()
  if ".tsc" in source or ".tshb" in source:
    return True
  else:
    return False
OV.registerFunction(source_is_tsc, False, 'NoSpherA2')

def source_is_discamb():
  source = software()
  if source == nsa2_get_param('user.NoSpherA2.discamb_exe'):
    return True
  else:
    return False
OV.registerFunction(source_is_discamb, False, 'NoSpherA2')


def _nsa2_resolve_existing_path(path):
  if not path:
    return None
  p = str(path).strip()
  if not p:
    return None
  if os.path.exists(p):
    return p
  p2 = os.path.join(OV.FilePath(), p)
  if os.path.exists(p2):
    return p2
  return None


def _nsa2_sha256(path):
  try:
    with open(path, 'rb') as f:
      return hashlib.sha256(f.read()).hexdigest()
  except Exception:
    return ''


def nsa2_flush_ins_header():
  """Write the structure out, so a hash we just stored reaches the file on disk.

  nsa2_set_param -> OV.SetHeaderParam -> olex_core.SetStoredParam only updates the
  refinement model in memory; the REM <olex2.extras> block it lands in is written
  when the structure is saved. A tsc/tscb, by contrast, is replaced on disk the
  moment we rewrite it. Without this flush the two commit at different times, and
  the next Olex2 session validates new file bytes against the previous hash.
  """
  try:
    if olx.IsFileLoaded() == 'false':
      return False
    # the refinement wrote the .res before the table was resynced, so the .res, which is what gets
    # loaded next, still carries the old hash: write it again from the same model
    loaded = olx.FileFull()
    OV.File()
    if loaded.lower().endswith('.res'):
      OV.File(loaded)
    return True
  except Exception as error:
    olx.Echo("Could not save the structure after updating the NoSpherA2 file hash: %s" % error, m="warning")
    return False
OV.registerFunction(nsa2_flush_ins_header, False, 'NoSpherA2')


def nsa2_refresh_file_hash(path, file_hash=None, flush=True):
  """Recompute (unless already known) and persist the nsa2 file_hash for `path`, so that
  nsa2_validate_tsc_file_integrity does not flag our own intentional scatterer-block rewrites
  as external tampering. Call this immediately after any code rewrites a tsc/tscb file's
  scatterer block.

  `path` is resolved the same way the validator resolves it, so a bare file name
  means the same file to both. Pass flush=False where saving the structure would
  disturb live state, and call nsa2_flush_ins_header() at a safer point instead.
  """
  if file_hash is None:
    resolved = _nsa2_resolve_existing_path(path)
    if resolved is None:
      olx.Echo("Could not locate '%s' to refresh its NoSpherA2 hash; "
               "the stored hash is left as it was" % path, m="warning")
      return None
    file_hash = _nsa2_sha256(resolved)
  # An empty hash means the file could not be read. Storing it would clear the
  # stored value (nsa2_set_param treats '' as "remove"), and validation reads a
  # missing hash as "nothing to check against" -- so a transient read failure
  # would quietly switch the integrity check off. Leave the old value in place.
  if not file_hash:
    olx.Echo("Could not hash '%s'; the stored NoSpherA2 hash is left as it was" % path, m="warning")
    return None
  nsa2_set_param('file_hash', file_hash)
  if flush:
    nsa2_flush_ins_header()
  return file_hash


def nsa2_validate_tsc_file_integrity(acknowledge=True):
  """Validate current NoSpherA2 TSC/TSCB file against stored metadata.

  A mismatch is reported once and then forgiven, so that running the same thing
  again is how the user accepts the file. acknowledge=False asks the question
  without spending that: a map or a statistic reads the same file, and must not
  answer the warning the refinement is going to raise.

  Returns:
    (is_valid, stored_hash, current_hash, reason)
    reason in {'ok', 'mismatch', 'file_not_found', 'no_salted_model',
               'salted_model_not_found'}
  """
  table_file_name = nsa2_get_param('file')
  tsc_path = _nsa2_resolve_existing_path(table_file_name)
  if not tsc_path:
    return False, '', '', 'file_not_found'

  source = str(nsa2_get_param('source', '') or '').strip().lower()
  if source == 'salted':
    salted_model = nsa2_get_param('selected_salted_model')
    if not salted_model:
      return False, '', '', 'no_salted_model'
    from salted_models import model_dir
    salted_model_path = model_dir(salted_model)
    if not salted_model_path:
      return False, '', '', 'salted_model_not_found'

  current_hash = _nsa2_sha256(tsc_path)
  stored_hash = str(nsa2_get_param('file_hash', '') or '').strip()

  if not stored_hash:
    nsa2_refresh_file_hash(table_file_name, current_hash)
    return True, stored_hash, current_hash, 'ok'

  if stored_hash == current_hash:
    return True, stored_hash, current_hash, 'ok'

  mismatch_key = (os.path.abspath(tsc_path), stored_hash, current_hash)
  if mismatch_key in _nsa2_hash_mismatch_ignored:
    nsa2_refresh_file_hash(table_file_name, current_hash)
    return True, stored_hash, current_hash, 'ok'

  if acknowledge:
    _nsa2_hash_mismatch_ignored.add(mismatch_key)
  return False, stored_hash, current_hash, 'mismatch'


def nsa2_check_tsc_origin_known():
  """Return whether the current TSC origin metadata is known and meaningful."""
  origin = nsa2_get_param('file_origin', '')
  origin_text = str(origin or '').strip()
  if not origin_text:
    return False, origin_text
  if origin_text.lower() in ('unknown', 'externally provided'):
    return False, origin_text
  return True, origin_text


OV.registerFunction(nsa2_validate_tsc_file_integrity, False, 'NoSpherA2')
OV.registerFunction(nsa2_check_tsc_origin_known, False, 'NoSpherA2')


def _nsa2_report_table_readable(path):
  """Say now if the table cannot be framed at all, rather than at the next refinement.

  read_scatterers costs one row per atom, which is nothing against the size of
  these files, and it is the step that tells an unreadable table from an
  unmatched one: an id block read at the wrong record width is not rejected, it
  is misframed, and what comes back is a table matching no atom in the model.
  Reported, not refused -- selecting a table that cannot be read is how a user
  finds out that it cannot be read.
  """
  try:
    from tsc_scatterer_resync import read_scatterers, ScattererResolutionError
  except ImportError:
    return True
  try:
    read_scatterers(path)
    return True
  except ScattererResolutionError as error:
    print("WARNING: %s cannot be used as it stands: %s" % (os.path.basename(path), error))
  except Exception as error:
    print("WARNING: %s could not be read as a scattering table: %s"
          % (os.path.basename(path), error))
  return False


def _nsa2_normalise_table_labels(path):
  """Rewrite a label-keyed table as an id-keyed one, once, on the way in.

  DISCAMB and others name their columns by atom label, and a label is only as
  stable as the model holding it: rename an atom and the table matches nothing,
  with no way back, because a label table carries nothing else to identify its
  columns by. Scatterer ids do not have that failure mode, and the labels are
  the only thing that can produce them -- so the conversion is made while they
  are still known to be right, against the model the file arrived with.

  All or nothing, and fail-soft. A table where one label of hundreds does not
  resolve is left exactly as it was: half-converted is worse than unconverted.
  The original labels go into the header as SOURCE_LABELS, so what the
  generator called each column survives the conversion.
  """
  try:
    if olx.IsFileLoaded() == 'false':
      return False
  except Exception:
    return False
  try:
    if os.path.normcase(os.path.dirname(os.path.abspath(path))) != \
       os.path.normcase(os.path.abspath(OV.FilePath())):
      # a table sitting somewhere else is somebody else's file to rewrite
      return False
    from tsc_scatterer_resync import read_scatterers, convert_labels_to_ids, \
      update_scatterers_in_file, SOURCE_LABELS_KEY
    from aaff import get_current_scatter_ids
    labels = read_scatterers(path)
    if not labels or not isinstance(labels[0], str) or path.endswith('.tshb'):
      # a label-keyed .tshb (version 1-3, or another program's) stays so:
      # update_tshb_file rewrites only the ids of an id-keyed one
      return False
    model = olexex.OlexRefinementModel()
    ids = convert_labels_to_ids(labels, [atom["label"] for atom in model._atoms],
                                get_current_scatter_ids(model))
    source_line = SOURCE_LABELS_KEY.decode('ascii') + ": " + " ".join(labels)
    update_scatterers_in_file(path, ids, extra_header_lines=[source_line])
    print("%s named its columns by atom label; all %d resolved, so it now carries "
          "scatterer ids and the labels are kept in its header."
          % (os.path.basename(path), len(labels)))
    return True
  except Exception as error:
    print("Note: %s stays keyed by atom label (%s)." % (os.path.basename(path), error))
    return False


# what the CIF reports about a table; recorded in its header at calculation time as NSA2_<param>: lines
_NSA2_RECORDED = (
  'source', 'method', 'basis_name', 'charge', 'multiplicity', 'Relativistic',
  'ORCA_Relativistic', 'NoSpherA2_SF', 'becke_accuracy', 'ORCA_Solvation',
  'ORCA_USE_CRYSTAL_QMMM', 'ORCA_CRYSTAL_QMMM_TYPE', 'ORCA_CRYSTAL_QMMM_RADIUS',
  'ORCA_SCF_Conv', 'ORCA_SCF_Strategy', 'pySCF_Damping', 'DIIS',
  'cluster_radius', 'cluster_grow', 'selected_salted_model',
  'Thakkar_Cations', 'Thakkar_Anions', 'PTB_PREREFINE_DONE',
  'NoSpherA2_Partition', 'RI_restraint')
# what an XCW table was made with (cif_references.py cites by them)
_NSA2_XCW_RECORDED = ('XCW.partition', 'XCW.tshb')
_NSA2_HYBRID_PART = ('software', 'method', 'basis_name', 'Relativistic', 'charge', 'multiplicity')
_NSA2_PREFIX = 'NSA2_'


def nsa2_model_fingerprint():
  """cell, space group and hkl file a table was computed for; a table is only right for these"""
  fp = {}
  try:
    fp['cell'] = ' '.join(str(olx.xf.au.GetCell()).replace(',', ' ').split())
    fp['hall'] = olx.xf.au.GetCellSymm("hall")
    fp['wavelength'] = str(olx.xf.exptl.Radiation())
    hkl = OV.HKLSrc()
    fp['hkl'] = os.path.basename(hkl)
    fp['hkl_sha256'] = _nsa2_sha256(hkl)
  except Exception:
    pass
  h_model = nsa2_hydrogen_model()
  if h_model:
    fp['h_model'] = h_model
  return fp


def nsa2_hydrogen_model():
  """'<n> H, <r> riding, <a> anisotropic' for the current model, or '' without H.
  A table is computed at the H positions of its model: riding H sit where the
  AFIX puts them (NoSpherA2 stretches them to neutron distances first), free H
  where HAR left them. The ADPs do not enter the table at all."""
  n = riding = aniso = 0
  try:
    for i in range(int(olx.xf.au.GetAtomCount())):
      if str(olx.xf.au.IsAtomDeleted(i)).lower() == "true" or str(olx.xf.au.IsPeak(i)).lower() == "true":
        continue
      if str(olx.xf.au.GetAtomType(i)).strip() not in ("H", "D"):
        continue
      n += 1
      try:
        if int(str(olx.xf.au.GetAtomAfix(i))):
          riding += 1
      except ValueError:
        pass
      if str(olx.xf.au.GetAtomU(i)).count(",") >= 5:
        aniso += 1
  except Exception as error:
    print("Note: could not describe the hydrogen model (%s)." % error)
    return ''
  return "%d H, %d riding, %d anisotropic" % (n, riding, aniso) if n else ''


def nsa2_hydrogen_model_difference(then, now):
  """What differs between two nsa2_hydrogen_model() texts, as a phrase, or ''.
  Only riding vs free matters for the table (it moves the H); anisotropic vs
  isotropic is said as well, since the model is then not the one refined."""
  def counts(text):
    m = re.match(r"\s*(\d+) H, (\d+) riding, (\d+) anisotropic", str(text or ''))
    return tuple(int(x) for x in m.groups()) if m else None
  a, b = counts(then), counts(now)
  if not a or not b or a == b:
    return ''
  if a[0] != b[0]:
    return "number of H (table: %d, model: %d)" % (a[0], b[0])
  out = []
  if a[1] != b[1]:
    out.append("riding H (table: %d of %d, model: %d) - the table was computed at other H positions"
               % (a[1], a[0], b[1]))
  if a[2] != b[2]:
    out.append("anisotropic H (table: %d of %d, model: %d)" % (a[2], a[0], b[2]))
  return "; ".join(out)


def nsa2_settings_header(origin):
  """the NSA2_<key>: value header lines describing what made a table: settings, versions, model fingerprint"""
  vals = {'origin': origin, 'date': time.strftime('%Y-%m-%d_%H-%M-%S')}
  for key in _NSA2_RECORDED + (_NSA2_XCW_RECORDED if origin == "XCW" else ()):
    vals[key] = nsa2_get_param(key)
  if str(vals['source']).strip() == "Hybrid":
    for part in OV.ListParts() or []:
      for key in _NSA2_HYBRID_PART:
        name = "Hybrid.%s_Part%d" % (key, part)
        vals[name] = nsa2_get_param(name)
  if "ORCA" in str(origin):
    # the offered name carries the version ("ORCA 6.1"); ORCA_Version_Minor is not a declared param
    m = re.search(r'ORCA\s+(\d+(?:\.\d+)?)', "%s %s" % (origin, vals['source']))
    vals['ORCA_Version'] = m.group(1) if m else str(OV.GetParam('NoSpherA2.ORCA_Version') or '')
  vals.update(nsa2_model_fingerprint())
  return ["%s%s: %s" % (_NSA2_PREFIX, k, v) for k, v in vals.items()
          if v is not None and str(v).strip()]


def nsa2_read_settings_header(path):
  """the NSA2_ entries of a table header as {PARAM: value}, keys upper-cased, or None for a table that carries none"""
  from tsc_scatterer_resync import read_header_lines
  found = dict((k[len(_NSA2_PREFIX):], v) for k, v in read_header_lines(path).items()
               if k.startswith(_NSA2_PREFIX))
  return found or None


# (short name for _computing_structure_refinement, key of its paper in etc/CIF/references.bib) per generator
_NSA2_CITATIONS = {
  'ORCA': ("ORCA", 'orca5'),
  'ORCA6': ("ORCA", 'orca6'),
  'PYSCF': ("pySCF", 'pyscf'),
  'XTB': ("xTB", 'xtb'),
  'TONTO': ("Tonto", 'tonto'),
  'DISCAMB': ("DiSCaMB", 'discamb'),
  'SALTED': ("SALTED", 'salted'),
  'ELMODB': ("ELMOdb", 'elmodb'),
  'PTB': ("pTB", 'ptb'),
  'XHARPY': ("XHARPy", 'xharpy'),
  'OCC': ("occ", 'occ'),
}


def nsa2_generator_citation(settings=None):
  """(name with version, reference text) for the generator that made the active table, or None"""
  found = nsa2_generator(settings)
  if not found:
    return None
  import References
  return found[0], References.cif(found[1])


def nsa2_generator(settings=None):
  """(name with version, reference key) for the generator that made the active table, or None

  Taken from the settings recorded in the table; the live source parameter
  stands in for a table that carries none."""
  settings = settings if settings is not None else (nsa2_table_settings() or {})
  source = str(settings.get('ORIGIN') or settings.get('SOURCE') or nsa2_get_param('source') or '').strip()
  if not source or source == "Hybrid":
    source = str(settings.get('SOURCE') or '').strip()
  key = source.replace(' ', '').upper()
  # the origin is a program name, but a user-picked table records the file name and Tonto's the job name
  for known in _NSA2_CITATIONS:
    if known in key:
      key = known
      break
  else:
    return None
  version = str(settings.get('ORCA_VERSION') or '').strip()
  try:
    major = int(version.split('.')[0])
  except ValueError:
    major = 0
  if key == 'ORCA' and major >= 6:
    key = 'ORCA6'
  name, ref = _NSA2_CITATIONS[key]
  if version and version != 'None.None':
    name = "%s %s" % (name, version)
  return name, ref  # ref: the key of the paper


def nsa2_table_settings():
  """settings recorded in the active table, or None -- the CIF prints these, not the live GUI values"""
  try:
    resolved = _nsa2_resolve_existing_path(nsa2_get_param('file'))
    return nsa2_read_settings_header(resolved) if resolved else None
  except Exception:
    return None


def nsa2_adopt_tsc_file(filename, origin=None, normalise=True, settings=None):
  """Take a tsc/tscb file into this structure: check it, normalise it, record it.

  Every route that hands Olex2 a table -- a generator finishing, a parts merge,
  the file picker -- comes through here, so that what gets stored about a file
  is decided once rather than in each of them.

  The order is the point. The file is rewritten before it is hashed: a hash
  taken first describes bytes that are then replaced, and the next session
  validates the new file against it and reports tampering that never happened.

  Returns the resolved path, or None when the file could not be found -- in
  which case the stored hash and origin are cleared rather than left describing
  the file that was selected before.

  `settings` are header lines (nsa2_settings_header) written into the file
  before it is hashed; only a route that just made the file passes them, the
  file picker never does -- a user's table is not rewritten on selection.
  """
  nsa2_set_param('file', filename)
  resolved = _nsa2_resolve_existing_path(filename)
  if resolved is None:
    nsa2_set_param('file_hash', '')
    nsa2_set_param('file_origin', 'externally provided')
    return None

  _nsa2_report_table_readable(resolved)
  if normalise:
    _nsa2_normalise_table_labels(resolved)
  if settings:
    try:
      from tsc_scatterer_resync import write_header_lines
      write_header_lines(resolved, settings)
    except Exception as error:
      print("Note: could not record the settings in %s (%s)." % (os.path.basename(resolved), error))

  nsa2_set_param('file_hash', _nsa2_sha256(resolved))
  nsa2_set_param('file_origin', origin or 'externally provided')
  return resolved
OV.registerFunction(nsa2_adopt_tsc_file, False, 'NoSpherA2')


def write_precise_model_file(model = None, cov_matrix = None, annotations = None):
  from refinement import FullMatrixRefine
  from olexex import OlexRefinementModel
  table_name = ""
  if OV.IsNoSpherA2():
    table_name = str(nsa2_get_param("file"))
  try:
    fmr = FullMatrixRefine()
    if table_name != "":
      norm_eq = fmr.run(build_only=True, table_file_name=table_name)
    else:
      norm_eq = fmr.run(build_only=True)
    norm_eq.build_up(False)
    reparam = norm_eq.reparametrisation
    reparam.linearise()
    jac_tr = reparam.jacobian_transpose_matching_grad_fc()
    cov_matrix = flex.abs(flex.sqrt(norm_eq.covariance_matrix().matrix_packed_u_diagonal()))
    esds = jac_tr.transpose() * flex.double(cov_matrix)
    jac_tr = None
    annotations = reparam.component_annotations
  except:
    olx.Echo("Could not obtain cctbx object and calculate ESDs!", m="error")
    return False
  f = open(OV.ModelSrc() + ".precise_model", "w")
  matrix_run = 0
  model = OlexRefinementModel()
  UC = norm_eq.xray_structure.unit_cell()
  f.write("Positions     a          b          c       and ESDs:\n")
  for atom in model._atoms:
    xyz = atom['crd'][0]
    f.write("{:5}".format(atom['label']))
    for x in range(3):
      f.write("{:12.8f}".format(xyz[x]))
    for x in range(3):
      f.write("{:12.8f}".format(esds[matrix_run + x]))
    matrix_run += 3
    has_adp = atom.get('adp')
    if has_adp is not None:
      matrix_run += 6
    else:
      matrix_run += 1
    if matrix_run < len(annotations):
      if ".C111" in annotations[matrix_run]:
        matrix_run += 25
    if matrix_run < len(annotations):
      if 'occ' in annotations[matrix_run]:
        matrix_run += 1
    if matrix_run < len(annotations):
      if 'fp' in annotations[matrix_run]:
        matrix_run += 2
    f.write("\n")
  matrix_run = 0
  f.write("\n\nADPs      (11)        (22)        (33)        (23)        (13)        (12)        Ueq     And ESDs\n")
  for atom in model._atoms:
    has_adp = atom.get('adp')
    f.write("{:5}".format(atom['label']))
    matrix_run += 3
    if has_adp is not None:
      adp = has_adp[0]
      adp = (adp[0], adp[1], adp[2], adp[5], adp[4], adp[3])
      uiso = adptbx.u_cart_as_u_iso(adp)
      adp = adptbx.u_cart_as_u_cif(UC, adp)
      for u in range(6):
        f.write("{:12.8f}".format(adp[u]))
      f.write("{:12.8f}".format(uiso))
      adp_esds = (esds[matrix_run],
                  esds[matrix_run + 1],
                  esds[matrix_run + 2],
                  esds[matrix_run + 3],
                  esds[matrix_run + 4],
                  esds[matrix_run + 5])
      u_iso_esd = adptbx.u_star_as_u_iso(UC, adp_esds)
      adp_esds = adptbx.u_star_as_u_cif(UC, adp_esds)
      for u in range(6):
        f.write("{:12.8f}".format(adp_esds[u]))
      f.write("{:12.8f}".format(u_iso_esd))
      matrix_run += 6
    else:
      for u in range(6):
        f.write("{:12s}".format(" ---"))
      f.write("{:12.8f}".format(atom['uiso'][0]))
      for u in range(6):
        f.write("{:12s}".format(" ---"))
      f.write("{:12.8f}".format(esds[matrix_run]))
      matrix_run += 1
    if matrix_run < len(annotations):
      if ".C111" in annotations[matrix_run]:
        matrix_run += 25
    if matrix_run < len(annotations):
      if 'occ' in annotations[matrix_run]:
        matrix_run += 1
    if matrix_run < len(annotations):
      if 'fdp' in annotations[matrix_run]:
        matrix_run += 2
    f.write("\n")

  connectivity_full = fmr.reparametrisation.connectivity_table
  xs = fmr.xray_structure()
  from scitbx import matrix
  import math
  from cctbx.crystal import calculate_distances
  cell_params = fmr.olx_atoms.getCell()
  cell_errors = fmr.olx_atoms.getCellErrors()
  cell_vcv = flex.pow2(matrix.diag(cell_errors).as_flex_double_matrix())
  dist_stats = {}
  dist_errs = {}
  for i in range(3):
    for j in range(i+1,3):
      if (cell_params[i] == cell_params[j] and
            cell_errors[i] == cell_errors[j] and
            cell_params[i+3] == 90 and
            cell_errors[i+3] == 0 and
            cell_params[j+3] == 90 and
            cell_errors[j+3] == 0):
        cell_vcv[i,j] = math.pow(cell_errors[i],2)
        cell_vcv[j,i] = math.pow(cell_errors[i],2)
  #Prepare the Cell Variance covariance matrix, since we need it for error propagation in distances
  cell_vcv = cell_vcv.matrix_symmetric_as_packed_u()
  sl = xs.scatterers().extract_labels()
  sf = xs.sites_frac()
  #This is VCV from refinement equations
  cm = norm_eq.covariance_matrix_and_annotations().matrix
  pm = xs.parameter_map()
  pat = connectivity_full.pair_asu_table

  # calculate the distances using the prepared information
  distances = calculate_distances(
              pat,
              sf,
              covariance_matrix=cm,
              cell_covariance_matrix=cell_vcv,
              parameter_map=pm)

  #The distances only exist once we iterate over them! Therefore build them and save them in this loop
  for i,d in enumerate(distances):
    bond = sl[d.i_seq]+"-"+sl[d.j_seq]
    dist_stats[bond] = distances.distances[i]
    var = distances.variances[i]
    if (var > 0) :
      dist_errs[bond] = math.sqrt(var)
    else:
      if abs(var) > 1E-12:
        dist_errs[bond] = math.sqrt(var)
      else:
        dist_errs[bond] = 0.0

  f.write("\n\nBondlengths and errors:\n")
  for key in dist_stats:
    f.write(f"{key} {dist_stats[key]} {dist_errs[key]}\n")

  f.close()
OV.registerFunction(write_precise_model_file, False, "NoSpherA2")

def get_tsc_file_dropdown_items():
    res = gui.GetFileListAsDropdownItems(OV.FilePath(), "tsc;tscb;tshb")
    t = res.split(";")
    if len(t[0]) == 0:
        # adopting the sentinel clears the hash and origin the previous
        # file left behind, which is the point of routing even this through
        nsa2_adopt_tsc_file('No .tsc/.tscb files found')
        return "No .tsc/.tscb files found"
    else:
        return res
OV.registerFunction(get_tsc_file_dropdown_items, False, "NoSpherA2")

@run_with_bitmap("Polarizibilities")
def calc_polarizabilities(efield = 0.005, resolution = 0.1, radius = 2.5):
  from NoSpherA2.NoSpherA2 import NoSpherA2_instance as nsp2
  from . import Wfn_Job
  pol_fol =  os.path.join("olex2", "Polarizability")
  if not os.path.exists(pol_fol):
    try:
      os.mkdir(pol_fol)
    except:
      pass
  OV.SetVar("Run_number", 0)
  wfn_job = Wfn_Job.wfn_Job(nsp2, olx.FileName(), _dir="olex2\\Polarizability")
  wfn_job.write_orca_input(True, efield="00")
  wfn_job.run(copy=False)
  gbw_name = os.path.join(pol_fol, olx.FileName() + ".gbw")
  zero =  os.path.join(pol_fol, "zero.gbw")
  shutil.move(gbw_name, zero)
  wfn_job.write_orca_input(True, efield=f"x{efield}")
  wfn_job.run(copy=False)
  xp = os.path.join(pol_fol, "xp.gbw")
  shutil.move(gbw_name, xp)
  wfn_job.write_orca_input(True, efield=f"x-{efield}")
  wfn_job.run(copy=False)
  xm = os.path.join(pol_fol, "xm.gbw")
  shutil.move(gbw_name, xm)
  wfn_job.write_orca_input(True, efield=f"y{efield}")
  wfn_job.run(copy=False)
  yp = os.path.join(pol_fol, "yp.gbw")
  shutil.move(gbw_name, yp)
  wfn_job.write_orca_input(True, efield=f"y-{efield}")
  wfn_job.run(copy=False)
  ym = os.path.join(pol_fol, "ym.gbw")
  shutil.move(gbw_name, ym)
  wfn_job.write_orca_input(True, efield=f"z{efield}")
  wfn_job.run(copy=False)
  zp = os.path.join(pol_fol, "zp.gbw")
  shutil.move(gbw_name, zp)
  wfn_job.write_orca_input(True, efield=f"z-{efield}")
  wfn_job.run(copy=False)
  zm = os.path.join(pol_fol, "zm.gbw")
  shutil.move(gbw_name, zm)
  args = []
  NSP2_exe = OV.GetVar("NoSpherA2")
  args.append(NSP2_exe)
  args.append("-polarizabilities")
  args.append(zero)
  args.append(xp)
  args.append(xm)
  args.append(yp)
  args.append(ym)
  args.append(zp)
  args.append(zm)
  args.append("-e_field")
  args.append(str(efield))
  args.append("-resolution")
  args.append(str(resolution))
  args.append("-radius")
  args.append(str(radius))
  args.append("-cpus")
  args.append(nsa2_get_param("ncpus"))

  startinfo = None

  from subprocess import Popen, PIPE
  from sys import stdout
  if sys.platform[:3] == 'win':
    from subprocess import STARTUPINFO, STARTF_USESHOWWINDOW, SW_HIDE
    startinfo = STARTUPINFO()
    startinfo.dwFlags |= STARTF_USESHOWWINDOW
    startinfo.wShowWindow = SW_HIDE
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

  decoder = stream_decoder()
  if startinfo is None:
    with Popen(args, stdout=PIPE) as p:
      for c in iter(lambda: p.stdout.read(1), b''):
        string = decoder.decode(c)
        stdout.write(string)
        stdout.flush()
  else:
    with Popen(args, stdout=PIPE, startupinfo=startinfo, creationflags=creationflags) as p:
      for c in iter(lambda: p.stdout.read(1), b''):
        string = decoder.decode(c)
        stdout.write(string)
        stdout.flush()
  why = nos_failure(p.returncode)
  if why:
    olx.Echo(why, m="error")
    return

  NSA2_log = "NoSpherA2.log"
  if os.path.exists(NSA2_log):
    shutil.copy(NSA2_log, OV.StructureName()+".polarizability")

OV.registerFunction(calc_polarizabilities, namespace="NoSpherA2")

#CHOOSE FOLDER UTILITIES! (Used in SALTED)
def setDir(phil_value) -> None:
  """Choose a directory and set the given phil value to the result.

      Args:
          None

      Returns:
          str: The chosen directory path.
      """
  try:
    a = olex.f('choosedir("Choose your data folder")')
  except:
    olx.Echo("No selection made, aborting!", m="warning")
    return
  OV.SetParam(phil_value, a)
OV.registerFunction(setDir, False, "NoSpherA2")

def appendDir(phil_value) -> None:
  """Choose a directory and set teh given phil value to the result.

      Args:
          None

      Returns:
          str: The chosen directory path.
      """
  try:
    a = olex.f('choosedir("Choose your data folder")')
  except:
    olx.Echo("No selection made, aborting!", m="warning")
    return
  old = OV.GetParam(phil_value)
  if old is None:
    old = a
  else:
    old += ";"+a
  OV.SetParam(phil_value, old)
OV.registerFunction(appendDir, False, "NoSpherA2")

def removeDir(phil_value, item_to_remove) -> None:
  """Choose a directory and set the given phil value to the result.

      Args:
          None

      Returns:
          str: The chosen directory path.
      """
  if item_to_remove == "" or item_to_remove == "Please Select":
    return
  item_to_remove = ";" + item_to_remove
  old = OV.GetParam(phil_value)
  old = old.replace(item_to_remove,"")

  OV.SetParam(phil_value, old)
OV.registerFunction(removeDir, False, "NoSpherA2")

def toggle_full_HAR():
  if nsa2_get_param('full_HAR'):
    nsa2_set_param('full_HAR', False)
  else:
    nsa2_set_param('full_HAR', True)
  OV.SetItemState("h3-NoSpherA2-extras 2")
  OV.SetItemState("h3-NoSpherA2-extras 1")
OV.registerFunction(toggle_full_HAR, False, "NoSpherA2")

def cov_mat():
  with open(os.path.join(olx.FilePath(), olx.FileName()) + ".npy", "rb") as x:
    l = x.readline()
    if l != b"VCOV\n":
      print("Wrong file %s" %l)
    ann = x.readline().split()
    nf = np.load(x)
    header_string =""
    for anno in ann:
      header_string = header_string  + str(anno.decode('UTF-8'))+ ","
    sqrt_size = len(ann)
    cov_array = np.zeros((sqrt_size, sqrt_size))
    idx = 0
    for i in range(sqrt_size):
        for j in range(i, sqrt_size):
            cov_array[i, j] = nf[idx]
            cov_array[j, i] = nf[idx]
            idx += 1
    np.savetxt("numpy.csv", cov_array, delimiter=',')
    # r_ij = cov_ij/sqrt(cov_ii cov_jj); np.corrcoef would correlate the rows
    sd = np.sqrt(np.diag(cov_array))
    sd[sd == 0] = np.inf
    corrMat = cov_array / np.outer(sd, sd)
    np.savetxt("./correlationMat.csv", corrMat, delimiter=",", header = header_string)

    # After calculating corrMat
    threshold = 0.75
    iu_nodiag = np.triu_indices(sqrt_size, k=1)
    strong_mask = np.abs(corrMat[iu_nodiag]) > threshold

    print(f"Correlations above {threshold}:")
    for i, j, corr in zip(iu_nodiag[0][strong_mask], iu_nodiag[1][strong_mask], corrMat[iu_nodiag][strong_mask]):
        print(f"{ann[i].decode('utf-8')} <-> {ann[j].decode('utf-8')}: {corr:.3f}")

OV.registerFunction(cov_mat, False, "NoSpherA2")

def is_orca_new(given_software = None):
  """ORCA 5 or newer; the offered name carries the version ("ORCA 6.1"), bare "ORCA" is ORCA 4"""
  s = software() if given_software is None else str(given_software).strip()
  m = re.match(r'ORCA (\d+)', s)
  return m is not None and int(m.group(1)) >= 5
OV.registerFunction(is_orca_new, False, "NoSpherA2")

def orca_major(given_software = None):
  """Major ORCA version from the offered name ("ORCA 7.0" -> 7); bare "ORCA" is ORCA 4, anything else 0"""
  s = software() if given_software is None else str(given_software).strip()
  if s == "ORCA":
    return 4
  m = re.match(r'ORCA (\d+)', s)
  return int(m.group(1)) if m else 0

# pure (no HF exchange) functionals: RI-J instead of RIJCOSX and no final grid
ORCA_PURE_FUNCTIONALS = ("BP86", "PBE", "PWLDA", "THFC", "THFCO")
# functionals ORCA knows only through LibXC, "! LibXC(<name>)", with the first ORCA major version that has them
# (THFC/THFCO: Tozer-Handy FC/FCO, LibXC 197/199; ORCA 6.1 does not recognise them)
ORCA_LIBXC_FUNCTIONALS = {"THFC": 7, "THFCO": 7}

def orca_functional_keyword(method):
  """The simple-input keyword for a functional of the method list"""
  return "LibXC(%s)" % method if method in ORCA_LIBXC_FUNCTIONALS else method

def occ_data_path(exe):
  """OCC data next to NoSpherA2: occ/share in a dev tree and current zips, occ itself in older installs"""
  d = os.path.join(os.path.dirname(exe), "occ").replace("\\", "/")
  return d + "/share" if os.path.isdir(d + "/share/basis") else d

def bartusel_helper(hkl):
    from cctbx_olex_adapter import OlexCctbxAdapter
    from cctbx import adptbx
    import cmath
    import math

    # Normalize input to the cctbx-expected Miller index tuple (int, int, int)
    if isinstance(hkl, str):
      parts = hkl.replace(" ", "").split(",")
    elif isinstance(hkl, (list, tuple)) and len(hkl) == 3:
      parts = hkl
    else:
      raise ValueError("hkl must be a string like '1,2,3' or a 3-element list/tuple")
    h, k, l = map(int, parts)
    hkl_idx = (h, k, l)

    adapter = OlexCctbxAdapter()
    xs = adapter.xray_structure()
    uc = xs.unit_cell()

    rows = []
    for sc in xs.scatterers():
        # Get an isotropic U for every atom:
        # - if atom is refined isotropically, use u_iso
        # - if anisotropic, convert U* -> Ueq (isotropic equivalent)
        if sc.flags.use_u_iso():
            u = sc.u_iso
            dw = adptbx.debye_waller_factor_u_iso(uc, hkl_idx, u)
        elif sc.flags.use_u_aniso():
            u = sc.u_star
            dw = adptbx.debye_waller_factor_u_star(hkl_idx, u)
            u = adptbx.u_star_as_u_cart(uc, u)
        else:
            # fallback (rare)
            u = 0.0
            dw = 0.0
            ac = sc.anharmonic_adp

        # phase factor exp(2*pi*i*(h*x + k*y + l*z))
        x, y, z = sc.site
        arg = h*x + k*y + l*z
        phase_complex = cmath.exp(2j * math.pi * arg)

        rows.append({
            "label": sc.label,
            "xyz_frac": (x, y, z),
            "u_iso_used": u,
            "dw_iso": dw,
            "phase_complex": phase_complex,
            # useful combined prefactor (without atomic form factor):
            "occ_dw_phase": sc.occupancy * dw * phase_complex
        })
    print(f"Results for hkl={hkl_idx}:")
    for row in rows:
      c = row['occ_dw_phase']
      print(f"{row['label']}: x={row['xyz_frac']} u_iso={row['u_iso_used']} DW={row['dw_iso']} "
          f"Phase={row['phase_complex']:.4f} Occ*DW*Phase=({c.real:.3e}{c.imag:+.3e}i)")
OV.registerFunction(bartusel_helper, False, "NoSpherA2")
