"""The refinement as the embedded instructions record it: against the CIF, and what a referee asks about.

  res_vs_cif     UNIT against the formula; OMITs, resolution cut, EADP, restraints noted
  twin_centric   an inversion twin (TWIN without a matrix) in a centrosymmetric space group
  weights        the WGHT used against the one SHELXL suggests
  ls_cycles      many least-squares cycles in the final instructions
  omits          the OMITted reflections against the data: beamstop shadow, strong reflections, low-angle gaps
"""

from cctbx import miller
from cctbx.array_family import flex

from .core import check, Skip
from .elements import el, parse_formula, fmt_formula
from . import instructions

SRC = ["referee"]


def _need_ins(cd):
  if not cd.instructions:
    raise Skip("the CIF embeds no refinement instructions")


@check("res_vs_cif", "refinement", order=30)
def check_res(cd, out):
  _need_ins(cd)
  ri = cd.ins
  notes, st, todo = [], "good", []
  f = parse_formula(cd.text("_chemical_formula_sum"))
  Z = cd.num("_cell_formula_units_Z")
  sfac = [el(x) for x in ri["sfac"]]
  if f and Z and sfac and len(ri["unit"]) == len(sfac):
    unit = {}
    for e, n in zip(sfac, ri["unit"]):
      if e:
        unit[e] = unit.get(e, 0) + n / Z
    bad = sorted(e for e in set(unit) | set(f) if abs(unit.get(e, 0) - f.get(e, 0)) > max(0.05, 0.01 * f.get(e, 0)))
    if bad:
      st = "warn"
      notes.append("UNIT gives %s per formula unit, the CIF formula is %s" % (fmt_formula(unit), fmt_formula(f)))
      todo.append("The formula was changed outside the refinement: make the .res UNIT (and Mr, F(000), μ) agree.")
  n_unique = cd.num("_reflns_number_total") or cd.num("_refine_ls_number_reflns")
  n_omit = len(ri["omit_hkl"])
  if n_omit:
    many = n_omit >= cd.limits["omit_many"] and (not n_unique or n_omit > cd.limits["omit_fraction"] * n_unique)
    notes.append("%d reflections OMITted" % n_omit)
    if many:
      st = "warn"
      todo.append("Many OMITted reflections: say why (beamstop, overloads, ice) in _refine_special_details; "
                  "omitting ill-fitting strong reflections hides model or data problems.")
  if ri["omit_s"]:
    notes.append("resolution cut at 2θ = %g° (OMIT)" % ri["omit_s"][1])
  if ri["shel"] and ri["shel"][1] > 0:
    notes.append("resolution cut at d = %g Å (SHEL)" % ri["shel"][1])
  if ri["eadp"]:
    notes.append("EADP: " + "; ".join(ri["eadp"][:4]) + (" ..." if len(ri["eadp"]) > 4 else ""))
  nres, npar = cd.num("_refine_ls_number_restraints"), cd.num("_refine_ls_number_parameters")
  if nres and npar:
    notes.append("%d restraints for %d parameters" % (nres, npar))
  out.add("res", "Embedded instructions against the CIF", "; ".join(notes[:2]) or "consistent",
          "UNIT = formula; OMIT, EADP and restraints explained", st, SRC, "; ".join(notes[2:]), " ".join(todo),
          note="; ".join(notes) or "instructions consistent with the CIF",
          values=dict(n_omit=n_omit, shel=ri["shel"], n_restraints=nres, n_parameters=npar))


@check("twin_centric", "refinement", order=31)
def check_twin(cd, out):
  _need_ins(cd)
  tw = cd.ins["twin"]
  if not tw:
    raise Skip("no TWIN instruction")
  centric = cd.xs.space_group().is_centric()
  sg = str(cd.xs.space_group_info())
  inv = instructions.is_inversion(tw["matrix"])
  basf = cd.ins["basf"]
  b = (" BASF %s" % " ".join("%g" % x for x in basf)) if basf else ""
  if inv and centric:
    out.add("twin_centric", "Inversion twin in a centrosymmetric space group", "TWIN %s in %s,%s" % (
              "(no matrix)" if not tw["explicit"] else "-1 0 0 0 -1 0 0 0 -1", sg, b),
            "no inversion twin where the structure is its own inverse", "warn", SRC,
            "an inversion twin refines nothing in %s: the inverted structure is the same structure" % sg,
            "Remove TWIN and BASF; the refinement will not change.",
            note="TWIN (inversion%s) in centrosymmetric %s%s: meaningless" % (
              ", no matrix" if not tw["explicit"] else "", sg, b),
            values=dict(space_group=sg, basf=basf, matrix=tw["matrix"]), anchors=dict(items=["_shelx_res_file"]))
  else:
    m = " ".join("%g" % x for x in tw["matrix"])
    out.add("twin_centric", "Twin law", "TWIN %s%s" % (m, b), "a twin law that is not a symmetry of the lattice",
            "info", SRC, note="twinned: TWIN %s N=%d%s" % (m, tw["n"], b),
            values=dict(space_group=sg, basf=basf, matrix=tw["matrix"]))


@check("weights", "refinement", order=32)
def check_weights(cd, out):
  _need_ins(cd)
  used, sugg = instructions.weights(cd.ins)
  from .stats import weighting_terms
  cif_w = weighting_terms(cd)
  if cif_w is not None:
    used = list(cif_w)
  if not used or not sugg:
    raise Skip("not both the WGHT used and the suggested one in the CIF")
  lim = cd.limits
  a_off = sugg[0] > 0 and not (1 / lim["wght_a_ratio"] <= used[0] / sugg[0] <= lim["wght_a_ratio"]) if used[0] > 0 \
    else sugg[0] > 0.02
  b_off = abs(used[1] - sugg[1]) > max(lim["wght_b_abs"], lim["wght_b_ratio"] * sugg[1])
  txt = "WGHT used %.4f %.4f, suggested %.4f %.4f" % (used[0], used[1], sugg[0], sugg[1])
  goof = cd.num("_refine_ls_goodness_of_fit_ref")
  if a_off or b_off:
    out.add("weights", "Weighting scheme refined", txt, "used = suggested (refined to convergence)", "warn", SRC,
            ("GooF %.2f" % goof) if goof else "",
            "Refine the weights to convergence (take the suggested WGHT, refine, repeat) before the final cycles.",
            note=txt + ("; GooF %.2f" % goof if goof else "") + ": weights not refined",
            values=dict(used=used, suggested=sugg, goof=goof))
  else:
    out.add("weights", "Weighting scheme refined", txt, "used = suggested", "good", SRC, note=txt,
            values=dict(used=used, suggested=sugg, goof=goof))


@check("ls_cycles", "refinement", order=33)
def check_cycles(cd, out):
  _need_ins(cd)
  ls = cd.ins["ls"]
  if not ls or ls[1] is None:
    raise Skip("no L.S./CGLS instruction")
  n = ls[1]
  if n > cd.limits["ls_cycles"]:
    out.add("ls_cycles", "Least-squares cycles", "%s %d" % ls, "a converged model settles in a few cycles", "info", SRC,
            "", "If the model needs many cycles to settle, something is wrong with it; if it was only to be safe, "
            "say nothing.", note="%s %d: why so many cycles?" % ls, values=dict(cycles=n, instruction=ls[0]))
  else:
    out.add("ls_cycles", "Least-squares cycles", "%s %d" % ls, "a few cycles", "good", SRC, note="%s %d" % ls,
            values=dict(cycles=n, instruction=ls[0]))


@check("omits", "data", order=34)
def check_omits(cd, out):
  _need_ins(cd)
  omits = cd.ins["omit_hkl"]
  if not omits:
    raise Skip("no OMIT h k l")
  if cd.raw is None:
    raise Skip("the CIF embeds no raw reflections to compare the OMITs with")
  lim = cd.limits
  m = cd.raw.merge_equivalents().array()
  m = m.select(m.sigmas() > 0).map_to_asu()
  om = miller.set(cd.xs.crystal_symmetry(), flex.miller_index(omits), anomalous_flag=False).map_to_asu()
  pairs = m.match_indices(om).pairs()
  sub = m.select(pairs.column(0))
  isig = sub.data() / sub.sigmas()
  d = sub.d_spacings().data()
  mean_i = flex.mean(m.data())
  n = len(omits)
  low_weak = [(tuple(h), dd, s) for h, dd, s in zip(sub.indices(), d, isig) if dd > lim["beamstop_d"] and s < lim["weak_i_sig"]]
  strong = (isig > lim["strong_i_sig"]).count(True)
  above_mean = (sub.data() > mean_i).count(True)
  # low-angle completeness: reflections with d > 10 / > beamstop_d in the data against a complete set
  cs = m.complete_set(d_max=1e3, d_min=m.d_min())
  cmpl = {}
  for dl in (10.0, lim["beamstop_d"]):
    nc = cs.select(cs.d_spacings().data() > dl).size()
    nd = m.select(m.d_spacings().data() > dl).size()
    cmpl[dl] = (nd, nc)
  parts = ["%d OMITs (%d found in the data)" % (n, sub.size())]
  if low_weak:
    parts.append("%d at d > %g Å with I/σ < %g (beamstop shadow?)" % (len(low_weak), lim["beamstop_d"], lim["weak_i_sig"]))
  if strong:
    parts.append("%d strong (I/σ > %g; %d above the mean I)" % (strong, lim["strong_i_sig"], above_mean))
  for dl, (nd, nc) in sorted(cmpl.items(), reverse=True):
    if nc and nd < 0.9 * nc:
      parts.append("d > %g Å: %d of %d in the data" % (dl, nd, nc))
  n_unique = m.size()
  many = n >= lim["omit_many"] and n > lim["omit_fraction"] * n_unique
  level = "warn" if (many and (low_weak or strong)) or len(low_weak) >= 5 else "info"
  out.add("omits", "OMITted reflections against the data", parts[0], "few OMITs, each with a reason", level, SRC,
          "; ".join(parts[1:]),
          "Weak low-angle reflections are beamstop shadow: remove them in the data reduction (beamstop mask), not "
          "with OMIT. Strong reflections should not be OMITted to improve the fit: model or data problem?",
          note="; ".join(parts),
          values=dict(n=n, found=sub.size(), low_weak=len(low_weak), strong=strong, above_mean=above_mean,
                      low_angle={str(k): v for k, v in cmpl.items()}),
          anchors=dict(hkl=[h for h, _, _ in low_weak][:50]))
