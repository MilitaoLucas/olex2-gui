"""
NSA2Folder: the NoSpherA2 runs of the loaded structure as chips; a click
makes that run's table the current one.

Self-contained: NoSpherA2 does not import this. Load it with
  py.run basedir()/util/pyUtil/NoSpherA2/NSA2Folder/start.py
It then adds itself to the GUI index (like a plugin) without changing any
file on disk. The reading of the history is in nsa2_runs.py.
"""
from olexFunctions import OlexFunctions
OV = OlexFunctions()

import os
import sys
import olex
import olx
import OlexVFS

import nsa2_runs

p_path = os.path.dirname(os.path.abspath(__file__))
p_name = "NSA2Folder"
p_scope = "nsa2folder"
p_htm = "nsa2folder"
p_img = [("NoSpherA2-Runs", 'h1')]

from PluginTools import PluginTools as PT

# the h3 block in NoSpherA2's refine interface: its header image and include
_H3_TEXT = "NoSpherA2-Runs"
# (path quoted as add_tool_to_index does it: an install path may have spaces)
_H3_INCLUDE = (r"""<!-- #include h3-NoSpherA2-Runs "'%s'";gui\blocks\tool-h3-off.htm;"""
               r"""image=h3-nosphera2-runs;onclick=;colspan=1;2; -->""")
# inserted before the interface's closing row
_H3_ANCHOR = r"<!-- #include row_table_off gui\blocks\row_table_off.htm;1; -->"
_IMAGE_NAME = "nsa2folder_grid.png"
_MAP_NAME = "nsa2folder_map"
# the second row: the runs of the series opened
_IMAGE_NAME_RUNS = "nsa2folder_runs.png"
_MAP_NAME_RUNS = "nsa2folder_runs_map"
_GREY = (0x9e, 0x9e, 0x9e)
# chip colour per program
_PROGRAM_COLOUR = {
  "ORCA": (0x2b, 0x5c, 0x9e),
  "pTB": (0x30, 0x71, 0x25),
  "xTB": (0x1f, 0x7a, 0x7a),
  "pySCF": (0xc0, 0x6a, 0x0c),
  "Psi4": (0x8a, 0x4b, 0x0f),
  "Tonto": (0x6d, 0x4c, 0x41),
  "DiSCaMB": (0x6a, 0x3d, 0x9a),
  "Thakkar": (0x60, 0x7d, 0x8b),
  "ELMOdb": (0xad, 0x14, 0x57),
  "SALTED": (0x00, 0x83, 0x8f),
  "Gaussian": (0x45, 0x5a, 0x64),
  "XHARPy-QE": (0x9e, 0x3b, 0x2b),
}


def _report(err, what):
  """Print what failed; re-raise while debugging in Wing."""
  print("NSA2Folder: could not %s: %s" % (what, err))
  if hasattr(sys, '_wing_debugger'):
    raise


class NSA2Folder(PT):

  def __init__(self):
    super(NSA2Folder, self).__init__()
    self.p_name = p_name
    self.p_path = p_path
    self.p_scope = p_scope
    self.p_htm = p_htm
    self.p_img = p_img
    self.deal_with_phil(operation='read')
    self.print_version_date()
    self._inject_h3()
    self._cache_key = None
    self._runs = []
    # the series whose runs are shown: the label of its first run
    self._open_series = None
    # can a run be used: (table, mtime, size, model labels) -> (problem, why)
    self._verdicts = {}
    self._ctx = None
    # Tidy mode: a click marks a run for deletion instead of using it
    self._tidy = False
    self._marked = set()
    for f in (self.get_grid_html, self.summary_html, self.use_run, self.refresh, self.toggle_series,
              self.set_columns, self.open_history_folder, self.why, self.set_tidy, self.is_tidy,
              self.set_hide_unusable, self.toggle_mark, self.mark_unusable, self.clear_marks,
              self.delete_marked, self.marked_summary):
      OV.registerFunction(f, False, self.p_scope)

  # -- the GUI ---------------------------------------------------------------
  def load_ressources(self):
    """A skin change or redraw clears the virtual file system: add the block again."""
    self._inject_h3()

  def _inject_h3(self):
    """Add our h3 block to NoSpherA2's refine interface -- in Olex2's virtual
    file system only: the file on disk is not changed, and without this
    folder (nothing loads this module) the block is not there."""
    if not OV.HasGUI():
      return
    from gui.tools import make_single_gui_image
    make_single_gui_image(_H3_TEXT, img_type='h3')
    olx.FlushFS()
    line = _H3_INCLUDE % os.path.join(self.p_path, self.p_htm + ".htm")
    rel = os.path.join("util", "pyUtil", "NoSpherA2", "NoSpherA2_refine_interface.htm")
    base = OV.BaseDir()
    disk = os.path.join(base, rel)
    try:
      with open(disk, 'r', encoding='utf-8') as f:
        txt = f.read()
    except (IOError, OSError) as err:
      _report(err, "read %s" % disk)
      return
    if _H3_ANCHOR not in txt:
      print("NSA2Folder: NoSpherA2_refine_interface.htm has changed; not added to the GUI")
      return
    txt = txt.replace(_H3_ANCHOR, line + "\n" + _H3_ANCHOR, 1)
    # the interface is included as ..\util\pyUtil\NoSpherA2\... from etc;
    # cover the ways that path may be spelled as a VFS key
    keys = {disk, disk.replace("\\", "/"),
            os.path.join(base, "etc", "..", rel), (base + "/etc/../" + rel).replace("\\", "/")}
    for k in keys:
      OlexVFS.write_to_olex(k, txt, 0)
    # the Tidy row, included by this name (#includeif): a bare VFS name, so
    # that an install path with spaces need not be quoted
    try:
      with open(os.path.join(self.p_path, "nsa2folder-tidy.htm"), 'r', encoding='utf-8') as f:
        OlexVFS.write_to_olex("nsa2folder-tidy.htm", f.read(), 0)
    except (IOError, OSError) as err:
      _report(err, "read nsa2folder-tidy.htm")
    self._remove_old_h2()

  @staticmethod
  def _remove_old_h2():
    """The first version added an h2 tool to the Tools index; drop it this session."""
    index = r'%s/etc/gui/blocks/index-tools.htm' % OV.BaseDir()
    t = OlexVFS.read_from_olex(index)
    if not t:
      return
    t = t.decode() if isinstance(t, bytes) else t
    if 'NSA2Folder' in t:
      t = "\n".join(l for l in t.splitlines() if 'NSA2Folder' not in l)
      OlexVFS.write_to_olex(index, t, 0)

  # -- the structure -------------------------------------------------------
  @staticmethod
  def _structure():
    """(folder, name) of the loaded structure, or (None, None)."""
    try:
      d, n = OV.FilePath(), OV.FileName()
    except Exception as err:
      _report(err, "read the structure name")
      return None, None
    if not d or not n or not os.path.isdir(d):
      return None, None
    return d, n

  def _scan(self):
    d, n = self._structure()
    if not d:
      self._runs = []
      return d, n, []
    root = nsa2_runs.history_root(d)
    top = [os.path.join(d, n + e) for e in nsa2_runs.TABLE_ENDINGS]
    key = (d, n,
           os.path.getmtime(root) if os.path.isdir(root) else None,
           tuple((os.path.getmtime(t), os.path.getsize(t)) if os.path.exists(t) else None
                 for t in top))
    if key != self._cache_key:
      self._runs = nsa2_runs.scan(d, n)
      self._cache_key = key
    return d, n, self._runs

  @staticmethod
  def _active(d, n, runs):
    return nsa2_runs.active_index(runs, d, n)

  # -- actions -------------------------------------------------------------
  def refresh(self):
    self._cache_key = None
    self._verdicts = {}
    self._ctx = None
    OV.UpdateHtml()

  def set_columns(self, value):
    try:
      OV.SetParam('nsa2folder.columns', max(1, min(12, int(value))))
      self.deal_with_phil(operation='save')
    except ValueError:
      print("NSA2Folder: columns must be a number")
    OV.UpdateHtml()

  def open_history_folder(self):
    d, n = self._structure()
    if d:
      root = nsa2_runs.history_root(d)
      olx.Shell(root if os.path.isdir(root) else d)

  def use_run(self, idx, update=True):
    """Make run `idx` (as shown) the current one: its table becomes the
    'Source of tsc', NoSpherA2 Options opens on it, and the structure is
    refined against it at once (without recalculating). A table switched in
    without a refinement leaves res, CIF and history describing the table
    before it."""
    d, n, runs = self._scan()
    try:
      run = runs[int(idx)]
    except (ValueError, IndexError):
      print("NSA2Folder: no run %s" % idx)
      return
    if self._tidy:
      self.toggle_mark(idx)
      return
    # a label table whose labels the model no longer has is followed onto the
    # atoms by position; worked out before anything is copied, so that a run
    # that cannot be used leaves the one in use alone
    ids = None
    problem = self._label_problem(run["table"], self._model_labels())
    if problem:
      ids, why = self._ids_from_positions(run)
      if ids is None:
        print("NSA2Folder: %s cannot be used with the model as it is now: %s, and %s. "
              "Nothing was changed." % (run["label"], problem, why))
        return
    try:
      table = nsa2_runs.switch_to(d, n, run)
    except (IOError, OSError) as err:
      _report(err, "switch to %s" % run["label"])
      return
    if not table:
      print("NSA2Folder: %s has no table" % run["label"])
      return
    if ids is not None:
      try:
        from tsc_scatterer_resync import update_scatterers_in_file
        update_scatterers_in_file(table, ids)
      except Exception as err:
        _report(err, "key %s by atom positions" % os.path.basename(table))
        return
      print("NSA2Folder: %s names atoms the model no longer has; its columns were "
            "matched to the atoms by element and position instead." % run["label"])
    name = os.path.basename(table)
    try:
      # as choosing the file under 'Source of tsc' does (change_tsc_generator),
      # but keeping where the table came from as its origin
      from utilities import nsa2_adopt_tsc_file, reset_unused_generator_flags
      from variableFunctions import nsa2_set_param
      nsa2_set_param('source', "  " + name)
      reset_unused_generator_flags(name)
      # the header's own origin keeps the program name the CIF cites (and its version)
      header = nsa2_runs.read_table_header(table)
      program = header.get("origin") or (run["program"] if run["program"] != "?" else "unknown program")
      nsa2_adopt_tsc_file(name, origin="%s (history %s)" % (program, run["label"]),
                          normalise=False)
      nsa2_set_param('Calculate', False)
    except Exception as err:
      _report(err, "select %s in NoSpherA2" % name)
      return
    self._cache_key = None
    print("NSA2Folder: now using %s from %s as the source of tsc; refining against it."
          % (name, run["label"]))
    try:
      # open NoSpherA2 Options on it (closing first rebuilds the block)
      OV.SetItemState("h3-NoSpherA2-extras 2")
      OV.SetItemState("h3-NoSpherA2-extras 1")
    except Exception as err:
      _report(err, "open NoSpherA2 Options")
    self._check_h_model(table)
    try:
      olex.m("refine")
    except Exception as err:
      _report(err, "refine against %s" % name)
    if update:
      OV.UpdateHtml()

  # -- can a run be used? ----------------------------------------------------
  @staticmethod
  def _model_labels():
    return tuple(str(olx.xf.au.GetAtomName(i)) for i in range(int(olx.xf.au.GetAtomCount())))

  def _context(self):
    """The model as the matching needs it, kept until its labels change:
    dict(labels, ids, uc, orth, ops), or None when it cannot be read."""
    labels = self._model_labels()
    if self._ctx is not None and self._ctx["labels"] == labels:
      return self._ctx
    try:
      from olexex import OlexRefinementModel
      from aaff import get_current_scatter_ids, get_unit_cell
      from cctbx import sgtbx
      model = OlexRefinementModel()
      ids = get_current_scatter_ids(model)
      uc = get_unit_cell(model)
      group = sgtbx.space_group(str(olx.xf.au.GetCellSymm("hall")))
    except Exception as err:
      _report(err, "read the model")
      return None
    m = uc.orthogonalization_matrix()
    ops = []
    for op in group.all_ops():
      r = op.r().as_double()
      ops.append(((r[0:3], r[3:6], r[6:9]), op.t().as_double()))
    self._ctx = dict(labels=labels, ids=ids, uc=uc, orth=(m[0:3], m[3:6], m[6:9]), ops=ops)
    return self._ctx

  @staticmethod
  def _label_problem(table, model):
    """Why the refinement could not use `table` by its labels, or ''.

    A table that names its columns by label (older NoSpherA2 tables, .tsc
    files) only fits while the atoms keep those names: after a renaming
    (O001 -> O1) the refinement stops with ScattererResolutionError, since the
    table itself has nothing else to match its columns on. use_run then
    matches them by the positions the run kept (_ids_from_positions). Tables
    keyed by scatterer id follow the atoms by position anyway and pass. Same
    test as tsc_scatterer_resync.convert_labels_to_ids: case-insensitive,
    with its residue naming-order fallback. `model`: the model's labels."""
    try:
      from tsc_scatterer_resync import read_scatterers, _match_by_residue_triple
      entries = read_scatterers(table)
    except Exception as err:
      # unreadable here: leave the verdict to the refinement
      _report(err, "read the atom labels of %s" % os.path.basename(table))
      return ''
    if not entries or not isinstance(entries[0], str):
      return ''
    have = set(m.upper() for m in model)
    missing = [e for e in entries if e.upper() not in have]
    if not missing or _match_by_residue_triple(entries, list(model), list(range(len(model)))):
      return ''
    return ("its table names %d atom(s) the model no longer has (%s%s)"
            % (len(missing), ", ".join(missing[:5]), ", ..." if len(missing) > 5 else ""))

  def _ids_from_positions(self, run):
    """(scatterer ids for the run's table columns, '') from the positions the
    run was computed for (nsa2_runs.align_columns), or (None, why not)."""
    if run.get("parts", 0) > 1:
      return None, "a disordered run (one wavefunction per part) is not matched by position"
    positions = nsa2_runs.run_positions(run)
    if not positions:
      return None, "the run kept no atom positions to match its columns by"
    ctx = self._context()
    if ctx is None:
      return None, "the model could not be read"
    if len(positions) != len(ctx["ids"]):
      return None, ("its %d atoms are not the model's %d"
                    % (len(positions), len(ctx["ids"])))
    from cctbx import xray
    from cctbx.eltbx import tiny_pse
    try:
      columns = [(tiny_pse.table(el.capitalize()).atomic_number(), ctx["uc"].fractionalize(xyz))
                 for el, xyz in positions]
    except (RuntimeError, ValueError) as err:
      return None, "its positions name an unknown element (%s)" % err
    found = nsa2_runs.align_columns(
      columns, [(i.get_z(), i.get_crd()) for i in ctx["ids"]], ctx["ops"], ctx["orth"])
    if found is None:
      return None, ("its atom positions do not match the model's atoms one to one "
                    "(another model, or atoms added or removed)")
    placed, _worst = found
    model_ids = ctx["ids"]
    return [xray.ext.scatterer_id_big(f[0], f[1], f[2], model_ids[j].get_data(),
                                      model_ids[j].get_z(), 0)
            for j, f in placed], ""

  def _verdict(self, run):
    """('', '') when the run can be used with the model as it is now, else
    (problem, why it cannot be helped). Kept per table file and model labels."""
    try:
      st = os.stat(run["table"])
    except OSError:
      return "its table is gone", "refresh"
    labels = self._model_labels()
    key = (run["table"], st.st_mtime, st.st_size, labels)
    if key not in self._verdicts:
      problem = self._label_problem(run["table"], labels)
      why = self._ids_from_positions(run)[1] if problem else ''
      self._verdicts[key] = (problem, why) if why else ('', '')
    return self._verdicts[key]

  def _usable(self, run):
    return not self._verdict(run)[0]

  def why(self, idx):
    _d, _n, runs = self._scan()
    try:
      run = runs[int(idx)]
    except (ValueError, IndexError):
      return
    problem, why = self._verdict(run)
    if problem:
      print("NSA2Folder: %s cannot be used with the model as it is now: %s, and %s."
            % (run["label"], problem, why))

  @staticmethod
  def _check_h_model(table):
    """Warn when the table was computed for other H positions than the model
    now has (riding vs free H); the refinement would still run against it."""
    try:
      from utilities import nsa2_read_settings_header, nsa2_hydrogen_model,         nsa2_hydrogen_model_difference
      then = (nsa2_read_settings_header(table) or {}).get('H_MODEL')
      if not then:
        return
      diff = nsa2_hydrogen_model_difference(then, nsa2_hydrogen_model())
      if diff:
        print("NSA2Folder: WARNING - this table was made for another hydrogen model: %s. "
              "Recalculate (Update Table on) to match the current model, or refine "
              "against it knowingly." % diff)
    except Exception as err:
      _report(err, "compare the hydrogen model with %s" % os.path.basename(table))

  # -- hiding and tidying up ---------------------------------------------------
  @staticmethod
  def _flag(state):
    return str(state).lower() in ("true", "1")

  def set_hide_unusable(self, state):
    OV.SetParam('nsa2folder.hide_unusable', self._flag(state))
    self.deal_with_phil(operation='save')
    OV.UpdateHtml()

  def set_tidy(self, state):
    self._tidy = self._flag(state)
    if not self._tidy:
      self._marked = set()
    OV.UpdateHtml()

  def is_tidy(self):
    return self._tidy

  def toggle_mark(self, idx):
    _d, _n, runs = self._scan()
    try:
      run = runs[int(idx)]
    except (ValueError, IndexError):
      return
    if run.get("live"):
      print("NSA2Folder: the latest run is not in the history yet; nothing to delete")
      return
    self._marked ^= {run["label"]}
    OV.UpdateHtml()

  def mark_unusable(self):
    _d, _n, runs = self._scan()
    self._marked |= {r["label"] for r in runs if not r.get("live") and not self._usable(r)}
    OV.UpdateHtml()

  def clear_marks(self):
    self._marked = set()
    OV.UpdateHtml()

  def _marked_runs(self):
    d, n, runs = self._scan()
    active = self._active(d, n, runs)
    marked = [r for i, r in enumerate(runs)
              if r["label"] in self._marked and not r.get("live") and i != active]
    return d, marked

  def delete_marked(self):
    """Delete the history folders of the runs marked, after asking. The run in
    use and the latest, not yet archived one are never deleted."""
    d, marked = self._marked_runs()
    if not marked:
      print("NSA2Folder: no runs marked (the run in use is never deleted)")
      return
    size = sum(nsa2_runs.run_size(r) for r in marked)
    msg = ("Delete %d NoSpherA2 run%s (%s) from the history of %s?\n\n"
           "Their tables, logs and wavefunctions are removed for good."
           % (len(marked), "s" if len(marked) > 1 else "", nsa2_runs.human_size(size),
              OV.StructureName()))
    needed = self._needed_by_history(marked)
    if needed:
      msg += ("\n\n%d History %s refined against them: going back to %s will need a new calculation."
              % (needed, "entries were" if needed > 1 else "entry was", "those" if needed > 1 else "it"))
    if olx.Alert("Delete NoSpherA2 runs", msg, "YN", False) != 'Y':
      return
    done = 0
    for r in marked:
      try:
        nsa2_runs.delete_run(d, r)
        done += 1
      except (OSError, ValueError) as err:
        _report(err, "delete %s" % r["label"])
    print("NSA2Folder: deleted %d run%s, %s freed"
          % (done, "s" if done != 1 else "", nsa2_runs.human_size(size)))
    self._marked = set()
    self._cache_key = None
    OV.UpdateHtml()

  @staticmethod
  def _needed_by_history(runs):
    """How many History entries were refined against the tables of these runs."""
    try:
      import History
      import history_lanes
      if not History.tree:
        return 0
      return len({n.name for r in runs for n in history_lanes.entries_of_run(History.tree, r)})
    except Exception as err:
      _report(err, "look up the runs in the History")
      return 0

  def marked_summary(self):
    """'n marked, size' for the Tidy row."""
    _d, marked = self._marked_runs()
    if not marked:
      return "<font color='grey'>click runs to mark them</font>"
    size = sum(nsa2_runs.run_size(r) for r in marked)
    return "<b>%d marked</b>, %s" % (len(marked), nsa2_runs.human_size(size))

  # -- html ----------------------------------------------------------------
  @staticmethod
  def _int_param(name, default):
    try:
      v = OV.GetParam(name)
      return int(v) if v not in (None, '') else default
    except Exception:
      return default

  def _available_width(self):
    pw = self._int_param('gui.htmlpanelwidth', 400)
    pw -= self._int_param('gui.htmlpanelwidth_margin_adjust', 22)
    pw -= self._int_param('gui.html.table_firstcol_width', 8)
    pw -= 12
    return max(pw, 80)

  def summary_html(self):
    d, n, runs = self._scan()
    if not d:
      return "<font color='grey'>No structure loaded</font>"
    if not runs:
      return "<font color='grey'>No NoSpherA2 runs for %s</font>" % n
    groups = nsa2_runs.group(runs)
    size = sum(nsa2_runs.run_size(r) for r in runs)
    bad = sum(1 for r in runs if not self._usable(r))
    return "<b>%d runs</b> in %d series, %s%s" % (
      len(runs), len(groups), nsa2_runs.human_size(size),
      (" &#183; <font color='grey'>%d unusable</font>" % bad) if bad else "")

  def toggle_series(self, gi):
    """Switch to the latest run of series `gi` (unless a run of it is in use
    already) and open its runs in the row below; a second click closes them."""
    d, n, runs = self._scan()
    groups = nsa2_runs.group(runs)
    try:
      gi = int(gi)
      key = groups[gi][0]["label"]
    except (ValueError, IndexError):
      print("NSA2Folder: no series %s" % gi)
      return
    first = sum(len(g) for g in groups[:gi])
    active = self._active(d, n, runs)
    usable = [first + k for k, r in enumerate(groups[gi]) if self._usable(r)]
    if self._tidy or not usable or (active is not None and first <= active < first + len(groups[gi])):
      self._open_series = None if self._open_series == key else key
    else:
      self._open_series = key
      self.use_run(usable[-1], update=False)
    OV.UpdateHtml()

  @staticmethod
  def _program(r):
    prog = r["program"] + ((" " + r["version"]) if r["program"] == "ORCA" and r["version"] else "")
    if r["parts"] > 1:
      prog += ", %d parts" % r["parts"]
    return prog

  @staticmethod
  def _energy_line(s):
    if s["lowest"]:
      return "lowest E"
    if s["delta_kj"] is not None:
      return "+%.1f kJ/mol" % s["delta_kj"]
    if s["energy"] is not None:
      return "E %.4f" % s["energy"]
    if s["gap"] is not None:
      return "gap %.2f eV" % s["gap"]
    return "no energy"

  def _series_chip(self, s, gi, active_series):
    r = s["run"]
    n = len(s["runs"])
    lines = [self._program(r) + (" x%d" % n if n > 1 else ""),
             " ".join(s["changes"]),
             self._energy_line(s)]
    tip = ["series %d: %s, %d run%s" % (gi + 1, self._program(r), n, "s" if n > 1 else "")]
    first, last = s["runs"][0]["time"], r["time"]
    tip.append(first.strftime("%Y-%m-%d %H:%M") + ("" if first == last else last.strftime(" to %H:%M")))
    if r["method"] or r["basis_name"]:
      tip.append("%s/%s" % (r["method"] or "?", r["basis_name"] or "?"))
    if r.get("extra"):
      tip.append(r["extra"])
    if r["charge"] or r["multiplicity"] or r["program"] not in nsa2_runs._OWN_SETTINGS:
      tip.append("charge %s, mult %s" % (r["charge"] or "?", r["multiplicity"] or "?"))
    if r["qmmm"]:
      tip.append("QM/MM")
    if r["relativistic"]:
      tip.append("relativistic")
    if r["solvation"]:
      tip.append("solvent %s" % r["solvation"])
    if s["energy"] is not None:
      tip.append("E = %.6f Eh" % s["energy"])
      if s["delta_kj"] is not None:
        tip.append("lowest of its level of theory" if s["lowest"]
                   else "%.1f kJ/mol above the lowest" % s["delta_kj"])
    elif s["gap"] is not None:
      tip.append("HOMO-LUMO gap %.3f eV (pTB gives no total energy)" % s["gap"])
    usable = [x for x in s["runs"] if self._usable(x)]
    if not usable:
      tip.insert(0, "none of its runs can be used with the model as it is now")
      tip.append("click: show its runs")
    elif self._tidy:
      tip.append("click: show its runs, to mark them")
    else:
      if len(usable) < n:
        tip.append("%d of its runs cannot be used" % (n - len(usable)))
      tip.append("click: use its latest usable run and show its runs")
    marked = sum(1 for x in s["runs"] if x["label"] in self._marked)
    if marked:
      tip.append("%d marked for deletion" % marked)
    return dict(colour=_PROGRAM_COLOUR.get(r["program"], _GREY), lines=lines,
                outline=gi == active_series, live=any(x.get("live") for x in s["runs"]),
                opened=s["runs"][0]["label"] == self._open_series,
                mark=s["lowest"], tip=" - ".join(tip), faded=not usable,
                marked=marked == n,
                href="spy.nsa2folder.toggle_series(%d)" % gi)

  def _run_chip(self, r, k, n, idx, active):
    if r["energy"]:
      third = "E %.4f" % float(r["energy"])
    elif r["gap"]:
      third = "gap %.2f eV" % float(r["gap"])
    else:
      third = "-"
    tip = [r["label"], self._program(r), "run %d of %d" % (k, n)]
    if r["energy"]:
      tip.append("E = %s Eh" % r["energy"])
    if not r["header"]:
      tip.append("no settings in table, from log")
    size = nsa2_runs.run_size(r)
    if size:
      tip.append(nsa2_runs.human_size(size))
    problem, why = self._verdict(r)
    marked = r["label"] in self._marked
    if problem:
      tip.insert(0, "cannot be used: %s, and %s" % (problem, why))
    if self._tidy:
      if r.get("live"):
        tip.append("the latest run is not in the history: nothing to delete")
        href = "spy.nsa2folder.why(%d)" % idx
      else:
        tip.append("click: %s" % ("unmark" if marked else "mark for deletion"))
        href = "spy.nsa2folder.toggle_mark(%d)" % idx
    elif problem:
      tip.append("click: say why")
      href = "spy.nsa2folder.why(%d)" % idx
    else:
      tip.append("click: make this run's table the source of tsc")
      href = "spy.nsa2folder.use_run(%d)" % idx
    return dict(colour=_PROGRAM_COLOUR.get(r["program"], _GREY),
                lines=["run %d/%d" % (k, n), r["time"].strftime("%H:%M:%S"), third],
                outline=idx == active, live=bool(r.get("live")), mark=False,
                faded=bool(problem), marked=marked,
                tip=" - ".join(tip), href=href)

  def _font(self, size):
    from PIL import ImageFont
    fonts = os.path.join(OV.BaseDir(), 'etc', 'gui', 'fonts')
    for c in (os.path.join(fonts, 'VeraBd.ttf'), os.path.join(fonts, 'Vera.ttf'),
              'arialbd.ttf', 'arial.ttf'):
      try:
        return ImageFont.truetype(c, size)
      except (IOError, OSError):
        continue
    return ImageFont.load_default()

  @staticmethod
  def _tw(draw, t, font):
    # Olex2 ships Pillow 7: no textbbox there
    if hasattr(draw, 'textbbox'):
      b = draw.textbbox((0, 0), t, font=font)
      return b[2] - b[0]
    return font.getsize(t)[0]

  @staticmethod
  def _rounded(draw, box, r, fill):
    """A filled rounded rectangle; drawn by hand on Pillow 7 (no rounded_rectangle)."""
    x0, y0, x1, y1 = box
    if hasattr(draw, 'rounded_rectangle'):
      draw.rounded_rectangle(box, radius=r, fill=fill)
      return
    d = 2 * r
    draw.rectangle([x0 + r, y0, x1 - r, y1], fill=fill)
    draw.rectangle([x0, y0 + r, x1, y1 - r], fill=fill)
    draw.pieslice([x0, y0, x0 + d, y0 + d], 180, 270, fill=fill)
    draw.pieslice([x1 - d, y0, x1, y0 + d], 270, 360, fill=fill)
    draw.pieslice([x0, y1 - d, x0 + d, y1], 90, 180, fill=fill)
    draw.pieslice([x1 - d, y1 - d, x1, y1], 0, 90, fill=fill)

  def _fit(self, draw, text, font, w):
    if self._tw(draw, text, font) <= w:
      return text
    while text and self._tw(draw, text + '...', font) > w:
      text = text[:-1]
    return text + '...'

  def _render(self, chips, avail_w, image_name):
    """The chips in reading order, `nsa2folder.columns` per row, saved as
    `image_name`. Returns (w, h, areas)."""
    from PIL import Image, ImageDraw
    cols = max(1, self._int_param('nsa2folder.columns', 4))
    ch = self._int_param('nsa2folder.chip_height', 46)
    gap, margin = 5, 2
    cw = max(36, (avail_w - 2 * margin - (cols - 1) * gap) // cols)
    rows = max(1, (len(chips) + cols - 1) // cols)
    img_h = 2 * margin + rows * ch + (rows - 1) * gap
    try:
      bg = tuple(OV.GetParam('gui.html.table_bg_colour').rgb) + (255,)
    except Exception:
      bg = (255, 255, 255, 255)
    try:
      hl = tuple(OV.GetParam('gui.html.highlight_colour').rgb) + (255,)
    except Exception:
      hl = (0xff, 0xa5, 0x00, 255)
    white = (255, 255, 255, 255)
    # text on a chip that cannot be used: half way to the background
    dim = tuple(int(round(255 * 0.55 + b * 0.45)) for b in bg[:3]) + (255,)
    try:
      red = tuple(OV.GetParam('gui.red').rgb) + (255,)
    except Exception:
      red = (0xd6, 0x26, 0x13, 255)
    im = Image.new('RGBA', (avail_w, max(img_h, ch)), bg)
    draw = ImageDraw.Draw(im)
    font = self._font(10 if cols <= 4 else 8)
    try:
      asc, desc = font.getmetrics()
      lh = asc + desc
    except Exception:
      lh = 12
    areas = []
    for idx, c in enumerate(chips):
      row, col = divmod(idx, cols)
      y = margin + row * (ch + gap)
      x0 = margin + col * (cw + gap)
      x1, y1 = x0 + cw, y + ch
      colour = c["colour"] + (255,)
      if c.get("faded"):
        # cannot be used: most of the way to the background
        colour = tuple(int(round(a * 0.35 + b * 0.65)) for a, b in zip(c["colour"], bg[:3])) + (255,)
      if c.get("marked"):
        # marked for deletion: a red frame
        self._rounded(draw, [x0, y, x1, y1], 6, red)
        self._rounded(draw, [x0 + 3, y + 3, x1 - 3, y1 - 3], 4, colour)
      elif c["outline"]:
        # the outline: the highlight colour, the chip drawn 3 px inside it
        self._rounded(draw, [x0, y, x1, y1], 6, hl)
        self._rounded(draw, [x0 + 3, y + 3, x1 - 3, y1 - 3], 4, colour)
      else:
        self._rounded(draw, [x0, y, x1, y1], 6, colour)
      if c["live"]:
        draw.text((x1 - 10, y + 1), "*", font=font, fill=white)
      if c.get("marked"):
        # and a cross in the corner
        draw.line([x1 - 13, y + 5, x1 - 6, y + 12], fill=red, width=2)
        draw.line([x1 - 13, y + 12, x1 - 6, y + 5], fill=red, width=2)
      if c["mark"]:
        # the lowest energy: a dot in the corner, besides its text
        draw.ellipse([x0 + 5, y + 5, x0 + 11, y + 11], fill=hl)
      if c.get("opened"):
        # its runs are the row below: a notch pointing down at them
        xm = (x0 + x1) // 2
        draw.polygon([(xm - 5, y1 - 6), (xm + 5, y1 - 6), (xm, y1 - 1)], fill=white)
      ty = y + (ch - lh * len(c["lines"])) / 2
      for ln in c["lines"]:
        ln = self._fit(draw, ln, font, cw - 8)
        draw.text((x0 + (cw - self._tw(draw, ln, font)) / 2, ty), ln, font=font,
                  fill=dim if c.get("faded") else white)
        ty += lh
      areas.append((x0, y, x1, y1, c["href"], c["tip"]))
    OlexVFS.save_image_to_olex(im, image_name, 1)
    return avail_w, max(img_h, ch), areas

  def _image_html(self, chips, avail_w, image_name, map_name):
    w, h, areas = self._render(chips, avail_w, image_name)
    out = ["<zimg border='0' src='%s' usemap='%s' width='%d' height='%d'>"
           % (image_name, map_name, w, h), '<map name="%s">' % map_name]
    for x0, y0, x1, y1, href, tip in areas:
      out.append('<area shape="rect" coords="%d,%d,%d,%d" href="%s" target="%s">'
                 % (x0, y0, x1, y1, href, tip.replace('"', "'")))
    out.append('</map>')
    return out

  def get_grid_html(self):
    d, n, runs = self._scan()
    if not runs:
      return ""
    groups = nsa2_runs.group(runs)
    series = nsa2_runs.describe(groups)
    active = self._active(d, n, runs)
    # the index of each series' first run, as use_run() counts runs
    first, active_series = [], None
    k = 0
    for gi, g in enumerate(groups):
      first.append(k)
      if active is not None and k <= active < k + len(g):
        active_series = gi
      k += len(g)
    avail = self._available_width()
    # hidden: runs that cannot be used -- shown all the same while tidying,
    # so that they can be marked
    hide = bool(OV.GetParam('nsa2folder.hide_unusable')) and not self._tidy
    shown = [gi for gi, g in enumerate(groups)
             if not hide or any(self._usable(r) for r in g)]
    if not shown:
      return "<font color='grey'>No run can be used with the model as it is now "              "(untick Hide unusable to see them)</font>"
    out = self._image_html([self._series_chip(series[gi], gi, active_series) for gi in shown],
                           avail, _IMAGE_NAME, _MAP_NAME)
    open_gi = next((gi for gi in shown if groups[gi][0]["label"] == self._open_series), None)
    if open_gi is not None:
      g = groups[open_gi]
      out.append("<br><b>Series %d</b> <font color='grey'>(click a run to use its table)</font><br>"
                 % (open_gi + 1))
      out += self._image_html([self._run_chip(r, k + 1, len(g), first[open_gi] + k, active)
                               for k, r in enumerate(g) if not hide or self._usable(r)],
                              avail, _IMAGE_NAME_RUNS, _MAP_NAME_RUNS)
    out.append("<br><font color='grey' size='1'>a chip per series of runs with the same settings, "
               "with what changed &#183; dot: lowest energy of its level of theory, the others in kJ/mol "
               "above it &#183; click: use its latest run, show its runs &#183; outlined: in use &#183; *: latest, not yet archived &#183; faded: cannot be used with the model as it is now (tooltip: why)%s</font>"
               % (" &#183; red cross: marked for deletion" if self._tidy else ""))
    return "\n".join(out)


NSA2Folder_instance = NSA2Folder()
