"""Numbers recomputed from what the CIF embeds. Each function caches on the CifData."""

import math
import re
from statistics import NormalDist

from cctbx import miller
from cctbx.array_family import flex

# embedded raw reflections below this fraction of _diffrn_reflns_number: the list is cut short
RAW_SHORT = 0.95


def _cached(fn):
  key = "_stats_" + fn.__name__
  def wrapper(cd):
    if not hasattr(cd, key):
      setattr(cd, key, fn(cd))
    return getattr(cd, key)
  wrapper.__name__ = fn.__name__
  wrapper.__doc__ = fn.__doc__
  return wrapper


def weighting_terms(cd):
  """(a, b) from _refine_ls_weighting_details 'w=1/[s^2^(Fo^2^)+(aP)^2^+bP]', or None."""
  t = cd.text("_refine_ls_weighting_details") or ""
  m = re.search(r"\(\s*([0-9.]+)\s*P\s*\)\^2\^(?:\s*\+\s*([0-9.]+)\s*P)?", t)
  if not m:
    return None
  return float(m.group(1)), float(m.group(2) or 0.0)


@_cached
def fit(cd):
  """R1, wR2, GooF etc. from the embedded Fo/Fc list, or None without one."""
  f = cd.model_fcf()
  if f is None:
    return None
  fo2, fc2, sig = f["fo2"], f["fc2"], f["sig"]
  n = fo2.size()
  npar = cd.num("_refine_ls_number_parameters")
  fo = flex.sqrt(flex.double([max(v, 0.0) for v in fo2]))
  fc = flex.sqrt(fc2)
  gt = fo2 > 2 * sig
  terms = weighting_terms(cd)
  if terms is not None:
    a, b = terms
    P = (flex.double([max(v, 0.0) for v in fo2]) + 2 * fc2) / 3
    w = 1 / (sig * sig + (a * P) ** 2 + b * P)
    w_source = "formula"
  elif f["w_list"] is not None:
    w = f["w_list"]
    w_source = "list"
  else:
    w = 1 / (sig * sig)
    w_source = "sigma"
  dw = w * (fo2 - fc2) ** 2
  out = dict(
    n=n, n_gt=gt.count(True), npar=npar, w_source=w_source, weights=terms,
    r1_gt=flex.sum(flex.abs(fo - fc).select(gt)) / flex.sum(fo.select(gt)),
    r1_all=flex.sum(flex.abs(fo - fc)) / flex.sum(fo),
    wr2=math.sqrt(flex.sum(dw) / flex.sum(w * fo2 * fo2)),
    goof=math.sqrt(flex.sum(dw) / (n - npar)) if npar else None)
  if f["w_list"] is not None and w_source == "formula":
    out["list_weight_factor"] = flex.mean(f["w_list"] / w)
  out["_w"] = w
  out["_fo"], out["_fc"] = fo, fc
  return out


@_cached
def npp(cd):
  """Normal probability plot points, at most ~600."""
  f = fit(cd)
  if f is None or not f["goof"]:
    return None
  fo2, fc2, w = cd.fcf["fo2"], cd.fcf["fc2"], f["_w"]
  n = fo2.size()
  res = sorted((fo2[i] - fc2[i]) * math.sqrt(w[i]) / f["goof"] for i in range(n))
  nd = NormalDist()
  step = max(1, n // 600)
  pts = [[round(nd.inv_cdf((i + 0.5) / n), 3), round(res[i], 3)] for i in range(0, n, step)]
  if (n - 1) % step:
    pts.append([round(nd.inv_cdf((n - 0.5) / n), 3), round(res[-1], 3)])
  return pts


@_cached
def fit_shells(cd, n_bins=10):
  """R1, GooF and K per resolution shell, from the Fo/Fc list."""
  f = fit(cd)
  if f is None:
    return None
  fo2, fc2, w = cd.fcf["fo2"], cd.fcf["fc2"], f["_w"]
  n, npar = f["n"], f["npar"] or 0
  arr = miller.array(cd.fcf["set"], fo2)
  arr.setup_binner(n_bins=n_bins)
  out = []
  for ib in arr.binner().range_used():
    sel = arr.binner().selection(ib)
    dlo, dhi = arr.binner().bin_d_range(ib)
    m = sel.count(True)
    o2, c2, ww = fo2.select(sel), fc2.select(sel), w.select(sel)
    fo, fc = f["_fo"].select(sel), f["_fc"].select(sel)
    out.append(dict(d_lo=dlo, d_hi=dhi, n=m,
      stl=math.sqrt(flex.mean(arr.select(sel).sin_theta_over_lambda_sq().data())),
      r1=flex.sum(flex.abs(fo - fc)) / flex.sum(fo),
      goof=math.sqrt(flex.sum(ww * (o2 - c2) ** 2) / m * n / (n - npar)),
      k=flex.sum(o2) / flex.sum(c2)))
  return out


@_cached
def fc_groups(cd, n_groups=10):
  """K and GooF in equal-count groups of increasing Fc^2."""
  f = fit(cd)
  if f is None:
    return None
  fo2, fc2, w = cd.fcf["fo2"], cd.fcf["fc2"], f["_w"]
  n, npar = f["n"], f["npar"] or 0
  order = sorted(range(n), key=lambda i: fc2[i])
  per = n // n_groups
  out = []
  for g in range(n_groups):
    ii = order[g * per:(g + 1) * per if g < n_groups - 1 else n]
    o2 = flex.double([fo2[i] for i in ii]); c2 = flex.double([fc2[i] for i in ii]); ww = flex.double([w[i] for i in ii])
    out.append(dict(fc_lo=fc2[ii[0]], fc_hi=fc2[ii[-1]], n=len(ii), k=flex.sum(o2) / flex.sum(c2),
                    goof=math.sqrt(flex.sum(ww * (o2 - c2) ** 2) / len(ii) * n / (n - npar))))
  return out


@_cached
def merged(cd):
  """Merging statistics from the embedded raw reflections, else from the Fo/Fc list (no Rint)."""
  if cd.raw is not None:
    mg = cd.raw.merge_equivalents()
    obs = mg.array()
    src = "raw"
    rint, rsig, n_raw = mg.r_int(), mg.r_sigma(), cd.raw.size()
  elif cd.fcf is not None:
    obs = miller.array(cd.fcf["set"].customized_copy(anomalous_flag=False), cd.fcf["fo2"], cd.fcf["sig"]) \
      .set_observation_type_xray_intensity().merge_equivalents().array()
    src = "fcf"
    rint = rsig = n_raw = None
  else:
    return None
  out = dict(source=src, n_raw=n_raw, n_unique=obs.size(), rint=rint, rsigma=rsig, dmin=obs.d_min(),
             compl=obs.completeness())
  if src == "raw":
    # an embedded raw list much shorter than the measured count: e.g. Olex2's .hkl reader stopped at a
    # malformed line, so everything merged here (completeness, Rint) describes part of the data only
    n_rep = cd.num("_diffrn_reflns_number")
    out["n_reported"] = int(n_rep) if n_rep else None
    out["raw_short"] = bool(n_rep) and n_raw < RAW_SHORT * n_rep
  if obs.d_min() <= 1 / (2 * 0.6):
    out["compl_06"] = obs.resolution_filter(d_min=1 / (2 * 0.6)).completeness()
  table = {"x-ray": "it1992", "electron": "electron"}.get(cd.probe)
  reg = cd.xs.scattering_type_registry(table=table) if table else None
  obs.setup_binner(n_bins=10)
  shells = []
  for ib in obs.binner().range_used():
    sel = obs.binner().selection(ib)
    dlo, dhi = obs.binner().bin_d_range(ib)
    a = obs.select(sel)
    stl2 = flex.mean(a.sin_theta_over_lambda_sq().data())
    row = dict(d_lo=dlo, d_hi=dhi, n=sel.count(True), stl=math.sqrt(stl2), stl2=stl2,
               i_sig=flex.mean(a.data() / a.sigmas()), compl=a.completeness(d_max=dlo))
    if src == "raw":
      # Rint, Rsigma and redundancy of the shell: its raw reflections merged on their own
      raw = cd.raw.resolution_filter(d_max=dlo, d_min=dhi)
      if raw.size():
        m = raw.merge_equivalents()
        row.update(rint=m.r_int(), rsigma=m.r_sigma(), mult=raw.size() / float(max(1, m.array().size())))
    if reg is not None:
      st = math.sqrt(stl2)
      sf2 = sum(reg.gaussian_not_optional(s.scattering_type).at_stol(st) ** 2 * s.occupancy for s in cd.xs.scatterers())
      mi = flex.mean(a.data())
      row["wilson"] = math.log(mi / sf2) if mi > 0 and sf2 > 0 else None
    shells.append(row)
  out["shells"] = shells
  pts = [(r["stl2"], r["wilson"]) for r in shells if r.get("wilson") is not None]
  if len(pts) >= 3:
    mx = sum(p[0] for p in pts) / len(pts); my = sum(p[1] for p in pts) / len(pts)
    slope = sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)
    out["wilson_b"] = -slope / 2
    out["wilson_icpt"] = my - slope * mx
  return out


@_cached
def diederichs(cd, max_points=8000, bin_width=0.2, min_per_bin=20):
  """I/sigma against log10(I) (Diederichs 2010), unmerged when the CIF has raw reflections.

  The plateau is the mean I/sigma of the strongest bins: an estimate of the
  asymptotic I/sigma (ISa) the instrument and processing allow.
  """
  if cd.raw is not None:
    I, s, src = cd.raw.data(), cd.raw.sigmas(), "raw"
  elif cd.fcf is not None:
    I, s, src = cd.fcf["fo2"], cd.fcf["sig"], "fcf"
  else:
    return None
  pts = [(math.log10(i), i / si) for i, si in zip(I, s) if i > 0 and si > 0]
  if len(pts) < 50:
    return None
  pts.sort()
  bins = {}
  for x, y in pts:
    bins.setdefault(int(math.floor(x / bin_width)), []).append(y)
  binned = [[(k + 0.5) * bin_width, sum(v) / len(v), len(v)] for k, v in sorted(bins.items()) if len(v) >= min_per_bin]
  top = binned[-3:] if len(binned) >= 3 else binned
  plateau = sum(b[1] * b[2] for b in top) / sum(b[2] for b in top) if top else None
  step = max(1, -(-len(pts) // max_points))
  sample =[[round(x, 3), round(y, 2)] for x, y in pts[::step]]
  return dict(source=src, n=len(pts), points=sample, binned=[[round(a, 2), round(b, 2), c] for a, b, c in binned],
              plateau=plateau)


@_cached
def spherical_fc(cd):
  """How far the Fc in the CIF are from spherical-atom Fc of the same model."""
  f = fit(cd)
  if f is None or cd.probe != "x-ray" or cd.fcf.get("source") != "cif":
    return None
  fc2 = cd.fcf["fc2"]
  iam = cd.fcf["set"].structure_factors_from_scatterers(cd.xs, algorithm="direct").f_calc().as_intensity_array().data()
  k = flex.sum(iam * fc2) / flex.sum(iam * iam)
  fc_iam = flex.sqrt(iam * k)
  gt = cd.fcf["fo2"] > 2 * cd.fcf["sig"]
  return dict(r_vs_fcf=flex.sum(flex.abs(fc_iam - f["_fc"])) / flex.sum(f["_fc"]),
              r1_with_iam=flex.sum(flex.abs(f["_fo"] - fc_iam).select(gt)) / flex.sum(f["_fo"].select(gt)))


def _pearson(x, y):
  """Pearson correlation of two flex.double, or None for fewer than 3 points or no spread."""
  n = x.size()
  if n < 3:
    return None
  mx, my = flex.mean(x), flex.mean(y)
  dx, dy = x - mx, y - my
  sxx, syy = flex.sum(dx * dx), flex.sum(dy * dy)
  if sxx <= 0 or syy <= 0:
    return None
  return flex.sum(dx * dy) / math.sqrt(sxx * syy)


def cc_star(cc):
  """CC* = sqrt(2 CC1/2 / (1 + CC1/2)): the correlation of the merged data with the true signal it estimates
  (Karplus & Diederichs 2012). None for CC1/2 <= 0."""
  if cc is None or cc <= 0:
    return None
  return math.sqrt(2 * cc / (1 + cc))


def _merging_block(r):
  """Merging numbers of an unmerged, non-anomalous array r (already in the asymmetric unit)."""
  from checks.practice import cc_significant
  m = r.merge_equivalents()
  a = m.array()
  # rsigma: merged sigma = the larger of the sigmas' and the scatter's (as SHELXL, so it compares with
  # _diffrn_reflns_av_unetI/netI); rsigma_ext: from the sigmas alone, what the data reduction claims.
  # With sigmas that match the scatter of equivalents, R_pim ~ sqrt(2/pi) rsigma_ext ~ 0.8 rsigma_ext.
  out = dict(n_obs=r.size(), n_unique=a.size(), mult=r.size() / float(max(1, a.size())),
             rint=m.r_int(), rmeas=m.r_meas(), rpim=m.r_pim(), rsigma=m.r_sigma(),
             rsigma_ext=r.merge_equivalents(use_internal_variance=False).r_sigma(),
             i_sig=flex.mean(a.data() / a.sigmas()) if a.size() else None,
             cc_half=None, cc_n=0, cc_sig=None, cc_star=None)
  if r.size() > a.size():
    cc, n = r.cc_one_half_sigma_tau(return_n_refl=True)
    out.update(cc_half=cc, cc_n=n, cc_sig=cc_significant(cc, n), cc_star=cc_star(cc))
  return out


@_cached
def data_quality(cd, n_bins=10):
  """The figures of merit that describe the measured data, overall and by resolution shell, from the embedded
  unmerged reflections: R_int (= R_merge), R_meas (Diederichs & Karplus 1997), R_p.i.m. (Weiss 2001), R_sigma,
  CC1/2 (sigma-tau, Assmann et al. 2016) and CC* (Karplus & Diederichs 2012), <I/sigma>, multiplicity.

  With an Fo/Fc list: CC_work (Fo^2 against Fc^2) in the same shells, the counterpart of CC*. For a
  non-centrosymmetric structure whose raw data keep Friedel mates apart: the measured and the expected
  (model, f'' from the CIF) Bijvoet differences, and how well they agree. None without raw reflections."""
  if cd.raw is None:
    return None
  raw = cd.raw.select(cd.raw.sigmas() > 0)
  raw = raw.customized_copy(anomalous_flag=False).map_to_asu()
  if raw.size() < 50:
    return None
  overall = _merging_block(raw)
  if overall["mult"] < 1.05:  # the 'raw' list is merged already: nothing to compare equivalents with
    return dict(source=cd.raw_source, merged_input=True, overall=overall, shells=[], anomalous=None,
                reported=_reported(cd))
  obs = raw.merge_equivalents().array()
  obs.setup_binner(n_bins=min(n_bins, max(3, obs.size() // 100)))
  raw.use_binning(obs.binner())
  # Fo^2 / Fc^2 of the refinement, for CC_work in the same shells
  f = cd.model_fcf() if hasattr(cd, "model_fcf") else cd.fcf
  work = None
  if f is not None:
    work = miller.array(f["set"].customized_copy(anomalous_flag=False), f["fo2"]).customized_copy(sigmas=f["fc2"])
    work = work.map_to_asu()
    overall["cc_work"] = _pearson(work.data(), work.sigmas())
  shells = []
  for ib in obs.binner().range_used():
    dlo, dhi = obs.binner().bin_d_range(ib)
    r = raw.select(raw.binner().selection(ib))
    if r.size() == 0:
      continue
    row = _merging_block(r)
    row.update(d_lo=dlo, d_hi=dhi)
    if work is not None:
      d = work.d_spacings().data()
      sel = (d <= dlo) & (d > dhi) if dlo > 0 else d > dhi
      row["cc_work"] = _pearson(work.data().select(sel), work.sigmas().select(sel))
      row["n_work"] = sel.count(True)
    shells.append(row)
  return dict(source=cd.raw_source, merged_input=False, overall=overall, shells=shells,
              reported=_reported(cd), anomalous=_bijvoet(cd))


def _reported(cd):
  return dict(rint=cd.num("_diffrn_reflns_av_R_equivalents"), rsigma=cd.num("_diffrn_reflns_av_unetI/netI"),
              friedel_coverage=cd.num("_reflns_Friedel_coverage"),
              friedel_fraction_full=cd.num("_reflns_Friedel_fraction_full"),
              r_free=cd.num("_refine_ls_R_factor_free"), wr_free=cd.num("_refine_ls_wR_factor_free"))


def _bijvoet(cd):
  """Measured against expected Bijvoet (Friedel) differences, or None (centrosymmetric, no pairs, no model)."""
  if cd.xs.space_group().is_centric():
    return None
  ra = cd.raw.select(cd.raw.sigmas() > 0).customized_copy(anomalous_flag=True).map_to_asu()
  ma = ra.merge_equivalents().array().remove_systematic_absences()
  if ma.select_acentric().size() == 0:
    return None
  d_obs = ma.anomalous_differences()
  n_pairs = d_obs.size()
  n_acentric = ma.customized_copy(anomalous_flag=False).merge_equivalents().array().select_acentric().size()
  out = dict(n_pairs=n_pairs, n_acentric=n_acentric, coverage=n_pairs / float(max(1, n_acentric)))
  if n_pairs < 50:
    return out
  mean_i = ma.average_bijvoet_mates().common_set(d_obs)
  d_obs = d_obs.common_set(mean_i)
  out["ratio_obs"] = flex.mean(flex.abs(d_obs.data())) / flex.mean(flex.abs(mean_i.data()))
  out["dano_sig"] = flex.mean(flex.abs(d_obs.data() / d_obs.sigmas()))  # observed <|dI|/sigma(dI)>
  if cd.probe != "x-ray":
    return out
  from checks.fcalc import _dispersion
  disp = _dispersion(cd)
  if not disp or not any(v[1] for v in disp.values()):
    out["no_model"] = "the CIF gives no f'' (_atom_type_scat_dispersion_imag)"
    return out
  xs = cd.xs.deep_copy_scatterers()
  xs.scattering_type_registry(table="it1992")
  for sc in xs.scatterers():
    fp_fdp = disp.get(sc.scattering_type.upper())
    if fp_fdp:
      sc.fp, sc.fdp = fp_fdp
  fc =ma.structure_factors_from_scatterers(xs, algorithm="direct").f_calc().as_intensity_array()
  d_calc = fc.anomalous_differences().common_set(d_obs)
  mean_c = fc.average_bijvoet_mates().common_set(d_calc)
  d_o = d_obs.common_set(d_calc)
  k = flex.sum(mean_i.common_set(d_calc).data()) / flex.sum(mean_c.data())  # Fc^2 on the Fo^2 scale
  out["ratio_calc"] = flex.mean(flex.abs(d_calc.data())) / flex.mean(flex.abs(mean_c.data()))
  out["dano_sig_calc"] = flex.mean(flex.abs(k * d_calc.data()) / d_o.sigmas())  # expected signal / noise
  out["cc_obs_calc"] = _pearson(d_o.data(), d_calc.data())
  out["n_cc"] = d_o.size()
  # one-sided Fisher z at p = 0.001 both ways: +1 measured differences follow the model's hand,
  # -1 they run against it, 0 not distinguishable from noise
  cc = out["cc_obs_calc"]
  z = math.atanh(max(-0.999999, min(cc, 0.999999))) * math.sqrt(d_o.size() - 3) if cc is not None else 0
  out["cc_sign"] = 1 if z > 3.09 else -1 if z < -3.09 else 0
  return out
