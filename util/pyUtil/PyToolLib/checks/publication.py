"""What journals and checkCIF ask of a crystal structure: each criterion with value, limit and level.

The limits (core.LIMITS) are the commonly applied values: checkCIF alert thresholds, the IUCr notes
submission guidelines, Spek 2020 Acta Cryst. E76, 1-11, the experimental data guidelines of chemistry journals.
Ported from the Dashboard extension (dashboard_review.criteria), 2026-11-30.
"""

import math
import re

from .core import check, fmt_r, fmt_r_limit
from .elements import heaviest_z
from . import stats

SOURCES = {
  "IUCr": "IUCr submission guidelines (Acta Cryst. C/E, IUCrData) and the checkCIF tests behind them",
  "journals": "experimental data guidelines of chemistry journals (crystal data, CCDC deposition, checkCIF report in the ESI)",
  "checkCIF": "checkCIF / PLATON",
  "practice": "good crystallographic practice that checkCIF does not test",
}

# the crystal data journals print (journal and IUCr tables); label, items (any one is enough)
TABLE_ITEMS = [
  ("formula", ("_chemical_formula_sum",)), ("formula weight", ("_chemical_formula_weight",)),
  ("crystal system", ("_space_group_crystal_system", "_symmetry_cell_setting")),
  ("space group", ("_space_group_name_H-M_alt", "_symmetry_space_group_name_H-M")),
  ("a", ("_cell_length_a",)), ("b", ("_cell_length_b",)), ("c", ("_cell_length_c",)),
  ("α", ("_cell_angle_alpha",)), ("β", ("_cell_angle_beta",)), ("γ", ("_cell_angle_gamma",)),
  ("V", ("_cell_volume",)), ("Z", ("_cell_formula_units_Z",)), ("T", ("_diffrn_ambient_temperature",)),
  ("radiation / λ", ("_diffrn_radiation_wavelength",)), ("density", ("_exptl_crystal_density_diffrn",)),
  ("μ", ("_exptl_absorpt_coefficient_mu",)), ("F(000)", ("_exptl_crystal_F_000",)),
  ("crystal size", ("_exptl_crystal_size_max",)), ("θ range", ("_diffrn_reflns_theta_max",)),
  ("reflections measured", ("_diffrn_reflns_number",)), ("independent reflections", ("_reflns_number_total",)),
  ("R_int", ("_diffrn_reflns_av_R_equivalents",)), ("parameters", ("_refine_ls_number_parameters",)),
  ("restraints", ("_refine_ls_number_restraints",)), ("GooF", ("_refine_ls_goodness_of_fit_ref",)),
  ("R1 [I > 2σ(I)]", ("_refine_ls_R_factor_gt",)), ("wR2 (all data)", ("_refine_ls_wR_factor_ref",)),
  ("largest peak / hole", ("_refine_diff_density_max",)),
]


def _val_su(s):
  """'0.03(4)' -> (0.03, 0.04); no su -> (value, None); unreadable -> (None, None)."""
  if not s:
    return None, None
  m = re.match(r"^\s*(-?)(\d*)\.?(\d*)\((\d+)\)", s)
  try:
    v = float(re.sub(r"\(.*\)", "", s))
  except ValueError:
    return None, None
  if not m:
    return v, None
  return v, int(m.group(4)) / 10.0 ** len(m.group(3))


def _grade(v, good, ok, higher_is_better=False):
  if higher_is_better:
    return "good" if v >= good else ("warn" if v >= ok else "bad")
  return "good" if v <= good else ("warn" if v <= ok else "bad")


def criteria(cd, add):
  LIMITS = cd.limits
  n, t = cd.num, cd.text
  centric = cd.xs.space_group().is_centric()
  m = stats.merged(cd)

  # -- the data
  lam, thmax = n("_diffrn_radiation_wavelength"), n("_diffrn_reflns_theta_max")
  stl = math.sin(math.radians(thmax)) / lam if lam and thmax else (1 / (2 * m["dmin"]) if m else None)
  if stl is not None and cd.probe == "x-ray":
    g, o = LIMITS["stl_min"]
    add("resolution", "Resolution", "sin θ/λ = %.3f Å⁻¹ (d = %.2f Å)" % (stl, 1 / (2 * stl)),
        "≥ %.2f Å⁻¹ (θ ≈ 25° for Mo Kα); 0.65 desirable" % g, _grade(stl, g, o, True), ["IUCr", "checkCIF"],
        "from θ max and λ" if lam and thmax else "from the reflections",
        "" if stl >= g else "Collect to higher angle if the crystal diffracts; otherwise explain the limit in a VRF reply.")
  c = n("_diffrn_measured_fraction_theta_full")
  if c is not None:
    g, o = LIMITS["completeness"]
    tf = n("_diffrn_reflns_theta_full")
    det = "reported to θ = %.2f°" % tf if tf else "reported"
    if m and m.get("compl_06") is not None:
      det += "; recomputed to sin θ/λ = 0.6: %.1f %%" % (100 * m["compl_06"])
    add("completeness", "Completeness", "%.1f %%" % (100 * c), "≥ %g %% to θ full" % (100 * g),
        _grade(c, g, o, True), ["IUCr", "checkCIF"], det,
        "" if c >= g else "Missing reflections: say why (cell orientation, beamstop, high-pressure cell) in _diffrn_special_details or a VRF reply.")
  rint = n("_diffrn_reflns_av_R_equivalents")
  if rint is not None:
    g, o = LIMITS["rint"]
    add("rint", "R_int", fmt_r(cd, rint), "≤ %s; above %s checkCIF asks for an explanation" % (
          fmt_r_limit(cd, g), fmt_r_limit(cd, o)),
        _grade(rint, g, o), ["IUCr", "journals", "checkCIF"], "",
        "" if rint <= g else "High R_int: check the absorption correction, the Laue class and twinning.")

  # -- the model against the data
  r1 = n("_refine_ls_R_factor_gt")
  if r1 is not None:
    g, o = LIMITS["r1_gt"]
    add("r1", "R1 [I > 2σ(I)]", fmt_r(cd, r1), "≤ %s; above %s alerted" % (fmt_r_limit(cd, g), fmt_r_limit(cd, o)), _grade(r1, g, o), ["IUCr", "journals", "checkCIF"])
  wr2 = n("_refine_ls_wR_factor_ref")
  if wr2 is not None:
    g, o = LIMITS["wr2"]
    add("wr2", "wR2 (all data)", fmt_r(cd, wr2), "≤ %s; above %s alerted" % (fmt_r_limit(cd, g), fmt_r_limit(cd, o)), _grade(wr2, g, o), ["IUCr", "journals", "checkCIF"])
  s = n("_refine_ls_goodness_of_fit_ref")
  if s is not None:
    g, o = LIMITS["goof"]
    add("goof", "Goodness of fit S", "%.3f" % s, "1 ± %g; outside 0.8–2.0 alerted" % g,
        "good" if abs(s - 1) <= g else ("warn" if 0.8 <= s <= 2.0 else "bad"), ["IUCr", "journals", "checkCIF"], "",
        "" if abs(s - 1) <= g else "S far from 1: check the weighting scheme (refine it to convergence) and the model.")
  nr, npar = n("_refine_ls_number_reflns"), n("_refine_ls_number_parameters")
  if nr and npar:
    g, o = LIMITS["data_param_centric" if centric else "data_param_acentric"]
    add("data_param", "Data / parameters", "%.1f (%d / %d)" % (nr / npar, nr, npar),
        "≥ %g (%s space group)" % (g, "centrosymmetric" if centric else "non-centrosymmetric"),
        _grade(nr / npar, g, o, True), ["IUCr", "checkCIF"], "",
        "" if nr / npar >= g else "Few data per parameter: higher resolution data, or fewer parameters (constraints, isotropic minor atoms).")
  sh = n("_refine_ls_shift/su_max")
  if sh is not None:
    g, o = LIMITS["shift_su"]
    add("shift", "Max shift / su", "%.4f" % abs(sh), "≤ %g (converged)" % o, _grade(abs(sh), g, o), ["IUCr", "checkCIF"], "",
        "" if abs(sh) <= o else "Not converged: refine more cycles.")
  shm = n("_refine_ls_shift/su_mean")
  if shm is not None and abs(shm) > LIMITS["shift_su_mean"]:
    add("shift_mean", "Mean shift / su", "%.4f" % abs(shm), "<= %g (converged)" % LIMITS["shift_su_mean"], "warn",
        ["practice"], "", "Not converged: refine more cycles.")
  dmax, dmin = n("_refine_diff_density_max"), n("_refine_diff_density_min")
  if dmax is not None and dmin is not None and cd.probe == "x-ray":
    z = heaviest_z(cd.xs)
    big = max(dmax, -dmin)
    if z is not None and z <= 18:
      g, o = LIMITS["density_light"]
      add("density", "Residual density", "+%.2f / %.2f e Å⁻³" % (dmax, dmin), "≤ %g e Å⁻³ (light-atom structure)" % g,
          _grade(big, g, o), ["IUCr", "checkCIF"], "",
          "" if big <= g else "Look at the largest peak and hole: missed atom, disorder, solvent, absorption?")
    elif z is not None:
      g, o = LIMITS["density_medium" if z <= 36 else "density_heavy"]
      st = _grade(big, g, o)
      add("density", "Residual density", "+%.2f / %.2f e Å⁻³" % (dmax, dmin),
          "≤ %g e Å⁻³ (heaviest element Z = %d)" % (g, z), "info" if st == "good" else st, ["IUCr", "checkCIF"],
          "near heavy atoms larger peaks are normal" if st == "good" else "large even for Z = %d" % z,
          "Say where the largest peak and hole are (_refine_special_details).")
    else:
      add("density", "Residual density", "+%.2f / %.2f e Å⁻³" % (dmax, dmin),
          "scales with the heaviest element (Z = ?)", "info", ["IUCr", "checkCIF"],
          "heaviest element unknown", "Say where the largest peak and hole are (_refine_special_details).")

  # -- absolute structure
  if not centric:
    chiral = cd.xs.space_group().is_chiral()
    fl, su = _val_su(t("_refine_ls_abs_structure_Flack"))
    if fl is None:
      add("flack", "Absolute structure", "no Flack parameter", "Flack x with su for a non-centrosymmetric structure",
          "warn" if cd.probe == "x-ray" else "info", ["IUCr", "journals", "checkCIF"], "",
          "Report the Flack (or Hooft / Parsons) parameter, or say why it is meaningless.")
    else:
      g, o = LIMITS["flack_su"]
      # an su too large to decide is common (light atoms, Mo): to explain, not wrong; x near 1 is wrong
      st = "warn" if su is None else ("good" if su <= g and abs(fl) <= 3 * su else "warn")
      if su is not None and su <= o and abs(fl - 1) <= 3 * su and fl > 0.5:
        st, why = "bad", "x near 1: the inverted structure is the right one"
      else:
        why = "" if su is None else ("x within 3 su of 0" if abs(fl) <= 3 * su else "x not within 3 su of 0: racemic twin?")
      add("flack", "Absolute structure", t("_refine_ls_abs_structure_Flack"),
          "su ≤ %g, or ≤ %g when the compound is known to be enantiopure" % (g, o), st, ["IUCr", "journals", "checkCIF"], why,
          "" if st == "good" else "With weak anomalous scattering: Cu radiation, or state that the configuration rests on the known synthesis.")
    if chiral:
      ac = t("_chemical_absolute_configuration")
      add("abs_config", "How the absolute configuration was assigned", ac or "not stated",
          "_chemical_absolute_configuration (ad, rm, syn, unk, ...)", "good" if ac else "warn", ["IUCr", "checkCIF"], "",
          "" if ac else "Set _chemical_absolute_configuration.")

  # -- what the CIF must say and carry
  ht = t("_refine_ls_hydrogen_treatment")
  add("hydrogens", "Hydrogen treatment", ht or "not stated", "_refine_ls_hydrogen_treatment and a sentence in the text",
      "good" if ht else "warn", ["IUCr"], "", "" if ht else "Set _refine_ls_hydrogen_treatment (constr, refall, mixed ...).")
  ab = t("_exptl_absorpt_correction_type")
  tmin, tmax = n("_exptl_absorpt_correction_T_min"), n("_exptl_absorpt_correction_T_max")
  add("absorption", "Absorption correction", (ab or "not stated") + (", T %.3f–%.3f" % (tmin, tmax) if tmin and tmax else ""),
      "type, T min / T max", "good" if ab and ab.lower() != "none" else ("info" if ab else "warn"), ["IUCr", "journals", "checkCIF"], "",
      "" if ab else "Set _exptl_absorpt_correction_type and the transmission range.")
  cell_su = [k for k in ("a", "b", "c") if "(" not in (t("_cell_length_" + k) or "(")]
  add("cell_su", "Standard uncertainties on the cell", "missing on " + ", ".join(cell_su) if cell_su else "present",
      "every refined cell parameter with su", "warn" if cell_su else "good", ["IUCr", "checkCIF"])
  fcf_in = cd.fcf is not None and cd.fcf.get("source") == "cif"
  add("fcf", "Structure factors archived", "Fo/Fc list embedded" if fcf_in else
      ("only .res + .hkl (checkCIF recomputes Fc)" if cd.instructions and cd.raw is not None else "no"),
      "Fo/Fc (.fcf) with the CIF; needed for checkCIF and CCDC deposition", "good" if fcf_in else
      ("info" if cd.instructions and cd.raw is not None else "bad"), ["IUCr", "journals", "checkCIF"], "",
      "" if fcf_in else "Write the CIF with the Fo/Fc list embedded (or deposit the .fcf).")
  add("res_hkl", "Instructions and unmerged reflections embedded",
      ", ".join(w for w, h in (("instructions", cd.instructions), ("reflections", cd.raw is not None)) if h) or "neither",
      "_shelx_res_file + _shelx_hkl_file (or _iucr_refine_*_details)",
      "good" if cd.instructions and cd.raw is not None else "warn", ["IUCr", "checkCIF"], "",
      "" if cd.instructions and cd.raw is not None else "Embed the final .res/.ins and .hkl in the CIF.")
  missing = [lab for lab, keys in TABLE_ITEMS if not any(t(k) for k in keys)
             and not (lab == "R_int" and cd.raw is None and t("_diffrn_reflns_number") is None)]
  add("table", "Crystal data table", "complete" if not missing else "missing: " + ", ".join(missing),
      "%d items the journals print" % len(TABLE_ITEMS), "good" if not missing else "warn", ["journals", "IUCr"])
  dep = t("_database_code_depnum_ccdc_archive")
  add("ccdc", "CCDC deposition number", dep or "not yet", "deposited before submission; number quoted in the paper",
      "good" if dep else "info", ["journals"], "", "" if dep else "Deposit at the CCDC and add _database_code_depnum_ccdc_archive.")


# the group of each criterion's finding
GROUPS = dict(resolution="data", completeness="data", rint="data", r1="refinement", wr2="refinement",
              goof="refinement", data_param="refinement", shift="refinement", shift_mean="refinement", density="model", flack="model",
              abs_config="cif", hydrogens="cif", absorption="cif", cell_su="cif", fcf="cif", res_hkl="cif",
              table="cif", ccdc="cif")


@check("publication", "cif", order=10)
def _publication(cd, out):
  criteria(cd, out)
  for f in out:
    f["group"] = GROUPS.get(f["id"], f["group"])
