"""An Fo/Fc list made from what the CIF embeds when it has no Fo/Fc list of its own.

A SHELXL CIF often embeds the instructions (_shelx_res_file) and the raw
reflections (_shelx_hkl_file) but not the .fcf. The model is in the CIF, so
spherical-atom Fc can be computed for the merged reflections. They are put
on the scale of Fo^2 by least squares, with SHELXL's extinction correction
when the CIF reports one. Not for aspherical refinements, twins or non-X-ray
data: the Fc would not be those of the refinement.
"""

import math
import re

from cctbx import miller
from cctbx.array_family import flex


def fcf_from_model(cd):
  """(fcf dict like CifData._read_fcf, None) or (None, why not)."""
  if cd.raw is None:
    return None, "the CIF embeds no Fo/Fc list and no raw reflections to compute one for"
  if cd.probe != "x-ray":
    return None, "the CIF embeds no Fo/Fc list; Fc are recomputed for X-ray data only"
  if cd.twinned():
    return None, "the CIF embeds no Fo/Fc list, and Fc of a twin refinement are not recomputed"
  if cd.nsa2_settings().get("use_aspherical") == "True":
    return None, "the CIF embeds no Fo/Fc list, and aspherical Fc can't be recomputed from the CIF"
  xs = cd.xs.deep_copy_scatterers()
  xs.scattering_type_registry(table="it1992")
  disp = _dispersion(cd)
  for sc in xs.scatterers():
    fp_fdp = disp.get(sc.scattering_type.upper())
    if fp_fdp:
      sc.fp, sc.fdp = fp_fdp
  centric = xs.space_group().is_centric()
  # SHELXL leaves systematic absences out of the refinement
  obs = cd.raw.customized_copy(anomalous_flag=not centric).merge_equivalents().array().remove_systematic_absences()
  obs, n_omitted = _omit(cd, obs)
  if obs.size() < 10:
    return None, "the CIF embeds no Fo/Fc list, and too few reflections are left to compute one"
  fcalc = obs.structure_factors_from_scatterers(xs, algorithm="direct").f_calc()
  fab = _fab(cd, obs) if re.search(r"^\s*ABIN\b", cd.instructions or "", re.M | re.I) else None
  if fab is not None:  # the solvent contribution (SQUEEZE / mask), on the absolute scale
    fcalc = fcalc.customized_copy(data=fcalc.data() + fab)
  fc2 = fcalc.as_intensity_array().data()
  fo2, sig = obs.data(), obs.sigmas()
  ext = cd.num("_refine_ls_extinction_coef")
  if ext is not None and "shelx" not in (cd.text("_refine_ls_extinction_method") or "").lower():
    ext = None
  wl = cd.num("_diffrn_radiation_wavelength") or 0.71073
  sin2t = flex.double([math.sin(2 * math.asin(min(1.0, wl / (2 * d)))) for d in obs.d_spacings().data()])

  def model(k):  # SHELXL: Fc* = k Fc (1 + 0.001 x Fc^2 lambda^3 / sin 2theta)^-1/4, on Fc^2 the power -1/2
    c = fc2 * k
    return c / flex.sqrt(1 + 0.001 * ext * c * wl ** 3 / sin2t) if ext else c

  # like an .fcf: Fo^2 and sigma on the absolute scale of Fc (the weighting formula is on that scale)
  terms = _weights(cd)
  w = 1 / (sig * sig)
  k = flex.sum(w * fo2 * fc2) / flex.sum(w * fc2 * fc2)
  for _ in range(8):  # scale <-> extinction and weights that depend on Fc
    out = model(k)
    k *= flex.sum(w * fo2 * out) / flex.sum(w * out * out)
    if terms is not None:
      a, b = terms
      fo2a, siga, fc2a = fo2 / k, sig / k, model(k) / k
      P = (flex.double([max(v, 0.0) for v in fo2a]) + 2 * fc2a) / 3
      w = 1 / (siga * siga + (a * P) ** 2 + b * P) / (k * k)  # weights of the unscaled Fo^2
  fo2, sig, out = fo2 / k, sig / k, model(k) / k
  d = dict(indices=obs.indices(), fc2=out, fo2=fo2, sig=sig, w_list=None, solvent=fab is not None,
           set=miller.set(obs.crystal_symmetry(), obs.indices(), anomalous_flag=obs.anomalous_flag()),
           source="model", scale=k, extinction=ext, n_omitted=n_omitted, anomalous=not centric)
  return d, None


def _dispersion(cd):
  rows = cd.loop("_atom_type_symbol", "_atom_type_scat_dispersion_real", "_atom_type_scat_dispersion_imag") or []
  out = {}
  for sym, fp, fdp in rows:
    try:
      out[str(sym).strip().upper()] = (float(re.sub(r"\(.*\)", "", fp)), float(re.sub(r"\(.*\)", "", fdp)))
    except ValueError:
      continue
  return out


def _fab(cd, obs):
  """The embedded .fab (h k l A B) for the reflections of obs, or None. Missing reflections get 0."""
  t = cd.text("_shelx_fab_file")
  if not t:
    return None
  hkl, ab = [], []
  for line in t.splitlines():
    f = line.split()
    if len(f) < 5:
      continue
    try:
      h, k, l, a, b = int(f[0]), int(f[1]), int(f[2]), float(f[3]), float(f[4])
    except ValueError:
      continue
    if h == k == l == 0:
      break
    hkl.append((h, k, l)); ab.append(complex(a, b))
  if not hkl:
    return None
  fab = miller.array(miller.set(obs.crystal_symmetry(), flex.miller_index(hkl), anomalous_flag=obs.anomalous_flag()),
                     flex.complex_double(ab)).map_to_asu()
  lookup = dict(zip((tuple(h) for h in fab.indices()), fab.data()))
  if not obs.anomalous_flag():  # Friedel mates in the .fab: conjugate
    for h, v in list(lookup.items()):
      lookup.setdefault(tuple(-x for x in h), v.conjugate())
  return flex.complex_double([lookup.get(tuple(h), 0j) for h in obs.map_to_asu().indices()])


def _weights(cd):
  from .stats import weighting_terms
  return weighting_terms(cd)


def _omit(cd, obs):
  """OMIT h k l, OMIT s 2theta and SHEL from the embedded instructions (parsed in instructions.py)."""
  ins = cd.ins
  n0 = obs.size()
  wl = cd.num("_diffrn_radiation_wavelength") or 0.71073
  if ins["omit_s"]:
    two_theta = ins["omit_s"][1]
    if 0 < two_theta < 180:
      obs = obs.resolution_filter(d_min=wl / (2 * math.sin(math.radians(two_theta / 2))))
  if ins["shel"]:
    d_low, d_high = ins["shel"]   # sorted: SHELXL takes the two limits in either order
    obs = obs.resolution_filter(d_max=d_low, d_min=d_high)
  if ins["omit_hkl"]:
    asu = miller.set(obs.crystal_symmetry(), flex.miller_index(ins["omit_hkl"]), anomalous_flag=obs.anomalous_flag())       .map_to_asu().indices()
    gone = set(tuple(h) for h in asu)
    obs = obs.select(flex.bool([tuple(h) not in gone for h in obs.indices()]))
  return obs, n0 - obs.size()
