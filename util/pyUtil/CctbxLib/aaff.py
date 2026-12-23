import os, sys
import olex, olx
from olexex import OlexRefinementModel

from olexFunctions import OV
from variableFunctions import nsa2_get_param, nsa2_set_param
from RunPrg import RunPrg, RunRefinementPrg
from NoSpherA2.utilities import nsa2_validate_tsc_file_integrity, nsa2_check_tsc_origin_known, write_precise_model_file, nsa2_refresh_file_hash, nsa2_flush_ins_header
from tsc_scatterer_resync import ScattererResolutionError, read_scatterers, update_scatterers_in_file, resolve_scatterer_mapping, reorient_moved_columns
import cctbx_controller as cctbx_controller

# sources that can take over after a pTB pre-refinement (source names, leading spaces stripped)
PTB_FOLLOW_UP = ("ORCA", "OCC", "pySCF", "Gaussian", "Psi4")

def _hybrid_ptb_parts():
  """{PART: software as stored} for the Hybrid parts a pTB pre-refinement can stand in for"""
  found = {}
  for p in OV.ListParts() or []:
    if p == 0:
      continue
    s = str(nsa2_get_param('Hybrid.software_Part%d' % p) or '')
    if s.strip().startswith(PTB_FOLLOW_UP):
      found[p] = s
  return found

def _table_identifies_by_id(table_file_name):
  """Does this table name its columns by scatterer id, or by label?"""
  import struct
  try:
    with open(table_file_name, 'rb') as f:
      if table_file_name.endswith('.tshb'):
        from smtbx.structure_factors.direct import tshb
        atoms = tshb.read(table_file_name)[1]      # version 4: keyed by id, as a .tscb
        return bool(atoms) and atoms[0].key is not None
      if table_file_name.endswith('.tscb'):
        head_len = struct.unpack('<i', f.read(4))[0]
        return b'SCATTERER_IDS' in f.read(head_len)
      for line in f:
        if line.lower().startswith(b'scatterer_ids:'):
          return True
        if line.lower().startswith(b'scatterers:'):
          return False
  except (OSError, struct.error):
    pass
  return False


def _write_ids(table_file_name, internal_to_tsc, internal_scatterer_ids):
  """ Write the model's current scatterer ids into an id-keyed table's columns.

  internal_to_tsc maps a model atom to the column describing it, so the
  file-ordered list is built by scattering into it, not by indexing the
  model's ids with a column number. Those two agree only when the file
  and the model happen to be in the same order, which is not the usual
  case: a table is written in whatever order produced it, and a
  generator that treats some atoms separately emits them last.
  Composing this the wrong way round writes each atom's id onto some
  other atom's column, and since it is then saved, every later run
  reads a table whose columns describe the wrong atoms.
  Raises ValueError rather than write a table whose columns would be wrong.
  """
  scatterers_id_file_order = [None] * len(internal_to_tsc)
  for model_index, column in enumerate(internal_to_tsc):
    if column is None or not (0 <= column < len(scatterers_id_file_order)):
      raise ValueError(
        "scatterer %d maps to column %r, which is not a column of this "
        "table" % (model_index, column))
    if scatterers_id_file_order[column] is not None:
      raise ValueError(
        "two scatterers both map to column %d; refusing to write a table "
        "whose columns would describe the wrong atoms" % column)
    scatterers_id_file_order[column] = internal_scatterer_ids[model_index]
  if any(entry is None for entry in scatterers_id_file_order):
    raise ValueError(
      "no scatterer maps to column(s) %s; refusing to write a partly "
      "described table"
      % [i for i, e in enumerate(scatterers_id_file_order) if e is None])
  # Only refresh a table that already identifies its columns by id. A
  # label table needs no refreshing -- a label does not go stale when the
  # atom moves -- and converting one to ids would throw away the only
  # thing that still matches after a rename.
  if _table_identifies_by_id(table_file_name):
    update_scatterers_in_file(table_file_name, scatterers_id_file_order)
    # Record the new hash but do not save here: the shift analysis
    # still needs self.cctbx, and a save can reload the model underneath
    # it. Cycles after this one are covered by the .ins written during
    # setup; the last one is flushed once the loop is done.
    nsa2_refresh_file_hash(table_file_name, flush=False)


def get_current_scatter_ids(model):
    xray_structure = cctbx_controller.create_cctbx_xray_structure(
      [model._cell["a"][0], model._cell["b"][0], model._cell["c"][0], model._cell["alpha"][0], model._cell["beta"][0], model._cell["gamma"][0]],
      "hall: "+str(olx.xf.au.GetCellSymm("hall")),
      model.iterator(),
      restraints_iter=None,
      constraints_iter=None, #self.olx_atoms.constraints_iterator()
      same_iter=None
    ).structure()
    ids = [scatterer.get_id_big(model._atoms[i]['part']) for i, scatterer in enumerate(xray_structure.scatterers())]
    return ids


def get_unit_cell(model):
    from cctbx import uctbx
    cell = model._cell
    return uctbx.unit_cell((cell["a"][0], cell["b"][0], cell["c"][0], cell["alpha"][0], cell["beta"][0], cell["gamma"][0]))


def _settle_riding_atoms():
  """Put riding atoms where the refinement's own constraints place them.

  A CH2's two H are placed on either side of a normal that is a cross product,
  which an improper operation does not invert: after inv, or a move by a
  mirror or centre, the refinement's first cycle swaps them. The table must be
  matched to the sites they will refine at, not to the ones they jump from.
  """
  from refinement import FullMatrixRefine
  fmr = FullMatrixRefine()
  reparam = fmr.run(reparametrisation_only=True)
  if reparam is None:
    raise RuntimeError("the refinement could not be set up")
  reparam.linearise()
  reparam.store()
  uc = reparam.structure.unit_cell()
  for i, sc in enumerate(reparam.structure.scatterers()):
    atom_id = fmr.olx_atoms.atom_ids[i]
    old = [float(v) for v in olx.xf.au.GetAtomCrd(atom_id).split(',')]
    if uc.distance(old, sc.site) > 1e-4:
      olx.xf.au.SetAtomCrd(atom_id, *sc.site)


def _rotate_table_for_moved_atoms(table_file_name, ids, labels, model):
  """Atoms moved onto a symmetry image of the sites the table was made for get
  their form factors rotated along (reorient_moved_columns); the ones that
  cannot be are said in red, as they would otherwise end up spherical.
  Returns True when the model was changed, so the caller reads it again."""
  from cctbx import sgtbx
  space_group = sgtbx.space_group(str(olx.xf.au.GetCellSymm("hall")))
  done, refused, zeroed = reorient_moved_columns(
    table_file_name, ids, get_unit_cell(model), space_group, write=False)
  if done:
    try:
      _settle_riding_atoms()
    except Exception as e:
      print("Note: riding atoms were not placed before matching the table (%s)" % e)
    model = OlexRefinementModel()
    ids = get_current_scatter_ids(model)
    labels = [atom["label"] for atom in model._atoms]
    done, refused, zeroed = reorient_moved_columns(
      table_file_name, ids, get_unit_cell(model), space_group)
  name = os.path.basename(table_file_name)
  by_op = {}
  for index, xyz in done:
    by_op.setdefault(xyz, []).append(labels[index])
  for xyz, moved in by_op.items():
    print("%d atom(s) were moved by %s since %s was made; their form factors were "
          "rotated with them, no recalculation needed: %s"
          % (len(moved), xyz, name, " ".join(moved)))
  if zeroed:
    print("  %d table values no reflection can reach were left at zero" % zeroed)
  if done:
    nsa2_refresh_file_hash(table_file_name, flush=False)
  if refused:
    olx.Echo("Atoms moved by symmetry, but %s lacks the reflections needed to rotate "
             "their form factors: %s. Recalculate the table."
             % (name, " ".join(labels[i] for i in refused)), m="error")
  return bool(done)



def deal_with_AAFF(self: RunRefinementPrg):
  # the calculation log entry is closed however the run ends, including the early returns below
  from NoSpherA2 import calc_log
  result = None
  try:
    result = _deal_with_AAFF(self)
    if result:
      _embed_tshb(nsa2_get_param('file'))
    return result
  except Exception as e:
    calc_log.close_refinement(e)
    raise
  finally:
    calc_log.close_refinement()


def _embed_tshb(table_file_name):
  """ A .tshb table's densities go into the CIF (smtbx tshb_cif, _olex2_rho_* loops
  plus the file's sha256), so the refinement can be redone from the CIF alone.
  Here and not after the CIF write in refinement.py: _write_ids re-keys the table
  to the refined sites after each cycle's CIF, and the CIF must hold that final file. """
  t = str(table_file_name or '').strip()
  if not t.lower().endswith('.tshb'):
    return
  t = os.path.join(OV.FilePath(), t)
  cif = OV.file_ChangeExt(OV.FileFull(), 'cif')
  if not (os.path.exists(t) and os.path.exists(cif)):
    return
  try:
    from smtbx.structure_factors.direct import tshb_cif
    matched, unmatched, spare = tshb_cif.add(cif, t)
    if unmatched:
      print("tshb in CIF: %d sites not in the atom loop: %s"
            % (len(unmatched), " ".join(unmatched[:10])))
  except Exception as e:  # an older cctbx without tshb_cif, or a CIF already holding one
    print("tshb not embedded in the CIF: %s" % e)

def _deal_with_AAFF(self: RunRefinementPrg):
  from NoSpherA2 import calc_log
  HAR_log = None
  try:
    from cctbx import adptbx
    Full_HAR = nsa2_get_param('full_HAR')
    converged = False
    run = 0
    HAR_log = open("%s/%s.NoSpherA2" %(OV.FilePath(),self.original_filename),"w")
    HAR_log.write("NoSpherA2 in Olex2 for structure %s\n\n" %(OV.ModelSrc()))
    import datetime
    HAR_log.write("Refinement startet at: ")
    HAR_log.write(str(datetime.datetime.now())+"\n")
    HAR_log.write("Cycle     SCF Energy    Max shift:  xyz/ESD     Label   Uij/ESD       Label   Max/ESD       Label    R1    wR2\n"+"*" * 110 + "\n")
    HAR_log.write("{:3d}".format(run))
    energy = None
    source = str(nsa2_get_param('source')).lstrip()
    update = ".tsc" not in source and ".tscb" not in source and ".tshb" not in source
    if "Please S" in source and update:
      olx.Alert("No tsc generator selected",\
"""Error: No generator for tsc files selected.
Please select one of the generators from the drop-down menu.""", "O", False)
      OV.SetVar('NoSpherA2-Error',"TSC Generator unselected")
      return
    if energy is None:
      HAR_log.write("{:^24}".format("---"))
    else:
      HAR_log.write("{:^24.10f}".format(energy))
    HAR_log.write("{:>70}".format(" "))
    # last_R1/wR2 also hold 'n/a', '' (read back as None) or 'Solution' after a
    # solve; float() on those killed the loop after cycle 1. None = not known.
    try:
      r1_old = float(OV.GetParam('snum.refinement.last_R1'))
    except (TypeError, ValueError):
      r1_old = None
    try:
      wr2_old = float(OV.GetParam('snum.refinement.last_wR2'))
    except (TypeError, ValueError):
      wr2_old = None
    if r1_old is not None:
      HAR_log.write("{:>6.2f}".format(r1_old * 100))
    else:
      HAR_log.write("{:>6}".format("N/A"))
    if wr2_old is not None:
      HAR_log.write("{:>7.2f}".format(wr2_old * 100))
    else:
      HAR_log.write("{:>7}".format("N/A"))
    HAR_log.write("\n")
    HAR_log.flush()
    max_cycles = int(nsa2_get_param('Max_HAR_Cycles'))
    # pTB pre-refinement: the first n_pre cycles run pTB, then the selected source takes
    # over. Those cycles come on top of Max_HAR_Cycles and never count as converged.
    # PTB_PREREFINE_DONE (kept in the .ins header) says what pTB already preceded; once it
    # is set, pTB runs again only after the checkbox is ticked anew, which clears it, so a
    # Test/Work click or a new source never throws a better model back to pTB.
    n_pre = 0
    pre_failed = False
    qm_source = nsa2_get_param('source')
    # in Hybrid mode pTB stands in for the QM parts only; DISCAMB/Thakkar/SALTED parts keep their own
    hybrid_parts = _hybrid_ptb_parts() if source == "Hybrid" else {}
    ptb_key = "Hybrid (%s)" % ", ".join("PART %d %s" % (p, s.strip()) for p, s in sorted(hybrid_parts.items())) \
              if source == "Hybrid" else "%s/%s" % (source, nsa2_get_param('method'))
    prerefine_note = "off"
    # Test/Work switch it on, so a source that cannot follow pTB just skips it silently.
    # Without a refinement there is nothing to pre-refine, and the pTB table would be all that is left.
    if update and nsa2_get_param('PTB_PREREFINE') and nsa2_get_param('run_refine') and (source.startswith(PTB_FOLLOW_UP) or hybrid_parts):
      from NoSpherA2.NoSpherA2 import NoSpherA2_instance as nsp2
      done = str(nsa2_get_param('PTB_PREREFINE_DONE') or '').strip()
      if not nsp2.ptb_exe:
        print("pTB pre-refinement ignored: no pTB executable found")
        prerefine_note = "ignored, no pTB executable"
      elif done:
        print("pTB pre-refinement skipped: already done (%s); tick 'pTB pre-refine' again to repeat it" % done)
        prerefine_note = "skipped, already done (%s)" % done
      else:
        n_pre = max(1, int(nsa2_get_param('PTB_PREREFINE_CYCLES')))
        max_cycles += n_pre
        HAR_log.write("pTB pre-refinement: cycles 1-%d with pTB, then %s\n" % (n_pre, source))
        prerefine_note = "cycles 1-%d with pTB, then %s" % (n_pre, source)
    calc_log.begin_refinement(source, prerefine_note, Full_HAR and update, max_cycles - n_pre, n_pre)
    if update:
      if nsa2_get_param('h_aniso'):
        olx.Anis("$D", h=True)
        olx.Anis("$H", h=True)
      if nsa2_get_param('h_afix'):
        olex.m("Afix 0 $H")
      else:
        print("Setting all AFIX H Atoms to Neutron distances")
        olex.m("NeutronHDist")
    # a grown fragment (a molecule on a symmetry element, a dimer of symmetry-equivalent metals) is the QM unit; the
    # refinement between cycles reloads the asymmetric unit, so it is grown again before each further wavefunction
    was_grown = olx.xf.latt.IsGrown() == 'true'
    while not converged:
      run += 1
      if was_grown and olx.xf.latt.IsGrown() != 'true':
        olx.Kill("$Q")
        olx.Grow()
        print("HAR cycle %d: the structure was grown for the wavefunction, grown again" % run)
      calc_log.cycle_start(run <= n_pre)
      HAR_log.write("{:3d}".format(run))
      old_model = OlexRefinementModel()
      # the f'/f'' radial coefficients are refined parameters as well, but they
      # belong to no atom, so the shift analysis below cannot find them in the
      # model snapshots. Taken from the phil here, where the last refinement
      # left them, and compared after this cycle's.
      try:
        from DispRadial.disp_radial import refined_coefficients
        old_disp = refined_coefficients()[1]
      except Exception:
        old_disp = []
      pre = run <= n_pre
      # counted per source, so the follow-up does not try to read a guess pTB never wrote
      OV.SetVar('Run_number', run if pre else run - n_pre)
      self.refinement_has_failed = []
      #Calculate Wavefunction
      try:
        from NoSpherA2.NoSpherA2 import NoSpherA2_instance as nsp2
        if pre and hybrid_parts:
          for p in hybrid_parts:
            nsa2_set_param('Hybrid.software_Part%d' % p, "  pTB")
        elif pre:
          nsa2_set_param('source', "  pTB")
        try:
          v = nsp2.launch()
        finally:
          if pre:
            nsa2_set_param('source', qm_source)
            for p, s in hybrid_parts.items():
              nsa2_set_param('Hybrid.software_Part%d' % p, s)
        if not v:
          print("Error during NoSpherA2! Abnormal Ending of program!")
          HAR_log.close()
          return False
      except NameError as error:
        print("Error during NoSpherA2:")
        print(error)
        RunRefinementPrg.running = None
        RunRefinementPrg.Terminate = True
        HAR_log.close()
        return False
      Error_Status = OV.GetVar('NoSpherA2-Error')
      if Error_Status != "None":
        print("Error in NoSpherA2: %s" %Error_Status)
        return False
      tsc_exists = False
      wfn_file = None
      table_file_name = nsa2_get_param('file')
      table_file_name = table_file_name.lstrip().rstrip()
      for file in os.listdir(olx.FilePath()):
        if file == os.path.basename(table_file_name):
          tsc_exists = True
        elif file.endswith(".wfn"):
          wfn_file = file
        elif file.endswith(".wfx"):
          wfn_file = file
        elif file.endswith(".gbw"):
          wfn_file = file
        elif file.endswith(".tscb") or file.endswith(".tshb"):
          tsc_exists = True
      if not tsc_exists:
        print("Error during NoSpherA2: No .tsc file found")
        RunRefinementPrg.running = None
        HAR_log.close()
        return False

      # Ask whether this is still the same file before asking what its columns
      # mean. The column matching below can only say that the ids differ, which
      # is equally true of a table that was replaced, restored from a backup or
      # written for another model -- the hash is the only thing that tells those
      # apart, so it is checked first.
      if nsa2_get_param('run_refine'):
        is_valid, stored_hash, current_hash, reason = nsa2_validate_tsc_file_integrity()
        if not is_valid:
          if reason == 'mismatch':
            msg = f"""TSC/TSCB file hash mismatch!

The TSC/TSCB file on disk does not match the hash stored in the .ins header.
This may indicate the file was modified or replaced.

Stored hash: {stored_hash[:16]}...
Current hash: {current_hash[:16]}...

To proceed with refinement using the current file anyway, run refinement again
with the same file - the warning will be ignored for this session and the hash
will be updated in the .ins header.

Refinement aborted."""
          elif reason == 'file_not_found':
            msg = "TSC/TSCB file not found on disk. Please recalculate or select a valid file."
          elif reason == 'no_salted_model':
            msg = "No SALTED model is selected. Please select a SALTED model file and recalculate."
          elif reason == 'salted_model_not_found':
            msg = "Selected SALTED model file was not found on disk. Please fix the path or select a valid model."
          else:
            msg = f"TSC file validation error: {reason}"
          olx.Echo(msg, m="warning")
          HAR_log.close()
          return False

      from tsc_scatterer_resync import coincident_atoms, coincident_atoms_message
      pairs = coincident_atoms(old_model._atoms)[0]  # mixed-element pairs were warned about in NoSpherA2.py
      if pairs:
        olx.Echo(coincident_atoms_message(pairs), m="error")
        HAR_log.close()
        return False

      # Which column of the table describes each atom. Nothing is written here
      # but the columns of atoms moved onto a symmetry image of their site,
      # which must be rotated before they are refined against; the ids are
      # brought up to date once, after the refinement, so that there is a
      # single place that can put a column on the wrong atom.
      try:
        internal_scatterer_ids = get_current_scatter_ids(old_model)
        model_labels = [atom["label"] for atom in old_model._atoms]
        if _rotate_table_for_moved_atoms(table_file_name, internal_scatterer_ids,
                                         model_labels, old_model):
          old_model = OlexRefinementModel()
          internal_scatterer_ids = get_current_scatter_ids(old_model)
          model_labels = [atom["label"] for atom in old_model._atoms]
        file_entries = read_scatterers(table_file_name)
        internal_to_tsc = resolve_scatterer_mapping(
          file_entries, model_labels, internal_scatterer_ids, get_unit_cell(old_model))
        # Columns matched by position (atoms moved since the table was written,
        # up to 2 A) must carry the atoms' current ids before the refinement:
        # the C++ reader matches ids within 0.5 A, so an atom moved 0.5-2 A was
        # accepted here and then had "no density" there (30OR, a water moved
        # 0.8 A: the run stopped). The post-run write below stays.
        # ids carry the atom's site; a .ins rounds sites, so every id differs a
        # little from the table's. Stale means moved beyond 80 % of the C++
        # reader's tolerance (margin), measured from the sites in the ids.
        from cctbx.xray import ext as xray_ext
        from tsc_scatterer_resync import CPP_ID_MATCH_TOLERANCE_ANGSTROM
        uc = get_unit_cell(old_model)
        def moved(a, b):
          try:
            return uc.mod_short_distance(xray_ext.scatterer_id_big(a).get_crd(),
                                         xray_ext.scatterer_id_big(b).get_crd()) > 0.8 * CPP_ID_MATCH_TOLERANCE_ANGSTROM
          except Exception:
            return False
        stale = sum(1 for i, c in enumerate(internal_to_tsc)
                    if c is not None and c < len(file_entries)
                    and moved(file_entries[c], internal_scatterer_ids[i]))
        if stale and _table_identifies_by_id(table_file_name):
          _write_ids(table_file_name, internal_to_tsc, internal_scatterer_ids)
          print("Table ids refreshed before the run for %d column(s) matched by position"
                % stale)
      except (ValueError, ScattererResolutionError) as e:
        # the header says which cell, space group and hkl the table was made for: the likely reason
        try:
          from cctbx_olex_adapter import _report_table_fingerprint
          _report_table_fingerprint(table_file_name)
        except Exception as fp_error:
          print("Note: could not compare the table header with the model: %s" % fp_error)
        print("Error: Scatterer IDs in the current model do not match those in the TSC/TSCB file.")
        print("Please ensure that the TSC/TSCB file corresponds to the current model.")
        olx.Echo("The table no longer fits the model: atoms were moved by more than "
                 "a refinement shift and not onto a symmetry image of their sites. "
                 "Moves by move, compaq, sgen -m and inv are rotated along only when "
                 "every other atom is still where the table has it. Recalculate the "
                 "table, or undo the move.", m="error")
        raise e
      
      # get energy from wfn file
      energy = None
      if source == "fragHAR" or source == "Hybdrid" or "discamb" in source.lower() or "hakkar" in source:
        HAR_log.write("{:^24}".format("---"))
      else:
        if (wfn_file is not None) and update:
          if ".gbw" not in wfn_file:
            with open(wfn_file, "rb") as f:
              f.seek(-2000, os.SEEK_END)
              fread = f.readlines()[-1].decode()
              if "THE VIRIAL" in fread:
                source = nsa2_get_param('source').lstrip()
                if "Gaussian" in source:
                  energy = float(fread.split()[3])
                elif "ORCA" in source:
                  energy = float(fread.split()[4])
                elif "pySCF" in source:
                  energy = float(fread.split()[4])
                elif ".wfn" in source:
                  energy = float(fread[17:38])
                elif "Tonto" in source:
                  energy = float(fread.split()[4])
                else:
                  energy = 0.0
          if energy is not None:
            HAR_log.write("{:^24.10f}".format(energy))
          else:
            HAR_log.write("{:^24}".format("---"))
          fread = None
        else:
          HAR_log.write("{:^24}".format("---"))
      if nsa2_get_param('run_refine'):
        # The file itself was validated before the columns were matched, above.
        # Check if TSC origin is known
        origin_known, origin = nsa2_check_tsc_origin_known()
        if not origin_known:
          msg = f"""TSC/TSCB file origin could not be determined.

The source of the wavefunction that generated this TSC/TSCB file is unknown.
This may indicate the file was externally provided or the metadata was lost.

Current origin: {origin if origin else '(empty)'}

Refinement will proceed, but consider recalculating the TSC to ensure
all calculation parameters are properly recorded."""
          olx.Echo(msg, m="warning")
        
        # Run Least-Squares
        self.startRun()
        try:
          self.setupRefine()
          OV.File("%s/%s.ins" %(OV.FilePath(),self.original_filename))
          self.setupFiles()
        except Exception as err:
          sys.stderr.formatExceptionInfo()
          print(err)
          self.endRun()
          HAR_log.close()
          return False
        if self.terminate:
          self.endRun()
          return
        if self.params.snum.refinement.graphical_output and self.HasGUI:
          self.method.observe(self)
        try:
          RunPrg.run(self)
          #f_obs_sq,f_calc = self.cctbx.get_fo_sq_fc(self.cctbx.normal_eqns.one_h_linearisation)
          #if f_obs_sq is not None and f_calc is not None:
          #  nsp2.set_f_calc_obs_sq_one_h_linearisation(f_calc,f_obs_sq,self.cctbx.normal_eqns.one_h_linearisation)
        except Exception as e:
          e_str = str(e)
          if ("stoks.size() == scatterer" in e_str):
            print("Insufficient number of scatterers in .tsc file!\nDid you forget to recalculate after adding or deleting atoms?")
          elif ("Error during building of normal equations using OpenMP" in e_str):
            print("Error initializing OpenMP refinement, try disabling it!")
          elif  ("fsci != sc_map.end()" in e_str):
            print("An Atom was not found in the .tsc file!\nHave you renamed some and not recalcualted the tsc file?")
          return
        diverged = getattr(getattr(self, 'cctbx', None), 'diverged', None)
        if diverged:
          HAR_log.write("      !! %s, the model before it is kept !!\n" % diverged)
          self.refinement_has_failed.append("Error: %s" % diverged)
          break
      else:
        calc_log.cycle_end(run, pre, "pTB" if pre else qm_source.strip())
        break
      new_model=OlexRefinementModel()
      
      try:# Now write the new scatterer IDs to the TSC/TSCB file, so they describe where the refinement left the atoms
        _write_ids(table_file_name, internal_to_tsc, get_current_scatter_ids(new_model))
      except ValueError as e:
        print("Error: Scatterer IDs in the current model do not match those in the TSC/TSCB file.")
        print("Please ensure that the TSC/TSCB file corresponds to the current model.")
        raise e
      
      class results():
        def __init__(self):
          self.max_dxyz = 0
          self.max_duij = 0
          self.label_uij = None
          self.label_xyz = None
          self.r1 = 0
          self.wr2 = 0
          self.max_overall = 0
          self.label_overall = None
        def update_xyz(self, dxyz, label):
          if dxyz > self.max_dxyz:
            self.max_dxyz = dxyz
            self.label_xyz = label
            if dxyz > self.max_overall:
              self.max_overall = dxyz
              self.label_overall = label
        def update_uij(self, duij, label):
          if duij > self.max_duij:
            self.max_duij = duij
            self.label_uij = label
            if duij > self.max_overall:
              self.max_overall = duij
              self.label_overall = label
        def update_overall(self, d, label):
          if d > self.max_overall:
            self.max_overall = d
            self.label_overall = label
      try:
        jac_tr = self.cctbx.normal_eqns.reparametrisation.jacobian_transpose_matching_grad_fc()
        from scitbx.array_family import flex
        cov_matrix = flex.abs(flex.sqrt(self.cctbx.normal_eqns.covariance_matrix().matrix_packed_u_diagonal()))
        esds = jac_tr.transpose() * flex.double(cov_matrix)
        jac_tr = None
        annotations = self.cctbx.normal_eqns.reparametrisation.component_annotations
      except Exception as e:
        HAR_log.close()
        # The reason matters and used to be thrown away. A HAR decides it has
        # converged from the largest shift over its esd, so it needs the
        # covariance matrix every cycle - and conjugate gradients does not
        # produce one unless it is told to close on a full build.
        print("Could not obtain cctbx object and calculate ESDs!")
        print("  %s" % str(e).strip())
        if "objective-only" in str(e) or "cholesky.failure" in str(e):
          print("  A HAR needs the standard uncertainties every cycle to know "
                "whether it has converged. Switch them on in the refinement "
                "settings (snum.refinement.cgls.standard_uncertainties) or "
                "choose a method that forms the normal matrix.")
        return False
      from decors import run_with_bitmap
      @run_with_bitmap('Analyzing shifts', update_model_after=False)
      def analyze_shifts(results):
        try:
          uc = self.cctbx.normal_eqns.xray_structure.unit_cell()
          atoms_lookup = {}
          _new_atoms = new_model._atoms
          _old_atoms = old_model._atoms
          for i, atom in enumerate(_new_atoms):
            atoms_lookup[atom['label']] = i
          _annotations = annotations
          _esds = esds
          n_annotations = len(_annotations)
          riding_labels = set()
          try:
            from smtbx.refinement.constraints.geometrical.hydrogens import hydrogens
            _scs = self.cctbx.normal_eqns.xray_structure.scatterers()
            for c in (getattr(self.cctbx, 'constraints', None) or []):
              if isinstance(c, hydrogens):
                riding_labels.update(_scs[i].label for i in c.constrained_site_indices)
          except Exception:
            pass
          matrix_run = 0
          while matrix_run < n_annotations:
            an = _annotations[matrix_run]
            atom_idx = atoms_lookup[an.partition('.')[0]]
            new_atom = _new_atoms[atom_idx]
            old_atom = _old_atoms[atom_idx]
            if '.occ' in an:
              matrix_run += 1
            elif '.x' in an:
              # riding H follow their pivot (and flip at disorder boundaries), so
              # they do not decide whether the HAR cycle has converged
              if an.partition('.')[0] in riding_labels:
                matrix_run += 3
                continue
              xyz = new_atom['crd'][0]
              xyz2 = old_atom['crd'][0]
              for x in range(3):
                # each coordinate by its own s.u. (y and z used the s.u. of x)
                esd = _esds[matrix_run + x]
                if esd > 0:
                  res = abs(xyz[x] - xyz2[x]) / esd
                  if res > results.max_dxyz:
                    # old: update_xyz(res, an) - always the .x label, so a y or z
                    # shift (the only free one on e.g. a 2-fold along b) read ".x"
                    results.update_xyz(res, _annotations[matrix_run + x])
              matrix_run += 3
            elif '.uiso' in an:
              esd = _esds[matrix_run]
              if esd > 0:
                res = abs(new_atom['uiso'][0] - old_atom['uiso'][0]) / esd
                if res > results.max_duij:
                  results.update_uij(res, an)
              matrix_run += 1
            elif 'fp' in an:
              disp_esd = _esds[matrix_run]
              if disp_esd > 0:
                res = abs(new_atom['disp'][0] - old_atom['disp'][0]) / disp_esd
                if res > results.max_overall:
                  results.update_overall(res, an)
              matrix_run += 1
            elif 'fdp' in an:
              disp_esd = _esds[matrix_run]
              if disp_esd > 0:
                res = abs(new_atom['disp'][0] - old_atom['disp'][0]) / disp_esd
                if res > results.max_overall:
                  results.update_overall(res, an)
              matrix_run += 1
            elif '.u' in an:
              adp = new_atom['adp'][0]
              adp = (adp[0], adp[1], adp[2], adp[5], adp[4], adp[3])
              adp2 = old_atom['adp'][0]
              adp2 = (adp2[0], adp2[1], adp2[2], adp2[5], adp2[4], adp2[3])
              adp = adptbx.u_cart_as_u_cif(uc, adp)
              adp2 = adptbx.u_cart_as_u_cif(uc, adp2)
              adp_esds = (_esds[matrix_run], _esds[matrix_run + 1], _esds[matrix_run + 2],
                          _esds[matrix_run + 3], _esds[matrix_run + 4], _esds[matrix_run + 5])
              adp_esds = adptbx.u_star_as_u_cif(uc, adp_esds)
              for u in range(6):
                if adp_esds[u] > 0:
                  res = abs(adp[u] - adp2[u]) / adp_esds[u]
                  if res > results.max_duij:
                    results.update_uij(res, _annotations[matrix_run + u])
              matrix_run += 6
            elif '.C' in an or '.D' in an:
              order = new_atom['anharmonic_adp']['order']
              if order == 3:
                size = 10
              elif order == 4:
                size = 25
              else:
                size = 0
              if order >= 3:
                adp_C = new_atom['anharmonic_adp']['C']
                adp2_C = old_atom['anharmonic_adp']['C']
                for u in range(10):
                  esd_u = _esds[matrix_run + u]
                  if esd_u > 0:
                    res = abs(adp_C[u] - adp2_C[u]) / esd_u
                    if res > results.max_overall:
                      results.update_overall(res, _annotations[matrix_run + u])
              if order >= 4:
                adp_D = new_atom['anharmonic_adp']['D']
                adp2_D = old_atom['anharmonic_adp']['D']
                for u in range(15):  # old: range(14) left D3333 out
                  esd_u = _esds[matrix_run + 10 + u]
                  if esd_u > 0:
                    res = abs(adp_D[u] - adp2_D[u]) / esd_u
                    if res > results.max_overall:
                      results.update_overall(res, _annotations[matrix_run + 10 + u])
              matrix_run += size

          # and the independent scalars the annotations do not cover: the
          # dispersion coefficients. They shape f' and f'' for every reflection,
          # so a cycle that still moves them by more than its s.u. has not
          # converged, whatever the atoms did.
          try:
            from DispRadial.disp_radial import refined_coefficients
            dc = getattr(self.cctbx.normal_eqns.reparametrisation,
                         'dispersion_radial', None)
            disp_labels, new_disp, disp_esds = refined_coefficients(dc)
            for i in range(min(len(new_disp), len(old_disp), len(disp_esds))):
              if disp_esds[i] > 0:
                results.update_overall(
                  abs(new_disp[i] - old_disp[i])/disp_esds[i], disp_labels[i])
          except Exception as e:
            print('DispRadial: coefficients left out of the shift analysis'
                  ' (%s)' % e)

          HAR_log.write("{:>16.4f}".format(results.max_dxyz))
          if results.label_xyz is not None:
            HAR_log.write("{:>10}".format(results.label_xyz))
          else:
            HAR_log.write("{:>10}".format("N/A"))
          HAR_log.write("{:>10.4f}".format(results.max_duij))
          if results.label_uij is not None:
            HAR_log.write("{:>12}".format(results.label_uij))
          else:
            HAR_log.write("{:>12}".format("N/A"))
          HAR_log.write("{:>10.4f}".format(results.max_overall))
          if results.label_overall is not None:
            HAR_log.write("{:>12}".format(results.label_overall))
          else:
            HAR_log.write("{:>12}".format("N/A"))
          results.r1 = OV.GetParam('snum.refinement.last_R1')
          results.wr2 = OV.GetParam('snum.refinement.last_wR2')
          HAR_log.write("{:>6.2f}".format(float(results.r1) * 100))
          HAR_log.write("{:>7.2f}".format(float(results.wr2) * 100))
          HAR_log.write("\n")
          HAR_log.flush()
        except Exception as e:
          HAR_log.write("!!!ERROR!!!\n")
          HAR_log.close()
          print("Error during analysis of shifts!")
          raise e
      r = results()
      analyze_shifts(r)
      calc_log.cycle_end(run, pre, "pTB" if pre else qm_source.strip(), r)
      if not update:
        converged = True
        break
      elif pre:
        # relative to the R1 the run started from: a 10 % rise (3 % -> 3.3 %) does not go on to the QM source
        if r1_old is not None and r1_old > 0 and float(r.r1) >= 1.1 * float(r1_old):
          HAR_log.write("      !! R1 rose by 10 % or more of its start value during the pTB pre-refinement, aborting !!\n")
          self.refinement_has_failed.append("Error: R1 rose by 10 % or more during the pTB pre-refinement! Stopping!")
          pre_failed = True
          # from the worse model the guard would not fire again: repeating it takes a new tick
          nsa2_set_param('PTB_PREREFINE', False)
          break
        if run == n_pre:
          nsa2_set_param('PTB_PREREFINE_DONE', "%d pTB cycle%s before %s" % (n_pre, "" if n_pre == 1 else "s", ptb_key))
        continue
      elif not Full_HAR:
        converged = True
        break
      elif (r.max_overall <= 0.01):
        converged = True
        break
      elif run == max_cycles:
        break
      elif r1_old is not None:
        if (float(r.r1) > float(r1_old) + 0.1) and (run > 1):
          HAR_log.write("      !! R1 increased by more than 0.1, aborting before things explode !!\n")
          self.refinement_has_failed.append("Error: R1 is not behaving nicely! Stopping!")
          break
      else:
        r1_old = r.r1
        wr2_old = r.wr2
  except Exception as e :
    if HAR_log is not None:
      HAR_log.close()
    raise e
  # Done with the while !Converged
  # The last cycle rewrote the scatterer ids in the table and stored the matching
  # hash, but nothing saves the structure after that point, so get it onto disk
  # here. Otherwise the next session reads the new table against the old hash.
  nsa2_flush_ins_header()
  #nsa2_set_param('Calculate', False)
  # a pTB table must not become the source the user goes on with
  nsa2_set_param('source', qm_source if pre_failed else "  " + nsa2_get_param('file'))
  ext_name = "h3-NoSpherA2-extras"
  if OV.IsHtmlItem(ext_name):
    olex.m(f"html.ItemState {ext_name} 2")
  if not converged:
    HAR_log.write(" !!! WARNING: UNCONVERGED MODEL! PLEASE INCREASE MAX_CYCLE OR CHECK FOR MISTAKES !!!\n")
    self.refinement_has_failed.append("Warning: Unconverged Model!")
  if "DISCAMB" in source or "MATTS" in source:
    unknown_sources = False
    fn = os.path.join("olex2","Wfn_job","discambMATTS2tsc.log")
    if not os.path.exists(fn):
      fn = os.path.join("olex2","Wfn_job","discamb2tsc.log")
    if not os.path.exists(fn):
      HAR_log.write("                   !!! WARNING: No output file found! !!!\n")
      self.refinement_has_failed.append("Output file not found!")
    else:
      with open(fn) as discamb_log:
        for i in discamb_log.readlines():
          if "unassigned atom types" in i:
            unknown_sources = True
          if unknown_sources:
            HAR_log.write(i)
    if unknown_sources:
      HAR_log.write("                   !!! WARNING: Unassigned Atom Types! !!!\n")
      self.refinement_has_failed.append("Unassigned Atom Types!")
  HAR_log.write("*" * 110 + "\n")

  def _stat(name, fmt):
    # these come from the residual density analysis, which a run with no
    # window has not necessarily done, and a missing one used to end the whole
    # refinement in the log writer with a TypeError on None
    v = OV.GetParam('snum.refinement.' + name)
    return fmt.format(v) if v is not None else "n/a"

  HAR_log.write("Residual density Max:%s\n" % _stat('max_peak', "{:+8.3f}"))
  HAR_log.write("Residual density Min:%s\n" % _stat('max_hole', "{:+8.3f}"))
  HAR_log.write("Residual density RMS:%s\n" % _stat('res_rms', "{:+8.3f}"))
  HAR_log.write("Goodness of Fit:     %s\n" % _stat('goof', "{:8.4f}"))
  calc_log.end_refinement(converged, Full_HAR and update, self.refinement_has_failed)
  HAR_log.write("Refinement finished at: ")
  HAR_log.write(str(datetime.datetime.now()))
  HAR_log.write("\n")
  precise = nsa2_get_param('precise_output')
  if precise:
    write_precise_model_file()
    #olex.m("spy.NoSpherA2.write_precise_model_file()")
  HAR_log.flush()
  HAR_log.close()
  with open("%s/%s.NoSpherA2" %(OV.FilePath(),self.original_filename), 'r') as f:
    print(f.read())
  return True

def make_fcf(self: RunRefinementPrg):
  from refinement import FullMatrixRefine
  table = str(nsa2_get_param('file'))
  table = table.lstrip().rstrip()
  self.startRun()
  try:
    self.setupRefine()
    OV.File("%s/%s.ins" %(OV.FilePath(),self.original_filename))
    self.setupFiles()
  except Exception as err:
    sys.stderr.formatExceptionInfo()
    print(err)
    self.endRun()
    return False
  if self.terminate:
    self.endRun()
    return False
  if self.params.snum.refinement.graphical_output and self.HasGUI:
    self.method.observe(self)
  FM = FullMatrixRefine(
        max_cycles=0,
        max_peaks=1)
  FM.run(False,table)

  fcf_cif, fmt_str = FM.create_fcf_content(list_code = 6)
  with open(OV.file_ChangeExt(OV.FileFull(), 'fcf'), 'w') as f:
    fcf_cif.show(out=f, loop_format_strings={'_refln':fmt_str})
  return True

def _mixed_h_sentence():
  # a CIF that says "mixed" leaves the reader to guess which H were held; name them
  RM = OlexRefinementModel()
  held, riding = {}, set()
  for m, n, pivot, dependent, pivot_neighbours, d in RM.afix_iterator():
    hs = [RM._atoms[i]['label'] for i in dependent if RM._atoms[i]['type'] in ('H', 'D')]
    if hs:
      held.setdefault(m*10 + n, []).extend(hs)
      riding.update(hs)
  free = [a['label'] for a in RM._atoms if a['type'] in ('H', 'D') and a['label'] not in riding]
  if not free or not held:
    return ""
  return "; H atoms %s refined freely, %s." % (", ".join(free), ", ".join(
    "%s riding (AFIX %s)" % (", ".join(v), k) for k, v in sorted(held.items())))


def get_refinement_details(cif_block, acta_stuff):
  t = nsa2_get_param('file')
  t = t.lstrip().rstrip()
  tsc_file_name = os.path.join(nsa2_get_param('dir'),t)
  if not os.path.exists(tsc_file_name):
    t = os.path.join(OV.FilePath(), t)
    if os.path.exists(t):
      tsc_file_name = t

  if os.path.exists(tsc_file_name):
    #tsc = open(tsc_file_name, 'r').readlines()
    #cif_block_found = False
    tsc_info = """;\n"""
    #for line in tsc:
    #  if "CIF:" in line:
    #    cif_block_found = True
    #    continue
    #  if ":CIF" in line:
    #    break
    #  if cif_block_found == True:
    #    tsc_info = tsc_info + line
    #if not cif_block_found:
    details_text = """Refinement using NoSpherA2, an implementation of
NOn-SPHERical Atom-form-factors in Olex2.
Please cite:
F. Kleemiss et al. Chem. Sci. DOI 10.1039/D0SC05526C - 2021
NoSpherA2 implementation of HAR makes use of
tailor-made aspherical atomic form factors calculated
on-the-fly from a Hirshfeld-partitioned electron density (ED) - not from
spherical-atom form factors.

The ED is calculated from a gaussian basis set single determinant SCF
wavefunction - either Hartree-Fock or DFT using selected funtionals
- for a fragment of the crystal.
This fragment can be embedded in an electrostatic crystal field by employing cluster charges
or modelled using implicit solvation models, depending on the software used.
The following options were used:
"""
    from NoSpherA2.utilities import nsa2_read_settings_header, nsa2_generator_citation
    # the settings that made the table when its header records them; the live GUI values only for an older table
    recorded = nsa2_read_settings_header(tsc_file_name)
    def param(key):
      if recorded is not None:
        return recorded.get(key.upper(), '')
      return nsa2_get_param(key)
    def flag(key):
      return str(param(key)).strip().lower() in ('true', '1', 'yes')
    software = str(param('source')).strip()
    origin = param('origin') if recorded is not None else nsa2_get_param('file_origin')
    if not origin:
      origin = software
    citation = nsa2_generator_citation(recorded or {})
    if citation and citation[0].split()[0].upper() == str(origin).split()[0].upper():
      origin = citation[0]
    details_text = details_text + "   SOFTWARE:       %s\n"%origin
    if software != OV.GetParam('user.NoSpherA2.discamb_exe'):
      if flag('NoSpherA2_SF'):
        details_text += "   PARTITIONING:   NoSpherA2\n"
        details_text += f"   INT ACCURACY:   {param('becke_accuracy')}\n"
      else:
        details_text += "   PARTITIONING:   Tonto\n"
      if software == "SALTED":
        details_text += f"   MODEL:          {os.path.basename(str(param('selected_salted_model')))}\n"
      elif software == "Thakkar IAM":
        cations = param('Thakkar_Cations')
        anions = param('Thakkar_Anions')
        if cations:
          details_text += f"   CATIONS:        {cations}\n"
        if anions:
          details_text += f"   ANIONS:         {anions}\n"
      elif software == "pTB":
        pass  # pTB does not use method or basis set
      elif software == "Hybrid":
        # one line per disorder part; the global method/basis say nothing about what each part got
        parts = sorted(set(int(k.split('_PART')[1]) for k in (recorded or {}) if k.startswith('HYBRID.') and '_PART' in k)) \
                if recorded is not None else (OV.ListParts() or [])
        for part in parts:
          pp = lambda key: param("Hybrid.%s_Part%d" % (key, part))
          rel = ", relativistic" if str(pp('Relativistic')).strip().lower() in ('true', '1', 'yes') else ""
          details_text += f"   PART {part}:         {str(pp('software')).strip()} {pp('method')}/{pp('basis_name')}, charge {pp('charge')}, multiplicity {pp('multiplicity')}{rel}\n"
      else:
        details_text += f"   METHOD:         {param('method')}\n"
        if software != "xTB":
          details_text += f"   BASIS SET:      {param('basis_name')}\n"
      if software != "Hybrid":
        details_text += f"   CHARGE:         {param('charge')}\n"
        details_text += f"   MULTIPLICITY:   {param('multiplicity')}\n"
      is_orca = "ORCA" in software or "ORCA" in str(origin)
      if is_orca and flag('ORCA_USE_CRYSTAL_QMMM') and not OV.ListParts():  # Wfn_Job does not embed disordered models
        details_text += f"   EMBEDDING:      {param('ORCA_CRYSTAL_QMMM_TYPE')}-Crystal-QMMM, {param('ORCA_CRYSTAL_QMMM_RADIUS')} A\n"
      elif is_orca:
        # only ORCA honours the solvation setting; the others ignore it and must not claim it
        solv = param('ORCA_Solvation')
        if solv and solv != "Vacuum":
          details_text += f"   SOLVATION:      {solv}\n"
      if flag('Relativistic') and software != "Hybrid":
        details_text += f"   RELATIVISTIC:   {param('ORCA_Relativistic') if is_orca else 'DKH2'}\n"
      if software == "Tonto":
        details_text += f"   CLUSTER RADIUS: {param('cluster_radius')}\n"
        details_text += f"   CLUSTER GROW:   {param('cluster_grow')}\n"
    # the model this table was computed for came out of pTB refinement cycles (pre-refine checkbox or pTB as the
    # source): claimed when the calculation log shows that only this table's level of theory refined after the last
    # pTB cycle; otherwise from the last such claim, which PTB_PREREFINE_DONE keeps in the header (and every table records)
    pre_done = str(param('PTB_PREREFINE_DONE') or '').strip()
    hybrid = dict((k, v) for k, v in (recorded or {}).items() if k.startswith('HYBRID.'))
    if software == "Hybrid":
      parts = sorted((int(k.split('_PART')[1]), str(v).strip()) for k, v in hybrid.items() if k.startswith('HYBRID.SOFTWARE_PART'))
      target = "Hybrid (%s)" % ", ".join("PART %d %s" % p for p in parts)
    else:
      target = "%s/%s" % (software, param('method'))
    n = m = None
    try:
      from NoSpherA2 import calc_log
      if not software or software == "pTB":
        pass
      else:
        if calc_log.has_log():
          n, m = calc_log.ptb_before_level(software, param('method'), param('basis_name'), hybrid) or (None, None)
        if n:
          # kept in the header, so the line stays after a later change of level; a repeat replaces it, never adds one
          claim = "%d pTB cycle%s before %s" % (n, "" if n == 1 else "s", target)
          if str(nsa2_get_param('PTB_PREREFINE_DONE') or '').strip() != claim:
            nsa2_set_param('PTB_PREREFINE_DONE', claim)
        elif pre_done.split(" ", 1)[0].isdigit() and " before " in pre_done:
          n, target = int(pre_done.split(" ", 1)[0]), pre_done.split(" before ", 1)[1]
    except Exception as e:
      print("pTB pre-refinement not checked for the CIF: %s" % e)
    if n:
      then = ", followed by only 1 refinement cycle with the final form factors" if m == 1 else ""
      details_text += "   PRE-REFINEMENT: %d pTB %s before %s%s (pTB: S. Grimme, M. Mueller, A. Hansen, J. Chem. Phys. 2023, 158, 124111);" \
                      " final form factors from the software above\n" % (n, "cycle" if n == 1 else "cycles", target, then)
    # the date the table was made, not the date its file was last copied
    f_date = param('date') if recorded is not None else ''
    if not f_date:
      import datetime
      f_date = datetime.datetime.fromtimestamp(os.path.getmtime(tsc_file_name)).strftime('%Y-%m-%d_%H-%M-%S')
    details_text = details_text + "   DATE:           %s\n"%f_date
    if recorded is None:
      details_text += "   (settings taken from the current GUI state; the table does not record its own)\n"
    # a compact copy in the item checkCIF and readers actually show, appended after any caveat already there
    special = "Aspherical atomic form factors from NoSpherA2 (Kleemiss et al., Chem. Sci. 2021, 12, 1675), " \
              + ' '.join(details_text.split("The following options were used:\n", 1)[1].replace("\n", "; ").split()).strip("; ")
    try:
      special += _mixed_h_sentence()
    except Exception as e:  # a sentence is not worth losing the CIF over
      print("Could not name the riding H atoms: %s" % e)
    try:
      previous = cif_block['_refine_special_details']
    except (KeyError, TypeError):
      previous = None
    cif_block['_refine_special_details'] = special if not previous else "%s\n%s" % (previous, special)
    tsc_info = tsc_info + details_text + ";\n"
    cif_block['_olex2_refine_details'] = tsc_info
    if acta_stuff:
      # remove IAM scatterer reference
      for sl in ['a', 'b']:
        for sn in range(1, 5):
          key = '_atom_type_scat_Cromer_Mann_%s%s' % (sl, sn)
          cif_block.pop(key, None)
      cif_block.pop('_atom_type_scat_Cromer_Mann_c', None)
      if '_atom_type_scat_source' in cif_block:
        for i in range(cif_block['_atom_type_scat_source'].size()):
          cif_block['_atom_type_scat_source'][i] = "NoSpherA2: Chem.Sci. 2021, DOI:10.1039/D0SC05526C"
