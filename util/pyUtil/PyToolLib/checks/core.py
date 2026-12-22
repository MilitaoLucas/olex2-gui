"""Findings, the check registry, the limits and the runner.

A check is a function f(cd, out) registered with @check. It reads the CIF data `cd` (cifdata.CifData) and
adds findings to `out` (a Findings collector). A check that lacks what it needs raises Skip with the
reason; any other exception is caught, recorded as a 'failed' entry and, under the Wing debugger,
re-raised.
"""

import sys

LEVELS = ("good", "info", "warn", "bad")

# Every threshold the checks use, in one place. A tool or a user overrides them by passing
# limits={...} to run(); later these will come from one core phil scope.
# (good up to, acceptable up to) pairs: beyond the second value the finding is 'bad'.
LIMITS = dict(
  # publication criteria (checkCIF alert thresholds, IUCr submission guidelines, Spek 2020 Acta Cryst. E76, 1-11)
  stl_min=(0.60, 0.55),          # sin(theta)/lambda max, A^-1
  completeness=(0.98, 0.95),     # to theta_full
  rint=(0.08, 0.15),
  r1_gt=(0.05, 0.10),
  wr2=(0.15, 0.25),
  goof=(0.2, 1.0),               # |S - 1|
  data_param_centric=(10.0, 8.0),
  data_param_acentric=(8.0, 6.0),
  shift_su=(0.01, 0.05),
  density_light=(0.5, 1.0),      # e/A^3, heaviest element Z <= 18
  density_medium=(2.0, 4.0),     # e/A^3, heaviest element Z 19-36 (CifPlus' tiers, 2026-11-30)
  density_heavy=(4.0, 6.0),      # e/A^3, heaviest element Z > 36
  shift_su_mean=0.02,            # mean shift / su above this: not converged
  flack_su=(0.04, 0.10),
  # good practice checks (practice.py)
  i_sig_real=2.0,                # the resolution the data support: where <I/sigma> by shell drops below this
  cc_half_soften=None,           # outer-shell CC1/2 at or above this (and significant to the edge) softens a
                                 # warn/bad resolution finding to info; None = CC1/2 is reported only
  ueq_ratio=2.0,                 # Ueq against the median of the bonded neighbours: above x or below 1/x
  omit_many=20,                  # explicit OMIT h k l lines worth asking about ...
  omit_fraction=0.01,            # ... when they are also more than this fraction of the unique reflections
  ls_cycles=30,                  # more L.S./CGLS cycles than this in the final instructions
  wght_a_ratio=1.25,             # WGHT a used against suggested: outside this factor (either way)
  wght_b_abs=1.0,                # WGHT b used against suggested: more apart than this ...
  wght_b_ratio=0.5,              # ... and than this fraction of the suggested b
  beamstop_d=6.0,                # d (A) above which weak OMITted reflections count as beamstop shadow
  weak_i_sig=3.0,                # 'weak' for the OMIT analysis
  strong_i_sig=10.0,             # 'strong' for the OMIT analysis
  bond_sigma=3.0,                # bond lengths: |d - typical| / sigma above this is unusual (bondref)
  bond_tolerance=0.45,           # A added to the sum of covalent radii for a bond
  planar_sum=350.0,              # degrees: sum of the three angles at a 3-connected atom above this = planar
  sp3_angle=115.0,               # degrees: X-C-Y below this with long bonds = tetrahedral CH2
  # CIF items (cifitems.py; moved from CifPlus 2026-11-30)
  crystal_size=(0.03, 0.5),      # mm: smallest dimension below / largest above
  mu_mid_correct=0.3,            # mu (mm-1) x mid crystal size (mm) above this: absorption correction needed
  mu_details=1.0,                # mu above this: say how absorption was corrected
  mu_high=5.0,                   # mu above this: look for absorption problems, give numbers
  ueq_min=0.01,                  # A^2: Ueq below this, near non-positive definite (all atoms)
  ueq_max=0.15,                  # A^2: Ueq above this (non-H)
  restraints_explain=2,          # more restraints than this should be described in _refine_special_details
  weight_b_max=30.0,             # weighting scheme b above this
  bond_precision=(0.005, 0.01),  # A: PLATON's C-C bond precision, good below / warn below / bad above
)

# How values are written into the notes; the values themselves (values=, limits) stay fractions. Overridable
# per call (run(options={...})); Olex2 passes its setting user.r_factors_in_percent.
OPTIONS = dict(
  r_percent=True,                # R factors (R1, wR2, R_int ...) as 8.57% rather than 0.0857
)


def r_percent(cd):
  return bool((getattr(cd, "options", None) or OPTIONS).get("r_percent"))


def fmt_r(cd, v):
  """An R factor for a note: '8.57%' or '0.0857', as the r_percent option says."""
  return "%.2f%%" % (100 * v) if r_percent(cd) else "%.4f" % v


def fmt_r_limit(cd, v):
  """An R-factor limit for a note: '5%' or '0.05'."""
  return "%g%%" % round(100 * v, 4) if r_percent(cd) else "%g" % v


class CheckError(Exception):
  """A problem the user should see as a plain message (no CIF, unreadable CIF, no such data block)."""
  pass


class Skip(Exception):
  """Raised by a check that cannot run on this CIF; the message says why."""
  pass


class Finding(dict):
  """One finding. A dict, so tools can use it as JSON as it is.

  id        what was checked ('missing_h', 'twin_centric' ...)
  group     data, model, refinement, hydrogens, cif, software, checkcif
  level     good, info, warn, bad
  note      one line of plain text with the numbers: what a careful reader writes into the margin
  label     short name of the criterion        (the Dashboard's table columns:)
  value     what the CIF has                   label | value | limit | status
  limit     what is expected
  detail    more about the value
  todo      what to do about it
  sources   who asks for this (IUCr, journals, checkCIF, practice)
  values    the numbers behind the note, for tools that write their own text
  anchors   dict(atoms=[labels], groups=[[labels] per item of the note], items=[CIF items], hkl=[(h, k, l)])
  block     the CIF data block
  """

  @property
  def level(self):
    return self["level"]

  @property
  def note(self):
    return self["note"]


def _default_note(label, value, detail, level):
  t = "%s: %s" % (label, value) if label else str(value)
  if detail and level != "good":
    t += " (%s)" % detail
  return t


class Findings(list):
  """The collector a check adds to."""

  def __init__(self, block, group=None):
    list.__init__(self)
    self.block = block
    self.group = group

  def add(self, id, label, value, limit, status, sources, detail="", todo="", note=None, values=None, anchors=None,
          group=None):
    """The Dashboard's row signature, plus note / values / anchors."""
    if status not in LEVELS:
      raise ValueError("unknown level %r for finding %s" % (status, id))
    f = Finding(id=id, group=group or self.group, level=status, note=note or _default_note(label, value, detail, status),
                label=label, value=value, limit=limit, detail=detail, todo=todo, sources=list(sources or ()),
                values=values or {}, anchors=anchors or {}, block=self.block)
    self.append(f)
    return f

  # the Dashboard checks call add(...) as a plain function
  def __call__(self, *a, **kw):
    return self.add(*a, **kw)


_REGISTRY = []


def check(name, group, order=50):
  """Register f(cd, out) as check `name` in `group`. Lower order runs first."""
  def deco(fn):
    _REGISTRY.append(dict(name=name, group=group, order=order, fn=fn))
    _REGISTRY.sort(key=lambda r: r["order"])
    return fn
  return deco


def registry():
  return list(_REGISTRY)


def run_checks(cd, limits=None, only=None, skip=None, options=None):
  """All registered checks on one data block: (findings, skipped {name: why}, failed {name: error})."""
  lim = dict(LIMITS)
  lim.update(limits or {})
  cd.limits = lim
  cd.options = dict(OPTIONS, **(options or {}))
  found, skipped, failed = [], {}, {}
  for r in _REGISTRY:
    if only and r["name"] not in only:
      continue
    if skip and r["name"] in skip:
      continue
    out = Findings(cd.name, r["group"])
    try:
      r["fn"](cd, out)
    except Skip as e:
      skipped[r["name"]] = str(e)
    except Exception as e:  # one check failing must not take the others down; say so
      failed[r["name"]] = "%s: %s" % (type(e).__name__, e)
      if hasattr(sys, "_wing_debugger"):
        raise
    found.extend(out)
  return found, skipped, failed
