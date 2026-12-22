"""Consistency: values recomputed from what the CIF embeds against what it reports, and side files against the CIF.

  agreement        R1, R1 all, wR2, GooF and the reflection counts from the Fo/Fc list (or Fc from the model)
  instructions     the embedded instructions' atoms and cell against the CIF's atom list and cell
  merging          raw reflections embedded (count against _diffrn_reflns_number), Rint recomputed
  residual         peak, hole and rms of the residual map made here against _refine_diff_density_*
  tsc              the NoSpherA2 form-factor table the CIF names: present, and its sha256 = the CIF's hash

A mismatch means the CIF was edited by hand, written from another refinement than its embedded parts, or a
file was cut short. Ported from the Dashboard (dashboard_checks.py), 2026-11-30; the labels and details are
the Dashboard's, so its page reads as before.
"""

import hashlib
import os

from .core import check, Skip, fmt_r
from . import stats

SRC = ["consistency"]


def _add(out, id, label, ok, detail, status=None, **kw):
  """The Dashboard's result(name, ok, detail, status): status good | bad | info, default from ok."""
  return out.add(id, label, "", "recomputed = reported", status or ("good" if ok else "bad"), SRC, detail,
                 note="%s: %s" % (label, detail), **kw)


def _cmp(out, id, name, mine, theirs, tol, fmt="%.4f", status=None):
  """fmt: a %-format, or a function value -> text (R factors: lambda v: fmt_r(cd, v))."""
  f = fmt if callable(fmt) else (lambda v: fmt % v)
  if theirs is None:
    return _add(out, id, name, False, "recomputed %s, the CIF reports nothing" % f(mine), "info",
                values=dict(recomputed=mine, reported=None))
  ok = abs(mine - theirs) <= tol
  return _add(out, id, name, ok, "recomputed %s, CIF reports %s" % (f(mine), f(theirs)), status,
              values=dict(recomputed=mine, reported=theirs, tolerance=tol))


@check("agreement", "consistency", order=50)
def agreement_factors(cd, out):
  f = stats.fit(cd)
  if f is None:
    _add(out, "fofc_embedded", "Fo/Fc list embedded", False,
         "the CIF has no Fo/Fc list, so R values can't be recomputed", "info")
    return
  model = cd.fcf.get("source") == "model"
  if model:
    # Fc from the CIF's atoms, Fo^2 merged here: close to the refinement, not identical (merging, sigmas)
    _add(out, "fofc_embedded", "Fo/Fc list embedded", False,
         "no; Fc recomputed from the atoms (spherical atoms) for the merged raw reflections%s, so R values agree "
         "only to a few per cent" % (" plus the embedded solvent contribution (.fab)" if cd.fcf.get("solvent") else ""),
         "info")

  def tol(theirs, abs_tol):
    return max(abs_tol, 0.05 * theirs) if model and theirs is not None else abs_tol
  for id, name, mine, key, t in (("r1_recomputed", "R1 [I > 2σ(I)]", f["r1_gt"], "_refine_ls_R_factor_gt", 0.0006),
                                 ("r1_all_recomputed", "R1, all data", f["r1_all"], "_refine_ls_R_factor_all", 0.0006),
                                 ("wr2_recomputed", "wR2", f["wr2"], "_refine_ls_wR_factor_ref", 0.0006),
                                 ("goof_recomputed", "GooF", f["goof"], "_refine_ls_goodness_of_fit_ref", 0.003)):
    if mine is None:
      continue
    theirs = cd.num(key)
    r = _cmp(out, id, name, mine, theirs, tol(theirs, t), "%.3f" if name == "GooF" else (lambda v: fmt_r(cd, v)))
    if name == "GooF" and f["w_source"] != "formula":
      r["detail"] += " (weights from the %s; no weighting formula in the CIF)" % f["w_source"]
    if model:
      r["detail"] += " (Fc recomputed from the model)"
    r["note"] = "%s: %s" % (name, r["detail"])
  n, ngt = cd.num("_refine_ls_number_reflns"), cd.num("_reflns_number_gt")
  if model:  # the > 2 sigma count depends on the merged sigmas, which differ from SHELXL's
    _add(out, "reflection_counts", "Reflection count", n == f["n"], "merged from the raw reflections: %d; CIF reports %s" % (
      f["n"], "%d" % n if n is not None else "?"))
    return
  _add(out, "reflection_counts", "Reflection counts", n == f["n"] and (ngt is None or ngt == f["n_gt"]),
       "Fo/Fc list has %d (%d > 2σ); CIF reports %s (%s)" % (
         f["n"], f["n_gt"], "%d" % n if n is not None else "?", "%d" % ngt if ngt is not None else "?"))


ROUNDING = 0.001   # A: at least what CIF coordinates and the .res agree to when written in the same cycle


def _rounding(cd):
  """A: how far rounding alone can move an atom: half the last digit of 4-decimal fractional coordinates in
  each direction (larger in large cells), at least ROUNDING."""
  a, b, c = cd.unit_cell.parameters()[:3]
  return max(ROUNDING, 0.5e-4 * (a * a + b * b + c * c) ** 0.5)


def _position_su(cd):
  """{LABEL: positional su in A} from the su of _atom_site_fract_x/y/z (times a, b, c; the angles are ignored,
  close enough for a yardstick). Atoms without su (fixed, riding) are left out."""
  from .publication import _val_su
  b = cd.block
  labels, xs, ys, zs = (b.get(k) for k in ("_atom_site_label", "_atom_site_fract_x", "_atom_site_fract_y",
                                            "_atom_site_fract_z"))
  if labels is None or xs is None:
    return {}
  a, bb, c = cd.unit_cell.parameters()[:3]
  out = {}
  for lab, x, y, z in zip(labels, xs, ys, zs):
    sus = [_val_su(str(v))[1] for v in (x, y, z)]
    if any(s is None for s in sus):
      continue
    out[str(lab).upper()] = ((sus[0] * a) ** 2 + (sus[1] * bb) ** 2 + (sus[2] * c) ** 2) ** 0.5
  return out


def _cif_labels(instructions, labels):
  """The labels SHELXL writes into the CIF for the instruction atoms (in their order): LABEL_N for an atom in
  residue N (RESI class N, or RESI N class), else LABEL. cctbx's .res reader drops RESI, so atoms of the same
  name in different residues would otherwise be compared with each other."""
  out, i, resi = [], 0, 0
  for line in (instructions or "").splitlines():
    w = line.split()
    if not w or i >= len(labels):
      continue
    key = w[0].upper()
    if key == "RESI":
      nums = [x for x in w[1:3] if x.lstrip("-").isdigit()]
      resi = int(nums[0]) if nums else 0
      continue
    if key in ("END", "HKLF"):
      break
    if key == labels[i].upper():
      out.append("%s_%d" % (labels[i], resi) if resi else labels[i])
      i += 1
  return out + labels[len(out):]   # anything not found keeps its plain label


@check("instructions_match", "consistency", order=51)
def instructions_match_atoms(cd, out):
  xi = cd.instruction_structure()
  if xi is None:
    raise Skip("no embedded instructions to compare")
  uc = cd.unit_cell
  by_label = {s.label.upper(): s for s in cd.xs.scatterers()}
  su = _position_su(cd)
  rnd = _rounding(cd)
  worst = {"H": 0.0, "X": 0.0}
  worst_z, worst_atom = 0.0, None   # largest non-H difference in units of the atom's positional su
  missing = []
  ins_atoms = list(xi.scatterers())
  for s, lab in zip(ins_atoms, _cif_labels(cd.instructions, [s.label for s in ins_atoms])):
    c = by_label.get(lab.upper()) or by_label.get(s.label.upper())
    if c is None:
      missing.append(lab)
      continue
    k = "H" if c.scattering_type in ("H", "D") else "X"
    dist = uc.distance(s.site, c.site)
    worst[k] = max(worst[k], dist)
    if k == "X" and dist >= rnd:
      sig = su.get(c.label.upper())
      z = dist / sig if sig else float("inf")
      if z > worst_z:
        worst_z, worst_atom = z, c.label
  same_n = xi.scatterers().size() == len(by_label)
  d = "%d atoms in the CIF, %d in the instructions; non-H agree to %.4f Å, H to %.4f Å" % (
    len(by_label), xi.scatterers().size(), worst["X"], worst["H"])
  if missing or not same_n:
    # a different model: atoms added, removed or renamed after the CIF was written
    status = "bad"
    if missing:
      d += "; not in the CIF: " + ", ".join(missing[:6])
  elif worst["X"] < rnd and worst["H"] < 0.01:
    status = "good"   # the same refinement cycle: equal to the CIF's rounding
  elif worst_z <= 3.0:
    # same model, another cycle (one more refinement after the CIF was written, or before): within the su
    status = "info"
    d += "; not from the same refinement cycle, the differences are within %s su" % (
      "%.1f" % worst_z if worst_atom else "the")
  else:
    status = "warn"
    d += "; %s moved by %s su: the CIF and its instructions are not from the same refinement" % (
      worst_atom, "%.1f" % worst_z if worst_z != float("inf") else "more than its (missing)")
  _add(out, "instructions_atoms", "Embedded instructions match the atom list", status == "good", d, status,
       anchors=dict(atoms=missing or ([worst_atom] if worst_atom and status == "warn" else []),
                    groups=[[worst_atom]] if worst_atom and status == "warn" else []),
       values=dict(max_shift=worst["X"], max_shift_h=worst["H"], max_shift_su=worst_z if worst_atom else None))
  _add(out, "instructions_cell", "Cell in the instructions matches the CIF", xi.unit_cell().is_similar_to(uc, 1e-4, 1e-3),
       "a, b, c, α, β, γ compared")


@check("merging", "consistency", order=52)
def merging(cd, out):
  m = stats.merged(cd)
  if m is None or m["rint"] is None:
    raise Skip("no raw reflections with equivalents in the CIF")
  if m.get("n_reported"):
    _add(out, "raw_embedded", "Raw reflections embedded", not m["raw_short"],
         "%d in the CIF; it reports %d measured%s" % (
           m["n_raw"], m["n_reported"],
           "; the list is cut short (a malformed .hkl line?), so completeness and Rint recomputed "
           "here cover part of the data only" if m["raw_short"] else ""),
         values=dict(n_raw=m["n_raw"], n_reported=m["n_reported"]))
  rep = cd.num("_diffrn_reflns_av_R_equivalents")
  if rep is None:
    _add(out, "rint_recomputed", "Rint", True, "recomputed %s; the CIF reports none" % fmt_r(cd, m["rint"]), "info")
    return
  # data reduction programs merge differently; a loose tolerance catches only real mismatches
  _cmp(out, "rint_recomputed", "Rint from the embedded raw reflections", m["rint"], rep, 0.005,
       lambda v: fmt_r(cd, v))


@check("residual_density", "consistency", order=53)
def residual_density(cd, out):
  from .maps import residual_map
  cd.model_fcf()
  r = residual_map(cd)
  rep = [cd.num(k) for k in ("_refine_diff_density_max", "_refine_diff_density_min", "_refine_diff_density_rms")]
  if r is None or rep[0] is None or rep[1] is None:
    raise Skip("no Fo/Fc list or no reported residual density")
  # phases come from spherical atoms, so allow a little more than rounding
  ok = abs(r["max"] - rep[0]) <= 0.05 and abs(r["min"] - rep[1]) <= 0.05 and (rep[2] is None or abs(r["rms"] - rep[2]) <= 0.01)
  model = cd.fcf.get("source") == "model"
  # a list recomputed here (own merging and sigmas) gives a noisier map: shown, not judged
  _add(out, "residual_recomputed", "Residual density from the %sFo/Fc list" % ("recomputed " if model else ""), ok,
       "map +%.3f / %.3f, rms %.3f; CIF reports +%.3f / %.3f%s (phases from spherical atoms)" % (
         r["max"], r["min"], r["rms"], rep[0], rep[1], ", rms %.3f" % rep[2] if rep[2] is not None else ""),
       "info" if model and not ok else None, values=dict(map=[r["max"], r["min"], r["rms"]], reported=rep))


def sha256(path):
  h = hashlib.sha256()
  with open(path, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
      h.update(chunk)
  return h.hexdigest()


def file_label(name):
  """The file name alone: the CIF may record a full path (NoSpherA2 writes the .tsc's Windows path, in CIF text
  often with doubled backslashes), which is no use in a note and too long for a panel line."""
  n = (name or "").replace("\\\\", "\\").strip().rstrip("\\/")
  return n.replace("\\", "/").split("/")[-1] or (name or "")


def form_factor_table(cd):
  """The tsc/tscb the CIF names, with its verification; None for spherical refinements. file is the file's
  name only; it is looked for where the CIF says, else next to the CIF (a CIF from another machine)."""
  s = cd.nsa2_settings()
  if s.get("use_aspherical") != "True":
    return None
  name = (s.get("file") or s.get("source") or "").strip()
  label = file_label(name)
  p = None
  for c in ([os.path.join(cd.folder, name.replace("\\\\", "\\")), os.path.join(cd.folder, label)] if name else []):
    if os.path.isfile(c):
      p = c
      break
  info = dict(file=label, path=p or name.replace("\\\\", "\\"), cif_sha=s.get("file_hash"), sha=None,
              present=bool(p))
  if info["present"]:
    info["sha"] = sha256(p)
  info["ok"] = bool(info["sha"] and info["cif_sha"] and info["sha"] == info["cif_sha"])
  return info


@check("tsc", "consistency", order=54)
def tsc_belongs(cd, out):
  t = form_factor_table(cd)
  if t is None:
    raise Skip("not an aspherical (NoSpherA2) refinement")
  where = dict(file=t["file"], path=t["path"])   # the note names the file; tools may show the path (CifPlus: a button)
  if not t["present"]:
    _add(out, "tsc", "Form-factor table %s" % (t["file"] or "?"), False, "not found next to the CIF", values=where)
  elif not t["cif_sha"]:
    _add(out, "tsc", "Form-factor table %s" % t["file"], False, "the CIF records no hash for it", "info", values=where)
  else:
    _add(out, "tsc", "Form-factor table %s is the one the CIF names" % t["file"], t["ok"],
         "file sha256 %s…, CIF records %s…" % (t["sha"][:12], t["cif_sha"][:12]), values=where)
