"""Good crystallographic practice that checkCIF does not test: what to look at by hand before publishing.

The points that come up again and again when structures are prepared for publication:

  mask       a solvent mask (Olex2/smtbx, PLATON SQUEEZE, SHELXL ABIN) whose content is not
             described, or a formula that leaves the masked content out (and with it Mr,
             density, F(000) and mu)
  formula    the sum formula against the atom sites, the formula weight and F(000)
  computing  missing _computing_* items; the refinement program the CIF names against the one
             that wrote it; data collection software of another vendor than the diffractometer
  resolution the resolution the data support (where <I/sigma> drops below 2) against the one the
             CIF claims; data cut while still strong
  adp        atoms whose Ueq does not fit their bonded neighbours (wrong element, wrong
             occupancy), freely refined occupancies of single sites
  peaks      the largest residual peaks of the embedded .res and the atoms they sit next to

Ported from the Dashboard extension (its review rows), 2026-11-30. Everything comes from the
CIF (and what it embeds); no check guesses when the CIF does not hold what it needs.
"""

import math
import re
import shlex
import statistics

from cctbx import sgtbx
from cctbx.array_family import flex

from .core import check, Skip
from .elements import el as _el, z as _z, weight as _weight, parse_formula, fmt_formula as _fmt_formula,   electrons as _electrons, heaviest_z

SRC = ["practice"]


def model_cell_content(cd):
  """{element: atoms per unit cell} from the atom sites (chemical occupancy x site multiplicity)."""
  out = {}
  for s in cd.xs.scatterers():
    e = _el(s.scattering_type)
    if e:
      out[e] = out.get(e, 0.0) + s.occupancy * s.multiplicity()
  return out


# --------------------------------------------------------------------- mask
PROSE = ("_refine_special_details", "_publ_section_exptl_refinement", "_publ_section_comment",
         "_exptl_special_details", "_publ_section_experimental")
_MASK_WORDS = re.compile(r"squeeze|solvent mask|masked|masking|mask was|bypass", re.I)
# what is needed is the number and nature of the masked moieties: a formula or a named solvent / ion
_NAMES = re.compile(r"\b(?:water|aqua|methanol|ethanol|propanol|isopropanol|acetone|acetonitrile|MeCN|MeOH|EtOH|"
                    r"DMF|DMA|DMSO|THF|dioxane|ether|toluene|benzene|xylene|hexane|pentane|heptane|chloroform|"
                    r"dichloromethane|DCM|pyridine|nitrate|perchlorate|triflate|tetrafluoroborate|hexafluorophosphate|"
                    r"chloride|bromide|iodide|sulfate|cations?|anions?|counter-?ions?)\b", re.I)
_FORMULA_TOKEN = re.compile(r"\b(?=[A-Za-z0-9]*\d)(?:[A-Z][a-z]?\d*(?:\.\d+)?)+\b")   # H2O, C3H7NO, CH2Cl2 (case matters)
_BOILERPLATE = re.compile(r"^\s*TITL\b|Solvent Accessible Volume\s*=|Electrons Found in S\.A\.V\.", re.M)


def _is_formula(tok):
  els = re.findall(r"([A-Z][a-z]?)", tok)
  return bool(els) and all(_z(e) for e in els) and (len(els) > 1 or re.search(r"\d", tok))


def _names_content(text):
  """Does this text say what was masked (a formula or a named solvent / ion), not just that something was?"""
  if not text or _BOILERPLATE.search(text):
    return False
  return bool(_NAMES.search(text)) or any(_is_formula(m.group(0)) for m in _FORMULA_TOKEN.finditer(text))


def _mask_prose(cd):
  """(the sentence of the CIF's prose that talks about the mask, whether the prose names the content); (None, False)."""
  for k in PROSE:
    v = cd.text(k) or ""
    m = _MASK_WORDS.search(v)
    if m:
      a = v.rfind(".", 0, m.start()) + 1
      b = v.find(".", m.end())
      return re.sub(r"\s+", " ", v[a:b if b > 0 else None]).strip()[:240], _names_content(v[a:])
  return None, False


def _loop_from_text(text, pre):
  """[(nr, electrons, content)], details from a CIF fragment in a text field (the SQUEEZE results that SHELXL's
  .fab carries)."""
  # Not read as CIF: the .fab holds hkl lines first (no data_ line), and after the loop PLATON's .sqf listing
  # (TITL, CELL, peaks) follows. Read the void loop's header and rows directly.
  lines = text.splitlines()
  start = next((k for k, l in enumerate(lines) if l.strip() == pre + "nr"), None)
  if start is None:
    return None, None
  heads, k = [], start
  while k < len(lines) and lines[k].strip().startswith(pre):
    heads.append(lines[k].strip())
    k += 1
  if pre + "count_electrons" not in heads:
    return None, None
  rows = []
  while k < len(lines):
    s = lines[k].strip()
    if not s or s.startswith(("#", "_", "loop_", "data_")):
      break
    toks = shlex.split(s, posix=True) if "'" in s or '"' in s else s.split()
    if len(toks) < len(heads):
      toks += ["?"] * (len(heads) - len(toks))
    rows.append(toks)
    k += 1
  if not rows:
    return None, None
  i_nr, i_el = heads.index(pre + "nr"), heads.index(pre + "count_electrons")
  i_ct = heads.index(pre + "content") if pre + "content" in heads else None
  out = [(r[i_nr], r[i_el], r[i_ct] if i_ct is not None else "?") for r in rows]
  m = re.search(r"^\s*_platon_squeeze_details[ \t]+(\S.*)$", text, re.M)   # one-line details only
  return out, (m.group(1).strip() if m else None)


def _clean(v):
  v = None if v is None else str(v).strip().strip(";").strip()
  return None if not v or v in ("?", ".") else v


def mask_info(cd):
  """The solvent mask the CIF reports, or None: kind, voids, electrons per cell, described (and where)?"""
  t = cd.text
  prose, prose_names = _mask_prose(cd)
  for kind, pre, det in (("Olex2 solvent mask", "_smtbx_masks_void_", "_smtbx_masks_special_details"),
                         ("PLATON SQUEEZE", "_platon_squeeze_void_", "_platon_squeeze_details")):
    rows = cd.loop(pre + "nr", pre + "count_electrons", pre + "content") or \
      [r + ("?",) for r in cd.loop(pre + "nr", pre + "count_electrons") or []]
    details = t(det)
    if details and _BOILERPLATE.search(details):  # PLATON's .sqf header, not a description
      details = None
    if not rows and kind == "PLATON SQUEEZE" and pre + "nr" in (t("_shelx_fab_file") or ""):
      rows, d = _loop_from_text(t("_shelx_fab_file"), pre)
      d = _clean(d)
      details = details or (d if d and not _BOILERPLATE.search(d) else None)
      kind += " (results in the .fab)"
    if not rows:
      continue
    els = []
    for r in rows:
      try:
        els.append(float(re.sub(r"\(.*\)", "", str(r[1]))))
      except ValueError:
        continue
    contents = [c for c in (_clean(str(r[2]).strip("'\"")) for r in rows) if c]
    return dict(kind=kind, voids=len(rows), electrons=sum(els), contents=contents, details=details, prose=prose,
                described=any(map(_names_content, contents)) or _names_content(details) or prose_names)
  if re.search(r"^\s*ABIN\b", cd.instructions or "", re.M | re.I) or cd.text("_shelx_fab_file"):
    return dict(kind="mask (ABIN / .fab)", voids=None, electrons=None, contents=[], details=None, prose=prose,
                described=prose_names)
  return None


def check_mask(cd, add):
  mk = mask_info(cd)
  if mk is None:
    return None
  e = mk["electrons"]
  val = mk["kind"] + (": %.0f e per cell in %d void%s" % (e, mk["voids"], "s" * (mk["voids"] != 1)) if e is not None else
                      ", but no void list in the CIF")
  if mk["described"]:
    det = "; ".join(filter(None, [", ".join(mk["contents"][:4]), (mk["details"] or "")[:200], mk["prose"]]))
    add("mask", "Solvent mask described", val, "what was masked, how much, and how it is in the formula", "good", SRC,
        det)
  else:
    add("mask", "Solvent mask described", val, "what was masked, how much, and how it is in the formula", "bad", SRC,
        ("the CIF says a mask was used ('%s') but not what was masked" % mk["prose"][:120]) if mk.get("prose") else
        "no description of the masked content (_smtbx_masks_special_details / void content, or _platon_squeeze_details)",
        "Describe the masked content (number and kind of molecules per void or per formula unit), include it in the "
        "sum and moiety formulae, and say so in _smtbx_masks_special_details (or _platon_squeeze_details).")
  return mk


# --------------------------------------------------------------------- formula
FORMULA_QUOTE = ("IUCr: 'The chemical formula must be consistent with the atomic content specified by the _atom_site_ "
                 "information, and match the _chemical_formula_weight. If atoms are missing from the atomic model "
                 "(e.g. unlocated H atoms or solvent molecules suppressed by the SQUEEZE procedure), they should be "
                 "included in the formula.'")


def check_formula(cd, add, mk):
  f = parse_formula(cd.text("_chemical_formula_sum"))
  Z = cd.num("_cell_formula_units_Z")
  if not f or not Z:
    return
  cell = model_cell_content(cd)
  e_formula, e_model = _electrons(f), _electrons(cell)
  if e_formula is None or e_model is None:
    return
  e_formula *= Z
  diff = e_formula - e_model
  tol = max(4.0, 0.01 * e_model)
  e_mask = (mk or {}).get("electrons")
  notes = []
  # formula weight and F(000) follow from the formula: do they?
  mw = cd.num("_chemical_formula_weight")
  w = sum(n * (_weight(e) or 0) for e, n in f.items())
  if mw and w and abs(mw - w) > max(0.5, 0.002 * w):
    notes.append("formula weight %.2f, the formula gives %.2f" % (mw, w))
  f000 = cd.num("_exptl_crystal_F_000")
  if f000 and cd.probe == "x-ray" and abs(f000 - e_formula) > max(2, 0.02 * e_formula):
    notes.append("F(000) %.0f, the formula gives %.0f electrons per cell" % (f000, e_formula))
  val = "formula %.0f e, atom sites %.0f e per cell" % (e_formula, e_model)
  lim = "formula = atom sites + masked or unlocated atoms; Mr and F(000) from the formula"
  todo = ""
  if mk and e_mask and e_mask > tol:
    val += ", mask %.0f e" % e_mask
    if diff < 0.5 * e_mask:
      # left out and not even explained is the standard objection; explained in the text, it is usually accepted
      st = "warn" if mk.get("prose") else "bad"
      why = "the formula leaves out the masked content: density, Mr, F(000) and μ are then wrong too" + (
        " (the text explains the mask)" if mk.get("prose") else "")
      todo = "Add the masked molecules to the sum and moiety formulae (and with them Mr, density, F(000), μ). " + FORMULA_QUOTE
    elif abs(diff - e_mask) <= 0.35 * e_mask + tol:
      st, why = "good", "the formula includes about %.0f e for the masked content" % diff
    else:
      st, why = "warn", "the formula adds %.0f e to the atom sites, the mask holds %.0f e" % (diff, e_mask)
      todo = "Check that the masked content in the formula matches the electron count of the mask."
  elif diff > tol:
    st, why = "warn", "the formula holds %.0f e per cell more than the atom sites: unlocated H atoms or a mask?" % diff
    todo = "Say what the formula holds beyond the model (unlocated H atoms, masked solvent) in _refine_special_details."
  elif diff < -tol:
    st, why = "bad", "the atom sites hold %.0f e per cell more than the formula" % -diff
    todo = "Make the formula agree with the atom sites (model formula: %s per Z = %g). %s" % (
      _fmt_formula({e: n / Z for e, n in cell.items()}), Z, FORMULA_QUOTE)
  else:
    st, why = "good", "formula and atom sites agree"
  if notes:
    why += "; " + "; ".join(notes)
    if st == "good":
      st = "warn"
      todo = todo or "Recompute the formula weight / F(000) from the formula."
  add("formula", "Formula against the model", val, lim, st, SRC + ["IUCr"], why, todo)


# --------------------------------------------------------------------- computing
COMPUTING = ("_computing_data_collection", "_computing_cell_refinement", "_computing_data_reduction",
             "_computing_structure_solution", "_computing_structure_refinement",
             "_computing_molecular_graphics", "_computing_publication_material")

_VENDORS = [("Bruker", r"bruker|apex|saint|sadabs|twinabs|smart\b|\bd8\b|\bd8 |photon|kappa ?ccd|venture|quest"),
            ("Rigaku / Oxford", r"rigaku|crysalis|oxford diffraction|agilent|xcalibur|supernova|xtalab|synergy|gemini|"
                                r"saturn|mercury|crystalclear"),
            ("STOE", r"\bstoe\b|x-area|x-red|ipds|stadivari")]


def _vendor(s):
  s = (s or "").lower()
  hit = [v for v, rx in _VENDORS if re.search(rx, s)]
  return hit[0] if len(hit) == 1 else None


def check_computing(cd, add):
  t = cd.text
  missing = [k[len("_computing_"):].replace("_", " ") for k in COMPUTING if not t(k)]
  issues = []
  claim = t("_computing_structure_refinement") or ""
  ver = t("_shelx_SHELXL_version_number")
  if ver:
    if "shelxl" not in claim.lower() and claim:
      issues.append("SHELXL %s wrote this CIF, but it names '%s' as the refinement program" % (ver, claim))
    elif claim:
      # a citation year ('Sheldrick, 2015') is the paper, not the version: compare only explicit
      # version tokens (2018/3), and the paper year against the version (2014 and later: Acta C 2015)
      named = re.findall(r"\b((?:19|20)\d\d/\d+)\b", claim)
      if named and ver.strip() not in named:
        issues.append("SHELXL version: the CIF names %s, SHELXL wrote %s" % (", ".join(named), ver))
      vy = re.match(r"\s*((?:19|20)\d\d)", ver)
      if vy and int(vy.group(1)) >= 2014 and re.search(r"sheldrick,?\s*2008", claim, re.I) \
         and not re.search(r"sheldrick,?\s*2015", claim, re.I):
        issues.append("SHELXL %s is cited as Sheldrick (2008); versions from 2014 on cite Sheldrick (2015), "
                      "Acta Cryst. C71, 3-8" % ver)
  elif "shelxl" in claim.lower() and cd.instructions and "_olex2_refinement_description" in cd.block \
       and not re.search(r"^\s*(L\.S\.|CGLS)\b", cd.instructions, re.M | re.I):
    issues.append("names '%s', but the embedded instructions have no L.S./CGLS: refined with olex2.refine?" % claim)
  device = " ".join(filter(None, (t("_diffrn_measurement_device_type"), t("_diffrn_measurement_device"),
                                  t("_diffrn_detector_type"), t("_diffrn_source_type"))))
  dv = _vendor(device)
  if dv:
    for k in ("_computing_data_collection", "_computing_data_reduction", "_computing_cell_refinement"):
      sv = _vendor(t(k))
      if sv and sv != dv:
        issues.append("%s: %s software ('%s') on a %s instrument" % (k[len("_computing_"):].replace("_", " "), sv, t(k), dv))
  if not missing and not issues:
    add("computing", "Software (_computing_*)", "all named", "every step named and true", "good", SRC + ["IUCr", "journals"])
    return
  val = ("missing: " + ", ".join(missing)) if missing else "all named"
  add("computing", "Software (_computing_*)", val, "every step named and true", "warn", SRC + ["IUCr", "journals"],
      "; ".join(issues),
      "Name the software of every step (data collection, cell refinement, data reduction, solution, refinement, "
      "graphics, publication material) as it was actually used, with version and reference.")


# --------------------------------------------------------------------- resolution
def _merged_obs(cd):
  from cctbx import miller
  if cd.raw is not None:
    return cd.raw.merge_equivalents().array()
  if cd.fcf is not None:
    return miller.array(cd.fcf["set"].customized_copy(anomalous_flag=False), cd.fcf["fo2"], cd.fcf["sig"]) \
      .set_observation_type_xray_intensity().merge_equivalents().array()
  return None


def resolution_shells(cd, n_bins=20):
  """Shells of the merged data with <I/sigma>; with unmerged raw reflections also the multiplicity and CC1/2
  (sigma-tau method, Assmann et al. 2016 J. Appl. Cryst. 49, 1021: no random split, so the same every run, and
  no use of the sigmas) and whether CC1/2 is significantly above zero (cc_sig: True / False / None = too few
  repeated observations to tell)."""
  obs = _merged_obs(cd)
  if obs is None or obs.size() < 200:
    return None
  obs = obs.select(obs.sigmas() > 0)
  obs.setup_binner(n_bins=min(n_bins, max(5, obs.size() // 100)))
  raw = None
  if cd.raw is not None:
    raw = cd.raw.customized_copy(anomalous_flag=False).map_to_asu()
    raw = raw.select(raw.sigmas() > 0)
    raw.use_binning(obs.binner())
  out = []
  for ib in obs.binner().range_used():
    sel = obs.binner().selection(ib)
    a = obs.select(sel)
    if a.size() == 0:
      continue
    dlo, dhi = obs.binner().bin_d_range(ib)
    sh = dict(d_lo=dlo, d_hi=dhi, n=a.size(), i_sig=flex.mean(a.data() / a.sigmas()), mult=None, cc_half=None,
              cc_n=0, cc_sig=None)
    if raw is not None:
      r = raw.select(raw.binner().selection(ib))
      sh["mult"] = r.size() / float(a.size())
      if r.size() > a.size():
        cc, n = r.cc_one_half_sigma_tau(return_n_refl=True)
        sh["cc_half"], sh["cc_n"] = cc, n
        sh["cc_sig"] = cc_significant(cc, n)
    out.append(sh)
  return out


CC_MIN_PAIRS = 50     # unique reflections with repeated observations a shell needs before CC1/2 says anything
CC_MIN_MULT = 3.0     # mean multiplicity in the outer shells below which CC1/2 is not used


def cc_significant(cc, n, z_crit=3.09):
  """Is CC1/2 above zero at p = 0.001 (one-sided; Karplus & Diederichs 2012 Science 336, 1030)? Fisher z test.
  None when there are too few reflections with repeated observations to tell."""
  if cc is None or n < CC_MIN_PAIRS:
    return None
  if cc <= 0:
    return False
  return math.atanh(min(cc, 0.999999)) * math.sqrt(n - 3) > z_crit


def cc_resolution(shells):
  """(d to which CC1/2 stays significant, from the inside out; None = to the edge), or 'n/a' when CC1/2 can't be
  used: no unmerged data, or too few repeated observations in the outer half of the shells."""
  if not shells or any(s["mult"] is None for s in shells):
    return "n/a"
  outer = shells[len(shells) // 2:]
  # a shell with too few repeated observations decides nothing (often a small remnant at the edge); most of the
  # outer half must decide
  if sum(s["mult"] for s in outer) / len(outer) < CC_MIN_MULT or \
     sum(1 for s in outer if s["cc_sig"] is not None) < 0.75 * len(outer):
    return "n/a"
  last = None
  for s in shells:
    if s["cc_sig"] is None:
      continue
    if s["cc_sig"] is False:
      return last if last is not None else s["d_lo"]
    last = s["d_hi"]
  return None


def real_resolution(shells, limit=2.0):
  """d where <I/sigma> by shell last drops below limit (linear in 1/d^2 between shell middles); None when the
  outermost shell is above it."""
  if not shells or shells[-1]["i_sig"] >= limit:
    return None
  mid = [(1 / ((s["d_lo"] if s["d_lo"] > 0 else s["d_hi"]) * s["d_hi"]), s["i_sig"]) for s in shells]
  last_ok = max((i for i, (_, v) in enumerate(mid) if v >= limit), default=None)
  if last_ok is None:
    return shells[0]["d_lo"] if shells[0]["d_lo"] > 0 else None
  (x1, y1), (x2, y2) = mid[last_ok], mid[last_ok + 1]
  x = x1 + (y1 - limit) / (y1 - y2) * (x2 - x1) if y1 != y2 else x1
  return 1 / math.sqrt(x)


def check_resolution(cd, add):
  shells = resolution_shells(cd)
  if not shells:
    return None
  lam, thmax = cd.num("_diffrn_radiation_wavelength"), cd.num("_diffrn_reflns_theta_max")
  d_claim = lam / (2 * math.sin(math.radians(thmax))) if lam and thmax else shells[-1]["d_hi"]
  d_data = shells[-1]["d_hi"]
  outer = shells[-1]["i_sig"]
  i_sig_real = cd.limits["i_sig_real"]
  d_real = real_resolution(shells, i_sig_real)
  # CC1/2: a second, sigma-free opinion, from unmerged data with enough repeated observations only
  d_cc = cc_resolution(shells)
  # the outermost shell that can decide (a small remnant shell at the edge may not)
  last = next((s for s in reversed(shells) if s["cc_sig"] is not None), shells[-1])
  if d_cc == "n/a":
    mult = shells[-1]["mult"]
    cc_txt = "CC½ not available (%s)" % ("merged or no raw reflections" if mult is None else
                                          "too few repeated observations in the outer shells; multiplicity %.1f at "
                                          "the edge" % mult)
  else:
    cc_txt = "outer shell CC½ = %.2f (multiplicity %.1f); CC½ significant %s" % (
      last["cc_half"], last["mult"], "to the edge" if d_cc is None else "to d ≈ %.2f Å" % d_cc)
  values = dict(d_claim=d_claim, d_i_sig=d_real, d_cc_half=None if d_cc == "n/a" else d_cc,
                cc_half_available=d_cc != "n/a", outer_i_sig=outer, outer_cc_half=last["cc_half"],
                outer_multiplicity=last["mult"],
                shells=[dict((k, s[k]) for k in ("d_lo", "d_hi", "n", "i_sig", "mult", "cc_half")) for s in shells])
  lim = "<I/σ> ≥ %g in the outermost shell; the reported resolution is the one reached" % i_sig_real
  if d_real is None:
    stl = 1 / (2 * d_data)
    if outer > 8 and stl < 0.6:
      add("resolution_real", "Resolution the data support", "<I/σ> = %.1f at d = %.2f Å" % (outer, d_data), lim, "info",
          SRC, "the data are still strong at the edge; " + cc_txt,
          "The data were cut while still strong: collect / integrate to higher angle, or say why not.",
          values=values)
    else:
      add("resolution_real", "Resolution the data support", "<I/σ> = %.1f at d = %.2f Å" % (outer, d_data), lim, "good",
          SRC, cc_txt, values=values)
    return dict(shells=shells, d_real=None, d_cc=d_cc)
  rel = (d_real - d_claim) / d_claim
  # tuned on real structures: an outer shell of noise is a problem (<I/sigma> < 1); data cut where
  # <I/sigma> is 1-2 is common practice and passes
  if rel < 0.03:
    st = "good"
  elif outer >= 1.0:
    st = "info"
  else:
    st = "bad" if rel >= 0.15 else "warn"
  # CC1/2 may only soften, and only when a tool asks for it (limit cc_half_soften): significance alone is too
  # lenient -- with ~1500 reflections per shell CC1/2 = 0.1 is already significant, and a shell at <I/sigma> 0.5
  # can still show CC1/2 0.45 (seen on a real structure whose outer shell was noise)
  softened = False
  soft = cd.limits.get("cc_half_soften")
  if soft is not None and st in ("warn", "bad") and d_cc != "n/a" and last["cc_half"] is not None \
     and last["cc_half"] >= soft and (d_cc is None or (d_cc - d_claim) / d_claim < 0.03):
    st, softened = "info", True
  val = "d ≈ %.2f Å (claimed %.2f Å); outer shell <I/σ> = %.1f" % (d_real, d_claim, outer)
  todo = ""
  if softened:
    todo = ("<I/σ> is low at the edge, but CC½ shows the weak shells still carry signal: keep the data, and quote "
            "CC½ by shell to support the resolution.")
  elif st != "good" and lam:
    tt = 2 * math.degrees(math.asin(min(1.0, lam / (2 * d_real))))
    todo = ("There is little diffraction beyond d ≈ %.2f Å (2θ ≈ %.1f° for λ = %.4f Å). Report the resolution actually "
            "reached: refine against the data that hold signal (OMIT -3 %.0f or SHEL 999 %.2f) or explain the weak "
            "data in _refine_special_details." % (d_real, tt, lam, math.floor(tt), d_real))
  add("resolution_real", "Resolution the data support", val, lim, st, SRC + ["IUCr"],
      "from <I/σ> in %d resolution shells of the %s; %s" % (
        len(shells), "merged raw reflections" if cd.raw is not None else "Fo/Fc list", cc_txt), todo, values=values)
  return dict(shells=shells, d_real=d_real, d_cc=d_cc)


# --------------------------------------------------------------------- ADPs and occupancies
def _atoms(cd):
  cols = {k: cd.block.get(k) for k in ("_atom_site_label", "_atom_site_type_symbol", "_atom_site_U_iso_or_equiv",
                                        "_atom_site_occupancy", "_atom_site_disorder_group",
                                        "_atom_site_calc_flag")}
  labels = cols["_atom_site_label"]
  if labels is None:
    return {}
  out = {}
  for i, lab in enumerate(labels):
    def g(k):
      c = cols[k]
      return None if c is None else str(c[i])
    e = _el(g("_atom_site_type_symbol") or lab)
    u = g("_atom_site_U_iso_or_equiv")
    try:
      uv = float(re.sub(r"\(.*\)", "", u)) if u not in (None, "?", ".") else None
    except ValueError:
      uv = None
    occ = g("_atom_site_occupancy") or "1"
    out[lab] = dict(el=e, z=_z(e) if e else None, u=uv, occ=occ, part=g("_atom_site_disorder_group") or ".")
  return out


def _bonds(cd):
  rows = cd.loop("_geom_bond_atom_site_label_1", "_geom_bond_atom_site_label_2")
  adj = {}
  for a, b in rows or []:
    adj.setdefault(a, set()).add(b)
    adj.setdefault(b, set()).add(a)
  return adj


def check_adp(cd, add):
  UEQ_RATIO = cd.limits["ueq_ratio"]
  atoms, adj = _atoms(cd), _bonds(cd)
  if not atoms:
    return
  odd = []
  for lab, a in atoms.items():
    if a["el"] == "H" or a["u"] is None or not a["z"]:
      continue
    # a light atom against light neighbours only: a metal's small Ueq is no yardstick for a ligand atom
    nb = [atoms[n]["u"] for n in adj.get(lab, ()) if n in atoms and atoms[n]["el"] != "H" and atoms[n]["u"]
          and (a["z"] > 18 or (atoms[n]["z"] or 99) <= 18)]
    if len(nb) < 2:
      continue
    ref = statistics.median(nb)
    if a["u"] / ref > UEQ_RATIO:
      odd.append("%s Ueq %.3f vs %.3f for its neighbours (too much density there? element / occupancy too high)" % (
        lab, a["u"], ref))
      continue
    # too small: only against neighbours that are not terminal themselves -- the centre of a rotor (ClO4, CF3,
    # tBu) always has a smaller Ueq than its librating terminal atoms
    inner = [atoms[n]["u"] for n in adj.get(lab, ()) if n in atoms and atoms[n]["el"] != "H" and atoms[n]["u"]
             and (a["z"] > 18 or (atoms[n]["z"] or 99) <= 18)
             and sum(1 for m in adj.get(n, ()) if m in atoms and atoms[m]["el"] != "H") >= 2]
    if len(inner) >= 2 and a["u"] / statistics.median(inner) < 1 / UEQ_RATIO:
      odd.append("%s Ueq %.3f vs %.3f for its neighbours (too little density? element / occupancy too low)" % (
        lab, a["u"], statistics.median(inner)))
  if adj:
    add("ueq", "Ueq against bonded neighbours", "%d odd atom%s" % (len(odd), "s" * (len(odd) != 1)) if odd else "none odd",
        "Ueq within a factor %g of the bonded neighbours" % UEQ_RATIO, "warn" if odd else "good", SRC,
        "; ".join(odd[:6]) + (" ..." if len(odd) > 6 else ""),
        "Check the element and the occupancy of these atoms against the difference map; a wrong element shows up "
        "as a Ueq that does not fit." if odd else "")
  free = ["%s %s" % (lab, a["occ"]) for lab, a in atoms.items()
          if "(" in a["occ"] and a["part"] in (".", "0") and a["el"] != "H"]
  if free:
    add("occupancy", "Freely refined occupancies", ", ".join(free[:8]) + (" ..." if len(free) > 8 else ""),
        "a refined occupancy of a single (non-disordered) site needs a reason", "warn", SRC,
        "occupancy refined with su and no disorder group",
        "A site refining below full occupancy points to a wrong element, a vacancy or a mixed site: say which and why; "
        "check the charge balance.")


# --------------------------------------------------------------------- residual peaks
def check_peaks(cd, add, heavy_z):
  ri = cd.ins
  if not ri["peaks"]:
    return
  # the nearest non-H atom: an H atom next to a peak says nothing (and H atoms sit on such peaks)
  atoms = [(s.label, _el(s.scattering_type), s.site) for s in cd.xs.scatterers() if _el(s.scattering_type) != "H"]
  from .hydrogens import h_lacking
  lacking = h_lacking(cd)
  sg, uc = cd.xs.space_group(), cd.xs.unit_cell()
  light = heavy_z is not None and heavy_z <= 18
  thr = 0.5 if light else 1.0 + (heavy_z or 40) / 40.0   # listed above this, a warning above twice this
  out, big = [], False
  for p in sorted(ri["peaks"], key=lambda p: -p["height"])[:10]:
    if p["height"] < thr:
      break
    eq = sgtbx.sym_equiv_sites(unit_cell=uc, space_group=sg, original_site=p["site"])
    best = None
    for lab, e, site in atoms:
      d = sgtbx.min_sym_equiv_distance_info(eq, site).dist()
      if best is None or d < best[0]:
        best = (d, lab, e)
    if best is None:
      continue
    d, lab, e = best
    z = _z(e) or 0
    if z >= 15 and d < 1.2:  # ripples around heavier atoms
      continue
    hint = ""
    if e in ("C", "N", "O") and 0.7 < d < 1.15:
      # an H position only when the atom lacks H atoms by its geometry (hydrogens.h_lacking)
      hint = " (an H position?)" if lab in lacking else " (disorder / ripple?)"
    elif d < 0.7:
      hint = " (disorder / wrong position?)"
    elif 1.15 <= d <= 1.8 and e in ("C", "N", "O"):
      hint = " (a missed atom / disorder?)"
    out.append("%s %.2f e at %.2f Å from %s%s" % (p["name"], p["height"], d, lab, hint))
    big = big or p["height"] > 2 * thr
  add("peaks", "Largest residual peaks (embedded .res)", "%d above %.1f e Å⁻³" % (len(out), thr) if out else
      "none above %.1f e Å⁻³ away from heavy atoms" % thr,
      "no unexplained peak above %.1f e Å⁻³; ripples next to heavier atoms excepted" % (2 * thr),
      "warn" if big else ("info" if out else "good"), SRC,
      "; ".join(out[:5]),
      "Look at these peaks in the difference map: H atoms, disorder, missed solvent? Model them or explain them in "
      "_refine_special_details." if big else "")


# --------------------------------------------------------------------- registration
@check("mask", "cif", order=20)
def _mask(cd, out):
  check_mask(cd, out)


@check("formula", "cif", order=21)
def _formula(cd, out):
  check_formula(cd, out, mask_info(cd))


@check("computing", "software", order=22)
def _computing(cd, out):
  check_computing(cd, out)


@check("resolution_real", "data", order=12)
def _resolution(cd, out):
  if check_resolution(cd, out) is None:
    raise Skip("fewer than 200 reflections with an su, or no reflections in the CIF")


@check("adp", "model", order=42)
def _adp(cd, out):
  check_adp(cd, out)


@check("peaks", "model", order=43)
def _peaks(cd, out):
  if not cd.ins["peaks"]:
    raise Skip("the embedded instructions list no Q peaks")
  check_peaks(cd, out, heaviest_z(cd.xs))
