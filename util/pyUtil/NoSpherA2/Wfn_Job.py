import os
import sys
import olex
import olx
import gui
import shutil
import time
import patient_wait  # PyToolLib: Olex2 stays reachable while it waits
import textwrap
import basis_set_api
import olexex
BSE = basis_set_api.GetBSEThread()                    

import subprocess

from olexFunctions import OV
from variableFunctions import nsa2_get_param, nsa2_set_param
from utilities import orca_functional_keyword, ORCA_PURE_FUNCTIONALS
from utilities import run_with_bitmap, software, is_orca_new, is_pause_break_pressed, terminate_process_tree, consume_interrupt_request, ELEMENTS, ELEMENTS_BY_SYMBOL
from utilities import open  # code page independent, see utilities.open

try:
  p_path = os.path.dirname(os.path.abspath(__file__))
except Exception as e:
  p_path = os.path.dirname(os.path.abspath("__file__"))


def _part_charge_mult(part):
  # xTB and pTB take charge and multiplicity on the command line; a Hybrid part has its own
  if part and software() == "Hybrid" and str(nsa2_get_param("Hybrid.charge_Part%d" % part)).strip() not in ('', 'None'):
    return int(nsa2_get_param("Hybrid.charge_Part%d" % part)), int(nsa2_get_param("Hybrid.multiplicity_Part%d" % part))
  return int(nsa2_get_param("charge")), int(nsa2_get_param("multiplicity"))

def _crystal_cluster(subunit_fn, cluster_fn, radius, ionic=False):
  # cluster of identical, identically ordered copies of the displayed atoms (ORCA CRYSTAL-QMMM subunits), displayed copy first.
  # The copies must tile the crystal, every atom site exactly once. With one molecule that is every distinct image; with
  # several (a salt) whose sites have different symmetry, PPh4+ and UF6- on different -4 axes of I-4, an operation that
  # fixes one ion moves the other, so only a subset of the operations may be used, and it is searched for below.
  import numpy as np
  import olex_core
  from crystal_energies import _cell_matrix, _floats, _radius
  lines = open(subunit_fn).read().splitlines()
  n0 = int(lines[0])
  el = [("H" if l.split()[0] in ("D", "T") else l.split()[0]) for l in lines[2:2 + n0]]
  X = np.array([[float(v) for v in l.split()[1:4]] for l in lines[2:2 + n0]])
  M = _cell_matrix(_floats(olx.xf.au.GetCell()))
  Minv = np.linalg.inv(M)
  spacing = 1.0 / np.linalg.norm(Minv, axis=1)
  ops = [np.array(m, dtype=float) for m in olex_core.SGInfo()["MatricesAll"]]
  ops = [np.eye(3, 4)] + [op for op in ops if not np.allclose(op, np.eye(3, 4))]
  radius = float(radius)

  def overlap(P, Q):
    return np.min(np.linalg.norm(P[:, None, :] - Q[None, :, :], axis=2), axis=1) < 0.1

  def images(X, ops=ops):
    # symmetry images of X with an atom within radius of X's centroid
    F = X @ Minv.T
    cent, fcent = X.mean(axis=0), F.mean(axis=0)
    reach = radius + np.max(np.linalg.norm(X - cent, axis=1))
    for op in ops:
      G = F @ op[:, :3].T + op[:, 3]
      shift = fcent - G.mean(axis=0)
      lo = np.floor(shift - reach / spacing).astype(int)
      hi = np.ceil(shift + reach / spacing).astype(int)
      for t in np.ndindex(*(hi - lo + 1)):
        P = (G + lo + np.array(t)) @ M.T
        if np.min(np.linalg.norm(P - cent, axis=1)) <= radius:
          yield P

  # each molecule on its own: an image sharing some but not all of its atoms means it sits on a special position, and
  # its mates complete it. Ions of the Ion type are single atoms and complete already.
  r = np.array([_radius(e) for e in el])
  bonded = np.linalg.norm(X[:, None, :] - X[None, :, :], axis=2) < r[:, None] + r[None, :] + 0.4
  todo, mols = set(range(n0)), []
  while todo:
    mol, grow = [], [todo.pop()]
    while grow:
      i = grow.pop()
      mol.append(i)
      nb = [j for j in todo if bonded[i, j] and not ionic]
      todo.difference_update(nb)
      grow += nb
    mols.append(sorted(mol))
  Xs, els = [], []
  for mol in mols:
    Y, ey = X[mol], [el[i] for i in mol]
    while True:
      for P in images(Y):
        hit = overlap(P, Y)
        if hit.any() and not hit.all():
          Y = np.vstack([Y, P[~hit]])
          ey += [e for e, h in zip(ey, hit) if not h]
          break
      else:
        break
      if len(ey) > 48 * len(mol):
        raise RuntimeError("Embedding: the displayed atoms around %s do not complete to a finite molecule - a polymer or network, which the Mol type cannot embed" % ey[0])
    new = ~overlap(Y, np.vstack(Xs)) if Xs else np.ones(len(ey), bool)  # two displayed pieces of one molecule
    Xs.append(Y[new])
    els += [e for e, k in zip(ey, new) if k]
  X, el = np.vstack(Xs), els
  n = len(el)
  if n > n0:
    print("Embedding: %d symmetry-generated atoms added to complete the QM subunit (%d atoms)" % (n - n0, n))

  # one operation per copy, such that the copies hit every atom site of the crystal once: exact cover by
  # backtracking, branching on the first site of atom 0 still free (its candidates are its site symmetry, <= 48)
  # sites are numbered by distance, not by rounded coordinates, which split a site lying on a rounding boundary
  # ponytail: each image is compared with every site found so far, O((ops*atoms)^2); a grid hash if Fd-3m salts get slow
  F = X @ Minv.T
  R, sites = np.zeros((0, 3)), []
  for op in ops:
    row = []
    for g in F @ op[:, :3].T + op[:, 3]:
      d = R - g
      hit = np.flatnonzero(np.linalg.norm((d - np.round(d)) @ M.T, axis=1) < 0.1)
      if len(hit):
        row.append(int(hit[0]))
      else:
        row.append(len(R))
        R = np.vstack([R, g])
    sites.append(row)
  usable = [k for k, row in enumerate(sites) if len(set(row)) == n]

  def cover(chosen, used):
    if len(used) == len(R):
      return chosen
    free = next((row[0] for row in sites if row[0] not in used), None)  # None: atom 0's orbit is used up, sites remain
    for k in usable:
      if sites[k][0] == free and used.isdisjoint(sites[k]):
        found = cover(chosen + [k], used | set(sites[k]))
        if found:
          return found
    return None

  chosen = cover([0], set(sites[0]))
  if chosen is None:
    raise RuntimeError("Embedding: no set of symmetry copies of the displayed %d molecules tiles the crystal - display them in the ratio of the formula unit (e.g. two cations per dianion)" % len(mols))
  print("Embedding: QM subunit copies from %d of %d symmetry operations" % (len(chosen), len(ops)))
  placed, blocks = X, [X]
  for P in images(X, [ops[k] for k in chosen]):
    hit = overlap(P, placed)
    if hit.all():
      continue
    if hit.any():
      raise RuntimeError("Embedding: symmetry images of the QM subunit overlap partially (%d of %d atoms)" % (hit.sum(), n))
    placed = np.vstack([placed, P])
    blocks.append(P)
  with open(cluster_fn, "w") as f:
    f.write("%d\nCluster of %d subunits with %d atoms written by NoSpherA2\n" % (n * len(blocks), len(blocks), n))
    for P in blocks:
      for e, x in zip(el, P):
        f.write("%-2s %14.8f %14.8f %14.8f\n" % (e, x[0], x[1], x[2]))
  return n, len(blocks), el

def _check_fragment(xyz_fn, charge=None, mult=None, parity=True, cover=True):
  # the QM fragment is whatever was displayed: it must cover the model (every atom of the shown parts has a
  # symmetry image in it; not asked of a deliberate part of it, cover=False), cut no bond to an atom outside it,
  # and its electron count must allow the multiplicity
  import numpy as np
  import olex_core
  from collections import Counter
  from math import gcd
  from functools import reduce
  from crystal_energies import _cell_matrix, _floats, _radius
  lines = open(xyz_fn).read().splitlines()
  n = int(lines[0])
  el = [("H" if l.split()[0] in ("D", "T") else l.split()[0]) for l in lines[2:2 + n]]
  X = np.array([[float(v) for v in l.split()[1:4]] for l in lines[2:2 + n]])
  M = _cell_matrix(_floats(olx.xf.au.GetCell()))
  F = X @ np.linalg.inv(M).T
  ops = [np.array(m, dtype=float) for m in olex_core.SGInfo()["MatricesAll"]]
  if not any(np.allclose(op, np.eye(3, 4)) for op in ops):
    ops.insert(0, np.eye(3, 4))
  lab, typ, part, A = [], [], [], []
  for i in range(int(olx.xf.au.GetAtomCount())):
    if olx.xf.au.IsAtomDeleted(i).lower() == "true" or olx.xf.au.GetAtomType(i) == "Q":
      continue
    lab.append(olx.xf.au.GetAtomlabel(i))
    typ.append(olx.xf.au.GetAtomType(i))
    part.append(int(olx.xf.au.GetAtomPart(i)))
    A.append(_floats(olx.xf.au.GetAtomCrd(i)))
  A = np.array(A)
  # every crystal atom within 3 A of the fragment's bounding box: (position, asu index)
  reach = 3.0 / (1.0 / np.linalg.norm(np.linalg.inv(M), axis=1))
  lo, hi = F.min(axis=0) - reach, F.max(axis=0) + reach
  warnings = []
  rx = np.array([_radius(e) for e in el])
  # D below is n x every image in the box, which grows with the box's volume: a diverged model with atoms
  # tens of cells apart asked for 191 GiB (COD 2234309), so such a fragment is only counted, not matched
  n_cells = np.prod(np.ceil(hi) - np.floor(lo) + 1)
  matched = n * n_cells * len(ops) * len(A) <= 1e8
  if not matched:
    warnings.append("the fragment spans %d unit cells, not matched against the model (a diverged model?)" % n_cells)
  else:
    P, src = [], []
    for op in ops:
      G = A @ op[:, :3].T + op[:, 3]
      G -= np.floor(G)
      for t in np.ndindex(*(np.ceil(hi) - np.floor(lo) + 1).astype(int)):
        Q = G + np.floor(lo) + np.array(t)
        keep = np.all((Q >= lo) & (Q <= hi), axis=1)
        P.append(Q[keep] @ M.T)
        src.extend(np.nonzero(keep)[0])
    P, src = np.vstack(P), np.array(src)
    D = np.linalg.norm(X[:, None, :] - P[None, :, :], axis=2)
    present = D.min(axis=0) < 0.05
    unmatched = [i for i in range(n) if D[i].min() >= 0.05]
    if unmatched:
      warnings.append("%d atoms of the fragment are not in the model: %s" % (len(unmatched), " ".join("%s(%d)" % (el[i], i + 1) for i in unmatched[:8])))
    shown_parts = set(part[j] for j in set(src[present]))
    covered = set(src[present])
    missing = [lab[j] for j in range(len(lab)) if j not in covered and (part[j] == 0 or part[j] in shown_parts)]
    if missing and cover:
      warnings.append("%d model atoms have no symmetry image in the fragment: %s" % (len(missing), " ".join(missing[:12])))
    rp = np.array([_radius(typ[j]) for j in src])
    # an atom of another disorder part is left out on purpose: no bond to it is cut
    other_part = np.array([part[j] != 0 and part[j] not in shown_parts for j in src])
    cut = (D > 0.3) & (D < rx[:, None] + rp[None, :] + 0.4) & ~present[None, :] & ~other_part[None, :]
    if cut.any():
      pairs = ["%s(%d)-%s" % (el[i], i + 1, lab[src[k]]) for i, k in zip(*np.nonzero(cut))]
      warnings.append("%d bonds lead out of the fragment (grow it, or accept for a polymer): %s" % (len(pairs), " ".join(pairs[:8])))
  # ions and solvent molecules belong in one wavefunction (also 1:2 and the like); only n copies of the whole unit mean a packed model
  B = (np.linalg.norm(X[:, None, :] - X[None, :, :], axis=2) < rx[:, None] + rx[None, :] + 0.4)
  comps, seen = [], set()
  for i in range(n):
    if i in seen:
      continue
    c, todo = [], [i]
    while todo:
      j = todo.pop()
      if j not in seen:
        seen.add(j)
        c.append(j)
        todo.extend(np.nonzero(B[j])[0])
    comps.append(c)
  if matched:
    site = src[D.argmin(axis=1)]
    copies = reduce(gcd, Counter(tuple(sorted(site[c])) for c in comps).values())
    if copies > 1:
      warnings.append("the fragment is %d symmetry copies of one formula unit (fuse a packed model)" % copies)
  def hill(c):
    k = Counter(el[i] for i in c)
    order = (["C", "H"] if "C" in k else []) + sorted(e for e in k if "C" not in k or e not in ("C", "H"))
    return "".join(e + (str(k[e]) if k[e] > 1 else "") for e in order)
  for w in warnings:
    olx.Echo("Fragment check: " + w, m="warning")
  if not parity:
    return not warnings
  charge = int(nsa2_get_param('charge') if charge is None else charge)
  mult = int(nsa2_get_param('multiplicity') if mult is None else mult)
  ne = sum(ELEMENTS_BY_SYMBOL.get(e, 0) for e in el) - charge
  if (ne + mult) % 2 == 0:
    msg = "the fragment %s has %d electrons with charge %d, multiplicity %d is impossible" % (" + ".join(hill(c) for c in comps), ne, charge, mult)
    olx.Echo("Fragment check: " + msg, m="error")
    OV.SetVar('NoSpherA2-Error', "Multiplicity")
    raise NameError(msg)
  return not warnings

def _xyz_site_labels(xyz_fn, n_max=None):
  """Asymmetric-unit label of every atom of a written .xyz, in file (= ORCA) order: the atom is found among the
  symmetry images of the model, so both iron atoms of a dimer on an inversion centre come back as "Fe1".
  None where no image lies within 0.05 A."""
  import numpy as np
  import olex_core
  from crystal_energies import _cell_matrix, _floats
  lines = open(xyz_fn).read().splitlines()
  n = int(lines[0]) if n_max is None else min(int(lines[0]), n_max)
  X = np.array([[float(v) for v in l.split()[1:4]] for l in lines[2:2 + n]])
  M = _cell_matrix(_floats(olx.xf.au.GetCell()))
  Minv = np.linalg.inv(M)
  ops = [np.array(m, dtype=float) for m in olex_core.SGInfo()["MatricesAll"]]
  if not any(np.allclose(op, np.eye(3, 4)) for op in ops):
    ops.insert(0, np.eye(3, 4))
  lab, A = [], []
  for i in range(int(olx.xf.au.GetAtomCount())):
    if olx.xf.au.IsAtomDeleted(i).lower() == "true" or olx.xf.au.GetAtomType(i) == "Q":
      continue
    lab.append(olx.xf.au.GetAtomlabel(i))
    A.append(_floats(olx.xf.au.GetAtomCrd(i)))
  A = np.array(A)
  F = X @ Minv.T
  out = []
  for f, x in zip(F, X):
    best, who = 0.05, None
    for op in ops:
      d = f[None, :] - (A @ op[:, :3].T + op[:, 3])
      d -= np.round(d)
      r = np.linalg.norm(d @ M.T, axis=1)
      j = int(r.argmin())
      if r[j] < best:
        best, who = r[j], lab[j]
    out.append(who)
  return out

def _broken_sym_atoms(xyz_fn, spec, n_qm=None):
  """ORCA FlipSpin indices (0-based, in the order of the .xyz) for the comma list of the Broken Symmetry box.
  An entry is a label ("Fe1"), a label with the number of its symmetry copy in the cluster ("Fe1#2"), or "#n",
  the n-th atom of the .xyz counted from 1. A label with several copies flips the first one only: for a dimer whose
  two metals are symmetry images of one atom that is the antiferromagnetic determinant, and the total density
  stays symmetric, so the HAR of the asymmetric unit is unaffected by which copy was chosen."""
  sites = _xyz_site_labels(xyz_fn, n_qm)
  idx = []
  for entry in [e.strip() for e in spec.replace(";", ",").split(",") if e.strip()]:
    label, _, copy = entry.partition("#")
    if label == "":
      k = int(copy) - 1
      if not 0 <= k < len(sites):
        olx.Echo("Broken Symmetry: %s is not an atom of the %d-atom fragment" % (entry, len(sites)), m="error")
        continue
      idx.append(k)
      continue
    hits = [i for i, l in enumerate(sites) if l is not None and l.lower() == label.lower()]
    k = int(copy) - 1 if copy else 0
    if not hits or not 0 <= k < len(hits):
      olx.Echo("Broken Symmetry: %s is not in the QM fragment (%d copies of %s)! Check the atom list in the ORCA settings" % (entry, len(hits), label), m="error")
      continue
    if len(hits) > 1 and not copy:
      print("Broken Symmetry: %s occurs %d times in the fragment (symmetry copies, ORCA atoms %s); flipping ORCA atom %d only, use %s#2 etc. for another copy"
            % (label, len(hits), ",".join(str(h) for h in hits), hits[0], label))
    idx.append(hits[k])
  return sorted(set(idx))

def _numbers_in(text):
  """Every token of text that parses as a float, in order."""
  values = []
  for token in text.split():
    try:
      values.append(float(token))
    except ValueError:
      pass
  return values


def check_ptb_wavefunction(log_text):
  """Reject a pTB run that finished cleanly but produced no electrons.

  pTB prints its timings and exits 0 even when a NaN has reached the orbital
  energies. The Fermi smearing then returns zero occupations, printmos writes
  them to the .xtb file, and NoSpherA2 partitions a density of no electrons:
  every atom comes out carrying exactly its (ECP reduced) nuclear charge, and
  the refinement diverges with nothing in any log naming the cause.
  """
  occupations = []
  energies = []
  for line in log_text.splitlines():
    if "frontier MO occupations" in line:
      occupations = _numbers_in(line.split(":", 1)[-1])
    elif "level energies" in line:
      energies = _numbers_in(line.split(":", 1)[-1])
  nan_energies = any(e != e for e in energies) or "NaN" in "".join(
    l for l in log_text.splitlines() if "level energies" in l)
  no_electrons = bool(occupations) and not any(o > 0 for o in occupations)
  if nan_energies or no_electrons:
    print("-- pTB finished, but its wavefunction is empty:")
    for line in log_text.splitlines():
      if "frontier MO occupations" in line or "level energies" in line:
        print("--   " + line.strip())
    print("-- Refusing to build a .tsc from it. Please re-run the wavefunction.")
    OV.SetVar('NoSpherA2-Error', "pTB")
    raise NameError('pTB returned a wavefunction with zero MO occupations!')


def _find_basis_file(basis_dir, basis_name):
  """Return the path to a basis set file, matching case-insensitively."""
  direct = os.path.join(basis_dir, basis_name)
  if os.path.exists(direct):
    return direct
  lower = basis_name.lower()
  for fn in os.listdir(basis_dir):
    if fn.lower() == lower:
      return os.path.join(basis_dir, fn)
  return direct  # not found; let the caller raise a natural error


def _read_atom_basis(basis_fh, element, basis_name):
  """Locate one element in an open basis-set file and return its shells.

  Returns a list of (shell_type, [(exp_str, coeff_str), ...]).
  Raises RecursionError if the element is not found.
  """
  temp_atom = element + ":" + basis_name
  fmt = ""
  basis_fh.seek(0, 0)
  while True:
    line = basis_fh.readline()
    if not line:
      raise RecursionError(f"Atom {element!r} not found in basis set!")
    if not line.strip() or line[0] == "!":
      continue
    if "keys=" in line:
      kl = line.split(" ")
      fmt = kl[kl.index("keys=") + 2]
    # Whole header token: a substring test lets "I:" hit "Li:" and "U:" hit "Cu:"
    if line.split()[0].lower() == temp_atom.lower():
      break
  line_run = basis_fh.readline()
  if "{" in line_run:
    line_run = basis_fh.readline()
  shells = []
  while "}" not in line_run:
    parts = line_run.split()
    if not parts:
      line_run = basis_fh.readline()
      continue
    if fmt == "turbomole=":
      n_prim, shell_type = int(parts[0]), parts[1].upper()
    elif fmt == "gamess-us=":
      n_prim, shell_type = int(parts[1]), parts[0].upper()
    else:
      line_run = basis_fh.readline()
      continue
    primitives = []
    for _ in range(n_prim):
      cols = basis_fh.readline().replace("D", "E").split()
      if fmt == "turbomole=":
        primitives.append((cols[0], cols[1]))
      else:  # gamess-us: cols[0] is seq-index
        primitives.append((cols[1], cols[2]))
    shells.append((shell_type, primitives))
    line_run = basis_fh.readline()
  return shells


_PYSCF_MOMENTUM = {"S": "0", "P": "1", "D": "2", "F": "3"}


def _write_atom_basis_orca(fh, element, shells):
  """Write one element's basis in ORCA %basis newgto format."""
  fh.write("newgto " + element + "\n")
  for shell_type, primitives in shells:
    fh.write("    " + shell_type + "   " + str(len(primitives)) + "\n")
    for n, (exp, coeff) in enumerate(primitives):
      fh.write("  " + str(n + 1) + "   " + exp + "  " + coeff + "\n")
  fh.write("end\n")


def _write_orca_basis_block(fh, basis_dir, basis_name, elements):
  """Write the %basis block: Adv. Basis overrides from BSE, the selected basis file for the remaining elements.

  Shared by the plain and the Crystal-QMMM input, which once skipped the overrides (SARC on U was dropped)."""
  elements = list(elements)
  fh.write("%basis\n")
  if nsa2_get_param("basis_adv"):
    try:
      for Z, basis_BSE in basis_set_api.parse_basis_overrides(nsa2_get_param("basis_adv_string")).items():
        gtoinp = BSE.get_BSE_Z_basis_source(Z, basis_BSE)
        print("BSE input for Z =", Z, ":", gtoinp)
        for line in gtoinp:
          fh.write(line)
        fh.write("\n")
        if ELEMENTS[Z] in elements:
          elements.remove(ELEMENTS[Z])
    except Exception as error:
      olx.Echo("Error parsing basis string: %s" % error, m="error")
  with open(_find_basis_file(basis_dir, basis_name), "r") as basis:
    for element in elements:
      _write_atom_basis_orca(fh, element, _read_atom_basis(basis, element, basis_name))
  fh.write("end\n")


def _write_atom_basis_gaussian(fh, element, shells):
  """Write one element's basis in Gaussian gen format."""
  fh.write(element + " 0\n")
  for shell_type, primitives in shells:
    fh.write("   " + shell_type + " " + str(len(primitives)) + " 1.0\n")
    for exp, coeff in primitives:
      fh.write(exp + " " + coeff + "\n")
  fh.write("****\n")


def _write_atom_basis_pyscf(fh, element, shells):
  """Write one element's basis in pySCF dict-literal format."""
  fh.write("'" + element + "': [")
  for shell_type, primitives in shells:
    momentum = _PYSCF_MOMENTUM.get(shell_type, "0")
    fh.write("[" + momentum + ",")
    for exp, coeff in primitives:
      fh.write("\n                (" + exp + ", " + coeff + "),")
    fh.write("],\n")
  fh.write("],\n")


class wfn_Job(object):
  """This class is used to create a job for a specific wavefunction software."""
  def __init__(self, parent, name, _dir, soft=None):                 
    self.parent = parent
    self.name = name
    full_dir = '.'
    self.full_dir = full_dir
    if _dir != '':
      self.full_dir = _dir
      full_dir = _dir
    self.software = soft
    self.input_fn = None

    if not os.path.exists(full_dir):
      return

    try:
      os.mkdir(self.full_dir)
    except Exception:
      pass
    tries = 0
    while not os.path.exists(self.full_dir) and tries < 5:
      try:
        os.mkdir(self.full_dir)
        break
      except Exception:
        time.sleep(0.1)
        tries += 1
        pass
    time.sleep(0.1)
    self.origin_folder = OV.FilePath()

  def write_xyz_file(self, normalize_h_isotopes=False):
    coordinates_fn = os.path.join(self.full_dir, self.name) + ".xyz"
    if os.path.exists(coordinates_fn): #This could be the case e.g. if disorder already prepared files
      return
    olx.Kill("$Q")
    olx.File(coordinates_fn,p=10)
    if normalize_h_isotopes:
      self._normalize_xyz_h_isotopes(coordinates_fn)

  def _normalize_xyz_h_isotopes(self, coordinates_fn):
    with open(coordinates_fn, "r", encoding="utf-8", errors="replace") as xyz_file:
      xyz_lines = xyz_file.readlines()

    normalized_lines = xyz_lines[:2]
    for line in xyz_lines[2:]:
      atom = line.split()
      if atom and atom[0] in ("D", "T"):
        atom[0] = "H"
        line = "  ".join(atom) + "\n"
      normalized_lines.append(line)

    with open(coordinates_fn, "w", encoding="utf-8", errors="replace") as xyz_file:
      xyz_file.writelines(normalized_lines)

  def _normalize_occ_keyword(self, value):
    return str(value).strip().replace("_", "-").lower()

  def _get_occ_df_basis(self, basis_name):
    allowed_df_basis = {
      "def2-universal-jkfit",
      "cc-pvtz-jkfit",
      "cc-pvqz-jkfit",
    }

    selected_df_basis = self._normalize_occ_keyword(nsa2_get_param('OCC_df_basis'))
    if selected_df_basis in allowed_df_basis:
      return selected_df_basis

    basis_key = self._normalize_occ_keyword(basis_name)
    if basis_key.startswith("cc-pvqz"):
      return "cc-pvqz-jkfit"
    if basis_key.startswith("cc-pvtz"):
      return "cc-pvtz-jkfit"
    return "def2-universal-jkfit"

  def _get_occ_grid_settings(self):
    grid_accuracy = nsa2_get_param('becke_accuracy')
    grid_map = {
      "Low": (86, 110, "1e-4"),
      "Normal": (194, 230, "1e-6"),
      "High": (266, 302, "1e-10"),
      "Max": (590, 974, "1e-15"),
    }
    return grid_map.get(grid_accuracy, grid_map["Normal"])

  def write_occ_input(self, xyz, basis_name=None, method=None, charge=None, mult=None):
    if xyz:
      self.write_xyz_file(normalize_h_isotopes=True)

    self.input_fn = os.path.join(self.full_dir, self.name) + ".toml"
    if basis_name is None:
      basis_name = nsa2_get_param('basis_name')
    basis_name = basis_name.lower()
    if method is None:
      method = nsa2_get_param('method')
    if charge is None:
      charge = nsa2_get_param('charge')
    if mult is None:
      mult = nsa2_get_param('multiplicity')

    min_angular, max_angular, radial_precision = self._get_occ_grid_settings()
    df_basis = self._get_occ_df_basis(basis_name)
    input_xyz = os.path.join(self.full_dir, self.name) + ".xyz"

    with open(self.input_fn, "w", encoding="utf-8", errors="replace") as inp:
      inp.write(f"threads = {nsa2_get_param('ncpus')}\n\n")
      inp.write("[scf]\n")
      inp.write(f'input = "{input_xyz.replace(chr(92), chr(92)+chr(92))}"\n')
      inp.write(f'method = "{self._normalize_occ_keyword(method)}"\n')
      inp.write(f'basis = "{self._normalize_occ_keyword(basis_name)}"\n')
      inp.write(f'charge = {int(charge)}\n')
      inp.write(f'multiplicity = {int(mult)}\n')
      inp.write("spherical = true\n")
      # a list: occ's toml reader only honours the scalar form inside the
      # array branch, so a bare "fchk" falls through to the json default
      inp.write('output = ["fchk"]\n')
      inp.write(f'df-basis = "{df_basis}"\n')
      inp.write(f'dft_grid_max_angular = {max_angular}\n')
      inp.write(f'dft_grid_min_angular = {min_angular}\n')
      inp.write(f'dft_grid_radial_precision = {radial_precision}\n')
    
  def write_input(self, xyz=True, basis=None, method=None, relativistic=None, charge=None, mult=None, strategy=None, conv=None, part=None, damp=None, cover=True, embed=True):
    # embedding builds its cluster from the whole displayed model: never for one PART of a
    # disordered structure (no asu.xyz is written there, and the GUI hides the switch) nor when the caller says no;
    # a disordered structure gets the switch turned off so the header and CIF do not claim an embedding
    if OV.ListParts() and nsa2_get_param('ORCA_USE_CRYSTAL_QMMM'):
      nsa2_set_param('ORCA_USE_CRYSTAL_QMMM', False)
    embedding = embed and is_orca_new(self.software) \
                and nsa2_get_param('ORCA_USE_CRYSTAL_QMMM')
    if self.software == "ORCA":
      self.write_orca_input(xyz, basis, method, relativistic, charge, mult, strategy, conv, part)
    elif is_orca_new(self.software):
      if embedding:
        try:
          self.write_orca_crystal_input(xyz)
        except RuntimeError as e:
          # a structure the embedding cannot cluster falls back to the gas phase instead of failing;
          # the switch goes off so the CIF and the GUI do not claim an embedding that did not happen
          print("%s\nEmbedding switched off, writing a gas-phase ORCA input" % e)
          nsa2_set_param('ORCA_USE_CRYSTAL_QMMM', False)
          embedding = False
      if not embedding:
        self.write_orca_input(xyz, basis, method, relativistic, charge, mult, strategy, conv, part)
    elif self.software == "Gaussian03" or self.software == "Gaussian09" or self.software == "Gaussian16":
      self.write_gX_input(xyz, basis, method, relativistic, charge, mult, part)
    elif self.software == "pySCF":
      self.write_pyscf_script(xyz, basis, method, relativistic, charge, mult, damp, part)
    elif self.software == "ELMOdb":
      self.write_elmodb_input(xyz)
    elif self.software == "Psi4":
      self.write_psi4_input(xyz)
    elif self.software == "OCC":
      self.write_occ_input(xyz, basis, method, charge, mult)
    elif self.software == "Thakkar IAM" or self.software == "SALTED":
      self.write_xyz_file()
    elif self.software == "xTB" or self.software == "pTB":
      if xyz:
        self.write_xyz_file(normalize_h_isotopes=True)
    else: 
      olx.Echo("Wavefunction software not recognized. Please select a valid software. No input file written.", m="error")
      return
    # the QM subunit of an embedding run is asu.xyz; the checked file is what the QM code will see
    fn = os.path.join(self.full_dir, self.name) + ".xyz"
    if embedding:
      fn = os.path.join(self.full_dir, "asu") + ".xyz"
    if os.path.exists(fn):
      _check_fragment(fn, charge, mult, parity=self.software not in ("Thakkar IAM", "SALTED"), cover=cover)

  def write_elmodb_input(self,xyz):
    if xyz:
      self.write_xyz_file()
    self.input_fn = os.path.join(self.full_dir, self.name) + ".inp"
    inp = open(self.input_fn,"w")
    basis_name = nsa2_get_param('basis_name').lower()
    elmodb_libs = None
    if sys.platform[:3] == "win":
      temp = self.parent.elmodb_lib
      drive = temp[0].lower()
      folder = temp[2:]
      elmodb_libs = "/mnt/"+drive+folder.replace('\\' , r'/')
    else:
      elmodb_libs = self.parent.elmodb_lib
    inp.write(" $INPUT_METHOD" +  '\n' + "   job_title='"  + self.name + "'" + '\n' + "   iprint_level=0" + '\n')
    inp.write("   basis_set='"  + basis_name + "'" + '\n' +  "   xyz=.true." + '\n' +  "   wfx=.true." + '\n')
    inp.write("   lib_path='" + elmodb_libs + "'" + '\n')
    inp.write("   bset_path='" + elmodb_libs + "'" + '\n')
    inp.write(" $END" + '\n')
    inp.write(" " + '\n')
    inp.write(" $INPUT_STRUCTURE" +  '\n' + "   pdb_file='"  + self.name + ".pdb'" '\n' + "   xyz_file='"  + self.name + ".xyz'" + '\n')
    charge = nsa2_get_param('charge')
    if charge != '0':
      inp.write("   icharge=" + charge + '\n')
    ssbond = nsa2_get_param('ELMOdb.ssbond')
    if ssbond:
      nssbond = nsa2_get_param('ELMOdb.nssbond')
      inp.write("   nssbond=" + nssbond + '\n')
    cycl = nsa2_get_param('ELMOdb.cycl')
    if cycl:
      ncycl = nsa2_get_param('ELMOdb.ncycl')
      inp.write("   ncycl=" + ncycl + '\n')
    tail = nsa2_get_param('ELMOdb.tail')
    if tail:
      maxtail = nsa2_get_param('ELMOdb.maxtail')
      inp.write("   ntail=" + str(maxtail) + '\n')
      resnames = nsa2_get_param('ELMOdb.str_resname')
      resnames = resnames.split(';')
      nat = nsa2_get_param('ELMOdb.str_nat')
      nat = nat.split(';')
      nfrag = nsa2_get_param('ELMOdb.str_nfrag')
      nfrag = nfrag.split(';')
      ncltd = nsa2_get_param('ELMOdb.str_ncltd')
      ncltd = ncltd.split(';')
      specac = nsa2_get_param('ELMOdb.str_specac')
      specac = specac.split(';')
      exbsinp = nsa2_get_param('ELMOdb.str_exbsinp')
      exbsinp = exbsinp.split(';')
      fraginp = nsa2_get_param('ELMOdb.str_fraginp')
      fraginp = fraginp.split(';')
      if int(max(nfrag)) > 50:
        inp.write("   max_frtail=" + str(max(nfrag)) + '\n')
      if int(max(nat)) > 50:
        inp.write("   max_atail=" + str(max(nat)) + '\n')
    spect = nsa2_get_param('ELMOdb.spect')
    nspect = nsa2_get_param('ELMOdb.nspect')
    if spect:
      inp.write("   nspec=" + str(nspect) + '\n')
    inp.write(" $END" + '\n')
    inp.write(" " + '\n')

    if tail:
      # use default values if lists are too short
      if len(resnames) < maxtail:
        diff = maxtail - len(resnames)
        for i in range(diff):
          resnames.append('???')
      if len(nat) < maxtail:
        diff = maxtail - len(nat)
        for i in range(diff):
          nat.append('0')
      if len(nfrag) < maxtail:
        diff = maxtail - len(nfrag)
        for i in range(diff):
          nfrag.append('1')
      if len(ncltd) < maxtail:
        diff = maxtail - len(ncltd)
        for i in range(diff):
          ncltd.append(False)
      if len(specac) < maxtail:
        diff = maxtail - len(specac)
        for i in range(diff):
          specac.append(False)
      if len(exbsinp) < maxtail:
        diff = maxtail - len(exbsinp)
        for i in range(diff):
          exbsinp.append('')
      if len(fraginp) < maxtail:
        diff = maxtail - len(fraginp)
        for i in range(diff):
          fraginp.append('0')

      for i in range(0,maxtail):
        control = ""
        control = control + str(resnames[i])  + ' ' + str(nat[i]) + ' ' + str(nfrag[i]) + ' '
        if specac[i] == "True":
          control += ".t. "
        else:
          control += ".f. "
        if ncltd[i] == "True":
          control += ".t. "
        else:
          control += ".f. "
        inp.write('  ' + control + '\n' + ' ' + '\n' )
        if nat[i] != "0":
          inp.write( str(exbsinp[i]) + ' ' + '\n')
        inp.write(" " + '\n' + str(fraginp[i])+ '\n' + ' ' + '\n')
      if spect:
        inp.write(" " + '\n' + nsa2_get_param('ELMOdb.specinp') + '\n' + ' ' + '\n')
      if basis_name == "extrabasis":
        if os.path.exists(os.path.join(self.origin_folder,"extrabasis")):
          shutil.copy(os.path.join(self.origin_folder,"extrabasis"),os.path.join(self.full_dir,"extrabasis"))
        else:
          OV.SetVar('NoSpherA2-Error',"ELMOdb")
          raise NameError('No extrabasis file available!')
    if ssbond:
      inp.write(" " + '\n' + nsa2_get_param('ELMOdb.ssbondinp') + '\n' + ' ' + '\n')
    if cycl:
      inp.write(" " + '\n' + nsa2_get_param('ELMOdb.cyclinp') + '\n' + ' ' + '\n')
    inp.close()


  def write_gX_input(self,xyz,basis_name=None,method=None,relativistic=None,charge=None,mult=None,part=None):
    coordinates_fn = os.path.join(self.full_dir, self.name) + ".xyz"
    if xyz:
      self.write_xyz_file(True)
    xyz = open(coordinates_fn,"r")
    self.input_fn = os.path.join(self.full_dir, self.name) + ".com"
    com = open(self.input_fn,"w")
    if basis_name is None:
      basis_name = nsa2_get_param("basis_name")
    basis_name = basis_name.lower()
    basis_set_fn = _find_basis_file(self.parent.basis_dir, basis_name)
    basis = open(basis_set_fn,"r")
    chk_destination = "%chk=./" + self.name + ".chk"
    if nsa2_get_param('ncpus') != '1':
      cpu = "%nproc=" + nsa2_get_param('ncpus')
    else:
      cpu = "%nproc=1"
    mem = "%mem=" + nsa2_get_param('mem') + "GB"
    control = "# "
    if method is None:
      method = nsa2_get_param('method')
    if method == "HF":
      control += "rhf"
      method = "RHF"
    else:
      if method == "PBE":
        control += "PBEPBE"
      else:
        control += method
    control += "/gen NoSymm 6D 10F IOp(3/32=2) formcheck output=wfx"
    if method == "BP86" or method == "PBE":
      control += " DensityFit "
    if relativistic is None:
      relativistic = nsa2_get_param('Relativistic')
    if relativistic:
      control = control + " Integral=DKH2"
    Full_HAR = nsa2_get_param('full_HAR')
    run = None
    if Full_HAR:
      run = OV.GetVar('Run_number')
      if run > 1:
        control += " Guess=Read"
    com.write(chk_destination + '\n')
    com.write(cpu + '\n')
    com.write(mem + '\n')
    com.write(control + '\n')
    com.write(" \n")
    title = "Wavefunction calculation for " + self.name + " on a level of theory of " + method + "/" + basis_name
    com.write(title + '\n')
    com.write(" " + '\n')
    if charge is None:
      charge = nsa2_get_param('charge')
    if mult is None:
      mult = nsa2_get_param('multiplicity')
    com.write(charge + " " + mult + '\n')
    atom_list = []
    i = 0
    for line in xyz:
      i = i+1
      if i > 2:
        atom = line.split()
        com.write(line)
        if atom[0] not in atom_list:
          atom_list.append(atom[0])
    xyz.close()
    com.write(" \n")
    for element in atom_list:
      shells = _read_atom_basis(basis, element, basis_name)
      _write_atom_basis_gaussian(com, element, shells)
    basis.close()
    com.write(" \n./%s.wfx\n\n" %self.name)
    com.close()

  def write_grids_4(self, method, grid):
    res = ""
    if method == "M062X":
      if grid == "Normal":
        res += "Grid6 "
      elif grid == "Low":
        res += "Grid5 "
      elif grid == "High":
        res += "Grid7 "
      elif grid == "Max":
        res += "Grid7 "
    else:
      if grid == "Low":
        res += "Grid1 "
      elif grid == "High":
        res += "Grid4 "
      elif grid == "Max":
        res += "Grid7 "
    if method in ORCA_PURE_FUNCTIONALS:
      return res
    else:
      if grid == "Normal":
        res += " NoFinalGridX "
      elif grid == "Low":
        res += " GridX2 NoFinalGridX "
      elif grid == "High":
        res += " GridX5 NoFinalGridX "
      elif grid == "Max":
        res += " GridX9 NoFinalGridX "
      return res

  def write_grids_5(self, method, grid):
    res = ""
    if method == "M062X":
      if grid == "Normal":
        res += "DefGrid3 "
      elif grid == "Low":
        res += "DefGrid2 "
      elif grid == "High":
        res += "DefGrid3 "
      elif grid == "Max":
        res += "DefGrid3 "
    else:
      if grid == "Low":
        res += "DefGrid1 "
      elif grid == "High":
        res += "DefGrid2 "
      elif grid == "Max":
        res += "DefGrid3 "
    if method in ORCA_PURE_FUNCTIONALS:
      return res
    else:
      res += " NoFinalGridX "
      return res

  def _broken_sym(self, xyz_fn, mult, n_qm=None):
    """Broken-symmetry setup shared by the molecular and the CRYSTAL-QMMM writer: (multiplicity to write, restart,
    %scf lines). First cycle: ORCA converges the high-spin determinant of the given multiplicity (11 for two Fe(III)
    d5), flips the spin density on the FlipSpin atoms and converges to FinalMs (0 for +5/2, -5/2). From the second
    HAR cycle on the broken-symmetry orbitals of the last cycle are read and kept at Ms = FinalMs: FlipSpin again
    would first push them back to the high-spin state (hundreds of SCF cycles instead of ~15). n_qm: only the first
    n_qm atoms of xyz_fn are QM atoms (the CRYSTAL-QMMM cluster)."""
    final_ms = str(nsa2_get_param("ORCA_Broken_sym_spin") or "").strip() or "0"
    restart = nsa2_get_param('full_HAR') and software() != "Hybrid" \
      and int(OV.GetVar('Run_number') or 0) > 1 and os.path.exists(os.path.join(self.full_dir, self.name + "2.gbw"))
    if restart:
      mult = int(round(2 * abs(float(final_ms)))) + 1
      print("Broken Symmetry: continuing from the broken-symmetry orbitals of the last cycle at multiplicity %d (Ms = FinalMs)" % mult)
      return mult, True, ""
    flip = _broken_sym_atoms(xyz_fn, str(nsa2_get_param("ORCA_Broken_sym_atoms") or ""), n_qm)
    if not flip:
      OV.SetVar('NoSpherA2-Error', "BrokenSym")
      raise NameError("Broken Symmetry: no atom to flip, check the atom list in the ORCA settings")
    if int(mult) == 1:
      olx.Echo("Broken Symmetry: multiplicity 1 - give the high-spin multiplicity (11 for two high-spin Fe(III)), ORCA flips from that state", m="warning")
    print("Broken Symmetry: high-spin multiplicity %s, FlipSpin %s (ORCA atom numbers, from 0), FinalMs %s" % (mult, ",".join(map(str, flip)), final_ms))
    return mult, False, "   FlipSpin %s\n   FinalMs %s" % (",".join(map(str, flip)), final_ms)

  def write_orca_crystal_input(self,xyz):
    known_charges = {
      "Ca": 2.0,
      "F": -1.0,
      "Na": 1.0,
      "Cl": -1.0,
      "Mg": 2.0,
      "Br": -1.0,
      "K": 1.0,
      "Li": 1.0,
      "Rb": 1.0,
      "Cs": 1.0,
      "Sr": 2.0,
      "Be": 2.0,
      "O": -2.0,
      "Te": -2.0,
      "Se": -2.0,
      "S": -2.0,
      "Pr": 3.0,
      "I": -1.0,
    }
    coordinates_fn1 = os.path.join(self.full_dir, "asu") + ".xyz"
    charge = nsa2_get_param('charge')
    mult = nsa2_get_param('multiplicity')
    olx.Kill("$Q")
    if xyz:
      olx.File(coordinates_fn1, p=10)
    coordinates_fn2 = os.path.join(self.full_dir, self.name) + ".xyz"
    radius = nsa2_get_param("ORCA_CRYSTAL_QMMM_RADIUS")
    qmmmtype = nsa2_get_param("ORCA_CRYSTAL_QMMM_TYPE")
    natoms, nsub, el_list = _crystal_cluster(coordinates_fn1, coordinates_fn2, radius, ionic=(qmmmtype == "Ion"))
    print("Embedding: %d subunits of %d atoms within %s A" % (nsub, natoms, radius))
    print("Embedding: please cite Landeros-Rivera & Kleemiss, J. Appl. Cryst. (2026) 59, 1467-1477, doi:10.1107/S160057672600717X")
    xyz2 = open(coordinates_fn2,"r")
    self.input_fn = os.path.join(self.full_dir, self.name) + ".inp"
    inp = open(self.input_fn,"w")
    basis_name = nsa2_get_param('basis_name').lower()
    ncpus = nsa2_get_param('ncpus')
    if nsa2_get_param('ncpus') != '1':
      cpu = "nprocs " + ncpus
    else:
      cpu = "nprocs 1"
    mem = nsa2_get_param('mem')
    mem_value = float(mem) * 1024 / int(ncpus)
    mem = "%maxcore " + str(mem_value)
    control = "! NoPop MiniPrint 3-21G "
    ECP = False
    if "ecp" in basis_name:
      ECP = True
    if not ECP:
      control += " 3-21G "
    else:
      control += basis_name.replace("ecp-", "") + ' '

    if qmmmtype == "Mol":
      control += "MOL-CRYSTAL-QMMM "
    else:
      control += "IONIC-CRYSTAL-QMMM "
    method = nsa2_get_param('method')
    grid = nsa2_get_param('becke_accuracy')
    mp2_block = ""
    brok_sym = nsa2_get_param('ORCA_use_broken_sym')
    if method == "HF":
      control += "uhf " if brok_sym else "rhf "
      grids = ""
    else:
      if mult != 1 and nsa2_get_param("ORCA_FORCE_ROKS") and not brok_sym:
        control += " ROKS "
      if brok_sym:
        control += " UKS "
      SCNL = nsa2_get_param('ORCA_SCNL')
      if SCNL:
        if method != "wB97X":
          control += method + ' SCNL '
        else:
          control += method + '-V SCNL '
      else:
        if method == "DSD-BLYP":
          control += method + ' D3BJ def2-TZVPP/C '
          mp2_block += "%mp2 Density relaxed RI true end"
        else:
          control += orca_functional_keyword(method) + ' '
      soft = software()
      if is_orca_new(soft):
        grids = self.write_grids_5(method, grid)
      else:
        print("MOL-CRYSTAL-QMMM only works from ORCA 5.0 upwards")
    convergence = nsa2_get_param('ORCA_SCF_Conv')
    if convergence == "NoSpherA2SCF":
      conv = " LooseSCF"
    else:
      conv = convergence
    control += grids + ' ' + conv + ' ' + nsa2_get_param('ORCA_SCF_Strategy')
    relativistic = nsa2_get_param('Relativistic')
    if relativistic:
      control += " DKH2 SARC/J RIJCOSX"
    else:
      control += " def2/J RIJCOSX"
    scf_block = ""
    if brok_sym:
      # the QM subunit is the first natoms of the cluster; the MM copies keep their point charges
      mult, restart, scf_block = self._broken_sym(coordinates_fn2, mult, natoms)
      if restart:
        scf_block = "   Guess MORead\n   MOInp \"%s2.gbw\"" % self.name
    inp.write(control + '\n' + "%pal\n" + cpu + '\n' + "end\n" + mem + '\n' + "%coords\n        CTyp xyz\n        charge " + str(charge) + "\n        mult " + str(mult) + "\n        units angs\n        coords\n")
    inp.writelines(xyz2.readlines()[2:])
    xyz2.close()
    inp.write("   end\nend\n")
    if scf_block:
      inp.write("%%scf\n%s\nend\n" % scf_block)
    if mp2_block != "":
      inp.write(mp2_block+"\n")
    # start charges per element only fit monatomic salts (NaCl); molecular ions like UF6- / PPh4+ get F -1, U 0, P 0,
    # a subunit of -6 that ORCA neutralises by smearing +0.115 over every MM atom. Start neutral instead and let
    # Conv_Charges replace them from cycle 2
    q_sub = sum(known_charges.get(e, 0.0) for e in el_list)
    if abs(q_sub - float(charge)) > 1e-6:
      print("Embedding: element charges give a subunit charge of %+g, not %s: MM start charges set to 0" % (q_sub, charge))
      known_charges = {}
    el_list = sorted(set(el_list))
    if not ECP:
      _write_orca_basis_block(inp, self.parent.basis_dir, basis_name, el_list)
    conv = nsa2_get_param('ORCA_CRYSTAL_QMMM_CONV')
    hflayer = nsa2_get_param('ORCA_CRYSTAL_QMMM_HF_LAYERS')
    ecplayer = nsa2_get_param('ORCA_CRYSTAL_QMMM_ECP_LAYERS')
    inp.write("%qmmm\n")
    inp.write("  NUnitCellAtoms %d\n"%natoms)
    inp.write("  QMAtoms {0:%d} end\n"%(natoms - 1))
    params_filename = self.name + ".ORCAFF.prms"
    if qmmmtype == "Ion":
      inp.write("""
  Conv_Charges true
  Conv_Charges_MaxNCycles 30
  Conv_Charges_ConvThresh %f
  ECPLayers %d
  HFLayers %d
  HFLayerGTO "3-21G"
  Charge_Total 0
  EnforceTotalCharge true
  OuterPCLayers 1
  ORCAFFFilename "%s"
end"""%(float(conv),ecplayer,hflayer,params_filename))
    else:
      inp.write("  Conv_Charges_MaxNCycles 30\n  Conv_Charge_UseQMCoreOnly true\n  Conv_Charges_ConvThresh %f\n  HFLayers %d\nend" % (float(conv), hflayer))
    inp.close()
    if qmmmtype == "Ion":
      import subprocess
      mm_prep_args = []
      mm_prep_args.append(os.path.join(os.path.dirname(self.parent.orca_exe), "orca_mm"))
      if sys.platform[:3] == 'win':
        mm_prep_args[0] += ".exe"
      mm_prep_args.append("-makeff")
      mm_prep_args.append(self.name+".xyz")
      for t in el_list:
        mm_prep_args.append("-CEL")
        mm_prep_args.append(t)
        if t in known_charges:
          mm_prep_args.append(str(known_charges[t]))
        else:
          mm_prep_args.append("0.0")
      if sys.platform[:3] == 'win':
        startinfo = subprocess.STARTUPINFO()
        startinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startinfo.wShowWindow = 0
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        m = subprocess.Popen(mm_prep_args, cwd=self.full_dir,
                             stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT,
                             stdin=subprocess.PIPE,
                             startupinfo=startinfo,
                             creationflags=creationflags)
      else:
        m = subprocess.Popen(mm_prep_args,
                             cwd=self.full_dir,
                             stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT,
                             stdin=subprocess.PIPE)
      while m.poll() is None:
        patient_wait.sleep(1)
      n = os.path.join(self.full_dir, self.name)
      if not os.path.exists(os.path.join(self.full_dir,params_filename)):
        OV.SetVar('NoSpherA2-Error', "NoORCAMMFile")
        raise NameError("No MM File for ORCA file generated!")

  def write_orca_input(self,xyz,basis_name=None,method=None,relativistic=None,charge=None,mult=None,strategy=None,convergence=None,part=None, efield=None):
    coordinates_fn = os.path.join(self.full_dir, self.name) + ".xyz"
    soft = software()
    ECP = False
    if basis_name is None:
      basis_name = nsa2_get_param('basis_name')
    basis_name = basis_name.lower()
    if "ecp" in basis_name:
      ECP = True
    if xyz:
      self.write_xyz_file(True)
    xyz = open(coordinates_fn,"r")
    self.input_fn = os.path.join(self.full_dir, self.name) + ".inp"
    inp = open(self.input_fn,"w")
    if method is None:
      method = nsa2_get_param('method')
    ncpus = nsa2_get_param('ncpus')
    if nsa2_get_param('ncpus') != '1':
      cpu = "nprocs " + ncpus
    else:
      cpu = "nprocs 1"
    mem = nsa2_get_param('mem')
    mem_value = float(mem) * 1024 / int(ncpus)
    mem = "%maxcore " + str(mem_value)
    control = "! NoPop MiniPrint "

    if not ECP:
      control += "3-21G "
    else:
      control += basis_name.replace("ecp-", "") + ' '

    grid = nsa2_get_param('becke_accuracy')
    brok_sym = nsa2_get_param('ORCA_use_broken_sym')
    mp2_block = ""
    if method == "HF":
      if mult != 1 and nsa2_get_param("ORCA_FORCE_ROKS"):
        control += " ROHF "
      elif brok_sym:
        control += " UKS "
      else:
        control += " rhf "
      grids = ""
    else:
      if mult != 1 and nsa2_get_param("ORCA_FORCE_ROKS"):
        control += " ROKS "
      if brok_sym:
        control += " UKS "
      if soft == "Hybrid":
        soft = str(nsa2_get_param("Hybrid.software_Part%d"%part))
        soft = soft.lstrip()
      elif soft == "fragHAR":
        soft = "ORCA 5.0"
      if is_orca_new(soft):
        SCNL = nsa2_get_param('ORCA_SCNL')
        if OV.GetParam('snum.NoSpherA2.ORCA_screen_libxc'):
          control += "LibXC(B97M-V) "
        if SCNL:
          if method != "wB97X":
            control += method + ' SCNL '
          else:
            control += method + '-V SCNL '
        else:
          if method == "DSD-BLYP":
            control += method + ' D3BJ def2-TZVPP/C '
            mp2_block += "%mp2 Density relaxed RI true end"
          else:
            control += orca_functional_keyword(method) + ' '
        grids = self.write_grids_5(method, grid)
      else:
        control += method + ' '
        grids = self.write_grids_4(method, grid)
    if convergence is None:
      convergence = nsa2_get_param('ORCA_SCF_Conv')
    if convergence == "NoSpherA2SCF":
      conv = "LooseSCF"
    else:
      conv = convergence
    if strategy is None:
      strategy = nsa2_get_param('ORCA_SCF_Strategy')
    control += grids + conv + ' ' + strategy
    if relativistic is None:
      relativistic = nsa2_get_param('Relativistic')
    if method in ORCA_PURE_FUNCTIONALS:
      if relativistic:
        t = nsa2_get_param('ORCA_Relativistic')
        if t == "DKH2":
          control += " DKH2 SARC/J RI"
        elif t == "ZORA":
          control += " ZORA SARC/J RI"
        elif t == "ZORA/RI":
          control += " ZORA/RI SARC/J RI"
        elif t == "IORA":
          control += " IORA SARC/J RI"
        else:
          control += " IORA/RI SARC/J RI"
      else:
        control += " def2/J RI"
    else:
      if relativistic:
        t = nsa2_get_param('ORCA_Relativistic')
        if t == "DKH2":
          control += " DKH2 SARC/J RIJCOSX"
        elif t == "ZORA":
          control += " ZORA SARC/J RIJCOSX"
        elif t == "IORA":
          control += " IORA SARC/J RIJCOSX"        
        elif t == "ZORA/RI":
          control += " ZORA/RI SARC/J RIJCOSX"
        elif t == "IORA/RI":
          control += " IORA/RI SARC/J RIJCOSX"
        else:
          print("============= Relativity kind not known! Will use ZORA! =================")
          control += " ZORA SARC/J RIJCOSX"
      else:
        control += " def2/J RIJCOSX"
    Solvation = nsa2_get_param('ORCA_Solvation')
    cpcm_block = ""
    if Solvation == "Custom":
      cpcm_block = f"""
      %cpcm
        epsilon {nsa2_get_param('ORCA_Solvation_CPCM_epsilon')}
        refrac  {nsa2_get_param('ORCA_Solvation_CPCM_refrac')}
        rsolv   {nsa2_get_param('ORCA_Solvation_CPCM_rsolv')}
      end"""
    elif Solvation and Solvation != "Vacuum":
      # blank after reset_unused_generator_flags (Hybrid, a tsc source): no
      # solvation rather than an empty CPCM()
      control += f" CPCM({Solvation}) "
    GBW_file = nsa2_get_param("ORCA_USE_GBW")
    if not is_orca_new():
      GBW_file = False
    if not GBW_file:
      control += " AIM "
    if charge is None:
      charge = nsa2_get_param('charge')
    if mult is None:
      mult = nsa2_get_param('multiplicity')
    if mult == 0:
      mult = 1
    bs_scf = ""
    if brok_sym:
      mult, _, bs_scf = self._broken_sym(coordinates_fn, mult)
    inp.write(textwrap.dedent(f"""\
      {control}
      %pal
        {cpu}
      end
      {mem}{cpcm_block}
      %coords
        CTyp xyz
        charge {charge}
        mult {mult}
        units angs
        coords
    """))
    atom_list = []
    i = 0
    for line in xyz:
      i = i+1
      if i > 2:
        atom = line.split()
        inp.write(line)
        if atom[0] not in atom_list:
          atom_list.append(atom[0])
    xyz.close()
    inp.write("   end\nend\n")
    if mp2_block != "":
      inp.write(mp2_block+'\n')
    if not ECP:
      _write_orca_basis_block(inp, self.parent.basis_dir, basis_name, atom_list)
    Full_HAR = nsa2_get_param('full_HAR')
    run = None
    damping = nsa2_get_param('ORCA_DAMP')
    scf_block = ""
    if damping:
      scf_block += "   CNVZerner true\n"
      if strategy == "SlowConv":
        scf_block += "   DampMax 0.9\n"
      elif strategy == "VerySlowConv":
        scf_block += "   DampMax 0.975\n"
      elif strategy == "NormalConv":
        scf_block += "   DampMax 0.8\n"
      elif strategy == "EasyConv":
        scf_block += "   DampMax 0.72\n"
    if efield is not None:
      amp = float(efield[1:])
      direction = efield[0]
      if direction == "x":
        scf_block += f"    EField {amp}, 0.0, 0.0\n"
      elif direction == "y":
        scf_block += f"    EField 0.0, {amp}, 0.0\n"
      elif direction == "z":
        scf_block += f"    EField 0.0, 0.0, {amp}\n"
      if direction != "0":
        scf_block += "   Guess MORead\n   MOInp \"zero.gbw\"\n"
    if Full_HAR:
      run = int(OV.GetVar('Run_number'))
      source = software()
      if source == "Hybrid":
        run = 0
      if run > 1:
        if os.path.exists(os.path.join(self.full_dir, self.name + "2.gbw")):
          scf_block += f"   Guess MORead\n   MOInp \"{self.name}2.gbw\""
          if convergence == "NoSpherA2SCF":
            scf_block += "\n   TolE 3E-5\n   TolErr 1E-4\n   TolRMSP 1E-6\n   TolMAXP 1E-5\n    Thresh 1E-9\n   TolG 3E-4\n   TolX 3E-4"
        elif convergence == "NoSpherA2SCF":
          scf_block += "   TolE 3E-5\n   TolErr 1E-4\n   TolRMSP 1E-6\n   TolMAXP 1E-5\n   Thresh 1E-9\n   TolG 3E-4\n   TolX 3E-4"
      else:
        if convergence == "NoSpherA2SCF":
          scf_block += "   TolE 3E-5\n   TolErr 1E-4\n   TolRMSP 1E-6\n   TolMAXP 1E-5\n   Thresh 1E-9\n   TolG 3E-4\n   TolX 3E-4"
    else:
      if convergence == "NoSpherA2SCF":
        scf_block += "   TolE 3E-5\n   TolErr 1E-4\n   TolRMSP 1E-6\n   TolMAXP 1E-5\n   Thresh 1E-9\n   TolG 3E-4\n   TolX 3E-4"
    if bs_scf:
      scf_block += "\n" + bs_scf
    if scf_block != "":
      inp.write(f"%scf\n{scf_block}\nend\n")
    if OV.GetParam("snum.NoSpherA2.ORCA_screen_libxc"):
      inp.write(f'''%method
  ExtParamXC "_cx01" {OV.GetVar("ORCA_B97_Parameter_1")}
  ExtParamXC "_cx02" {OV.GetVar("ORCA_B97_Parameter_2")}
  ExtParamXC "_cx10" {OV.GetVar("ORCA_B97_Parameter_3")}
end\n''')
    inp.close()

  def write_psi4_input(self,xyz, basis_name=None, charge = None):
    """Write a Psi4 input file.
    
    This function handles the writing of input files for Psi4 calculations.
    It takes into account the basis set, charge, multiplicity, and other parameters.
    """
    if xyz:
      self.write_xyz_file()
      coordinates_fn = os.path.join(self.full_dir, self.name) + ".xyz"
      pbc = nsa2_get_param('pySCF_PBC')
      if pbc:
        olex.m("pack cell")
      if xyz:
        self.write_xyz_file()
      xyz = open(coordinates_fn,"r")
      self.input_fn = os.path.join(self.full_dir, self.name) + ".py"
      inp = open(self.input_fn,"w")
      if basis_name is None:
        basis_name = nsa2_get_param('basis_name')
      basis_name = basis_name.lower()
      basis_set_fn = _find_basis_file(self.parent.basis_dir, basis_name)
      basis = open(basis_set_fn,"r")
      ncpus = nsa2_get_param('ncpus')
      if charge is None:
        charge = int(nsa2_get_param('charge'))
      mem = nsa2_get_param('mem')
      mem_value = float(mem) * 1024
      if not pbc:
        inp.write("#!/usr/bin/env python\n%s\n\nfrom pyscf import gto, scf, dft, lib\n"%fixed_wfn_function)
        inp.write("lib.num_threads(%s)\nmol = gto.M(\n  atom = '''"%ncpus)
        atom_list = []
        i = 0
        for line in xyz:
          i = i+1
          if i > 2:
            atom = line.split()
            inp.write(line)
            if atom[0] not in atom_list:
              atom_list.append(atom[0])
        xyz.close()
        inp.write("'''\n  basis = '''")
        for element in atom_list:
          shells = _read_atom_basis(basis, element, basis_name)
          _write_atom_basis_pyscf(inp, element, shells)
        basis.close()
        inp.write("'''\n  charge = %d\n  spin = %d\n  unit = 'Ang'\n)\n\n"% (charge, mult))
        inp.write("mf = dft.RKS(mol, xc='%s')\n"%method)
        inp.write("mf.kernel()\n")
        inp.close()


  def write_pyscf_script(self,xyz,basis_name=None,method=None,relativistic=None,charge=None,mult=None,damp=None,part=None):
    solv_epsilon = {
      "Water"                          :78.3553,
      "Acetonitrile"                   :35.688 ,
      "Methanol"                       :32.613 ,
      "Ethanol"                        :24.852 ,
      "IsoQuinoline"                   :11.00  ,
      "Quinoline"                      :9.16   ,
      "Chloroform"                     :4.7113 ,
      "DiethylEther"                   :4.2400 ,
      "Dichloromethane"                :8.93   ,
      "DiChloroEthane"                 :10.125 ,
      "CarbonTetraChloride"            :2.2280 ,
      "Benzene"                        :2.2706 ,
      "Toluene"                        :2.3741 ,
      "ChloroBenzene"                  :5.6968 ,
      "NitroMethane"                   :36.562 ,
      "Heptane"                        :1.9113 ,
      "CycloHexane"                    :2.0165 ,
      "Aniline"                        :6.8882 ,
      "Acetone"                        :20.493 ,
      "TetraHydroFuran"                :7.4257 ,
      "DiMethylSulfoxide"              :46.826 ,
      "Argon"                          :1.430  ,
      "Krypton"                        :1.519  ,
      "Xenon"                          :1.706  ,
      "n-Octanol"                      :9.8629 ,
      "1,1,1-TriChloroEthane"          :7.0826 ,
      "1,1,2-TriChloroEthane"          :7.1937 ,
      "1,2,4-TriMethylBenzene"         :2.3653 ,
      "1,2-DiBromoEthane"              :4.9313 ,
      "1,2-EthaneDiol"                 :40.245 ,
      "1,4-Dioxane"                    :2.2099 ,
      "1-Bromo-2-MethylPropane"        :7.7792 ,
      "1-BromoOctane"                  :5.0244 ,
      "1-BromoPentane"                 :6.269  ,
      "1-BromoPropane"                 :8.0496 ,
      "1-Butanol"                      :17.332 ,
      "1-ChloroHexane"                 :5.9491 ,
      "1-ChloroPentane"                :6.5022 ,
      "1-ChloroPropane"                :8.3548 ,
      "1-Decanol"                      :7.5305 ,
      "1-FluoroOctane"                 :3.89   ,
      "1-Heptanol"                     :11.321 ,
      "1-Hexanol"                      :12.51  ,
      "1-Hexene"                       :2.0717 ,
      "1-Hexyne"                       :2.615  ,
      "1-IodoButane"                   :6.173  ,
      "1-IodoHexaDecane"               :3.5338 ,
      "1-IodoPentane"                  :5.6973 ,
      "1-IodoPropane"                  :6.9626 ,
      "1-NitroPropane"                 :23.73  ,
      "1-Nonanol"                      :8.5991 ,
      "1-Pentanol"                     :15.13  ,
      "1-Pentene"                      :1.9905 ,
      "1-Propanol"                     :20.524 ,
      "2,2,2-TriFluoroEthanol"         :26.726 ,
      "2,2,4-TriMethylPentane"         :1.9358 ,
      "2,4-DiMethylPentane"            :1.8939 ,
      "2,4-DiMethylPyridine"           :9.4176 ,
      "2,6-DiMethylPyridine"           :7.1735 ,
      "2-BromoPropane"                 :9.3610 ,
      "2-Butanol"                      :15.944 ,
      "2-ChloroButane"                 :8.3930 ,
      "2-Heptanone"                    :11.658 ,
      "2-Hexanone"                     :14.136 ,
      "2-MethoxyEthanol"               :17.2   ,
      "2-Methyl-1-Propanol"            :16.777 ,
      "2-Methyl-2-Propanol"            :12.47  ,
      "2-MethylPentane"                :1.89   ,
      "2-MethylPyridine"               :9.9533 ,
      "2-NitroPropane"                 :25.654 ,
      "2-Octanone"                     :9.4678 ,
      "2-Pentanone"                    :15.200 ,
      "2-Propanol"                     :19.264 ,
      "2-Propen-1-ol"                  :19.011 ,
      "3-MethylPyridine"               :11.645 ,
      "3-Pentanone"                    :16.78  ,
      "4-Heptanone"                    :12.257 ,
      "4-Methyl-2-Pentanone"           :12.887 ,
      "4-MethylPyridine"               :11.957 ,
      "5-Nonanone"                     :10.6   ,
      "AceticAcid"                     :6.2528 ,
      "AcetoPhenone"                   :17.44  ,
      "a-ChloroToluene"                :6.7175 ,
      "Anisole"                        :4.2247 ,
      "Benzaldehyde"                   :18.220 ,
      "BenzoNitrile"                   :25.592 ,
      "BenzylAlcohol"                  :12.457 ,
      "BromoBenzene"                   :5.3954 ,
      "BromoEthane"                    :9.01   ,
      "Bromoform"                      :4.2488 ,
      "Butanal"                        :13.45  ,
      "ButanoicAcid"                   :2.9931 ,
      "Butanone"                       :18.246 ,
      "ButanoNitrile"                  :24.291 ,
      "ButylAmine"                     :4.6178 ,
      "ButylEthanoate"                 :4.9941 ,
      "CarbonDiSulfide"                :2.6105 ,
      "Cis-1,2-DiMethylCycloHexane"    :2.06   ,
      "Cis-Decalin"                    :2.2139 ,
      "CycloHexanone"                  :15.619 ,
      "CycloPentane"                   :1.9608 ,
      "CycloPentanol"                  :16.989 ,
      "CycloPentanone"                 :13.58  ,
      "Decalin-mixture"                :2.196  ,
      "DiBromomEthane"                 :7.2273 ,
      "DiButylEther"                   :3.0473 ,
      "DiEthylAmine"                   :3.5766 ,
      "DiEthylSulfide"                 :5.723  ,
      "DiIodoMethane"                  :5.32   ,
      "DiIsoPropylEther"               :3.38   ,
      "DiMethylDiSulfide"              :9.6    ,
      "DiPhenylEther"                  :3.73   ,
      "DiPropylAmine"                  :2.9112 ,
      "e-1,2-DiChloroEthene"           :2.14   ,
      "e-2-Pentene"                    :2.051  ,
      "EthaneThiol"                    :6.667  ,
      "EthylBenzene"                   :2.4339 ,
      "EthylEthanoate"                 :5.9867 ,
      "EthylMethanoate"                :8.3310 ,
      "EthylPhenylEther"               :4.1797 ,
      "FluoroBenzene"                  :5.42   ,
      "Formamide"                      :108.94 ,
      "FormicAcid"                     :51.1   ,
      "HexanoicAcid"                   :2.6    ,
      "IodoBenzene"                    :4.5470 ,
      "IodoEthane"                     :7.6177 ,
      "IodoMethane"                    :6.8650 ,
      "IsoPropylBenzene"               :2.3712 ,
      "m-Cresol"                       :12.44  ,
      "Mesitylene"                     :2.2650 ,
      "MethylBenzoate"                 :6.7367 ,
      "MethylButanoate"                :5.5607 ,
      "MethylCycloHexane"              :2.024  ,
      "MethylEthanoate"                :6.8615 ,
      "MethylMethanoate"               :8.8377 ,
      "MethylPropanoate"               :6.0777 ,
      "m-Xylene"                       :2.3478 ,
      "n-ButylBenzene"                 :2.36   ,
      "n-Decane"                       :1.9846 ,
      "n-Dodecane"                     :2.0060 ,
      "n-Hexadecane"                   :2.0402 ,
      "n-Hexane"                       :1.8819 ,
      "NitroBenzene"                   :34.809 ,
      "NitroEthane"                    :28.29  ,
      "n-MethylAniline"                :5.9600 ,
      "n-MethylFormamide-mixture"      :181.56 ,
      "n,n-DiMethylAcetamide"          :37.781 ,
      "n,n-DiMethylFormamide"          :37.219 ,
      "n-Nonane"                       :1.9605 ,
      "n-Octane"                       :1.9406 ,
      "n-Pentadecane"                  :2.0333 ,
      "n-Pentane"                      :1.8371 ,
      "n-Undecane"                     :1.9910 ,
      "o-ChloroToluene"                :4.6331 ,
      "o-Cresol"                       :6.76   ,
      "o-DiChloroBenzene"              :9.9949 ,
      "o-NitroToluene"                 :25.669 ,
      "o-Xylene"                       :2.5454 ,
      "Pentanal"                       :10.0   ,
      "PentanoicAcid"                  :2.6924 ,
      "PentylAmine"                    :4.2010 ,
      "PentylEthanoate"                :4.7297 ,
      "PerFluoroBenzene"               :2.029  ,
      "p-IsoPropylToluene"             :2.2322 ,
      "Propanal"                       :18.5   ,
      "PropanoicAcid"                  :3.44   ,
      "PropanoNitrile"                 :29.324 ,
      "PropylAmine"                    :4.9912 ,
      "PropylEthanoate"                :5.5205 ,
      "p-Xylene"                       :2.2705 ,
      "Pyridine"                       :12.978 ,
      "sec-ButylBenzene"               :2.3446 ,
      "tert-ButylBenzene"              :2.3447 ,
      "TetraChloroEthene"              :2.268  ,
      "TetraHydroThiophene-s,s-dioxide":43.962 ,
      "Tetralin"                       :2.771  ,
      "Thiophene"                      :2.7270 ,
      "Thiophenol"                     :4.2728 ,
      "trans-Decalin"                  :2.1781 ,
      "TriButylPhosphate"              :8.1781 ,
      "TriChloroEthene"                :3.422  ,
      "TriEthylAmine"                  :2.3832 ,
      "Xylene-mixture"                 :2.3879 ,
      "z-1,2-DiChloroEthene"           :9.2
    }

    if mult is None:
      mult = int(nsa2_get_param('multiplicity'))
    fixed_wfn_function = """
import numpy

TYPE_MAP = [
  [1],  # S
  [2, 3, 4],  # P
  [5, 8, 9, 6, 10, 7],  # D
  [11,14,15,17,20,18,12,16,19,13],  # F
  [21,24,25,30,33,31,26,34,35,28,22,27,32,29,23],  # G
  [56,55,54,53,52,51,50,49,48,47,46,45,44,43,42,41,40,39,38,37,36],  # H
]

def write_wfn(fout, mol, mo_coeff, mo_energy, mo_occ, tot_ener):
  from pyscf.x2c import x2c
  from pyscf import gto, lib
"""
    if mult != 1:
      fixed_wfn_function +="""  total_nmo = 0
  MO_offset = 0
  for s in range(2):
    for i in range(len(mo_occ[s])):
      if mo_occ[s][i] != 0:
        total_nmo += 1
  for s in range(2):
    temp_mol, ctr = x2c._uncontract_mol(mol, True, 0.)
    temp_mo_coeff = numpy.dot(ctr, mo_coeff[s])

    nmo = temp_mo_coeff.shape[1]
    mo_cart = []
    centers = []
    types = []
    exps = []
    p0 = 0
    for ib in range(temp_mol.nbas):
      ia = temp_mol.bas_atom(ib)
      l = temp_mol.bas_angular(ib)
      es = temp_mol.bas_exp(ib)
      c = temp_mol._libcint_ctr_coeff(ib)
      np, nc = c.shape
      nd = nc*(2*l+1)
      mosub = temp_mo_coeff[p0:p0+nd].reshape(-1,nc,nmo)
      c2s = gto.cart2sph(l)
      new_mosub = numpy.einsum('yki,cy,pk->pci', mosub, c2s, c)
      mo_cart.append(new_mosub.transpose(1,0,2).reshape(-1,nmo))

      for t in TYPE_MAP[l]:
          types.append([t]*np)
      ncart = temp_mol.bas_len_cart(ib)
      exps.extend([es]*ncart)
      centers.extend([ia+1]*(np*ncart))
      p0 += nd
    mo_cart = numpy.vstack(mo_cart)
    centers = numpy.hstack(centers)
    types = numpy.hstack(types)
    exps = numpy.hstack(exps)
    nprim, nmo = mo_cart.shape
    if s == 0:
      fout.write('From PySCF\\n')
      fout.write('GAUSSIAN %14d MOL ORBITALS %6d PRIMITIVES %8d NUCLEI\\n'%(total_nmo, mo_cart.shape[0], mol.natm))
      for ia in range(mol.natm):
        x, y, z = temp_mol.atom_coord(ia)
        fout.write('%3s%8d (CENTRE%3d) %12.8f%12.8f%12.8f  CHARGE = %4.1f\\n'%(mol.atom_pure_symbol(ia), ia+1, ia+1, x, y, z, mol.atom_charge(ia)))
      for i0, i1 in lib.prange(0, nprim, 20):
        fout.write('CENTRE ASSIGNMENTS  %s\\n'% ''.join('%3d'%x for x in centers[i0:i1]))
      for i0, i1 in lib.prange(0, nprim, 20):
        fout.write('TYPE ASSIGNMENTS    %s\\n'% ''.join('%3d'%x for x in types[i0:i1]))
      for i0, i1 in lib.prange(0, nprim, 5):
        fout.write('EXPONENTS  %s\\n'% ' '.join('%13.7E'%x for x in exps[i0:i1]))

    for k in range(nmo):
      if mo_occ[s][k] != 0.0:
        mo = mo_cart[:,k]
        fout.write('MO  %-12d          OCC NO = %12.8f ORB. ENERGY = %12.8f\\n'%(k+1+MO_offset, mo_occ[s][k], mo_energy[s][k]))
        if s == 0:
          MO_offset += 1
        for i0, i1 in lib.prange(0, nprim, 5):
          fout.write(' %s\\n' % ' '.join('%15.8E'%x for x in mo[i0:i1]))
    if s == 1:
      fout.write('END DATA\\n')
      fout.write(' THE SCF ENERGY =%20.12f THE VIRIAL(-V/T)=   0.00000000\\n'%tot_ener)"""
    else:
      fixed_wfn_function +="""  mol, ctr = x2c._uncontract_mol(mol, True, 0.)
  mo_coeff = numpy.dot(ctr, mo_coeff)

  nmo = mo_coeff.shape[1]
  mo_cart = []
  centers = []
  types = []
  exps = []
  p0 = 0
  for ib in range(mol.nbas):
    ia = mol.bas_atom(ib)
    l = mol.bas_angular(ib)
    es = mol.bas_exp(ib)
    c = mol._libcint_ctr_coeff(ib)
    np, nc = c.shape
    nd = nc*(2*l+1)
    mosub = mo_coeff[p0:p0+nd].reshape(-1,nc,nmo)
    c2s = gto.cart2sph(l)
    mosub = numpy.einsum('yki,cy,pk->pci', mosub, c2s, c)
    mo_cart.append(mosub.transpose(1,0,2).reshape(-1,nmo))

    for t in TYPE_MAP[l]:
        types.append([t]*np)
    ncart = mol.bas_len_cart(ib)
    exps.extend([es]*ncart)
    centers.extend([ia+1]*(np*ncart))
    p0 += nd
  mo_cart = numpy.vstack(mo_cart)
  centers = numpy.hstack(centers)
  types = numpy.hstack(types)
  exps = numpy.hstack(exps)
  nprim, nmo = mo_cart.shape

  fout.write('From PySCF\\n')
  fout.write('GAUSSIAN %14d MOL ORBITALS %6d PRIMITIVES %8d NUCLEI\\n'%(mo_cart.shape[1], mo_cart.shape[0], mol.natm))
  for ia in range(mol.natm):
    x, y, z = mol.atom_coord(ia)
    fout.write('%3s%8d (CENTRE%3d) %12.8f%12.8f%12.8f  CHARGE = %4.1f\\n'%(mol.atom_pure_symbol(ia), ia+1, ia+1, x, y, z, mol.atom_charge(ia)))
  for i0, i1 in lib.prange(0, nprim, 20):
    fout.write('CENTRE ASSIGNMENTS  %s\\n'% ''.join('%3d'%x for x in centers[i0:i1]))
  for i0, i1 in lib.prange(0, nprim, 20):
    fout.write('TYPE ASSIGNMENTS    %s\\n'% ''.join('%3d'%x for x in types[i0:i1]))
  for i0, i1 in lib.prange(0, nprim, 5):
    fout.write('EXPONENTS  %s\\n'% ' '.join('%13.7E'%x for x in exps[i0:i1]))

  for k in range(nmo):
      mo = mo_cart[:,k]
      fout.write('MO  %-12d          OCC NO = %12.8f ORB. ENERGY = %12.8f\\n'%(k+1, mo_occ[k], mo_energy[k]))
      for i0, i1 in lib.prange(0, nprim, 5):
        fout.write(' %s\\n' % ' '.join('%15.8E'%x for x in mo[i0:i1]))
  fout.write('END DATA\\n')
  fout.write(' THE SCF ENERGY =%20.12f THE VIRIAL(-V/T)=   0.00000000\\n'%tot_ener)"""
    coordinates_fn = os.path.join(self.full_dir, self.name) + ".xyz"
    pbc = nsa2_get_param('pySCF_PBC')
    if pbc:
      olex.m("pack cell")
    if xyz:
      self.write_xyz_file()
    xyz = open(coordinates_fn,"r")
    self.input_fn = os.path.join(self.full_dir, self.name) + ".py"
    inp = open(self.input_fn,"w")
    if basis_name is None:
      basis_name = nsa2_get_param('basis_name')
    basis_name = basis_name.lower()
    basis_set_fn = _find_basis_file(self.parent.basis_dir, basis_name)
    basis = open(basis_set_fn,"r")
    ncpus = nsa2_get_param('ncpus')
    if charge is None:
      charge = int(nsa2_get_param('charge'))
    mem = nsa2_get_param('mem')
    mem_value = float(mem) * 1024
    if not pbc:
      inp.write("#!/usr/bin/env python\n%s\n\nfrom pyscf import gto, scf, dft, lib, df\n"%fixed_wfn_function)
      inp.write("lib.num_threads(%s)\nmol = gto.M(\n  atom = '''"%ncpus)
      atom_list = []
      i = 0
      for line in xyz:
        i = i+1
        if i > 2:
          atom = line.split()
          inp.write(line)
          if atom[0] not in atom_list:
            atom_list.append(atom[0])
      xyz.close()
      inp.write("''',\n  verbose = 4,\n  charge = %d,\n  spin = %d\n)\nmol.output = '%s_pyscf.log'\n"%(int(charge),int(mult-1),self.name))
      inp.write("mol.max_memory = %s\n"%str(mem_value))
      inp.write("mol.basis = {")
      for element in atom_list:
        shells = _read_atom_basis(basis, element, basis_name)
        _write_atom_basis_pyscf(inp, element, shells)
      basis.close()
      inp.write("\n}\nmol.build()\n")

      model_line = None
      if method is None:
        method = nsa2_get_param('method')
      if method == "HF":
        if mult == 1:
          model_line = "scf.RHF(mol)"
        else:
          model_line = "scf.UHF(mol)"
      else:
        if mult == 1:
          model_line = "dft.RKS(mol)"
        else:
          model_line = "dft.UKS(mol)"

      if relativistic is None:
        relativistic = nsa2_get_param('Relativistic')
      if relativistic:
        model_line += ".x2c()"
      #inp.write("mf = sgx.sgx_fit(%s)\n"%model_line)
      inp.write("mf = %s\n"%model_line)
      if method == "B3LYP":
        #inp.write("mf.xc = 'b3lyp'\nmf.with_df.dfj = True\n")
        inp.write("mf.xc = 'b3lyp'\n")
      elif method == "PBE":
        inp.write("mf.xc = 'pbe,pbe'\n")
      elif method == "BLYP":
        inp.write("mf.xc = 'b88,lyp'\n")
      elif method == "M062X":
        inp.write("mf.xc = 'M062X'\n")
      elif method == "PBE0":
        inp.write("mf.xc = 'PBE0'\n")
      elif method == "R2SCAN":
        inp.write("mf.xc = 'R2SCAN'\n")
      grid_accuracy = nsa2_get_param('becke_accuracy')
      grid = None
      if grid_accuracy == "Low":
        grid = 0
      elif grid_accuracy == "Normal":
        grid = 2  # level 0 is ~0.1 Eh off; 2 matches ORCA/OCC to ~0.5 mEh
      elif grid_accuracy == "High":
        grid = 3
      else:
        grid = 9
      rest = "mf = mf.density_fit()\n"
      if method != "HF":
        rest += "mf.grids.radi_method = dft.gauss_chebyshev\n"
        rest += "mf.grids.level = "+str(grid)+"\n"
      rest += f"""mf.with_df.auxbasis = df.aug_etb(mol, beta={1.75 if grid >= 3 else 2.0})
mf.diis_space = 19
mf.diis_start_cycle = 2
mf.conv_tol = 0.0033
mf.conv_tol_grad = 1e-2
mf.level_shift = 0.25"""
      if damp is None:
        damp = float(nsa2_get_param('pySCF_Damping'))
      rest += "\nmf.damp = %f\n"%damp
      rest += "mf.chkfile = '%s.chk'\n"%self.name
      Full_HAR = nsa2_get_param('full_HAR')
      run = None
      if Full_HAR:
        run = OV.GetVar('Run_number')
        if run > 1:
          rest += "mf.init_guess = 'chk'\n"
      solv = nsa2_get_param('ORCA_Solvation')
      if solv != "Vacuum":
        rest += "from pyscf import solvent\nmf = mf.ddCOSMO()\nmf.with_solvent.lebedev_order = 11\nmf.with_solvent.lmax = 5\nmf.with_solvent.grids.radi_method = dft.gauss_chebyshev\nmf.with_solvent.grids.level = %d\nmf.with_solvent.eps = %f\n"%(int(grid),float(solv_epsilon[solv]))
      rest +="""mf.kernel()
print("Switching to SOSCF and shutting down damping & levelshift")
mf.conv_tol = 3e-5
mf.conv_tol_grad = 3e-4
mf.level_shift = 0.0
mf.damp = 0.0
mf = scf.newton(mf)
mf.kernel()"""
      rest += "\nwith open('%s.wfn', 'w') as f1:\n  write_wfn(f1,mol,mf.mo_coeff,mf.mo_energy,mf.mo_occ,mf.e_tot)"%self.name
      inp.write(rest)
      inp.close()
    else:
      from cctbx_olex_adapter import OlexCctbxAdapter
      cctbx_adaptor = OlexCctbxAdapter()
      uc = cctbx_adaptor.reflections.f_obs.unit_cell()
      cm = uc.metrical_matrix()
      from math import sqrt
      import numpy as np
      inp.write("#!/usr/bin/env python\n\nfrom pyscf.pbc import gto, scf, dft, df\nfrom pyscf import lib\n")
      inp.write("lib.num_threads(%s)\ncell = gto.M(\n  atom = '''"%ncpus)
      atom_list = []
      i = 0
      for line in xyz:
        i = i+1
        if i > 2:
          atom = line.split()
          inp.write(line)
          if atom[0] not in atom_list:
            atom_list.append(atom[0])
      xyz.close()
      print(cm)
      inp.write("''',\n  verbose = 5,\n)\ncell.output = '%s_pyscf.log'\n"%self.name)
      inp.write("cell.a = '''%.5f %.5f %.5f\n"%(np.sign(cm[0])*sqrt(abs(cm[0])),np.sign(cm[3])*sqrt(abs(cm[3])),np.sign(cm[4])*sqrt(abs(cm[4]))))
      inp.write("%.5f %.5f %.5f\n"%(np.sign(cm[3])*sqrt(abs(cm[3])),np.sign(cm[1])*sqrt(abs(cm[1])),np.sign(cm[5])*sqrt(abs(cm[5]))))
      inp.write("%.5f %.5f %.5f'''\n"%(np.sign(cm[4])*sqrt(abs(cm[4])),np.sign(cm[5])*sqrt(abs(cm[5])),np.sign(cm[2])*sqrt(abs(cm[2]))))
      inp.write("cell.charge = %s\n"%charge)
      inp.write("cell.spin = %s\n"%str(int(mult)-1))
      inp.write("cell.max_memory = %s\n"%str(mem_value))
      inp.write("cell.precision = 1.0e-06\ncell.exp_to_discard = 0.1\n")
      inp.write("cell.basis = {")
      for element in atom_list:
        shells = _read_atom_basis(basis, element, basis_name)
        _write_atom_basis_pyscf(inp, element, shells)
      basis.close()
      inp.write("\n}\ncell.build()\nnk=[1,1,1]\nkpts = cell.make_kpts(nk)\n")

      model_line = None
      if method is None:
        method = nsa2_get_param('method')
      if method == "HF":
        if mult == 1:
          model_line = "scf.KRHF(cell,kpts)"
        else:
          model_line = "scf.KUHF(cell,kpts)"
      else:
        if mult == 1:
          model_line = "dft.KRKS(cell,kpts)"
        else:
          model_line = "dft.KUKS(cell,kpts)"
      #inp.write("mf = sgx.sgx_fit(%s)\n"%model_line)
      inp.write("cf = %s\n"%model_line)
      if method == "B3LYP":
        #inp.write("mf.xc = 'b3lyp'\nmf.with_df.dfj = True\n")
        inp.write("cf.xc = 'b3lyp'\n")
      elif method == "PBE":
        inp.write("cf.xc = 'pbe,pbe'\n")
      elif method == "BLYP":
        inp.write("cf.xc = 'b88,lyp'\n")
      elif method == "M062X":
        inp.write("cf.xc = 'M06X2X,M06X2C'\n")
      elif method == "PBE0":
        inp.write("cf.xc = 'PBE0'\n")
      grid_accuracy = nsa2_get_param('becke_accuracy')
      grid = None
      if grid_accuracy == "Low":
        grid = 0
      elif grid_accuracy == "Normal":
        grid = 0
      elif grid_accuracy == "High":
        grid = 3
      else:
        grid = 9
      #rest = "cf = cf.mix_density_fit()\ncf.grids.radi_method = dft.gauss_chebyshev\ncf.grids.level = "+str(grid)+"\n"
      rest = "cf = cf.mix_density_fit()\ncf.grids.level = "+str(grid)+"\n"
      rest += """
cf.with_df.auxbasis = 'def2-universal-jkfit'
cf.diis_space = 10
cf.with_df.linear_dep_threshold = 1e-6
cf.with_df.mesh = [21,21,21]
cf.conv_tol = 0.0033
cf.conv_tol_grad = 1e-2
cf.level_shift = 0.25
cf.damp = 0.7
cf.kernel()
print("Switching to SOSCF and shutting down damping & levelshift")
cf.conv_tol = 1e-9
cf.conv_tol_grad = 1e-5
cf.level_shift = 0.0
cf.damp = 0.0
cf = scf.newton(cf)
ener = cf.kernel()"""
      rest += "\nwith open('%s.wfn', 'w') as f1:\n  write_wfn(f1,cell,cf.mo_coeff[0],cf.mo_energy[0],cf.mo_occ[0],ener)"%self.name
      inp.write(rest)
      #inp.write("cf = cf.mix_density_fit()\ncf.with_df.auxbasis = 'weigend'\ncf.kernel()\nwith open('%s.wfn', 'w') as f1:\n  from pyscf.tools import wfn_format\n  wfn_format.write_mo(f1,cell,cf.mo_coeff, mo_energy=cf.mo_energy, mo_occ=cf.mo_occ)\n"%self.name)
      inp.close()

  @run_with_bitmap('Calculating WFN')
  def run(self,part=0,softw=None,basis_name=None, copy = True):
    args = []
    if basis_name is None:
      basis_name = nsa2_get_param('basis_name')
    basis_name = basis_name.lower()
    if softw is None:
      if self.software is None:
        softw = str(nsa2_get_param('source'))
      else:
        softw = self.software
    softw = softw.lstrip()
    gui.get_default_notification(
          txt = f"Calculating Wavefunction for __{self.name}__ using __{softw}__")
    if OV.HasGUI():
      OV.UpdateHtml()
      olx.xf.EndUpdate()
      olex.m('refresh')
    wfnlog = os.path.join(OV.FilePath(), self.name + ".wfnlog")

    if softw == "OCC":
      return

    if softw != "pySCF":
      if softw == "ORCA":
        args.append(self.parent.orca_exe)
        input_fn = self.name + ".inp"
        args.append(input_fn)
      if softw == "fragHAR" or is_orca_new(softw):
        args.append(self.parent.orca_exe)
        input_fn = self.name + ".inp"
        args.append(input_fn)
      elif softw == "Gaussian03":
        args.append(self.parent.g03_exe)
        input_fn = self.name + ".com"
        args.append(input_fn)
      elif softw == "Gaussian09":
        args.append(self.parent.g09_exe)
        input_fn = self.name + ".com"
        args.append(input_fn)
      elif softw == "Gaussian16":
        args.append(self.parent.g16_exe)
        input_fn = self.name + ".com"
        args.append(input_fn)
      elif softw == "Psi4":
        basis_set_fn = _find_basis_file(os.path.join(OV.BaseDir(), "basis_sets"), basis_name)
        ncpus = nsa2_get_param('ncpus')
        mult = nsa2_get_param('multiplicity')
        charge = nsa2_get_param('charge')
        mem = nsa2_get_param('mem')
        method = nsa2_get_param('method')
        args.append(basis_name)
        args.append(basis_set_fn)
        args.append(ncpus)
        args.append(mult)
        args.append(charge)
        args.append(mem)
        args.append(method)
      elif softw == "ELMOdb":
        if self.parent.ubuntu_exe is not None and os.path.exists(self.parent.ubuntu_exe):
          args.append(self.parent.ubuntu_exe)
          args.append('run')
          temp = self.parent.elmodb_exe
          drive = temp[0].lower()
          folder = temp[2:]
          elmodb_exe = "/mnt/"+drive+folder.replace('\\' , r'/')
          args.append(elmodb_exe)
        elif self.parent.ubuntu_exe is None:
          args.append(self.parent.elmodb_exe)
        args.append("<")
        args.append(self.name + ".inp")
        args.append(">")
        args.append(self.name + ".out")
      elif softw == "xTB":
        method = nsa2_get_param('method')
        args.append(self.parent.xtb_exe)
        if method == "GFN0":
          args.append("--gfn")
          args.append("0")
        elif method == "GFN1":
          args.append("--gfn")
          args.append("1")
        elif method == "GFN2":
          args.append("--gfn")
          args.append("2")
        elif method == "GFNFF":
          args.append("--gfnff")
        acc = nsa2_get_param("becke_accuracy")
        if acc == "Low":
          args.append("--acc")
          args.append("30")
        elif acc == "Normal":
          args.append("--acc")
          args.append("1")
        elif acc == "High":
          args.append("--acc")
          args.append("0.2")
        elif acc == "Max":
          args.append("--acc")
          args.append("0.1")
        temperature = nsa2_get_param("temperature")
        args.append("--etemp")
        args.append(str(temperature))
        args.append("--molden")
        args.append(self.name+".xyz")
        charge, mult = _part_charge_mult(part)
        args.append("--chrg")
        args.append(str(charge))
        if mult != 1:
          args.append("--uhf")
          args.append(str(int(mult)-1))
      elif softw == "pTB":
        method = nsa2_get_param('method')
        charge, mult = _part_charge_mult(part)
        #base = os.path.dirname(self.parent.ptb_exe)
        args.append(self.parent.ptb_exe)
        args.append(self.name+".xyz")
        args.append("-stda")
        #args.append("-par")
        #args.append(os.path.join(base, ".atompara"))
        #args.append("-bas")
        #args.append(os.path.join(base, ".basis_vDZP"))
        args.append("-chrg")
        args.append(str(charge))
        if nsa2_get_param("PTB_use_purify"):
          args.append("-purify")
        if mult != 1:
          args.append("-uhf")
          args.append(str(int(mult)-1))
      else:
        OV.SetVar('NoSpherA2-Error',"Wfn-Software")
        raise NameError(f"Wavefunction software '{softw}' not recognized!")
  
      out_fn = None
      path = self.full_dir
      nr = 0
      fchk_dir_abs = os.path.abspath(os.path.join(OV.FilePath(), self.full_dir))
      if sys.platform[:3] == 'win' and "ubuntu" in args[0]:
        nr = 2
      # if part != 0:
      #  path = os.path.join(path,"Part_"+str(part))
      if softw == "Psi4":
        out_fn = os.path.join(path, self.name + "_psi4.log")
      if len(args) < 1 or args[0] is None:
        OV.SetVar('NoSpherA2-Error',"Wfn-Software-Args")
        raise NameError("Wavefunction software arguments not set!\nLikely an internal error.")
      elif nr >= len(args):
        OV.SetVar('NoSpherA2-Error',"Wfn-Software-Args-Index")
        raise NameError("Wavefunction software argument index out of range!\nLikely an internal error.")
      else:
        if "orca" in args[0]:
          out_fn = os.path.join(path, self.name + "_orca.log")
        elif softw == "ELMOdb" and "elmo" in args[nr]:
          out_fn = os.path.join(path, self.name + ".out")
        elif softw == "pySCF" and"python" in args[nr]:
          out_fn = os.path.join(path, self.name + "_pyscf.log")
        if "ubuntu" in args[0]:
          print("Starting Ubuntu for wavefunction calculation, please be patient for start")
        if out_fn is None:
          if softw == "OCC":
            out_fn = os.path.join(path, self.name + ".log")
          elif "ubuntu" in args[0]:
            out_fn = os.path.join(path, self.name + "_pyscf.log")
          else:
            out_fn = os.path.join(path, self.name + ".log")

      out_fn_abs = out_fn
      if not os.path.isabs(out_fn_abs):
        out_fn_abs = os.path.abspath(os.path.join(OV.FilePath(), out_fn_abs))
  
      pidfile = os.path.join(fchk_dir_abs, "NoSpherA2.pidfile")
  
      if os.path.exists(out_fn_abs):
        print("Moving file to old!")
        shutil.move(out_fn_abs, out_fn_abs + '_old')
      if os.path.exists(pidfile):
        os.remove(pidfile)
  
      import subprocess
      p = None
      run_args = list(args)
      stdin_handle = None
      stdout_handle = open(out_fn_abs, "w", encoding="utf-8", errors="replace")

      if softw == "ELMOdb":
        filtered_args = []
        i = 0
        while i < len(run_args):
          token = run_args[i]
          if token == "<" and i + 1 < len(run_args):
            inp_name = run_args[i + 1]
            inp_path = inp_name if os.path.isabs(inp_name) else os.path.join(fchk_dir_abs, inp_name)
            if os.path.exists(inp_path):
              stdin_handle = open(inp_path, "r")
            i += 2
            continue
          if token == ">" and i + 1 < len(run_args):
            i += 2
            continue
          filtered_args.append(token)
          i += 1
        run_args = filtered_args

      print("Launching QM command directly:", run_args)
      if sys.platform[:3] == 'win':
        startinfo = subprocess.STARTUPINFO()
        startinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startinfo.wShowWindow = 0
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
          p = subprocess.Popen(
            run_args,
            startupinfo=startinfo,
            creationflags=creationflags,
            cwd=fchk_dir_abs,
            stdout=stdout_handle,
            stderr=subprocess.STDOUT,
            stdin=stdin_handle
          )
        except Exception as exc:
          stdout_handle.close()
          if stdin_handle is not None:
            stdin_handle.close()
          OV.SetVar('NoSpherA2-Error', "Launcher Popen failed")
          raise NameError(f"Failed to launch QM process: {exc}")
      else:
        try:
          p = subprocess.Popen(
            run_args,
            cwd=fchk_dir_abs,
            stdout=stdout_handle,
            stderr=subprocess.STDOUT,
            stdin=stdin_handle
          )
        except Exception as exc:
          stdout_handle.close()
          if stdin_handle is not None:
            stdin_handle.close()
          OV.SetVar('NoSpherA2-Error', "Launcher Popen failed")
          raise NameError(f"Failed to launch QM process: {exc}")
      print(f"QM process PID: {p.pid}")
      stdout_handle.close()
  
      tries = 0
      patient_wait.sleep(0.5)
      while not os.path.exists(out_fn_abs):
        if OV.GetVar("stop_current_process") or is_pause_break_pressed():
          olx.Echo("Calculation aborted by INTERRUPT before log creation!", m="warning")
          terminate_process_tree(p)
          OV.SetVar("stop_current_process", False)
          consume_interrupt_request()
          OV.SetVar('NoSpherA2-Error', "Wfn-Interrupted")
          if stdin_handle is not None:
            stdin_handle.close()
          raise NameError('Wavefunction calculation aborted by user.')
        if p.poll() is not None:
          print(f"QM process exited before log creation with return code {p.returncode}")
          OV.SetVar('NoSpherA2-Error',"Wfn-Process failed")
          if stdin_handle is not None:
            stdin_handle.close()
          raise NameError('Wfn-Process failed before output log creation!')
        patient_wait.sleep(1)
        tries += 1
        if tries >= 30:
          if "python" in args[nr] and tries <=10:
            continue
          olx.Echo("Failed to locate the output file at " + str(out_fn_abs), m="error")
          OV.SetVar('NoSpherA2-Error',"Wfn-Output not found!")
          if stdin_handle is not None:
            stdin_handle.close()
          raise NameError('Wfn-Output not found!')

      if stdin_handle is not None:
        stdin_handle.close()
  
      aborted_by_user = False
      with open(out_fn_abs, "r") as stdout:
        while p.poll() is None:
          x = None
          try:
            x = stdout.read()
          except Exception as e:
            olx.Echo("Error reading output file: %s" % e, m="error")
            pass
          if x:
            print(x, end='')
          if OV.GetVar("stop_current_process") or is_pause_break_pressed():
            try:
              olx.Echo("Calculation aborted by INTERRUPT!", m="warning")
              terminate_process_tree(p)
              aborted_by_user = True
            except Exception as e:
              print(e)
              pass
            OV.SetVar("stop_current_process", False)
            consume_interrupt_request()
            break
          else:
            patient_wait.sleep(0.5)
      print("\nWavefunction calculation ended!")
      shutil.copy(out_fn_abs, wfnlog, follow_symlinks=False)
      if aborted_by_user:
        OV.SetVar('NoSpherA2-Error', "Wfn-Interrupted")
        raise NameError('Wavefunction calculation aborted by user.')
    else:
      self.parent.pyscf_adapter.run(os.path.join(self.full_dir, self.name + ".py"))
      shutil.copy(self.name + ".wfn", os.path.join(self.full_dir, self.name + ".wfn"))
      copy = False

    log_text = open(wfnlog).read() if os.path.isfile(wfnlog) else ""
    if softw == "fragHAR" or is_orca_new(softw):
      if '****ORCA TERMINATED NORMALLY****' in log_text:
        pass
      else:
        OV.SetVar('NoSpherA2-Error',"ORCA")
        with open(wfnlog) as file:
          lines = file.readlines()
        for line in lines:
          if "Error" in line:
            print(line)
        raise NameError('Orca did not terminate normally!')
    elif "Gaussian" in softw:
      if 'Normal termination of Gaussian' in log_text:
        pass
      else:
        OV.SetVar('NoSpherA2-Error',"Gaussian")
        raise NameError('Gaussian did not terminate normally!')
    elif softw == "ELMOdb":
      if 'CONGRATULATIONS: THE ELMO-TRANSFERs ENDED GRACEFULLY!!!' in log_text:
        pass
      else:
        OV.SetVar('NoSpherA2-Error',"ELMOdb")
        lines = open(wfnlog).readlines()
        for line in lines:
          if "Error" in line:
            print(line)
        raise NameError('ELMOdb did not terminate normally!')
    elif softw == "pTB":
      if 'cpu  time for all' not in log_text:
        OV.SetVar('NoSpherA2-Error',"pTB")
        for line in log_text.splitlines():
          if "Error" in line:
            print(line)
        raise NameError('pTB did not terminate normally!')
      check_ptb_wavefunction(log_text)
    elif softw == "OCC":
      if os.path.isfile(os.path.join(self.full_dir, self.name + ".fchk")):
        pass
      else:
        OV.SetVar('NoSpherA2-Error',"OCC")
        raise NameError('OCC did not generate an fchk file!')
    # normal termination is not convergence: ORCA carries on with SCFConvForced false
    # (pTB is not self-consistent, Gaussian aborts on its own, OCC is checked in utilities.cuqct_tsc)
    if "ORCA" in softw and 'SCF NOT CONVERGED' in log_text:
      OV.SetVar('NoSpherA2-Error', "SCF")
      raise NameError('ORCA reports an unconverged SCF - see %s' % wfnlog)
    #embedding = nsa2_get_param('ORCA_USE_CRYSTAL_QMMM')
    #if ("ECP" in basis_name and "orca" in args[0]) or ("orca" in args[0] and embedding):
    #  molden_args = []
    #  molden_args.append(os.path.join(os.path.dirname(self.parent.orca_exe), "orca_2mkl"))
    #  if sys.platform[:3] == 'win':
    #    molden_args[0] += ".exe"
    #  molden_args.append(self.name)
    #  molden_args.append("-emolden")
    #  if sys.platform[:3] == 'win':
    #    startinfo = subprocess.STARTUPINFO()
    #    startinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    #    startinfo.wShowWindow = 7
    #    m = subprocess.Popen(molden_args, cwd=self.full_dir,
    #                         stdout=subprocess.PIPE,
    #                         stderr=subprocess.STDOUT,
    #                         stdin=subprocess.PIPE,
    #                         startupinfo=startinfo)
    #  else:
    #    m = subprocess.Popen(molden_args,
    #                         cwd=self.full_dir,
    #                         stdout=subprocess.PIPE,
    #                         stderr=subprocess.STDOUT,
    #                         stdin=subprocess.PIPE)
    #  while m.poll() is None:
    #    time.sleep(1)
    #  n = os.path.join(self.full_dir, self.name)
    #  if os.path.exists(n + ".molden.input"):
    #    shutil.move(n + ".molden.input", n + ".molden")
    #  else:
    #    OV.SetVar('NoSpherA2-Error', "NoMoldenFile")
    #    raise NameError("No molden file generated!")
    if copy:
      if("g03" in args[0]):
        shutil.move(os.path.join(self.full_dir,"Test.FChk"),os.path.join(self.full_dir,self.name+".fchk"))
        shutil.move(os.path.join(self.full_dir,self.name + ".log"),os.path.join(self.full_dir,self.name+"_g03.log"))
        if (os.path.isfile(os.path.join(self.full_dir,self.name + ".wfn"))):
          shutil.copy(os.path.join(self.full_dir,self.name + ".wfn"), self.name+".wfn")
        if (os.path.isfile(os.path.join(self.full_dir,self.name + ".wfx"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".wfx"), self.name + ".wfx")
      elif("g09" in args[0]):
        shutil.move(os.path.join(self.full_dir, "Test.FChk"), os.path.join(self.full_dir, self.name + ".fchk"))
        shutil.move(os.path.join(self.full_dir, self.name + ".log"), os.path.join(self.full_dir, self.name + "_g09.log"))
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".wfn"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".wfn"), self.name + ".wfn")
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".wfx"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".wfx"), self.name + ".wfx")
      elif("g16" in args[0]):
        shutil.move(os.path.join(self.full_dir, "Test.FChk"), os.path.join(self.full_dir, self.name + ".fchk"))
        shutil.move(os.path.join(self.full_dir, self.name + ".log"), os.path.join(self.full_dir, self.name + "_g16.log"))
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".wfn"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".wfn"), self.name + ".wfn")
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".wfx"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".wfx"), self.name + ".wfx")
      elif("orca" in args[0]):
        if is_orca_new():
          if (os.path.isfile(os.path.join(self.full_dir, self.name + ".gbw"))):
            shutil.copy(os.path.join(self.full_dir, self.name + ".gbw"), self.name + ".gbw")
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".wfn"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".wfn"), self.name + ".wfn")
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".wfx"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".wfx"), self.name + ".wfx")
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".molden"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".molden"), self.name + ".molden")
      elif("xtb" in args[0]):
        if (os.path.isfile(os.path.join(self.full_dir, "molden.input"))):
          shutil.copy(os.path.join(self.full_dir, "molden.input"), self.name + ".molden")
          shutil.move(os.path.join(self.full_dir, "molden.input"), os.path.join(self.full_dir, self.name + ".molden"))
      elif("ptb" in args[0]):
        if (os.path.isfile(os.path.join(self.full_dir, "wfn.xtb"))):
          shutil.copy(os.path.join(self.full_dir, "wfn.xtb"), self.name + ".xtb")
          shutil.move(os.path.join(self.full_dir, "wfn.xtb"), os.path.join(self.full_dir, self.name + ".xtb"))
      elif softw == "OCC":
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".fchk"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".fchk"), self.name + ".fchk")
      elif("elmodb" in args[0]):
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".wfx"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".wfx"), self.name + ".wfx")
      elif(softw == "Psi4"):
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".fchk"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".fchk"), self.name + ".fchk")
      elif softw == "pySCF":
        if (os.path.isfile(os.path.join(self.full_dir, self.name + ".wfn"))):
          shutil.copy(os.path.join(self.full_dir, self.name + ".wfn"), self.name + ".wfn")

      experimental_SF = nsa2_get_param('NoSpherA2_SF')

      if (not experimental_SF) and ("g" not in args[0]) and softw != "OCC":
        self.convert_to_fchk()
        
  @run_with_bitmap("Converting to .fchk")
  def convert_to_fchk(self, softw=None):
    move_args = []
    basis_dir = self.parent.basis_dir
    run_cwd = None
    log_fn = "NoSpherA2.log"
    move_args.append(self.parent.NoSpherA2)
    move_args.append("-wfn")
    move_args.append(self.name + ".wfn")
    move_args.append("-mult")
    move_args.append(nsa2_get_param('multiplicity'))
    move_args.append("-b")
    move_args.append(nsa2_get_param('basis_name'))
    move_args.append("-d")
    if sys.platform[:3] == 'win':
      move_args.append(basis_dir.replace("/", "\\"))
    else:
      move_args.append(basis_dir + '/')
    move_args.append("-method")
    method = nsa2_get_param('method')
    if method == "HF":
      move_args.append("rhf")
    else:
      move_args.append("rks")
    m = subprocess.Popen(move_args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.PIPE, cwd=run_cwd)
    while m.poll() is None:
      patient_wait.sleep(1)
    with open(log_fn, "r") as log:
      x = log.read()
      if x:
        print(x)
    if os.path.exists(self.name + ".fchk"):
      shutil.copy(self.name + ".fchk", os.path.join(self.full_dir, self.name + ".fchk"))
    else:
      OV.SetVar('NoSpherA2-Error', "NoFchk")
      raise NameError("No fchk generated!")
    shutil.move(log_fn, os.path.join(self.full_dir, self.name + "_fchk.log"))
