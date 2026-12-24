import os, sys
import array
import olx
import OlexVFS
import time
import math
from io import StringIO

from PeriodicTable import PeriodicTable
from functools import reduce
try:
  olx.current_hklsrc
except:
  olx.current_hklsrc = None
  olx.current_hklsrc_mtime = None
  olx.current_reflections = None
  olx.current_mask = None
  olx.current_space_group = None
  olx.current_cell = None
  olx.current_observations = None

import olex
import olex_core

import time
import cctbx_controller as cctbx_controller
from cctbx import maptbx, miller, uctbx
from libtbx import easy_pickle, utils

from olexFunctions import OV
from scitbx.math import distributions

from History import hist

global twin_laws_d
twin_laws_d = {}

from scitbx.math import continued_fraction
from boost_adaptbx.boost import rational
from cctbx import sgtbx, xray
from cctbx.array_family import flex
import smtbx.utils

import numpy
import itertools
import operator
import fractions


# Anisotropic EXTI (debug only): the tensor X11 X22 X33 X12 X13 X23 of cctbx's
# shelx_aniso_extinction_correction lives in the ins header, EXTI carries its
# mean tr(X)/3, so switching it off falls back to the isotropic equivalent.
# An older or upstream cctbx lacks the class: () never matches isinstance and
# the tensor is ignored, so the refinement runs the isotropic EXTI
exti_aniso_correction = getattr(xray, 'shelx_aniso_extinction_correction', ())

def get_exti_aniso():
  v = OV.GetHeaderParam('exti.aniso')
  if not v or not exti_aniso_correction:
    return None
  return tuple(float(x) for x in v.split(','))

def set_exti_aniso(values, sus=None, su_mean=None):
  OV.SetHeaderParam('exti.aniso', ','.join('%.8g' % x for x in values))
  if sus is not None:
    OV.SetHeaderParam('exti.aniso_su', ','.join('%.2g' % x for x in sus))
  if su_mean is None:
    OV.SetExtinction(sum(values[:3])/3)
  else:
    OV.SetExtinction(sum(values[:3])/3, su_mean)

def exti_aniso_x(unit_cell, indices, X):
  """ x(h) = sum_p a_p X_p over the unit scattering vector u, as the C++ """
  u1, u2, u3 = unit_cell.reciprocal_space_vector(indices).each_normalize().parts()
  return 0.5*(X[0]*(1-u1*u1) + X[1]*(1-u2*u2) + X[2]*(1-u3*u3)) \
    - X[3]*u1*u2 - X[4]*u1*u3 - X[5]*u2*u3

def rt_mx_from_olx(olx_input):
  from libtbx.utils import flat_list
  return sgtbx.rt_mx(flat_list(olx_input[:-1]), olx_input[-1])

def basf_grads(model):
  """ refinement flags of the BASF values, False for those given as 10+x """
  n = len(model['basf'])
  return [not fixed for fixed in model.get('basf_fixed', (False,)*n)]

def twin_laws_from_model(twinning):
  """Every law of a TWIN card as sgtbx.rot_mx in the cctbx orientation (h*R, the
  transpose of the card): the powers for n>2 and the inversion partners for n<0"""
  twin_law = sgtbx.rot_mx([int(float(twinning['matrix'][j][i])*1000)
              for i in range(3) for j in range(3)], 1000)
  twin_multiplicity = twinning.get('n', 2)
  twin_laws = [twin_law]
  if twin_multiplicity > 2 or abs(twin_multiplicity) > 4:
    n = abs(twin_multiplicity)
    if twin_multiplicity < 0: n //= 2  # TWIN -6: R, R^2, then the inversion partners
    for i in range(n-2):
      twin_laws.append(twin_laws[-1].multiply(twin_law))
  if twin_multiplicity < 0:
    inv = sgtbx.rot_mx((-1,0,0,0,-1,0,0,0,-1))
    twin_laws.append(inv)
    for law in twin_laws[:-1]:
      twin_laws.append(law.multiply(inv))
  return twin_laws


def same_structure(x, y, cut=0.9):
  """ One structure if a half-cell shift or the inversion maps one on the other.
  ponytail: every half shift counts, not only the group's own """
  import itertools, math
  a, b = x.common_sets(y)
  h = a.indices().as_vec3_double()
  n = (flex.sum(flex.abs(a.data())**2)*flex.sum(flex.abs(b.data())**2))**.5
  for bb in (b.data(), flex.conj(b.data())):
    for t in itertools.product((0, .5), repeat=3):
      ph = flex.polar(flex.double(h.size(), 1.0),
                      2*math.pi*h.dot(flex.vec3_double(h.size(), t)))
      if flex.sum(flex.real(a.data()*flex.conj(bb)*ph)) > cut*n:
        return True
  return False

class twin_domains:
  def __init__(self, twin_axis, space, twin_law, twin_fraction, angle, fom, hklf5):
    self.space = space
    self.twin_axis = twin_axis
    self.twin_law = twin_law
    self.twin_fraction = twin_fraction
    self.angle = angle
    self.fom = fom
    self.hklf5 = hklf5


class OlexCctbxAdapter(object):
  def __init__(self, do_filter=True):
    import olexex
    t_init = time.perf_counter()
    if OV.HasGUI():
      sys.stdout.refresh = True
    self._xray_structure = None
    self._restraints_manager = None
    self.olx_atoms = olexex.OlexRefinementModel()
    self.wavelength = self.olx_atoms.exptl.get('radiation', 0.71073)
    self.reflections = None
    self.observations = None
    twinning=self.olx_atoms.model.get('twin')
    self.twin_fractions = None
    self.hklf_code = self.olx_atoms.model['hklf']['value']
    if twinning is not None:
      twin_fractions = flex.double(twinning['basf'])
      twin_multiplicity = twinning.get('n', 2)
      twin_laws = twin_laws_from_model(twinning)
      if len(twin_fractions) == 0:
        # perfect twinning
        # SHELX manual pages 7-6/7
        n = abs(twin_multiplicity)
        twin_fractions = flex.double([1/n]*(n-1))
        grad_twin_fractions = [False] * (n-1)
      else:
        grad_twin_fractions = basf_grads(twinning)
      if self.hklf_code == 2 or self.hklf_code >= 5:
        # With a batch-scaled format the BASF list holds the batch scale
        # factors first and the twin component fractions after them, so what is
        # left over once each twin law has taken its fraction is the batch
        # count.
        batch_cnt = len(twin_fractions)-len(twin_laws)
        # HKLF 5 already names the twin component of every reflection in the
        # file, and miller.array.as_xray_observations refuses twin components
        # alongside those batch numbers outright -- the two are competing
        # descriptions of the same thing. So a TWIN matrix cannot be combined
        # with it, whatever the BASF count, and saying so here is worth more
        # than the assertion deeper in cctbx that would say it otherwise.
        if self.hklf_code >= 5:
          from olexFunctions import ModelError
          raise ModelError(
          "a TWIN matrix cannot be used with HKLF %d: the file already " \
          "identifies each reflection's twin component. Either drop the TWIN " \
          "card and keep BASF, which is how HKLF %d expresses twinning, or " \
          "keep TWIN and use HKLF 4 data." %(self.hklf_code, self.hklf_code))
        # Zero batches is a model in its own right -- one TWIN law, one BASF,
        # and no batch scaling at all -- and is left with no twin fractions,
        # exactly as a refinement without a batch-scaled format would be. Fewer
        # BASF than laws is not a model, so that is refused with a message
        # saying which two numbers disagree.
        assert batch_cnt >= 0, \
          "%d BASF given for %d twin law(s): each law needs a fraction, and " \
          "any BASF beyond that are batch scale factors" \
          %(len(twin_fractions), len(twin_laws))
        if batch_cnt > 0:
          self.twin_fractions = tuple(
            [ xray.twin_fraction(twin_fractions[i], grad_twin_fractions[i])
              for i in range(batch_cnt)])
        self.twin_components = tuple(
          [xray.twin_component(law, fraction, grad)
           for law, fraction, grad in zip(
             twin_laws, twin_fractions[batch_cnt:], grad_twin_fractions[batch_cnt:])])
      else:
        assert len(twin_fractions) == abs(twin_multiplicity) - 1
        assert len(twin_fractions) == len(twin_laws)
        self.twin_components = tuple(
          [xray.twin_component(law, fraction, grad)
           for law, fraction, grad in zip(
             twin_laws, twin_fractions, grad_twin_fractions)])
    else:
      olx_tw_f = self.olx_atoms.model['hklf'].get('basf',None)
      if (self.hklf_code == 2 or self.hklf_code >= 5) and olx_tw_f is not None:
        twin_fractions = flex.double(olx_tw_f)
        self.twin_fractions = tuple(
          [ xray.twin_fraction(fraction, grad)
            for fraction, grad in zip(
              twin_fractions, basf_grads(self.olx_atoms.model['hklf']))])
      self.twin_components = None
      # **HKLF 5 without a BASF is HKLF 4 on the non-overlapped reflections.**
      # The solve ins is written by TIns::SaveForSolution, which keeps the HKLF
      # card but drops BASF, so every HKLF 5 sample reached the solver with an
      # empty twin-fraction list and as_xray_observations asserted on it: 283
      # of the 476 "no solution" cases of the whole-COD sweep (23 Sep 2026).
      # Nothing can be scaled without BASF, so the file is read as HKLF 4 and
      # cctbx_controller.reflections keeps only the reflections with no
      # overlapping component (what SHELXT does with HKLF 5 data). The MERG 0
      # that HKLF 5 requires goes with it: it would build the reflections in
      # P1 and leave the space-group suggestions without a Laue class
      # (2023214: "No space group could be suggested").
      if self.hklf_code == 5 and not self.twin_fractions:
        self.hklf_code = 4
        self.hklf5_as_hklf4 = True

    self.exti = self.olx_atoms.model.get('exti', None)
    self.exti_aniso = get_exti_aniso() if self.exti is not None else None
    self.swat = self.olx_atoms.model.get('swat', None)
    self.initialise_reflections(doFilter=do_filter)
    from connectivity_table import connectivity_table
    xs = self.xray_structure()
    if self._c33_lazy_ct:
      # c33: solve-side adapters never read it (no restraints are built), and
      # cctbx.py makes ~45 of them per case; built on first use from the same
      # two objects the eager call would have used
      self._c33_ct_args = (xs, self.olx_atoms)
    else:
      self.connectivity_table = connectivity_table(xs, self.olx_atoms)
    _c33_stat("init", t_init, cls=type(self).__name__)

  _c33_lazy_ct = False

  def __del__(self):
    #sys.stdout.refresh = False
    return

  def xray_structure(self, construct_restraints=False, shared_parameters=None,
                     space_group=None):
    if space_group is None:
      space_group = self.space_group
    if self._xray_structure is None or construct_restraints:
      if construct_restraints:
        restraints_iter=self.olx_atoms.restraints_iterator(
          self.connectivity_table.pair_sym_table,
          shared_parameters=shared_parameters)
        same_iter = self.olx_atoms.same_iterator()
      else:
        restraints_iter = None
        same_iter = None
      create_cctbx_xray_structure = cctbx_controller.create_cctbx_xray_structure(
        self.cell,
        space_group,
        self.olx_atoms.iterator(use_charges=True),
        restraints_iter=restraints_iter,
        constraints_iter=None, #self.olx_atoms.constraints_iterator()
        same_iter=same_iter
      )
      if construct_restraints:
        from smtbx.refinement import restraints
        proxies = create_cctbx_xray_structure.restraint_proxies()
        kwds = dict([(key+"_proxies", value) for key, value in proxies.items()])
        self._restraints_manager = restraints.manager(**kwds)
        self.constraints = create_cctbx_xray_structure.builder.constraints
      self._xray_structure = create_cctbx_xray_structure.structure()
      # The part tells two disorder components apart, and a tabulated
      # scattering table is keyed on it: an entry written for PART 2 is never
      # matched to a scatterer claiming to be in PART 0. Set it here, on the
      # structure every consumer shares, rather than in the refinement alone --
      # a map calculated straight after a refinement failed on exactly that.
      atoms = self.olx_atoms._atoms
      scatterers = self._xray_structure.scatterers()
      if len(atoms) == scatterers.size():
        for i, atom in enumerate(atoms):
          scatterers[i].set_part(atom['part'])
      else:
        print("Warning: %d atoms against %d scatterers, so disorder parts were "
              "left unset; a tabulated scattering table will not match."
              % (len(atoms), scatterers.size()))
      if self.olx_atoms.exptl.get("radiation_type", "xray") == "neutrons":
        OV.SetParam("snum.smtbx.atomic_form_factor_table", "neutron")
      table = OV.GetParam("snum.smtbx.atomic_form_factor_table")
      null_disp = table == "electron" or table == "neutron"
      # Deuterium is the same electron cloud as hydrogen, so it scatters X-rays
      # and electrons identically; only the neutron table tells them apart.
      # The X-ray tables carry D with H's curve; the electron table has no D
      # (5MON, 593 D), so H's curve is lent to D further down. D stays D on the
      # scatterer: renaming it to H dropped D from the CIF's _atom_type loop
      # and _atom_site_type_symbol, which checkCIF reports (user report 2026-12).
      has_d = any(sc.scattering_type == 'D' for sc in scatterers)
      sfac = self.olx_atoms.model.get('sfac')
      custom_gaussians = {}
      custom_fp_fdps = {}
      resonant_table = None
      #  default for DISP first
      if self.reflections._merge < 4:
        resonant_table = OV.GetParam("snum.smtbx.resonant_form_factor_table")
        if resonant_table != "brennan":
          try:
            if str(resonant_table) == 'Auto':
              resonant_table = 'Custom'
            self._xray_structure.set_inelastic_form_factors(
              self.wavelength, resonant_table)
          except Exception as e:
            if OV.IsDebugging():
              print("Failed to retrieve some resonant scattering factors")
              print(e)
          for sc in self._xray_structure.scatterers():
            if null_disp:
              custom_fp_fdps.setdefault(sc.scattering_type, (0.0, 0.0))
            else:
              custom_fp_fdps.setdefault(sc.scattering_type, (sc.fp, sc.fdp))
          if not null_disp and resonant_table in ("sasaki", "henke"):
            brennan_for_untabulated(custom_fp_fdps, resonant_table, self.wavelength)
        else:
          try:
            from brennan import brennan
            br = brennan()
            for sc in self._xray_structure.scatterers():
              if null_disp:
                custom_fp_fdps.setdefault(sc.scattering_type, (0.0, 0.0))
              else:
                scattering_type = 'H' if sc.scattering_type =='D' else sc.scattering_type
                fp_fdp = br.at_angstrom(self.wavelength, scattering_type)
                sc.fp, sc.fdp = fp_fdp
                custom_fp_fdps.setdefault(sc.scattering_type, (fp_fdp[0], fp_fdp[1]))
          except Exception as exc:
            print("Error: Brennan & Cowan failed (%s), switching to Sasaki!" %str(exc))
            resonant_table = "sasaki"
            try:
              self._xray_structure.set_inelastic_form_factors(
                        self.wavelength, resonant_table)
            except Exception as e:
              if OV.IsDebugging():
                print("Failed to retrieve some resonant scattering factors")
                print(e)
            for sc in self._xray_structure.scatterers():
              if null_disp:
                custom_fp_fdps.setdefault(sc.scattering_type, (0.0, 0.0))
              else:
                custom_fp_fdps.setdefault(sc.scattering_type, (sc.fp, sc.fdp))
            if not null_disp:
              brennan_for_untabulated(custom_fp_fdps, resonant_table, self.wavelength)
      if sfac is not None:
        from cctbx import eltbx
        for element, sfac_dict in sfac.items():
          if len(element) > 1:
            element = element.upper()[0] + element.lower()[1:]
          if 'gaussian' in sfac_dict:
            custom_gaussians.setdefault(element, eltbx.xray_scattering.gaussian(
              sfac_dict['gaussian'][0],
              [-b for b in sfac_dict['gaussian'][1]],
              sfac_dict['gaussian'][2]))
          custom_fp_fdps[element] = sfac_dict['fpfdp']
      if null_disp == True:
        resonant_table = "custom"
      self._xray_structure.set_custom_inelastic_form_factors(
        custom_fp_fdps, source=resonant_table)
      # no table goes past U, so f'/f'' beyond it are extrapolated unless DISP gives them
      from cctbx.eltbx import tiny_pse
      user_disp = set(k[0].upper() + k[1:].lower() for k in (sfac or {}))
      beyond_u = set()
      for t in custom_fp_fdps:
        el = ''.join(c for c in t if c.isalpha())
        if null_disp or el in user_disp: continue
        try:
          if tiny_pse.table(el).atomic_number() > 92: beyond_u.add(el)
        except Exception: pass
      OV.SetVar('olex2.disp_beyond_u', ', '.join(sorted(beyond_u)))
      if table == "electron" and OV.GetParam("snum.smtbx.electron_table_name") == "Peng-1996":
        if OV.GetParam("snum.refinement.program").startswith("olex2.refine"):
          custom_gaussians = {}
          print("Custom gaussians will not be used for the refinement! Using 5-Gaussian Peng-1996")
      # the resolution actually refined: SHEL/OMIT and lambda/2 cut the file's
      # own d_min, which may be junk below the it1992 table's 0.25 A (1561076)
      shel = self.reflections._get_shel(self.olx_atoms.model['omit'],
        self.olx_atoms.model.get('shel', None), self.wavelength)
      d_min = max(self.reflections.f_sq_obs.d_min(), shel['high'])
      if has_d and table == "electron" and 'D' not in custom_gaussians:
        # in custom_dict, so a rebuilt registry still knows D
        h_only = xray.structure(self._xray_structure,
          scatterers=flex.xray_scatterer([xray.scatterer("H")]))
        custom_gaussians['D'] = h_only.scattering_type_registry(
          custom_dict=custom_gaussians, table=str(table),
          d_min=d_min).gaussian("H")
      self._xray_structure.scattering_type_registry(
        custom_dict=custom_gaussians,
        table=str(table),
        d_min=d_min)
    # init disp
    for i, disp in self.olx_atoms.disp_iterator():
      sc = self._xray_structure.scatterers()[i]
      sc.fp, sc.fdp = disp
      sc.flags.set_grad_fp(True)
      sc.flags.set_grad_fdp(True)

    return self._xray_structure

  def restraints_manager(self):
    if self._restraints_manager is None:
      self.xray_structure(construct_restraints=True)
    return self._restraints_manager

  _free_set_refused = None

  def _free_set_key(self):
    """ (use_free_set, likelihood target, fraction, shells, deposited .free) - what the
    free split depends on, so a cached split is redone when any of it changes.

    HKLF 2 (per-reflection wavelengths), HKLF 5 (twin batches) and electron
    diffraction carry per-reflection data that a plain select() would drop, so the
    free set is refused for them, once and loudly, rather than split wrongly.
    """
    use = bool(OV.GetParam('snum.refinement.use_free_set'))
    if use:
      why = None
      if self.hklf_code == 2 or self.hklf_code >= 5:
        why = "HKLF %d data" % self.hklf_code
      elif OV.IsEDRefinement():
        why = "electron-diffraction refinement"
      if why:
        if self._free_set_refused != why:
          print("Free set not used: not supported for %s" % why)
          self._free_set_refused = why
        use = False
    if not use:
      return (False,)
    try:
      import free_set
      p = free_set._deposited_path()
      dep = (p, os.path.getmtime(p)) if p else None
    except Exception:
      dep = None
    return (True,
            likelihood_target_on(),
            OV.GetParam('snum.refinement.free_fraction'),
            OV.GetParam('snum.refinement.free_shells'),
            dep)

  def initialise_reflections(self, force=False, verbose=False, doFilter=True):
    self.cell = self.olx_atoms.getCell()
    self.space_group = "hall: "+str(olx.xf.au.GetCellSymm("hall"))
    hklf_matrix = utils.flat_list(self.olx_atoms.model['hklf']['matrix'])
    mx = [ continued_fraction.from_real(e, eps=1e-3).as_rational()
           for e in hklf_matrix ]
    den = reduce(rational.lcm, [ r.denominator() for r in mx ])
    nums = [ r.numerator()*(den//r.denominator()) for r in mx ]
    hklf_matrix = sgtbx.rot_mx(nums, den)
    reflections = olx.HKLSrc()
    if reflections:
      mtime = os.path.getmtime(reflections)
    else:
      mtime = time.time()
    merge_code = self.olx_atoms.model.get('merge')
    if getattr(self, 'hklf5_as_hklf4', False):
      merge_code = 2
    if (force or
        reflections != olx.current_hklsrc or
        mtime != olx.current_hklsrc_mtime or
        olx.current_reflections.hklf_code != self.hklf_code or
        (olx.current_reflections is not None and merge_code != olx.current_reflections._merge) or
        (olx.current_reflections is not None and
          (hklf_matrix != olx.current_reflections.hklf_matrix
            or self.space_group != olx.current_space_group
            # the GUI silently takes the cell from the hkl file's trailing ins
            # block (tasks.cpp, use_hkl_cell); a reflection set built on the
            # old cell keeps stale d-spacings
            or self.cell != getattr(olx, 'current_cell', None)))):
      olx.current_hklsrc = reflections
      olx.current_hklsrc_mtime = mtime
      olx.current_space_group = self.space_group
      olx.current_cell = self.cell
      olx.current_reflections = cctbx_controller.reflections(
        self.cell, self.space_group, reflections,
        hklf_code=self.hklf_code,
        hklf_matrix=hklf_matrix,
        merge_code=merge_code)
      olx.current_observations = None
    if olx.current_reflections and doFilter:
      self.reflections = olx.current_reflections
      self.observations = olx.current_observations
      if self.observations is not None:
        if not self.update_twinning(self.observations.ref_twin_fractions,
                                    self.observations.ref_twin_components):
          self.observations = None
        else:
          self.twin_fractions = self.observations.ref_twin_fractions
          self.twin_components = self.observations.ref_twin_components
    else:
      olx.current_reflections = cctbx_controller.reflections(
        self.cell, self.space_group, reflections,
        hklf_code=self.hklf_code,
        hklf_matrix=hklf_matrix,
        merge_code=merge_code)
      self.reflections = olx.current_reflections

    omit = self.olx_atoms.model['omit']
    shel = self.olx_atoms.model.get('shel', None)
    _shel = self.reflections._get_shel(omit, shel, self.wavelength)
    update = False
    if merge_code is None or merge_code != self.reflections._merge:
      self.reflections.merge(merge=merge_code)
      update = True
    if force or omit is None or omit != self.reflections._omit or _shel != self.reflections._shel:
      update = True
    # what the free split depends on; the split is cached with the reflections, so
    # a change here (toggling use_free_set, a new .free, switching to ML) must redo it
    free_key = self._free_set_key()
    if getattr(self.reflections, '_free_key', None) != free_key:
      update = True

    if update or self.observations is None:
      self.reflections.filter(omit, shel, self.olx_atoms.exptl['radiation'], doFilter=doFilter)
      # The test set comes out here, before the observations are built, so
      # every solver refines against the work set without any of them knowing
      # there is a test set at all - the alternative is teaching each mode
      # separately and having one of them quietly not do it.
      free_flags = f_sq_obs_free = None
      if free_key[0]:
        import free_set
        fo_sq = self.reflections.f_sq_obs_filtered
        free_flags = free_set.flags_for(fo_sq)
        if free_flags is not None:
          f_sq_obs_free = fo_sq.select(free_flags)
          if free_key[1]:
            # a likelihood target holds its free reflections out of the target
            # itself and needs them in the observations to estimate alpha and
            # beta: the test set stays in, as its free flags (see get_ml_kwds)
            pass
          else:
            self.reflections.f_sq_obs_filtered = fo_sq.select(~free_flags)
      # kept with the cached reflections: before, they lived on the adapter only,
      # so the second refinement of a session (cached observations) had no R_free
      self.reflections._free_key = free_key
      self.reflections.free_flags = free_flags
      self.reflections.f_sq_obs_free = f_sq_obs_free
      self.observations = self._twin_observations()
      olx.current_observations = self.observations
    self.free_flags = getattr(self.reflections, 'free_flags', None)
    self.f_sq_obs_free = getattr(self.reflections, 'f_sq_obs_free', None)

    if verbose:
      self.reflections.show_summary()

  def _twin_observations(self):
    # A non-integral TWIN law with HKLF 4: SHELXL drops a twin mate that misses
    # a node by more than ~0.01 1/A (4086474, 4519106), but some deposits were
    # refined with every mate rounded to the nearest node (4088875 La, mates
    # measured out to 0.02 1/A). Both rules are tried once per reflection set
    # and the one the input model fits better (wR2 on Fc^2) is kept.
    r, tc = self.reflections, self.twin_components
    laws = tuple(tuple(c.twin_law.as_double()) for c in tc) if tc else ()
    cut = getattr(r, '_twin_cutoff', {}).get(laws)
    if cut is None:
      cut = True
      if self.hklf_code < 5 and any(abs(x - round(x)) > 1e-6 for l in laws for x in l):
        try:
          wr = [self._twin_wr2(r.get_observations(self.twin_fractions, tc, twin_cutoff=k))
                for k in (True, False)]
          cut = wr[0] <= wr[1]
          print("TWIN non-integral law: wR2(Fc^2) %.4f with off-node mates dropped, "
                "%.4f rounded to the node -> %s" % (wr[0], wr[1], "dropped" if cut else "rounded"))
        except Exception as e:
          import traceback
          print("TWIN non-integral law: rule test failed (%r at %s), off-node mates dropped"
                % (e, traceback.extract_tb(e.__traceback__)[-1][1:3]))
      if not hasattr(r, '_twin_cutoff'):
        r._twin_cutoff = {}
      r._twin_cutoff[laws] = cut
    return r.get_observations(self.twin_fractions, tc, twin_cutoff=cut)

  def _twin_wr2(self, obs):
    # Fc in the model's group: the Fo set can be held in P1 (4086474, P-1)
    fo, xs = self.reflections.f_sq_obs_filtered, self.xray_structure()
    ms = miller.build_set(xs.crystal_symmetry(), fo.anomalous_flag(), d_min=0.9 * fo.d_min())
    fc = f_calc_from_scatterers(ms, xs, "direct").norm()
    tw = obs.twin(xs.space_group(), fo.anomalous_flag(), fc.indices(), fc.data()).data
    s = obs.sigmas
    w = 1 / flex.pow2(s.set_selected(s < 1e-6, 1e-6))
    y = obs.data
    k = flex.sum(w * y * tw) / flex.sum(w * tw * tw)
    return (flex.sum(w * flex.pow2(y - k * tw)) / flex.sum(w * y * y)) ** 0.5

  def mask_fo_sq(self):
    # The merged set, OMITs included: the mask completes every reflection it is
    # not given with |Fc| of the solvent-free model, so an OMITted low-angle
    # reflection empties the void (4347859: 75.7 e on merged data, 0 e on the
    # OMIT-filtered set; 24 of 146 COD voids). SHEL limits do not apply either.
    # Only the test set is held out - it must not reach the mask: a test
    # reflection's own Fo would otherwise flow into its F_calc through
    # f_mask, and R_free would no longer be free.
    r = self.reflections
    fo_sq = r.f_sq_obs_merged
    free = None
    if self.hklf_code < 5 and r.f_sq_obs_filtered is not None:
      key = getattr(r, '_free_key', None)
      if key and key[0] and not key[1]:
        free = getattr(r, 'f_sq_obs_free', None)
      elif likelihood_target_on():
        flags = getattr(r, 'free_flags', None) if key and key[0] else None
        if flags is None:
          from smtbx.refinement import sigma_a
          flags = sigma_a.deterministic_free_flags(
            r.f_sq_obs_filtered, float(OV.GetParam('snum.refinement.ml.free_fraction')))
        if flags.size() == r.f_sq_obs_filtered.size():
          free = r.f_sq_obs_filtered.select(flags)
    if free is None or free.size() == 0:
      return fo_sq.average_bijvoet_mates()
    return fo_sq.average_bijvoet_mates().lone_set(free.average_bijvoet_mates())

  def mask_extra_set(self, fo_sq):
    """ The reflections the refinement or R_free needs f_mask for that the mask's
    own Fo (mask_fo_sq, fo_sq here) leave out - the test set - or None. A mask
    predicts f_mask there from the work data alone, so R_free stays honest. """
    r = self.reflections
    if self.hklf_code >= 5 or r.f_sq_obs_filtered is None:
      return None
    needed = r.f_sq_obs_filtered
    key = getattr(r, '_free_key', None)
    if (key and key[0] and not key[1]
        and getattr(r, 'f_sq_obs_free', None) is not None):
      # least squares: the test set left the observations, R_free still needs it
      needed = needed.concatenate(r.f_sq_obs_free)
    extra = needed.average_bijvoet_mates().lone_set(fo_sq)
    return extra.set() if extra.size() else None

  def f_calc(self, miller_set,
             apply_extinction_correction=True,
             apply_twin_law=True,
             ignore_inversion_twin=False,
             one_h_function=None,
             algorithm="direct",
             twin_data=True):
    def evaluate_one_h_many(one_h_function, indices):
      evaluate_many = getattr(one_h_function, "evaluate_many", None)
      if evaluate_many is not None:
        return evaluate_many(indices)
      data = []
      data_append = data.append
      evaluate = one_h_function.evaluate
      for mi in indices:
        evaluate(mi)
        data_append(one_h_function.f_calc)
      return flex.complex_double(data)

    assert self.xray_structure().scatterers().size() > 0, "n_scatterers > 0"
    one_h_function = with_dispersion_radial(self.xray_structure(), one_h_function)
    if not miller_set:
        miller_set_ = self.observations.unique_mapped_miller_set
    else:
      miller_set_ = miller_set
    if ignore_inversion_twin and self.is_inversion_twin():
      apply_twin_law = False
    if apply_twin_law and self.twin_components:
      twin_sets = []
      #twin_component = self.twin_components[0]
      for twin_component in self.twin_components:
        twinning = cctbx_controller.hemihedral_twinning(
          twin_component.twin_law.as_double(), miller_set_)
        twin_sets.append(twinning.twin_complete_set)
      if len(twin_sets) > 1:
        twin_set = miller.union_of_sets(twin_sets)
      else:
        twin_set = twin_sets[0]
      if one_h_function:
        fc = twin_set.array(
          data=evaluate_one_h_many(one_h_function, twin_set.indices()))
      else:
        fc = f_calc_from_scatterers(twin_set, self.xray_structure(), algorithm)
      if twin_data:
        assert len(twin_sets) == 1
        value = twin_component.value
        if value < 0: value = 0
        elif value > 1: value = 1
        twinned_fc2 = twinning.twin_with_twin_fraction(
          fc.as_intensity_array(), value)
        if miller_set:
          fc = twinned_fc2.f_sq_as_f().phase_transfer(fc).common_set(miller_set)
        else:
          fc = twinned_fc2.f_sq_as_f().phase_transfer(fc)
    else:
      if one_h_function:
        fc = miller_set_.array(
          data=evaluate_one_h_many(one_h_function, miller_set_.indices()),
          sigmas=None)
      else:
        xs = self.xray_structure()
        if miller_set_.space_group_number() == 1 and\
           self.xray_structure().space_group() != miller_set_.space_group():
           #xs = xs.deep_copy()
           xs = xs.expand_to_p1()
        # the mask, the residual maps and the fcf each want Fc for the same
        # model, so the last ones computed are kept; see fc_store
        fc = fc_store.f_calc(xs, miller_set_, algorithm)
    if apply_extinction_correction and self.exti is not None:
      fc = fc.apply_shelxl_extinction_correction(self.exti_x(fc), self.wavelength)
    return fc

  def exti_x(self, ma, values=None):
    """ The EXTI x for every reflection of ma: the scalar, or x(h) of the
    anisotropic tensor (values, else the one read at start) when that is on.
    """
    if self.exti_aniso is None:
      return self.exti
    return exti_aniso_x(ma.unit_cell(), ma.indices(), values or self.exti_aniso)

  def get_one_h_function(self, table_file_name):
    return get_one_h_function(self.xray_structure(), table_file_name)

  def get_shelxl_weighting(self):
    from smtbx.refinement import least_squares
    weight = self.olx_atoms.model['weight']
    params = dict(a=0.1, b=0,
                  #c=0, d=0, e=0, f=1./3,
                  )
    for param, value in zip(list(params.keys())[:min(2, len(weight))], weight):
      params[param] = value
    return least_squares.mainstream_shelx_weighting(**params)

  def get_new_shelxl_weighting(self):
    from smtbx.refinement import least_squares
    weight = self.olx_atoms.model['weight']
    params = dict(a=0.1, b=0,
                  #c=0, d=0, e=0, f=1./3,
                  )
    for param, value in zip(list(params.keys())[:min(2, len(weight))], weight):
      params[param] = value
    return least_squares.new_shelx_weighting(**params)

  def get_unit_weighting(self):
    from smtbx.refinement import least_squares
    return least_squares.unit_weighting()

  def get_sigma_weighting(self):
    from smtbx.refinement import least_squares
    return least_squares.sigma_weighting()

  def get_sin_theta_over_lambda_weighting(self):
    from smtbx.refinement import least_squares
    weight = self.olx_atoms.model['weight']
    params = dict(unit_cell = self._xray_structure._unit_cell, a=weight[0] if len(weight) > 0 else 0.1)
    return least_squares.stl_weighting(**params)

  def compute_weights(self, fo2, fc, fc2_data=None, reset_scale_factor = False):
    weight = self.olx_atoms.model['weight']
    params = [0.1, 0, 0, 0, 0, 1./3]
    for i, v in enumerate(weight):
      params[i] = v

    if reset_scale_factor:
      # this requires complex numbers
      #scale_factor = fo2.scale_factor(fc)
      if fc2_data is None:
        if fc.is_complex_array():
          fc2_data = flex.norm(fc.data())
        else:
          fc2_data = flex.pow2(fc.data())
      scale_factor = flex.sum(fo2.data()*fc2_data) / flex.sum(flex.pow2(fc2_data))
    else:
      scale_factor = OV.GetOSF()
    if OV.GetParam("snum.refinement.program").startswith("olex2.refine"):
      scheme = OV.GetParam("snum.refinement.weighting_scheme", "shelx")
      if scheme == "shelx":
        weighting = self.get_shelxl_weighting()
      elif scheme.lower() == "default":
        weighting = self.get_shelxl_weighting()
      elif scheme == "new_shelx":
        weighting = self.get_new_shelxl_weighting()
      elif scheme == "unit":
        weighting = self.get_unit_weighting()
      elif scheme == "sigma":
        weighting = self.get_sigma_weighting()
      elif scheme == "sin_theta_over_lambda":
        weighting = self.get_sin_theta_over_lambda_weighting()
      elif scheme == "stl":
        weighting = self.get_sin_theta_over_lambda_weighting()
      else:
        print("Unknown weighting scheme %s, using shelx!" %scheme)
        weighting = self.get_shelxl_weighting()
      if fc2_data is None:
        fc2_data = fc.as_intensity_array().data()
      # the double columns as python arrays: a flex element access per value
      # costs as much as the weight itself; same values, bitwise
      col = lambda a: array.array('d', bytes(a.copy_to_byte_str()))
      compute = weighting.compute
      return flex.double([compute(f, s, c, h, scale_factor) for f, s, c, h in
        zip(col(fo2.data()), col(fo2.sigmas()), col(fc2_data), fo2.indices())])
    else:
      weighting = xray.weighting_schemes.shelx_weighting(*params,
        wavelength=self.wavelength)
      weighting.observed = fo2
      weighting.compute(fc, scale_factor)
      return weighting.weights

  def load_mask(self, check_f_calc=False):
    """ check_f_calc: return None (so the caller recomputes) when the stored .fab was
    made against the other kind of F_calc; only the refinement asks for it. """
    import gui
    prg = OV.GetParam('snum.refinement.recompute_mask_before_refinement_prg', "Olex2")
    _ =  os.path.splitext(OV.HKLSrc())[0]
    indices = []
    data = []
    fab_path = f"{_}.fab"
    # put prg's kept mask in place if the active .fab is the other program's
    gui.tools.GetMaskInfo.select_fab(prg)
    if os.path.exists(fab_path):
      OV.SetVar('masking_dte', time.ctime(os.path.getmtime(fab_path)))
      OV.SetVar('masking_src', os.path.basename(fab_path))
      lines, fab_path, prg = gui.tools.GetMaskInfo.get_and_check_mask_origin(fab_path, prg)
      if not lines:
        return
      if prg == "Olex2" and check_f_calc:
        # an IAM mask reused under a NoSpherA2 table (or the reverse) put the other
        # model's residual into the solvent; recompute instead (refinement.py does on None)
        msg = _fab_f_calc_mismatch(lines) or _fab_held_out_mismatch(
          lines, held_out_fingerprint(self.mask_extra_set(self.mask_fo_sq())))
        if msg:
          print(msg)
          return None
      for l in lines:
        fields = l.split()
        if len(fields) < 5:
          break
        try:
          idx = (int(fields[0]), int(fields[1]), int(fields[2]))
          if idx == (0,0,0):
            break
          indices.append(idx)
          data.append(complex(float(fields[3]), float(fields[4])))
        except:
          pass
      miller_set = miller.set(
        crystal_symmetry=self.xray_structure().crystal_symmetry(),
        indices=flex.miller_index(indices)).auto_anomalous()
      return miller.array(miller_set=miller_set, data=flex.complex_double(data)).map_to_asu()
    mask_fn = os.path.join(OV.StrDir(), OV.StructureName())+"-f_mask.pickle"
    if os.path.exists(mask_fn):
      return easy_pickle.load(mask_fn)
    import olex_core
    mask = olex_core.GetMask()
    if mask is None:
      return None
    miller_set = miller.set(
      crystal_symmetry=self.xray_structure().crystal_symmetry(),
      indices=flex.miller_index(mask[0])).auto_anomalous()
    return miller.array(miller_set=miller_set, data=flex.complex_double(mask[1])).map_to_asu()

  def mask_match(self, f_mask, Fobs, Fcalc):
    """Returns, updated if required, f_mask, and Fcalc for the given mask"""
    if not f_mask:  return Fcalc
    # should cover any unmerged dataset
    if f_mask.space_group() != self.reflections.f_sq_obs.space_group():
      if Fobs.space_group() == sgtbx.space_group("P 1"):
        f_mask = f_mask.expand_to_p1()
      else:
        raise Exception("Mask space group does not match the observations!")
    elif not Fobs.space_group().is_centric() and Fobs.anomalous_flag():
      f_mask = f_mask.generate_bijvoet_mates()
    f_mask = f_mask.common_set(Fobs)
    return (f_mask, None if not Fcalc else Fcalc.array(data=Fcalc.data()+f_mask.data()))

  def mask_load_and_match(self, Fobs, Fcalc):
    """Loads the mask and returns updated Fcalc"""
    return self.mask_match(self.load_mask(), Fobs, Fcalc)

  # complete - detwins the whole index range rather than just measured refs, used in masking
  def get_fo_sq_fc(self, one_h_function=None, filtered=True, merge=True, complete=False,
                   return_scale_indices=False):
    scale_indices = None
    if filtered:
      fo2 = self.reflections.f_sq_obs_filtered
      if self.hklf_code in (2, 5):
        scale_indices = self.reflections.batch_numbers
    else:
      fo2 = self.reflections.f_sq_obs_merged
      if self.hklf_code in (2, 5) and self.reflections.batch_numbers_array is not None:
        scale_indices = self.reflections.batch_numbers_array.data()
    miller_set = None
    if one_h_function:
      try:
        fc = self.f_calc(miller_set, self.exti is not None, True, False,
                       one_h_function=one_h_function, twin_data=False)
      except Exception as e:
        print("Error during calculation of F_calcs: %s"%(str(e)))
        return None, None
    else:
      fc = self.f_calc(miller_set,
       apply_extinction_correction=self.exti is not None,
       ignore_inversion_twin=False,
       apply_twin_law=True,
       twin_data=False)
    dtw = self.observations.detwin(
      fo2.crystal_symmetry().space_group(),
      fo2.anomalous_flag(),
      fc.indices(),
      fc.as_intensity_array().data(), complete)
    fo2 = miller.array(
        miller_set=miller.set(
          crystal_symmetry=fo2.crystal_symmetry(),
          indices=dtw.indices,
          anomalous_flag=fo2.anomalous_flag()),
        data=dtw.data,
        sigmas=dtw.sigmas).set_observation_type(fo2)
    if merge:
      fo2 = fo2.merge_equivalents(algorithm="shelx").array().map_to_asu()
      fc = fc.common_set(fo2)
      if fc.size() != fo2.size():
        fo2 = fo2.common_set(fc)
      scale_indices = None
    else:
      lt = miller.lookup_tensor(fc.indices(), fc.space_group(), fc.anomalous_flag())
      fc_data_ = fc.data()
      fc_data = []
      for h in fo2.indices():
        fc_data.append(fc_data_[lt.find_hkl(h)])
      fc = miller.array(
          miller_set=miller.set(
            crystal_symmetry=fc.crystal_symmetry(),
            indices=fo2.indices(),
            anomalous_flag=fc.anomalous_flag()),
          data=flex.complex_double(fc_data))\
            .set_observation_type(fo2)
      if scale_indices is not None and scale_indices.size() != fo2.size():
        scale_indices = None
    if return_scale_indices:
      return (fo2, fc, scale_indices)
    return (fo2, fc)

  def update_twinning(self, tw_f, tw_c):
    if self.twin_fractions is not None:
      if tw_f is None or len(tw_f) != len(self.twin_fractions):
        return False
      for i,f in enumerate(self.twin_fractions):
        tw_f[i].value = f.value
    elif tw_f is not None:
      return False

    if self.twin_components is not None:
      if tw_c is None or len(tw_c) != len(self.twin_components):
        return False
      for i,f in enumerate(self.twin_components):
        if f.twin_law != tw_c[i].twin_law:
          return False
        tw_c[i].value = f.value
    elif tw_c is not None:
      return False
    return True

  def is_inversion_twin_ex(self):
    """
    Returns  a tuple if the first twin component is an inversion and if it is
    being refined
    """
    if not self.twin_components:
      return (False, False)
    return (self.twin_components[0].twin_law.as_double() ==\
        sgtbx.rot_mx((-1,0,0,0,-1,0,0,0,-1)).as_double(),
        self.twin_components[0].grad)

  def is_inversion_twin(self):
    """
    Checks if the first twin component is an inversion
    """
    return self.is_inversion_twin_ex()[0]

FAB_F_CALC_TAG = "_olex2_mask_f_calc"
FAB_HELD_OUT_TAG = "_olex2_mask_held_out"


def likelihood_target_on():
  """ As FullMatrixRefine.get_ml_target: MLF/MLI picked, or the older ml.enabled. """
  return (OV.GetParam('snum.refinement.method') in ('MLF', 'MLI')
          or bool(OV.GetParam('snum.refinement.ml.enabled')))


def held_out_fingerprint(extra):
  """ 'none', or the count and a checksum of the reflections a mask was made without
  (mask_extra_set), so a stored .fab is reused only for the same test set. """
  if extra is None:
    return "none"
  import zlib
  idx = sorted(tuple(h) for h in extra.indices())
  return "%d %08x" % (len(idx), zlib.crc32(repr(idx).encode()) & 0xffffffff)


def _fab_held_out_mismatch(lines, current):
  """ A message if the stored mask may hold the Fo of reflections this refinement
  holds out, else None. No test set now: any stored mask will do. """
  if current == "none":
    return None
  tag = None
  for l in lines:
    if l.startswith(FAB_HELD_OUT_TAG):
      tag = l[len(FAB_HELD_OUT_TAG):].strip().strip("'")
  if tag == current:
    return None
  return ("The stored mask (.fab) %s; this refinement holds out %s reflections:"
          " recomputing it without their Fo"
          % ("was made for another test set" if tag else
             "does not record which reflections it was made without",
             current.split()[0]))


def write_fab(f_mask, fab_path=None, f_calc_kind=None, held_out=None):
  """ f_calc_kind: 'spherical' or 'aspherical <table>', the F_calc the mask was made
  against; written after the terminator (readers stop there) so load_mask can tell
  an IAM mask from a NoSpherA2 one. None (unknown, e.g. a copied mask) writes no tag.
  held_out: held_out_fingerprint() of the reflections left out of the mask's Fo. """
  if not fab_path:
    fab_path = os.path.splitext(OV.HKLSrc())[0] + ".fab"
    # the active .fab may hold the other program's mask: keep it (GetMaskInfo)
    import gui
    gui.tools.GetMaskInfo.keep_active_fab()
  with open(fab_path, "w") as f:
    for i,h in enumerate(f_mask.indices()):
      line = "%d %d %d " %h + "%.4f %.4f" % (f_mask.data()[i].real, f_mask.data()[i].imag)
      print(line, file=f)
    print("0 0 0 0.0 0.0", file=f)
    if f_calc_kind:
      # quoted: one CIF-style token, whatever the table's name holds
      print("%s '%s'" % (FAB_F_CALC_TAG, f_calc_kind), file=f)
    if held_out:
      print("%s '%s'" % (FAB_HELD_OUT_TAG, held_out), file=f)


def _fab_f_calc_mismatch(lines):
  """ A message if the stored mask was made against the other kind of F_calc than this
  refinement uses (spherical vs NoSpherA2 table), else None. Untagged (older) files
  are trusted as before, with a note when a table is in use. """
  tag = None
  for l in lines:
    if l.startswith(FAB_F_CALC_TAG):
      tag = l[len(FAB_F_CALC_TAG):].strip().strip("'")
  now_aspherical = bool(OV.IsNoSpherA2())
  if tag is None:
    if now_aspherical:
      print("Note: the stored mask (.fab) does not record which F_calc it was made from;"
            " if it predates the NoSpherA2 table, recompute it")
    return None
  was_aspherical = tag.startswith("aspherical")
  if was_aspherical != now_aspherical:
    return ("The stored mask was made from %s F_calc, this refinement uses %s ones:"
            " recomputing it" % ("table" if was_aspherical else "spherical",
                                 "table" if now_aspherical else "spherical"))
  return None

from smtbx import absolute_structure

class hooft_analysis(absolute_structure.hooft_analysis):
  def __init__(self, olex2_adaptor=None, probability_plot_slope=None, use_fcf=False):
    self.olex2_adaptor = olex2_adaptor
    if self.olex2_adaptor is None:
      self.olex2_adaptor = OlexCctbxAdapter()
    self.reflections = self.olex2_adaptor.reflections
    if probability_plot_slope is not None:
      probability_plot_slope = float(probability_plot_slope)
    if use_fcf:
      fcf_path = OV.file_ChangeExt(OV.FileFull(), "fcf")
      if not os.path.exists(fcf_path):
        olx.Echo("No fcf file is present", m="error")
        return
      reflections = list(miller.array.from_cif(file_path=str(fcf_path)).values())[0]
      try:
        fo2 = reflections['_refln_F_squared_meas']
        fc2 = reflections['_refln_F_squared_calc']
      except:
        print('Unsupported format, _refln_F_squared_meas and " +\
        "_refln_F_squared_calc is expected')
        return
      fc = fc2.f_sq_as_f().phase_transfer(flex.double(fc2.size(), 0))
      if self.olex2_adaptor.hklf_code == 5:
        fo2 = fo2.merge_equivalents(algorithm="shelx").array().map_to_asu()
        fc = fc.common_set(fo2)
      scale = 1
    else:
      if (self.olex2_adaptor.hklf_code < 5 and
          not self.reflections.f_sq_obs_filtered.anomalous_flag()):
        # the same answer as below, decided before F_calc over every reflection is
        # computed for nothing (30OR: 16 s of a 180 s refine 2)
        print("No Bijvoet pairs")
        return
      fo2, fc = self.olex2_adaptor.get_fo_sq_fc()
      weights = self.olex2_adaptor.compute_weights(fo2, fc)
      scale = fo2.scale_factor(fc, weights=weights)
    if not fo2.anomalous_flag():
      print("No Bijvoet pairs")
      return
    absolute_structure.hooft_analysis.__init__(
      self, fo2, fc, probability_plot_slope=probability_plot_slope, scale_factor=scale)

OV.registerFunction(hooft_analysis)

class students_t_hooft_analysis(OlexCctbxAdapter, absolute_structure.students_t_hooft_analysis):
  def __init__(self, nu=None, use_fcf=False):
    OlexCctbxAdapter.__init__(self)
    if use_fcf:
      fcf_path = OV.file_ChangeExt(OV.FileFull(), "fcf")
      if not os.path.exists(fcf_path):
        print("No fcf file is present")
        return
      reflections = miller.array.from_cif(file_path=str(fcf_path))
      fo2 = reflections['_refln_F_squared_meas']
      fc2 = reflections['_refln_F_squared_calc']
      fc = fc2.f_sq_as_f().phase_transfer(flex.double(fc2.size(), 0))
      scale = 1
    else:
      fo2 = self.reflections.f_sq_obs_filtered
      fc = self.f_calc(miller_set=fo2, ignore_inversion_twin=True)
      weights = self.compute_weights(fo2, fc)
      scale = fo2.scale_factor(fc, weights=weights)
    if not fo2.anomalous_flag():
      print("No Bijvoet pairs")
      return
    analysis = absolute_structure.hooft_analysis(fo2, fc, scale_factor=scale)
    bijvoet_diff_plot = absolute_structure.bijvoet_differences_probability_plot(
      analysis)
    if nu is not None:
      nu = float(nu)
    else:
      nu = absolute_structure.maximise_students_t_correlation_coefficient(
        bijvoet_diff_plot.y, 1, 300)
    distribution = distributions.students_t_distribution(nu)
    observed_deviations = bijvoet_diff_plot.y
    expected_deviations = distribution.quantiles(observed_deviations.size())
    fit = flex.linear_regression(
      expected_deviations[5:-5], observed_deviations[5:-5])
    self.slope = fit.slope()
    print("Student's t nu: %.1f" %nu)
    absolute_structure.students_t_hooft_analysis.__init__(
      self, fo2, fc, nu, scale_factor=scale, probability_plot_slope=self.slope)

OV.registerFunction(students_t_hooft_analysis)


# **What the solution knew, kept for the tidy-up to reuse.**
#
# `tidy_solution` runs from `RunPrg` after the solving run has finished, on a
# *new* `OlexCctbxSolve`, so anything stored on the instance is gone by then.
# The alternative -- recomputing the density from a map after the refinement --
# is the decision that stalled this feature: the solution map no longer matches
# the moved atoms, and an Fo/2Fo-Fc map from the tidy-up refinement has its Fc
# contaminated by the very assignment being corrected.
#
# Recording the *integrated densities* sidesteps it. They are a property of the
# solution map at a point, so they are as valid after the refinement as before,
# while `element_assignment.assign` refits its carbon scale over whatever sites
# survive -- which is precisely the part cleanup improves.
#
# Keyed by atom name because that is what survives the `.res` round trip,
# `compaq`, `refine` and `kill`. Positions do not: the atoms move 0.1-0.24 A in
# the refinement and `compaq` moves whole fragments between symmetry images.
_SOLUTION_EVIDENCE = {}


_GEOMETRY_MODEL = {}
_C33_REC = {}  # refinedElectronCounts: key -> (data object, (eo, ec))


# c33: per-stage timings for the speed review, one JSON line per event, only
# when FLINT_C33_STATS names a file; never read back, so output-neutral
_C33_STATS = os.environ.get("FLINT_C33_STATS")


def _c33_stat(ev, t0, **kw):
  if not _C33_STATS:
    return
  import json
  kw.update(ev=ev, dt=round(time.perf_counter() - t0, 4), pid=os.getpid())
  try:
    with open(_C33_STATS, "a") as f:
      f.write(json.dumps(kw) + "\n")
  except Exception:
    pass


def _reap(done):
  """ Wait for a NoSpherA2 launch whose answer is no longer wanted (and remove
  its directory), so a speculative launch never outlives its caller. """
  if done is not None:
    try:
      done()
    except Exception:
      pass


_NSA2_DLL = []


def _nsa2_dll():
  """ c36: NoSpherA2 as a DLL inside Olex2, loaded once per session, instead
  of a 75 MB process per geometry call.

  The launch was 0.4-0.6 s of a 0.05 s descriptor and FLINT makes ~7 per
  structure, 37 % of the wall on median COD ids (c35 profile, 31 Oct). The
  DLL (nosphera2_run, NoSpherA2 b94dbf69 or later; the 20 Sep DLL predates
  4e21f9b5 and is 4x slower than the exe) gives byte-identical descriptor.npy
  on 80/80 farm cases. `-calc_featomic_descriptors <list>` writes next to the
  xyz and `-out` names the log, so nothing depends on Olex2's cwd.

  Shipped by the NoSpherA2 distribution zip next to the exe in <BaseDir>,
  never by SVN; its tbb/omp runtimes sit beside it ($ORIGIN/@loader_path
  rpath, DLL folder on Windows). FLINT_NSA2_DLL overrides the path, "0"
  switches it off. Missing or unloadable -> None and the exe is launched as
  before. """
  if not _NSA2_DLL:
    h = None
    p = os.environ.get("FLINT_NSA2_DLL") or os.path.join(OV.BaseDir(),
      {"win32": "NoSpherA2.dll", "darwin": "libNoSpherA2.dylib"}.get(
        sys.platform, "libNoSpherA2.so"))
    if p != "0" and os.path.exists(p):
      try:
        import ctypes, threading
        # Linux: its statically linked deps must not bind to same-named
        # symbols Olex2 already loaded (the Pi cctbx crash, 7 Oct); macOS
        # two-level namespaces and Windows DLLs isolate them already
        mode = ctypes.DEFAULT_MODE
        if sys.platform.startswith("linux"):
          mode = os.RTLD_LOCAL | os.RTLD_DEEPBIND
        h = ctypes.CDLL(os.path.abspath(p), mode=mode)
        h.nosphera2_run.argtypes = [ctypes.c_int,
                                    ctypes.POINTER(ctypes.c_char_p)]
        h.nosphera2_run.restype = ctypes.c_int
        # ponytail: one call at a time, run_app owns cout and process-wide
        # state; calls are 0.05 s, so the second speculative one just queues
        h.olex_lock = threading.Lock()
        # rayon reads it once, at its first pool; the exe got the same value
        os.environ.setdefault("RAYON_NUM_THREADS", "4")
      except Exception as e:
        print("NoSpherA2 DLL not usable (%s); launching NoSpherA2.exe" % e)
        h = None
    _NSA2_DLL.append(h)
  return _NSA2_DLL[0]


def _geometry_model(path):
  """ The geometry-aid model, loaded once per Olex2 session.

  `geometry_aid.Model(path)` decompresses a 4.4 MB npz holding a 100 x 42,042
  float64 PCA matrix -- 33.6 MB once expanded -- and it measured **0.139 s**,
  against 0.030 s for the projection it exists to perform and 0.008 s for the
  three dense layers after it. Rebuilding it per call was affordable while
  there was one call per solve. FLINT now makes two, before and after the
  tidy-up, so it is worth keeping.

  Keyed on the file's modification time as well as its path: a developer
  dropping in a retrained model mid-session must get the new one, and a stale
  classifier would be invisible in every number it produced.
  """
  from smtbx.ab_initio import geometry_aid
  try:
    key = (path, os.path.getmtime(path))
  except OSError:
    key = (path, None)
  if key not in _GEOMETRY_MODEL:
    # one entry per file: one solve alternates the base, row-2 and full models,
    # and clearing them all rebuilt one on 320 of 372 calls (47 s in 40 cases)
    for k in [k for k in _GEOMETRY_MODEL if k[0] == path]:
      del _GEOMETRY_MODEL[k]
    _GEOMETRY_MODEL[key] = geometry_aid.Model(path)
  return _GEOMETRY_MODEL[key]


def _remember_density_evidence(densities, sites, allowed):
  """ Hold the densities until the peaks have names; see `_SOLUTION_EVIDENCE`. """
  _SOLUTION_EVIDENCE.clear()
  _SOLUTION_EVIDENCE["densities"] = list(densities)
  _SOLUTION_EVIDENCE["allowed"] = set(allowed or ())
  _SOLUTION_EVIDENCE["names"] = {}


def _name_density_evidence(index, name):
  """ Attach the Olex2 name a posted peak was given to its density. """
  if name and "names" in _SOLUTION_EVIDENCE:
    _SOLUTION_EVIDENCE["names"][str(name)] = index


class OlexCctbxSolve(OlexCctbxAdapter):
  _c33_lazy_ct = True

  def __init__(self):
    OlexCctbxAdapter.__init__(self)
    self.peak_normaliser = 1200 #fudge factor to get cctbx peaks on the same scale as shelx peaks

  def __getattr__(self, name):
    # only reached when normal lookup fails: the lazy connectivity table
    if name == "connectivity_table" and "_c33_ct_args" in self.__dict__:
      from connectivity_table import connectivity_table
      self.connectivity_table = connectivity_table(
        *self.__dict__.pop("_c33_ct_args"))
      return self.connectivity_table
    raise AttributeError("'%s' object has no attribute '%s'"
                         % (type(self).__name__, name))

  def runChargeFlippingSolution(self, verbose="highly", solving_interval=60,
                                mode="classic"):
    """ Solve. `mode` selects which of the two solution methods is running.

    `classic` is the original single charge-flipping run, unchanged, and is
    what the `Charge Flipping` method calls. `auto` is the multi-attempt
    pipeline -- ranked trials, a space-group shortlist and element types --
    and is what `FLINT` calls.

    Defaulting to `classic` is deliberate: anything already calling this
    without the argument gets the behaviour it has always had.
    """
    import time
    t1 = time.time()
    from smtbx.ab_initio import charge_flipping

    from libtbx import group_args

    t2 = time.time()
    print('imports took %0.3f ms' %((t2-t1)*1000.0))
    # Get the reflections from the specified path
    f_obs = self.reflections.f_obs
    data = self.reflections.f_sq_obs

    # merge them (essential!!)
    #
    # **Drop the anomalous flag before merging.** Olex2 hands over an array
    # with `Anomalous flag: True`, so merging keeps Friedel opposites apart.
    # Every number this pipeline was tuned and measured against was produced
    # from non-anomalous arrays (`cod_data.read_f_sq` builds them with
    # `anomalous_flag=False`), and charge flipping works from |F| assuming
    # Friedel's law in any case. Leaving it set means the GUI runs a different
    # input convention from the one all the measurements describe -- a
    # divergence no harness could ever have shown, because the harness is what
    # defined the convention.
    if f_obs.anomalous_flag():
      f_obs = f_obs.as_non_anomalous_array()
    merging = f_obs.merge_equivalents()
    f_obs = merging.array()
    f_obs.show_summary()

    # A screening or partial data set solves badly and should say so: under
    # half complete both overall (to the 2nd-percentile d) and to 1.2 A flags
    # 57 of 27,598 COD ids, 48 of them not fully clean (23 Oct 2026). Only
    # prints; the solve is unchanged
    if mode != "classic":
      try:
        d = sorted(f_obs.d_spacings().data())
        d2 = d[int(0.02*len(d))]
        c = f_obs.resolution_filter(d_min=d2).completeness()
        c12 = f_obs.resolution_filter(d_min=max(d2, 1.2)).completeness()
        if c < 0.5 and c12 < 0.5:
          print("Warning: the data are %.0f %% complete (%.0f %% to 1.2 A); "
                "this looks like a screening or partial data set, so expect a "
                "poor or no solution" % (100*c, 100*c12))
      except Exception:
        pass
      # Intensity-only twin check (twin_stats). Only prints; FLINT still
      # solves in the group it was given
      try:
        import twin_stats
        self.twin_check = twin_stats.intensity_twin_check(f_obs)
      except Exception as e:
        print("Twin check failed: %s" % e)

    params = OV.Params().programs.solution.smtbx.cf
    if (mode not in ("classic", "phai") and getattr(params, 'start_in_p1', False)
        and f_obs.space_group().order_z() > 1):
      f_obs = self.startInP1(f_obs)
    extra = group_args(
      max_attempts_to_get_phase_transition\
        = params.max_attempts_to_get_phase_transition,
      max_attempts_to_get_sharp_correlation_map \
        = params.max_attempts_to_get_sharp_correlation_map,
      max_solving_iterations=params.max_solving_iterations)
    formula = {}
    for element in str(olx.xf.GetFormula('list')).split(','):
      element_type, n = element.split(':')
      formula.setdefault(element_type, float(n))
    if params.amplitude_type == 'E':
      extra.normalisations_for = lambda f: f.amplitude_normalisations(formula)
    elif params.amplitude_type == 'quasi-E':
      def quasi(f):
        try:
          return charge_flipping.amplitude_quasi_normalisations(f)
        except AssertionError:
          # ponytail: the binned means extrapolate under zero on a few hundred
          # reflections (2222909: 311); the formula's Wilson E instead
          print("quasi-E normalisation failed on %d reflections; using E from "
                "the formula" % f.size())
          return f.amplitude_normalisations(formula)
      extra.normalisations_for = quasi

    # Set on every run so a previous run's table can never be shown beside a
    # new solution.
    self.solution_suggestions = None
    self.solution_f_obs = f_obs

    # **The method decides the mode, not the parameters.** The two solution
    # methods share this adapter and one phil namespace, so resolving "am I the
    # classic one?" from a parameter value would make the answer depend on
    # whichever settings page was touched last. `Charge Flipping` must behave
    # exactly as it always has for existing users and scripts, whatever the
    # pipeline's knobs happen to say.
    if mode == "classic":
      n_trials, want_groups, want_elements = 1, False, False
    elif mode == "phai":
      pp = OV.Params().programs.solution.phai
      n_trials, want_groups, want_elements = 1, bool(pp.symmetry_check), bool(pp.assign_elements)
    else:
      n_trials = max(1, int(getattr(params, 'n_trials', 8)))
      want_groups = bool(getattr(params, 'suggest_space_groups', True))
      want_elements = bool(getattr(params, 'assign_elements', True))
    self.assign_elements_wanted = want_elements

    self.origin_alternates, self.chosen_f_calc = [], None
    if mode == "phai":
      # PhAI phases, FLINT does the rest; no retry round (solve_args unset)
      f_calc = self.phaiSolution(f_obs)
      if f_calc is None:
        return False
      self.chosen_f_calc = f_calc
      try:
        self.origin_alternates = self.nearTiedOrigins(f_obs, f_calc)
      except Exception as e:
        print("Could not look for other origins: %s" % e)
      if want_groups:
        self.solution_suggestions = self.suggestSpaceGroups(f_obs)
    elif n_trials > 1:
      # kept for the retry round (`Method_cctbx_Flint._retry`)
      self.solve_args = (f_obs, params, extra, n_trials, verbose)
      f_calc = self.multiTrialSolution(f_obs, params, extra, n_trials, verbose)
      self.chosen_f_calc = f_calc
      try:
        self.origin_alternates = self.nearTiedOrigins(f_obs, f_calc)
      except Exception as e:
        print("Could not look for other origins: %s" % e)
      if want_groups:
        self.solution_suggestions = self.suggestSpaceGroups(f_obs)
    else:
      # The original single run, kept reachable so that the previous behaviour
      # is still available and comparable: it is not the same as one trial of
      # the multi-trial driver, because the solving iterator restarts itself up
      # to max_attempts_* times here and exactly once there.
      flipping = charge_flipping.weak_reflection_improved_iterator(
        delta=None,
        weak_reflection_fraction=getattr(params, 'weak_reflection_fraction',
                                         0.2))
      solving = charge_flipping.solving_iterator(
        flipping,
        f_obs,
        yield_during_delta_guessing=True,
        yield_solving_interval=solving_interval,
        **extra.__dict__
      )
      charge_flipping_loop(solving, verbose=verbose)
      f_calc = (solving.f_calc_solutions[0][0]
                if solving.f_calc_solutions else None)

    return self.placeSolution(f_calc)

  def phaiSolution(self, f_obs):
    """ Phases from the PhAI server for f_obs in its current group, as the
    PhAI plugin sends them; the P1 expansion stands in for FLINT's P1 map.
    The server phases to its own resolution (1 A for xray-p1-maxindex40),
    so the returned f_calc holds only the phased reflections.
    """
    import math, uuid
    import numpy as np
    import phai_exchange
    from libtbx import group_args
    from smtbx.ab_initio import charge_flipping
    i_obs = f_obs.f_as_f_sq()
    pp = OV.Params().programs.solution.phai
    # a phai_servers.json in the base dir names the remote servers, as in the COD
    # kits; otherwise PHAI_SERVERS_JSON or ~/.phai/servers.json
    servers = os.path.join(olx.BaseDir(), 'phai_servers.json')
    if not os.path.isfile(servers) or os.environ.get('PHAI_SERVERS_JSON'):
      servers = ""
    cfg = phai_exchange.build_server_config(servers_json_path=servers,
      selected_server=str(pp.server or "Auto"))
    models = phai_exchange.get_available_models(cfg)
    if not models:
      print("PhAI: the server offers no model")
      return None
    want = str(pp.model or "").strip()
    model = next((m for k, m in models.items() if want in (k, m.get("model_id"))),
                 None) if want else list(models.values())[0]
    if model is None:
      print("PhAI: the server has no model %s, it offers %s"
            % (want, ", ".join(m.get("model_id", k) for k, m in models.items())))
      return None
    sg = str(i_obs.space_group_info().type().number())
    viol = phai_exchange.check_model_guardrails(model, space_group=sg,
      cell_volume=i_obs.unit_cell().volume(), d_min=i_obs.d_min())
    if viol:
      if pp.guardrails:
        print("PhAI: outside the model's range, nothing sent: %s" % viol)
        return None
      print("PhAI: outside the model's range, sent anyway (guardrails off): %s" % viol)
    phases = None
    if pp.reuse_phases:
      xs = self.xray_structure()
      if xs.scatterers().size():
        f_calc = i_obs.structure_factors_from_scatterers(xs, algorithm="direct").f_calc()
        phases = np.ascontiguousarray(
          np.array(f_calc.phases(deg=True).data(), dtype="<f4")[np.newaxis, ...])
      else:
        print("PhAI: no atoms in the model, so no phases to reuse")
    idx = np.array(i_obs.indices(), dtype="<i4")
    refl = phai_exchange.ReflectionData(
      reflection_indices=np.ascontiguousarray(idx[np.newaxis, ...]),
      intensities=np.ascontiguousarray(
        np.array(i_obs.data(), dtype="<f4")[np.newaxis, ...]),
      amplitudes=None, phases=phases)
    cd = phai_exchange.CrystalData(
      unit_cell=tuple(float(x) for x in i_obs.unit_cell().parameters()),
      space_group=sg,
      operators=[op.as_xyz() for op in i_obs.space_group().all_ops()],
      reflections=refl, atoms=None)
    task = phai_exchange.build_task("phasing", cd, model_id=model["model_id"],
      job_id="phai_%s" % uuid.uuid4().hex[:12],
      options={"cycles": max(1, int(pp.cycles)), "reuse_phases": phases is not None,
               "bypass_guardrails": not pp.guardrails,
               "phase_extension": bool(pp.phase_extension), "force_reload": False},
      metadata={"output_stem": "phai_output", "data_donation": {
        "opt_in": bool(pp.donate_data), "anonymous": True, "license": "CC0-1.0",
        "agreement_version": "1"}})
    if pp.donate_data:
      print("PhAI: data donation on, the anonymised data are shared under CC0-1.0")
    print("PhAI: sending %d reflections to model %s, %d cycles"
          % (i_obs.size(), model["model_id"], max(1, int(pp.cycles))))
    res = phai_exchange.submit_task(task, config=cfg)
    if not res.is_success:
      print("PhAI failed: %s" % res.error_message)
      return None
    hk, data, ph = res.align_phases_to(i_obs.indices(), i_obs.data(),
                                       allow_positional_fallback=False)
    hk = flex.miller_index([tuple(int(x) for x in h) for h in hk])
    amps = flex.sqrt(flex.double([max(float(x), 0.0) for x in data]))
    ph = flex.double([float(x)*math.pi/180 for x in ph])
    f_calc = f_obs.customized_copy(indices=hk, data=flex.polar(amps, ph),
                                   sigmas=None)
    print("PhAI: %d of %d reflections phased, to %.2f A"
          % (f_calc.size(), f_obs.size(), f_calc.d_min()))
    # cc and R1 of the best symmetrisation: the yardstick nearTiedOrigins
    # holds the other origins against
    p1 = f_calc.expand_to_p1()
    cc, r1 = None, None
    for fc, _, c in charge_flipping.f_calc_symmetrisations(f_obs, p1, 0.0):
      if cc is None or c > cc:
        fo, f = f_obs.common_sets(fc)
        cc, r1 = c, fo.r1_factor(f, scale_factor=fo.scale_factor(f))
    if cc is not None:
      print("PhAI: symmetrisation cc %.4f R1 %.3f" % (cc, r1))
    self.multi_trial_result = group_args(f_calc_in_p1=p1, f_calc=f_calc,
      cc_peak_height=cc, r1=r1, best_seed=None)
    return f_calc

  def startInP1(self, f_obs):
    """ Solve in P1 whatever group is set: the `start_in_p1` option.

    For a group that may be wrong. The data are merged in P1 with Friedel
    pairs only; a file holding one asymmetric unit (CIF-derived hkl) has no
    sphere to merge, so it is expanded with the given group instead. The
    space-group shortlist then comes from the solution map, not the Laue
    class. Off by default: on 10,800 COD structures, where the given group is
    right, it is 17.6 points worse fully clean, mostly in atom typing.
    """
    from cctbx import sgtbx
    p1 = self.reflections.f_obs.customized_copy(
      space_group_info=sgtbx.space_group_info("P 1"))
    p1 = p1.as_non_anomalous_array().merge_equivalents().array()
    if p1.completeness() < 0.6 * f_obs.completeness():
      p1 = f_obs.expand_to_p1()
    olex.m("ChangeSG P1")
    print("Starting in P1: %d reflections" % p1.size())
    return p1

  def nearTiedOrigins(self, f_obs, f_calc, n=4, d_cc=0.01, d_r1=0.02):
    """ Other origins of the P1 answer that score as well as the one chosen.

    With a heavy atom on a pseudo-centre the symmetrisations differ only in the
    light atoms, and cc and R1 cannot tell them apart: cod_7023630 (Np, P-1)
    chose cc 0.9197 R1 0.249 over the true origin at cc 0.9190 R1 0.253, and 4
    of 13 majority-missed structures did the same. Only completing the model
    from each tells them apart, so these are kept for `tidy_solution`.
    """
    from smtbx.ab_initio import charge_flipping
    res = getattr(self, 'multi_trial_result', None)
    p1 = getattr(res, 'f_calc_in_p1', None)
    if p1 is None or f_calc is None or res.r1 is None:
      return []
    same = same_structure
    keep, out = charge_flipping.max_shift_refinements, []
    charge_flipping.max_shift_refinements = n
    try:
      for fc, shift, cc in charge_flipping.f_calc_symmetrisations(f_obs, p1, 0.0):
        fo, f = f_obs.common_sets(fc)
        r1 = fo.r1_factor(f, scale_factor=fo.scale_factor(f))
        if cc < res.cc_peak_height - d_cc or r1 > res.r1 + d_r1:
          continue
        if not same(f_calc, fc) and not any(same(o[0], fc) for o in out):
          out.append((fc, cc, r1))
    finally:
      charge_flipping.max_shift_refinements = keep
    for fc, cc, r1 in out:
      print("Near-tied origin: cc %.4f R1 %.3f (chosen cc %.4f R1 %.3f)"
            % (cc, r1, res.cc_peak_height, res.r1))
    return [o[0] for o in out]

  def tangentAlternates(self, skip=(), keep=3, n_trials=512, n_recycle=8):
    """ Starts that charge flipping never reached, from the tangent formula.

    Sigma-2 tangent refinement of the strong quasi-E from `n_trials` random
    phase sets reached the true solution for 12 of 13 majority-missed
    structures. The distinct solutions it converges to are completed by a few
    rounds of peak recycling over all of f_obs and ranked by that R1; the best
    `keep` that are not the chosen solution or in `skip` are returned.
    """
    import math, random
    from cctbx import dmtbx
    f_obs, chosen = self.solution_f_obs, getattr(self, 'chosen_f_calc', None)
    if f_obs is None or chosen is None:
      return []
    f_obs = f_obs.select(f_obs.data() > 0)
    nat = max(4, int(f_obs.unit_cell().volume()/f_obs.space_group().order_z()/18))
    f_obs.setup_binner(auto_binning=True)
    e = f_obs.quasi_normalize_structure_factors()
    es = e.select(e.data() > 1.2)
    es = es.select(flex.sort_permutation(es.data(), reverse=True)[:max(200, 12*nat)])
    tg = dmtbx.triplet_generator(es, amplitudes=es.data(),
      max_relations_per_reflection=0, sigma_2_only=True)
    # nearest_valid_phase of every reflection in one C++ call (acentric ones come back unchanged)
    sg, idx = es.space_group(), es.indices()
    snap = lambda ph: sg.nearest_valid_phases(idx, ph)
    # same_structure(x, y, 0.8) without its per-pair setup: every start has es's
    # indices, so common_sets is the identity (checked here) and the eight
    # half-shift phase vectors are shared; the same floats, so the same answers
    import itertools
    pr = es.match_indices(es).pairs()
    fast = list(pr.column(0)) == list(pr.column(1)) == list(range(es.size()))
    h = es.indices().as_vec3_double()
    PH = [flex.polar(flex.double(h.size(), 1.0),
                     2*math.pi*h.dot(flex.vec3_double(h.size(), t)))
          for t in itertools.product((0, .5), repeat=3)]
    def same(x, y):
      if not fast:
        return same_structure(x[0], y[0], 0.8)
      n = (x[3]*y[3])**.5
      for cb in y[4]:
        p = x[2]*cb
        for ph in PH:
          if flex.sum(flex.real(p*ph)) > 0.8*n:
            return True
      return False
    if fast:
      PHn = numpy.array([p.as_numpy_array() for p in PH]).T
      D, nD = numpy.empty((n_trials, es.size()), complex), numpy.empty(n_trials)
    rnd, C = random.Random(1), []
    for k in range(n_trials):
      ph = snap(flex.double([rnd.uniform(-math.pi, math.pi) for i in range(es.size())]))
      for c in range(40):
        nx = snap(tg.apply_tangent_formula(amplitudes=es.data(), phases_rad=ph))
        # a bitwise fixed point stays one: the iterations left would return these floats
        if numpy.array_equal(nx.as_numpy_array().view(numpy.uint64), ph.as_numpy_array().view(numpy.uint64)):
          break
        ph = nx
      fc = es.phase_transfer(ph, deg=False)
      d = fc.data()
      e = [fc, 1, d, flex.sum(flex.abs(d)**2), (flex.conj(d), flex.conj(flex.conj(d)))]
      if not fast:
        for c in C:
          if same(c, e):
            c[1] += 1
            break
        else:
          C.append(e)
        continue
      # all clusters against e in one GEMM, the 16 sums of same() per row; a row within 1e-9 of the cut goes
      # through same() itself, so the first match is the one the loop over C finds
      K, dn, hit = len(C), d.as_numpy_array(), None
      if K:
        S = D[:K].dot(numpy.concatenate((dn.conj()[:, None]*PHn, dn[:, None]*PHn), axis=1)).real
        n = numpy.sqrt(nD[:K]*e[3])
        dif, tol = S - 0.8*n[:, None], 1e-9*n[:, None]
        yes = (dif > tol).any(1)
        for i in numpy.flatnonzero(yes | (abs(dif) <= tol).any(1)):
          if yes[i] or same(C[i], e):
            hit = i
            break
      if hit is None:
        D[K], nD[K] = dn, e[3]
        C.append(e)
      else:
        C[hit][1] += 1
    C.sort(key=lambda c: -c[1])
    def recycle(fc, cycles=4):
      # point atoms on the top peaks weighted by height, f_obs with the model
      # phases, again; R1 of the last model
      for c in range(cycles):
        m = fc.fft_map(resolution_factor=1/3., symmetry_flags=maptbx.use_space_group_symmetry)
        m.apply_sigma_scaling()
        pk = m.peak_search(maptbx.peak_search_parameters(peak_search_level=1,
          interpolate=True, min_distance_sym_equiv=0.7), verify_symmetry=False).all(max_clusters=nat)
        hs = pk.heights()
        top, med = max(hs), flex.median(hs)
        sc = flex.xray_scatterer([xray.scatterer('C%d' % i, site=s, u=0.03,
          occupancy=max(0.05, h/top)*(top/med if c else 1))
          for i, (s, h) in enumerate(zip(pk.sites(), hs))])
        f = xray.structure(crystal_symmetry=f_obs.crystal_symmetry(),
          scatterers=sc).structure_factors(d_min=f_obs.d_min()).f_calc()
        fo, ff = f_obs.common_sets(f)
        r1 = fo.r1_factor(abs(ff), scale_factor=fo.scale_factor(ff))
        fc = fo.phase_transfer(ff)
      return r1, fc
    out = []
    for c in C[:n_recycle]:
      fc, n = c[0], c[1]
      r1, fc = recycle(fc)
      if not any(same_structure(o, fc) for o in [chosen] + list(skip)) \
         and not any(same_structure(o[1], fc) for o in out):
        out.append((r1, fc, n))
    out.sort(key=lambda o: o[0])
    print("Tangent formula: %d distinct of %d starts" % (len(C), n_trials))
    for r1, fc, n in out[:keep]:
      print("Tangent start: %d trials, recycled R1 %.3f" % (n, r1))
    return [o[1] for o in out[:keep]]

  def placeSolution(self, f_calc):
    if f_calc is not None:
      fft_map = f_calc.fft_map(
        symmetry_flags=maptbx.use_space_group_symmetry)
      fft_map.apply_volume_scaling()
      sites, heights = self.solutionPeaks(fft_map)
      # Propose an element for each peak, if asked. Falls back to the old
      # unnamed-peak behaviour on any failure -- a solution the user can refine
      # by hand beats no solution because the labelling stage broke.
      elements = None
      if getattr(self, 'assign_elements_wanted', False):
        elements = self.assignElementTypes(f_calc, fft_map, sites)

      numbered = {}
      for i, (xyz, height) in enumerate(zip(sites, heights)):
        if not xyz:
          have_solution = False
          break
        else:
          element = None
          if elements is not None and i < len(elements):
            element = elements[i]
            numbered[element] = numbered.get(element, 0) + 1
          name = self.post_single_peak(xyz, height, element=element,
                                       number=numbered.get(element))
          _name_density_evidence(i, name)
      have_solution = True
    else: have_solution = False
    return have_solution

  def startingUiso(self, element, u_carbon=0.06):
    """ A starting displacement parameter appropriate to the element.

    Every peak used to be seeded at 0.06 regardless of what it was. That is
    right for carbon and badly wrong for a heavy atom: mean-square displacement
    goes as 1/(m omega^2), so a heavier atom genuinely vibrates less, and
    palladium belongs near 0.02. Starting it at 0.06 leaves the refinement to
    walk it all the way down -- which is exactly what was seen on the first
    real structure, where `Pd.uiso` was the worst-behaved parameter in the
    model at -35 sigma on cycle 1 and still -18 by cycle 4.

    `u_carbon * sqrt(M_C / M)` reproduces the usual spread closely enough to
    start from: C 0.060, O 0.052, Cl 0.035, Fe 0.028, Pd 0.020, Pt 0.015.

    Capped, because the same formula sends hydrogen to 0.21. Hydrogen is not
    placed from peaks here, but a formula that can return nonsense for an
    element someone might later pass is a trap worth closing now.
    """
    import math
    try:
      from cctbx.eltbx import tiny_pse
      mass = tiny_pse.table(str(element)).weight()
    except Exception:
      return u_carbon
    if not mass or mass <= 0:
      return u_carbon
    return max(0.005, min(0.08, u_carbon*math.sqrt(12.011/mass)))

  def expectedElements(self):
    """ The element symbols the user has declared for this crystal, as a set.

    Only the identities are taken. The **counts are deliberately ignored**: a
    user typing one atom of each element is normal practice -- it is all
    SHELXT needs -- and every attempt to lean on the numbers has measured
    worse than not asking, so this must work when the formula is qualitative.

    Empty set when there is no formula, which the caller treats as "any
    element is possible" rather than as an error.
    """
    try:
      raw = str(olx.xf.GetFormula('list'))
    except Exception:
      return set()
    out = set()
    for part in raw.split(','):
      symbol = part.split(':')[0].strip()
      if symbol:
        out.add(symbol.capitalize())
    # Opt-in (add_n_o): N and O are allowed whenever C is declared, unless B
    # is, where they would crowd out boron. A forgotten N costs 67 points of
    # fully clean, but on by default it lost 0.60 [0.36, 0.84] points over
    # 27,598 COD ids by placing N/O the formula rules out (23 Oct 2026)
    if (getattr(OV.Params().programs.solution.smtbx.cf, 'add_n_o', False)
        and "C" in out and "B" not in out):
      out |= {"N", "O"}
    return out

  def geometryProposals(self, unit_cell, space_group, sites, labels=None,
                        family=None, wait=True):
    """ The classifier's ranked elements per site, from local geometry alone.

    Split out of `assignElementTypes` because the re-typing that happens after
    the tidy-up needs exactly this and nothing else: **SOAP is computed from
    coordinates, so the geometry half needs no map.** That is what makes
    re-typing after cleanup cheap enough to do at all -- the density half can
    be replayed from the integrated densities recorded at solve time, and only
    this has to be recomputed.

    Returns `(proposals, model)` or `None`. Raises nothing the caller has to
    handle beyond a None: a labelling failure must not cost a solution.

    With `labels` (one per site: C for row 2, the heavy atoms as typed, Zn
    for any other element) the row-2 specialist runs instead: it sees the
    heavy atoms and metals and decides B C N O F only.

    Cost, measured on node1 6 August: **0.90 s**, of which the NoSpherA2
    process is 0.88 and everything else -- the 40 MB descriptor round trip, the
    PCA projection, the network -- is 0.02. The cost is *fixed*: one atom and
    120 atoms both take 0.9 s, because it is process startup rather than work.
    Anything that wants this faster has to stop launching a process, not make
    the arithmetic cheaper.
    """
    import os
    import subprocess
    import tempfile
    from smtbx.ab_initio import assemble, geometry_aid

    # shipped by the NoSpherA2 distribution zip (etc/ merges into Olex2's), not SVN
    model_path = os.path.join(OV.BaseDir(), "etc", "geometry_aid_%s.npz"
                              % (family or ("row2" if labels else "model")))
    exe = os.path.join(OV.BaseDir(), "NoSpherA2"
                       + (".exe" if sys.platform.startswith("win") else ""))
    if not (os.path.exists(model_path) and os.path.exists(exe)):
      # the release harness reads the density-only line as a failure; a
      # missing specialist model is the all-carbon pass, not a fallback
      if not labels:
        print("Geometry model or NoSpherA2 not found; using density only")
      return None

    built = assemble.assemble(unit_cell, space_group, sites)
    work = tempfile.mkdtemp(prefix="olex_elements_")
    import shutil
    # wait=False: NoSpherA2 is started and a function is returned that waits
    # for it, so a second launch can run alongside instead of after it
    if not wait:
      try:
        finish = self._geometryTopK(work, exe, model_path, unit_cell, built,
                                    sites, labels, family == "full", wait=False)
      except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise
      t0, res = time.perf_counter(), []
      # idempotent: a second call returns the first answer, so a caller can
      # reap it on an error path without knowing whether it was consumed
      def done():
        if not res:
          try:
            t1 = time.perf_counter()
            res.append(finish())
            _c33_stat("nsa2", t0, wait=round(time.perf_counter() - t1, 4),
                      family=family or ("row2" if labels else "model"))
          finally:
            shutil.rmtree(work, ignore_errors=True)
        return res[0]
      return done
    t0 = time.perf_counter()
    try:
      return self._geometryTopK(work, exe, model_path, unit_cell, built, sites,
                                labels, family == "full")
    finally:
      shutil.rmtree(work, ignore_errors=True)
      _c33_stat("nsa2", t0, wait=round(time.perf_counter() - t0, 4),
                family=family or ("row2" if labels else "model"))

  def _geometryTopK(self, work, exe, model_path, unit_cell, built, sites,
                    labels=None, metals=False, wait=True):
    import subprocess
    from smtbx.ab_initio import assemble
    xyz_path = os.path.join(work, "peaks.xyz")
    n = built.sites.size()
    labels = (list(labels) + ["C"]*n)[:n] if labels else ["C"]*n
    xyz_text = assemble.as_xyz(unit_cell, built.sites, labels, title="peaks")
    with open(xyz_path, "w") as f:
      f.write(xyz_text)
    if _C33_STATS:
      import hashlib
      _c33_stat("nsa2_key", time.perf_counter(), n=n, metals=bool(metals),
                key=hashlib.md5((model_path + xyz_text).encode()).hexdigest())
    # **No console window, and capture what it says.** This runs from the GUI,
    # and `check_call` pops a black console box on Windows for as long as
    # NoSpherA2 takes. Same idiom as `gui/help.convert_md_to_html_pandoc`.
    #
    # Capturing rather than inheriting stdout also keeps NoSpherA2's chatter out
    # of the Olex2 log, and means a failure can say *why* instead of raising a
    # bare CalledProcessError with the reason on a console that has already
    # closed.
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    # the cutoff and the centre weight travel with the model (meta); a label-aware
    # model masks the centre so it cannot copy the label it is asked to judge
    import json, numpy
    meta = json.loads(str(numpy.load(model_path)["meta"]))
    extra = ["-geometry_aid_cutoff", str(meta.get("soap_cutoff", 3.5))]
    if meta.get("center_weight", 1.0) != 1.0:
      extra += ["-geometry_aid_center_weight", str(meta["center_weight"])]
    if metals or any(l != "C" for l in labels):
      extra += ["-geometry_aid_metals"]
    dll = _nsa2_dll()
    if dll is not None:
      list_path = os.path.join(work, "list.txt")
      with open(list_path, "w") as f:
        f.write(xyz_path + "\n")
      # narrow argv is read in the ANSI code page by std::filesystem::path
      enc = "mbcs" if os.name == "nt" else "utf-8"
      argv = [x.encode(enc) for x in
              ["NoSpherA2", "-out", os.path.join(work, "NoSpherA2.log"),
               "-calc_featomic_descriptors", list_path] + extra]
    def launch(use_dll=dll is not None):
      if use_dll:
        import ctypes
        with dll.olex_lock:   # ctypes drops the GIL for the call
          return dll.nosphera2_run(len(argv), (ctypes.c_char_p*len(argv))(*argv))
      return subprocess.Popen(
        [exe, "-wfn", xyz_path, "-calc_featomic_descriptor"] + extra,
        cwd=work, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        creationflags=flags,
        # ponytail: featomic spawns one rayon thread per core per call; on 48 cores
        # that is 0.35 s of a 0.64 s call, identical numbers with four
        env=dict(os.environ, RAYON_NUM_THREADS=os.environ.get("RAYON_NUM_THREADS", "4")))
    box = {}
    if wait:
      box["proc"] = launch()
    else:
      # c33: Popen alone is ~0.3 s here (CreateProcess on a 75 MB exe, outside
      # the GIL), so a launch whose answer is not needed yet is started from a
      # thread; a launch error is raised by finish(), where the caller waits
      import threading
      def start():
        try:
          box["proc"] = launch()
        except BaseException as e:
          box["err"] = e
      th = threading.Thread(target=start, daemon=True)
      th.start()
    def finish():
      if not wait:
        th.join()
        if "err" in box:
          raise box["err"]
      proc = box["proc"]
      import numpy
      if dll is not None and proc != 0:
        # a failed DLL call is retried once with the exe, whose own error
        # (if it fails too) is the one raised
        try:
          with open(os.path.join(work, "NoSpherA2.log"), errors="replace") as f:
            tail = [x for x in f.read().splitlines() if x.strip()]
        except OSError:
          tail = []
        print("NoSpherA2 DLL returned %d (%s); launching NoSpherA2.exe"
              % (proc, " | ".join(tail[-2:]) or "no output"))
        proc = launch(use_dll=False)
      if not isinstance(proc, subprocess.Popen):
        out = xyz_path + ".npy"
        if os.environ.get("FLINT_NSA2_PARITY"):
          # smoke only: the exe on the same xyz, bytes compared
          t = time.perf_counter()
          subprocess.run([exe, "-wfn", xyz_path, "-calc_featomic_descriptor"]
                         + extra, cwd=work, capture_output=True,
                         creationflags=flags)
          try:
            same = (open(out, "rb").read() == open(os.path.join(
              work, "descriptor.npy"), "rb").read())
          except OSError:
            same = False
          _c33_stat("nsa2_parity", t, same=same)
          print("NSA2 parity %s" % ("same" if same else "MISMATCH"))
        values = numpy.load(out)
      else:
        stdout, stderr = proc.communicate()
        if proc.returncode != 0:
          tail = [x for x in ((stderr or "") + "\n"
                              + (stdout or "")).splitlines() if x.strip()]
          raise RuntimeError("NoSpherA2 exited %d: %s"
                             % (proc.returncode, " | ".join(tail[-4:])
                                or "no output"))
        values = numpy.load(os.path.join(work, "descriptor.npy"))
      model = _geometry_model(model_path)
      n = min(sites.size(), values.shape[0])
      return model.top_k(values[:n], k=len(model.classes)), model
    return finish() if wait else finish

  def assignElementTypes(self, f_calc, fft_map, sites):
    """ An element per peak: integrated density, then local geometry.

    Charge flipping returns unlabelled maxima and Olex2 has always called them
    all carbon, which is the difference between "a structure appeared" and "a
    structure I can refine". Two independent signals are combined:

      density   how many electrons sit at the peak. Good at heavy-versus-light,
                poor exactly where chemistry matters -- C, N and O differ by one
                electron and overlap at ordinary resolution.
      geometry  a SOAP description of the atom's surroundings, put through the
                geometry-aid classifier. A carbonyl oxygen and a ring carbon
                have nearly the same density and completely different
                neighbourhoods.

    Measured over **1,162,153 atoms of 44,568 structures**: density alone
    0.635, geometry alone 0.692, the two combined 0.717, with the right element
    among the classifier's top three 0.924. Nothing moved by more than 0.006
    from the earlier 11,692-atom figures across a hundredfold more atoms, which
    says more than the third decimal does. Weak per element and worth knowing
    before trusting a label: B 0.09, I 0.11, P 0.16, Si 0.23 -- C, N and O
    carry the average.

    **Two preconditions, both learned the hard way.** The molecule is assembled
    first (`assemble.py`), because an atom whose bonded neighbours sit in a
    different symmetry image has an almost empty environment inside the 3.5 A
    cutoff and its descriptor is meaningless rather than merely noisy. And the
    .xyz handed to the descriptor is **all carbon**, because the shipped model
    was trained that way; feeding it the density assignment scored oxygen at
    0.05 against 0.44.

    Returns a list of element symbols aligned with `sites`, or None -- in which
    case the caller keeps the old unnamed peaks. Never raises: a labelling
    failure must not cost the user their solution.
    """
    import os
    import subprocess
    import tempfile

    try:
      from smtbx.ab_initio import assemble, element_assignment, geometry_aid
    except ImportError as e:
      print("Element assignment unavailable: %s" % e)
      return None

    # **Restrict the candidates to what the user says is in the crystal.**
    # Without this the table is the whole of COMMON_ELEMENTS and the density
    # call is free to answer Ru or Si in a Pd/Fe/Cl/P/S/C structure -- which is
    # exactly what it did on the first real run, and a wrong Z wrecks the
    # residual map far more visibly than a wrong position would. Knowing that
    # only C, N, O and S are possible removes most of the ambiguity for free,
    # and the composition is something the user has already typed.
    allowed = self.expectedElements()
    if allowed:
      print("Element assignment restricted to: %s" % ", ".join(sorted(allowed)))
    else:
      print("No composition given, so any element may be proposed")
    # A charge-flipping peak is never a hydrogen. Typed H it escapes the ADP
    # prune (which skips H) and rides along to the end as an atom called "H".
    allowed -= set(("H", "D"))

    # c33: the geometry half reads only the sites, so NoSpherA2 is started
    # before the density half and runs alongside it; same inputs, same answer,
    # and a launch error is raised where the blocking call used to raise it
    geo, geo_err = None, None
    try:
      geo = self.geometryProposals(f_calc.unit_cell(), f_calc.space_group(),
                                   sites, wait=False)
    except Exception as e:
      geo_err = e
    try:
      densities = element_assignment.integrated_densities(fft_map, sites)
      assigned = element_assignment.assign(f_calc.unit_cell(), sites,
                                           densities,
                                           elements=sorted(allowed) or None,
                                           space_group=f_calc.space_group(),
                                           formula_zs=self.expectedZs() or None)
      print("Density scale from %s" % assigned.scale_from)
      calls = assigned.assignments
      by_density = [a.element for a in calls]

      # **Keep the integrated densities, not the conclusions.** The tidy-up is
      # about to delete peaks, and `element_assignment.assign` fits its carbon
      # scale over whichever sites it is given -- so once the spurious peaks are
      # gone the same densities give a *better* scale and different calls. The
      # densities themselves do not change, which is what lets the whole density
      # half be replayed after cleanup without ever touching a map again.
      _remember_density_evidence(densities, sites, allowed)

      if geo_err is not None:
        raise geo_err
      got = geo() if geo is not None else None
      if got is None:
        return by_density
      proposals, model = got
      n = min(len(calls), len(proposals))
      merged = geometry_aid.combine(calls[:n], proposals[:n])
      out = [m.element for m in merged]
      # The classifier ranks over *its own* trained classes, which have nothing
      # to do with this crystal's composition, so the merge can reintroduce an
      # element the user never declared even when the density call was
      # restricted. Anything outside the declared set falls back to the density
      # answer, which is already constrained.
      if allowed:
        overruled = 0
        for i, sym in enumerate(out):
          if sym not in allowed:
            out[i] = by_density[i]
            overruled += 1
        if overruled:
          print("  %d geometry proposal(s) outside the given composition, "
                "reverted to the density call" % overruled)
      # Peaks beyond what assembly covered keep their density call.
      out.extend(by_density[n:])

      changed = sum(1 for a, b in zip(by_density, out) if a != b)
      print("Element assignment: %d peaks, %d where geometry changed the "
            "density call" % (len(out), changed))
      return out
    except Exception as e:
      # **Fall back to the density call, not to nothing.** `by_density` was
      # computed above and is a complete answer on its own -- measured 0.635
      # correct over 1,162,153 atoms, against 0.717 for density plus geometry.
      # Losing it because the geometry half failed throws away two thirds of
      # the value and leaves the user retyping every label by hand, which is
      # exactly the state this feature exists to fix.
      #
      # The geometry half fails for mundane reasons: the shipped NoSpherA2.exe
      # hard-codes older SOAP hyperparameters and emits 16,500 features where
      # every trained model expects 42,042, so it refuses -- correctly, since a
      # descriptor of the wrong length would give confident nonsense.
      _reap(geo)
      names = locals().get("by_density")
      if names:
        print("Geometry step unavailable (%s: %s); using the density call only"
              % (type(e).__name__, e))
        return names
      print("Element assignment failed (%s: %s); leaving peaks unnamed"
            % (type(e).__name__, e))
      return None

  def refinedElectronCounts(self, xs):
    """ An electron count per atom of the refined model.

    Fo and Fc maps on one grid, both phased by the model and integrated in the
    same sphere about each site: the ratio times the modelled Z is what the
    data say sits there, the thermal smearing and series termination
    cancelling per site. Divided by its median over the better-behaved half
    of the atoms so the scale, the missing hydrogens and the noise peaks do
    not move every atom together. None where the model has no
    element (a Q peak).
    """
    from cctbx import maptbx, miller
    from cctbx.array_family import flex
    from cctbx.eltbx import tiny_pse
    from smtbx.ab_initio import element_assignment
    t0 = time.perf_counter()
    if _C33_STATS:
      import hashlib
      _c33_stat("rec_key", t0, key=hashlib.md5(repr((
        list(xs.scattering_types()), list(xs.sites_frac()),
        list(xs.extract_u_iso_or_u_equiv()), list(xs.scatterers().extract_occupancies()),
        id(self.reflections.f_sq_obs_merged))).encode()).hexdigest())
    f_sq = self.reflections.f_sq_obs_merged
    # c33: the two integrations are a pure function of the data and of what
    # the structure factors read from xs; a lever that re-asks for an
    # unchanged model (6 % of calls) gets the stored pair. The data object is
    # held in the entry, so its id cannot be reused while the entry lives.
    reg = xs.scattering_type_registry()
    key = repr((id(f_sq), xs.unit_cell().parameters(),
                xs.space_group().type().hall_symbol(),
                [(s.scattering_type, s.site, s.u_iso, s.u_star,
                  s.flags.use_u_iso(), s.flags.use_u_aniso(), s.occupancy,
                  s.fp, s.fdp) for s in xs.scatterers()],
                sorted((t, None if g is None else
                        (tuple(g.array_of_a()), tuple(g.array_of_b()),
                         g.c(), g.use_c()))
                       for t, g in reg.as_type_gaussian_dict().items())))
    hit = _C33_REC.get(key)
    if hit is not None and hit[0] is f_sq:
      eo, ec = hit[1]
    else:
      f_obs = f_sq.average_bijvoet_mates().f_sq_as_f()
      f_calc = f_obs.structure_factors_from_scatterers(xray_structure=xs).f_calc()
      fc = flex.abs(f_calc.data())
      k = flex.sum(f_obs.data()*fc)/flex.sum(fc*fc)
      gridding = maptbx.crystal_gridding(
        unit_cell=xs.unit_cell(), space_group_info=xs.space_group_info(),
        d_min=f_obs.d_min(), resolution_factor=1/3.,
        symmetry_flags=maptbx.use_space_group_symmetry)
      radii = element_assignment.site_radii(xs)
      def integrate(data):
        m = miller.fft_map(gridding, miller.array(miller_set=f_calc, data=data))
        m.apply_volume_scaling()
        return element_assignment.integrated_densities(m, xs.sites_frac(), radii)
      eo = integrate(flex.polar(f_obs.data()/k, flex.arg(f_calc.data())))
      ec = integrate(f_calc.data())
      if len(_C33_REC) >= 16:
        _C33_REC.clear()
      _C33_REC[key] = (f_sq, (eo, ec))
    ratio = [o/c if c > 0 else None for o, c in zip(eo, ec)]
    # ponytail: the median over the low-U half only; noise peaks (high U, no
    # density) sit low and would drag the median under the real atoms
    hvy = [s.scattering_type.strip().capitalize() not in ("H", "D")
           for s in xs.scatterers()]
    ratio = [r if h else None for r, h in zip(ratio, hvy)]
    u = [ui for ui, h in zip(xs.extract_u_iso_or_u_equiv(), hvy) if h]
    u_mid = sorted(u)[len(u)//2] if u else 0.0
    good = sorted(r for r, ui in zip(ratio, xs.extract_u_iso_or_u_equiv())
                  if r is not None and ui <= u_mid)
    norm = good[len(good)//2] if good else 1.0
    # ponytail: a model typed a Z too light everywhere is self-consistent
    # under the median (11 O read as C, 2211782); the formula counts, where
    # the user gave real ones, pin the middle half of the Z distribution
    have, want = [], self.expectedZs()
    for s, h in zip(xs.scatterers(), hvy):
      if not h:
        continue
      try:
        have.append(tiny_pse.table(s.scattering_type.strip().capitalize()).atomic_number())
      except (RuntimeError, ValueError):
        pass
    def mid(v):
      v = sorted(v)
      v = v[len(v)//4:len(v) - len(v)//4] or v
      return sum(v)/float(len(v)) if v else 0.0
    # ponytail: rank-based, so it only holds when the model and the formula
    # count about the same atoms (2223999: 9 modelled against 21 declared
    # read Mo and K as O); the window is the knob
    n_asu = len(want)/float(xs.space_group().order_z())
    # ponytail: charge flipping finds the heavy atoms first, so a model short
    # of the formula lacks its lightest atoms (2207152: 5 Se/Ge peaks of a
    # Se10 Ge4 Mn N2 C6 formula, read against its whole mid-Z, came out Mn);
    # counted per cell by weight, two of those five sit on special positions
    n_cell = int(round(sum(s.weight() for s, h in zip(xs.scatterers(), hvy)
                           if h) * xs.space_group().order_z()))
    want = sorted(want)[max(0, len(want) - n_cell):]
    # per cell on both sides: the quartile trim of 3 atoms against 12 read
    # C2 H4 O as 6.7 vs 6.3 and typed the O as C (epoxide, 21 Sep 2026)
    hc = have*xs.space_group().order_z()
    if want and 0.75 <= n_asu/float(len(have) or 1) <= 1.33 and mid(hc) > 0:
      print("Formula anchor: model mid-Z %.1f, formula %.1f, scale x%.2f"
            % (mid(hc), mid(want), mid(hc)/mid(want)))
      norm *= mid(hc)/mid(want)
    out = []
    for s, r in zip(xs.scatterers(), ratio):
      try:
        z = tiny_pse.table(s.scattering_type.strip().capitalize()).atomic_number()
      except (RuntimeError, ValueError):
        z = 0
      out.append(z*r/norm if r is not None and z > 0 else None)
    _c33_stat("rec", t0)
    return out

  def solutionPeaks(self, fft_map):
    """ Sites and heights of a solution map's peaks, up to 1.3 times the
    atoms expected per asymmetric unit: the cell's at 18.6 A^3 each, or the
    declared formula's where that is more (Li2 Mn O12 P4 in 883 A^3: 8 peaks
    by volume for 13 sites, and rank-typed the 8 came out P, O, Li). Counted
    by site weight, so an atom on a mirror plane takes half a place. """
    from cctbx import maptbx, sgtbx
    from cctbx.array_family import flex
    cell, sg = fft_map.unit_cell(), fft_map.space_group()
    want = 1.3*max(cell.volume()/18.6/sg.order_z(),
                   len(self.expectedZs())/float(sg.order_z()))
    peaks = fft_map.peak_search(
      parameters=maptbx.peak_search_parameters(
        min_distance_sym_equiv=1.0, max_clusters=int(2*want) + 1),
      verify_symmetry=False).all()
    sites, heights, total = flex.vec3_double(), [], 0.0
    for site, h in zip(peaks.sites(), peaks.heights()):
      total += 1.0/sgtbx.site_symmetry(
        cell, sg, site, 0.5, False).n_matrices()
      if total > want:
        break
      sites.append(site)
      heights.append(h)
    return sites, heights

  def expectedZs(self):
    """ One Z per non-H atom of the declared formula, per cell (the per-Z
    counts are fractional for atoms on special positions and drop them when
    rounded); empty when the counts look qualitative (one of each), which
    SHELXT users type. """
    from cctbx.eltbx import tiny_pse
    out, ns = [], []
    try:
      z_cell = float(olx.xf.au.GetZ())
      for part in str(olx.xf.GetFormula('list')).split(','):
        e, n = part.split(':')
        e = e.strip().capitalize()
        if e not in ("H", "D"):
          ns.append(int(round(float(n))))
          out += [tiny_pse.table(e).atomic_number()]*int(round(float(n)*z_cell))
    except Exception:
      return []
    return out if len(ns) > 1 and max(ns) > 1 or len(ns) == 1 else []

  def completeModel(self):
    """ Add what the difference map of the refined model says is missing.

    smtbx.ab_initio.model_completion: rounds of Fo-Fc on the refined model,
    peaks over its sigma cut at bond distance to the model become carbon
    atoms, then a refine and a prune of what it added. Returns the number
    of atoms posted; never raises.
    """
    import re
    try:
      from smtbx.ab_initio import model_completion
      xs = self.xray_structure()
      f_obs = self.reflections.f_sq_obs_merged.average_bijvoet_mates().f_sq_as_f()
      scat = [s for s in xs.scatterers()
              if s.scattering_type.strip().capitalize() not in ("Q", "H", "D")]
      sites = [s.site for s in scat]
      calls = [s.scattering_type.strip().capitalize() for s in scat]
      new_sites, new_calls, n = model_completion.complete(f_obs, xs, sites, calls)
      if n <= 0:
        print("Difference map completion: nothing to add")
        return 0
      used = [int(m.group(1)) for m in
              (re.match(r"C(\d+)$", str(s.label)) for s in xs.scatterers()) if m]
      next_no = max(used or [0]) + 1
      posted = []
      for k, site in enumerate(list(new_sites)[len(sites):]):
        name = self.post_single_peak(site, 0, element="C", number=next_no + k)
        if name:
          posted.append(name)
      print("Difference map completion added %d atom(s): %s"
            % (len(posted), " ".join(posted)))
      return len(posted)
    except Exception as e:
      import traceback
      print("Difference map completion did not run (%s: %s)"
            % (type(e).__name__, e))
      if OV.IsDebugging():
        traceback.print_exc()
      return 0

  def printDoubt(self):
    """ The atoms whose type the last re-typing did not settle: every other
    allowed element that kept over a tenth of the arbitration weight. """
    rows = getattr(type(self), "doubt", None)
    if not rows:
      return
    print("Types with a runner-up over 10 %:")
    for name, alt in rows:
      print("  %s: %s" % (name, " | ".join("%s (%.0f %%)" % (e, 100*p)
                                            for e, p in alt)))

  def checkMissedSymmetry(self, suggestions=None, cutoff=0.10):
    """ ADDSYM in spirit: the refined model, expanded to P1, is searched for
    symmetry beyond the group it was solved in. A supergroup found is printed
    and appended to the shortlist, which decides nothing -- a few percent of
    correct COD models show one (pseudo-symmetry), so it is a hint the user
    checks by re-solving in it. Never raises. """
    try:
      from cctbx import symmetry_search
      from libtbx import group_args
      xs = self.xray_structure()
      xs = xs.select(~(xs.scattering_types() == "H"))
      if xs.scatterers().size() < 3:
        return None
      fc = xs.expand_to_p1().structure_factors(d_min=1.0).f_calc()
      # a P1 refinement blurs a pseudo-centring's Patterson peak to ~0.5 of
      # the origin, so retry below the 0.75 cutoff when nothing is found
      for cc in (0.75, 0.4):
        ss = symmetry_search.structure_factor_symmetry(
          fc, phi_sym_acceptance_cutoff=cutoff,
          cross_correlation_cutoff_for_centring=cc)
        found = ss.space_group_info
        if found.group().order_z() > xs.space_group().order_z():
          break
      else:
        return None
      print("Possible missed symmetry: the refined model has %s, solved in %s;"
            " re-solve in it to check" % (found, xs.space_group_info()))
      entries = list(getattr(suggestions, "suggestions", None) or [])
      if suggestions is not None and found.type().number() not in [
          e.space_group_info.type().number() for e in entries]:
        entries.append(group_args(
          space_group_info=found, absence_ratio=None, n_predicted_absent=0,
          centric_agrees=None, judged_by=None, alpha=None,
          reason="the refined model carries this symmetry"))
        suggestions.suggestions = entries
      return found
    except Exception as e:
      print("Missed-symmetry check did not run (%s: %s)"
            % (type(e).__name__, e))
      return None

  def reassignAfterCleanup(self):
    """ Re-type the refined model from what the data say sits at each site.

    Density evidence is taken fresh from the refined model rather than from
    the solution's peaks: an atom typed too light shows the surplus in the Fo
    map, one typed too heavy a deficit, and a correctly typed atom reads its
    own Z. An atom that reads its own Z is left alone, whatever the geometry
    classifier thinks; the others are arbitrated between a Gaussian in Z
    about the estimate and the classifier's posterior (floored so that a
    class the classifier never saw still gets the density's vote), over
    the declared composition. Returns {label: (old, new)} for the labels changed; never
    raises.
    """
    import math
    from cctbx.array_family import flex
    from cctbx.eltbx import tiny_pse
    from smtbx.ab_initio import geometry_aid

    allowed = set(_SOLUTION_EVIDENCE.get("allowed") or self.expectedElements())
    # a hydrogen is never what a peak with too little density is
    allowed -= set(("H", "D"))
    spec = None
    try:
      # ponytail: the missing hydrogens sit inside the 0.7 A read of their
      # parent (a CH3 carbon reads 0.5 over, an O 0.4 under once the median
      # is a CH); riding H on the current types take that out of the ratio
      olex.m("HAdd $C $N")
      import olexex
      self.olx_atoms, self._xray_structure = olexex.OlexRefinementModel(), None
      xs = self.xray_structure()
      if xs.scatterers().size() == 0:
        return {}
      # c33: the all-carbon descriptor below needs only the heavy sites, which
      # are fixed from here on; NoSpherA2 is started now and runs alongside the
      # density reads. Used only when every heavy site survives into `sites`
      # (the same input, so the same answer), else reaped and relaunched
      try:
        xs0 = xs.select(~(xs.scattering_types() == "H"))
        spec = self.geometryProposals(xs0.unit_cell(), xs0.space_group(),
                                      xs0.sites_frac(), wait=False)
      except Exception:
        spec = None
      z_of = [(e, tiny_pse.table(e).atomic_number()) for e in sorted(allowed)]
      # ponytail: a mistyped atom mis-reads its correction (1.6x over a Z away,
      # under once its U has collapsed), so it is re-typed to the nearest Z and
      # read again until it settles; the last two reads averaged, which puts a
      # site hopping between two neighbours in between (four sites measured)
      work, reads = xs.deep_copy_scatterers(), []
      for it in range(4):
        reads.append(self.refinedElectronCounts(work))
        moved = False
        for s, z in zip(work.scatterers(), reads[-1]):
          e = min(z_of, key=lambda ez: abs(ez[1] - z))[0] if z else None
          if e and e != s.scattering_type.strip().capitalize():
            s.scattering_type, moved = e, True
        if not moved:
          break
        work.discard_scattering_type_registry()
      olex.m("kill $H")
      hvy = ~(xs.scattering_types() == "H")
      xs = xs.select(hvy)
      reads = [[r for r, h in zip(rd, hvy) if h] for rd in reads]
      names, sites, z_est, us = [], flex.vec3_double(), [], []
      u_all = xs.extract_u_iso_or_u_equiv()
      u_med = sorted(u_all)[len(u_all)//2] if len(u_all) else 0.0
      for s, z, w, u in zip(xs.scatterers(), reads[-1],
                            reads[-2 if len(reads) > 1 else -1], u_all):
        z = (z + w)/2 if z and w else z
        if z is None:
          continue
        names.append(str(s.label))
        sites.append(s.site)
        z_est.append(z)
        us.append(u)
      if not names:
        _reap(spec)
        return {}
      # ponytail: second pass for the row-2 atoms with the heavy atoms and
      # metals labelled as the density read them (nearest Z after the read
      # loop): a donor N next to a Cu and an O next to a Mo look alike with
      # everything blanked to carbon; every other element becomes the Zn
      # stand-in, and heavy centres keep the all-carbon proposals. Its inputs
      # are known before the all-carbon pass, so it is started first and the
      # two NoSpherA2 processes run side by side
      dens = dict((str(s.label), s.scattering_type.strip().capitalize())
                  for s in work.scatterers())
      labels = [geometry_aid.specialist_label(dens.get(n, "C")) for n in names]
      row2 = None
      if any(l != "C" for l in labels):
        row2 = self.geometryProposals(xs.unit_cell(), xs.space_group(), sites,
                                      labels, wait=False)
      if spec is not None and len(names) == xs.scatterers().size():
        got = spec()
      else:
        _reap(spec)
        got = self.geometryProposals(xs.unit_cell(), xs.space_group(), sites)
      proposals = got[0] if got else []
      if row2 is not None:
        got = row2()
        if got:
          for j, l in enumerate(labels):
            if l == "C" and j < len(got[0]) and j < len(proposals):
              proposals[j] = got[0][j]
      # ponytail: the heavy neighbours carry the chemistry the read cannot
      # see (a lone atom on Cl is O, a donor on Na is not S), as a likelihood
      # measured on COD; a floor keeps it from vetoing a clear density read
      try:
        nbs = geometry_aid.heavy_neighbours(xs)
      except Exception:
        nbs = {}
      current = dict((str(s.label), s.scattering_type.strip().capitalize())
                     for s in xs.scatterers())
      dump = os.environ.get("OLEX2_TYPING_DUMP")
      # ponytail: the bonded neighbours' U is the reference the read cannot
      # give: a true N typed C refines collapsed against its neighbours (67 of
      # 81 C>N under e^-0.1), a true C typed O inflated (25 of 43 over e^0.3);
      # the median U cannot tell (a terminal O is above the median anyway).
      # Same walk as geometry_aid.heavy_neighbours, labels instead of elements
      def neighbour_labels(xs, slack=0.45):
        from cctbx.eltbx import covalent_radii
        def radius(e):
          try:
            return covalent_radii.table(e).radius()
          except Exception:
            return 1.5
        sc = list(xs.scatterers())
        el = [s.scattering_type.strip().capitalize() for s in sc]
        pat = xs.pair_asu_table(distance_cutoff=3.2)
        table, maps = pat.table(), pat.asu_mappings().mappings()
        out = {}
        for i, s in enumerate(sc):
          if el[i] in ("H", "D", "Q"):
            continue
          ci, found = maps[i][0].mapped_site(), []
          for j, groups in table[i].items():
            if el[j] in ("H", "D", "Q"):
              continue
            for group in groups:
              for j_sym in group:
                cj = maps[j][j_sym].mapped_site()
                d = sum((a - b)**2 for a, b in zip(ci, cj))**0.5
                if 0.5 < d < radius(el[i]) + radius(el[j]) + slack:
                  found.append(str(sc[j].label))
          out[str(s.label)] = found
        return out
      try:
        nbl = neighbour_labels(xs)
      except Exception:
        nbl = {}
      u_of = dict(zip(names, us))
      # mean ln(u/u_nb) of a right atom by heavy CN (cs03S tune half, 9700 atoms)
      u_cn = {0: 0.0, 1: 0.35, 2: 0.07, 3: -0.10, 4: -0.15, 5: -0.18, 6: -0.23}
      scores, locked = {}, {}
      def decide(proposals):
        changed, doubt, rows, fin = {}, [], [], []
        for j, (name, z, u) in enumerate(zip(names, z_est, us)):
          now = current[name]
          z_now = tiny_pse.table(now).atomic_number()
          heavier = [ez for ez in z_of if ez[1] > z_now]
          top = dict(proposals[j]) if j < len(proposals) else {}
          # ponytail: knobs from tune_typing.py replayed over the per-atom dumps
          # of the csdw runs (holdout 581 -> 517, 2000 ids 1190 -> 1057 mistyped):
          # a wider Z window, the geometry posterior to the power 1.5, N pushed
          # up and C/O down against the C>N / O>N / N>O confusions
          sigma = max(0.7, 0.04*z)
          prior = dict((e, geometry_aid.neighbour_prior(e, nbs.get(name, [])))
                       for e, ez in z_of)
          cls = {"C": 0.7, "N": 2.0, "O": 0.7, "F": 2.0, "S": 0.85}
          score = dict((e, math.exp(-0.5*((z - ez)/sigma)**2)
                        * max(top.get(e, 0.0), 0.01)**1.5 * prior[e] * cls.get(e, 1.0))
                       for e, ez in z_of)
          # ponytail: U against the geometric mean of the bonded neighbours' U
          # (the median U when the atom has none), offset by CN, shifted by
          # 2 ln(Z_e/Z_now) since a wrong type moves ln U by about twice the
          # log Z step (slope 2.1 measured on the mistypes); replay on 1631
          # cs03S structures (held-out half): 462 -> 422 alone, 389 with the counts
          ref = [u_of[n] for n in nbl.get(name, []) if u_of.get(n, 0.0) > 0]
          if u > 0 and ref:
            lu = math.log(u) - sum(math.log(v) for v in ref)/len(ref) \
                 - u_cn[min(len(ref), 6)]
          elif u > 0 and u_med > 0.001:
            lu = math.log(u/u_med)
          else:
            lu = None
          if lu is not None and u_med > 0.006:
            for e, ez in z_of:
              d = lu + 2.0*math.log(ez/float(z_now))
              score[e] *= math.exp(-0.5*(d/0.2)**2)
          tot = sum(score.values()) or 1.0
          best = max(score, key=score.get)
          # ponytail: a missing heavy atom reads far under its Z (Mo typed O read
          # 18) or its collapsed U absorbs the surplus and it reads its own Z (Ru
          # typed Cl at a fifth of the median U): either steps to the next
          # heavier element, the next round refines it and reads again
          # ponytail: a model whose median U sits under 0.01 is degenerate (the
          # wrong space group doubles every atom) and every U reads collapsed
          forced = None
          if heavier and (z > 1.5*z_now or 0.01 < u_med and u < 0.3*u_med):
            forced = min(heavier, key=lambda ez: ez[1])[0]
            changed[name] = (now, forced)
          # ponytail: a read within 0.3 of the own Z is left alone; a true N
          # typed C reads 6.4-6.9 and so do some carbons, so in that band the
          # Gaussian is flat over a Z and the geometry posterior decides
          elif abs(z - z_now) < 0.3:
            forced = now
          elif best != now:
            changed[name] = (now, best)
          scores[name], locked[name] = score, forced is not None
          final = changed.get(name, (now, now))[1]
          fin.append((top, final))
          rows.append(dict(name=name, now=now, final=final, z=z, u=u,
                           u_med=u_med, nbs=nbs.get(name, []), top=top,
                           site=list(sites[j])))
          alt = [(e, p/tot) for e, p in sorted(score.items(), key=lambda ep: -ep[1])
                 if e != final and p/tot >= 0.1]
          if alt:
            doubt.append((name, alt))
        return changed, doubt, rows, fin
      changed, doubt, rows, fin = decide(proposals)
      # ponytail: the formula the user typed counts the atoms per element; the
      # per-atom decision does not know it, and where a structure has a mistype
      # the deposited typing is closer to the formula counts than ours in 174
      # of 183 cases. Sequential single flips maximising
      #   sum_i log score_i(e_i) - lam * sum_e |count_e - formula_e * n_model/n_formula|
      # inside the anchor's own 0.75-1.33 count gate; atoms the heavier-step
      # rule or the 0.3 band fixed stay fixed. Replay on 1631 cs03S structures
      # (<= 5 mistyped, held-out half): 462 -> 415 alone, 389 with the U term
      def balance(changed, lam=2.0):
        want = self.expectedZs()
        order_z = float(xs.space_group().order_z())
        sym = dict((ez, e) for e, ez in z_of)
        n_asu, n_model = len(want)/order_z, len(names)
        if not want or not n_model or not 0.75 <= n_asu/n_model <= 1.33:
          return 0
        ratio = n_model/n_asu
        x = {}
        for zz in want:
          if zz in sym:
            x[sym[zz]] = x.get(sym[zz], 0.0) + ratio/order_z
        dec = dict((n, changed.get(n, (0, current[n]))[1]) for n in names)
        S = dict((n, dict((e, math.log(max(s, 1e-300))) for e, s in sc.items()))
                 for n, sc in scores.items())
        c = {}
        for e in dec.values():
          c[e] = c.get(e, 0) + 1
        def pen(c):
          return sum(abs(c.get(e, 0) - x.get(e, 0.0)) for e in set(c) | set(x))
        moved = 0
        for step in range(len(names)):
          cur, best = pen(c), (1e-9, None, None)
          for n in names:
            if locked.get(n, True) or n not in S:
              continue
            e0 = dec[n]
            for e in S[n]:
              if e == e0:
                continue
              c[e0] -= 1
              c[e] = c.get(e, 0) + 1
              gain = S[n][e] - S[n][e0] - lam*(pen(c) - cur)
              c[e0] += 1
              c[e] -= 1
              if gain > best[0]:
                best = (gain, n, e)
          if best[1] is None:
            break
          g, n, e = best
          c[dec[n]] -= 1
          c[e] = c.get(e, 0) + 1
          dec[n] = e
          moved += 1
          if e == current[n]:
            changed.pop(n, None)
          else:
            changed[n] = (current[n], e)
          for r in rows:
            if r["name"] == n:
              r["final"], r["count"] = e, True
        return moved
      try:
        nb = balance(changed)
      except Exception as ex:
        nb = 0
        print("Formula-count pass skipped: %s" % ex)
      if nb:
        print("Formula counts moved %d type(s)" % nb)
      # ponytail: the label-aware model (etc/geometry_aid_full.npz, trained
      # with the pipeline's own mistypes) sees the labels just decided, and
      # the decision is repeated on its posterior until nothing moves; three
      # rounds at most, 0.9 s each
      full_path = os.path.join(OV.BaseDir(), "etc", "geometry_aid_full.npz")
      n_iter, cons = 0, None
      # ponytail: as an energy the label-aware model has the wrong minimum
      # (search_replay: truth above the found minimum 95/100), so it is a veto
      # only: one call on the final labels, and where its posterior for the
      # decided type is under 0.1 its argmax wins (replay: holdout +67, alpha-era
      # 2000 ids +728 right atoms); the iterative loop stays behind OLEX2_TYPING_ITER
      veto = float(os.environ.get("OLEX2_TYPING_VETO", 0.1))
      if os.path.exists(full_path) and not os.environ.get("OLEX2_TYPING_ITER"):
        typed = dict((n, changed.get(n, (0, current[n]))[1]) for n in names)
        got = self.geometryProposals(
          xs.unit_cell(), xs.space_group(), sites,
          [geometry_aid.full_label(typed[n]) for n in names], family="full")
        nv = 0
        for j, name in enumerate(names):
          top = dict(got[0][j]) if got and j < len(got[0]) else {}
          ok = [e for e in top if e in allowed]
          if not ok or typed[name] not in top or top[typed[name]] >= veto:
            continue
          best = max(ok, key=top.get)
          # light elements only and never a revert of decide: on hr/hs every
          # blown-up refinement followed a heavy-atom swap by the veto, and its
          # reverts fixed 22 atoms for 239 broken; its light changes 327 for 14
          if best == typed[name] or best == current[name]:
            continue
          if typed[name] not in ("B", "C", "N", "O", "F") or best not in ("B", "C", "N", "O", "F"):
            continue
          nv += 1
          changed[name] = (current[name], best)
          rows[j]["veto"], rows[j]["final"] = top, best
        if nv:
          print("Label-aware veto changed %d type(s)" % nv)
      elif os.path.exists(full_path):
        for n_iter in range(1, 4):
          typed = dict((n, changed.get(n, (0, current[n]))[1]) for n in names)
          got = self.geometryProposals(
            xs.unit_cell(), xs.space_group(), sites,
            [geometry_aid.full_label(typed[n]) for n in names], family="full")
          if not got:
            break
          prev, (changed, doubt, rows, fin) = changed, decide(got[0])
          for k, r in enumerate(rows):
            r["iter"] = n_iter
            r["top_c"] = dict(proposals[k]) if k < len(proposals) else {}
          if changed == prev:
            break
        if fin:
          cons = sum(math.log(max(t.get(f, 0.0), 1e-3)) for t, f in fin)/len(fin)
          print("Typing consistency %.2f after %d label-aware round(s)"
                % (cons, n_iter))
      type(self).doubt = doubt
      def write_dump(new_labels):
        for r in rows:
          r["label"] = new_labels.get(r["name"], r["name"])
        # the last round is what the graph re-typer reads (gnnRetype)
        _SOLUTION_EVIDENCE["typing"] = dict(allowed=sorted(allowed), atoms=rows,
                                            consistency=cons)
        # a model restored after an undone map fill has no file path ('none')
        if not dump or not os.path.isdir(OV.FilePath()):
          return
        import json
        with open(os.path.join(OV.FilePath(), OV.StructureName() + ".typing.log"),
                  "a") as f:
          f.write(json.dumps(dict(allowed=sorted(allowed), atoms=rows,
                                  iters=n_iter, consistency=cons)) + "\n")
      if not changed:
        print("Re-typed %d atoms after cleanup; no label changed" % len(names))
        self.printDoubt()
        write_dump({})
        return changed
      # ponytail: olex2c's "name sel N" writes the bare symbol as the label
      # and the GUI's cannot take a number an atom of a later group still
      # holds, so each atom gets symbol + a number above every one in use
      import re
      labels = [str(s.label) for s in xs.scatterers()]
      groups, new_labels = {}, {}
      for name, (old, new) in changed.items():
        groups.setdefault(new, []).append(name)
      for symbol, group in sorted(groups.items()):
        n = max([int(m.group(1)) for m in
                 (re.match(re.escape(symbol) + r"(\d+)", l, re.I)
                  for l in labels) if m] + [0])
        for name in sorted(group):
          n += 1
          new_labels[name] = "%s%d" % (symbol, n)
          olex.m("name %s %s%d" % (name, symbol, n))
      write_dump(new_labels)
      # the solve loop's keep set is keyed by label and follows these
      type(self).renamed = new_labels
      print("Re-typed %d atoms after cleanup; %d label(s) changed: %s"
            % (len(names), len(changed),
               ", ".join("%s %s->%s" % (n, o, w)
                         for n, (o, w) in sorted(changed.items()))))
      return changed
    except Exception as e:
      import traceback
      _reap(spec)
      print("Re-typing after cleanup did not run (%s: %s); the labels are "
            "unchanged" % (type(e).__name__, e))
      if OV.IsDebugging():
        traceback.print_exc()
      return {}

  def gnnRetype(self):
    """ The graph re-typer's last word on the final model (typing_gnn.py with
    etc/typing_gnn.npz): it reads the last re-typing round and the input
    formula, and an atom whose averaged posterior beats the pipeline's call
    by the margin is renamed to the new element. Off with
    OLEX2_TYPING_GNN=0. Returns {label: (old, new)}; never raises.
    """
    path = os.path.join(OV.BaseDir(), "etc", "typing_gnn.npz")
    T = _SOLUTION_EVIDENCE.get("typing")
    if not T or not os.path.exists(path) or os.environ.get("OLEX2_TYPING_GNN") == "0":
      return {}
    try:
      import re
      import numpy as np
      import olexex
      import typing_gnn
      self.olx_atoms, self._xray_structure = olexex.OlexRefinementModel(), None
      xs = self.xray_structure()
      sc = [s for s in xs.scatterers()
            if s.scattering_type.strip() not in ("H", "D", "Q")]
      if not sc:
        return {}
      F = {}
      for part in str(olx.xf.GetFormula('list')).split(','):
        e, n = part.split(':')
        e = e.strip().capitalize()
        F[e] = F.get(e, 0) + float(n)
      ops = list(xs.space_group().all_ops())
      changed = typing_gnn.retype(
        path, T, F, [str(s.label) for s in sc],
        np.array([s.site for s in sc], float),
        np.array(xs.unit_cell().orthogonalization_matrix()).reshape(3, 3).T,
        np.array([np.array(op.r().as_double()).reshape(3, 3) for op in ops]),
        np.array([op.t().as_double() for op in ops]))
      if os.environ.get("OLEX2_TYPING_DUMP") and os.path.isdir(OV.FilePath()):
        import json
        with open(os.path.join(OV.FilePath(), OV.StructureName() + ".gnn.log"),
                  "a") as f:
          f.write(json.dumps(dict(formula=F, changed=changed)) + "\n")
      if not changed:
        print("Graph re-typer: no type changed")
        return {}
      labels = [str(s.label) for s in xs.scatterers()]
      groups = {}
      for name, (old, new) in changed.items():
        groups.setdefault(new, []).append(name)
      for symbol, group in sorted(groups.items()):
        n = max([int(m.group(1)) for m in
                 (re.match(re.escape(symbol) + r"(\d+)", l, re.I)
                  for l in labels) if m] + [0])
        for name in sorted(group):
          n += 1
          olex.m("name %s %s%d" % (name, symbol, n))
      print("Graph re-typer changed %d type(s): %s"
            % (len(changed), ", ".join("%s %s->%s" % (n, o, w)
                                       for n, (o, w) in sorted(changed.items()))))
      return changed
    except Exception as e:
      print("Graph re-typer did not run (%s: %s); the types are unchanged"
            % (type(e).__name__, e))
      return {}

  def multiTrialSolution(self, f_obs, params, extra, n_trials, verbose,
                         overrides=None):
    """ Charge flipping from several random starts, keeping the best.

    The solving iterator already restarts itself when an attempt fails, but
    discards every restart and reports only the attempt that finally worked --
    so which random start it happened to get decides the answer. Here each
    attempt gets its own seed and is kept, and the one with the highest
    correlation peak height wins. Measured on real data this roughly doubles
    how often a structure solves, for a few seconds more.
    """
    from smtbx.ab_initio import multi_trial

    from smtbx.ab_initio import charge_flipping
    from io import StringIO
    # Every trial's cycle-by-cycle log goes to <name>.solve, one section per
    # trial, and the screen keeps one line per trial plus the verdict: the
    # tables of eight attempts hid each other, and a trial that gave up ended
    # in cctbx's "it won't solve!" although seven others were still to come.
    log = StringIO()
    marker = "\n#### trial ####\n"

    def sectioned_loop(solving, verbose=True, out=None):
      out.write(marker)
      return charge_flipping.loop(solving, verbose=verbose, out=out)

    def olex_loop(solving, verbose=True, out=None):
      # Olex2's own loop, so that the progress plot and the stop button behave
      # exactly as they do for a single run.
      out.write(marker)
      charge_flipping_loop(solving, verbose=verbose)
      return not OV.FindValue('stop_current_process', False)

    def progress(i_trial, n_trials, result):
      if result.error is not None:
        print("Trial %i/%i failed: %s" % (i_trial + 1, n_trials, result.error))
      elif result.cc_peak_height is not None:
        print("Trial %i/%i: correlation %.3f, R %.3f (%.1f s)"
              % (i_trial + 1, n_trials, result.cc_peak_height, result.r1,
                 result.seconds))
      else:
        print("Trial %i/%i: no solution (%.1f s)"
              % (i_trial + 1, n_trials, result.seconds))
      return not OV.FindValue('stop_current_process', False)

    # threads: the FFT releases the GIL, so trials run concurrently; the
    # per-cycle plot and stop button then work per trial only with threads=1.
    # Default: one per trial, up to the CPUs this process may use
    # (process_cpu_count honours affinity and PYTHON_CPU_COUNT, Python 3.13+)
    n = int(getattr(params, 'threads', 0) or 0)
    if n <= 0:
      cpus = getattr(os, 'process_cpu_count', os.cpu_count)() or 1
      n = int(os.environ.get('SMTBX_SOLVE_THREADS', 0) or 0) or \
        max(1, min(n_trials, cpus))
    self.solution_threads = n
    OV.SetVar('stop_current_process', False)
    # Seeds already tried on this structure are remembered in its .olex folder,
    # <name>.flint_seeds, so solving again starts from fresh random phases
    # instead of repeating the same eight trials (31 Oct 2026). Line 1 is the
    # next unused seed; a 'keep <seed> <setting>=<value> ...' line is the seed
    # of the last acceptable model (`keepSeed`) with the settings of the round
    # it won in (a fallback round's differ), tried again first under those
    # settings, which the fresh seeds of that round share. The first run on a
    # structure, and every benchmark case, still uses seeds 1..n_trials.
    # snum.solution.remember_seeds = False: seeds 1..n_trials every time.
    # Delete the file to start over at seed 1.
    seed_fn = os.path.join(OV.StrDir(), OV.StructureName() + ".flint_seeds")
    remember = OV.GetParam('snum.solution.remember_seeds') in (None, True)
    memo = []
    if remember:
      try:
        memo = open(seed_fn).read().split()
      except OSError:
        pass
    keep = None
    if len(memo) >= 3 and memo[1] == 'keep':
      try:
        import ast
        keep = (int(memo[2]), dict((k, ast.literal_eval(v)) for k, v in
                                   (kv.split('=', 1) for kv in memo[3:])))
      except (ValueError, SyntaxError):
        pass
    if getattr(self, 'first_seed', None) is None:
      try:
        self.first_seed = max(1, int(memo[0]))
      except (ValueError, IndexError):
        self.first_seed = 1
    if self.first_seed > 1:
      print("Seeds before %d were tried on this structure; starting at %d "
            "(delete %s to start over)"
            % (self.first_seed, self.first_seed, os.path.basename(seed_fn)))
    kw = dict(
      weak_reflection_fraction=getattr(params, 'weak_reflection_fraction', 0.3),
      normalisations_for=getattr(extra, 'normalisations_for', None),
      max_solving_iterations=extra.max_solving_iterations,
      max_seconds=getattr(params, 'max_seconds', None))
    supplied = []
    if keep and not overrides and keep[0] < self.first_seed:
      # without the settings it won with, its phases are not reproduced
      kw.update(keep[1])
      print("Trying seed %d first: it gave an acceptable model before" % keep[0])
      supplied = [multi_trial.phases_from_seed(keep[0])]
    kw.update(overrides or {})
    self.solve_wrf = float(kw['weak_reflection_fraction'])
    result = multi_trial.solve(
      f_obs,
      n_trials=n_trials,
      loop=(olex_loop if n == 1 else sectioned_loop),
      callback=progress,
      stop=lambda: OV.FindValue('stop_current_process', False),
      n_threads=n,
      first_seed=self.first_seed,
      initial_phases_list=supplied,
      verbose=verbose,
      out=log, **kw)
    if supplied and result.trials:
      # multi_trial labels a supplied start with first_seed, which the first
      # random trial also carries; trials[0] is the supplied one
      won = (result.trials[0].r1 is not None and result.trials[0].r1 == result.r1
             and result.trials[0].cc_peak_height == result.cc_peak_height)
      result.trials[0].seed = keep[0]
      if won:
        result.best_seed = keep[0]
    # the settings the winner ran with, for keepSeed: a fallback round is
    # multi_trial's `fallbacks` entry over this call's settings, and its seeds
    # follow on from the previous round's trials (supplied ones counted)
    import inspect
    rnd, start = {}, self.first_seed + n_trials + len(supplied)
    for f in inspect.signature(multi_trial.solve).parameters['fallbacks'].default:
      if result.best_seed is None or result.best_seed < start:
        break
      rnd = dict(f)
      start += rnd.pop('n_trials', n_trials)
    won_kw = dict(kw, **rnd)
    self.keep_settings = dict(
      (k, won_kw[k]) for k in ('weak_reflection_fraction', 'normalisations_for',
                               'd_min', 'min_cc_peak_height',
                               'max_solving_iterations')
      if k in won_kw and (won_kw[k] is None or isinstance(won_kw[k], (int, float))))
    used = [t.seed for t in result.trials if getattr(t, 'seed', None)]
    nxt = max([self.first_seed] + [u + 1 for u in used])
    self.next_seed = nxt
    if remember and (not memo or nxt > self.first_seed):
      try:
        with open(seed_fn, "w") as f:
          f.write("%d\n" % nxt + (" ".join(memo[1:]) + "\n" if keep else ""))
      except OSError as e:
        print("Could not write %s: %s" % (seed_fn, e))
    summary = StringIO()
    multi_trial.show(result, out=summary)
    verdict = summary.getvalue().strip().splitlines()[-1]
    path = os.path.join(OV.FilePath(), OV.StructureName() + ".solve")
    try:
      import time
      # a retry round (`overrides`) appends to the first round's log
      with open(path, "a" if overrides else "w") as f:
        if overrides:
          f.write("\n#### retry with %s ####\n" % ", ".join(
            "%s=%s" % kv for kv in sorted(overrides.items())))
        f.write("FLINT %s: %d trial(s) on %d thread(s), %s, %s\n"
                % (OV.StructureName(), n_trials, n, olx.xf.au.GetCell(),
                   time.strftime("%Y-%m-%d %H:%M")))
        f.write("space group %s, %d reflections, max %d solving iterations\n"
                % (olx.xf.au.GetCellSymm("hall"), f_obs.size(),
                   extra.max_solving_iterations))
        if used:
          f.write("seeds %d-%d (next run starts at %d, see %s)\n"
                  % (min(used), max(used), nxt,
                     os.path.basename(seed_fn)))
        f.write("one attempt per trial, so a trial's 'it won't solve!' is "
                "that trial only; the ranking is by R, then correlation\n")
        f.write(marker.strip() + " summary\n" + summary.getvalue())
        for i, block in enumerate(log.getvalue().split(marker)[1:]):
          f.write("\n#### trial %d ####\n%s" % (i + 1, block))
    except Exception as e:
      print("Could not write %s: %s" % (path, e))
    print("%s; the trials are in %s" % (verdict, os.path.basename(path)))
    # Kept for the space-group suggestions: every entry in f_calc_solutions has
    # had the currently assumed space group imposed on it, so the unsymmetrised
    # P1 structure factors are the only form that still carries what the data
    # alone said -- which is what a symmetry search has to be given.
    self.multi_trial_result = result
    return result.f_calc

  def keepSeed(self):
    """ Note the seed of the solution just accepted in <name>.flint_seeds, with
    the settings of the round it won in, so the next solve of this structure
    tries it again first (see multiTrialSolution). """
    seed = getattr(getattr(self, 'multi_trial_result', None), 'best_seed', None)
    if not seed or OV.GetParam('snum.solution.remember_seeds') is False:
      return
    seed_fn = os.path.join(OV.StrDir(), OV.StructureName() + ".flint_seeds")
    try:
      with open(seed_fn, "w") as f:
        f.write("%d\nkeep %d %s\n" % (self.next_seed, seed, " ".join(
          "%s=%r" % kv for kv in sorted(self.keep_settings.items()))))
    except (OSError, AttributeError) as e:
      print("Could not note seed %d in %s: %s" % (seed, seed_fn, e))

  def suggestSpaceGroups(self, f_obs, n_suggestions=3):
    """ A short ranked list of candidate space groups for the P1 solution.

    Offering the best few *solutions* would be close to worthless -- measured,
    it is worth under one percentage point, because the solution is not what
    fails. Offering the best few *space groups* is worth several, because a
    structure that solves correctly and is then placed in the wrong group is
    the single commonest way this pipeline loses: on a uniform sample of the
    Crystallography Open Database, 149 structures did that for every 16 that
    failed the other way round.
    """
    from smtbx.ab_initio import space_group_suggest

    result = getattr(self, 'multi_trial_result', None)
    if result is None or result.f_calc_in_p1 is None:
      return None

    # Use the Laue class of whatever space group is currently set. That is not
    # a guess: the Laue class comes out of data reduction, from R_int over
    # unmerged symmetry equivalents, long before anyone tries to solve -- so by
    # the time this runs the user already knows it even if the full space group
    # is still open. Measured over 1395 structures it is worth 16 points of
    # top-3 space-group recovery (0.871 with it against 0.711 without), and it
    # is free.
    #
    # Skipped when the current group is P1, which usually means "nothing
    # determined yet" rather than "triclinic": deriving a Laue class of -1 from
    # it would restrict the shortlist to P1 and P-1 and throw away the answer.
    # In that case the candidates come from the solution map instead.
    from cctbx import sgtbx
    laue = None
    try:
      current = f_obs.space_group()
      if current.order_z() > 1:
        laue = sgtbx.space_group_info(
          group=current.build_derived_laue_group())
    except Exception:
      laue = None

    # The typed Laue class can still be wrong, and then the right group is not
    # on the shortlist at all. The unmerged intensities say which rotations
    # they obey: on 3000 COD deposits that class is determined for 93.5 % and
    # agrees with the deposit on 98.5 % of those (16 Nov 2026). It replaces a
    # P1 input; a determined class that refutes the typed one adds its own
    # shortlist after the typed one, with a warning. Undetermined (data merged
    # in the typed group cannot test its own rotations), the typed class stands.
    data_laue = None
    try:
      i_obs = self.reflections.f_sq_obs
      lt = sgtbx.space_group()
      for t in i_obs.space_group().ltr():
        lt.expand_ltr(t)
      i_obs = i_obs.customized_copy(crystal_symmetry=i_obs.crystal_symmetry()
        .customized_copy(space_group_info=sgtbx.space_group_info(group=lt)))
      res = space_group_suggest.laue_from_data(i_obs)
      # ponytail: a data class whose settings need a supergroup cell (cb_op
      # to a new conventional cell) is dropped, not transformed
      if (res is not None and res.determined and
          space_group_suggest._settings_compatible_with(
            f_obs.unit_cell(), laue_number=res.laue_group_info.type().number())):
        data_laue = res.laue_group_info
    except Exception as e:
      print("Laue class from the unmerged data unavailable: %s" % e)
    laue_warning = None
    if data_laue is not None:
      if laue is None:
        laue, data_laue = data_laue, None
      elif data_laue.type().number() == laue.type().number():
        data_laue = None
      else:
        laue_warning = ("The unmerged data obey Laue class %s, not the %s of "
          "the current space group: candidates of both are listed"
          % (data_laue, laue))

    zs = self.expectedZs()
    kw = dict(n_suggestions=n_suggestions, ensure_centric=max(zs or [0]) >= 19,
              non_h_per_formula=len(zs)/float(olx.xf.au.GetZ()) if zs else None)
    try:
      suggestion = space_group_suggest.suggest(
        f_obs, result.f_calc_in_p1, laue_group_info=laue, **kw)
      if data_laue is not None:
        extra = space_group_suggest.suggest(
          f_obs, result.f_calc_in_p1, laue_group_info=data_laue, **kw)
        have = set(s.space_group_info.type().number()
                   for s in suggestion.suggestions)
        suggestion.suggestions += [s for s in extra.suggestions
          if s.space_group_info.type().number() not in have]
    except Exception as e:
      print("Space-group suggestions unavailable: %s" % e)
      return None
    suggestion.data_laue = data_laue
    suggestion.laue_warning = laue_warning
    if laue_warning:
      print("WARNING: " + laue_warning)
    suggestion.cc_peak_height = result.cc_peak_height
    # c33 (FLINT_C33_SGRERANK, default 1): skipped. The only caller hands in
    # f_obs merged by runChargeFlippingSolution, so `fusion_weight` is 0 and
    # the re-rank returns before solving anything -- it cannot change the
    # pick, it only pays for a set() over every Miller index. 0 = c32 path
    t0 = time.perf_counter()
    if os.environ.get("FLINT_C33_SGRERANK", "1") == "0":
      self._rerankByRefinedR1(f_obs, suggestion, result)
    _c33_stat("sgrerank", t0)
    space_group_suggest.show(suggestion)
    return suggestion

  def _rerankByRefinedR1(self, f_obs, suggestion, result):
    """ Re-order the shortlist by actually solving in each candidate.

    Everything `suggest` ranks on reads the **P1** solution, which is the same
    for every candidate, so none of it can separate the shortlist. The three
    solutions are the only evidence that differs, and refined free-R1 over them
    is worth +0.0097 GOAL on the completed COD screen (CI [+0.0076, +0.0120])
    once R1 is allowed to argue by magnitude and not only by rank -- see
    `composite.SG_R1_MARGIN`.

    **This is the expensive block**: it solves once per shortlisted group
    instead of not at all, so it is linear in `composite.N_SHORTLIST` (3). Set
    `SMTBX_SG_R1_RANK=0` to skip it and get exactly the previous ordering.

    Degrades to a no-op on any failure. The shortlist as `suggest` left it is a
    usable answer, and a re-ranking that raises must never be worse than not
    having tried.
    """
    import os

    if os.environ.get("SMTBX_SG_R1_RANK", "1") in ("", "0", "false", "False"):
      return
    entries = getattr(suggestion, "suggestions", None)
    if not entries or len(entries) < 2:
      return
    try:
      from smtbx.ab_initio import composite

      # f_obs is merged here, so `fusion_weight` gives R1 no vote and
      # `rank_fusion` would hand back the shortlist's own order: the three
      # solves could not change anything
      if composite.fusion_weight(f_obs) <= 0:
        return
      # The same cell-only estimate the peak search uses below. It reads the
      # unit cell and nothing else -- an atom count taken from the deposited
      # model is exactly the number a user does not have.
      n_heavy = max(1, int(f_obs.unit_cell().volume()
                           / 18.6/len(f_obs.space_group())))
      ranked = composite.choose_space_group(
        f_obs, entries, result.f_calc_in_p1, n_heavy,
        f_calc_in_start=result.f_calc,
        n_threads=getattr(self, 'solution_threads', 1))
      if not ranked:
        return

      # Map back to the caller's own objects. Matched by identity, because
      # `choose_space_group` carries `s.space_group_info` straight through --
      # matching on the symbol instead would merge two settings of one group.
      by_info = {}
      for e in entries:
        by_info.setdefault(id(e.space_group_info), []).append(e)
      order, seen = [], set()
      for r in ranked:
        for e in by_info.get(id(r["space_group_info"]), []):
          if id(e) not in seen:
            seen.add(id(e))
            e.r1 = r.get("r1")
            order.append(e)
            break
      # Candidates past N_SHORTLIST were never solved; they keep their order
      # behind the ones that were.
      for e in entries:
        if id(e) not in seen:
          order.append(e)
      if len(order) == len(entries):
        suggestion.suggestions = order
    except Exception as e:
      print("R1 re-ranking skipped: %s" % e)

  def settingNote(self, space_group_info):
    """ Say so when a suggested group is not in its reference setting.

    SHELXT reports this in its own `Orientation` column and reorients the cell
    when it helps; we generate the alternative settings as candidates already --
    `_settings_compatible_with` iterates settings rather than the 230 group
    numbers, because they differ in exactly which reflections are absent -- but
    we never told the user which one they ended up in.

    It is not a rare corner. Measured 6 August 2026 over Florian's 92 real
    structures, **26 (28%) are in a non-reference setting**:

        17  P 1 21/n 1  ->  P 1 21/c 1
         3  P c a b     ->  P b c a
         2  P 2 21 21   ->  P 21 21 2
         1  I 1 2/a 1   ->  C 1 2/c 1,  P n a b -> P b c n,
            P 1 2/n 1   ->  P 1 2/c 1,  P n a a -> P c c n

    **This reports and does not change anything**, which is the whole point.
    Those 17 monoclinic cases are not errors: P2(1)/n is chosen deliberately
    over P2(1)/c because it gives a beta angle nearer 90 degrees, it is what
    the community publishes, and silently "correcting" it would be wrong. The
    orthorhombic ones are axis-order differences, where the conventional
    setting usually is wanted -- but that is the user's call, not ours, and
    applying it means transforming the cell, the atoms and the reflections
    together rather than relabelling the group.

    Returns a short string, or None when the setting is already conventional.
    """
    try:
      if space_group_info.is_reference_setting():
        return None
      reference = space_group_info.reference_setting()
      cb_op = space_group_info.change_of_basis_op_to_reference_setting()
      by = cb_op.as_hkl()
    except Exception:
      return None
    system = space_group_info.group().crystal_system()
    if system == "Monoclinic":
      advice = ("this is the usual choice for such a cell and is normally "
                "kept; the conventional equivalent would be")
    else:
      advice = "the conventional setting of the same group is"
    return ("%s is a non-standard setting -- %s %s, reached by %s"
            % (space_group_info, advice, reference, by))

  def writeSuggestions(self, f_obs, result, max_files=4):
    """ One .res per suggested space group, written out for the user to pick.

    Deliberately the same mechanism the other solution route in Olex2 uses: files are
    written into temp/ and the table below links to them, so nothing in the
    user's model changes until they click a suggestion. Driving the model
    directly for each candidate would mean changing the space group and
    replacing the atoms three times before the user has chosen anything, and
    leaving it on whichever candidate happened to be last.

    Returns a list of (suggestion, res_path, r1), best first: r1 is that of
    the P1 solution placed in the candidate group.
    """
    import os
    from cctbx import maptbx, xray
    from cctbx.array_family import flex
    from iotbx.shelx import writer
    from smtbx.ab_initio import charge_flipping
    from smtbx.ab_initio import solve as ab_initio_solve  # noqa: F401

    out = []
    temp_dir = os.path.join(OV.StrDir(), "temp")
    if not os.path.exists(temp_dir):
      os.makedirs(temp_dir)

    # `result` is the suggestion object from space_group_suggest.suggest, which
    # carries candidates and evidence but no structure factors -- the solution
    # lives on the multi-trial result. Reading result.f_calc here was simply
    # wrong and raised AttributeError on the first real structure that produced
    # a shortlist.
    # Say which setting each candidate is in before the user picks one. The
    # `.res` files below are written in whatever setting the candidate came
    # from, so a user who chooses the second suggestion can end up in a
    # different setting from the first without anything having said so.
    for suggestion in getattr(result, 'suggestions', [])[:max_files]:
      note = self.settingNote(suggestion.space_group_info)
      if note:
        print("  " + note)

    solving = getattr(self, 'multi_trial_result', None)
    f_calc_in_p1 = getattr(solving, 'f_calc_in_p1', None) if solving else None
    if f_calc_in_p1 is None:
      return out

    for i, suggestion in enumerate(result.suggestions[:max_files]):
      sgi = suggestion.space_group_info
      # **Place the P1 solution; do not re-solve.** Re-solving in the group is
      # worth 37 points *for the answer the user keeps*, and the main solve
      # above already did it for the group actually chosen. These files are
      # previews of the alternatives, and `place_in` is a translation search
      # rather than a fresh solve -- which is what makes switching suggestions
      # feel instant instead of costing another eight trials per candidate.
      #
      # Measured on the first real GUI run: re-solving here took **148 s** of a
      # 167 s total, and then failed on all three candidates with "Maximum
      # number of attempts exceeded", so the user waited two and a half minutes
      # to be shown nothing. The shortlist is worthless if producing it costs
      # more than the solve.
      #
      # Wrapped per candidate: one candidate that cannot be placed must not
      # take the other two down with it.
      #
      # **Take the first symmetrisation, do not enumerate them all.**
      # `solve.place_in` calls `list()` on `f_calc_symmetrisations`, which on
      # this structure produced **403** candidates in 23.7 s per group. The
      # generator already yields best-first -- the first has cc_peak 0.9746,
      # which is the maximum over all 403 -- so `next()` returns the identical
      # answer in **0.06 s**. Three candidates: 71 s becomes 0.2 s.
      #
      # Done here rather than in `smtbx.ab_initio.solve` on purpose: that
      # module is watched by `code_stamp`, and editing it mid-run would change
      # the stamp of a benchmark that is measuring right now.
      try:
        f_obs_g = f_obs.customized_copy(
          space_group_info=sgi).merge_equivalents().array()
        best = next(iter(charge_flipping.f_calc_symmetrisations(
          f_obs_g, f_calc_in_p1, min_cc_peak_height=0.0)), None)
        f_calc = best[0] if best is not None else None
      except Exception as e:
        print("  cannot place the solution in %s (%s)" % (sgi, e))
        continue
      if f_calc is None:
        continue
      fo, fc = f_obs_g.common_sets(f_calc)
      r1 = fo.r1_factor(fc, scale_factor=fo.scale_factor(fc))
      fft_map = f_calc.fft_map(symmetry_flags=maptbx.use_space_group_symmetry)
      fft_map.apply_volume_scaling()
      sites, heights = self.solutionPeaks(fft_map)
      if sites.size() == 0:
        continue

      # Peaks are unlabelled, so every one becomes a carbon. Naming them and
      # guessing elements is a separate problem, and putting a wrong element in
      # the file would be a claim this pipeline has not earned.
      structure = xray.structure(
        crystal_symmetry=f_calc.crystal_symmetry().customized_copy(
          space_group_info=sgi))
      for j, site in enumerate(sites):
        structure.add_scatterer(
          xray.scatterer(label="C%i" % (j + 1), site=site, u=0.06))

      path = os.path.join(temp_dir, "%s_sg%i.res" % (OV.FileName(), i + 1))
      try:
        with open(path, "w") as f:
          # **`full_matrix_least_squares_cycles` is not optional.**
          # `iotbx.shelx.writer.generator` asserts that at most one of the two
          # cycle arguments is None, so passing *neither* fails -- and it fails
          # as a bare `AssertionError` carrying no message, which printed as
          # "Could not write suggestion P 21 21 21: " with nothing after the
          # colon and cost an hour to trace. 4 matches the `L.S. 4` these files
          # are written with.
          #
          # **`sort_scatterers=False`.** The default sort raises
          # `TypeError: '<' not supported between instances of 'scatterer' and
          # 'scatterer'` -- `scatterer` never gained an ordering under Python 3,
          # so the writer's tidy-up cannot run at all here. The ordering is
          # cosmetic for a preview file the user is going to load and refine
          # anyway, and these peaks are already in descending height order,
          # which is more useful than by element.
          # The writer emits `TITL <title> in <space group>` itself, so a
          # title that already names the group comes out doubled:
          # "TITL 2016333 in P 21 21 21 in P 21 21 21".
          for line in writer.generator(
              structure,
              title=OV.StructureName(),
              full_matrix_least_squares_cycles=4,
              sort_scatterers=False):
            f.write(line)
      except Exception as e:
        # A centric group in a non-origin-centric setting trips the *other*
        # assertion in the writer. Skip that candidate rather than lose the
        # whole table. Report the type as well as the text: this one is
        # message-less, so "%s" alone renders as nothing at all.
        print("Could not write suggestion %s: %s: %s"
              % (sgi, type(e).__name__, e or "(no message)"))
        continue
      out.append((suggestion, path, r1))
    return out

  def suggestionsTableHtml(self, written, result):
    """ The solution chooser: one row per candidate, space group clickable.

    Same template and the same click action as the existing chooser
    (`method_imp/shelx.py::Method_shelxt.post_solution`), so the two solution
    routes present themselves identically and a user does not have to learn a
    second idiom.

    The columns differ because the evidence differs. R1 is that of the P1
    solution placed in each candidate group (21 Sep 2026, Florian's request,
    in place of the peak count). Read it with care: imposing symmetry can only
    worsen the fit, so R1 leans towards the lowest-symmetry candidate whatever
    the truth; the absences and centro columns are the evidence that ranks.

    **And no "Evidence" column.** `suggestion.reason` is a sentence, not a
    cell -- "25 predicted absences, 99% of them missing from the data (merged
    file, so they cannot be measured); centrosymmetry agrees with <|E^2-1|>" --
    and putting it in a table stretched every other column into uselessness.
    The evidence is already there in numeric form: `Absences` is the count
    with the judging test's percentage and `Centro` is the agreement. The prose still
    goes to the log, where there is room for it.

    Uses its own five-column template rather than ShelXT's `xt_output_table`,
    which is fixed at six cells and shared -- narrowing that one would have
    silently reshaped the ShelXT chooser too.
    """
    import gui.tools

    s_blank = gui.tools.TemplateProvider.get_template(
      'sg_output_table', force=OV.IsDebugging())
    header = {
      'td1': "<b>Correlation</b>", 'td2': "<b>Absences</b>",
      'td3': "<b>Centro</b>", 'td4': "<b>R1</b>",
      'td5': "<b>Space group</b>"}
    s = s_blank % header

    hkl_src = olx.file.ChangeExt(OV.FileFull(), 'hkl')
    for suggestion, path, r1 in written:
      sgi = suggestion.space_group_info
      link = ('<a href="file.copy(\'%s\',\'%s.res\')>>reap \'%s\'">%s</a>'
              % (path, OV.FileName(), OV.FileFull(), str(sgi)))
      # The same evidence the log prose gives: how many absences the group
      # predicts and what the test that judged it found.
      if suggestion.judged_by == "intensity":
        absences = "%d at %.0f%% I" % (suggestion.n_predicted_absent,
                                       100*suggestion.absence_ratio)
      elif suggestion.judged_by == "coverage":
        absences = "%d, %.0f%% missing" % (suggestion.n_coverage_absent,
                                           100*suggestion.coverage_margin)
      else:
        absences = "---"
      if suggestion.centric_agrees is None:
        centro = "---"
      elif suggestion.centric_agrees:
        centro = "<font color='green'>yes</font>"
      else:
        centro = "<font color='red'>no</font>"
      s += s_blank % {
        'td1': "%.3f" % (result.cc_peak_height or float('nan')),
        'td2': absences,
        'td3': centro,
        'td4': "%.3f" % r1,
        'td5': "<b>%s</b>" % link}
      # The prose reason is not dropped, only moved: it is a sentence and
      # belongs in the log, where `space_group_suggest.show` already prints it.
    # No .hkl is copied alongside: the reflection file is the
    # user's own and is unchanged by which space group they pick. Only the
    # model file differs between candidates.
    return s

  def post_single_peak(self, xyz, height, cutoff=1.0, element=None,
                       number=None):
#    if height/self.peak_normaliser < cutoff:
#      return
#    sp = (height/self.peak_normaliser)
    sp = height #hp
    # A named peak becomes a typed atom; an unnamed one stays a Q peak with its
    # height as the label, which is the behaviour this has always had. The
    # number makes the label unique now: NewAtom("O") for every oxygen leaves
    # ten atoms called O until the file is written, and a name recorded then
    # finds one of them afterwards.
    label = "%.2f" % sp if not element else (
      "%s%d" % (element, number) if number else element)
    id = olx.xf.au.NewAtom(label, *xyz)
    if id != '-1':
      # Seeded per element rather than at a flat 0.06: see `startingUiso`.
      # An unnamed Q peak has no element to scale by and keeps the old value.
      u = self.startingUiso(element) if element else 0.06
      olx.xf.au.SetAtomU(id, "%.4f" % u)
      # The name is the key the tidy-up uses to find this peak again.
      try:
        return str(olx.xf.au.GetAtomName(id))
      except Exception:
        return None
    return None

# ponytail: fixed size gate for the FFT mask f_calc in 'auto', not tied to any
# renderer option; tune it if small proteins prove faster with fft
mask_fft_min_residues = 30


def _residue_count():
  try:
    import olex_core
    return sum(1 for r in olex_core.GetRefinementModel(False)['aunit']['residues']
               if r.get('number') is not None)
  except Exception:
    return 0


def mask_f_calc_algorithm(xray_structure):
  """'fft' if snum.masks.f_calc_algorithm asks for it and the solvent mask's
  F_calc is the plain spherical-atom sum, else 'direct'. auto asks for it at
  the size where the renderer switches to the cartoon: FFT only paid off on
  proteins. NoSpherA2 tables and a DispRadial correction ignore the
  algorithm, and cctbx's FFT sampling has no Gram-Charlier terms, which the
  direct sum has."""
  # SetParam stores 'auto' as libtbx.Auto, whose str is 'Auto'
  choice = str(OV.GetParam('snum.masks.f_calc_algorithm', 'auto')).lower()
  if choice == 'auto':
    choice = 'fft' if _residue_count() >= mask_fft_min_residues else 'direct'
  if choice != 'fft':
    return 'direct'
  if (OV.IsNoSpherA2() or
      with_dispersion_radial(xray_structure, None) is not None):
    return 'direct'
  if any(sc.anharmonic_adp is not None for sc in xray_structure.scatterers()):
    return 'direct'
  print("Solvent mask F_calc by FFT")
  return 'fft'


# cctbx's FFT defaults leave about 0.5% error in F_calc, which took 1.2 of the
# 4.5 electrons out of each void of COD 2240021 and 1 of 22 out of a void of
# 2015005 with its solvent removed; with these it is 1e-4 to 1e-3 and both
# counts match direct to 0.1 electron
fft_accuracy = dict(grid_resolution_factor=1/4., quality_factor=1000,
                    wing_cutoff=1e-5, exp_table_one_over_step_size=0)


def f_calc_from_scatterers(miller_set, xray_structure, algorithm):
  kw = fft_accuracy if algorithm == 'fft' else {}
  return miller_set.structure_factors_from_scatterers(
    xray_structure, algorithm=algorithm, **kw).f_calc()


class OlexCctbxFlipSolvent(OlexCctbxAdapter):
  """Recover the solvent density by charge flipping inside the region.

  The atomic model is the fixed channel and only the solvent region is free, so
  nothing here can move an atom or absorb residual through one. Flipping
  enforces positivity by changing the sign of weak density rather than by
  fitting anything, which is what makes it a weaker absorber of model error
  than the difference-map mask.

  Presents f_mask() and n_voids() like the other mask programs.
  """

  def __init__(self, recompute=True, show=False):
    OlexCctbxAdapter.__init__(self)
    from cctbx import miller
    from cctbx.array_family import flex
    from smtbx import masks
    import math

    OV.CreateBitmap("working")
    try:
      self.params = OV.Params().snum.masks
      xs = self.xray_structure()
      fo_sq = self.mask_fo_sq()

      m = masks.mask(xs, fo_sq)
      m.compute(
        solvent_radius=getattr(self.params, 'flat_solvent_radius', 1.1),
        shrink_truncation_radius=getattr(self.params, 'flat_shrink_radius', 0.9),
        resolution_factor=self.params.resolution_factor,
        ignore_hydrogen_atoms=bool(getattr(
          self.params, 'flat_ignore_hydrogens', True)))
      self.flood_fill = m.flood_fill
      self.mask = m
      if m.n_voids() == 0:
        print("Flip solvent: no solvent-accessible region")
        self._f_mask = None
        olx.current_mask = self
        return

      region = (m.mask.data.as_1d() >= 2).as_double()
      region.reshape(m.mask.data.accessor())
      f_obs = fo_sq.f_sq_as_f()
      f_calc = f_calc_from_scatterers(fo_sq, xs, mask_f_calc_algorithm(xs))
      fft_scale = xs.unit_cell().volume()/region.size()

      n_cycles = int(getattr(self.params, 'flip_cycles', 12))
      delta_sigma = float(getattr(self.params, 'flip_threshold_sigma', 0.4))
      f_mask = flex.complex_double(f_calc.data().size(), 0)
      r_last = None
      for cycle in range(n_cycles):
        total = f_calc.data() + f_mask
        modulus = flex.abs(total)
        denom = flex.sum(modulus*modulus)
        scale = flex.sum(f_obs.data()*modulus)/denom if denom > 0 else 1.0
        # the residual amplitude, phased by the current model
        amplitudes = f_obs.data()/scale - modulus
        phases = flex.arg(total)
        negative = amplitudes < 0
        ph = phases.deep_copy()
        ph.set_selected(negative, ph.select(negative) + math.pi)
        coefficients = miller.array(
          miller_set=f_calc,
          data=flex.polar(flex.abs(amplitudes), ph))
        rho = miller.fft_map(m.crystal_gridding, coefficients)
        rho.apply_volume_scaling()
        rho_s = rho.real_map_unpadded()*region
        # charge flipping proper: weak density changes sign, strong is kept.
        # The threshold is in sigma of the region so it follows the data rather
        # than being an absolute number of electrons.
        inside = rho_s.as_1d().select(region.as_1d() > 0)
        sigma = flex.mean_sq(inside)**0.5 if inside.size() else 0.0
        delta = delta_sigma*sigma
        weak = rho_s.as_1d() < delta
        flipped = rho_s.as_1d().deep_copy()
        flipped.set_selected(weak, -flipped.select(weak))
        flipped.reshape(rho_s.accessor())
        flipped = flipped*region
        f_mask = f_obs.structure_factors_from_map(map=flipped).data()*fft_scale
        r = flex.sum(flex.abs(f_obs.data()/scale
                              - flex.abs(f_calc.data() + f_mask))) \
            / flex.sum(f_obs.data()/scale)
        r_last = r
      self._f_mask = f_obs.customized_copy(data=f_mask)
      extra = self.mask_extra_set(fo_sq)
      if extra is not None:
        self._f_mask = self._f_mask.concatenate(extra.array(
          data=extra.structure_factors_from_map(map=flipped).data()*fft_scale))
      electrons = flex.sum(flipped)*fft_scale
      print("Flip solvent: %d cycles, threshold %.2f sigma, %d void(s), "
            "%.0f electrons in the region, R %.4f"
            % (n_cycles, delta_sigma, m.n_voids(), electrons, r_last))
      with open('%s/%s-mask.log' %(OV.FilePath(), OV.StructureName()), 'w') as f:
        print("Solvent by charge flipping in the region", file=f)
        print("cycles %d" % n_cycles, file=f)
        print("threshold %.3f sigma" % delta_sigma, file=f)
        print("electrons %.1f" % electrons, file=f)
        print("R after flipping %.4f" % r_last, file=f)
      olx.current_mask = self
    finally:
      OV.DeleteBitmap("working")

  def f_mask(self):
    return self._f_mask

  def n_voids(self):
    return self.flood_fill.n_voids()

OV.registerFunction(OlexCctbxFlipSolvent)


class OlexCctbxFlatSolvent(OlexCctbxAdapter):
  """A flat two-parameter bulk solvent, as macromolecular programs use.

  f_model = f_calc + k_sol * exp(-B_sol s^2/4) * FT(solvent region)

  The region comes from the atoms alone, never from the data, and only k_sol
  and B_sol are fitted. That is the whole difference from OlexCctbxMasks, which
  reads the solvent density out of the difference map and so has enough freedom
  to absorb the model's residual.

  Measured on ten proteins, fitted on the working reflections and scored on the
  free ones: this gains 13.3% in R_free in the lowest shell and 0.0% in the
  outer third, where the difference-map mask gains 1.2% and *loses* 14.8%. It
  also recovers k_sol between 0.30 and 0.50 e/A^3 against liquid water at
  0.334, unprompted.

  Presents f_mask() and flood_fill like OlexCctbxMasks so that the refinement
  dispatch can treat the three programs alike.
  """

  def __init__(self, recompute=True, show=False):
    OlexCctbxAdapter.__init__(self)
    from cctbx.array_family import flex
    from smtbx import masks

    OV.CreateBitmap("working")
    try:
      self.params = OV.Params().snum.masks
      xs = self.xray_structure()
      fo_sq = self.mask_fo_sq()

      m = masks.mask(xs, fo_sq)
      # macromolecular geometry, not the difference-map mask's: probe 1.1
      # against 1.2, shrink 0.9 against 1.2, and hydrogens left out. The
      # first comparison used Olex2's small-molecule values for both arms,
      # which handicapped this one - the shrink radius in particular eats
      # more of the region, and a protein's thousands of hydrogens shrink
      # and roughen it further.
      m.compute(
        solvent_radius=getattr(self.params, 'flat_solvent_radius', 1.1),
        shrink_truncation_radius=getattr(
          self.params, 'flat_shrink_radius', 0.9),
        resolution_factor=self.params.resolution_factor,
        ignore_hydrogen_atoms=bool(getattr(
          self.params, 'flat_ignore_hydrogens', True)))
      self.flood_fill = m.flood_fill
      self.crystal_gridding = m.crystal_gridding
      self.mask = m
      if m.n_voids() == 0:
        print("Flat solvent: no solvent-accessible region, nothing to add")
        self._f_mask = None
        olx.current_mask = self
        return

      region = (m.mask.data.as_1d() >= 2).as_double()
      region.reshape(m.mask.data.accessor())
      self.region_scale = xs.unit_cell().volume()/region.size()
      self.region = region

      f_obs = fo_sq.f_sq_as_f()
      f_calc = f_calc_from_scatterers(fo_sq, xs, mask_f_calc_algorithm(xs))
      f_solv = fo_sq.set().structure_factors_from_map(map=region)
      f_solv = f_solv.data()*self.region_scale
      ss = fo_sq.sin_theta_over_lambda_sq().data()

      k_lo, k_hi, k_n = self.params.flat_k_sol_range
      b_lo, b_hi, b_n = self.params.flat_b_sol_range
      best = None
      for i in range(int(k_n)):
        k_sol = k_lo + (k_hi - k_lo)*i/max(1, int(k_n) - 1)
        for j in range(int(b_n)):
          b_sol = b_lo + (b_hi - b_lo)*j/max(1, int(b_n) - 1)
          trial = flex.abs(f_calc.data() + k_sol*flex.exp(-b_sol*ss)*f_solv)
          denom = flex.sum(trial*trial)
          scale = flex.sum(f_obs.data()*trial)/denom if denom > 0 else 1.0
          r = flex.sum(flex.abs(f_obs.data() - scale*trial)) \
              / flex.sum(f_obs.data())
          if best is None or r < best[0]:
            best = (r, k_sol, b_sol)
      self.r_fit, self.k_sol, self.b_sol = best
      self._f_mask = f_obs.customized_copy(
        data=self.k_sol*flex.exp(-self.b_sol*ss)*f_solv)
      extra = self.mask_extra_set(fo_sq)
      if extra is not None:
        # k_sol and B_sol come from the work set; the region needs no data
        self._f_mask = self._f_mask.concatenate(extra.array(
          data=self.k_sol*flex.exp(-self.b_sol*extra.sin_theta_over_lambda_sq().data())
               *extra.structure_factors_from_map(map=region).data()*self.region_scale))

      volume = m.n_solvent_grid_points()/m.mask.data.size() \
          * xs.unit_cell().volume()
      print("Flat solvent: k_sol %.2f e/A^3, B_sol %.0f A^2, %d void(s), "
            "%.0f A^3 (%.1f%% of the cell), R %.4f"
            % (self.k_sol, self.b_sol, m.n_voids(), volume,
               100.0*m.n_solvent_grid_points()/m.mask.data.size(), self.r_fit))
      with open('%s/%s-mask.log' %(OV.FilePath(), OV.StructureName()), 'w') as f:
        print("Flat two-parameter bulk solvent", file=f)
        print("k_sol %.4f e/A^3" % self.k_sol, file=f)
        print("B_sol %.2f A^2" % self.b_sol, file=f)
        print("solvent volume %.1f A^3" % volume, file=f)
        print("R after fitting %.4f" % self.r_fit, file=f)
      olx.current_mask = self
    finally:
      OV.DeleteBitmap("working")

  def f_mask(self):
    return self._f_mask

  def n_voids(self):
    return self.flood_fill.n_voids()

OV.registerFunction(OlexCctbxFlatSolvent)


class OlexCctbxMasks(OlexCctbxAdapter):

  def __init__(self, recompute=True, show=False):
    OlexCctbxAdapter.__init__(self)
    from cctbx import miller
    from smtbx import masks
    from cctbx.masks import flood_fill
    from libtbx.utils import time_log

    OV.CreateBitmap("working")

    self.time_total = time_log("total time").start()

    self.params = OV.Params().snum.masks

    if recompute in ('false', 'False'): recompute = False
    map_type = self.params.type
    filepath = OV.StrDir()
    pickle_path = '%s/%s-%s.pickle' %(filepath, OV.StructureName(), map_type)
    if os.path.exists(pickle_path) and not recompute:
      data = easy_pickle.load(pickle_path)
      crystal_gridding = maptbx.crystal_gridding(
        unit_cell=self.xray_structure().unit_cell(),
        space_group_info=self.xray_structure().space_group_info(),
        d_min=self.reflections.f_sq_obs_filtered.d_min(),
        resolution_factor=self.params.resolution_factor,
        symmetry_flags=sgtbx.search_symmetry_flags(
          use_space_group_symmetry=True))
    else: data = None

    if recompute or data is None:
      # remove modified hkl (for shelxl) if we are recomputing the mask
      # and change back to original hklsrc
      modified_hkl_path = "%s/%s-mask.hkl" %(OV.FilePath(), OV.StructureName())
      if os.path.exists(modified_hkl_path):
        os.remove(modified_hkl_path)
        original_hklsrc = OV.GetParam('snum.masks.original_hklsrc')
        if OV.HKLSrc() == modified_hkl_path and original_hklsrc is not None:
          OV.HKLSrc(original_hklsrc)
          OV.UpdateHtml()
          # we need to reinitialise reflections
          self.initialise_reflections()
      xs = self.xray_structure()
      fo_sq = self.mask_fo_sq()
      use_set_completion = OV.GetParam('snum.masks.use_set_completion')
      # the test set is not in fo_sq but needs f_mask (R_free, and the likelihood,
      # whose observations hold it: a missing f_mask is an assertion in smtbx)
      extra = self.mask_extra_set(fo_sq)
      mask = masks.mask(xs, fo_sq,
                        use_set_completion=use_set_completion or extra is not None)
      if extra is not None:
        print("Mask made without the Fo of %d held-out reflections; their f_mask is"
              " predicted from the work data" % extra.size())
        if use_set_completion:
          # test reflections beyond the work set's d_min are not in its complete set
          missing = extra.lone_set(mask.complete_set)
          if missing.size():
            mask.complete_set = mask.complete_set.concatenate(missing)
        else:
          # completed by the measured test reflections only: a NoSpherA2 table made
          # without set completion holds the measured indices and no others
          mask.complete_set = fo_sq.set().concatenate(extra)
      # set before compute() so structure_factors sees it; getattr because the
      # cctbx bundle here is refreshed separately from this working copy
      if hasattr(mask, 'boundary_smearing'):
        mask.boundary_smearing = getattr(
          self.params, 'boundary_smearing', 0) or 0
        if mask.boundary_smearing:
          print("Mask boundary smeared over %.2f x the %.2f A solvent radius"
                % (mask.boundary_smearing, self.params.solvent_radius))
      else:
        print("This cctbx has no mask boundary smearing; refresh the bundle")
      # the occupancy correction lives in smtbx.masks, so an older bundle
      # simply will not have it and the flag is skipped rather than set
      if hasattr(mask, 'occupancy_weighting'):
        mask.occupancy_weighting = bool(
          getattr(self.params, 'occupancy_weighting', False))
        if mask.occupancy_weighting:
          print("Mask gives back solvent excluded by partial occupancy")
      if hasattr(mask, 'bias_correction'):
        mask.bias_correction = bool(
          getattr(self.params, 'bias_correction', False))
        if mask.bias_correction:
          print("Difference map weighted by sigma_A: m*Fo - D*Fc")
      self.time_compute = time_log("computation of mask").start()
      mask.compute(solvent_radius=self.params.solvent_radius,
                   shrink_truncation_radius=self.params.shrink_truncation_radius,
                   resolution_factor=self.params.resolution_factor,
                   atom_radii_table=olex_core.GetVdWRadii(),
                   use_space_group_symmetry=True)
      self.time_compute.stop()
      self.time_f_mask = time_log("f_mask calculation").start()
      self.structure_factors(mask)
      self.time_f_mask.stop()
      olx.current_mask = mask
      if mask.flood_fill.n_voids() > 0:
        # structure_factors() above used the table F_calc exactly when NoSpherA2 is on
        if OV.IsNoSpherA2():
          from variableFunctions import nsa2_get_param
          kind = "aspherical %s" % os.path.basename(str(nsa2_get_param("file")).strip())
        else:
          kind = "spherical"
        write_fab(mask.f_mask(), f_calc_kind=kind,
                  held_out=held_out_fingerprint(extra))
      out = StringIO()
      fo2 = self.reflections.f_sq_obs
      fo2.show_comprehensive_summary(f=out)
      print(file=out)
      mask.show_summary(log=out)
      self.check_mask_is_solvent(mask, log=out)
      self.check_missing_low_order(mask, log=out)
      from iotbx.cif import model
      cif_block = model.block()
      #merging = self.reflections.merging
      #min_d_star_sq, max_d_star_sq = fo2.min_max_d_star_sq()
      #(h_min, k_min, l_min), (h_max, k_max, l_max) = fo2.min_max_indices()
      with open('%s/%s-mask.log' %(OV.FilePath(), OV.StructureName()),'w') as f:
        print(out.getvalue(), file=f)
      print(out.getvalue())
      cif_block['_smtbx_masks_void_probe_radius'] = self.params.solvent_radius
      cif_block['_smtbx_masks_void_truncation_radius'] = self.params.shrink_truncation_radius

      mdict = mask.as_cif_block()
      _ = None
      try:
        _ = olx.cif_model[OV.ModelSrc()].get('_smtbx_masks_void_content')
        if _:
          if not _.is_trivial_1d():
            cif_block['_smtbx_masks_void_content'] = _
      except:
        pass

      if _ and '_smtbx_masks_void_content' in list(mdict.keys()) and len(_) == len(mdict['_smtbx_masks_void_content']):
        mdict['_smtbx_masks_void_content'] = _

      cif_block.update(mdict)
      cif = model.cif()
      data_name = OV.StructureName().replace(' ', '')
      cif[data_name] = cif_block

      mask_cif_path = os.path.splitext(OV.HKLSrc())[0] + ".sqf"
      with open(mask_cif_path, 'w') as f:
        print(cif, file=f)
      OV.SetParam('snum.masks.update_cif', True)
      data = None
    else:
      mask = olx.current_mask
    if self.params.type == "mask":
      if data: output_data = data
      else: output_data = mask.mask.data
    else:
      if not data:
        crystal_gridding = mask.crystal_gridding
        if self.params.type == "f_mask":
          data = mask.f_mask()
        elif self.params.type == "f_model":
          data = mask.f_model()
      if not data:
        print('Empty mask')
        return
      model_map = miller.fft_map(crystal_gridding, data)
      output_data = model_map.apply_volume_scaling().real_map()
    self.time_write_grid = time_log("write grid").start()
    if OV.HasGUI() and show:
      write_grid_to_olex(output_data)
    self.time_write_grid.stop()

  def check_mask_is_solvent(self, mask, log):
    """Two sanity checks on the mask that need no known answer.

    Both catch the same failure - a mask that is fitting something other than
    solvent - and both work on real data, where the solvent content is exactly
    what nobody knows.

    Liquid water is 0.334 e/A^3, and disordered solvent in a channel is that at
    most, usually well under it. Above it the region is not holding solvent.

    Disordered solvent also scatters at low angle alone, so f_mask surviving in
    the outer half of the data means the region is holding something that is
    not disordered solvent. That is either ordered solvent, which is real and
    should be kept, or the model's own error coming through the region cut,
    which should not. The two look the same here and only a refinement tells
    them apart - on a 0.48 A protein, band limiting the map at 3 A cost the
    whole benefit of the mask, so the content there was doing real work.
    Reported rather than acted on for that reason; solvent_d_min is the
    control, and it has to be chosen per structure.
    """
    water = 0.334
    if mask.n_voids() == 0 or not mask.solvent_accessible_volume: return
    rho = sum(mask.electron_counts_per_void())/mask.solvent_accessible_volume
    print("Mean density in the solvent region = %.3f e/A^3 (%.2f x liquid "
          "water)" % (rho, rho/water), file=log)
    if rho > water:
      print("  ** denser than liquid water, so this is not solvent alone",
            file=log)
    f_mask = mask.f_mask()
    if f_mask is None: return
    f_calc = mask.f_calc.common_set(f_mask)
    f_mask = f_mask.common_set(f_calc)
    if f_mask.size() == 0: return
    d = f_calc.d_spacings().data()
    cut = flex.sorted(d)[int(0.5*(d.size() - 1))]
    sel = d < cut
    denominator = flex.mean(flex.abs(f_calc.select(sel).data()))
    if denominator <= 0: return
    hi = 100*flex.mean(flex.abs(f_mask.select(sel).data()))/denominator
    print("f_mask beyond %.2f A = %.1f%% of f_calc there" % (cut, hi), file=log)
    if hi > 5:
      print("  ** disordered solvent cannot scatter there, so the region holds "
            "ordered solvent or the model's error. snum.masks.solvent_d_min "
            "limits it - check wR2 and GooF, not R1, before keeping the limit",
            file=log)

  def check_missing_low_order(self, mask, log):
    """Missing low-order reflections and how much of the count rests on them.

    With set completion, unmeasured reflections get |F_model| from the previous
    cycle, so the solvent found feeds back into the very reflections that carry
    most of it. When low-order reflections are missing (beamstop), the count
    then grows over many cycles and is largely that extrapolation - Platon does
    the same in its own way and stops elsewhere, which is why the two can
    disagree at equal void volumes. Reported, not acted on: the count from the
    measured reflections alone is shown next to the one that is used.
    (CE-ART-10-2026-000926 mb121_sq: 020, 01-1, 110 missing; 24 e/void
    measured only, 128 completed, Platon 218 still rising.)
    """
    import copy
    if mask.n_voids() == 0 or not mask.use_set_completion: return
    if mask.complete_set is None: return
    missing = mask.complete_set.lone_set(mask.fo2)
    missing = missing.select(missing.sin_theta_over_lambda_sq().data() < 0.25**2)
    if missing.size() == 0: return
    print("Missing reflections below sin(theta)/lambda = 0.25: %d" % missing.size(),
          file=log)
    d = missing.d_spacings().data()
    for h, d_ in sorted(zip(missing.indices(), d), key=lambda x: -x[1]):
      print("  %4d %4d %4d   d = %.2f A" % (h + (d_,)), file=log)
    total = sum(mask.electron_counts_per_void())
    # the same mask, from the measured reflections only
    m = copy.copy(mask)
    m.use_set_completion = False
    m.exclude_void_flags = list(mask.exclude_void_flags)
    m._f_mask = None
    m._masked_diff_map = None
    m._electron_counts_per_void = None
    m.f_000_s = None
    m.scale_factor = None
    try:
      self.structure_factors(m)
      measured = sum(m.electron_counts_per_void())
    except Exception as e:
      print("Could not compute the count from measured reflections: %s" % e, file=log)
      if hasattr(sys, '_wing_debugger'): raise
      return
    print("Electron count / cell from measured reflections only = %.1f "
          "(with set completion %.1f)" % (measured, total), file=log)
    if total > 0 and measured < 0.5*total:
      print("  ** most of the electron count comes from the missing low-order "
            "reflections, i.e. from extrapolation: treat it with caution; another "
            "program (e.g. SQUEEZE) can differ widely here", file=log)

  def structure_factors(self, mask, max_cycles=100):
    """P. van der Sluis and A. L. Spek, Acta Cryst. (1990). A46, 194-201."""
    from scitbx.math import approx_equal_relatively
    from libtbx.utils import xfrange
    from smtbx.structure_factors import direct
    assert mask.mask is not None
    if mask.n_voids() == 0: return
    if mask.use_set_completion:
      f_calc_set = mask.complete_set
    else:
      f_calc_set = mask.fo2.set()
    one_h = None
    if OV.IsNoSpherA2():
      from variableFunctions import nsa2_get_param
      table_name = str(nsa2_get_param("file"))
      table_name = table_name.lstrip().rstrip()
      xray_structure = mask.xray_structure
      one_h = direct.f_calc_modulus_squared(
        xray_structure, scatterer_contribution=get_table_contribution(
          xray_structure, table_name))
    algorithm = mask_f_calc_algorithm(mask.xray_structure)
    #if self.hklf_code >= 5 or self.twin_components:
    if self.hklf_code >= 5:
      mask.use_set_completion = False
      mask.scale_factor = OV.GetOSF()
      fo2 = self.reflections.f_sq_obs
      miller_set = miller.set(
        crystal_symmetry=fo2.crystal_symmetry(),
        indices=fo2.indices(),
        anomalous_flag=fo2.anomalous_flag())\
          .unique_under_symmetry().map_to_asu()
      fc = self.f_calc(miller_set, self.exti is not None, True, False,
                      one_h_function=one_h, twin_data=False,
                      algorithm=algorithm)
      obs = fo2.as_xray_observations(
        scale_indices=self.reflections.batch_numbers_array.data(),
        twin_fractions=self.twin_fractions,
        twin_components=self.twin_components)
      dtw = obs.detwin(
        fo2.crystal_symmetry().space_group(),
        fo2.anomalous_flag(),
        fc.indices(),
        fc.as_intensity_array().data(), True)
      fo2 = miller.array(
          miller_set=miller.set(
            crystal_symmetry=mask.xray_structure.crystal_symmetry(),
            indices=dtw.indices,
            anomalous_flag=fo2.anomalous_flag()),
          data=dtw.data,
          sigmas=dtw.sigmas).set_observation_type(fo2)
      fo2 = fo2.merge_equivalents(algorithm="shelx").array()
      if not fc.anomalous_flag():
        fo2 = fo2.average_bijvoet_mates()
      fo2 = fo2.map_to_asu()
      fc = fc.customized_copy(crystal_symmetry=fo2.crystal_symmetry())
      fc = fc.common_set(fo2)
      if fc.size() != fo2.size():
        fo2 = fo2.common_set(fc)

      mask.fo2, mask.f_calc = fo2, fc
    else:
      mask.f_calc = self.f_calc(f_calc_set, one_h_function=one_h,
                                algorithm=algorithm)
      mask.scale_factor = None

    f_obs = mask.f_obs()
    if mask.scale_factor is None:
      mask.scale_factor = flex.sum(f_obs.data())/flex.sum(
        flex.abs(mask.f_calc.data()))
    # through the mask, so that bias_correction reaches both sites. getattr
    # because the cctbx bundle here is refreshed separately from this copy.
    coeffs = getattr(mask, '_difference_coefficients', None)
    if coeffs is None:
      coeffs = lambda fo, fc: fo.f_obs_minus_f_calc(1/mask.scale_factor, fc)
    f_obs_minus_f_calc = coeffs(f_obs, mask.f_calc)
    mask.fft_scale = mask.xray_structure.unit_cell().volume()\
        / mask.crystal_gridding.n_grid_points()
    epsilon_for_min_residual = 2
    mask._electron_counts_per_void = mask.n_voids() * [0]
    # once, the mask being fixed through the iteration. getattr so an older
    # cctbx bundle still runs, with the hard edge it has always had.
    if hasattr(mask, 'solvent_weight_map'):
      solvent_weight = mask.solvent_weight_map()
    else:
      solvent_weight = mask.mask.data.as_double()
      solvent_weight.set_selected(solvent_weight > 0, 1.)
    # F(000) is not measured, so the difference map has zero mean over the
    # cell and the region integrates to Q(1 - <w>) instead of Q. The bundled
    # cctbx solves for that level, and for the clamp when it is on, in one
    # step; without it, fall back to dividing the factor out afterwards, which
    # is the same thing whenever nothing is clamped.
    level_and_clamp = getattr(mask, '_level_and_clamp', None)
    n_grid = mask.crystal_gridding.n_grid_points()
    grid_scale = n_grid/(n_grid - mask.n_solvent_grid_points())
    solvent_d_min = getattr(self.params, 'solvent_d_min', None) or None
    if solvent_d_min is not None:
      print("Solvent sought in data beyond %.1f A only" % solvent_d_min)
    # each void's grid points, once: the mask is fixed through the iteration
    void_points = [mask.mask.data == j+2 for j in range(mask.n_voids())]
    void_isel = [s.iselection() for s in void_points]
    for i in range(max_cycles):
      coefficients = f_obs_minus_f_calc
      if solvent_d_min is not None:
        coefficients = coefficients.resolution_filter(d_min=solvent_d_min)
      mask.diff_map = miller.fft_map(mask.crystal_gridding, coefficients)
      mask.diff_map.apply_volume_scaling()
      # multiplied by the weight, not cut by a selection, so boundary_smearing
      # rounds the edge. This method is a second copy of van der Sluis and
      # Spek, kept here because the mask needs Olex2's f_calc (NoSpherA2
      # tables), so the same change in smtbx.masks does nothing for Olex2 and
      # both have to carry it.
      masked_diff_map = mask.diff_map.real_map_unpadded()*solvent_weight
      if level_and_clamp is not None:
        masked_diff_map, f_000_s = level_and_clamp(
          masked_diff_map, solvent_weight, mask.diff_map.statistics().sigma())
      else:
        f_000_s = flex.sum(masked_diff_map)*mask.fft_scale*grid_scale
        masked_diff_map.add_selected(
          mask.mask.data.as_double() > 0,
          f_000_s/mask.xray_structure.unit_cell().volume())
      for j in range(mask.n_voids()):
        # read off the levelled map: before the level is restored every void
        # still carries its share of the missing F(000), and a void would then
        # be discarded for holding less than that share rather than nothing
        selection = void_points[j]
        if mask.exclude_void_flags[j]:
          masked_diff_map.set_selected(selection, 0)
          continue
        electrons = flex.sum(masked_diff_map.select(void_isel[j])) * mask.fft_scale
        if electrons < 0:
          # clamp this cycle only, never drop for good: on the solvent-free
          # phases of the first cycles a void of ordered solvent can integrate
          # negative, and a dropped void keeps f_mask empty for good
          vals = masked_diff_map.select(void_isel[j])
          vals.set_selected(vals < 0, 0.)
          masked_diff_map.as_1d().set_selected(void_isel[j], vals)
          clamped = flex.sum(vals) * mask.fft_scale
          f_000_s += clamped - electrons
          electrons = clamped
        if OV.IsEDData():
          electrons *= 3.324943664
        mask._electron_counts_per_void[j] = electrons
      mask.f_000 = flex.sum(masked_diff_map) * mask.fft_scale
      previous_f_000_s = mask.f_000_s
      mask.f_000_s = f_000_s
      mask._masked_diff_map = masked_diff_map
      mask._f_mask = f_obs.structure_factors_from_map(map=masked_diff_map)
      mask._f_mask *= mask.fft_scale
      scales = []
      residuals = []
      min_residual = 1000
      for epsilon in xfrange(epsilon_for_min_residual, 0.9, -0.2):
        f_model_ = mask.f_model(epsilon=epsilon)
        scale = flex.sum(f_obs.data())/flex.sum(flex.abs(f_model_.data()))
        scaled_fobs_abs = 1/scale * flex.abs(f_obs.data())
        residual = flex.sum(
          flex.abs(scaled_fobs_abs- flex.abs(f_model_.data())))\
           / flex.sum(scaled_fobs_abs)
        scales.append(scale)
        residuals.append(residual)
        min_residual = min(min_residual, residual)
        if min_residual == residual:
          scale_for_min_residual = scale
          epsilon_for_min_residual = epsilon
      mask.scale_factor = scale_for_min_residual
      # tested last, so that the map, f_mask and the count the object reports
      # all come from one and the same cycle
      if (previous_f_000_s is not None and
          approx_equal_relatively(previous_f_000_s, f_000_s, 0.001)):
        break
      f_model = mask.f_model(epsilon=epsilon_for_min_residual)
      f_obs = mask.f_obs()
      f_obs_minus_f_calc = coeffs(f_obs.phase_transfer(f_model), mask.f_calc)
    #make sure sum matches the summary
    mask.f_000_s = 0
    for j in range(mask.n_voids()):
      mask._electron_counts_per_void[j] = round(mask._electron_counts_per_void[j], 1)
      mask.f_000_s += mask._electron_counts_per_void[j]
    return mask._f_mask


  def __del__(self):
    OV.DeleteBitmap("working")

OV.registerFunction(OlexCctbxMasks)

def charge_flipping_loop(solving, verbose=True):
  HasGUI = OV.HasGUI()
  plot = None
  timing = True
  if timing:
    t0 = time.time()
  if HasGUI and OV.GetParam('snum.solution.graphical_output'):
    import Analysis
    plot = Analysis.ChargeFlippingPlot()
  OV.SetVar('stop_current_process',False)

  previous_state = None
  for flipping in solving:
    if OV.FindValue('stop_current_process',False):
      break
    if solving.state is solving.guessing_delta:
      # Guessing a value of delta leading to subsequent good convergence
      if verbose:
        if previous_state is solving.solving:
          print("** Restarting (no phase transition) **")
        elif previous_state is solving.evaluating:
          print("** Restarting (no sharp correlation map) **")
      if verbose == "highly":
        if previous_state is not solving.guessing_delta:
          print("Guessing delta...")
          print("%10s | %10s | %10s | %10s | %10s | %10s | %10s"
                 % ('delta', 'delta/sig', 'R', 'F000',
                    'c_tot', 'c_flip', 'c_tot/c_flip'))
          print("-"*90)
        rho = flipping.rho_map
        c_tot = rho.c_tot()
        c_flip = rho.c_flip(flipping.delta)
        # to compare with superflip output
        c_tot *= flipping.fft_scale; c_flip *= flipping.fft_scale
        print("%10.4f | %10.4f | %10.3f | %10.3f | %10.1f | %10.1f | %10.2f"\
              % (flipping.delta, flipping.delta/rho.sigma(),
                 flipping.r1_factor(), flipping.f_000,
                 c_tot, c_flip, c_tot/c_flip))

    elif solving.state is solving.solving:
      # main charge flipping loop to solve the structure
      if verbose=="highly":
        if previous_state is not solving.solving:
          print()
          print("Solving...")
          print("with delta=%.4f" % flipping.delta)
          print()
          print("%5s | %10s | %10s" % ('#', 'F000', 'skewness'))
          print('-'*33)
        print("%5i | %10.1f | %10.3f" % (solving.iteration_index,
                                         flipping.f_000,
                                         flipping.rho_map.skewness()))

    elif solving.state is solving.polishing:
      if verbose == 'highly':
        print()
        print("Polishing")
    elif solving.state is solving.finished:
      break

    if plot is not None: plot.run_charge_flipping_graph(flipping, solving, previous_state)
    previous_state = solving.state

  if timing:
    print("Total Time: %.2f s" %(time.time() - t0))


def write_grid_to_olex(grid):
  import olex_xgrid
  gridding = grid.accessor()
  type = isinstance(grid, flex.int)
  olex_xgrid.Import(
    gridding.all(), gridding.focus(), grid.copy_to_byte_str(), type)
  olex_xgrid.SetMinMax(flex.min(grid), flex.max(grid))
  olex_xgrid.SetVisible(True)
  olex_xgrid.InitSurface(True)


class as_pdb_file(OlexCctbxAdapter):
  def __init__(self, filepath=None,
      remark=None, remarks=[], fractional_coordinates=False, resname=None):
    if not filepath:
      filepath = OV.file_ChangeExt(OV.FileFull(), 'pdb')
    OlexCctbxAdapter.__init__(self)
    fractional_coordinates = fractional_coordinates in (True, 'True', 'true')
    with open(filepath, 'w') as f:
      print(self.xray_structure().as_pdb_file(
        remark=remark,
        remarks=remarks,
        fractional_coordinates=fractional_coordinates,
        resname=resname), file=f)

OV.registerMacro(as_pdb_file, """\
filepath&;remark&;remarks&;fractional_coordinates-(False)&;resname""")

class symmetry_search(OlexCctbxAdapter):
  def __init__(self):
    OlexCctbxAdapter.__init__(self)
    from cctbx import symmetry_search
    xs = self.xray_structure()
    xs_p1 = xs.expand_to_p1()
    fo_sq = self.reflections.f_sq_obs.customized_copy(
      anomalous_flag=False).expand_to_p1().merge_equivalents().array()
    fo_in_p1 = fo_sq.as_amplitude_array()
    fc_in_p1 = fo_in_p1.structure_factors_from_scatterers(
      xray_structure=xs_p1,
      algorithm="direct").f_calc()
    fo_complex_in_p1 = fo_in_p1.phase_transfer(fc_in_p1).customized_copy(
      sigmas=None)
    #sf_symm = symmetry_search.structure_factor_symmetry(fo_complex_in_p1)
    fc_in_p1 = miller.build_set(
      crystal_symmetry=xs_p1,
      anomalous_flag=False,d_min=fo_sq.d_min()
      ).structure_factors_from_scatterers(
        xray_structure=xs_p1,
        algorithm="direct").f_calc()
    sf_symm = symmetry_search.structure_factor_symmetry(fc_in_p1)
    print(sf_symm)
    sf_symm.space_group_info.show_summary()

OV.registerFunction(symmetry_search)

def calcsolv(solvent_radius=None, grid_step=None):
  # This routine called with spy.calsolv() will calculate the solvent accessible area

  # If values have been set in PHIL, these will be used.

  l = ['grid', 'probe']
  for item in l:
    val = OV.GetParam('snum.calcsolv.%s' %item)
    if val:
      if item == 'probe':
        if not solvent_radius:
          solvent_radius = val
        else:
          OV.SetParam('snum.calcsolv.%s'%item,solvent_radius)
          OV.SetControlValue('SET_SNUM_CALCSOLV_PROBE', solvent_radius)

      elif item == 'grid':
        if not grid_step:
          grid_step = val
        else:
          OV.SetParam('snum.calcsolv.%s'%item,grid_step)
          OV.SetControlValue('SET_SNUM_CALCSOLV_GRID', grid_step)
    else:
      if item == 'probe':
        if not solvent_radius:
          solvent_radius = 1.2
      elif item == 'grid':
        if not solvent_radius:
          solvent_radius = 0.2

  from smtbx.masks import solvent_accessible_volume
  import olexex
  # Used to build the xray_structure by getting information from the olex2 refinement model
  olx_atoms = olexex.OlexRefinementModel()
  unit_cell = olx_atoms.getCell()
  constraints_iter=None
  space_group = "hall: "+str(olx.xf.au.GetCellSymm("hall"))

  # Creating the xray_structure part
  create_cctbx_xray_structure = cctbx_controller.create_cctbx_xray_structure(
    unit_cell,
    space_group,
    olx_atoms.iterator(),
    restraints_iter=None,
    constraints_iter=None
  )

  # This needs to be done I don't know why but otherwise smtbx farts
  # I tried using the xray_structure inside this file (see line 105 but appears to need hkl file?
  xray_structure = create_cctbx_xray_structure.structure()
  shrink_truncation_radius = solvent_radius = float(solvent_radius) # Angstrom - this could be passed during call?
  grid_step=float(grid_step)# Angstrom - a smaller number or variable passed during call?
  result = solvent_accessible_volume(
    xray_structure,
    solvent_radius,
    shrink_truncation_radius,
    grid_step=grid_step,
    atom_radii_table=olex_core.GetVdWRadii(),
    use_space_group_symmetry=True) # faster for high symmetry)
  result.show_summary()

  return result

OV.registerFunction(calcsolv)

def generate_sf_table():
  class SF_TableGenerator(OlexCctbxAdapter):
    def __init__(self):
      OlexCctbxAdapter.__init__(self)
      self.generate()

    def generate(self):
      from smtbx.structure_factors import direct
      miller_set = self.reflections.f_sq_obs_merged
      if (self.twin_components is not None
          and self.twin_components[0].value > 0):
        twin_component = self.twin_components[0]
        twinning = cctbx_controller.hemihedral_twinning(
          twin_component.twin_law.as_double(), miller_set)
        miller_set = twinning.twin_complete_set
      table_file_name = os.path.join(OV.FilePath(), OV.FileName()) + ".tsc"
      direct.generate_isc_table_file(table_file_name,
                                     self.xray_structure(),
                                     miller_set.indices())
  SF_TableGenerator()

OV.registerFunction(generate_sf_table, False, "test")

def resonant_table(tables, e):
  """tables.table(e), or None when e is not tabulated there. Sasaki and Henke
  stop at U and their lookup settles for a one-letter prefix, so Np got N's
  f'/f'', Pu P's and Cf/Cm C's (Florian Meurer, 30 Oct 2026). Brennan & Cowan
  look up exactly and carry H..Lr."""
  try:
    t = tables.table(e)
  except ValueError:
    return None
  if not hasattr(t, 'label'):
    return t
  el = lambda s: ''.join(c for c in s if c.isalpha()).lower()
  return t if el(t.label()) == el(e) else None

def brennan_for_untabulated(fp_fdps, table_name, wavelength):
  """Replaces the prefix-match f'/f'' that set_inelastic_form_factors gave the
  types table_name lacks with Brennan & Cowan."""
  import importlib
  from brennan import brennan
  tables = importlib.import_module("cctbx.eltbx." + table_name)
  for t in fp_fdps:
    el = ''.join(c for c in t if c.isalpha())
    if el == 'D':  # tabulated as hydrogen, or not at all
      el = 'H'
    if resonant_table(tables, 'H' if el == 'H' else t) is not None:
      continue
    try:
      fp_fdps[t] = tuple(brennan().at_angstrom(wavelength, el))
      print("%s is not in the %s table, using Brennan & Cowan f'/f''" % (t, table_name))
    except Exception:
      fp_fdps[t] = (0.0, 0.0)
      print("No f'/f'' for %s" % t)

def generate_DISP(table_name_, wavelength=None, elements=None):
  import olx
  import olexex

  from cctbx.eltbx import attenuation_coefficient as attc
  if not elements:
    rm = olexex.OlexRefinementModel()
    elements = rm.get_unique_types(use_charges=True)
  table_name = table_name_.lower()
  # user dir first
  anom_dirs = [os.path.join(olx.DataDir(), "anom"),
    os.path.join(olx.BaseDir(), "etc", "anom")]
  if not wavelength:
    wavelength = olx.xf.exptl.Radiation()
  wavelength = float(wavelength)
  if wavelength < 0.1:
    generate_ED_SFAC(table_name_)
    return "OK" #instruct Olex2 to skip any further actions
  afile = None
  for d in anom_dirs:
    if not os.path.exists(d):
      continue
    for af in os.listdir(d):
      try:
        fw = float(af)
        if abs(wavelength-fw) < 0.01:
          afile = os.path.join(d, af)
          break
      except:
        pass
    if afile:
      break
  rv = []
  if afile and "auto" == table_name:
    with open(afile, 'r') as disp:
      for l in disp.readlines():
        l = l.strip()
        if not l or l.startswith('#'):
          continue
        ts = [x.strip() for x in l.split(',')]
        if ts[1] not in elements:
          continue
        val = "%s,%s,%s" %(ts[1],
          ts[3].split(':')[1].strip(),
          ts[4].split(':')[1].strip())
        if len(ts) > 5: #mu
          val += ",%s" %(ts[5].split(':')[1].strip())
        rv.append(val)
    return ';'.join(rv)

  if "sasaki" == table_name:
    from cctbx.eltbx import sasaki
    tables = sasaki
  elif "henke" == table_name:
    from cctbx.eltbx import henke
    tables = henke
  elif "brennan" == table_name or "auto" == table_name:
    from brennan import brennan
    tables = brennan()
  else:
    print("Invalid table name %s, resetting to Brennan & Cowan" % table_name_)
    from brennan import brennan
    tables = brennan()
  def lookup(tables, e):
    table = resonant_table(tables, e)
    if table is None:
      from brennan import brennan
      print("%s is not in the %s table, using Brennan & Cowan f'/f''" % (e, table_name))
      table = brennan().table(''.join(c for c in e if c.isalpha()))
    return table.at_angstrom(wavelength)
  try:
    for e in elements:
      e = str(e)
      try:
        f = lookup(tables, e)
        #m_table = attc.get_table(nist_elements.atomic_number(e))
        rv.append(e + ',' + ','.join((str(f.fp()), str(f.fdp()))))
      except ValueError:
        rv.append(e + ',0.0, 0.0')
  except:
    from cctbx.eltbx import sasaki
    tables = sasaki
    rv = []
    print("ERROR: Previous table failed! Switching to Sasaki!")
    table_name = "sasaki"
    for e in elements:
      e = str(e)
      try:
        f = lookup(tables, e)
        #m_table = attc.get_table(nist_elements.atomic_number(e))
        rv.append(e + ',' + ','.join((str(f.fp()), str(f.fdp()))))
      except ValueError:
        rv.append(e + ',0.0, 0.0')
  return ';'.join(rv)

OV.registerFunction(generate_DISP, False, "sfac")

def make_DISP_Table():
  """
  builds a html table of Anom Disp correction values for a given element
  """
  element = OV.GetVar('anom_disp_el')
  if element == '':
    element = element_list().split(";")[0]
    OV.SetVar('anom_disp_el', element)
  from cctbx.eltbx import sasaki
  tables_S = sasaki
  from cctbx.eltbx import henke
  tables_H = henke
  from brennan import brennan
  tables_B = brennan()
  # follow the skin, so a dark theme gets no white cells
  row_bg = OV.GetVar('HtmlTableRowBgColour', '') or 'white'
  row_fg = OV.GetVar('HtmlFontColour', '') or 'black'
  def row(rowdata, color=None, color2=None):
    """
    creates a table row for the restraints list.
    :type rowdata: list
    """
    color = color or row_bg
    color2 = color2 or row_fg
    td = []
    for num, item in enumerate(rowdata):
      if num == 0:
        td.append(r"""<td width='30%' align='left' {0} ><b><font color={1}> {2} </font></b></td>""".format("bgcolor={}".format(color), color2, item))
      else:
        float(item)
        td.append(r"""<td width='23%' align='center' {0} ><b><font color={1}> {2:.3f} </font></b></td>""".format("bgcolor={}".format(color), color2, item))
    if not td:
      row = "<tr> No disp data given. </tr>"
    else:
      row = "<tr> {} </tr>".format(''.join(td))
    return row
  e = str(element)
  table = []
  import olexex
  rm = olexex.OlexRefinementModel()
  atoms = rm.atoms()
  refined_disp = []
  for a in atoms:
    if 'disp' in a:
      fp, fdp = a['disp']
      refined_disp.append((a['label'], fp, fdp))
  empty_data = """
  <b>There may be no Disp data or an error occured.</b>
  """
  def tab_row(name, tables, with_mu):
    t = resonant_table(tables, e)
    if t is None:
      return row([name + " (not tabulated)"])
    f = t.at_angstrom(wavelength)
    if with_mu:
      return row([name, f.fp(), f.fdp(), tables_B.convert_fdp_to_mu(wavelength, f.fdp(), e)])
    return row([name, f.fp(), f.fdp()])
  try:
    table_B = tables_B.table(e)
    wavelength = olx.xf.exptl.Radiation()
    wavelength = float(wavelength)
    try:
      f_B = table_B.at_angstrom(wavelength)

      table.append(tab_row("Henke", tables_H, True))
      table.append(row(["Brennan & Cowan", f_B.fp(), f_B.fdp(), f_B.mu]))
      if e != 'H':
        table.append(tab_row("Sasaki", tables_S, True))
      else:
        table.append(row(["Sasaki", 0, 0, tables_B.convert_fdp_to_mu(wavelength, 0, element)]))
      for entry in refined_disp:
        if e in entry[0]:
          table.append(row([entry[0] + " Refined", entry[1], entry[2], tables_B.convert_fdp_to_mu(wavelength, entry[2], e)], 'orange', 'white'))
    except:
      print(f"Error getting value of Brennan & Cowan for {e}")
      table.append(tab_row("Henke", tables_H, False))
      table.append(row(["Brennan & Cowan"]))
      if e != 'H':
        table.append(tab_row("Sasaki", tables_S, False))
      else:
        table.append(row(["Sasaki", 0, 0]))
      for entry in refined_disp:
        if e in entry[0]:
          table.append(row([entry[0] + " Refined", entry[1], entry[2]], 'orange', 'white'))

  except:
    return empty_data
  html = r"""
    <tr>
       <td width='30%'align='left'><b>Table </b></td>
       <td width='23%'align='center'><b>f' [e]</b></td>
       <td width='23%'align='center'><b>f'' [e]</b></td>
       <td width='23%'align='center'><b>mu [barns]</b></td>
    </tr>
    {0}
    """.format('\n'.join(table))
  if not table:
    return empty_data
  return html

OV.registerFunction(make_DISP_Table, False, "disp")

def element_list():
  import olexex
  rm = olexex.OlexRefinementModel()
  elements = rm.get_unique_types(use_charges=True)
  elements = list(elements)
  elements.sort()
  r = ""
  for e in elements:
    r += "{};".format(e)
  # keep the user's pick; this runs on every redraw of the combo
  if OV.GetVar('anom_disp_el', '') not in elements:
    OV.SetVar('anom_disp_el', r.split(";")[0])
  return r
OV.registerFunction(element_list, False, "disp")

def get_R_cov_Z_from_SFAC_file(table_file_name):
  rv = {}
  with open(table_file_name, 'r') as sfac:
    for l in sfac.readlines():
      l = l.strip()
      if not l or l.startswith('#'):
        continue
      toks = l.split()
      if len(toks) != 16:
        continue
      # normalise case
      toks[1] = toks[1].upper()
      if len(toks[1]) > 1:
        toks[1] = toks[1][0] + toks[1][1].lower()
      rv[toks[1]] = toks[-2:]
  return rv

def convert_UCLA(ucla_in, sfac_out):
  src_tab = os.path.join(olx.BaseDir(), "etc", "ED", "SFAC_Peng_1999.txt")
  RZ = get_R_cov_Z_from_SFAC_file(src_tab)
  with open(ucla_in, "r") as inp:
    with open(sfac_out, "w") as out:
      for l in inp.readlines():
        if l.startswith('#'):
          out.write(l)
          continue
        l = l.strip()
        if not l: continue
        toks = l.split(',')
        if len(toks) < 14: continue
        sfac = "SFAC" + " %s"*9
        sfac = sfac %(toks[0],
          toks[2], toks[7], toks[3], toks[8],
          toks[4], toks[9], toks[5], toks[10])
        sfac += " 0 0 0 0"
        rz_key = toks[0]
        if '-' in toks[0]:
          rz_key = toks[0].split('-')[0]
        elif toks[0].endswith('+'):
          if len(toks[0]) == 3:
            rz_key = toks[0][0:1]
          if len(toks[0]) == 4:
            rz_key = toks[0][0:2]
        rz = RZ.get(rz_key, None)
        if rz is None:
          print("Could not locate covalent radius and Z for " + toks[0])
          rz = [1, toks[1]]
        sfac = sfac + " %s %s" %(rz[0], rz[1])
        out.write(sfac + '\n')
OV.registerFunction(convert_UCLA, False, "sfac")

def read_SFAC_table(table_file_name):
  rv = {}
  with open(table_file_name, 'r') as disp:
    for l in disp.readlines():
      l = l.strip()
      if not l or l.startswith('#'):
        continue
      toks = l.split()
      if len(toks) != 16:
        continue
      el = toks[1]
      if el.endswith('+'):
        el = el[0:len(el)-2] + '+' + el[-2]
      if el.endswith('1'): # Olex2 convention
        el = el[0:-1]
      toks[1] = el[0].upper() + el[1:]
      rv[el.lower()] = toks
  return rv

def generate_ED_SFAC(table_file_name=None, force = False):
  import olexex
  rm = olexex.OlexRefinementModel()
  sfac = rm.model.get('sfac')
  if sfac:
    sfac_elms = set([x.lower() for x in sfac.keys() if 'gaussian' in sfac[x]])
  else:
    sfac_elms = set()
  elms = set([x.lower() for x in rm.get_unique_types(use_charges=True)])
  elms |= set([ec.split(':')[0].lower() for ec in olx.xf.GetFormula('list').split(',')])
  if sfac and len(elms) == len(sfac_elms) and elms.issubset(sfac_elms) and not force:
    return
  def_table_file_name = os.path.join(olx.BaseDir(), "etc", "ED", "SFAC_Peng_1999.txt")
  custom_table_file_name = os.path.join(olx.DataDir(), "ED", "SFAC.txt")
  if not table_file_name or table_file_name == "auto":
    tn = OV.GetParam("snum.smtbx.electron_table_name")
    if tn == "Custom":
      if os.path.exists(custom_table_file_name):
        table_file_name = custom_table_file_name
      else:
        table_file_name = def_table_file_name
    else:
      if tn == "Peng-1996":
        return
      if tn=="None" or tn == "Peng-1999":
        table_file_name = "SFAC_Peng_1999.txt"
      elif tn == "UCLA-2022":
        table_file_name = "SFAC_UCLA_2022.txt"
      elif tn == "CAP-2022":
        table_file_name = "SFAC_CAP_2022.txt"
  if table_file_name != custom_table_file_name:
    table_file_name = os.path.join(olx.BaseDir(), "etc", "ED", table_file_name)

  sfac_toks = []
  sfacs = read_SFAC_table(table_file_name)
  if not force:
    elms = elms.difference(sfac_elms)
  if elms or force:
    print("Updating SFAC using: %s" %table_file_name)
  for elm in elms:
    sfac = sfacs.get(elm, None)
    elmt = None
    if sfac is None:
      if '+' in elm:
        elmt = elm.split('+')[0]
      elif '-' in elm:
        elmt = elm.split('-')[0]
      else:
        print("Failed to locate SFAC for " + elm)
        continue
      sfac = sfacs.get(elmt, None)
    if sfac is None:
      print("Failed to locate SFAC for " + elm)
    else:
      if elmt is None:
        sfac_toks.append(sfac)
      else:
        sf = [sfac[0]]
        sf.append(elm[0].upper() + elm[1:])
        sf.extend(sfac[2:])
        sfac_toks.append(sf)

  for st in sfac_toks:
    olx.AddIns(*st)

OV.registerFunction(generate_ED_SFAC, False, "sfac")

def generate_DISP_all(table_name_, wavelength=None):
  from cctbx.eltbx.chemical_elements import proper_caps_list
  elements = proper_caps_list()
  table_name = table_name_.lower()
  if not wavelength:
    wavelength = olx.xf.exptl.Radiation()
  wavelength = float(wavelength)
  if "sasaki" == table_name:
    from cctbx.eltbx import sasaki
    tables = sasaki
  elif "henke" == table_name:
    from cctbx.eltbx import henke
    tables = henke
  elif "brennan" == table_name:
    from brennan import brennan
    tables = brennan()
  else:
    raise Exception("Invalid table name")
  with open("disp.lst",'w') as file:
    for e in elements:
      e = str(e)
      try:
        table = tables.table(e)
        f = table.at_angstrom(wavelength)
        file.write("%-4s %8.4f %8.4f\n" %(e, f.fp(), f.fdp()))
      except Exception as e:
        pass

OV.registerFunction(generate_DISP_all, False, "sfac")

def set_ED_tables(tables_name):
  OV.SetParam('snum.smtbx.electron_table_name', tables_name)
  from cctbx_olex_adapter import generate_ED_SFAC
  generate_ED_SFAC(force=True)
  ref = "Custom"
  if tables_name == 'Peng-1999':
    ref = "Peng, L.M. (1999) Micron 30, 625-648"
  elif tables_name == 'UCLA-2022':
    ref = "UCLA (2022) https://srv.mbi.ucla.edu/faes/data"
  elif tables_name == 'CAP-2022':
    ref = "CAP prior to 43.51a"
  OV.set_cif_item('_diffrn_oxdiff_scatteringfactors_ed', ref)
OV.registerFunction(set_ED_tables, False, "sfac")

# The last table read, as (key, contribution, uncovered). A refinement, the map
# that follows it and every reflection statistic each ask for the same file, and
# reading one costs time and memory proportional to its size. Only one is kept:
# tables are large, and it is the file just used that gets asked for again.
_cached_table = [None, None, []]


def _table_cache_key(xray_structure, table_file_name):
  """ What has to match for a table already read to be usable again.

  Everything the table is built from has to be in here, because a stale table
  is not a slow answer but a wrong one: the columns would be put on the wrong
  atoms and every number downstream would look perfectly plausible. So the key
  covers the file, and each thing build() consumes --

    - the element and the part of every scatterer, in order, which is what the
      entries are matched on;
    - the labels too, which nothing matches on but which catch an edit the
      rest would miss;
    - the cell, which the matching measures distances in;
    - the space group and with it the anomalous flag, which the reflection
      lookup is built from.

  Coordinates are left out on purpose: they move every cycle, and a structure
  that has refined still wants the same table. That is the one thing here
  allowed to change.
  """
  stat = os.stat(table_file_name)
  scatterers = xray_structure.scatterers()
  space_group = xray_structure.space_group()
  return (os.path.normcase(os.path.abspath(table_file_name)),
          stat.st_mtime_ns, stat.st_size,
          tuple((sc.label, sc.scattering_type, sc.get_part())
                for sc in scatterers),
          tuple(xray_structure.unit_cell().parameters()),
          str(space_group.type().hall_symbol()),
          bool(space_group.is_origin_centric()))


# The file state (path, mtime, size) whose provenance was last reported on.
# Hashing a table is proportional to its size and tables reach gigabytes, so the
# question is asked once per version of a file rather than once per use.
_table_provenance_checked = [None]


def _table_name_for_log(table_file_name):
  """ The table's file name as it can be printed wherever the log is going.

  Inside Olex2 a print is handed to olex.post as str and nothing here encodes
  it, but a headless run writes to a real stream, and one in a single-byte
  code page raises on a name it cannot spell -- a folder named in Chinese on a
  Western Windows. A warning about a table must not be what stops a refinement,
  so the name is made spellable and the unspellable characters escaped.
  """
  import sys
  name = os.path.basename(table_file_name)
  encoding = getattr(sys.stdout, 'encoding', None)
  if encoding:
    try:
      name.encode(encoding)
    except (UnicodeEncodeError, LookupError):
      name = name.encode(encoding, 'backslashreplace').decode(encoding)
  return name


def check_table_readable(table_file_name):
  """ Read the table's scatterer block, and nothing else, to find out whether
  the table can be framed at all.

  The reader downstream cannot report this. An id block read at the wrong record
  width -- the marker named an 8-byte record before 29 July 2026 and a 16-byte
  one after -- is not rejected, it is misframed, and what comes back is a table
  matching no atom rather than an error. That reads as a modelling problem,
  which is how it was reported to us. One row per atom is affordable in front of
  every use, so it is checked here, where every use passes.
  """
  from tsc_scatterer_resync import read_scatterers, ScattererResolutionError
  try:
    return read_scatterers(table_file_name)
  except ScattererResolutionError:
    raise
  except (OSError, ValueError, IndexError, UnicodeDecodeError) as error:
    raise ScattererResolutionError(
      "%s cannot be read as a scattering table: %s" % (
        _table_name_for_log(table_file_name), error))


def _report_table_provenance(table_file_name):
  """ Say, in the log, when the table about to be read is not the one the model
  recorded, or came from somewhere the model does not know.

  A refinement asks this itself and stops on the answer. Everything else that
  reads a table asked nothing, and a map is where that matters most: a table
  belonging to another model draws residual density which somebody then models
  as an atom. Here it warns rather than refuses - a map is a diagnostic, and it
  is the refinement that must not proceed.
  """
  try:
    from variableFunctions import nsa2_get_param
    from NoSpherA2.utilities import nsa2_validate_tsc_file_integrity,       nsa2_check_tsc_origin_known
    current = str(nsa2_get_param('file') or '').strip()
    if not current or os.path.basename(current) != os.path.basename(table_file_name):
      return
    stat = os.stat(table_file_name)
    state = (os.path.normcase(os.path.abspath(table_file_name)),
             stat.st_mtime_ns, stat.st_size)
    if _table_provenance_checked[0] == state:
      return
    _table_provenance_checked[0] = state
    # acknowledge=False: a mismatch is forgiven by being seen once, and that one
    # warning belongs to the refinement, which is what offers to proceed on it
    is_valid, stored_hash, current_hash, reason =       nsa2_validate_tsc_file_integrity(acknowledge=False)
    if not is_valid:
      if reason == 'mismatch':
        print("WARNING: %s does not match the hash stored with this structure"
              " (%s... on disk, %s... recorded)." % (
                _table_name_for_log(table_file_name), current_hash[:16],
                stored_hash[:16]))
        print("  It was replaced, restored or written for another model, so what"
              " is drawn from it may not belong to this structure.")
      else:
        print("WARNING: the scattering table could not be validated: %s" % reason)
    origin_known, origin = nsa2_check_tsc_origin_known()
    if not origin_known:
      print("WARNING: the origin of %s is %s - nothing records how it was"
            " calculated." % (_table_name_for_log(table_file_name),
                              origin if origin else '(empty)'))
    _report_table_fingerprint(table_file_name)
  except Exception as error:
    # provenance is a report, not a gate: a structure carrying no NoSpherA2
    # metadata must still be able to draw a map
    print("Note: could not check the provenance of the scattering table: %s" % error)


def _report_table_fingerprint(table_file_name):
  """ Say when the table was computed for another cell, space group or hkl
  file than the ones now loaded. The header records them at calculation
  time; a table written before that carries nothing and passes in silence.
  Warn, never refuse -- a transformed cell that still resolves every index
  runs without any other sign.
  """
  from NoSpherA2.utilities import nsa2_read_settings_header, nsa2_model_fingerprint, \
    nsa2_hydrogen_model_difference
  recorded = nsa2_read_settings_header(table_file_name) or {}
  now = nsa2_model_fingerprint()
  name = _table_name_for_log(table_file_name)
  cell = recorded.get('CELL')
  if cell and any(abs(float(a) - float(b)) > 1e-3 for a, b in zip(cell.split(), now.get('cell', '').split())):
    print("WARNING: %s was computed for cell %s, the loaded cell is %s."
          % (name, cell, now.get('cell')))
  hall = recorded.get('HALL')
  if hall and now.get('hall') and hall.split() != str(now['hall']).split():
    print("WARNING: %s was computed in space group %s, the loaded one is %s."
          % (name, hall, now['hall']))
  wl = recorded.get('WAVELENGTH')
  if wl and now.get('wavelength') and abs(float(wl) - float(now['wavelength'])) > 1e-4:
    # the table itself is wavelength-free unless it was made for electrons (Mott-Bethe); still worth a word
    print("WARNING: %s was computed for wavelength %s, the loaded one is %s"
          " (an electron table is not an X-ray one)." % (name, wl, now['wavelength']))
  hkl_hash = recorded.get('HKL_SHA256')
  if hkl_hash and now.get('hkl_sha256') and hkl_hash != now['hkl_sha256']:
    print("WARNING: %s was computed for reflection file %s, which has changed"
          " since (now %s); recalculate the table."
          % (name, recorded.get('HKL'), now.get('hkl')))
  h_diff = nsa2_hydrogen_model_difference(recorded.get('H_MODEL'), now.get('h_model'))
  if h_diff:
    print("WARNING: %s was computed for another hydrogen model: %s." % (name, h_diff))


def _wanted_indices(crystal_symmetry):
  """ The Miller indices any use of the table could ask for, or None to load all.

  A .tscb is generated over the index BOX of the reflection file so that SHEL and
  OMIT cannot invalidate it, and a box holds far more than the measurement inside
  it -- 958,467 rows against 72,347 measured reflections for 1IEE.

  What is reachable is NOT those 72,347. resolve_rows() in table_based.h walks
  h * R for every rotation of the space group, so the rows a refinement can ask
  for are the full ORBIT of each measured reflection, plus Friedel mates. For
  1IEE in P 4(3) 2(1) 2 that is 551,943 rows of 958,467, and the table drops from
  47.98 GB resident to 27.69 GB. Filtering to +-h alone keeps 7.5% and looks far
  better, but it drops rows the refinement needs and the first cycle asserts.

  The orbit expansion is done inside the reader, which has the space group; this
  hands over the measured indices only.

  This keys on the whole reflection FILE, not on the reflections a particular
  refinement is using. SHEL and OMIT only ever REMOVE reflections, so anything
  they leave is already in here and releasing a SHEL later cannot ask for a row
  that was dropped; maps and statistics work from the same data.
  """
  # ON for a table NoSpherA2 generated, which is the case this exists for: those
  # are written over the index BOX of the reflection file so that SHEL and OMIT
  # cannot invalidate them, and a box holds far more than the measurement inside
  # it. A table from anywhere else may have been built to fit its own reflection
  # list exactly, in which case there is nothing to drop and no reason to risk it.
  #
  # OLEX2_TSC_NO_FILTER forces it off, OLEX2_TSC_FILTER forces it on, for
  # comparing the two readers with a single binary.
  if os.environ.get('OLEX2_TSC_NO_FILTER'):
    return None
  if not os.environ.get('OLEX2_TSC_FILTER'):
    from variableFunctions import nsa2_get_param
    source = str(nsa2_get_param('source', '') or '').strip()
    if not source:
      # not a NoSpherA2 table: leave it alone
      return None

  # TWINNING STANDS THE FILTER DOWN.
  #
  # A twinned refinement computes Fc once per twin component, and each component
  # carries its OWN Miller index -- the twin-law image of the measured one, see
  # cctbx::xray::observations::index_twin_component. That index goes through
  # get_full() into resolve_rows(), which then needs its whole space-group orbit
  # as well. None of those indices are in the reflection file, so keeping only
  # what the file lists would drop them and the first cycle would assert exactly
  # as an unclosed orbit does.
  #
  # Expanding over the twin laws too is the right fix and belongs beside the
  # orbit expansion in the reader. Until that exists and has been tested against
  # a twinned structure, a twinned refinement loads every row, as it always did.
  try:
    import olexex
    model = olexex.OlexRefinementModel().model
    if model.get('twin') is not None:
      print("Twinned refinement: loading the whole table, the row filter does"
            " not know the twin-law images yet.")
      return None
  except Exception:
    # cannot tell -- assume twinned, which is the safe direction
    return None
  try:
    from cctbx.array_family import flex
    hkl_src = olx.HKLSrc()
    if not hkl_src or not os.path.exists(hkl_src):
      return None
    wanted = flex.miller_index()
    if hkl_src.lower().endswith(".hklm"):
      # (0,0,0,m) is an ordinary satellite there, not the end of the file; the refinement sees the m = 0 rows
      import hklm_util
      h, m, _, _ = hklm_util.read_hklm(hkl_src)
      for hh in h[m == 0].tolist():
        wanted.append(tuple(hh))
    else:
      with open(hkl_src) as f:
        for line in f:
          if len(line) < 12:
            continue
          try:
            h = (int(line[0:4]), int(line[4:8]), int(line[8:12]))
          except ValueError:
            continue
          if h == (0, 0, 0):
            break
          wanted.append(h)
    if wanted.size() == 0:
      return None
    # the solvent mask's set completion asks for the unmeasured indices inside the
    # data's d_min as well (1EJG asserted on (75,2,-5)), so keep the complete set too
    from cctbx import miller
    wanted.extend(miller.set(crystal_symmetry, wanted, anomalous_flag=False)
                  .complete_set().indices())
    return wanted
  except Exception as e:
    # never let this stop a refinement: with no filter the table loads whole,
    # which is what it always did
    print("Could not work out which reflections to keep from the table (%s);"
          " loading every row." % e)
    return None


def get_table_contribution(xray_structure, table_file_name):
  """ The tabulated table for this structure, read afresh only if it has to be.
  """
  from smtbx.structure_factors import direct
  check_table_readable(table_file_name)
  _report_table_provenance(table_file_name)
  from cctbx.array_family import flex
  wanted = _wanted_indices(xray_structure.crystal_symmetry())
  try:
    key = _table_cache_key(xray_structure, table_file_name)
  except OSError:
    key = None
  if key is not None:
    # the filter is part of what the cached table IS: one read for a given
    # reflection file must not be handed to a session that loaded another, or
    # get() would assert on a row that had been skipped
    key = key + (wanted.size() if wanted is not None else -1,)
  if key is not None and _cached_table[0] == key:
    return _cached_table[1]
  # a table need not name every atom in the model. Rather than refuse it, the
  # atoms it misses get ordinary spherical form factors -- which is a weaker
  # model for those atoms, so it is reported rather than done quietly.
  build = direct.ext.table_based_scatterer_contribution.build_with_fallback
  args = (xray_structure.unit_cell(),
          xray_structure.scatterers(),
          table_file_name,
          xray_structure.space_group(),
          not xray_structure.space_group().is_origin_centric(),
          xray_structure.scattering_type_registry())
  try:
    contribution = build(*(args + (wanted if wanted is not None else flex.miller_index(),)))
  except TypeError as e:
    # a cctbx without the row filter (cctbx b7246a7da6, Aachen branch only so far)
    # rejects the extra argument; it then loads the whole table, as it always did
    if type(e).__name__ != 'ArgumentError':
      raise
    contribution = build(*args)
  scatterers = xray_structure.scatterers()
  fallback = [scatterers[i].label
              for i in contribution.scatterers_not_in_table()]
  try:
    # the other direction: records naming no atom of this model mean the table was made for
    # another model (renamed/moved atoms), even when every atom found some record
    extra = list(contribution.records_not_in_structure())
  except Exception:
    extra = []
  if extra:
    print("WARNING: %s holds %d record(s) that match no atom of this model (e.g. %s):"
          " it was made for a different model (atoms renamed, deleted or moved);"
          " re-sync the table's labels or regenerate it." % (
            os.path.basename(table_file_name), len(extra), ", ".join(extra[:5])))
  if fallback:
    _report_table_fallback(table_file_name, fallback, scatterers.size())
    # Not cached. The spherical half of a partially tabulated contribution
    # reads the scatterers as it goes, so that fp, fdp and the rest follow the
    # refinement -- which means it is tied to the scatterer array it was built
    # from. A later refinement builds a new one, and reusing this would quietly
    # serve values from the previous structure. Re-reading the file each time
    # is the cost of that, and a table which does not cover the model is the
    # exceptional case.
    key = None
  # replace rather than accumulate: holding two tables at once is costly
  _cached_table[0], _cached_table[1], _cached_table[2] = \
    key, contribution, fallback
  return contribution


def _report_table_fallback(table_file_name, fallback, n_scatterers):
  """ Say, in the log, which atoms the table did not cover. """
  print("")
  olx.Echo("WARNING: %s covers %d of %d atoms; the others get spherical scattering"
           " factors." % (_table_name_for_log(table_file_name),
                          n_scatterers - len(fallback), n_scatterers), m="error")
  for i in range(0, len(fallback), 10):
    print("    " + " ".join(fallback[i:i + 10]))
  print("  Atoms moved onto a symmetry image (move, compaq, inv) are rotated"
        " along at the next refinement with this table; for anything else,"
        " re-run NoSpherA2 over the whole model to tabulate them all.")
  print("")


def note_table_not_used():
  """ This refinement used no table: drop the one held.

  The cache is meant to survive a refinement, because the map and the
  statistics that follow one ask for the same file again. A refinement that
  consults no table at all is the other thing entirely -- the model has been
  switched back to spherical scattering factors, and nothing after it is going
  to want that table either, so holding it costs memory for nothing.

  This also clears the coverage report, which is what stops the atoms a
  previous table failed to cover from being named again after a refinement
  that never looked at one.
  """
  forget_cached_table()


def get_table_fallback_atoms():
  """ The atoms the table last read did not cover, by label.

  Empty when the table covered the whole model, which is the normal case, and
  empty when no table is held at all.
  """
  return list(_cached_table[2])


def forget_cached_table():
  """ Drop the cached table, freeing it.

  Nothing needs to call this for correctness -- a table that no longer suits
  the structure is not reused, it is replaced. It is here for memory: the one
  table held stays until another is read.
  """
  had = _cached_table[0] is not None
  _cached_table[0], _cached_table[1], _cached_table[2] = None, None, []
  return had
OV.registerFunction(forget_cached_table, False, "sfac")


def with_dispersion_radial(xray_structure, one_h_function):
  """ The F(calc) function with the refined radial f'/f'' falloff, if any.

  A refinement builds its own linearisation with the correction in it. Every
  other F(calc) -- residual maps, the fractal plot, Hooft, the statistics --
  comes through here, and without this would use the constant f'/f''.
  None means the spherical IAM; a table-based one is rebuilt on its own table.
  Anything else (already corrected, wrapped, ED) is handed back untouched.
  """
  if not OV.GetParam('user.refinement.dispradial', False):
    return one_h_function
  if one_h_function is None:
    contribution = None
  elif getattr(one_h_function, 'disp_correction', 0) is None:
    xray_structure = one_h_function.xray_structure
    contribution = one_h_function.scatterer_contribution
  else:
    return one_h_function
  try:
    from DispRadial.disp_radial import build_correction
    dc = build_correction(xray_structure, log=False)
  except Exception as e:
    print('DispRadial: F(calc) left uncorrected, %s' % e)
    return one_h_function
  if dc is None:
    return one_h_function
  from smtbx.structure_factors import direct
  return direct.f_calc_modulus_squared(xray_structure,
    scatterer_contribution=contribution, disp_correction=dc)

def get_one_h_function(xray_structure, table_file_name):
  from smtbx.structure_factors import direct
  from smtbx_refinement_least_squares_ext import f_calc_function_default
  try:
    return f_calc_function_default(with_dispersion_radial(xray_structure,
      direct.f_calc_modulus_squared(
        xray_structure, scatterer_contribution=get_table_contribution(
          xray_structure, table_file_name))))
  except Exception as e:
    e_str = str(e)
    if "stoks.size() == scatterer" in e_str:
      print("Number of atoms in model and table are not matching!")
    elif "Error during building of normal equations using OpenMP" in e_str:
      print("OpenMP Error during Normal Equation build-up, likely missing reflection in .tsc file")
    raise e

def fdp_to_mu(element, fdp, wavelength=None):
  from brennan import  brennan
  tables = brennan()
  if not wavelength:
    wavelength = olx.xf.exptl.Radiation()
  wavelength = float(wavelength)
  return tables.convert_fdp_to_mu(wavelength, float(fdp), element)
OV.registerFunction(fdp_to_mu, False, "disp")

def calculate_brennan_mu():
  from brennan import  brennan
  tables = brennan()
  formula = olx.xf.GetFormula('list')
  wavelength = float(olx.xf.exptl.Radiation())
  mu = 0
  for ec in formula.split(','):
    e,c = ec.split(':')
    mu += tables.get_mu_at_angstrom(wavelength, e) * float(c)
  return mu * float(olx.xf.au.GetZprime())/ (10*float(olx.xf.au.GetAUVolume()))
OV.registerFunction(calculate_brennan_mu, False, "disp")




class _fc_store(object):
  """ The last few spherical-atom Fc arrays, kept for the model they were
  computed for.

  The same F(calc) of the same model is asked for several times: by the solvent
  mask before a refinement, by the residual maps, the fcf and the statistics
  after it, and by the mask again at the start of the next run if the model
  has not been touched in between. Each is a direct summation over reflections
  x atoms x symmetry operations, which for a few hundred atoms is the largest
  single cost of the mask stage (measured at 0.66 s for 300 atoms and 27,000
  reflections).

  Exact, never approximate: an array is reused only for a model identical in
  every parameter that enters the direct sum - cell, symmetry, every
  scatterer's type, site, ADP, occupancy, f' and f'', and the form factors of
  the scattering type registry - and only for reflections it actually holds.
  The values handed out are the ones that were computed, so a hit changes no
  number anywhere; reflections not yet held are computed and added. Anything this does not fingerprint is simply not cached:
  table-based (NoSpherA2) and radially corrected Fc, which go through
  one_h_function, twinned sets, and anharmonic ADPs.

  That is for direct. With fft (only the solvent mask asks for it, always for
  the same set), a request for a subset of a held set is served from that set,
  whose FFT grid can be finer, so it can differ from a fresh FFT on the subset
  at the 1e-6 level (measured 0 to 3.8e-6). A missing reflection makes fft
  recompute the whole set.
  """

  max_entries = 2

  def __init__(self):
    self.entries = []   # (key, f_calc), most recent first
    self.hits = 0
    self.misses = 0

  @staticmethod
  def key(xs, space_group, anomalous_flag, algorithm):
    sc = xs.scatterers()
    for s in sc:
      if getattr(s, 'anharmonic_adp', None) is not None:
        return None
    reg = xs.scattering_type_registry()
    gaussians = reg.unique_gaussians_as_list()
    form_factors = []
    for t, i in sorted(reg.type_index_pairs_as_dict().items()):
      g = gaussians[i]
      if g is None:
        form_factors.append((t, None))
      else:
        form_factors.append((t, tuple(g.array_of_a()), tuple(g.array_of_b()),
                             g.c()))
    return (algorithm,
            tuple(xs.unit_cell().parameters()),
            xs.space_group().type().hall_symbol(),
            space_group.type().hall_symbol(),
            bool(anomalous_flag),
            tuple(sc.extract_labels()),
            tuple(sc.extract_scattering_types()),
            tuple(xs.sites_frac().as_double()),
            tuple(sc.extract_use_u_aniso()),
            tuple(sc.extract_u_iso()),
            tuple(sc.extract_u_star().as_double()),
            tuple(sc.extract_occupancies()),
            tuple(sc.extract_fps()),
            tuple(sc.extract_fdps()),
            tuple(form_factors))

  def f_calc(self, xs, miller_set, algorithm):
    """ Fc for miller_set, computing only the reflections not already held
    for this model. Each reflection's Fc is an independent sum, so computing
    it alone or among others gives the same number. For direct only: fft is
    not per reflection, see the class docstring.
    """
    def compute(ms):
      return f_calc_from_scatterers(ms, xs, algorithm)
    try:
      k = self.key(xs, miller_set.space_group(), miller_set.anomalous_flag(),
                   algorithm)
    except Exception:
      k = None
    if k is None:
      return compute(miller_set)
    held = None
    for key, fc in self.entries:
      if key == k:
        held = fc
        break
    if held is None:
      self.misses += 1
      fc = compute(miller_set)
      self._put(k, fc)
      return fc
    match = miller.match_indices(held.indices(), miller_set.indices())
    missing = match.singles(1)
    if missing.size():
      # the FFT algorithm is not per reflection, so only direct is completed
      if algorithm != "direct":
        self.misses += 1
        fc = compute(miller_set)
        self._put(k, fc)
        return fc
      extra = compute(miller_set.select(missing))
      held = held.concatenate(extra)
      self._put(k, held)
      match = miller.match_indices(held.indices(), miller_set.indices())
    pairs = match.pairs()
    data = flex.complex_double(miller_set.size())
    data.set_selected(pairs.column(1), held.data().select(pairs.column(0)))
    self.hits += 1
    return miller_set.array(data=data)

  def _put(self, k, fc):
    # a copy: the array handed out on a miss belongs to the caller, who may
    # scale it in place
    fc = fc.deep_copy()
    self.entries = [(k, fc)] + [e for e in self.entries if e[0] != k]
    del self.entries[self.max_entries:]

  def clear(self):
    self.entries = []

fc_store = _fc_store()
