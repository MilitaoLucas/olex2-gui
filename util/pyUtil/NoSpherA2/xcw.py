"""X-ray constrained wavefunction fitting from the NoSpherA2 refine tab.

Experimental. The block (hybrid_GUI.make_XCW_GUI) is shown only with
user.NoSpherA2.show_XCW. What it does:

  Run XCW  writes olex2/XCW/<name>.cif (with the refinement's f'/f'' per
           type and per atom and the Gram-Charlier C/D of anharmonic atoms),
           <name>.hkl and <name>_xcw_settings.txt from the
           snum.NoSpherA2.XCW parameters and starts
           NoSpherA2 -do_XCW ... in the background, cwd = that folder
  Stop     kills the job
  status   the last lambda row of NoSpherA2.log while it runs, the recommended
           halting lambda when it finished
  Use      copies the chosen NA2_<lambda>.tscb (or .tshb) next to the structure
           as <name>_xcw_<lambda>.tscb (.tshb) and makes it the tsc source
  .tshb    each step writes an RI fit of its density (-tshb with the RI-fit
           aux basis and multipole restraints of the refine tab) instead of its
           table; the fit is another partition, F differs at the 1e-2 level
  Partition  hirshfeld/becke/tfvc/mbis/embis grid weights (the last three
           follow the running density; tfvc and embis cost 2-4x), or ri (-xcw_partition ri, the
           refine tab's aux basis + multipole restraint, which also offers
           TFVC/MBIS/EMBIS targets)
  grown    a grown model (molecule on a special position) goes as <name>.xyz
           with -xyz and the keyword grown; NoSpherA2 fits the whole cluster
  EXTI     Olex2's EXTI goes as 'extinction shelx <EXTI>' + the wavelength and
           is refined on in the fit; the anisotropic one as
           'extinction shelx aniso <X11 X22 X33 X12 X13 X23>'
  Weight   sigma (default) writes nothing; shelx / shelx_opt write Olex2's WGHT
           as 'weight shelx a b' (fixed) or 'weight shelx_opt a b' (re-optimised
           after each lambda step); unit, stl (a = WGHT a), chebyshev_opt 3 and
           robust (Tukey on sigma) as named; refinement maps Olex2's
           snum.refinement.weighting_scheme (default/shelx, new_shelx, sigma,
           unity, stl), anything else falls back to sigma with a notice. All on
           top of the classical or weighted target
  TWIN     the twin laws go as -twin (utilities.twin_law_args, as on the tsc
           route), so the table also covers R h for every measured h; the fit
           itself stays on the measured reflections and ignores BASF (an
           inversion twin only changes the anomalous terms, a merohedral-twin
           fit is approximate)

Still to do: charge/multiplicity are the shared NoSpherA2 values.
"""

import glob
import json
import os
import shutil
import subprocess
import sys
import threading

import olex
import olex_core
import olx
from olexFunctions import OV
from variableFunctions import nsa2_get_param, nsa2_set_param

_folder = os.path.join("olex2", "XCW")
_state = {"proc": None, "thread": None, "message": ""}


def _job_dir():
  return os.path.join(OV.FilePath(), _folder)


def _name():
  return olx.FileName()


def _param(key, default=None):
  v = nsa2_get_param("XCW.%s" % key)
  return default if v in (None, "") else v


def _charge():
  return int(nsa2_get_param("charge") or 0)


def _mult():
  """The shared NoSpherA2 multiplicity; 0 means 1 everywhere else in the package."""
  return int(nsa2_get_param("multiplicity") or 0) or 1


def _executable():
  exe = OV.GetVar("NoSpherA2")
  if _param("basis_adv") == True:
    root, extension = os.path.splitext(exe)
    advanced = root + "_XCW" + extension
    if os.path.isfile(advanced):
      return advanced
  return exe


def _help_has(text, folder):
  """Whether the executable's -help mentions text: how an older build that lacks a feature is told apart."""
  result = subprocess.run([_executable(), "-help"], cwd=folder, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
  return text in result.stdout


def xcw_basis_list():
  from NoSpherA2 import get_NoSpherA2_instance
  bases = get_NoSpherA2_instance().basis_list_str
  if not bases:
    raise RuntimeError("No basis sets found for XCW")
  return bases


def _write_hkl(path):
  """The measured, merged data: XCW fits against a real reflection file, -dmin is not honoured."""
  from cctbx_olex_adapter import OlexCctbxAdapter
  original = OV.GetParam("snum.masks.original_hklsrc")
  current = OV.HKLSrc()
  if original and current != original:
    OV.HKLSrc(original)  # a mask is active: use the unmasked intensities
  try:
    f_sq_obs = OlexCctbxAdapter().reflections.f_sq_obs_merged
    with open(path, "w") as out:
      f_sq_obs.export_as_shelx_hklf(out, normalise_if_format_overflow=True)
  finally:
    if original and current != original:
      OV.HKLSrc(current)


def _n_params():
  """The refined parameter count of the model, as the GUI status bar shows it."""
  try:
    from gui.tools import get_parameter_number, GetNParams
    n = int(get_parameter_number() or 0)
    if n <= 0:  # nothing refined yet in this session: count the parameters now
      GetNParams()  # stores the count in a variable, returns nothing
      n = int(get_parameter_number() or 0)
  except Exception:
    n = 0
  return n


def _append_model(path):
  """What CifCreate_4NoSpherA2 leaves out of the model, appended to its file and read by NoSpherA2 read_CIF.
  f' f'' as the refinement uses them (cctbx_olex_adapter.xray_structure: resonant table, SFAC overrides,
  refined DISP per atom): one _atom_type row per type; an atom whose values differ from the first atom of its
  type gets an _atom_site_dispersion row, which NoSpherA2 applies to that site alone (density_source 4917b79b on).
  Gram-Charlier C (and D) of anharmonic atoms as cctbx.xray.structure.as_cif_block writes them: the
  dimensionless CIF coefficients, which NoSpherA2 set_DW applies on top of U."""
  import iotbx.cif
  from cctbx.sgtbx import rank_3_tensor_constraints as t3c, rank_4_tensor_constraints as t4c
  from scitbx.array_family import flex
  from cctbx_olex_adapter import OlexCctbxAdapter
  block = list(iotbx.cif.reader(file_path=path).model().values())[0]
  for tag in ("_atom_type_symbol", "_atom_site_anharm_GC_C_label"):
    if tag in block:
      raise RuntimeError("the CIF already has %s" % tag)
  labels, types = block["_atom_site_label"], block["_atom_site_type_symbol"]
  scatterers = OlexCctbxAdapter().xray_structure().scatterers()
  if len(labels) != scatterers.size():
    raise RuntimeError("%d atoms in the CIF against %d scatterers" % (len(labels), scatterers.size()))
  per_type, per_site, anharm = {}, [], []
  for label, t, sc in zip(labels, types, scatterers):
    # the CIF label may carry a residue suffix (GetResiLabel), the scatterer has the plain name
    if not label.lower().startswith(sc.label.lower()):
      raise RuntimeError("CIF atom %s paired with scatterer %s" % (label, sc.label))
    v = (sc.fp, sc.fdp)
    if max(abs(a - b) for a, b in zip(per_type.setdefault(t, v), v)) > 1e-6:
      per_site.append((label, v))
    if sc.anharmonic_adp:
      anharm.append((label, list(sc.anharmonic_adp.data())))
  with open(path, "a") as out:
    # data() is C (10) then D (15) for order 4, in the order of the tensor_constraints indices
    for tag, idx, sl in (("C", t3c.indices(), slice(0, 10)), ("D", t4c.indices(), slice(10, 25))):
      rows = [(label, d[sl]) for label, d in anharm if len(d) > sl.start]
      if rows:
        out.write("\nloop_\n  _atom_site_anharm_GC_%s_label\n" % tag)
        for ijk in flex.rows(idx):
          out.write("  _atom_site_anharm_GC_%s_%s\n" % (tag, "".join(str(j + 1) for j in ijk)))
        for label, d in rows:
          out.write("  %s %s\n" % (label, " ".join("%.10g" % x for x in d)))
    out.write("\nloop_\n  _atom_type_symbol\n  _atom_type_scat_dispersion_real\n"
              "  _atom_type_scat_dispersion_imag\n")
    for t, (fp, fdp) in sorted(per_type.items()):
      out.write("  %s %.6f %.6f\n" % (t, fp, fdp))
    if per_site:
      out.write("\nloop_\n  _atom_site_dispersion_label\n  _atom_site_dispersion_real\n"
                "  _atom_site_dispersion_imag\n")
      for label, (fp, fdp) in per_site:
        out.write("  %s %.6f %.6f\n" % (label, fp, fdp))


def _grown():
  return olx.xf.latt.IsGrown() == 'true'


def _write_grown_xyz(path):
  """The grown model as Olex2 shows it; NoSpherA2 matches it against the CIF's asymmetric unit
  (cell::grow_asym_atoms) and fits the whole cluster. Q peaks are dropped from the file, not killed:
  Kill $Q (as in Wfn_Job.write_xyz_file) collapses the grown model back to the asymmetric unit."""
  olx.File(path, p=10)
  with open(path) as f:
    lines = f.read().splitlines()
  atoms = [l for l in lines[2:] if l.split() and l.split()[0] != "Q"]
  with open(path, "w") as f:
    f.write("\n".join([str(len(atoms)), lines[1]] + atoms) + "\n")


def _write_settings(path, n_params):
  """The settings file NoSpherA2 reads with -XCW_settings (XCW.cpp), one keyword per line."""
  from cctbx_olex_adapter import OlexCctbxAdapter
  adapter = OlexCctbxAdapter()
  if adapter.exti is not None:
    # Olex2 counts EXTI, NoSpherA2's n_params() adds the refined coefficients itself
    n_params -= 1 if adapter.exti_aniso is None else 6
  lines = [
    str(_param("scf_preset", "normal")),
    str(_param("conv_preset", "normal_conv")),
    "params %d" % n_params,
    "basis_set %s" % _param("basis_name", nsa2_get_param("basis_name")),
  ]
  if _grown():
    lines.append("grown")
  if adapter.exti is not None:
    # SHELX EXTI on the same 0.001 lambda^3 / sin 2theta scale, refined on from Olex2's value
    # the anisotropic one starts from Olex2's tensor, X11 X22 X33 X12 X13 X23
    # an older NoSpherA2 keeps only the last of six numbers, so it gets aniso from tr(X)/3
    start = "%.8g" % adapter.exti
    if adapter.exti_aniso is not None:
      start = "aniso " + (" ".join("%.8g" % x for x in adapter.exti_aniso) if _help_has(b"X11 X22 X33 X12 X13 X23", os.path.dirname(os.path.abspath(path)))
                          else "%.8g" % (sum(adapter.exti_aniso[:3])/3))
    lines += ["extinction shelx " + start,
              "wavelength %.6f" % adapter.wavelength]
  if _param("basis_adv") == True:
    folder = os.path.dirname(os.path.abspath(path))
    if not _help_has(b"basis_overrides <file>", folder):
      raise RuntimeError("This NoSpherA2 executable does not support XCW advanced bases; install a build with basis_overrides support.")
    from basis_set_api import get_basis_overrides_json
    import olexex
    from utilities import ELEMENTS_BY_SYMBOL
    atoms = olexex.OlexRefinementModel()._atoms
    present = {ELEMENTS_BY_SYMBOL[atom['type']] for atom in atoms}
    data = get_basis_overrides_json(str(_param("basis_adv_string", "")), present)
    filename = "xcw_basis_overrides.json"
    with open(os.path.join(folder, filename), "w") as out:
      json.dump(data, out, indent=2)
      out.write("\n")
    lines.append("basis_overrides %s" % filename)
  if _param("df_basis"):
    lines.append("df_basis %s" % _param("df_basis"))
  lines.append("max_iter %d" % int(_param("max_iter", 100)))
  lines.append(str(_param("target", "F")))
  if _param("weighted") == True:
    lines.append("weighted")
  weight = str(_param("weight", "sigma"))
  if weight == "refinement":
    # Olex2's own scheme, read as refinement.py reads it; new_shelx = WGHT optimised = shelx_opt
    scheme = str(OV.GetParam("snum.refinement.weighting_scheme", "default"))
    weight = {"default": "shelx", "shelx": "shelx", "new_shelx": "shelx_opt", "sigma": "sigma", "unity": "unit",
              "unit": "unit", "stl": "stl", "sin_theta_over_lambda": "stl"}.get(scheme)
    if weight is None:
      print("XCW: weighting scheme '%s' has no XCW counterpart, using sigma" % scheme)
      weight = "sigma"
  if weight != "sigma":
    # Olex2's WGHT a b (missing ones as in get_shelxl_weighting: a 0.1, b 0); shelx keeps them fixed,
    # shelx_opt starts from them and re-optimises after every lambda step; stl takes a as its exponent,
    # as Olex2's get_sin_theta_over_lambda_weighting does. Every scheme sits on top of either target.
    wght = list(adapter.olx_atoms.model['weight'])
    a, b = (wght + [0.1, 0.0][len(wght):])[:2]
    lines.append({"shelx": "weight shelx %.8g %.8g" % (a, b), "shelx_opt": "weight shelx_opt %.8g %.8g" % (a, b),
                  "unit": "weight unit", "stl": "weight stl %.8g" % a, "chebyshev_opt": "weight chebyshev_opt 3",
                  "robust": "weight robust sigma"}[weight])
  lines.append("charge %d" % _charge())
  lines.append("mult %d" % _mult())
  lines.append(str(_param("reference", "rhf")))
  lines.append("start %s" % _param("start", 0.0))
  lines.append("step_size %s" % _param("step_size", 0.01))
  lines.append("end %s" % _param("end", 1.0))
  if int(_param("i_tensor_mb", 0) or 0) > 0:
    lines.append("i_tensor_mb %d" % int(_param("i_tensor_mb")))
  # whatever the user typed into "Extra settings", one line per ; (or newline)
  for extra in str(_param("extra_settings", "") or "").replace(";", "\n").splitlines():
    if extra.strip():
      lines.append(extra.strip())
  with open(path, "w") as out:
    out.write("\n".join(lines) + "\n")


def _args(folder, name, settings):
  exe = _executable()
  args = [exe, "-do_XCW", "-cif", name + ".cif", "-hkl", name + ".hkl", "-XCW_settings", settings,
          "-cpus", str(nsa2_get_param("ncpus")), "-mem", str(float(nsa2_get_param("mem")) * 1000), "-no_date",
          "-charge", str(_charge()), "-mult", str(_mult())]
  if _grown():
    args += ["-xyz", name + ".xyz"]
  if _param("gaussian_halt") == True:
    args.append("-xcw_gaussian_halt")
  # the GUI value is I/sigma(I); sigma(I) = 2 F sigma(F), so the same reflections are F/sigma(F) >= 2x for target F
  cutoff = float(_param("strong_cutoff", 2.0))
  if str(_param("target", "F")) == "F":
    cutoff *= 2
  args += ["-xcw_strong_cutoff", "%g" % cutoff]
  if _param("incremental") == True:
    args.append("-xcw_incremental")
  args += ["-xcw_int_precision", str(_param("int_precision", 1e-10))]
  if _param("extrapolate", True) != True:
    args.append("-no_xcw_extrapolate")
  if _param("use_gpu") != True:
    args.append("-no_gpu")
  from utilities import ri_fit_args, twin_law_args
  # the twin mates only widen the written table; the fit stays on the measured reflections and ignores BASF
  twin = twin_law_args()
  if twin:
    args += twin
    print("XCW: twin laws passed for the table only - the fit ignores BASF (exact for an inversion twin "
          "apart from the anomalous terms, approximate for a merohedral twin)")
  partition = str(_param("partition", "hirshfeld"))
  if partition in ("becke", "tfvc", "mbis", "embis"):
    args.append("-" + partition)
  tshb = _param("tshb") == True
  if partition == "ri" or tshb:
    args += ri_fit_args()
  if partition == "ri":
    args += ["-xcw_partition", "ri"]
  if tshb:
    args.append("-tshb")
  return args


class _Runner(threading.Thread):
  def __init__(self, args, folder):
    threading.Thread.__init__(self)
    self.args = args
    self.folder = folder

  def run(self):
    olex_core.IncRunningThreadsCount()
    try:
      env = dict(os.environ)
      from utilities import occ_data_path
      env["OCC_DATA_PATH"] = occ_data_path(OV.GetVar("NoSpherA2"))
      startinfo = None
      flags = 0
      if sys.platform[:3] == "win":
        from subprocess import STARTUPINFO, STARTF_USESHOWWINDOW, SW_HIDE
        startinfo = STARTUPINFO()
        startinfo.dwFlags |= STARTF_USESHOWWINDOW
        startinfo.wShowWindow = SW_HIDE
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
      with open(os.path.join(self.folder, "XCW_console.log"), "w") as log:
        _state["proc"] = subprocess.Popen(self.args, cwd=self.folder, stdout=log, stderr=subprocess.STDOUT,
                                          startupinfo=startinfo, creationflags=flags, env=env)
        rc = _state["proc"].wait()
      _state["message"] = "" if rc == 0 else "NoSpherA2 exited with %d, see NoSpherA2.log in %s" % (rc, _folder)
    except Exception:
      sys.stderr.formatExceptionInfo()
      _state["message"] = "failed to start NoSpherA2"
    finally:
      _state["proc"] = None
      olex_core.DecRunningThreadsCount()
      olx.Schedule(1, "spy.NoSpherA2.xcw_finished()")


def _log_lines():
  path = os.path.join(_job_dir(), "NoSpherA2.log")
  if not os.path.isfile(path):
    return []
  try:
    with open(path, "r", errors="replace") as fh:
      return fh.read().splitlines()
  except Exception:
    return []


def _last_lambda_row(lines):
  """The last 'Lambda ... ' data row; the header is tab separated, the rows start with a number."""
  in_table = False
  last = ""
  for line in lines:
    if line.startswith("Lambda"):
      in_table = True
      continue
    if in_table:
      s = line.strip()
      if s and (s[0].isdigit() or s[0] == "-"):
        last = " ".join(s.split())
      elif s:
        in_table = False
  return last


def xcw_status():
  t = _state["thread"]
  if t is not None and t.is_alive():
    row = _last_lambda_row(_log_lines())
    return "running: " + row if row else "running"
  if _state["message"]:
    return _state["message"]
  for line in reversed(_log_lines()):
    if line.startswith("Recommended halting lambda"):
      return line.strip()
    if line.startswith("Finished XCW"):
      return "finished, no halting lambda reported"
  return "not run"


def xcw_tscb_list():
  """The NA2_<lambda>.tscb/.tshb files of the last run as combo items, newest run only."""
  files = sorted(glob.glob(os.path.join(_job_dir(), "NA2_*.tscb")) + glob.glob(os.path.join(_job_dir(), "NA2_*.tshb")))
  return ";".join(os.path.basename(f) for f in files)


def xcw_run():
  """Writes cif, hkl and the settings file, then starts NoSpherA2 -do_XCW in the background."""
  t = _state["thread"]
  if t is not None and t.is_alive():
    print("XCW: a job is still running")
    return
  name = _name()
  folder = _job_dir()
  if os.path.isdir(folder):
    # the previous run moves to backup_N, as tidy_wfn_jobs_folder does for Wfn_job
    files = [f for f in os.listdir(folder) if not f.startswith("backup_")]
    if files:
      n = 1
      while os.path.exists(os.path.join(folder, "backup_%d" % n)):
        n += 1
      backup = os.path.join(folder, "backup_%d" % n)
      os.mkdir(backup)
      for f in files:
        try:
          shutil.move(os.path.join(folder, f), os.path.join(backup, f))
        except OSError as e:
          print("XCW: could not back up %s: %s" % (f, e))
  else:
    os.makedirs(folder)
  n_params = _n_params()
  if n_params <= 0:
    print("XCW: the number of refined parameters is unknown - run a refinement first or set Params")
    return
  try:
    olex.m("CifCreate_4NoSpherA2")
    shutil.move(os.path.join(OV.FilePath(), name + ".cif_NoSpherA2"), os.path.join(folder, name + ".cif"))
    _append_model(os.path.join(folder, name + ".cif"))
    _write_hkl(os.path.join(folder, name + ".hkl"))
    if _grown():
      _write_grown_xyz(os.path.join(folder, name + ".xyz"))
    settings = name + "_xcw_settings.txt"
    _write_settings(os.path.join(folder, settings), n_params)
  except Exception as e:
    _state["message"] = "could not prepare the input: %s: %s" % (type(e).__name__, e)
    print("XCW: %s" % _state["message"])
    sys.stderr.formatExceptionInfo()
    return
  args = _args(folder, name, settings)
  with open(os.path.join(folder, "XCW_command.txt"), "w") as out:
    out.write(" ".join(args) + "\n")
  _state["message"] = ""
  nsa2_set_param("XCW.selected_tscb", "")
  _state["thread"] = _Runner(args, folder)
  _state["thread"].start()
  print("XCW: fitting %s in %s with %d parameters, lambda %s to %s step %s" % (
    _param("basis_name", nsa2_get_param("basis_name")), _folder, n_params,
    _param("start", 0.0), _param("end", 1.0), _param("step_size", 0.01)))


def xcw_stop():
  p = _state["proc"]
  if p is None:
    print("XCW: nothing is running")
    return
  try:
    p.kill()
    _state["message"] = "stopped"
    print("XCW: job stopped")
  except Exception as e:
    print("XCW: could not stop the job: %s" % e)


def xcw_finished():
  _state["thread"] = None
  tscbs = xcw_tscb_list()
  if tscbs:
    last = tscbs.split(";")[-1]
    nsa2_set_param("XCW.selected_tscb", last)
    print("XCW: %s - %d table(s) in %s" % (xcw_status(), len(tscbs.split(";")), _folder))
  elif not _state["message"]:
    _state["message"] = "finished without tables, see NoSpherA2.log in %s" % _folder
  olex.m("html.Update")


def xcw_use_tscb():
  """Copies the chosen table next to the structure and makes it the NoSpherA2 source."""
  from utilities import reset_unused_generator_flags
  from NoSpherA2 import get_NoSpherA2_instance
  chosen = _param("selected_tscb")
  if not chosen:
    print("XCW: choose a table first")
    return
  src = os.path.join(_job_dir(), chosen)
  if not os.path.isfile(src):
    print("XCW: %s not found" % src)
    return
  lam, ext = os.path.splitext(chosen)
  target = "%s_xcw_%s%s" % (_name(), lam.replace("NA2_", ""), ext)
  shutil.copy(src, os.path.join(OV.FilePath(), target))
  nsa2_set_param("source", target)
  reset_unused_generator_flags(target)
  get_NoSpherA2_instance().set_tsc_file_with_metadata(target, "XCW")
  print("XCW: %s is now the tsc source" % target)


for _f in (xcw_run, xcw_stop, xcw_status, xcw_finished, xcw_tscb_list, xcw_use_tscb, xcw_basis_list):
  OV.registerFunction(_f, False, "NoSpherA2")
