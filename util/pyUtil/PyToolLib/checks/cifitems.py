"""What the CIF reports about the experiment and the refinement, item by item.

Moved here from the CifPlus extension's analysis sections (2026-11-30), so every tool judges the same way:

  items_*         required items that are missing, one finding per topic (data, refinement, absorption, cell,
                  crystal, instrument); a superseded item named
  temperature     a temperature that looks like a program default (293 / 298 K)
  pressure        a non-ambient pressure, said so
  crystal_size    crystal dimensions that are very small, very large or all the same
  absorption_needed  absorption correction needed (mu * mid size) but none reported; details missing
  ueq_range       Ueq values outside fixed limits (near non-positive definite / very large)
  restraints      restraints used: are they described in _refine_special_details?
  weighting       the weighting scheme as _refine_ls_weighting_details states it

The limits are in core.LIMITS.
"""

import re

from .core import check, Skip

SRC = ["practice"]
RINT = "_diffrn_reflns_av_R_equivalents"

# required CIF items by topic; a tuple means: any one of these is enough
ITEMS = [
  ("data", "data collection", [
    "_diffrn_reflns_theta_max", "_diffrn_measured_fraction_theta_max", "_diffrn_measured_fraction_theta_full",
    "_diffrn_reflns_av_R_equivalents", ("_diffrn_reflns_av_unetI/netI", "_diffrn_reflns_av_sigmaI/netI"),
    "_reflns_number_total", "_reflns_number_gt", "_reflns_threshold_expression"]),
  ("refinement", "refinement", [
    "_refine_ls_R_factor_gt", "_refine_ls_wR_factor_ref", "_refine_ls_goodness_of_fit_ref",
    "_refine_ls_number_parameters", "_refine_ls_number_restraints", "_refine_ls_weighting_details",
    "_refine_ls_shift/su_max", "_refine_ls_shift/su_mean", "_refine_diff_density_max", "_refine_diff_density_min"]),
  ("absorption", "absorption", [
    "_exptl_absorpt_coefficient_mu", "_exptl_absorpt_correction_type"]),
  ("cell", "cell determination", [
    "_cell_measurement_reflns_used", "_cell_measurement_theta_min", "_cell_measurement_theta_max"]),
  ("crystal", "crystal", [
    "_exptl_crystal_description", "_exptl_crystal_colour", "_exptl_crystal_size_max", "_exptl_crystal_size_mid",
    "_exptl_crystal_size_min"]),
  ("instrument", "instrument and origin", [
    "_diffrn_measurement_device_type", "_audit_creation_method"]),
]

# superseded items: old -> new (IUCr core dictionary)
SUPERSEDED = {"_diffrn_reflns_av_sigmaI/netI": "_diffrn_reflns_av_unetI/netI"}

# the standard sentences refinement programs write into _refine_special_details; they describe no restraints
BOILERPLATE = [
  ("SHELXL", r"Refinement of F\^2\^ against ALL reflections\..*?factors based on ALL data will be even larger\."),
  ("CRYSTALS", r"Refinement was performed using reflections with F > 3\.0 sigma\(F\)\..*?calculating R-factor \(gt\)\."),
  ("CRYSTALS", r"Refinement was performed using all reflections\..*?calculating R-factor \(gt\)\."),
]

# temperatures programs write when nobody set one (SHELXL TEMP default 20 C)
DEFAULT_T = ("293", "293(2)", "298", "298(2)")


def _missing(cd, key):
  keys = key if isinstance(key, tuple) else (key,)
  return not any(cd.text(k) for k in keys)


def _name(key):
  return key[0] if isinstance(key, tuple) else key


def stripped_special_details(text):
  """_refine_special_details without the programs' standard sentences ([SHELXL] in their place)."""
  t = re.sub(r"\s+", " ", text or "").strip()
  for prg, rx in BOILERPLATE:
    t = re.sub(rx, "[%s]" % prg, t, flags=re.I)
  return t


def weighting_ab(text):
  """a and b of the SHELXL-type weighting scheme w = 1/[s^2(Fo^2) + (aP)^2 + bP] from its CIF text; None."""
  if not text:
    return None
  t = re.sub(r"\s+", "", text.lower())
  if "p=" not in t and "where" not in t:
    return None
  a = re.search(r"\(([\d.]+)p\)\^2\^", t)
  b = re.search(r"(?:\^2\^|\))\+([\d.]+)p\]", t)
  if not a and not b:
    return None
  try:
    return (float(a.group(1)) if a else 0.0, float(b.group(1)) if b else 0.0)
  except ValueError:
    return None


@check("items", "cif", order=11)
def check_items(cd, out):
  electron = cd.probe == "electron"
  hklf5 = cd.hklf5()
  for topic, title, keys in ITEMS:
    if topic == "absorption" and electron:
      continue
    miss = [_name(k) for k in keys if _missing(cd, k)]
    if hklf5 and RINT in miss:   # HKLF 5 twin data often have no R_int to give: not 'missing'
      miss.remove(RINT)
      out.add("rint_twin", "R_int (HKLF 5 twin)", "not given", "R_int, or a word why there is none", "info", SRC,
              note="No R_int (%s): HKLF 5 twin data often leave none to give; say so in "
                   "_refine_special_details or the validation reply form" % RINT,
              values=dict(missing=[RINT]), anchors=dict(items=[RINT]))
    if topic == "crystal" and any(k.startswith("_exptl_crystal_size_") for k in miss):
      miss = [k for k in miss if not k.startswith("_exptl_crystal_size_")] + ["_exptl_crystal_size_*"]
    fid = "items_" + topic
    if miss:
      out.add(fid, "Required items: %s" % title, "missing: " + ", ".join(miss), "every item present", "warn",
              ["IUCr", "journals", "checkCIF"], "", "Add the missing items to the CIF.",
              note="Missing %s item%s: %s" % (title, "s" * (len(miss) != 1), ", ".join(miss)),
              values=dict(missing=miss), anchors=dict(items=miss))
    else:
      out.add(fid, "Required items: %s" % title, "present", "every item present", "good", ["IUCr", "journals"],
              values=dict(missing=[]))
  for old, new in SUPERSEDED.items():
    if cd.text(old) and not cd.text(new):
      out.add("items_superseded", "Superseded item", old, "use %s" % new, "info", ["IUCr"],
              note="%s is superseded; use %s" % (old, new), values=dict(old=old, new=new), anchors=dict(items=[old]))


@check("conditions", "data", order=13)
def check_conditions(cd, out):
  t = (cd.text("_diffrn_ambient_temperature") or "").replace(" ", "")
  if t in DEFAULT_T:
    out.add("temperature", "Temperature", "%s K" % t, "the measured temperature", "info", SRC,
            note="T = %s K looks like a program default (SHELXL TEMP); was it measured at room temperature?" % t,
            values=dict(t=t), anchors=dict(items=["_diffrn_ambient_temperature"]))
  p = cd.text("_diffrn_ambient_pressure")
  if p:
    pv = cd.num("_diffrn_ambient_pressure")
    if pv is None or abs(pv - 101.325) > 5:
      out.add("pressure", "Pressure", "%s kPa" % p, "ambient unless stated", "info", SRC,
              note="Non-ambient pressure reported: %s kPa" % p, values=dict(p=pv),
              anchors=dict(items=["_diffrn_ambient_pressure"]))
  sizes = [cd.num("_exptl_crystal_size_%s" % k) for k in ("max", "mid", "min")]
  if all(s is not None for s in sizes):
    small, large = cd.limits["crystal_size"]
    why = []
    if min(sizes) < small:
      why.append("very small (below %g mm)" % small)
    if max(sizes) > large:
      why.append("very large (above %g mm)" % large)
    if sizes[0] == sizes[1] == sizes[2]:
      why.append("all three dimensions the same: measured?")
    out.add("crystal_size", "Crystal size", "%g x %g x %g mm" % tuple(sizes), "%g - %g mm, measured" % (small, large),
            "warn" if why else "good", SRC, "; ".join(why),
            note="Crystal %g x %g x %g mm: %s" % (tuple(sizes) + ("; ".join(why) or "fine",)),
            values=dict(sizes=sizes), anchors=dict(items=["_exptl_crystal_size_max", "_exptl_crystal_size_mid",
                                                          "_exptl_crystal_size_min"]))


@check("absorption_needed", "data", order=14)
def check_absorption(cd, out):
  if cd.probe == "electron":
    raise Skip("electron diffraction")
  mu = cd.num("_exptl_absorpt_coefficient_mu")
  if mu is None:
    raise Skip("no _exptl_absorpt_coefficient_mu")
  L = cd.limits
  mid = cd.num("_exptl_crystal_size_mid")
  mur = mu * (mid if mid is not None else 0.5)
  typ = (cd.text("_exptl_absorpt_correction_type") or "").lower()
  done = bool(typ) and typ != "none"
  details = cd.text("_exptl_absorpt_process_details")
  items = ["_exptl_absorpt_coefficient_mu", "_exptl_absorpt_correction_type", "_exptl_absorpt_process_details"]
  vals = dict(mu=mu, mu_mid=round(mur, 2), corrected=done, details=bool(details))
  if not done and mur > L["mu_mid_correct"]:
    out.add("absorption_needed", "Absorption correction", "none reported, mu x mid size = %.1f" % mur,
            "a correction when mu x mid size > %g" % L["mu_mid_correct"], "warn", SRC + ["IUCr"],
            note="mu = %g mm-1, mu x mid size = %.1f, but no absorption correction is reported (type '%s')" % (
              mu, mur, typ or "?"), todo="Correct for absorption and report type, T min and T max.",
            values=vals, anchors=dict(items=items))
  elif done and not details and mu > L["mu_details"]:
    high = mu > L["mu_high"]
    out.add("absorption_needed", "Absorption correction", "%s, no details" % typ,
            "_exptl_absorpt_process_details when mu > %g" % L["mu_details"], "warn" if high else "info", SRC,
            note="Absorption corrected (%s), mu = %g mm-1, but _exptl_absorpt_process_details is empty%s" % (
              typ, mu, "; with mu > %g give numbers (e.g. R_int before / after)" % L["mu_high"] if high else ""),
            values=vals, anchors=dict(items=items))
  elif mu > L["mu_high"]:
    out.add("absorption_needed", "Absorption", "mu = %g mm-1" % mu, "mu <= %g" % L["mu_high"], "info", SRC,
            note="mu = %g mm-1 (> %g): look at the structure carefully for absorption problems" % (mu, L["mu_high"]),
            values=vals, anchors=dict(items=items))
  else:
    out.add("absorption_needed", "Absorption", "mu = %g mm-1, mu x mid size = %.1f" % (mu, mur), "", "good", SRC,
            values=vals)


@check("ueq_range", "model", order=44)
def check_ueq_range(cd, out):
  rows = cd.loop("_atom_site_label", "_atom_site_type_symbol", "_atom_site_U_iso_or_equiv")
  if not rows:
    raise Skip("no atom list with Ueq")
  lo, hi = cd.limits["ueq_min"], cd.limits["ueq_max"]
  small, large = [], []
  for lab, el, u in rows:
    try:
      u = float(re.sub(r"\(.*", "", str(u)))
    except ValueError:
      continue
    if u < lo:
      small.append(lab)
    elif u > hi and str(el).strip().upper() not in ("H", "D"):
      large.append(lab)
  bits = []
  if small:
    bits.append("Ueq < %g (near non-positive definite): %s" % (lo, " ".join(small)))
  if large:
    bits.append("Ueq > %g (occupancy too high, or disorder?): %s" % (hi, " ".join(large)))
  out.add("ueq_range", "Ueq range", "; ".join(bits) or "all within %g - %g" % (lo, hi), "%g <= Ueq <= %g" % (lo, hi),
          "warn" if bits else "good", SRC, note="; ".join(bits) or "All Ueq within %g - %g" % (lo, hi),
          values=dict(small=small, large=large, min=lo, max=hi),
          anchors=dict(atoms=small + large, groups=[g for g in (small, large) if g]))


@check("restraints", "refinement", order=35)
def check_restraints(cd, out):
  n = cd.num("_refine_ls_number_restraints")
  if n is None:
    raise Skip("no _refine_ls_number_restraints")
  n = int(n)
  details = stripped_special_details(cd.text("_refine_special_details"))
  told = len(re.sub(r"\[[A-Z]+\]", "", details).strip()) > 10
  if n <= cd.limits["restraints_explain"]:
    out.add("restraints", "Restraints", str(n), "described when used", "good", SRC, values=dict(n=n, described=told))
    return
  out.add("restraints", "Restraints", "%d%s" % (n, "" if told else ", not described"),
          "described in _refine_special_details", "good" if told else "warn", SRC + ["IUCr"],
          note="%d restraints; %s" % (n, "described in _refine_special_details" if told else
                                      "_refine_special_details does not describe them"),
          todo="" if told else "Say which restraints were used and why (_refine_special_details).",
          values=dict(n=n, described=told, details=details), anchors=dict(items=["_refine_special_details"]))


@check("weighting", "refinement", order=36)
def check_weighting(cd, out):
  text = cd.text("_refine_ls_weighting_details")
  if not text:
    raise Skip("no _refine_ls_weighting_details")
  ab = weighting_ab(text)
  if ab is None:
    out.add("weighting", "Weighting scheme", "not the usual SHELXL form", "w = 1/[s2(Fo2)+(aP)2+bP]", "info", SRC,
            note="Weighting scheme not in the usual form: %s" % re.sub(r"\s+", " ", text)[:80],
            values=dict(a=None, b=None), anchors=dict(items=["_refine_ls_weighting_details"]))
    return
  a, b = ab
  why = []
  if b > cd.limits["weight_b_max"]:
    why.append("b = %g is very large" % b)
  if a == 0 and b > 0.2:
    why.append("a = 0 with b = %g" % b)
  out.add("weighting", "Weighting scheme", "a = %g, b = %g" % (a, b), "refined to convergence", "warn" if why else "good",
          SRC, "; ".join(why), note="Weighting scheme a = %g, b = %g%s" % (a, b, ": " + "; ".join(why) if why else ""),
          values=dict(a=a, b=b), anchors=dict(items=["_refine_ls_weighting_details"]))
