import sys
import time

from scitbx.array_family import flex
from smtbx.refinement import least_squares
from smtbx.structure_factors import direct
from cctbx import adptbx, xray
from smtbx_refinement_least_squares_ext import *

import math
from olexFunctions import OV

import olx
import olex
import olex_core

# need this pattern to use 'dynamic' base
def normal_equation_class(*args, **kwds):
  def get_base_class():
    """ Whichever accumulator cctbx picks, OpenMP or not.

    This used to force the BLAS 2 accumulator whenever OpenMP was on, because
    the OpenMP accumulation was only implemented for that one and asking for
    BLAS 3 threw. It is implemented for both now, and forcing BLAS 2 is an
    expensive thing to do: on a structure of a few thousand parameters the
    difference between the two accumulators is the best part of an order of
    magnitude, far more than OpenMP itself is worth.

    The size of the problem and whether the build will be threaded are passed
    on where the caller knows them, because which accumulator is quicker
    depends on both -- see smtbx.refinement.least_squares. Given neither, the
    choice is what it has always been.
    """
    return least_squares.crystallographic_ls_class(*args, **kwds)

  class normal_eqns(get_base_class()):
    log = None
    std_observations = None
    step_info = {}

    def __init__(self, observations, refinement, olx_atoms,
                table_file_name=None, **kwds):
      super(normal_eqns, self).__init__(
        observations, refinement.reparametrisation, initial_scale_factor=OV.GetOSF(),
        **kwds)
      # both branches, or the radial f'/f'' correction would quietly do nothing
      # for exactly the refinements it is most likely to be used on
      disp_correction = getattr(refinement, 'dispersion_radial', None)
      if table_file_name:
        try:
          from cctbx_olex_adapter import get_table_contribution
          one_h_linearisation = direct.f_calc_modulus_squared(
            self.xray_structure,
            scatterer_contribution=get_table_contribution(
              self.xray_structure, table_file_name),
            disp_correction=disp_correction)
        except Exception as e:
          e_str = str(e)
          if "stoks.size() == scatterer" in e_str:
            print("Number of atoms in model and table are not matching!")
          elif "Error during building of normal equations using OpenMP" in e_str:
            print("OpenMP Error during Normal Equation build-up, likely missing reflection in .tsc file")
          raise e
      else:
        try:
          from cctbx_olex_adapter import note_table_not_used
          note_table_not_used()
        except ImportError:
          pass
        one_h_linearisation = direct.f_calc_modulus_squared(
          self.xray_structure, reflections=self.observations,
          disp_correction=disp_correction)
      self.refinement = refinement
      self.one_h_linearisation = f_calc_function_default(one_h_linearisation)
      self.f_mask_data = None
      if self.f_mask is None:
        self.f_mask_data = MaskData(flex.complex_double())
      else:
        self.f_mask_data = MaskData(self.observations,
                                    self.xray_structure.space_group(),
                                    self.observations.fo_sq.anomalous_flag(),
                                    self.f_mask.indices(),
                                    self.f_mask.data())
      self.olx_atoms = olx_atoms
      self.n_current_cycle = 0
      # only aspherical (HAR/SALTED table) refinements, whose diverged models blew up the next cycle's cluster
      self.divergence_guard = bool(table_file_name)

    def begin_cycle(self):
      """ Note where the structure stands, so shifts can be reported against it.
      """
      self.n_current_cycle += 1
      self.xray_structure_pre_cycle = self.xray_structure.deep_copy_scatterers()
      if self.n_current_cycle == 1:
        self.xray_structure_start = self.xray_structure_pre_cycle

    def end_cycle(self):
      """ Report the cycle and hand the structure back to Olex2. """
      # one summary for both streams: a second show_cycle_summary only redid
      # the R factors and set the same parameters again
      from io import StringIO
      line = StringIO()
      self.show_cycle_summary(log=line)
      (sys.stdout if self.log is None else self.log).write(line.getvalue())
      try:
        self.record_cycle()
      except Exception as e:
        print("cycle history: %s" % e)
      self.show_sorted_shifts(max_items=10, log=self.log)
      # the worst 10 of each type; the .oxl lists every restraint once, at the end
      self.restraints_manager.show_sorted(
        self.xray_structure, f=self.log, max_items=10)
      sys.stdout.write(line.getvalue())
      # a diverged cycle never reaches Olex2, which keeps the last cycle that passed (or the start model)
      diverged = self.divergence() if self.divergence_guard else None
      if diverged:
        raise RuntimeError("refinement diverged: %s" % diverged)
      self.feed_olex()

    def divergence(self):
      """ Why this cycle looks diverged, or None. Weighted evidence in doubling units, diverged at 2:
      the fit, log2(R1/50%) up to 3 plus up to 1 for R1 rising since the last cycle; the sprawl,
      log2 of the largest displacement from the start over 2 cells (at 16 cells the scatterer ids
      break); and up to 1 for the largest shift of the cycle past 1 A. A free H that wanders
      20 A while R1 stays at 3% (COD 1566989) is no divergence; 2234309's 373% R1 is.
      Displacements are taken relative to the mean, so a floating origin is not counted. """
      import numpy
      def largest(now, ref):
        d = (now - ref).as_double().as_numpy_array().reshape(-1, 3)
        d -= d.mean(axis=0)
        return numpy.linalg.norm(d, axis=1), numpy.abs(d).max(axis=1)
      shifts = largest(self.xray_structure.sites_cart(), self.xray_structure_pre_cycle.sites_cart())[0]
      cells = largest(self.xray_structure.sites_frac(), self.xray_structure_start.sites_frac())[1]
      if not shifts.size:
        return None
      i, j = int(numpy.argmax(shifts)), int(numpy.argmax(cells))
      r1 = self.step_info.get('_refine_ls_R_factor_gt') or 0.0
      last = getattr(self, '_divergence_r1', None)
      self._divergence_r1 = r1
      # numpy's log2 turns a zero into -inf instead of raising
      with numpy.errstate(divide='ignore'):
        fit = numpy.clip(numpy.log2(r1 / 0.5), 0, 3)
        if last:
          fit += numpy.clip(numpy.log2(r1 / last), 0, 1)
        score = fit + max(numpy.log2(cells[j] / 2), 0) + numpy.clip(numpy.log2(shifts[i]), 0, 1)
      if score < 2:
        return None
      labels = [sc.label for sc in self.xray_structure.scatterers()]
      return "R1 %.3g%%, %s moved %.3g A in cycle %d, %s %.3g cells from the start (score %.1f)" % (
        100 * r1, labels[i], shifts[i], self.n_current_cycle, labels[j], cells[j], score)

    def step_forward(self):
      # Gauss-Newton and Levenberg-Marquardt move once per cycle, so the whole
      # of a cycle happens here. The scipy minimisers move many times per cycle
      # and call begin_cycle and end_cycle themselves, so that Olex2 is fed once
      # per iteration rather than once per evaluation of the objective.
      self.begin_cycle()
      super(normal_eqns, self).step_forward()
      self.end_cycle()
      return self

    def step_backward(self):
      super(normal_eqns, self).step_backward()
      return self

    def analyse_shifts(self):
      self.max_shift_esd = None
      self.max_shift_esd_item = None
      self.mean_shift_esd = None
      try:
        self.iterations_object.analyse_shifts()
        self.mean_shift_esd = self.iterations_object.mean_ls_shift_over_su
        self.max_shift_esd = self.iterations_object.max_ls_shift_over_su
        self.max_shift_esd_item = self.iterations_object.max_shift_for
      except Exception as s:
        print(s)

    def show_cycle_summary(self, log=None):
      if log is None: log = sys.stdout
      # self.reparametrisation.n_independents + OSF
      max_shift_site = self.max_shift_site()
      OV.SetParam('snum.refinement.max_shift_site', max_shift_site[0])
      OV.SetParam('snum.refinement.max_shift_site_atom', max_shift_site[1].label)
      max_shift_u = self.max_shift_u()
      OV.SetParam('snum.refinement.max_shift_u', max_shift_u[0])
      OV.SetParam('snum.refinement.max_shift_u_atom', max_shift_u[1].label)
      self.analyse_shifts()
      print_tabular = True
      # store step info
      self.step_info['_refine_ls_shift/su_mean'] = self.mean_shift_esd
      self.step_info['_refine_ls_shift/su_max'] = self.max_shift_esd
      if self.scale_factor() <= 0:   # R1 would fail on sqrt(scale) with 'math domain error'
        from olexFunctions import ModelError
        raise ModelError(
          "the overall scale factor became negative in cycle %d: the model no longer fits the data. Check the "
          "starting values, most often the twin fractions (the BASF must add up to less than 1, the first "
          "component gets the rest) or a large EXTI." % self.n_current_cycle)
      self.step_info['_refine_ls_R_factor_all'] = self.r1_factor()[0]
      R1_4sig = self.r1_factor(cutoff_factor=2)[0]
      self.step_info['_refine_ls_R_factor_gt'] = R1_4sig
      self.step_info['_refine_ls_wR_factor_ref'] = self.wR2()
      self.step_info['_refine_ls_goodness_of_fit_ref'] = self.goof()

      OV.SetParam('snum.refinement.last_R1', "%.4f" %self.step_info['_refine_ls_R_factor_gt'])
      OV.SetParam('snum.refinement.last_wR2', "%.4f" %self.step_info['_refine_ls_wR_factor_ref'])

      #if OV.IsControl('R1_GUI'):
        #OV.SetControlValue('R1_GUI', f"{R1_4sig * 100:.2f}%")

      if print_tabular:
        header = "  % 5i    % 6.2f    % 6.2f    % 6.2f    % 8.3f %-11s  % 8.2e %-11s  % 8.2e %-11s"
        params = (self.n_current_cycle,
            R1_4sig * 100,
            self.wR2() * 100,
            self.goof(),
            self.max_shift_esd,
            '(' + self.max_shift_esd_item + ')',
            max_shift_site[0],
            '(' + max_shift_site[1].label + ')',
            max_shift_u[0],
            '(' + max_shift_u[1].label + ')',
        )
        if hasattr(self.iterations_object,'mu'):
          header += "  % 8.2e"
          params += (self.iterations_object.mu,)
        # a scipy minimiser evaluates the objective many times per cycle, and
        # how many is the thing to watch: each costs about one Gauss-Newton
        # cycle, so it is what its speed comes down to
        if hasattr(self.iterations_object, 'n_evaluations'):
          header += "  % 8i"
          params += (self.iterations_object.n_evaluations,)
        # conjugate gradient least squares reports the conjugate gradient
        # iterations it has spent, which are what its cost comes down to
        if hasattr(self.iterations_object, 'n_cg_iterations'):
          header += "  % 8i"
          params += (self.iterations_object.n_cg_iterations,)
        # Under a likelihood target, the two statistics that judge it: the
        # free log-likelihood per reflection - the functional being
        # minimised, evaluated where the refinement cannot see - and the
        # free R factor beside it. Tickle (2007) argues the first is what a
        # weighting parameter should be chosen against, the second knowing
        # nothing about the error model that the weights are.
        #
        # Guarded on the attribute rather than on the method: an older
        # cctbx bundle in this run directory has no log_likelihood, and a
        # missing column is better than a refinement that stops.
        # free_only: the columns show LL_free alone, and the working sum
        # is the expensive nine tenths - 12-21% of an MLI cycle measured
        ll = None
        if hasattr(self, 'log_likelihood'):
          try:
            ll = self.log_likelihood(free_only=True)
          except TypeError:
            # a bundle older than free_only still has the method, so
            # hasattr says yes and the call then dies on the keyword.
            # That killed every refinement, not only the likelihood
            # ones, because this runs for all of them.
            ll = self.log_likelihood()
        if ll is not None and ll.n_free:
          header += "  % 10.4f"
          params += (ll.free_per_reflection(),)
          r_free, n_free = self.r_free()
          if r_free is not None:
            header += "  % 8.4f"
            params += (r_free*100,)
            self.step_info['_refine_ls_R_factor_R_free'] = r_free
            self.step_info['_refine_ls_number_reflns_R_free'] = n_free
        elif (ll is None and getattr(self.refinement, 'free_cycle_column', None)
              and self.refinement.free_cycle_column()):
          # least squares with a held-out test set: R_free every cycle, from the
          # refinement's own model (see FullMatrixRefine._r_free_least_squares)
          r_free = self.refinement.compute_r_free()
          header += "  % 8.4f" if r_free is not None else "  %8s"
          params += (r_free*100 if r_free is not None else "n/a",)
          if r_free is not None:
            self.step_info['_refine_ls_R_factor_R_free'] = r_free
            self.step_info['_refine_ls_number_reflns_R_free'] = self.refinement.f_sq_obs_free.size()
        # DAMP shortened this cycle's step: say so on the cycle's own row (report_damp)
        damp = getattr(self.iterations_object, 'last_damp', None)
        if damp is not None:
          self.iterations_object.last_damp = None
          header += "  DAMP %.3g%%"
          params += (100*damp[0],)
        print(header %params, file=log)

      else:
        print("wR2 = %.4f | GooF = %.4f for %i data and %i parameters" %(
          self.wR2(),
          self.goof(),
          self.observations.fo_sq.size(),
          self.reparametrisation.n_independents + 1,
        ), file=log)

        print("Max shifts: ", end=' ', file=log)

        print("Site: %.4f A for %s |" %(
          max_shift_site[0],
          max_shift_site[1].label
        ), end=' ', file=log)
        print("dU = %.4f for %s" %(
          max_shift_u[0],
          max_shift_u[1].label,
        ), file=log)

    def restraint_rmsd(self):
      """ {'dist': (rmsd A, n), 'angle': (rmsd deg, n)} of the DFIX/DANG and angle
      restraints at the current model, the geometry figures Phenix prints per stage. """
      rm = self.restraints_manager
      out = {}
      if rm is None:
        return out
      from cctbx import geometry_restraints
      uc, sc = self.xray_structure.unit_cell(), self.xray_structure.sites_cart()
      for key, proxies, fn in (('dist', rm.bond_proxies, geometry_restraints.bond_deltas),
                               ('angle', rm.angle_proxies, geometry_restraints.angle_deltas)):
        if proxies is not None and proxies.size():
          try:
            d = fn(unit_cell=uc, sites_cart=sc, proxies=proxies)
            out[key] = (math.sqrt(flex.mean(d*d)), d.size())
          except Exception:
            pass
      return out

    def record_cycle(self):
      """ One row of the per-run history (cycle_history), also written to the .log. """
      row = dict(cycle=self.n_current_cycle,
                 r1=self.step_info.get('_refine_ls_R_factor_gt'),
                 wr2=self.step_info.get('_refine_ls_wR_factor_ref'),
                 goof=self.step_info.get('_refine_ls_goodness_of_fit_ref'),
                 r_free=self.step_info.get('_refine_ls_R_factor_R_free'))
      try:
        row['restrained_goof'] = self.restrained_goof()
      except Exception:
        row['restrained_goof'] = None
      row.update(self.restraint_rmsd())
      if not hasattr(self, 'cycle_history'):
        self.cycle_history = []
      self.cycle_history.append(row)
      if self.log is not None and self.log is not sys.stdout:
        geo = ", ".join("%s rmsd %.4f (%d)" % ({'dist': 'DFIX/DANG'}.get(k, k), row[k][0], row[k][1])
                        for k in ('dist', 'angle') if k in row)
        print("  cycle %d geometry: %s%s" % (
          row['cycle'], geo or "no distance/angle restraints",
          ", restrained GooF %.3f" % row['restrained_goof'] if row['restrained_goof'] else ""),
          file=self.log)

    def max_shift_site(self):
      """ The largest site shift over atoms that are not riding H.

      A riding H moves with its pivot by construction, and at disorder
      boundaries (30OR proline CH2) riders flip between mirror positions every
      cycle, 1.7 A, which made the column and the summary say "not converged"
      about atoms the data do not refine. The .log list keeps every atom.
      """
      riding = self._riding_site_indices()
      for item in self.iter_shifts_sites(max_items=None, skip=riding):
        return item
      return next(self.iter_shifts_sites(max_items=1))

    def _riding_site_indices(self):
      riding = getattr(self, '_riding_sites', None)
      if riding is None:
        riding = set()
        try:
          from smtbx.refinement.constraints.geometrical.hydrogens import hydrogens
          for c in (getattr(self.refinement, 'constraints', None) or []):
            if isinstance(c, hydrogens):
              riding.update(c.constrained_site_indices)
        except Exception:
          pass
        self._riding_sites = riding
      return riding

    def max_shift_u(self):
      return next(self.iter_shifts_u(max_items=1))

    def max_shift_esd(self):
      self.get_shifts()
      return next(self.iter_shifts_u(max_items=1))


    def iter_shifts_sites(self, max_items=None, skip=None):
      scatterers = self.xray_structure.scatterers()
      sites_shifts = self.xray_structure.sites_cart() -\
                  self.xray_structure_pre_cycle.sites_cart()
      distances = sites_shifts.norms()
      i_distances_sorted = flex.sort_permutation(data=distances, reverse=True)
      if skip:
        i_distances_sorted = flex.size_t([i for i in i_distances_sorted if i not in skip])
      if max_items is not None:
        i_distances_sorted = i_distances_sorted[:max_items]
      for i_seq in iter(i_distances_sorted):
        yield distances[i_seq], scatterers[i_seq]

    def iter_shifts_u(self, max_items=None):
      scatterers = self.xray_structure.scatterers()
      adp_shifts = self.xray_structure.extract_u_cart_plus_u_iso() \
                - self.xray_structure_pre_cycle.extract_u_cart_plus_u_iso()
      norms = adp_shifts.norms()
      i_adp_shifts_sorted = flex.sort_permutation(data=norms, reverse=True)
      if max_items is not None:
        i_adp_shifts_sorted = i_adp_shifts_sorted[:max_items]
      for i_seq in iter(i_adp_shifts_sorted):
        yield norms[i_seq], scatterers[i_seq]

    def show_log(self, f=None):
      import sys
      if self.log is sys.stdout: return
      if f is None: f = sys.stdout
      print(self.log.getvalue(), file=f)

    def show_sorted_shifts(self, max_items=None, log=None):
      import sys
      if log is None: log = sys.stdout
      print("Sorted site shifts in Angstrom:", file=log)
      print("shift scatterer", file=log)
      n_not_shown = self.xray_structure.scatterers().size()
      for distance, scatterer in self.iter_shifts_sites(max_items=max_items):
        n_not_shown -= 1
        print("%5.3f %s" %(distance, scatterer.label), file=log)
        if round(distance, 3) == 0: break
      if n_not_shown != 0:
        print("... (remaining %d not shown)" % n_not_shown, file=log)
      #
      print("Sorted adp shift norms:", file=log)
      print("dU scatterer", file=log)
      n_not_shown = self.xray_structure.scatterers().size()
      for norm, scatterer in self.iter_shifts_u(max_items=max_items):
        n_not_shown -= 1
        print("%5.3f %s" %(norm, scatterer.label), file=log)
        if round(norm, 3) == 0: break
      if n_not_shown != 0:
        print("... (remaining %d not shown)" % n_not_shown, file=log)

    def show_shifts(self, log=None):
      import sys
      if log is None: log = sys.stdout
      site_symmetry_table = self.xray_structure.site_symmetry_table()
      i=0
      for i_sc, sc in enumerate(self.xray_structure.scatterers()):
        op = site_symmetry_table.get(i_sc)
        print("%-4s" % sc.label, file=log)
        if sc.flags.grad_site():
          n = op.site_constraints().n_independent_params()
          if n != 0:
            print(("site:" + "%7.4f, "*(n-1) + "%7.4f")\
                  % tuple(self.shifts[-1][i:i+n]), file=log)
          i += n
        if sc.flags.grad_u_iso() and sc.flags.use_u_iso():
          if not(sc.flags.tan_u_iso() and sc.flags.param > 0):
            print("u_iso: %6.4f" % self.shifts[i], file=log)
            i += 1
        if sc.flags.grad_u_aniso() and sc.flags.use_u_aniso():
          n = op.adp_constraints().n_independent_params()
          print((("u_aniso:" + "%6.3f, "*(n-1) + "%6.3f")
                        % tuple(self.shifts[-1][i:i+n])), file=log)
          i += n
        if sc.flags.grad_occupancy():
          print("occ: %4.2f" % self.shifts[-1][i], file=log)
          i += 1
        if sc.flags.grad_fp():
          print("f': %6.4f" % self.shifts[-1][i], file=log)
          i += 1
        if sc.flags.grad_fdp():
          print("f'': %6.4f" % self.shifts[-1][i], file=log)
          i += 1
        print(file=log)

    def feed_olex(self):
      ## Feed Model
      def iter_scatterers():
        for a in self.xray_structure.scatterers():
          label = a.label
          xyz = a.site
          symbol = a.scattering_type
          if a.flags.use_u_iso():
            u = (a.u_iso,)
            u_eq = u[0]
          if a.flags.use_u_aniso():
            u_cif = adptbx.u_star_as_u_cart(self.xray_structure.unit_cell(), a.u_star)
            u = u_cif
            if len(u) == 6:
              u = [u[0], u[1], u[2], u[5], u[4], u[3]]
              if a.is_anharmonic_adp():
                u += a.anharmonic_adp.data()
            u_eq = adptbx.u_star_as_u_iso(self.xray_structure.unit_cell(), a.u_star)
          yield (label, xyz, u, u_eq,
                a.occupancy*a.weight_without_occupancy(),
                symbol, a.flags, a)
      this_atom_id = 0
      for name, xyz, u, ueq, occu, symbol, flags, a in iter_scatterers():
        id = self.olx_atoms.atom_ids[this_atom_id]
        this_atom_id += 1
        olx.xf.au.SetAtomCrd(id, *xyz)
        olx.xf.au.SetAtomU(id, *u)
        olx.xf.au.SetAtomOccu(id, occu)
        if flags.grad_fp():
          olx.xf.au.SetAtomDisp(id, a.fp, a.fdp)
      #update OSF
      OV.SetOSF(self.scale_factor())
      #update FVars
      for var in self.shared_param_constraints:
        # smtbx skips a constraint that conflicts with an earlier one (only a
        # ConflictingConstraintWarning), so it never gets a value; the FVAR
        # keeps its input value (e.g. a free variable on U of an atom that is
        # also in a rotated/rotating ADP constraint)
        if not hasattr(var[1], 'value'):
          continue
        if var[3]:
          OV.SetFVar(var[0], var[1].value.value*var[2])
        else:
          OV.SetFVar(var[0], 1.0-var[1].value.value*var[2])
      #update BASF
      self.update_BASF()
      #update EXTI
      if self.reparametrisation.fc_correction and self.reparametrisation.fc_correction.grad:
        if isinstance(self.reparametrisation.fc_correction, xray.shelx_extinction_correction):
          OV.SetExtinction(self.reparametrisation.fc_correction.value)
        elif isinstance(self.reparametrisation.fc_correction, getattr(xray, 'shelx_aniso_extinction_correction', ())):
          from cctbx_olex_adapter import set_exti_aniso
          set_exti_aniso(self.reparametrisation.fc_correction.values)
        elif isinstance(self.reparametrisation.fc_correction, xray.shelx_SWAT_correction):
          OV.SetSWAT(self.reparametrisation.fc_correction.g,
            self.reparametrisation.fc_correction.U)
      for (i,r) in enumerate(self.shared_rotated_adps):
        if r.refine_angle:
          olx.xf.rm.UpdateCR('olex2.constraint.rotated_adp', i, r.angle.value*180/math.pi)
      for (i,r) in enumerate(self.shared_rotating_adps):
        if r.refine_angle:
          olx.xf.rm.UpdateCR('olex2.constraint.rotating_adp', i, r.scale.value,
            r.alpha.value*180/math.pi, r.beta.value*180/math.pi, r.gamma.value*180/math.pi)
      self.complete_update()
      # c33: headless refinements defer EndUpdate (TLattice::Init) to the end
      # of the run - nothing reads the lattice between cycles, the setters
      # above touch only the AU and RM. See refinementWrapper.do.
      if self.defer_end_update:
        self._end_update_pending = True
      else:
        olx.xf.EndUpdate()
        if OV.HasGUI():
          olx.Refresh()
      if OV.isInterruptSet():
        self.iterations_object.n_iterations = self.iterations_object.n_max_iterations
        self.iterations_object.interrupted = True
    defer_end_update = False
    _end_update_pending = False

    def flush_olex(self):
      if self._end_update_pending:
        self._end_update_pending = False
        olx.xf.EndUpdate()

    # interface functions - do not delete
    def complete_update(self):
      pass
    def on_completion(self):
      pass
    def update_BASF(self):
      if not self.twin_fractions:
        return
      for idx, fraction in enumerate(self.twin_fractions):
        if fraction.grad:
          olx.xf.rm.BASF(idx, fraction.value)

  return normal_eqns

from scitbx.lstbx import normal_eqns_solving

class iterations_with_shift_analysis(normal_eqns_solving.iterations):
  convergence_as_shift_over_esd = 1e-3
  max_ls_shift_over_su = None
  iteration_listeners = []

  def shifts_to_analyse(self):
    """ The shifts whose size is to be reported.

    For the solvers here that is the step about to be taken, which is what the
    normal equations were just solved for. A solver which does not move along
    that step reports the shifts it actually applied instead.
    """
    return self.non_linear_ls.step()

  def standard_uncertainties(self):
    """ The s.u. of the independent parameters.

    This is the expensive half of the shift analysis: it solves the normal
    equations, which costs a Cholesky decomposition and, since solving consumes
    the normal matrix, obliges anything still needing the normal equations to
    build them again.
    """
    return flex.sqrt(
      self.non_linear_ls.covariance_matrix().matrix_packed_u_diagonal())

  def analyse_shifts(self, limit_shift_over_su=None):
    if self.max_ls_shift_over_su is not None:
      return
    x = self.shifts_to_analyse()
    # kept for the parameter table of the .oxl
    self.ls_shifts, self.ls_su = x, self.standard_uncertainties()
    ls_shifts_over_su = x/self.ls_su
    max_shift_i = 0
    s_sum = 0
    for i,s in enumerate(ls_shifts_over_su):
      s_sum += abs(s)
      if abs(ls_shifts_over_su[max_shift_i]) < abs(s):
        max_shift_i = i
    #max shift for the LS
    self.mean_ls_shift_over_su = s_sum/len(ls_shifts_over_su)
    self.max_ls_shift_over_su = ls_shifts_over_su[max_shift_i]
    r = self.non_linear_ls.actual.reparametrisation
    J = r.jacobian_transpose_matching_grad_fc().transpose()
    spc = 0
    for ip in r.independent_scalar_parameters:
      spc += ip.n_param
    if max_shift_i >= J.n_cols-spc:
      if r.thickness is not None and r.thickness.grad_index == max_shift_i:
        self.max_shift_for = "EDT"
      elif r.fc_correction and r.fc_correction.grad and\
           max_shift_i >= r.fc_correction.grad_index and\
           max_shift_i < r.fc_correction.grad_index + r.fc_correction.n_param:
        self.max_shift_for = "EXTI/SWAT"
      elif r.dispersion_radial is not None and r.dispersion_radial.grad and\
           max_shift_i >= r.dispersion_radial.grad_index and\
           max_shift_i < r.dispersion_radial.grad_index + r.dispersion_radial.n_param:
        # last of the independent scalars, so without this branch its shifts
        # fall through to the BASF fallback and are reported as a twin fraction
        from DispRadial.disp_radial import coefficient_label
        self.max_shift_for = coefficient_label(
          r.dispersion_radial, max_shift_i - r.dispersion_radial.grad_index)
      else:
        self.max_shift_for = "BASF%s" %(max_shift_i - (J.n_cols - spc) + 1)
    else:
      for e in J.col(max_shift_i):
        self.max_shift_for = r.component_annotations[e[0]]
        break
    #self.shifts_over_su = J * self.ls_shifts_over_su
    #self.max_shift_over_su = flex.max(self.shifts_over_su)
    if abs(self.max_ls_shift_over_su) < self.convergence_as_shift_over_esd:
      return True
    if limit_shift_over_su is not None and abs(self.max_ls_shift_over_su) > limit_shift_over_su:
      shift_scale = limit_shift_over_su/self.max_ls_shift_over_su
      x *= abs(shift_scale)
      self.report_damp(abs(shift_scale), abs(self.max_ls_shift_over_su), self.max_shift_for)
    return False

  def report_damp(self, scale, largest, label):
    """ Say that DAMP shortened this cycle's step, by how much and for which parameter.

    A DAMP-limited step was invisible: on a protein every cycle of a run can be
    shortened by one parameter (a freely refined H U_iso, say) and R1 then barely
    moves, which reads as a refinement that does not converge.
    """
    # kept for the cycle's row (show_cycle_summary prints and clears it); the shift/su
    # column of that row names the parameter
    self.last_damp = (scale, largest, label)

  def reset_shifts(self):
    self.max_ls_shift_over_su = None
    self.max_shift_for = None

  def on_cycle_completion(self, iteration, n_iterations):
    for l in iterations_with_shift_analysis.iteration_listeners:
      l(iteration, n_iterations)

class naive_iterations_with_damping_and_shift_limit(
    normal_eqns_solving.naive_iterations_with_damping,
    iterations_with_shift_analysis):
  max_shift_over_esd = 15

  def do(self):
    self.n_iterations = 0
    timer = OV.IsDebugging()
    start_t = time.time()
    while self.n_iterations < self.n_max_iterations:
      t1 = time.time()
      self.reset_shifts()
      self.non_linear_ls.actual.xray_structure.wavelength = self.parent.wavelength
      self.non_linear_ls.build_up()
      t2 = time.time()
      if self.has_gradient_converged_to_zero(): break
      self.do_damping(self.damping_value)
      self.non_linear_ls.solve()
      if self.had_too_small_a_step() or self.analyse_shifts(self.max_shift_over_esd):
        # the matrix standing is the damped one: rebuild it at the same model,
        # or the s.u. depend on whether the run converged or hit the cycle limit
        if self.damping_value:
          self.non_linear_ls.actual.xray_structure.wavelength = \
            self.parent.wavelength
          self.non_linear_ls.build_up()
        break
      self.non_linear_ls.step_forward()
      if timer:
        print("-- " + "{:10.5f}".format(t2-t1) + " for reset+build_up")
        print("-- " + "{:10.5f}".format(time.time()-t2) + " for damping+ls_solve+step_forward")
      self.on_cycle_completion(self.n_iterations, self.n_max_iterations)
      self.n_iterations += 1
    else:
      # the cycle limit ended the run on a shift the last build never saw:
      # build once more, without a step, so that R, Fc and the s.u. belong to
      # the model that is reported
      if self.n_iterations and not getattr(self, 'interrupted', False):
        self.non_linear_ls.actual.xray_structure.wavelength = \
          self.parent.wavelength
        self.non_linear_ls.build_up()
    self.non_linear_ls.on_completion()
    if timer:
      print("Timing for building-up: %.3fs, iterations: %.3fs" %(
        self.non_linear_ls.normal_equations_building_time, time.time()-start_t))

  def __str__(self):
    return "Gauss-Newton with damping and shift scaling"


from smtbx.refinement import cgls, minimisers


class cgls_iterations(iterations_with_shift_analysis, cgls.cgls_iterations):
  """ Refine by conjugate gradient least squares.

  A cycle is one linearisation followed by conjugate gradients on it, so it
  counts as a refinement cycle in the same sense a Gauss-Newton cycle does, and
  the two are directly comparable. The normal matrix is never formed; the
  design matrix is, which is what limits this to structures of up to a thousand
  parameters or so, beyond which Gauss-Newton is faster again.
  """

  def begin_cycle(self):
    self.non_linear_ls.actual.begin_cycle()

  def end_cycle(self):
    self.reset_shifts()
    self.non_linear_ls.actual.end_cycle()
    self.on_cycle_completion(self.n_iterations, self.n_max_iterations)

  def had_small_enough_shifts(self, step, ls):
    """ Converged on the same criterion Gauss-Newton uses here.

    The base class compares the step against the size of the parameter vector,
    having no s.u. to hand. Olex2 does have an estimate of them by this point,
    end_cycle having just worked the shift/su out for the table, so the same
    threshold as every other solver in this file can be applied and the methods
    stay comparable. It is an estimate from the block diagonal and so errs
    towards saying not-yet-converged, which is the right way to err.
    """
    if self.max_ls_shift_over_su is None:
      return cgls.cgls_iterations.had_small_enough_shifts(self, step, ls)
    return abs(self.max_ls_shift_over_su) < self.convergence_as_shift_over_esd

  # SHELXL's DAMP, second argument, and the same default the Gauss-Newton path
  # here uses. Olex2 reads both from the .ins file and hands them over.
  max_shift_over_esd = 15

  def scale_shifts(self, step, problem, ls):
    """ Hold the largest shift/su to max_shift_over_esd, as DAMP asks.

    The s.u. are the block diagonal estimate the shift/su column of the table
    already rests on. They understate the true ones, correlations between atoms
    being ignored, so this errs towards limiting a step which did not need it,
    which is the safe direction for a damping instruction.
    """
    if not self.max_shift_over_esd:
      return step
    su = self.standard_uncertainties()
    if su is None or su.size() != step.size():
      return step
    shifts_over_su = step/su
    abs_s = flex.abs(shifts_over_su)
    largest = flex.max(abs_s)
    if largest > self.max_shift_over_esd:
      step = step*(self.max_shift_over_esd/largest)
      self.report_damp(self.max_shift_over_esd/largest, largest,
                       self._parameter_label(flex.max_index(abs_s)))
    return step

  def _parameter_label(self, i):
    """ Atom.parameter label of independent parameter i, as the shift/su column shows it. """
    try:
      r = self.non_linear_ls.actual.reparametrisation
      J = r.jacobian_transpose_matching_grad_fc().transpose()
      if i < J.n_cols:
        for e in J.col(i):
          return r.component_annotations[e[0]]
    except Exception:
      pass
    return "parameter #%d" % i

  def shifts_to_analyse(self):
    """ The shifts this cycle applied, which conjugate gradients produced
    rather than the normal equations.
    """
    if getattr(self, 'latest_step', None) is None:
      return flex.double(self.non_linear_ls.actual.n_parameters, 0)
    return self.latest_step

  def standard_uncertainties(self):
    """ Estimated from the block diagonal of the normal matrix.

    There is no covariance matrix to be had here, that being the whole point,
    so the shift/su column of a CGLS cycle rests on the preconditioner's
    blocks: each atom's own parameters against each other, and the correlations
    between atoms ignored. That understates the s.u. and so overstates
    shift/su, which is the safe direction for something being read as a
    convergence indicator. The values which reach the CIF are not these: the
    run ends with an ordinary build and solve, and refinement.py takes them
    from that.
    """
    problem = getattr(self, 'latest_problem', None)
    if problem is None:
      return iterations_with_shift_analysis.standard_uncertainties(self)
    variances = flex.double(problem.n_parameters, 0)
    for indices, inverse in self.latest_preconditioner:
      for j, i in enumerate(indices):
        variances[int(i)] = inverse[j, j]
    variances /= problem.sum_w_yo_sq
    # deliberately the goodness of fit even under a likelihood, where the
    # covariance itself does not want it (see
    # crystallographic_ls.variance_goof_factor). These s.u. are not reported;
    # DAMP divides the shifts by them, and its limit is a number users choose
    # against least-squares behaviour. Dropping the factor here raises the ML
    # s.u. about twelvefold on a restrained protein, DAMP then admits a step
    # about twelve times longer, and one protein ends a three cycle run at R1
    # 0.158 instead of 0.133. Keeping it holds the limiter to one scale across
    # targets, which is what makes a DAMP value mean the same thing in each.
    variances *= self.non_linear_ls.actual.restrained_goof()**2
    variances.set_selected(variances <= 0, 1e-30)
    return flex.sqrt(variances)

  def __str__(self):
    # which of the three ways the system was held is not a detail: it decides
    # how much memory the run wanted and how it spent its time, and auto may
    # have chosen differently from one structure to the next
    described = {'stored': 'stored design matrix',
                 'normal_matrix': 'normal matrix',
                 'matrix_free': 'recomputed design matrix'}
    mode = getattr(self, 'chosen_mode', None)
    if mode is None:
      return "conjugate gradient least squares"
    # smtbx records why (e.g. "design matrix 14470 MB (double precision) against a
    # budget of 2000 MB"); without it a protein silently took the slow normal-matrix path
    reason = getattr(self, 'mode_reason', None)
    return ("conjugate gradient least squares, %s%s"
            % (described.get(mode, mode), " (%s)" % reason if reason else ""))


try:
  from smtbx.refinement import kept_matrix
except ImportError:  # a cctbx bundle older than the method
  kept_matrix = None

if kept_matrix is not None:
  class kept_matrix_iterations(iterations_with_shift_analysis,
                               kept_matrix.kept_matrix_iterations):
    """ Gauss-Newton keeping one normal matrix across cycles; the cycles in
    between take b from a gradient pass. The s.u. always come from a full
    build of the reported model. """

    def prepare_build(self):
      self.non_linear_ls.actual.xray_structure.wavelength = self.parent.wavelength

    def begin_cycle(self):
      self.non_linear_ls.actual.begin_cycle()

    def end_cycle(self):
      self.reset_shifts()
      self.non_linear_ls.actual.end_cycle()
      self.on_cycle_completion(self.n_iterations, self.n_max_iterations)

    def shifts_to_analyse(self):
      if getattr(self, 'latest_step', None) is None:
        return flex.double(self.non_linear_ls.actual.n_parameters, 0)
      return self.latest_step

    def standard_uncertainties(self):
      # those of the kept build, for the shift/su column; the reported ones
      # come from the closing or certifying build
      if getattr(self, 'kept_su', None) is None:
        return iterations_with_shift_analysis.standard_uncertainties(self)
      return flex.double(self.kept_su)

    def report_scaled_step(self, scale, largest, index):
      self.report_damp(scale, largest,
                       cgls_iterations._parameter_label(self, index))

    def do(self):
      kept_matrix.kept_matrix_iterations.do(self)
      self.non_linear_ls.on_completion()


class scipy_iterations(iterations_with_shift_analysis,
                       minimisers.crystallographic_scipy_iterations):
  """ Refine with one of the minimisers of scipy.optimize.

  Unlike Gauss-Newton and Levenberg-Marquardt, these move the structure several
  times per iteration -- a line search or a trust region tries points and
  discards most of them -- so a cycle here is one iteration of the minimiser
  and not one move of the structure. Olex2 is fed, and a row printed, once per
  cycle; the number of objective evaluations that took is reported alongside,
  each of them costing about what one Gauss-Newton cycle costs.
  """

  # Working out shift/su every cycle would about double what a cycle costs: it
  # solves the normal equations, and because solving consumes the normal matrix
  # the next evaluation has to build them again, which is as much again as the
  # evaluation itself. The s.u. barely move from one cycle to the next, so they
  # are recomputed only every so often and reused in between. The shifts
  # themselves stay exact; only the scale they are measured against is allowed
  # to age, and the value which reaches the CIF is the one from the cycle where
  # the refinement has settled anyway.
  su_refresh_interval = 5
  # do() resets these; an L.S. 0 never calls it but still asks for the s.u.
  cached_su = None
  cached_su_cycle = 0

  def do(self):
    self.p_cycle_start = None
    self.cached_su = None
    self.cached_su_cycle = 0
    self.non_linear_ls.actual.begin_cycle()
    minimisers.crystallographic_scipy_iterations.do(self)
    if self.n_iterations:
      # Each cycle opens the next as it ends and none follows the last, so the
      # shift analysis after the run would measure an empty cycle and say 0.
      # Report the last cycle that ran, as Gauss-Newton does, against s.u. from
      # the final build (refinement.py solves it for the covariance anyway).
      (self.p_cycle_start,
       self.non_linear_ls.actual.xray_structure_pre_cycle) = self.last_cycle_start
      self.cached_su = None

  def standard_uncertainties(self):
    if (self.cached_su is None
        or self.n_iterations - self.cached_su_cycle
           >= self.su_refresh_interval):
      self.cached_su = \
        iterations_with_shift_analysis.standard_uncertainties(self)
      self.cached_su_cycle = self.n_iterations
      # solving for them has taken the normal matrix away
      self.invalidate_evaluation()
    return self.cached_su

  def shifts_to_analyse(self):
    """ The shifts applied since the cycle began, in units of the parameters.

    There is no step from the normal equations to report here, the minimiser
    having chosen where to go by itself.
    """
    if getattr(self, 'p_cycle_start', None) is None:
      # No cycle has completed. Either this is an L.S. 0, where the refinement
      # wrapper has built and solved the normal equations without ever calling
      # do(), and the step they give is what would be reported for
      # Gauss-Newton too; or the run stopped before its first cycle was over,
      # and nothing was applied at all.
      if self.non_linear_ls.step_equations().solved:
        return iterations_with_shift_analysis.shifts_to_analyse(self)
      return flex.double(self.non_linear_ls.opposite_of_gradient().size(), 0)
    shifts = self.p_model - self.p_cycle_start
    if self.parameter_scale is not None:
      shifts /= self.parameter_scale
    return shifts

  def on_iteration_completion(self):
    normal_eqns = self.non_linear_ls.actual
    if self.p_cycle_start is None:
      # the first cycle starts where the minimiser does, at p = 0
      self.p_cycle_start = flex.double(self.p_model.size(), 0)
    # where this cycle began, for do() to report against if it is the last
    self.last_cycle_start = (self.p_cycle_start,
                             normal_eqns.xray_structure_pre_cycle)
    # What gets reported and handed back to Olex2 must be the point the
    # minimiser accepted, not whichever trial point it last happened to try.
    # This usually costs nothing, the two being the same point.
    self.build_at(self.p_accepted)
    # end_cycle reports the cycle, which may or may not solve the normal
    # equations for fresh s.u.; standard_uncertainties invalidates the
    # evaluation itself on the cycles where it does
    normal_eqns.end_cycle()
    self.reset_shifts()
    self.p_cycle_start = self.p_model.deep_copy()
    normal_eqns.begin_cycle()
    self.on_cycle_completion(self.n_iterations, self.n_max_iterations)

  def __str__(self):
    return "%s via scipy.optimize.minimize" % self.method


class levenberg_marquardt_iterations(iterations_with_shift_analysis):
  tau = 1e-3

  @property
  def mu(self):
    return self._mu

  @mu.setter
  def mu(self, value):
    self.mu_history.append(value)
    self._mu = value

  def do_naive(self):
    normal_eqns_solving.naive_iterations_with_damping_and_shift_limit.do(self)
    self.non_linear_ls.build_up()

  def do(self):
    self.mu_history = flex.double()
    self.non_linear_ls.build_up()
    if self.has_gradient_converged_to_zero() or self.n_max_iterations == 0:
      return
    start_t = time.time()
    self.n_iterations = 0
    nu = 2
    a = self.non_linear_ls.normal_matrix_packed_u()
    self.mu = self.tau*flex.max(a.matrix_packed_u_diagonal())
    while self.n_iterations < self.n_max_iterations:
      self.reset_shifts()
      # fetched afresh each cycle: an OpenMP build (use_openmp) hands out new
      # storage, and the array held from before the loop would be damped instead
      a = self.non_linear_ls.normal_matrix_packed_u()
      a.matrix_packed_u_diagonal_add_in_place(self.mu)
      objective = self.non_linear_ls.objective()
      g = -self.non_linear_ls.opposite_of_gradient()
      self.non_linear_ls.solve()
      if self.had_too_small_a_step() or self.analyse_shifts(15):
        break
      h = self.non_linear_ls.step()
      expected_decrease = 0.5*h.dot(self.mu*h - g)
      self.non_linear_ls.step_forward()
      self.on_cycle_completion(self.n_iterations, self.n_max_iterations)
      self.n_iterations += 1
      self.non_linear_ls.build_up(objective_only=True)
      objective_new = self.non_linear_ls.objective()
      actual_decrease = objective - objective_new
      rho = actual_decrease/expected_decrease
      rejected = False
      if rho > 0:
        if self.has_gradient_converged_to_zero(): break
        self.mu *= max(1/3, 1 - (2*rho - 1)**3)
        nu = 2
        if OV.IsDebugging():
          print("Updating mu to %.3e and applying shifts" %self.mu)
      else:
        if self.mu < 1e16:
          self.non_linear_ls.step_backward()
          rejected = True
          self.mu *= nu
          nu *= 2
          if OV.IsDebugging():
            print("Increasing mu to %.3e and recalculating" % self.mu)
          else:
            print("Refinement did not improve, no shifts applied!")
        elif OV.IsDebugging():
          print("Mu is too big, skip increase")
      self.non_linear_ls.build_up()
      if rejected:
        # step_forward fed Olex2 the trial point just undone; fed again after
        # the rebuild so that the OSF is the restored point's, not the trial's
        self.non_linear_ls.feed_olex()
    # get proper s.u.
    self.non_linear_ls.build_up()
    self.non_linear_ls.on_completion()
    if OV.IsDebugging():
      print("Timing for building-up: %.3fs, iterations: %.3fs" %(
        self.non_linear_ls.normal_equations_building_time, time.time()-start_t))

  def __str__(self):
    return "Levenberg-Marquardt"

