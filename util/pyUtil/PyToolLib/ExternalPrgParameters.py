import os, sys, importlib.util
import olx
import olex
import olex_core
from olexFunctions import OV
import phil_interface
import References
import libtbx.utils

from method_imp import *

global RPD
RPD = {}
global SPD
SPD = {}
global managed_references
managed_references = set()

class ExternalProgramDictionary(object):
  def __init__(self):
    self.programs = {}
    self.counter = 0

  def addProgram(self, program):
    program.order = self.counter
    self.programs.setdefault(program.name, program)
    self.counter += 1

  def __contains__(self, name):
    if type(name) == str:
      return name in self.programs
    else:
      return name in list(self.programs.values())

  def __iter__(self):
    return iter(self.programs.values())


class Program(object):
  def __init__(self, name, program_type, author, references,
               execs=None,
               versions=None, phil_entry_name=None):
    """references: keys of the papers to cite, in etc/CIF/references.bib"""
    self.name = name
    self.program_type = program_type
    self.author = author
    self.references = tuple(references)
    self.execs = execs
    self.versions = versions
    self.methods = {}
    self.counter = 0
    self.phil_entry_name = phil_entry_name

  @property
  def reference(self):
    """the papers as CIF text, ';'-separated"""
    return ";\n".join(References.cif(k) for k in self.references)

  @property
  def brief_reference(self):
    """'Sheldrick, 2015'; several papers '; '-separated"""
    return "; ".join(References.brief(k) for k in self.references)

  def __contains__(self, name):
    if type(name) == str:
      return name in self.methods
    else:
      return name in list(self.methods.values())

  def __iter__(self):
    return iter(self.methods.values())

  def addMethod(self, method):
    method.order = self.counter
    self.methods.setdefault(method.name, method)
    self.counter += 1

def defineExternalPrograms():
  # define solution methods
  direct_methods = Method_shelx_direct_methods(direct_methods_phil)
  patterson = Method_shelx_solution(patterson_phil)
  xt_intrinsic_phasing = Method_shelxt(shelxt_phil_str)
  texp = Method_shelx_solution(texp_phil)
  dual_space = Method_shelxd(dual_space_phil)
  charge_flipping = Method_cctbx_ChargeFlip(charge_flipping_phil)
  # The multi-attempt pipeline is its own method rather than a mode of
  # `Charge Flipping`, so that method keeps behaving exactly as it always has
  # for existing users, scripts and the other developers' workflows. Opt-in
  # (user.solution.flint) until the smtbx.ab_initio modules it runs on
  # are in every shipped cctbx. Probe multi_trial, not the package: a master
  # cctbx has smtbx.ab_initio (charge_flipping) but none of FLINT's modules.
  flint = None
  if OV.GetParam('user.solution.flint', False):
    try:
      import smtbx.ab_initio.multi_trial  # noqa: F401
      flint = Method_cctbx_Flint(flint_phil)
    except ImportError:
      print("user.solution.flint is set but this cctbx has no "
            "smtbx.ab_initio.multi_trial; FLINT needs a newer cctbx, "
            "Charge Flipping still works")
  superflip_cf = Method_Superflip(superflip_cf_phil)

  # define refinement methods
  least_squares = Method_shelx_refinement(get_LS_phil())
  cgls = Method_shelx_refinement(get_CGLS_phil())
  gauss_newton = Method_cctbx_refinement(gauss_newton_phil)
  levenberg_marquardt = Method_cctbx_refinement(levenberg_marquardt_phil)
  conjugate_gradient = Method_cctbx_refinement(conjugate_gradient_phil)
  lbfgsb = Method_cctbx_refinement(lbfgsb_phil)
  newton_cg = Method_cctbx_refinement(newton_cg_phil)
  slsqp = Method_cctbx_refinement(slsqp_phil)
  cgls_j = Method_cctbx_refinement(cgls_j_phil)
  gn_km = Method_cctbx_refinement(gn_km_phil)
  mlf = Method_cctbx_refinement(mlf_phil)
  mli = Method_cctbx_refinement(mli_phil)

  # define solution programs

  ShelXS = Program(
    name='ShelXS',
    program_type='solution',
    author="G.M.Sheldrick",
    references=('shelx-history',),
    execs=["shelxs.exe", "shelxs"],
    phil_entry_name="ShelXS")
  ShelXS97 = Program(
    name='ShelXS-1997',
    program_type='solution',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["shelxs97.exe", "shelxs97"])
  ShelXS86 = Program(
    name='ShelXS-1986',
    program_type='solution',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["shelxs86.exe", "shelxs86"])
  XS = Program(
    name='XS',
    program_type='solution',
    author="G.M.Sheldrick/Bruker",
    references=ShelXS.references,
    execs=["xs.exe", "xs"],
    phil_entry_name="XS")
  XT = Program(
    name='XT',
    program_type='solution',
    author="G.M.Sheldrick/Bruker",
    references=('shelxt',),
    execs=["xt.exe", "xt"],
    phil_entry_name="XT")
  ShelXT = Program(
    name='ShelXT',
    program_type='solution',
    author="G.M.Sheldrick",
    references=XT.references,
    execs=["shelxt.exe", "shelxt"],
    phil_entry_name="ShelXT")
  ShelXD = Program(
    name='ShelXD',
    program_type='solution',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["shelxd.exe", "shelxd"],
    phil_entry_name="ShelXD")
  ShelXD97 = Program(
    name='ShelXD-1997',
    program_type='solution',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["shelxd97.exe", "shelxd97"])
  XM = Program(
    name='XM',
    program_type='solution',
    author="G.M.Sheldrick/Bruker",
    references=ShelXS.references,
    execs=["xm.exe", "xm"],
    phil_entry_name="XM")
  smtbx_solve = Program(
    name='olex2.solve',
    program_type='solution',
    author="Luc Bourhis et al",
    references=('olex2-dissected',),
    )

  SIR97 = Program(
    name='SIR97',
    program_type='solution',
    author="Maria C. Burla, Rocco Caliandro, Mercedes Camalli, Benedetta Carrozzini,"+
        "Giovanni Luca Cascarano, Liberato De Caro, Carmelo Giacovazzo, Giampiero Polidori,"+
        "Dritan Siliqi, Riccardo Spagna",
    references=('sir97',),
    versions = '97',
    execs=["sir97.exe", "sir97"])

  SIRs = [SIR97]
  # each version its own paper; SIR2008 is part of IL MILIONE, SIR2019 has none in the list yet
  sir_papers = {'2002': 'sir2002', '2004': 'sir2004', '2008': 'il-milione',
                '2011': 'sir2011', '2014': 'sir2014', '2019': 'il-milione'}
  for year in ('2002', '2004', '2008', '2011', '2014', '2019'):
    SIR_year = Program(
      name='SIR%s' %year,
      program_type='solution',
      author=SIR97.author,
      references=(sir_papers[year],),
      versions = year,
      execs=["sir%s.exe" %year, "sir%s" %year])
    SIRs.append(SIR_year)
  Superflip = Program(
    name='Superflip',
    program_type='solution',
    author="A van der Lee, C.Dumas & L. Palatinus",
    references=('superflip', 'superflip-symmetry', 'edma'),
    versions='260711',
    execs=["superflip.exe", "superflip"])

  ShelXS.addMethod(direct_methods)
  ShelXS.addMethod(patterson)
  ShelXS.addMethod(texp)
  ShelXS97.addMethod(direct_methods)
  ShelXS97.addMethod(patterson)
  ShelXS97.addMethod(texp)
  ShelXS86.addMethod(direct_methods)
  ShelXS86.addMethod(patterson)
  ShelXS86.addMethod(texp)
  XS.addMethod(direct_methods)
  XS.addMethod(patterson)
  XS.addMethod(texp)
  XT.addMethod(xt_intrinsic_phasing)
  ShelXT.addMethod(xt_intrinsic_phasing)
  ShelXD.addMethod(dual_space)
  ShelXD97.addMethod(dual_space)
  XM.addMethod(dual_space)
  # Order decides what the GUI lists first, and `charge_flipping` stays first
  # so the default is unchanged. Swap these two lines to make FLINT the
  # default once it has been exercised on real work.
  smtbx_solve.addMethod(charge_flipping)
  if flint is not None:
    smtbx_solve.addMethod(flint)
  for sir in SIRs:
    sir_dm = Method_SIR(sir_dm_phil)
    sir_patt = Method_SIR(sir_patt_phil)
    sir.addMethod(sir_dm)
    sir.addMethod(sir_patt)
  Superflip.addMethod(superflip_cf)

  # define refinement programs
  ShelXL = Program(
    name='ShelXL',
    program_type='refinement',
    author="G.M.Sheldrick",
    references=('shelxl',),
    execs=["shelxl.exe", "shelxl"],
    phil_entry_name="ShelXL")
  ShelXL97 = Program(
    name='ShelXL-1997',
    program_type='refinement',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["shelxl97.exe", "shelxl97"],
    phil_entry_name="ShelXL97")
  XL = Program(
    name='XL',
    program_type='refinement',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["xl.exe", "xl"],
    phil_entry_name="ShelXL97")
  XLMP = Program(
    name='XLMP',
    program_type='refinement',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["xlmp.exe", "xlmp"],
    phil_entry_name="XLMP")
  ShelXH97 = Program(
    name='ShelXH-1997',
    program_type='refinement',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["shelxh.exe", "shelxh"],
    phil_entry_name="ShelXL97")
  XH = Program(
    name='XH',
    program_type='refinement',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["xh.exe", "xh"],
    phil_entry_name="ShelXL97")
  ShelXL_ifc = Program(
    name='ShelXL_ifc',
    program_type='refinement',
    author="G.M.Sheldrick",
    references=ShelXS.references,
    execs=["shelxl_ifc"],
    phil_entry_name="ShelXL97")
  smtbx_refine = Program(
    name='olex2.refine',
    program_type='refinement',
    author="L.J. Bourhis, O.V. Dolomanov, R.J. Gildea",
    references=smtbx_solve.references,
    phil_entry_name="cctbx"
  )
  #tonto_refine = Program(
  #  name='Tonto',
  #  program_type='refinement',
  #  author="D. Jayatilaka and D. J. Grimwood",
  #  reference="D. Jayatilaka and D. J. Grimwood (2003). Computational Science - ICCS, 4, 142-151",
  #  brief_reference="Jayatilaka & Grimwood, 2003",
  #  execs=["hart.exe", "hart"],
  #)

  RPD = ExternalProgramDictionary()
  for prg in (ShelXL, ShelXL97, XL, XLMP, ShelXH97, XH, ShelXL_ifc):
    prg.addMethod(least_squares)
    prg.addMethod(cgls)
    RPD.addProgram(prg)

  smtbx_refine.addMethod(gauss_newton)
  smtbx_refine.addMethod(levenberg_marquardt)
  smtbx_refine.addMethod(conjugate_gradient)
  smtbx_refine.addMethod(lbfgsb)
  smtbx_refine.addMethod(newton_cg)
  smtbx_refine.addMethod(slsqp)
  smtbx_refine.addMethod(cgls_j)
  # guru (or debug) mode only, and only with a cctbx that has the class
  if ((OV.IsDebugging() or OV.GetParam('user.NoSpherA2.guru_mode') == True)
      and importlib.util.find_spec('smtbx.refinement.kept_matrix')):
    smtbx_refine.addMethod(gn_km)
  smtbx_refine.addMethod(mlf)
  smtbx_refine.addMethod(mli)
  RPD.addProgram(smtbx_refine)

  #tonto_refine.addMethod(Method_tonto_HAR(tonto_HAR_phil))
  #RPD.addProgram(tonto_refine)
  #HP don't add tonto_refine for the moment; it's not working as it stands


  SPD = ExternalProgramDictionary()
  for prg in (ShelXS, ShelXS97, ShelXS86, XS, XT, ShelXT, ShelXD, ShelXD97, XM,
              smtbx_solve, *SIRs, Superflip, phai_program()):
    if prg is not None:
      SPD.addProgram(prg)

  return SPD, RPD


def phai_program():
  """PhAI phasing + FLINT interpretation, only in guru (or debug) mode and when
  the PhAI plugin's packages and FLINT's cctbx modules import"""
  if not (OV.IsDebugging() or OV.GetParam('user.NoSpherA2.guru_mode') == True):
    return None
  try:
    import phai_exchange, cryst_types  # noqa: F401
    import smtbx.ab_initio.multi_trial  # noqa: F401
  except Exception:
    return None
  prg = Program(name='PhAI', program_type='solution',
    author="PhAI (AI for crystallography) + FLINT",
    references=('phai', 'olex2-dissected'))
  prg.addMethod(Method_cctbx_PhAI(phai_phil))
  return prg


def add_phai_if_installed():
  """picks the PhAI plugin up after it was installed into a running Olex2"""
  import importlib.util, olexex
  if not SPD or 'PhAI' in SPD:
    return False
  # cheap enough per Solve-tab refresh: path finders re-list a dir on mtime change
  if importlib.util.find_spec('phai_exchange') is None:
    return False
  prg = phai_program()
  if prg is None:
    return False
  SPD.addProgram(prg)
  olexex.available_solution_programs = None
  print("PhAI found: added to the solution programs")
  return True
OV.registerFunction(add_phai_if_installed, False, 'programs')


  #{'name':'SHEL', 'values':['dmax:', 'dmin:0']},
  #{'name':'PATS', 'values':['+np or -dis:100', 'npt:', 'nf:5']},
  #{'name':'GROP', 'values':['nor:99', 'E<sub>g</sub>:1.5', 'd<sub>g</sub>:1.2', 'ntr:99']},
  #{'name':'PSMF', 'values':['pres:3.0', 'psfac:0.34']},
  #{'name':'FRES', 'values':['res:3.0',]},
  #{'name':'ESEL', 'values':['Emin:', 'dlim:1.0']},
  #{'name':'SHEL', 'values':['dmax:', 'dmin:0']},
  #{'name':'PATS', 'values':['+np or -dis:100', 'npt:', 'nf:5']},
  #{'name':'GROP', 'values':['nor:99', 'E<sub>g</sub>:1.5', 'd<sub>g</sub>:1.2', 'ntr:99']},
  #{'name':'PSMF', 'values':['pres:3.0', 'psfac:0.34']},
  #{'name':'FRES', 'values':['res:3.0',]},

  #{'name':'DSUL', 'values':['nss:0',]},
  #{'name':'TANG', 'values':['ftan:0.9', 'fex:0.4']},
  #{'name':'NTPR', 'values':['ntpr:100',]},
  #{'name':'SKIP', 'values':['min2:0.5',]},
  #{'name':'WEED', 'values':['fr:0.3',]},
  #{'name':'CCWT', 'values':['g:0.1',]},
  #{'name':'TEST', 'values':['CCmin:', 'delCC:']},
  #{'name':'KEEP', 'values':['nh:0',]},
  #{'name':'PREJ', 'values':['max:3', 'dsp:-0.01', 'mf:1']},
  #{'name':'SEED', 'values':['nrand:0',]},
  #{'name':'MOVE', 'values':['dx:0', 'dy:0', 'dz:0', 'sign:1']},



def get_program_dictionaries(cRPD=None, cSPD=None):
  global SPD
  global RPD

  if not cRPD or not cSPD:
    if RPD and SPD:
      return SPD, RPD
    else:
      SPD, RPD = defineExternalPrograms()
  return SPD, RPD

def get_managed_reference_set():
  """keys of every paper a solution or refinement program cites: the CIF carries
  only those of the programs actually used"""
  global managed_references
  if managed_references: return managed_references
  sd, rd = get_program_dictionaries()
  managed_references = set(k for p in list(sd) + list(rd) for k in p.references)
  return managed_references

def get_known(kind):
  sd, rd = get_program_dictionaries()
  if kind == 'solution':
    src = sd
  else:
    src = rd
  rv = []
  for p in src:
    rv.append(p.name)
  rv = sorted(rv, key=lambda s: s.lower())
  return ';'.join(rv)

olex.registerFunction(get_known, False, "programs")

if __name__ == '__main__':
  SPD, RPD = defineExternalPrograms()
