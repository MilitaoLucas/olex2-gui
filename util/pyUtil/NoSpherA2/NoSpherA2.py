import os
import sys

#from sympy import re
import olex
import olexex
import olx
#import olex_core
import gui
import shutil
import time
import patient_wait  # PyToolLib: Olex2 stays reachable while it waits
import subprocess
import hashlib

from olexFunctions import OV
from variableFunctions import nsa2_get_param, nsa2_set_param
from PluginTools import PluginTools as PT

# Local imports for NoSpherA2 functions
from utilities import calculate_number_of_electrons, deal_with_parts, is_disordered, cuqct_tsc, combine_tscs, is_orca_new, occ_data_path, source_is_tsc, software, reset_unused_generator_flags, nsa2_refresh_file_hash, ELEMENTS, ELEMENTS_BY_SYMBOL, consume_interrupt_request
from utilities import open  # code page independent, see utilities.open
from decors import run_with_bitmap
from hybrid_GUI import make_hybrid_GUI, make_discambMATT_GUI, make_OCC_GUI, make_ORCA_GUI, make_xHARPY_GUI, make_pySCF_GUI, make_frag_HAR_GUI, make_ptb_GUI, make_ELMOdb_GUI, make_xtb_GUI, make_SALTED_GUI, make_Thakkar_GUI, make_tonto_GUI, make_wfn_GUI, make_CE_GUI, make_XCW_GUI
from wsl_conda import WSLAdapter, CondaAdapter
import Wfn_Job
import basis_set_api
#including these two here to register functions, ignoring F401 for unused imports
import ELMO # noqa: F401
import salted_models
import cubes_maps # noqa: F401
import crystal_energies # noqa: F401
import xcw # noqa: F401
import bond_atlas # noqa: F401
import xharpy
import pyscf
import psi4
from tscb_rename import read_tscb_scatterer_labels, read_tscb_scatterer_text, rewrite_tscb_scatterers, tscb_uses_scatterer_ids

if OV.HasGUI():
  get_template = gui.tools.TemplateProvider.get_template

try:
  from_outside = False
  p_path = os.path.dirname(os.path.abspath(__file__))
except Exception as e:
  from_outside = True
  p_path = os.path.dirname(os.path.abspath("__file__"))

d = {}
for line in open(os.path.join(p_path, 'def.txt')).readlines():
  line = line.strip()
  if not line or line.startswith("#"):
    continue
  d[line.split("=")[0].strip()] = line.split("=")[1].strip()

p_name = d['p_name']
p_htm = d['p_htm']
p_img = eval(d['p_img'])
p_scope = d['p_scope']

class NoSpherA2(PT):
  _PART_JOB_ENDINGS = [".gbw", ".ffn", ".molden", ".fchk", ".xtb", ".xyz", ".wfn", ".wfx", ".toml"]
  _PART_CWD_ENDINGS = [".wfn", ".wfx", ".gbw", ".ffn", ".molden", ".fchk", ".wfnlog", ".xtb", ".xyz", ".toml"]

  def __init__(self):
    olx.stopwatch.start("NoSpherA2.__init__()")
    super(NoSpherA2, self).__init__()
    olx.stopwatch.start("HARt tools")
#Block to make the old HARt Tools placeholder
    self.p_htm = "harp"
    self.p_name = "HARp"
    self.p_img = p_img
    self.p_scope = "harp"

    if not from_outside:
      self.setup_gui()
#revert back to the original NoSpherA2 values
    olx.stopwatch.start("Initial variables  & Phil")
    self.p_name = p_name
    self.p_path = p_path
    self.p_scope = p_scope
    self.p_htm = p_htm
    self.deal_with_phil(operation='read')
    self.print_version_date()
    print("")
    self.parallel = False
    self.softwares = ""
    self.NoSpherA2 = ""
    self.WSLAdapter = None
    self._archived = []   # (history copy, original) moved by the current _launch
    self._labels_before_naming_mode = None
    self._suspend_name_log_sync = False
    self.xharpy_adapter = None
    self.pyscf_adapter = None
    import platform
    if platform.architecture()[0] != "64bit":
      print ("-- Warning: Detected 32bit Olex2, NoSpherA2 only works on 64 bit OS.")

    file_search_probes = {
        "ubuntu": ["ubuntu", "ubuntu2404", "ubuntu2204", "ubuntu2004", "ubuntu1804"],
        "Gaussian09": ["g09"],
        "Gaussian03": ["g03"],
        "Gaussian16": ["g16"],
    }

    def probe_file(file, names):
        ret = ""
        for name in names:
            ret = self.setup_software(file, name[0])
            if ret != "" and ret is not None:
                break
        setattr(self,f"{file}_exe", ret)

#   Attempts to find all known types of software to be used during NoSpherA2 runs
    olx.stopwatch.start("Interfaced executables")

    calls = {
        'wsl_conda': self.setup_WSL_softwares,
        'NSA2': self.setup_NoSpherA2,
        'har_exe': self.setup_har_executables,
        'discamb_exe': self.setup_discamb,
        'elmodb_exe': self.setup_elmodb,
        'orca_exe': self.setup_orca_executables,
        'occ_exe': self.setup_occ_executables,
        'xtb_exe': self.setup_xtb_executables,
        'ptb_exe': self.setup_ptb_executables,
    }

    from concurrent.futures import ThreadPoolExecutor, as_completed
    with ThreadPoolExecutor(max_workers=min(8, len(calls))) as ex:
      futures = {}
      for name, func in calls.items():
        futures[ex.submit(func)] = ("call", name)
      for name, files in file_search_probes.items():
        futures[ex.submit(probe_file, name, files)] = ("probe", f"{name}_exe")
      for fut in as_completed(futures):
        kind, name = futures[fut]
        try:
            res = fut.result()
        except Exception as e:
            print(f"Error setting up {name}: {e}")
            res = e

    olx.stopwatch.start("basis sets")
    if os.path.exists(self.NoSpherA2):
      self.basis_dir = os.path.join(os.path.split(self.NoSpherA2)[0], "basis_sets").replace("\\", "/")
      occ_data = occ_data_path(self.NoSpherA2)
      self.occ_basis_dir = occ_data + "/basis"
      if os.path.exists(self.occ_basis_dir):
        os.environ["OCC_DATA_PATH"] = occ_data
      if os.path.exists(self.basis_dir):
        basis_list = os.listdir(self.basis_dir)
        basis_list.sort()
        self.basis_list_str = ';'.join(basis_list)
        OCC_basis_list = []
        if os.path.exists(self.occ_basis_dir):
          for basis_name in os.listdir(self.occ_basis_dir):
            basis_name_l = basis_name.lower()
            if "jkfit" in basis_name_l or "jfit" in basis_name_l or "rij" in basis_name_l or "rifit" in basis_name_l or "thakkar" in basis_name_l:
              continue
            if basis_name_l.endswith(".json"):
              basis_name = basis_name[:-5]
            OCC_basis_list.append(basis_name)
        OCC_basis_list.sort()
        self.OCC_basis_list_str = ";".join(OCC_basis_list)
      else:
        self.basis_list_str = None
        self.OCC_basis_list_str = None
    else:
      self.basis_list_str = None
      self.basis_dir = None
      self.OCC_basis_list_str = None
      self.occ_basis_dir = None
      print("-- No NoSpherA2 executable found!")
    print(" ")

  def _select_partition_input_file(self, path_base, wfn_code):
    if wfn_code == "OCC":
      candidate = path_base + ".toml"
      return candidate if os.path.exists(candidate) else None
    if os.path.exists(path_base + ".wfx"):
      return path_base + ".wfx"
    if os.path.exists(path_base + ".fchk"):
      return path_base + ".fchk"
    if os.path.exists(path_base + ".wfn"):
      return path_base + ".wfn"
    if os.path.exists(path_base + ".gbw"):
      return path_base + ".gbw"
    if os.path.exists(path_base + ".molden"):
      return path_base + ".molden"
    if os.path.exists(path_base + ".xtb"):
      return path_base + ".xtb"
    if os.path.exists(path_base + ".xyz"):
      return path_base + ".xyz"
    return None

  def _copy_first_part_output_from_job_dir(self, job_dir, part):
    for file in os.listdir(job_dir):
      if "_part" in file:
        continue
      if any(file.endswith(x) for x in self._PART_JOB_ENDINGS):
        src = os.path.join(job_dir, file)
        dst = os.path.splitext(file)[0] + "_part%d" % part + os.path.splitext(file)[1]
        shutil.copy(src, dst)
        return dst
    return None

  def _suffix_part_outputs_in_cwd(self, part):
    for file in os.listdir(os.getcwd()):
      if "_part" in file:
        continue
      if any(file.endswith(x) for x in self._PART_CWD_ENDINGS):
        temp = os.path.splitext(file)[0] + "_part%d" % part + os.path.splitext(file)[1]
        shutil.move(file, temp)

  def setup_WSL_softwares(self):
    use = OV.GetParam('olex2.wsl_conda')
    if not use:
      return
    try:
      self.WSLAdapter = WSLAdapter()
      if self.WSLAdapter.get_wsl_distro_list() == []:
        print("-- There seems to be a problem with the distro recognition!")
        print("-- Please check your WSL installation and make sure you have at least one distro installed.\nYou can install one using the Microsoft Store or 'wsl --install Ubuntu'.")
        raise RuntimeError("No WSL adapter available, hence no Conda support!")
      if self.WSLAdapter.is_windows and not self.WSLAdapter.is_wsl:
        print("-- WSL is not available, xharpy and pyscf will not be available!")
        self.WSLAdapter = None
      else:
        self.conda_adapter = CondaAdapter(self.WSLAdapter)
        if not self.conda_adapter.have_conda:
          sel = olx.Alert("Conda not available",\
"""Error: Conda is not available.
Do you want me to install conda for you?""", "YN", False)
          if sel == "Y":
            print("-- Installing micromamba using the official installation script...")
            try:
              exports = """
export MAMBA_ROOT_PREFIX="${HOME}/.micromamba" &&
export BIN_FOLDER="${HOME}/.local/bin" &&
export INIT_YES="yes" &&
export CONDA_FORGE_YES="yes" &&
export PREFIX_LOCATION="${HOME}/.micromamba" &&"""
              result = self.WSLAdapter.call_command(f"{exports} curl -L micro.mamba.pm/install.sh | bash -s -- -b")
              if result.returncode != 0:
                print("-- Failed to install micromamba.")
                raise subprocess.CalledProcessError(result.returncode, "micromamba installation")
              result = self.WSLAdapter.call_command("${HOME}/.local/bin/micromamba shell init -s bash")
              if result.returncode != 0:
                print("-- Failed to initialize micromamba shell.")
                raise subprocess.CalledProcessError(result.returncode, "micromamba shell init")
              else:
                print("-- Micromamba installed successfully.")
                print("-- Please restart Olex2 to use it.")
            except subprocess.CalledProcessError as e:
              print(f"-- Error installing micromamba: {e}")
              print("-- Please install conda manually and restart Olex2.")
          else:
            print("-- Conda is not available, xharpy and pyscf will not be available!")
          self.conda_adapter = None
        else:
          print("-- Available conda envs:", self.conda_adapter.get_available_conda_envs())
          #olx.stopwatch.start("xharpy exe")
          self.setup_xharpy()
          #olx.stopwatch.start("pyscf exe")
          self.setup_pyscf()
          #olx.stopwatch.start("psi4 exe")
          self.setup_psi4()
    except Exception as e:
      print(f"-- Error setting up WSL Adapter: {e}")
      self.WSLAdapter = None
      self.conda_adapter = None

  def setup_har_executables(self):
    self.mpiexec = self.setup_software(None, "mpiexec")
    self.mpi_har = self.setup_software(None, "hart_mpi")
    self.exe = self.setup_software(None, "hart")
    if sys.platform[:3] != 'win':
      self.mpihome = self.mpiexec[:-11]
      if 'LD_LIBRARY_PATH' in os.environ:
        if self.mpihome + 'lib' not in os.environ['LD_LIBRARY_PATH']:
          os.environ['LD_LIBRARY_PATH'] = self.mpihome + 'lib:' + self.mpihome + 'lib/openmpi:' + os.environ['LD_LIBRARY_PATH']
      else:
        os.environ['LD_LIBRARY_PATH'] = self.mpihome + 'lib:' + self.mpihome + 'lib/openmpi'
      if 'LD_RUN_PATH' in os.environ:
        if self.mpihome + 'lib/openmpi' not in os.environ['LD_RUN_PATH']:
          os.environ['LD_RUN_PATH'] = self.mpihome + 'lib/openmpi:' + os.environ['LD_RUN_PATH']
      else:
        os.environ['LD_RUN_PATH'] = self.mpihome + 'lib/openmpi'

    if os.path.exists(self.mpiexec) and os.path.exists(self.mpi_har):
      self.parallel = True
      OV.SetVar("Parallel",True)
      if "Tonto" not in self.softwares:
        self.softwares = self.softwares + ";  Tonto"

    else:
      if "Tonto" not in self.softwares:
        self.softwares = self.softwares + ";  Tonto"
      print("-- No MPI implementation found in PATH!\n-- Tonto, ORCA and other software relying on it will only have 1 CPU available!\n")

  def tidy_wfn_jobs_folder(self):
    backup = os.path.join(self.jobs_dir, "backup")
    to_backup = self.jobs_dir
    wfn_job_dir = self.jobs_dir
    if os.path.exists(to_backup):
      _l = 1
      while (os.path.exists(f"{backup}_{_l}")):
        _l += 1
      backup += f"_{_l}"

    Full_HAR = nsa2_get_param('full_HAR')
    run = None
    if Full_HAR:
      run = OV.GetVar('Run_number')
    if os.path.exists(wfn_job_dir):
      files = list(file for file in os.listdir(wfn_job_dir)
            if "backup_" not in file)
      if len(files) != 0:
        os.mkdir(backup)
      for f in files:
        f_work = os.path.join(wfn_job_dir, f)
        f_dest = os.path.join(backup, f)
        if Full_HAR:
          if run is not None and run > 0:
            if self.wfn_code == "Tonto":
              if "restricted" not in f:
                shutil.move(f_work, f_dest)
            elif self.wfn_code == "ORCA" or is_orca_new(self.wfn_code):
              # only the .gbw itself is the next guess: a broken-symmetry run also leaves .gbw_hs, the high-spin orbitals
              if not f.endswith(".gbw"):
                shutil.move(f_work, f_dest)
              else:
                shutil.move(os.path.join(wfn_job_dir, f), os.path.join(wfn_job_dir, self.name + "2.gbw"))
            elif "Gaussian" in self.wfn_code:
              if ".chk" not in f:
                shutil.move(f_work, f_dest)
            elif "ELMOdb" in self.wfn_code:
              if ".wfx" not in f:
                shutil.move(f_work, f_dest)
            elif "pySCF" in self.wfn_code:
              if ".chk" not in f:
                shutil.move(f_work, f_dest)
            else:
              shutil.move(f_work, f_dest)
          else:
            shutil.move(f_work, f_dest)
        else:
          shutil.move(f_work, f_dest)

  def wipe_wfn_jobs_folder(self):
    print(f"Deleting {self.jobs_dir}... ")
    if os.path.exists(self.jobs_dir):
      shutil.rmtree(self.jobs_dir)
    print(" ... done!")

  def _adopt_cuqct_output(self):
    # NoSpherA2 writes experimental.tsc(b), or with -tshb (SALTED, RI fit) the
    # fitted densities instead, which olex2.refine evaluates at any reflection.
    # Only what this run wrote: a <name>.tshb left from an earlier run must not win
    fresh = [ext for ext in (".tshb", ".tscb", ".tsc") if os.path.exists("experimental" + ext)]
    for ext in fresh:
      shutil.move("experimental" + ext, self.name + ext)
    return self.set_tsc_file_with_metadata(self.name + (fresh[0] if fresh else ".tsc"))

  def set_tsc_file_with_metadata(self, filename, origin=None, record=True):
    """
    Set the NoSpherA2 file parameter and store metadata (hash and origin).

    Args:
      filename: The name of the TSC/TSCB file to set
      origin: The software/method that generated this file. If None, taken from
              wfn_code; if the file cannot be found, "externally provided".
      record: write the generator settings and the model fingerprint into the
              file's header (NSA2_ lines). True for a file this run just made;
              the file picker passes False, a user's table is not rewritten.

    The work itself is nsa2_adopt_tsc_file's. It is the one place a table is
    checked, normalised and only then hashed, and the other routes in -- a
    parts merge, fragHAR, the file picker -- reach it too, so a file means the
    same thing however it arrived.
    """
    from utilities import nsa2_adopt_tsc_file, nsa2_settings_header
    if origin is None:
      origin = self.wfn_code if hasattr(self, 'wfn_code') else software()
    settings = nsa2_settings_header(origin) if record else None
    nsa2_adopt_tsc_file(filename, origin, settings=settings)
  def _resolve_active_tscb_path(self):
    tsc_name = str(OV.GetParam('snum.NoSpherA2.file') or '').strip()
    if not tsc_name.lower().endswith('.tscb'):
      return None

    if os.path.isabs(tsc_name):
      if os.path.exists(tsc_name):
        return tsc_name
      return None

    candidate = os.path.join(OV.FilePath(), tsc_name)
    if os.path.exists(candidate):
      return candidate
    return None

  def _get_scatterer_labels(self):
    from cctbx_olex_adapter import OlexCctbxAdapter
    adapter = OlexCctbxAdapter()
    return [str(sc.label) for sc in adapter.xray_structure().scatterers()]

  def _update_active_tscb_hash(self, tscb_path, file_hash=None):
    # Flushes to disk: we have just replaced the .tscb on disk, so the hash that
    # describes it has to be saved with it rather than waiting for the next save.
    try:
      nsa2_refresh_file_hash(tscb_path, file_hash)
    except Exception as error:
      olx.Echo(f"Could not update NoSpherA2 file hash for {os.path.basename(tscb_path)}: {error}", m="warning")

  def _notify_tscb_sync(self, tscb_path, replacements):
    message = f"Updated {os.path.basename(tscb_path)}: renamed {replacements} atom label(s) in active TSCB"
    print(message)
    if OV.HasGUI():
      try:
        gui.get_default_notification(txt=message, txt_col='black_text')
      except Exception as error:
        olx.Echo(f"Could not set GUI notification for TSCB sync: {error}", m="warning")

  def _ensure_active_tscb_matches_model(self):
    tscb_path = self._resolve_active_tscb_path()
    if tscb_path is None:
      return True

    try:
      model_labels = self._get_scatterer_labels()
    except Exception as error:
      olx.Echo(f"Could not read current model labels before using active TSCB: {error}", m="error")
      OV.SetVar('NoSpherA2-Error', 'Active TSCB label read failed')
      return False

    try:
      tscb_labels = read_tscb_scatterer_labels(tscb_path)
    except Exception as error:
      olx.Echo(f"Could not read scatterer labels from active TSCB {os.path.basename(tscb_path)}: {error}", m="error")
      OV.SetVar('NoSpherA2-Error', 'Active TSCB label read failed')
      return False

    if tscb_labels == model_labels:
      return True

    if len(tscb_labels) == len(model_labels):
      self.sync_active_tscb_labels()
      try:
        tscb_labels = read_tscb_scatterer_labels(tscb_path)
      except Exception as error:
        olx.Echo(f"Could not re-read scatterer labels from active TSCB {os.path.basename(tscb_path)} after sync: {error}", m="error")
        OV.SetVar('NoSpherA2-Error', 'Active TSCB verification failed')
        return False
      if tscb_labels == model_labels:
        return True

    olx.Echo("Active .tscb scatterers do not match the current model. "
             "Automatic label synchronisation could not make the active .tscb safe for refinement. "
             "Please recalculate the tsc/tscb file or select the matching table file before refining.", m="error")
    print(f"Model scatterer count: {len(model_labels)}")
    print(f"Active TSCB scatterer count: {len(tscb_labels)}")
    OV.SetVar('NoSpherA2-Error', 'Active TSCB mismatch')
    if OV.HasGUI():
      try:
        olx.Alert(
          "Active TSCB mismatch",
          "The active .tscb file does not match the current model and automatic label synchronisation could not repair it.\n\nPlease recalculate the tsc/tscb file or select the matching table file before refining.",
          "O",
          False,
        )
      except Exception as error:
        olx.Echo(f"Could not show active TSCB mismatch alert: {error}", m="warning")
    return False

  def _sync_active_tscb_for_renamed_labels(self, labels_before):
    tscb_path = self._resolve_active_tscb_path()
    if tscb_path is None:
      return 0

    try:
      if tscb_uses_scatterer_ids(tscb_path):
        # Scatterer identity in an id-based TSCB is keyed by a stable id, independent
        # of the atom label text, so a label rename in the model does not require
        # rewriting the file's scatterer list. If the id list itself ever needs to
        # be resynced (e.g. after the scatterer order changes), that is handled by
        # update_scatterers_in_file in aaff.py, not by this label-rename hook.
        return 0
    except Exception as error:
      olx.Echo(f"Could not determine scatterer storage type in {os.path.basename(tscb_path)}: {error}", m="warning")
      return 0

    try:
      labels_after = self._get_scatterer_labels()
    except Exception as error:
      olx.Echo(f"Could not read scatterer labels after renaming: {error}", m="warning")
      return 0

    if not labels_before or len(labels_before) != len(labels_after):
      try:
        labels_before = read_tscb_scatterer_labels(tscb_path)
      except Exception as error:
        olx.Echo(f"Could not read scatterer labels from active TSCB: {error}", m="warning")
        return 0

    if not labels_before or len(labels_before) != len(labels_after):
      olx.Echo(f"Active TSCB scatterer count does not match current model; skipping label sync ({len(labels_before)} vs {len(labels_after)})", m="warning")
      return 0

    rename_map = {}
    for old_label, new_label in zip(labels_before, labels_after):
      if old_label and new_label and old_label != new_label:
        rename_map[old_label] = new_label

    if not rename_map:
      return 0

    try:
      replacements, file_hash = rewrite_tscb_scatterers(tscb_path, rename_map)
    except Exception as error:
      olx.Echo(f"Failed to rename atoms inside {os.path.basename(tscb_path)}: {error}", m="warning")
      return 0

    if replacements > 0:
      self._update_active_tscb_hash(tscb_path, file_hash)
      self._notify_tscb_sync(tscb_path, replacements)
    return replacements

  def sync_active_tscb_labels(self):
    self._suspend_name_log_sync = True
    try:
      return self._sync_active_tscb_for_renamed_labels(None)
    finally:
      self._suspend_name_log_sync = False

  def _should_sync_after_log_line(self, txt):
    line = str(txt or '').strip().lower()
    if not line:
      return False
    if line.startswith('spy.nosphera2.'):
      return False
    if line.startswith('name '):
      return True
    if line.startswith('match sel'):
      return True
    if line.startswith('label '):
      return True
    return False

  def notify_log_for_tscb_sync(self, txt):
    if self._suspend_name_log_sync:
      return
    if self._resolve_active_tscb_path() is None:
      return
    if not self._should_sync_after_log_line(txt):
      return
    self.sync_active_tscb_labels()

  def diagnose_active_tscb_labels(self):
    tscb_path = self._resolve_active_tscb_path()
    if tscb_path is None:
      olx.Echo("No active .tscb file selected", m="warning")
      return 0

    try:
      model_labels = self._get_scatterer_labels()
    except Exception as error:
      olx.Echo(f"Failed to read current model labels: {error}", m="error")
      return 0

    try:
      tscb_text = read_tscb_scatterer_text(tscb_path)
      tscb_labels = read_tscb_scatterer_labels(tscb_path)
    except Exception as error:
      olx.Echo(f"Failed to read active TSCB labels: {error}", m="error")
      return 0

    print(f"Active TSCB: {tscb_path}")
    print(f"Model scatterer count: {len(model_labels)}")
    print(f"TSCB scatterer count: {len(tscb_labels)}")
    print("Model labels preview:", " ".join(model_labels[:12]))
    print("TSCB labels preview:", " ".join(tscb_labels[:12]))
    print("TSCB scatterer block preview:")
    print(tscb_text[:500])

    mismatch_index = None
    for index, (tscb_label, model_label) in enumerate(zip(tscb_labels, model_labels)):
      if tscb_label != model_label:
        mismatch_index = index
        break

    if mismatch_index is None and len(tscb_labels) == len(model_labels):
      print("No mismatch found in overlapping scatterer labels")
    elif mismatch_index is not None:
      print(f"First mismatch at index {mismatch_index}: TSCB={tscb_labels[mismatch_index]} model={model_labels[mismatch_index]}")

    return len(tscb_labels)

  def notify_modechange_for_tscb_sync(self, mode_change_args):
    mode = str(mode_change_args or '').strip().lower()
    primary_mode = mode.split()[0] if mode else ''

    if self._labels_before_naming_mode is not None and primary_mode != 'name':
      labels_before = self._labels_before_naming_mode
      self._labels_before_naming_mode = None
      self._sync_active_tscb_for_renamed_labels(labels_before)
      return

    if primary_mode != 'name' or self._labels_before_naming_mode is not None:
      return

    if self._resolve_active_tscb_path() is None:
      return

    try:
      self._labels_before_naming_mode = self._get_scatterer_labels()
    except Exception as error:
      olx.Echo(f"Could not capture labels before naming mode: {error}", m="warning")
      self._labels_before_naming_mode = None

  def match_sel_with_tscb_sync(self, suffix='', invert=False):
    labels_before = None
    if self._resolve_active_tscb_path() is not None:
      try:
        labels_before = self._get_scatterer_labels()
      except Exception as error:
        olx.Echo(f"Could not capture labels before match naming: {error}", m="warning")

    cmd = 'match sel'
    suffix = str(suffix or '').strip()
    if suffix:
      cmd += f' -n={suffix}'
    cmd += f' -i={str(invert).lower()}'

    olex.m(cmd)

    if labels_before is not None:
      self._sync_active_tscb_for_renamed_labels(labels_before)

  # absolute: the working directory is not always the structure's folder (olex2c, a CIF refined in place)
  @property
  def jobs_dir(self):
    return os.path.join(OV.FilePath(), "olex2", "Wfn_job")

  @property
  def history_dir(self):
    return os.path.join(OV.FilePath(), "olex2", "NoSpherA2_history")

  def launch(self) -> bool:
    # timed for olex2/<name>_calculation_log.txt; a launch outside a refinement is an entry of its own
    from NoSpherA2 import calc_log
    source = str(software())
    t0 = time.time()
    ok = False
    self._archived = []
    olx.User(OV.FilePath())   # the tables and part files below are written relative to it
    try:
      ok = self._launch()
      return ok
    finally:
      if not ok:
        self._restore_archived()
      try:
        calc_log.table_done(source, ok, time.time() - t0)
      except Exception as e:
        print("Calculation log: %s" % e)

  def _restore_archived(self):
    """A run that failed leaves the structure without the table it refines with:
    _launch moved it to the history first. Copy back what it moved (the history
    keeps its copy), unless the run has already written that file anew."""
    restored = []
    for src, dst in getattr(self, '_archived', []):
      if os.path.exists(dst) or not os.path.exists(src):
        continue
      try:
        shutil.copy2(src, dst)
        restored.append(os.path.basename(dst))
      except OSError as e:
        print("NoSpherA2: could not restore %s from the history: %s" % (dst, e))
    if restored:
      print("NoSpherA2 failed: restored the previous %s from %s"
            % (", ".join(restored), os.path.dirname(getattr(self, '_archived')[0][0])))

  def _launch(self) -> bool:
    OV.SetVar('NoSpherA2-Error',"None")
    # a Break / Ctrl+# / Stop from before this job is still set (nothing was running to consume it) and the first
    # wait loop killed NoSpherA2 on it: "Partitioning aborted by INTERRUPT before log creation!"
    OV.SetVar("stop_current_process", False)
    consume_interrupt_request(0)
    wfn_code = software()
    self.wfn_code = wfn_code
    self.name = olx.FileName()
    basis_name = nsa2_get_param('basis_name')
    basis = basis_name.lower() if isinstance(basis_name, str) else ''
    update = not (".tsc" in wfn_code or ".tshb" in wfn_code)
    experimental_SF = nsa2_get_param('NoSpherA2_SF')
    
    #if not self._ensure_active_tscb_matches_model():
    #  return False
    
    if "Please S" in wfn_code and update:
      olx.Alert("No tsc generator selected",\
"""Error: No generator for tsc files selected.
Please select one of the generators from the drop-down menu.""", "O", False)
      OV.SetVar('NoSpherA2-Error',"TSC Generator unselected")
      return False
    if wfn_code == "SALTED" and not str(nsa2_get_param('selected_salted_model') or '').strip():
      message = ("No SALTED model is selected.\n\n"
                 "Select a SALTED model in the SALTED settings before calculating "
                 "the TSC file.")
      olx.Echo(message.replace("\n", " "), m="error")
      olx.Alert("SALTED model required", message, "O", False)
      OV.SetVar('NoSpherA2-Error', "No SALTED model selected")
      return False
    if wfn_code == "SALTED" and not salted_models.ensure_model(nsa2_get_param('selected_salted_model')):
      OV.SetVar('NoSpherA2-Error', "SALTED model not installed")
      return False
    os.makedirs(self.jobs_dir, exist_ok=True)
    os.makedirs(self.history_dir, exist_ok=True)

    if not update:
      return True
    from tsc_scatterer_resync import coincident_atoms, coincident_atoms_message
    pairs, mixed = coincident_atoms(olexex.OlexRefinementModel()._atoms)
    if mixed:
      print(coincident_atoms_message(mixed, abort=False))
      olx.Echo(coincident_atoms_message(mixed, abort=False).split("\n")[1], m="warning")
    if pairs:
      olx.Echo(coincident_atoms_message(pairs), m="error")
      OV.SetVar('NoSpherA2-Error', "Coincident atoms")
      return False
    if self.NoSpherA2 == "":
      olx.Echo("Could not locate usable NoSpherA2 executable", m="error")
      return False
    # the default source was never picked in the combo, so change_tsc_generator did not set this
    if wfn_code != OV.GetParam('user.NoSpherA2.discamb_exe') and wfn_code != "Thakkar IAM":
      set_unset_multiplicity()

    # This checks ne multiplicity and Number of electrons
    if (wfn_code != OV.GetParam('user.NoSpherA2.discamb_exe')) \
        and (wfn_code != "Thakkar IAM") \
        and (olx.xf.latt.IsGrown() != 'true') \
        and not is_disordered() \
        and (wfn_code != "SALTED")\
        and (wfn_code != "pTB")\
        and (wfn_code != "xTB"):
      ne, model = calculate_number_of_electrons()
      # Elements with their own basis under Adv. Basis (ORCA, fragHAR) are not
      # checked against the main basis; a heavy element without one still is.
      overridden = set()
      if nsa2_get_param('basis_adv') and ("ORCA" in wfn_code or wfn_code == "fragHAR"):
        try:
          overridden = set(basis_set_api.parse_basis_overrides(nsa2_get_param('basis_adv_string') or ''))
        except ValueError:
          pass  # a malformed string is reported when the ORCA input is written
      heavy = False
      for sc in model._atoms:
        if sc['type'] == 'Q':
          continue
        Z = ELEMENTS_BY_SYMBOL.get(sc['type'], 0)
        if Z > 36 and Z not in overridden:
          heavy = True
      # During an HTML refresh the basis combo can briefly provide an empty
      # value.  For a heavy-atom structure recover the first compatible Jorge
      # basis instead of treating that transient state as an invalid choice.
      # Do not replace a non-empty user selection: that still receives the
      # normal validation error below.
      if heavy and not basis:
        recovered_basis = self.get_heavy_atom_basis(model._atoms)
        if recovered_basis:
          nsa2_set_param('basis_name', recovered_basis)
          basis = recovered_basis.lower()
          print("Recovered empty basis-set selection as %s for heavy atoms." % recovered_basis)
          if OV.HasGUI():
            OV.UpdateHtml()
        else:
          olx.Echo("Atoms with Z > 36 require a Jorge, ECP or x2c basis set; no compatible installed basis was found.", m="error")
          OV.SetVar('NoSpherA2-Error', "Heavy Atom but no heavy atom basis set!")
          return False
      if heavy and ("x2c" not in basis) and ("jorge" not in basis) and ("ecp" not in basis) \
        and ("sto" not in basis) and ("3-21" not in basis) \
        and not (wfn_code == "OCC" and basis.startswith("def2") and "mtzvpp" not in basis):
        # occ's def2 json files carry the def2 ECPs; NoSpherA2 reads the core counts from the wavefunction
        print("Atoms with Z > 36 require jorge, ECP or x2c basis sets!")
        OV.SetVar('NoSpherA2-Error', "Heavy Atom but no heavy atom basis set!")
        return False
      mult = int(nsa2_get_param('multiplicity'))
      if (ne % 2 == 0) and (mult % 2 == 0):
        print ("Error! Multiplicity and number of electrons is even. This is impossible!\n")
        OV.SetVar('NoSpherA2-Error',"Multiplicity")
        return False
      elif (ne % 2 == 1) and (mult % 2 == 1):
        print ("Error! Multiplicity and number of electrons is uneven. This is impossible!\n")
        OV.SetVar('NoSpherA2-Error',"Multiplicity")
        return False
      if (wfn_code == "ELMOdb") and (mult > 1):
        print ("Error! Multiplicity is not 1. This is currently not supported in ELMOdb. Consider using QM/ELMO instead!\n")
        OV.SetVar('NoSpherA2-Error',"Multiplicity")
        return False

    # Now check whether and do some history file handlings
    tsc_exists = False
    has_backup_candidates = False
    f_time = None
    if not nsa2_get_param('no_backup'):
      backup_endings = [".wfn", ".wfx", ".molden", ".gbw", ".fchk", ".owf.fchk", ".ffn", ".xtb", ".tscb", ".tshb", ".tsc", ".wfnlog"]
      for file in os.listdir(OV.FilePath()):
        full_file = os.path.join(OV.FilePath(), file)
        if any(file.endswith(x) for x in backup_endings):
          has_backup_candidates = True
          m_time = os.path.getmtime(full_file)
          if f_time is None or m_time > f_time:
            f_time = m_time
        if file.endswith(".tsc"):
          tsc_exists = True
          f_time = os.path.getmtime(full_file)
        if file.endswith((".tscb", ".tshb")):
          tsc_exists = True
          f_time = os.path.getmtime(full_file)

      source_is_wavefunction_file = any(x in wfn_code for x in [".wfn", ".wfx", ".molden", ".gbw", ".fchk", ".owf.fchk", ".ffn", ".xtb"])
      archive_for_tonto = wfn_code == "Tonto" and has_backup_candidates
      archive_for_others = tsc_exists and not source_is_wavefunction_file

      if (archive_for_tonto or archive_for_others) and f_time is not None:
        import datetime
        timestamp_dir = os.path.join(self.history_dir,olx.FileName() + "_" + datetime.datetime.fromtimestamp(f_time).strftime('%Y-%m-%d_%H-%M-%S'))
        if not os.path.exists(timestamp_dir):
          os.mkdir(timestamp_dir)
        for file in os.listdir(OV.FilePath()):
          if any(file.endswith(x) for x in backup_endings):
            dst = os.path.join(timestamp_dir, file)
            shutil.move(os.path.join(OV.FilePath(),file), dst)
            # launch() copies it back if this run fails
            self._archived.append((dst, os.path.join(OV.FilePath(), file)))

    parts = OV.ListParts()
    if parts is not None:
      parts = list(parts)

    nr_parts = None
    groups = None
    if not parts:
      nr_parts = 1
      groups = [-1000]
    elif len(parts) > 1:
      olx.Kill("$Q")
      cif = False
      if wfn_code == "Tonto":
        cif = True
      elif wfn_code == OV.GetParam('user.NoSpherA2.discamb_exe'):
        cif = True
      parts, groups = deal_with_parts()
      if parts is None:
        OV.SetVar('NoSpherA2-Error', 'Invalid Disorder_Groups')
        return False
      nr_parts = len(parts)
    elif len(parts) == 1:
      # PART 0 is implicit in a SHELX/Olex structure.  Keep it alongside the
      # one explicit PART (for example PART -1) so a single-part disorder is
      # passed to NoSpherA2 as both groups.
      nr_parts = 1
      groups = [0] + list(parts)
    else:
      #WTF?!
      raise NameError("Could not determine the number of disorder parts!\nThis is an undefined case, please rech out to the Olex2 team to explain this model.")
      

    if nr_parts > 1:
      wfn_files = []
      wfn_parts = []  # the PART number each wavefunction in wfn_files belongs to
      need_to_combine = False
      need_to_partition = False
      if ".wfn" in wfn_code or ".wfx" in wfn_code or ".gbw" in wfn_code or ".fchk" in wfn_code or ".molden" in wfn_code or ".ffn" in wfn_code or ".xtb" in wfn_code:
        print("Calculation from wavefunction file with disorder not possible, sorry!\n")
        return False
      groups_counter = 0
      # Check if job folder already exists and (if needed) make the backup folders
      self.tidy_wfn_jobs_folder()
      olex.m("CifCreate_4NoSpherA2")
      shutil.move(os.path.join(olx.FilePath(), self.name + ".cif_NoSpherA2"), os.path.join(self.jobs_dir, self.name + ".cif"))
      if wfn_code == "fragHAR":
        # Special case for fragHAR, which will handle the CIF and partitioning itself.
        try:
          self.wfn(folder=self.jobs_dir, xyz=False)
          return True
        except NameError as error:
          print ("Aborted due to: ",error)
          OV.SetVar('NoSpherA2-Error',error)
          return False
      for i in range(nr_parts):
        if parts[i] == 0:
          groups_counter+=1
          continue
        wfn_job_dir = os.path.join(self.jobs_dir, "Part_%d" % parts[i])
        if wfn_code.lower().endswith(".fchk"):
          raise NameError('Disorder is not possible with precalculated fchks!')
        try:
          os.mkdir(wfn_job_dir)
        except FileExistsError:
          # If the folder already exists, we will just use it
          print("Folder %s already exists, using it." % wfn_job_dir)
        except Exception as error:
          print ("Aborted due to: ",error)
          OV.SetVar('NoSpherA2-Error',error)
          return False
        atom_loop_reached = False
        out_cif = open(os.path.join(wfn_job_dir, "%s.cif" % (OV.ModelSrc())), "w")
        with open(os.path.join(self.jobs_dir, "%s.cif" % (OV.ModelSrc())), "r") as incif:
          for line in incif:
            if "_atom_site_disorder_group" in line:
              atom_loop_reached = True
              out_cif.write(line)
            elif atom_loop_reached:
              if line != '\n':
                temp = line.split(' ')
                if (temp[11].replace('\n','') in groups[i-groups_counter]) or (temp[11]==".\n"):
                  out_cif.write("%s %s %s %s %s %s %s %s 1 . 1 .\n" %(temp[0], temp[1], temp[2], temp[3], temp[4], temp[5], temp[6], temp[7]))
              else:
                atom_loop_reached = False
                out_cif.write('\n')
            else:
              out_cif.write(line)

        out_cif.close()
        if wfn_code == OV.GetParam('user.NoSpherA2.discamb_exe'):
          #DISCMAB is used
          discamb(os.path.join(OV.FilePath(), wfn_job_dir), self.name, self.discamb_exe)
          shutil.copy(os.path.join(wfn_job_dir, self.name + ".tsc"), self.name + "_part_" + str(parts[i]) + ".tsc")
          shutil.copy(os.path.join(wfn_job_dir, "discambMATTS2tsc.log"), os.path.join(self.jobs_dir, "discamb2tsc.log"))
          need_to_combine = True
        elif wfn_code == "XHARPy":
          try:
            self.xharpy_adapter.calculate_tsc_cli(os.path.join(wfn_job_dir, "%s.cif" % (OV.ModelSrc())))
            shutil.copy(f"{self.name}.tsc", os.path.join(wfn_job_dir, self.name + ".tsc"))
            shutil.move(f"{self.name}.tsc", os.path.join(OV.FilePath(), self.name + "_part_" + str(parts[i]) + ".tsc"))
          except Exception as error:
            print ("Aborted due to: ",error)
            OV.SetVar('NoSpherA2-Error',error)
            return False
          need_to_combine = True
        elif wfn_code == "Hybrid":
          # We are in Hybrid mode
          hybrid_part_wfn_code = nsa2_get_param("Hybrid.software_Part%d"%(parts[i]))
          # the part combos are built from the source list, whose entries carry
          # two leading spaces (hybrid_GUI compares against "  " + exe)
          if hybrid_part_wfn_code.strip() == OV.GetParam('user.NoSpherA2.discamb_exe'):
            groups.pop(i-groups_counter)
            groups_counter+=1
            discamb(os.path.join(OV.FilePath(), wfn_job_dir), self.name, self.discamb_exe)
            shutil.copy(os.path.join(wfn_job_dir, self.name + ".tsc"), self.name + "_part_" + str(parts[i]) + ".tsc")
            shutil.copy(os.path.join(wfn_job_dir, "discambMATTS2tsc.log"), os.path.join(self.jobs_dir, "discamb2tsc.log"))
            need_to_combine = True
          else:
            need_to_partition = True
            shutil.move("%s_part_%s.xyz" % (self.name, parts[i]), os.path.join(wfn_job_dir, "%s.xyz" % (self.name)))
            try:
              self.wfn(folder=wfn_job_dir, xyz=False, part=parts[i])
            except NameError as error:
              print ("Aborted due to: ",error)
              OV.SetVar('NoSpherA2-Error',error)
              return False
            path_base = os.path.join(OV.FilePath(), wfn_job_dir, self.name)
            if hybrid_part_wfn_code == "Thakkar IAM":
              wfn_fn = path_base + ".xyz"
              try:
                shutil.copy(os.path.join(wfn_job_dir, "%s.xyz" % (self.name)), "%s.xyz" % self.name)
              except Exception as error:
                print ("Aborted due to: ",error)
                pass
            elif hybrid_part_wfn_code == "OCC":
              wfn_fn = path_base + ".toml"
              if not os.path.exists(wfn_fn):
                olx.Echo("No OCC .toml found for part %d" % parts[i], m="error")
                return False
              wfn_files.append(wfn_fn)
              wfn_parts.append(parts[i])
              continue
            wfn_fn = self._copy_first_part_output_from_job_dir(os.path.join(OV.FilePath(), wfn_job_dir), parts[i])
            if wfn_fn is None:
              return False
            wfn_files.append(wfn_fn)
            wfn_parts.append(parts[i])
        else:
          # Neither Hybrid nor DISCAMB are used, so ORCA; g16; pySCF etc
          need_to_partition = True
          if wfn_code != "Tonto":
            shutil.move("%s_part_%s.xyz" % (self.name, parts[i]), os.path.join(wfn_job_dir, "%s.xyz" % (self.name)))
            if wfn_code == "ELMOdb":
              mutation = nsa2_get_param('ELMOdb.mutation')
              pdb_name = job.name + ".pdb"
              if mutation:
                pdb_name += "_mut" + str(parts[i])
              if os.path.exists(os.path.join(OV.FilePath(), pdb_name)):
                shutil.copy(os.path.join(OV.FilePath(), pdb_name), os.path.join(wfn_job_dir, self.name + ".pdb"))
              else:
                OV.SetVar('NoSpherA2-Error',"ELMOdb")
                if mutation:
                  raise NameError('No pdb_name file available for mutation!')
                else:
                  raise NameError('No pdb file available! Make sure the name of the pdb file is the same as the name of your ins file!')
            nsa2_set_param('fchk_file', self.name + ".fchk")
            try:
              self.wfn(folder=wfn_job_dir, xyz=False, part=parts[i])  # Produces Fchk file in all cases that are not fchk or tonto directly
            except NameError as error:
              print ("Aborted due to: ",error)
              OV.SetVar('NoSpherA2-Error',error)
              return False
          if (not experimental_SF) or wfn_code == "Tonto":
            job = Job(self, self.name)
            try:
              job.launch(wfn_job_dir)
            except NameError as error:
              print ("Aborted due to: ", error)
              OV.SetVar('NoSpherA2-Error',error)
              return False
            if 'Error in' in open(os.path.join(job.full_dir, job.name+".err")).read():
              OV.SetVar('NoSpherA2-Error', "StructureFactor")
              return False
            if OV.HasGUI():
              OV.UpdateHtml()
            shutil.copy(os.path.join(job.full_dir, self.name + ".tsc"), self.name + "_part_" + str(parts[i]) + ".tsc")
          elif wfn_code == "Thakkar IAM" or wfn_code == "SALTED":
            wfn_fn = os.path.join(OV.FilePath(), wfn_job_dir, self.name + ".xyz")
          else:
            path_base = os.path.join(OV.FilePath(), wfn_job_dir, self.name)
            wfn_fn = self._select_partition_input_file(path_base, wfn_code)
            if wfn_fn is None:
              if wfn_code == "OCC":
                olx.Echo("No OCC .toml found for part %d" % parts[i], m="error")
              return False
          wfn_files.append(wfn_fn)
          wfn_parts.append(parts[i])
          self._suffix_part_outputs_in_cwd(parts[i])

      # End of loop over parts
      if need_to_partition:
        cif_fn = os.path.join(self.jobs_dir, self.name + ".cif")
        #hkl_fn = os.path.join(self.jobs_dir, self.name + ".hkl")
        cuqct_tsc(wfn_files, cif_fn, groups, parts=wfn_parts, tshb=not need_to_combine)
        if os.path.exists("experimental.tsc"):
          shutil.move("experimental.tsc", self.name + ".tsc")
        if os.path.exists("experimental.tscb"):
          shutil.move("experimental.tscb", self.name + ".tscb")
        # the fitted densities themselves, when asked for (-tshb): olex2.refine
        # evaluates them at any reflection, so they replace the table
        use_tshb = os.path.exists("experimental.tshb") and not need_to_combine
        if use_tshb:
          shutil.move("experimental.tshb", self.name + ".tshb")
        # With a discambMATTS part still to be merged in, this table is an
        # intermediate: adopting it now would rewrite its label columns as
        # scatterer ids, and -merge then refuses it next to discamb's label
        # table ("mixed labels and IDs"). combine_tscs adopts the merged one.
        if not need_to_combine:
          if use_tshb:
            self.set_tsc_file_with_metadata(self.name + ".tshb")
          elif os.path.exists(self.name + ".tscb"):
            self.set_tsc_file_with_metadata(self.name + ".tscb")
          else:
            self.set_tsc_file_with_metadata(self.name + ".tsc")
      if need_to_combine:
        #Too lazy to properly do it...
        if os.path.exists(self.name + ".tsc"):
          shutil.move(self.name + ".tsc", self.name + "_part_999.tsc")
        if os.path.exists(self.name + ".tscb"):
          shutil.move(self.name + ".tscb", self.name + "_part_999.tscb")
        combine_tscs()

    else:
      # Check if job folder already exists and (if needed) make the backup folders
      self.tidy_wfn_jobs_folder()

      olex.m("CifCreate_4NoSpherA2")
      shutil.move(os.path.join(olx.FilePath(), self.name + ".cif_NoSpherA2"),os.path.join(self.jobs_dir, self.name + ".cif"))
      # Make a wavefunction (in case of tonto wfn code and tonto tsc file do it at the same time)

      if wfn_code == OV.GetParam('user.NoSpherA2.discamb_exe'):
        cif = str(os.path.join(self.jobs_dir, self.name + ".cif"))
        olx.File(cif)
        discamb(os.path.join(OV.FilePath(), self.jobs_dir), self.name, self.discamb_exe)
        shutil.copy(os.path.join(OV.FilePath(), self.jobs_dir, self.name + ".tsc"), self.name + ".tsc")
        self.set_tsc_file_with_metadata(self.name + ".tsc", "DISCAMB")
      elif wfn_code == "XHARPy":
          self.xharpy_adapter.calculate_tsc_cli(f"{os.path.join(self.jobs_dir, self.name)}.cif")
          self.set_tsc_file_with_metadata(self.name + ".tsc", "XHARPy")
      else:
        if wfn_code.lower().endswith(".wfn") or wfn_code.lower().endswith(".wfx") or \
           wfn_code.lower().endswith(".molden") or wfn_code.lower().endswith(".gbw") or \
           wfn_code.lower().endswith(".ffn") or wfn_code.lower().endswith(".xtb"):
          pass
        elif wfn_code == "Tonto":
          job = Job(self, self.name)
          success = True
          try:
            job.launch()
          except NameError as error:
            olx.Echo("Aborted due to: %s" % error, m="error")
            success = False
          if not success:
            OV.SetVar('NoSpherA2-Error',"Tonto")
            return False

          ffn_in_job = os.path.join(job.full_dir, job.name + ".ffn")
          if not os.path.exists(ffn_in_job):
            OV.SetVar('NoSpherA2-Error',"Tonto")
            raise NameError("Tonto finished but no .ffn file found in job folder")
          ffn_in_main = os.path.join(OV.FilePath(), job.name + ".ffn")
          shutil.copy(ffn_in_job, ffn_in_main)

          if OV.HasGUI():
            OV.UpdateHtml()
          if not experimental_SF:
            tsc_in_job = os.path.join(job.full_dir, job.name + ".tsc")
            if not os.path.exists(tsc_in_job):
              OV.SetVar('NoSpherA2-Error',"StructureFactor")
              raise NameError("Tonto finished but no .tsc file found in job folder")
            shutil.copy(tsc_in_job, job.name+".tsc")
            self.set_tsc_file_with_metadata(job.name+".tsc", "Tonto")
        else:
          if wfn_code == "ELMOdb":
            # copy the pdb
            if os.path.exists(os.path.join(OV.FilePath(), self.name + ".pdb")):
              shutil.copy(os.path.join(OV.FilePath(), self.name + ".pdb"), os.path.join(self.jobs_dir, self.name + ".pdb"))
            else:
              OV.SetVar('NoSpherA2-Error',"ELMOdb")
              raise NameError('No pdb file available! Make sure the name of the pdb file is the same as the name of your ins file!')
          try:
            self.wfn(folder=self.jobs_dir) # Produces Fchk file in all cases that are not fchk or tonto directly
          except NameError as error:
            olx.Echo("Aborted due to: %s" % error, m="error")
            OV.SetVar('NoSpherA2-Error',error)
            return False

        # make the tsc file

        if experimental_SF:
          if wfn_code != "fragHAR" and wfn_code != "SALTED":
            path_base = os.path.join(self.jobs_dir, self.name)
            if wfn_code.lower().endswith(".wfn") or wfn_code.lower().endswith(".wfx") or \
               wfn_code.lower().endswith(".molden") or wfn_code.lower().endswith(".gbw") or \
               wfn_code.lower().endswith(".ffn") or wfn_code.lower().endswith(".xtb"):
              wfn_fn = wfn_code
            else:
              endings = [".fchk", ".wfn", ".ffn", ".wfx", ".molden", ".xtb"]
              if is_orca_new():
                endings.append(".gbw")
              if wfn_code == "Thakkar IAM":
                wfn_fn = path_base + ".xyz"
              elif wfn_code == "OCC":
                wfn_fn = path_base + ".toml"
              elif not any(os.path.exists(path_base + x) for x in endings):
                olx.Echo("No useful wavefunction found!", m="error")
                return False
              else:
                for e in endings:
                  if os.path.exists(path_base + e):
                    wfn_fn = path_base + e
            #hkl_fn = path_base + ".hkl"
            cif_fn = path_base + ".cif"
            cuqct_tsc(wfn_fn, cif_fn, groups)
            self._adopt_cuqct_output()

          elif wfn_code == "SALTED":
            path_base = os.path.join(self.jobs_dir, self.name)
            cif_fn = path_base + ".cif"
            wfn_fn = path_base + ".xyz"
            cuqct_tsc(wfn_fn, cif_fn, groups)
            self._adopt_cuqct_output()

        elif wfn_code != "Tonto":
          job = Job(self, self.name)
          success = True
          try:
            job.launch()
          except NameError as error:
            olx.Echo("Aborted due to: %s" % error, m="error")
            success = False
          if 'Error in' in open(os.path.join(job.full_dir, job.name+".err")).read():
            success = False
            with open(os.path.join(job.full_dir, job.name+".err")) as file:
              for i in file.readlines():
                if 'Error in' in i:
                  print(i)
            OV.SetVar('NoSpherA2-Error',"StructureFactor")
            return False
          if not success:
            OV.SetVar('NoSpherA2-Error',"Tonto")
            return False
          if OV.HasGUI():
            OV.UpdateHtml()
          shutil.copy(os.path.join(job.full_dir, job.name+".tsc"),job.name+".tsc")
          self.set_tsc_file_with_metadata(job.name+".tsc", "Tonto")
    # add_info_to_tsc()
    if not nsa2_get_param('full_HAR'):
      fn = str(nsa2_get_param('file'))
      # Keep source in the same display format as dropdown entries.
      nsa2_set_param('source', "  " + fn)

    return True

  def wfn(self, folder='', xyz=True, part=0):
    if not self.basis_list_str:
      olx.Echo("Could not locate usable HARt executable", m="error")
      return
    soft = software()
    wfn_object = Wfn_Job.wfn_Job(self, olx.FileName(), folder, soft)
    if soft == "fragHAR":
      from .fragHAR import run_frag_HAR_wfn
      main_folder = OV.FilePath()
      fn = olx.FileName()
      res_file = os.path.join(main_folder, fn + ".res")
      cif_file = os.path.join(folder, fn + ".cif")
      qS_file = os.path.join(main_folder, fn + ".qS")
      run_frag_HAR_wfn(res_file, cif_file, qS_file, wfn_object, part)
      return
    elif soft == "Hybrid":
      software_part = nsa2_get_param("Hybrid.software_Part%d" % part)
      basis_part = nsa2_get_param("Hybrid.basis_name_Part%d" % part)
      method_part = nsa2_get_param("Hybrid.method_Part%d" % part)
      relativistc = nsa2_get_param("Hybrid.Relativistic_Part%d" % part)
      charge = nsa2_get_param("Hybrid.charge_Part%d" % part)
      mult = nsa2_get_param("Hybrid.multiplicity_Part%d" % part)
      conv = nsa2_get_param("Hybrid.ORCA_SCF_Conv_Part%d" % part)
      strategy = nsa2_get_param("Hybrid.ORCA_SCF_Strategy_Part%d" % part)
      damping = nsa2_get_param("Hybrid.pySCF_Damping_Part%d" % part)
      wfn_object.software = software_part.lstrip()
      if wfn_object.software == "ELMOdb":
        print("ELMO not yet fully implemented for Hybrid!!! Sorry!!")
        return False
      elif wfn_object.software == "Psi4":
        print("Psi4 not yet fully implemented for Hybrid!!! Sorry!!")
        return False
      elif wfn_object.software == "Thakkar IAM":
        print("Thakkar IAM does not require wavefunction calculation, skipping to tsc generation!")
        return True
      elif wfn_object.software == "SALTED":
        print("SALTED does not require wavefunction calculation, skipping to tsc generation!")
        return True
      wfn_object.write_input(xyz, basis_part, method_part, relativistc, charge, mult, strategy, conv, part, damping)
    else:
      wfn_object.write_input(xyz)
    if soft != "Thakkar IAM" and soft != "SALTED" and soft != "OCC":
      try:
        wfn_object.run(part)
      except NameError as error:
        olx.Echo("The following error occurred during the QM calculation: %s" % error, m="error")
        OV.SetVar('NoSpherA2-Error',error)
        raise NameError('Unsuccesfull Wavefunction Calculation!')

  def setup_NoSpherA2(self):
    self.NoSpherA2 = self.setup_software(None, "NoSpherA2")
    print("-- NoSpherA2 executable is:", self.NoSpherA2)
    if self.NoSpherA2 == "" or self.NoSpherA2 is None:
      print ("-- ERROR!!!! No NoSpherA2 executable found! THIS WILL NOT WORK!")
      OV.SetVar('NoSpherA2-Error',"None")
      raise NameError('No NoSpherA2 Executable')
    self.softwares += ";  Thakkar IAM"
    OV.SetVar("NoSpherA2", self.NoSpherA2)

  def setup_pyscf(self):
    try:
      self.pyscf_adapter = pyscf.pyscf(self.WSLAdapter, self.conda_adapter)
      self.pyscf_adapter.conda_adapter.set_conda_env_name('pyscf')
      self.softwares += ";  pySCF" if "pySCF" not in self.softwares else ""
    except Exception as e:
      print("-- Error setting up pySCF:", e)
      self.pyscf_adapter = None
      if "Get pySCF" not in self.softwares:
        self.softwares += ";  Get pySCF"

  def setup_psi4(self):
    try:
      self.psi4_adapter = psi4.psi4(self.WSLAdapter, self.conda_adapter)
      self.psi4_adapter.conda_adapter.set_conda_env_name('psi4')
      self.softwares += ";  Psi4" if "Psi4" not in self.softwares else ""
    except Exception as e:
      print("-- Error setting up Psi4:", e)
      self.psi4_adapter = None
      if "Get Psi4" not in self.softwares:
        self.softwares += ";  Get Psi4"

  def setup_elmodb(self):
    self.elmodb_exe = self.setup_software("ELMOdb", "elmodb")
    self.elmodb_lib = ""
    lib_name = "LIBRARIES_AND_BASIS-SETS/"
    self.elmodb_lib_name = lib_name
    _ = os.path.join(self.p_path, "%s" %lib_name)
    if os.path.exists(_):
      self.elmodb_lib = _
    else:
      self.elmodb_lib = olx.file.Which("%s" % lib_name)

  def setup_software(self, name, exe_pre:str, get = False):
    # Determine platform-specific executable name
    exe_name = exe_pre + (".exe" if sys.platform.startswith("win") else "")
    # search PATH
    exe_path = olx.file.Which(exe_name, current_dir=False)
    # Update software list if requested and executable exists
    if name and exe_path:
        if name not in self.softwares:
            self.softwares = f"{self.softwares};  {name}" if self.softwares else "  " + name
    elif get and not exe_path:  # olx.file.Which returns "" when nothing is found
        # If the executable is not found, add the "Get" to the software list
        if "  Get " + name not in self.softwares:
            self.softwares = f"{self.softwares};  Get {name}"

    return exe_path or ""

  def setup_orca_executables(self):
    # One resolver, and then the binary it found. shutil.which and
    # olx.file.Which search in different orders, and 'orca' handed to
    # subprocess is resolved a third time by the OS - with two installations
    # on PATH that is three answers, so the version reported could belong to a
    # different executable from the one the job runs.
    self.orca_exe = olx.file.Which(
      "orca" + (".exe" if sys.platform.startswith("win") else ""),
      current_dir=False)
    if self.orca_exe and os.path.exists(self.orca_exe):
      try:
        import subprocess
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        p = subprocess.run([self.orca_exe, '-v'], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=creationflags)
        if "Version" not in p.stdout:
          print("-- Could not detect ORCA version from output")
        else:
          idx = p.stdout.index("Version")
          result = p.stdout[idx:idx + 50].split("\n")[0].split()[1]
          parts = result.split(".")
          major = parts[0]
          minor = parts[1] if len(parts) > 1 else "0"
          OV.SetParam("NoSpherA2.ORCA_Version", major)
          OV.SetParam("NoSpherA2.ORCA_Version_Minor", minor)
      except Exception as e:
        print("-- Failed to evaluate ORCA version", e)
      Orca_Vers = OV.GetParam('NoSpherA2.ORCA_Version')
      Orca_Vers_Minor = OV.GetParam('NoSpherA2.ORCA_Version_Minor')
      if "ORCA" not in self.softwares:
        if Orca_Vers == "4":
          orca_string = "ORCA"
        elif Orca_Vers == "5":
          orca_string = "ORCA 5.0"
        else:
          orca_string = f"ORCA {Orca_Vers}.{Orca_Vers_Minor}"
        self.softwares = self.softwares + ";  " + orca_string
    else:
      self.softwares = f"{self.softwares};  Get ORCA"

  def setup_xtb_executables(self):
    self.xtb_exe = self.setup_software("xTB", "xtb", True)

  def setup_occ_executables(self):
    # OCC is compiled into NoSpherA2 and is the default source
    if "OCC" in [x.strip() for x in self.softwares.split(";")]:   # called again from the GUI, keep one entry
      return
    self.softwares = f"{self.softwares};  OCC" if self.softwares else "  OCC"

  def setup_ptb_executables(self):
    self.ptb_exe = self.setup_software("pTB", "ptb")

  def setup_discamb(self):
    self.discamb_exe = self.setup_software(OV.GetParam('user.NoSpherA2.discamb_exe'), OV.GetParam('user.NoSpherA2.discamb_exe'))
    if not os.path.exists(self.discamb_exe):
      # get=True appends "  Get discambMATTS" when the exe is not found
      self.discamb_exe = self.setup_software("discambMATTS", "discambMATTS2tsc", True)

  def setup_xharpy(self):
    try:
      self.xharpy_adapter = xharpy.xharpy(g_WSLAdapter=self.WSLAdapter, g_CondaAdapter=self.conda_adapter)
      self.xharpy_adapter.conda_adapter.set_conda_env_name('xharpy')
      self.softwares += ";  XHARPy" if "XHARPy" not in self.softwares else ""
    except Exception as e:
      print("-- XHARPy setup failed:", e)
      self.xharpy_adapter = None
      self.softwares += ";  Get XHARPy" if "Get XHARPy" not in self.softwares else ""

  def get_distro_list(self):
    list = self.WSLAdapter.get_wsl_distro_list()
    cleaned_list = ["Select Distro to use<-None"]
    for item in list:
      cleaned_item = item.strip().replace('\00','')
      if cleaned_item:
        cleaned_item = cleaned_item.replace("(",'').replace(")",'').replace("* ",'').strip()
        if cleaned_item != "":
          cleaned_list.append(cleaned_item)
    return ";".join(cleaned_list)

  def getBasisListStr(self, source=None):
    # source: whose list, the selected one by default; XCW asks for NoSpherA2's own
    source = source or software()
    if self.basis_list_str is None:
      return "No Basis Sets found!"
    if "OCC" in source:
      return self.OCC_basis_list_str
    BL = self.basis_list_str.split(";")
    model = olexex.OlexRefinementModel()
    max_Z = 1
    for sc in model._atoms:
      ec = ELEMENTS_BY_SYMBOL.get(sc['type'], 0)
      if ec > max_Z:
        max_Z = ec
    final_string = ""
    for basis in BL:
      if nsa2_get_param("basis_adv"):
        final_string += basis + ";"
      elif self.check_for_atom_in_basis_set(basis, model._atoms):
        final_string += basis + ";"
    if source in ("ORCA", "fragHAR", "Hybrid") or is_orca_new(source):
      if max_Z <= 86 and max_Z > 36:
        return final_string + ";ECP-def2-SVP;ECP-def2-TZVP;ECP-def2-TZVPP;ECP-def2-QZVP;ECP-def2-QZVPP"
    return final_string

  def disable_relativistics(self):
    basis_name = nsa2_get_param('basis_name') or ''
    basis_name = basis_name.lower()
    if "dkh" in basis_name:
      return False
    if "x2c" in basis_name:
      return False
    else:
      return True

  def getCPUListStr(self):
    soft = software()
    import multiprocessing
    max_cpu = multiprocessing.cpu_count()
    cpu_list = ['1',]
    hyperthreading = nsa2_get_param('user.refinement.has_HT')
    if not hyperthreading:
      max_cpu /= 2
    for n in range(1, int(max_cpu)):
      cpu_list.append(str(n + 1))
    # ORCA and Tonto rely on MPI, so only make it available if mpiexec is found
    if soft == "Tonto" or "ORCA" in soft or soft == "fragHAR":
      if not os.path.exists(self.mpiexec):
        return '1'
    # otherwise allow more CPUs
    return ';'.join(cpu_list)

  def get_SALTED_model_locations(self):
    # the models offered for download by name, then the folders the user added
    old = OV.GetParam('user.NoSpherA2.salted_models_list') or ''
    return ";".join(list(salted_models.MODELS) + [d for d in old.split(";") if d.strip()])

  def getwfn_softwares(self):
    # Hybrid with disorder, fragHAR with residues
    import olex_core
    s = self.softwares
    if is_disordered():
      s += ";  Hybrid"
    # ponytail: builds the whole model dict per GUI refresh; cache on the file if proteins make it slow
    if any(r.get('number') is not None for r in olex_core.GetRefinementModel(False)['aunit']['residues']):
      s += ";  fragHAR"
    return s + ";  SALTED;"

  def available(self):
    return os.path.exists(self.NoSpherA2)

  def check_for_atom_in_basis_set(self, name, model_atoms):
    BD = self.basis_dir
    basis_file = os.path.join(BD, name)
    if not os.path.exists(basis_file):
      return False
    basis = open(basis_file, "r")
    atoms = []
    for sc in model_atoms:
      t = sc['type']
      t = t + ":" + name
      if not any(t == atom for atom in atoms):
        atoms.append(t)
    basis.seek(0, 0)
    found = 0
    while True:
      line = basis.readline()
      if not line:
        break  # Check whether we ran into EOF
      if line[0] == "!" or line == '':
        continue
      if any(temp_atom in line for temp_atom in atoms):
        found += 1
        if found == len(atoms):
          return True
        continue
    if found != len(atoms):
      return False  # If any atoms are missing this basis set is not OK
    return True  # Only true if all atom searches were succesfull

  def get_heavy_atom_basis(self, model_atoms):
    """Return a compatible installed Jorge basis for an empty UI selection."""
    if not self.basis_list_str:
      return None
    basis_names = self.basis_list_str.split(';')
    preferred = ["jorge-DZP"]
    candidates = preferred + [name for name in basis_names
                              if name.lower().startswith("jorge") and name not in preferred]
    for name in candidates:
      if self.check_for_atom_in_basis_set(name, model_atoms):
        return name
    return None

@run_with_bitmap('Running DISCAMB')
def discamb(folder, name, discamb_exe):
  move_args = [discamb_exe]
  hkl_file = os.path.join(folder,name+".hkl")
#  cif = os.path.join(folder,name+".cif")
#  move_args.append(cif)
#  move_args.append(hkl_file)
  if not os.path.exists(hkl_file):
    from cctbx_olex_adapter import OlexCctbxAdapter
#    from iotbx.shelx import hklf
    cctbx_adaptor = OlexCctbxAdapter()
    with open(hkl_file, "w") as out:
      f_sq_obs = cctbx_adaptor.reflections.f_sq_obs_filtered
      f_sq_obs = f_sq_obs.complete_array(d_min_tolerance=0.01, d_min=f_sq_obs.d_max_min()[1], d_max=f_sq_obs.d_max_min()[0], new_data_value=-1, new_sigmas_value=-1)
      f_sq_obs.export_as_shelx_hklf(out, normalise_if_format_overflow=True)

  wavelength = float(olx.xf.exptl.Radiation())
  if wavelength < 0.1:
    move_args.append("-e")

  startinfo = None
  creationflags = 0
  if sys.platform[:3] == 'win':
    startinfo = subprocess.STARTUPINFO()
    startinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startinfo.wShowWindow = 0
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

  p = subprocess.Popen(move_args, cwd=folder, startupinfo=startinfo, creationflags=creationflags)
  tries = 0
  log_fn = os.path.join(folder, 'discambMATTS2tsc.log')
  while not os.path.exists(log_fn):
    if p.poll() is not None:
      raise NameError(f"DISCAMB terminated early with code {p.returncode}")
    patient_wait.sleep(1)
    tries += 1
    if tries >= 20:
      raise NameError("Failed to locate DISCAMB output file")

  with open(log_fn, "r") as stdout:
    while p.poll() is None:
      x = stdout.read()
      if x:
        print(x, end='')
      patient_wait.sleep(1)

  if p.returncode not in (0, None):
    raise NameError(f"DISCAMB failed with return code {p.returncode}")

class Job(object):
  out_fn = None
  error_fn = None
  full_dir = None

  def __init__(self, parent, name):
    self.parent = parent
    self.name = name
    self.parallel = parent.parallel
    if self.name.endswith('_HAR'):
      self.name = self.name[:-4]
    elif self.name.endswith('_input'):
      self.name = self.name[:-6]
    full_dir = parent.jobs_dir
    self.full_dir = os.path.join(OV.FilePath(),full_dir)

    if not os.path.exists(full_dir):
      return
    self.error_fn = os.path.join(full_dir, name) + ".err"
    self.out_fn = os.path.join(full_dir, name) + ".out"
    #initialised = False

  def launch(self,wfn_dir=''):

    if wfn_dir == '':
      model_file_name = os.path.join(self.full_dir, self.name) + "_tonto.cif"
      olx.Kill("$Q")
      olx.File(model_file_name,p=10)
    else:
      self.full_dir = wfn_dir

    data_file_name = os.path.join(self.full_dir, self.name) + ".hkl"
    if not os.path.exists(data_file_name):
      from cctbx_olex_adapter import OlexCctbxAdapter
#      from iotbx.shelx import hklf
      cctbx_adaptor = OlexCctbxAdapter()
      with open(data_file_name, "w") as out:
        f_sq_obs = cctbx_adaptor.reflections.f_sq_obs_filtered
        f_sq_obs.export_as_shelx_hklf(out, normalise_if_format_overflow=True)

    # We are asking to just get form factors to disk
    fchk_source = software()
    if fchk_source == "Tonto":
      # We want these from a wavefunction calculation using TONTO """

      # run = OV.GetVar('Run_number')

      args = [self.name+"_tonto.cif",
              "-basis-dir", self.parent.basis_dir,
              "-shelx-f2", self.name+".hkl"
          ,"-basis", nsa2_get_param('basis_name')
          ,"-cluster-radius", str(nsa2_get_param('cluster_radius'))
          ,"-dtol", nsa2_get_param('DIIS')
          ]
      method = nsa2_get_param('method')
      args.append("-scf")
      if method == "HF":
        args.append("rhf")
      else:
        args.append("rks")
      if not nsa2_get_param('cluster_grow'):
        args.append("-complete-mol")
        args.append("f")

      if nsa2_get_param('Relativistic'):
        args.append("-dkh")
        args.append("t")
    elif fchk_source == "SALTED":
      salted_model_dir = salted_models.model_dir(nsa2_get_param('selected_salted_model'))
      args = ["-SALTED",salted_model_dir, "-cif" ,data_file_name+".cif", "-xyz", data_file_name+".xyz", "-dmin", ]
    else:
      # We want these from supplied fchk file """
      fchk_file = nsa2_get_param('fchk_file')
      args = [self.name+"_tonto.cif",
              "-shelx-f2", self.name+".hkl ",
              "-fchk", fchk_file]

    if nsa2_get_param('ncpus') != '1':
      args = [self.parent.mpiexec, "-np", nsa2_get_param('ncpus'), self.parent.mpi_har] + args
    else:
      args = [self.parent.exe] + args

    if nsa2_get_param('charge') != '0':
      args.append("-charge")
      args.append(nsa2_get_param('charge'))
    if nsa2_get_param('multiplicity') != '1':
      multiplicity = nsa2_get_param('multiplicity')
      if multiplicity == '0':
        OV.SetVar('NoSpherA2-Error',"Multiplicity0")
        raise NameError('Multiplicity of 0 is meaningless!')
      args.append("-mult")
      args.append(multiplicity)
    if not nsa2_get_param('keep_wfn'):
      args.append("-wfn")
      args.append("f")
    if nsa2_get_param('NoSpherA2_SF'):
      args.append("-scf-only")
      args.append("t")

    self.result_fn = os.path.join(self.full_dir, self.name) + ".archive.cif"
    self.error_fn = os.path.join(self.full_dir, self.name) + "_tonto.err"
    self.out_fn = os.path.join(self.full_dir, self.name) + "_tonto.out"
    self.wfn_name = os.path.join(self.full_dir, self.name) + "_tonto.ffn"
    for stale_fn in (
      self.error_fn,
      self.out_fn,
      self.wfn_name,
      os.path.join(self.full_dir, self.name + ".ffn")
    ):
      if os.path.exists(stale_fn):
        try:
          os.remove(stale_fn)
        except Exception:
          pass
    nsa2_set_param('name',self.name)
    nsa2_set_param('dir',self.full_dir)
    nsa2_set_param('cmd',args)

    startinfo = None
    creationflags = 0
    if sys.platform[:3] == 'win':
      startinfo = subprocess.STARTUPINFO()
      startinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
      startinfo.wShowWindow = 0
      creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen(args, cwd=self.full_dir, startupinfo=startinfo, creationflags=creationflags)
    tries = 0
    while tries < 20:
      if os.path.exists(self.out_fn):
        break
      tries += 1
      patient_wait.sleep(0.5)
    if not os.path.exists(self.out_fn):
      OV.SetVar('NoSpherA2-Error',"Tonto")
      raise NameError("Tonto Error! No output file!")
    else:
      with open(self.out_fn, "r") as stdout:
        while p.poll() is None:
          x = None
          try:
            x = stdout.read()
          except:
            pass
          if x:
            print(x, end='')
          patient_wait.sleep(0.5)

    if 'Error in' in open(self.error_fn).read():
      OV.SetVar('NoSpherA2-Error',"TontoError")
      raise NameError("Tonto Error!")
    if 'Wall-clock time taken for job' in open(self.out_fn).read():
      pass
    else:
      OV.SetVar('NoSpherA2-Error',"Tonto")
      raise NameError("Tonto unsuccessfull!")
    shutil.move(self.wfn_name, os.path.join(self.full_dir, self.name) + ".ffn")

def add_info_to_tsc():
  tsc_fn = os.path.join(nsa2_get_param('dir'), nsa2_get_param('file'))
  if not os.path.isfile(tsc_fn):
    olx.Echo("Error finding tsc file!", m="error")
    return False
  with open(tsc_fn) as f:
    tsc = f.readlines()

  import shutil
  try:
    shutil.move(tsc_fn,tsc_fn+"_old")
  except:
    pass
  write_file = open(tsc_fn,"w")

  details_text = """CIF:
Refinement using NoSpherA2, an implementation of NOn-SPHERical Atom-form-factors in Olex2.
Please cite:\n\nF. Kleemiss, H. Puschmann, O. Dolomanov, S.Grabowsky Chem. Sci. 2021
NoSpherA2 implementation of HAR makes use of tailor-made aspherical atomic form factors calculated
on-the-fly from a Hirshfeld-partitioned electron density (ED) - not from
spherical-atom form factors.

The ED is calculated from a gaussian basis set single determinant SCF
wavefunction - either Hartree-Fock or DFT using selected funtionals - for a fragment of the crystal.
This fregment can be embedded in an electrostatic crystal field by employing cluster charges.
The following options were used:
"""
  soft = software()
  # Use the stored origin (set at calculation time) if available; fall back to software() result
  origin = nsa2_get_param('file_origin')
  if not origin:
    origin = soft
  details_text = details_text + "   SOFTWARE:       %s\n"%origin
  if soft != OV.GetParam('user.NoSpherA2.discamb_exe'):
    charge = nsa2_get_param('charge')
    mult = nsa2_get_param('multiplicity')
    partitioning = nsa2_get_param('NoSpherA2_SF')
    accuracy = nsa2_get_param('becke_accuracy')
    if partitioning:
      details_text += "   PARTITIONING:   NoSpherA2\n"
      details_text += "   INT ACCURACY:   %s\n"%accuracy
    else:
      details_text += "   PARTITIONING:   Tonto\n"
    if soft == "SALTED":
      salted_model = nsa2_get_param('selected_salted_model')
      details_text += "   MODEL:          %s\n"%os.path.basename(str(salted_model))
    elif soft == "Thakkar IAM":
      cations = nsa2_get_param('Thakkar_Cations')
      anions = nsa2_get_param('Thakkar_Anions')
      if cations:
        details_text += "   CATIONS:        %s\n"%cations
      if anions:
        details_text += "   ANIONS:         %s\n"%anions
    elif soft == "pTB":
      pass  # pTB does not use method or basis set
    else:
      method = nsa2_get_param('method')
      details_text += "   METHOD:         %s\n"%method
      if soft != "xTB":
        basis_set = nsa2_get_param('basis_name')
        details_text += "   BASIS SET:      %s\n"%basis_set
    details_text += "   CHARGE:         %s\n"%charge
    details_text += "   MULTIPLICITY:   %s\n"%mult
    relativistic = nsa2_get_param('Relativistic')
    if relativistic:
      details_text += "   RELATIVISTIC:   DKH2\n"
    if software == "Tonto":
      radius = nsa2_get_param('cluster_radius')
      details_text += "   CLUSTER RADIUS: %s\n"%radius
  tsc_file_name = os.path.join(nsa2_get_param('dir'), nsa2_get_param('file'))
  if os.path.exists(tsc_file_name):
    f_time = os.path.getctime(tsc_file_name)
  else:
    f_time = None
  import datetime
  f_date = datetime.datetime.fromtimestamp(f_time).strftime('%Y-%m-%d_%H-%M-%S')
  details_text += "   DATE:           %s\n"%f_date
  details_text += ":CIF"
  details_text += str(hash(details_text)) + '\n'
  cif_block_present = False
  #data_block = False
  for line in tsc:
    if ("CIF:" not in line) and ("DATA:" not in line) and ("data:" not in line):
      write_file.write(line)
    elif "CIF:" in line:
      cif_block_present = True
      write_file.write(line)
    elif ("DATA:" in line):
      #data_block = True
      if not cif_block_present:
        write_file.write(details_text)
        write_file.write(line)
      else:
        write_file.write(line)
    elif ("data:" in line):
      #data_block = True
      if not cif_block_present:
        write_file.write(details_text)
        write_file.write(line)
      else:
        print("CIF BLOCK is there")
        write_file.write(line)
  write_file.close()
OV.registerFunction(add_info_to_tsc,False,'NoSpherA2')

def change_basisset(input):
  nsa2_set_param('basis_name',input)
  if "x2c" in input:
    nsa2_set_param('Relativistic', True)
    if OV.HasGUI():
      OV.SetControlState('NoSpherA2_ORCA_Relativistics@refine', 'True')
      OV.SetControlEnabled('NoSpherA2_ORCA_Relativistics@refine', 'True')
  elif "DKH" in input:
    nsa2_set_param('Relativistic', True)
    if OV.HasGUI():
      OV.SetControlState('NoSpherA2_ORCA_Relativistics@refine', 'True')
      OV.SetControlEnabled('NoSpherA2_ORCA_Relativistics@refine', 'True')
  else:
    nsa2_set_param('Relativistic', False)
    if OV.HasGUI():
      OV.SetControlState('NoSpherA2_ORCA_Relativistics@refine', 'False')
      OV.SetControlEnabled('NoSpherA2_ORCA_Relativistics@refine', 'False')
OV.registerFunction(change_basisset,False,'NoSpherA2')

def get_functional_list(wfn_code=None):
  if wfn_code is None:
    wfn_code = software()
  list = None
  wfn_code = wfn_code.strip()
  if wfn_code == "Tonto" or wfn_code == "'Please Select'":
    list = "HF;B3LYP;"
  elif wfn_code == "pySCF":
    list = "HF;PBE;B3LYP;BLYP;M062X;R2SCAN;PBE0"
  elif wfn_code == "ORCA 5.0" or wfn_code == "fragHAR":
    list = "HF;BP;BP86;PWLDA;r2SCAN;B3PW91;TPSS;PBE;PBE0;M062X;B3LYP;BLYP;wB97;wB97X;wB97X-V;DSD-BLYP"
  elif is_orca_new(wfn_code):
    list = "HF;BP;BP86;PWLDA;r2SCAN;B3PW91;PBE;PBE0;M062X;B3LYP;BLYP;wr2SCAN;wB97X-V;DSD-BLYP;TPSSh;r2SCAN0"
    from utilities import orca_major, ORCA_LIBXC_FUNCTIONALS
    list += "".join(";" + f for f, first in ORCA_LIBXC_FUNCTIONALS.items() if orca_major(wfn_code) >= first)
  elif wfn_code == "xTB":
    list = "GFN1;GFN2"
  elif wfn_code == "OCC":
    list = "HF;BP86;PBE;PBE0;B3LYP;BLYP;r2SCAN;TPSS;M062X;wB97;wB97X;"
  elif wfn_code == "XHARPy":
    list = "PBE;SCAN;LDA;revPBE"
  else:
    list = "HF;BP;BP86;PWLDA;TPSS;PBE;PBE0;M062X;B3LYP;BLYP;wB97;wB97X;"
  return list
OV.registerFunction(get_functional_list,False,'NoSpherA2')

def keep_valid_choice(param, choices, default=None):
  """Keep `param` if the new source offers it (matched case-insensitively,
  taking the list's spelling), else fall back to `default` or the first entry."""
  choices = [c.strip() for c in str(choices or "").split(";") if c.strip() and " -- " not in c]
  if not choices:
    return
  cur = str(nsa2_get_param(param) or "").strip()
  by_lower = dict((c.lower(), c) for c in choices)
  new = by_lower.get(cur.lower()) or by_lower.get(str(default or "").lower()) or choices[0]
  if new != cur:
    print("NoSpherA2: %s '%s' is not available for %s, using '%s'" % (param, cur, software().strip(), new))
    nsa2_set_param(param, new)


def change_tsc_generator(input):
  if input == "  Get ORCA":
    print("Opening ORCA Forum in your browser...\nPlease register and download ORCA from there, then set the path to the executable in the settings of Olex2.")
    olx.Shell("https://orcaforum.kofo.mpg.de/index.php")
  elif input == "  Get discambMATTS":
    print("Opening DISCAMB website in your browser...\nPlease download DISCAMB from there, then set the path to the executable in the settings of Olex2.")
    olx.Shell("http://4xeden.uw.edu.pl/software/discamb/")
  elif input == "  Get xTB":
    print("Opening xTB website in your browser...\nPlease download xTB from there, then set the path to the executable in the settings of Olex2.")
    olx.Shell("https://github.com/grimme-lab/xtb")
  elif input == "  Get OCC":
    print("Please install OCC and make sure the 'occ' executable is available on PATH, then reopen the NoSpherA2 source selection.")
  elif input == "  Get pySCF":
    wsl_adapter = NoSpherA2_instance.WSLAdapter
    olex2_folder = OV.BaseDir()
    if wsl_adapter.is_wsl:
      res = olx.Alert("Please confirm", """Do you want to automatically install pySCF using conda?
This will use conda/micromamba to install a virtual environment with pySCF in your user folder!
OlexSys and the Olex2-Team do not take any responsibility for damage done to your installation from this action.""", "YCQ")
      if res != "Y":
        print("User did not confirm the installation of pySCF, aborting.")
        return
      distros = wsl_adapter.get_wsl_distro_list()
      if len(distros) == 0 and not wsl_adapter.is_windows:
        olx.Alert("No WSL Distros found", """Please install a WSL Distro first!
For example using 'wsl --install' in a PowerShell prompt.""", "O", False)
        return
      distro = nsa2_get_param('distro', "Ubuntu")
      if distro == "Select Distro to use<-None" and wsl_adapter.is_windows:
        print("No WSL Distro selected.")
        print("Available Distros: ", distros)
        print("Please select a WSL Distro using spy.SetParam(distro, <distro_name>).")
        return
      elif wsl_adapter.is_windows:
        print("Installing pySCF in WSL Distro: ", distro)
      print("This will take a while, please be patient.")
      wsl_adapter.call_command("bash -i -c 'micromamba create -y -n pyscf pyscf python=3.12 -c conda-forge'")
      NoSpherA2_instance.softwares.replace("Get pySCF", "pySCF")
      nsa2_set_param('source', "  pySCF")
      reset_unused_generator_flags("pySCF")
      olex.m("html.Update()")
  elif input == "  Get XHARPy":
    wsl_adapter = NoSpherA2_instance.WSLAdapter
    olex2_folder = OV.BaseDir()
    if wsl_adapter.is_wsl:
      script = os.path.join(olex2_folder, "util", "pyUtil", "NoSpherA2", "installation_scripts", "XHARPy.sh")
      res = olx.Alert("Please confirm", f"""Do you want to automatically install XHARPy using the script in {script}?
This will use conda/micromamba to install a virtual environemnt with XHARPy in your user folder!
Please make sure that you understand the implications of this script.
On windows this will use WSL to install XHARPy, so you need to have a WSL Distro installed and configured.
OlexSys and the Olex2-Team do not take any responsibility for damage done to your installation from executing scripts.""", "YCQ")
      if res != "Y":
        print("User did not confirm the installation of XHARPy, aborting.")
        return
      distros = wsl_adapter.get_wsl_distro_list()
      if len(distros) == 0:
        olx.Alert("No WSL Distros found", """Please install a WSL Distro first!
For example using 'wsl --install' in a PowerShell prompt.""", "O", False)
        return
      distro = nsa2_get_param('distro')
      if distro == "Select Distro to use<-None" and wsl_adapter.is_windows:
        print("No WSL Distro selected.")
        print("Available Distros: ", distros)
        print("Please select a WSL Distro using spy.SetParam(distro, <distro_name>).")
        return
      wsl_adapter.copy_from_possible_wsl(script, "~/XHARPy.sh")
      print("Installing XHARPy in WSL Distro: ", distro)
      print("This will take a while, please be patient.")
      wsl_adapter.call_command("bash -i -c '~/XHARPy.sh -y'")
      NoSpherA2_instance.softwares.replace("Get XHARPy", "XHARPy")
      nsa2_set_param('source', "  XHARPy")
      reset_unused_generator_flags("XHARPy")
      olex.m("html.Update()")

  elif input == "  Get Psi4":
    wsl_adapter = NoSpherA2_instance.WSLAdapter
    olex2_folder = OV.BaseDir()
    if wsl_adapter.is_wsl:
      res = olx.Alert("Please confirm", """Do you want to automatically install Psi4 using conda?
This will use conda/micromamba to install a virtual environment with Psi4 in your user folder!
OlexSys and the Olex2-Team do not take any responsibility for damage done to your installation from this action.""", "YCQ")
      if res != "Y":
        print("User did not confirm the installation of Psi4, aborting.")
        return
      distros = wsl_adapter.get_wsl_distro_list()
      if len(distros) == 0 and not wsl_adapter.is_windows:
        olx.Alert("No WSL Distros found", """Please install a WSL Distro first!
For example using 'wsl --install' in a PowerShell prompt.""", "O", False)
        return
      distro = nsa2_get_param('distro', "Ubuntu")
      if distro == "Select Distro to use<-None" and wsl_adapter.is_windows:
        print("No WSL Distro selected.")
        print("Available Distros: ", distros)
        print("Please select a WSL Distro using spy.SetParam(distro, <distro_name>).")
        return
      elif wsl_adapter.is_windows:
        print("Installing Psi4 in WSL Distro: ", distro)
      print("This will take a while, please be patient.")
      wsl_adapter.call_command("bash -i -c 'micromamba create -y -n psi4 psi4 python=3.12 -c conda-forge/label/libint_dev -c conda-forge'")
      NoSpherA2_instance.softwares.replace("Get Psi4", "Psi4")
      nsa2_set_param('source', "  Psi4")
      reset_unused_generator_flags("Psi4")
      olex.m("html.Update()")
  elif " -- " in input or "Please Select" in input:
    olx.Echo("Invalid tsc generator selected. You cannot select a header. Please select a valid option.", m="error")
    return
  else:
    nsa2_set_param('source', input)
    _input = input.lstrip().rstrip()
    reset_unused_generator_flags(_input)
    if not source_is_tsc() and _input != "Thakkar IAM":
      keep_valid_choice('method', get_functional_list(_input), "GFN2" if _input == "xTB" else "PBE")
      keep_valid_choice('basis_name', NoSpherA2_instance.getBasisListStr(), "def2-SVP")
    if ".tsc" in _input or ".tshb" in _input:
      NoSpherA2_instance.set_tsc_file_with_metadata(_input, record=False)
    # closing and opening rebuilds just this block (not all of html) and leaves
    # NoSpherA2 Options open, since a new source mostly wants its settings checked
    OV.SetItemState("h3-NoSpherA2-extras 2")
    OV.SetItemState("h3-NoSpherA2-extras 1")
    if _input != nsa2_get_param('user.NoSpherA2.discamb_exe') and _input != "Thakkar IAM":
      set_unset_multiplicity()
OV.registerFunction(change_tsc_generator,False,'NoSpherA2')

def set_unset_multiplicity():
  """multiplicity 0 (or an empty box) is unset: 1 for an even electron count, 2 for odd"""
  if str(nsa2_get_param('multiplicity') or '0').strip() in ('0', '', 'None'):
    ne, model = calculate_number_of_electrons()
    # the asymmetric unit count says nothing about a grown or disordered fragment; _check_fragment checks the real one
    odd = ne % 2 == 1 and olx.xf.latt.IsGrown() != 'true' and not is_disordered()
    nsa2_set_param('multiplicity', 2 if odd else 1)

def set_default_cpu_and_mem():
  import math
  parallel = OV.GetVar("Parallel")
  # CPUs this process may use (process_cpu_count honours affinity, Python 3.13+)
  max_cpu = getattr(os, 'process_cpu_count', os.cpu_count)() or 1
  hyperthreading = nsa2_get_param('user.refinement.has_HT')
  if not hyperthreading:
    max_cpu /= 2
  current_cpus = nsa2_get_param('ncpus')
  update = False
  # "Parallel" only says MPI was found; NoSpherA2 itself is OpenMP, so only the
  # MPI programs drop to one CPU without it (the same rule as getCPUListStr)
  soft = software()
  if not parallel and (soft == "Tonto" or "ORCA" in soft or soft == "fragHAR"):
    nsa2_set_param('ncpus',1)
    return
  if (max_cpu == 1):
    nsa2_set_param('ncpus',1)
    return
  elif (current_cpus != "1"):
    update = True
  mem_gib = None
  if sys.platform[:3] == 'win':
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
      _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
      ]

      def __init__(self):
        # have to initialize this to the size of MEMORYSTATUSEX
        self.dwLength = ctypes.sizeof(self)
        super(MEMORYSTATUSEX, self).__init__()

    stat = MEMORYSTATUSEX()
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
    mem_gib = math.floor(stat.ullAvailPhys / (1024**3))
  else:
    mem_bytes = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES')  # e.g. 4015976448
    mem_gib = mem_bytes/(1024.**3)  # e.g. 3.74
  tf_mem = math.floor(mem_gib/4*30)/10
  tf_cpu = max(1, math.floor(max_cpu/4*3))
  if not update:
    nsa2_set_param('ncpus',str(int(tf_cpu)))
  nsa2_set_param('mem', str(tf_mem))
OV.registerFunction(set_default_cpu_and_mem,False,'NoSpherA2')

def toggle_GUI():
  if OV.IsNoSpherA2():
    nsa2_set_param('use_aspherical', False)
  else:
    nsa2_set_param('use_aspherical', True)
    set_default_cpu_and_mem()
  if OV.HasGUI():
    OV.UpdateHtml()
OV.registerFunction(toggle_GUI,False,'NoSpherA2')

def sample_folder(input_name):
  import shutil
  job_folder = os.path.join(OV.DataDir(), "HAR_samples", input_name)
  if not os.path.exists(os.path.join(OV.DataDir(), "HAR_samples")):
    os.mkdir(os.path.join(OV.DataDir(), "HAR_samples"))
  sample_file = os.path.join(p_path, "samples", input_name + ".cif")
  i = 1
  while (os.path.exists(job_folder + "_%d"%i)):
    i = i + 1
  job_folder = job_folder + "_%d"%i
  os.mkdir(job_folder)
  shutil.copy(sample_file, job_folder)
  load_input_cif="reap '%s.cif'" %os.path.join(job_folder, input_name)
  olex.m(load_input_cif)
OV.registerFunction(sample_folder, False, "NoSpherA2")

NoSpherA2_instance = NoSpherA2()

def _on_mode_change_nos2_tscb_sync(*args):
  arg_str = ''
  if args:
    arg_str = args[0]
  try:
    NoSpherA2_instance.notify_modechange_for_tscb_sync(arg_str)
  except Exception as e:
    print(f"Error occurred while notifying mode change: {e}")

def _on_log_nos2_tscb_sync(*args):
  txt = ''
  if args:
    txt = args[0]
  try:
    NoSpherA2_instance.notify_log_for_tscb_sync(txt)
  except Exception as e:
    print(f"Error occurred while notifying log: {e}")

OV.registerFunction(NoSpherA2_instance.available, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.launch, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.getBasisListStr, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.getCPUListStr, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.get_SALTED_model_locations, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.getwfn_softwares, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.disable_relativistics, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.wipe_wfn_jobs_folder, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.get_distro_list, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.match_sel_with_tscb_sync, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.sync_active_tscb_labels, False, "NoSpherA2")
OV.registerFunction(NoSpherA2_instance.diagnose_active_tscb_labels, False, "NoSpherA2")

def hybrid_GUI():
  t = make_hybrid_GUI(NoSpherA2_instance.getwfn_softwares())
  return t
OV.registerFunction(hybrid_GUI, False, "NoSpherA2")

def make_NSA2_GUI(method):
  method = method.lstrip().rstrip()
  if source_is_tsc():
    return "No GUI for .tsc source."
  elif ".gbw" in method or ".fchk" in method or ".wfn" in method or ".molden" in method or ".wfx" in method or ".ffn" in method or ".xtb" in method:
    return make_wfn_GUI()
  # pTB pre-refinement is offered wherever aaff.PTB_FOLLOW_UP can take over from it
  # (its checkbox sits in the HAR box of the Refinement row)
  ptb = bool(NoSpherA2_instance.ptb_exe)
  if method == "Hybrid":
    from aaff import _hybrid_ptb_parts
    return make_hybrid_GUI(NoSpherA2_instance.getwfn_softwares(), ptb=ptb and bool(_hybrid_ptb_parts()))
  if method == "ORCA" or is_orca_new(method):
    return make_ORCA_GUI(is_orca_new(), ptb=ptb)
  elif method == "OCC":
    return make_OCC_GUI(ptb=ptb)
  elif method == "pySCF":
    return make_pySCF_GUI(ptb=ptb)
  elif method == "xTB":
    return make_xtb_GUI()
  elif method == "XHARPy":
    return make_xHARPY_GUI()
  elif method == "pTB":
    return make_ptb_GUI()
  elif method == "SALTED":
    if not str(nsa2_get_param('selected_salted_model') or '').strip():
      nsa2_set_param('selected_salted_model', salted_models.DEFAULT)
    return make_SALTED_GUI()
  elif method == "Tonto":
    return make_tonto_GUI()
  elif method == "fragHAR":
    return make_frag_HAR_GUI()
  elif method == "Thakkar IAM":
    return make_Thakkar_GUI()
  elif method == OV.GetParam('user.NoSpherA2.discamb_exe'):
    return make_discambMATT_GUI()
  elif method == "ELMOdb":
    return make_ELMOdb_GUI()

  return "Unknown .tsc source selected."
OV.registerFunction(make_NSA2_GUI, False, "NoSpherA2")


def _source_table_settings():
  """(file name, settings recorded in its header or None) of the table chosen as the source"""
  from utilities import nsa2_read_settings_header, _nsa2_resolve_existing_path
  name = software()
  path = _nsa2_resolve_existing_path(name)
  if not path:
    return name, None
  try:
    return name, nsa2_read_settings_header(path)
  except Exception as error:
    print("NoSpherA2: could not read the settings recorded in %s: %s" % (name, error))
    return name, None


def _repeat_generator(rec):
  """(offered source, reason) for repeating the calculation a table records:
  the generator it names, or the same program in another version"""
  if not rec:
    return None, ""
  recorded = str(rec.get('SOURCE') or '').strip()
  offered = [s.strip() for s in NoSpherA2_instance.getwfn_softwares().split(';')
             if s.strip() and " -- " not in s and not s.strip().startswith("Get ")]
  if not recorded:
    return None, "The table does not record which program made it."
  if any(x in recorded for x in (".tsc", ".tshb", ".gbw", ".wfn", ".wfx", ".molden", ".fchk", ".ffn", ".xtb")):
    return None, "This table was made from the file %s, not by a calculation that can be repeated here." % recorded
  if recorded in offered:
    return recorded, ""
  program = recorded.split()[0].lower()
  same = [s for s in offered if s.split()[0].lower() == program]
  if same:
    return same[-1], ""
  return None, "%s, which made this table, is not available here." % recorded


def tsc_summary_GUI():
  """spy.NoSpherA2.tsc_summary_GUI(): the settings the selected table was made with"""
  from hybrid_GUI import make_tsc_summary_GUI
  name, rec = _source_table_settings()
  repeat, why_not = _repeat_generator(rec)
  return make_tsc_summary_GUI(rec, name, repeat, why_not)
OV.registerFunction(tsc_summary_GUI, False, "NoSpherA2")


# what a table records but must not be set again: its source is chosen through
# change_tsc_generator, PTB_PREREFINE_DONE belongs to the refinement that made it
_NOT_RESTORED = ('SOURCE', 'PTB_PREREFINE_DONE')

def setup_repeat_run():
  """spy.NoSpherA2.setup_repeat_run(): select the generator that made the selected
  table, with the settings it recorded, so the calculation can be run again."""
  from utilities import _NSA2_RECORDED, _NSA2_XCW_RECORDED, _NSA2_HYBRID_PART
  from variableFunctions import _nsa2_cast_value, _nsa2_normalize_param_key
  name, rec = _source_table_settings()
  repeat, why_not = _repeat_generator(rec)
  if not repeat:
    olx.Echo(why_not or "%s records no settings to repeat." % name, m="error")
    return
  # selecting the generator resets what other generators use and checks method
  # and basis; the recorded values go in afterwards, over its defaults
  change_tsc_generator("  " + repeat)
  params = list(_NSA2_RECORDED) + list(_NSA2_XCW_RECORDED)
  for part in OV.ListParts() or []:
    params += ["Hybrid.%s_Part%d" % (key, part) for key in _NSA2_HYBRID_PART]
  restored = []
  for param in params:
    key = param.upper()
    if key in _NOT_RESTORED or key not in rec:
      continue
    nsa2_set_param(param, _nsa2_cast_value(_nsa2_normalize_param_key(param), rec[key]))
    restored.append(param)
  if repeat.split()[0] != "Hybrid":
    # a recorded choice the program no longer offers falls back, with a note
    keep_valid_choice('method', get_functional_list(repeat), "PBE")
    keep_valid_choice('basis_name', NoSpherA2_instance.getBasisListStr(), "def2-SVP")
  recorded = str(rec.get('SOURCE') or '').strip()
  if recorded != repeat:
    print("NoSpherA2: %s made %s; %s is used instead." % (recorded, name, repeat))
  print("NoSpherA2: set up %s with the settings of %s (%s)." % (repeat, name, ", ".join(restored)))
  OV.SetItemState("h3-NoSpherA2-extras 2")
  OV.SetItemState("h3-NoSpherA2-extras 1")
  olex.m("html.Update()")
OV.registerFunction(setup_repeat_run, False, "NoSpherA2")

OV.registerFunction(make_CE_GUI, False, "NoSpherA2")
OV.registerFunction(make_XCW_GUI, False, "NoSpherA2")

def get_sources_string():
    PS = 'Please Select'
    tsc_header = " -- From .tsc file -- "
    tsc_files_raw = gui.GetFileListAsDropdownItems(OV.FilePath(), "tsc;tscb;tshb")
    tsc_files_proc = ""
    for f in tsc_files_raw.split(';'):
      if f == "":
        continue
      tsc_files_proc += f"  {f};"
    calculator_header = " -- Wavefunction Calculators -- "
    calculators = NoSpherA2_instance.getwfn_softwares()
    wavefunction_files_header = " -- From Wavefunction File -- "
    existing_wfns_raw = gui.GetFileListAsDropdownItems(OV.FilePath(),'wfn;wfx;gbw;molden;xtb;ffn')
    existing_wfns = ""
    for f in existing_wfns_raw.split(';'):
        existing_wfns += f"  {f};"
    sources = ";".join([PS, tsc_header, tsc_files_proc, calculator_header, calculators, wavefunction_files_header, existing_wfns])
    # the page preprocessor pastes this into items="..." and the combo then evaluates it again:
    # a '(' in a file name (IAM(FLAT).tscb) made that a call to 'Please' and emptied the list.
    # Quoted, the second pass only strips the quotes.
    return "'%s'" % sources
OV.registerFunction(get_sources_string, False, "NoSpherA2")


def get_NoSpherA2_instance():
  return NoSpherA2_instance

# every switch that hides development work from users; dispradial and flint are read at start-up
GURU_SWITCHES = ('user.NoSpherA2.guru_mode',        # PhAI, TFVC; Bond Atlas without debug mode
                 'user.NoSpherA2.show_partitioning',
                 'user.NoSpherA2.show_broken_sym',
                 'user.NoSpherA2.show_CE',           # interaction energies and energy frameworks
                 'user.NoSpherA2.show_XCW',
                 'user.NoSpherA2.show_BondAtlas',
                 'user.refinement.show_experimental',
                 'user.refinement.dispradial',
                 'user.solution.flint')

def set_guru_mode(on=True):
  """spy.NoSpherA2.set_guru_mode([false]): every development feature on (or off), saved in user.phil."""
  on = str(on).strip().lower() not in ('false', '0', 'off', 'no')
  for p in GURU_SWITCHES:
    OV.SetParam(p, on)
  from variableFunctions import SaveUserParams
  SaveUserParams()
  print("Guru mode %s: %s" % ("on" if on else "off", ", ".join(p.split('.')[-1] for p in GURU_SWITCHES)))
  print("DispRadial and FLINT load at start-up: restart Olex2 for those.")
  olx.html.Update()
OV.registerFunction(set_guru_mode, False, "NoSpherA2")

def debug(on=True):
  """spy.NoSpherA2.debug([false]): NoSpherA2.exe runs with -v, kept in this structure's header."""
  on = str(on).strip().lower() not in ('false', '0', 'off', 'no')
  nsa2_set_param('NoSpherA2_debug', on)
  print("NoSpherA2 debug output %s for this structure" % ("on" if on else "off"))
  olx.html.Update()
OV.registerFunction(debug, False, "NoSpherA2")
#print "OK."
