"""Residual density from the CIF, and the fractal dimension plot of it (Meindl & Henn 2008) via NoSpherA2.

The map uses |Fo| and |Fc| from the embedded Fo/Fc list (so the aspherical
|Fc| of a NoSpherA2 refinement) with phases from the CIF's atoms as spherical
atoms. A check compares its peak, hole and rms with what the CIF reports.
The fractal plot itself is made by `NoSpherA2 -fractal`, as in Olex2.
"""

import math
import os
import shutil
import subprocess
import sys
import tempfile

from cctbx import miller, sgtbx
from cctbx.array_family import flex

A2B = 1 / 0.529177210903
ED_SCALE = 3.324943664  # e/A^3 -> e/A for electron diffraction maps, as in NoSpherA2.residual_map


def iam_phases(cd, deg=True):
  """Phases of the Fo/Fc list's reflections from the CIF's atoms as spherical atoms (flex.double)."""
  if not hasattr(cd, "_iam_phases"):
    s = cd.model_fcf()["set"]
    cd._iam_phases = flex.arg(s.structure_factors_from_scatterers(cd.xs, algorithm="direct").f_calc().data())
  p = cd._iam_phases
  return p * (180 / math.pi) if deg else p


def residual_map(cd, grid_step=0.1):
  """dict(map=flex 3D, max, min, rms, units, phases) or None without an Fo/Fc list."""
  if hasattr(cd, "_resmap"):
    return cd._resmap
  out = None
  f = cd.model_fcf()
  if f is not None:
    s = f["set"]
    phase = iam_phases(cd, deg=False)
    d = flex.sqrt(flex.double([max(v, 0.0) for v in f["fo2"]])) - flex.sqrt(f["fc2"])
    coeff = miller.array(s, flex.complex_double(flex.cos(phase) * d, flex.sin(phase) * d))
    if cd.probe == "electron":
      coeff = coeff.apply_scaling(factor=ED_SCALE)
    m = coeff.expand_to_p1().fft_map(
      symmetry_flags=sgtbx.search_symmetry_flags(use_space_group_symmetry=False),
      resolution_factor=1, grid_step=grid_step).apply_volume_scaling().real_map_unpadded()
    mv = flex.mean_and_variance(m.as_1d())
    out = dict(map=m, max=flex.max(m), min=flex.min(m), rms=math.sqrt(mv.unweighted_sample_variance()),
               units="e Å⁻¹" if cd.probe == "electron" else "e Å⁻³")
  cd._resmap = out
  return out


def write_cube(cd, rmap, path):
  """Gaussian cube (Bohr), laid out like Olex2's write_map_to_cube."""
  from cctbx.eltbx import tiny_pse
  m = rmap["map"]
  nx, ny, nz = m.focus()
  cm = [v * A2B for v in cd.unit_cell.orthogonalization_matrix()]
  axes = [(cm[0] / nx, cm[3] / nx, cm[6] / nx), (cm[1] / ny, cm[4] / ny, cm[7] / ny), (cm[2] / nz, cm[5] / nz, cm[8] / nz)]
  atoms = []
  for s in cd.xs.scatterers():
    t = s.scattering_type.rstrip("+-0123456789")
    try:
      z = tiny_pse.table(t).atomic_number()
    except Exception:
      continue
    x = [v * A2B for v in cd.unit_cell.orthogonalize(s.site)]
    atoms.append((z, x))
  with open(path, "w") as f:
    f.write("diff-type map created by the Olex2 checking engine\nModel name: %s\n" % cd.name)
    f.write("%5d %11.6f %11.6f %11.6f\n" % (len(atoms), 0, 0, 0))
    for n, a in zip((nx, ny, nz), axes):
      f.write("%5d %11.6f %11.6f %11.6f\n" % (n, a[0], a[1], a[2]))
    for z, x in atoms:
      f.write("%5d %11.6f %11.6f %11.6f %11.6f\n" % (z, z, x[0], x[1], x[2]))
    v = m.as_1d()
    fmt_full = " %12.5E" * 6 + "\n"
    rest = nz % 6
    fmt_rest = (" %12.5E" * rest + "\n") if rest else ""
    for start in range(0, nx * ny * nz, nz):
      line = v[start:start + nz]
      parts = [fmt_full % tuple(line[i:i + 6]) for i in range(0, nz - rest, 6)]
      if rest:
        parts.append(fmt_rest % tuple(line[nz - rest:nz]))
      f.write("".join(parts))


def fractal_dimension(cd, exe, timeout=300):
  """Run `NoSpherA2 -fractal` on the residual map from the CIF.

  Returns dict(points=[[rho, df]], min, max, e_gross, e_net) or raises RuntimeError.
  """
  rmap = residual_map(cd)
  if rmap is None:
    return None
  if not exe or not os.path.isfile(exe):
    raise RuntimeError("NoSpherA2 executable not found (%s)" % exe)
  tmp = tempfile.mkdtemp(prefix="olex2_fractal_")
  try:
    cube = os.path.join(tmp, "%s_diff.cube" % cd.name)
    write_cube(cd, rmap, cube)
    si = None
    if sys.platform.startswith("win"):
      si = subprocess.STARTUPINFO()
      si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
      si.wShowWindow = subprocess.SW_HIDE
    p = subprocess.run([exe, "-fractal", cube], cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=timeout, startupinfo=si)
    plot = cube + "_fractal_plot"
    if not os.path.isfile(plot):
      tail = p.stdout.decode(errors="replace").strip().splitlines()[-3:]
      raise RuntimeError("NoSpherA2 -fractal wrote no plot (exit %d): %s" % (p.returncode, " | ".join(tail)))
    with open(plot) as f:
      lines = [l.split() for l in f if l.strip()]
    head = lines[0]
    n = int(float(head[0]))
    pts = [[float(a), float(b)] for a, b in lines[1:1 + n]]
    return dict(points=pts, min=float(head[1]), max=float(head[2]), e_gross=float(head[3]), e_net=float(head[4]))
  finally:
    shutil.rmtree(tmp, ignore_errors=True)
