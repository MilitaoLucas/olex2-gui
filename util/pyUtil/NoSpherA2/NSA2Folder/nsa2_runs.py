"""
The NoSpherA2 runs of one structure, read from its olex2/NoSpherA2_history.

No Olex2 imports: everything here works on plain paths, so it can be tested
outside Olex2.

Layout (written by NoSpherA2.py, not by this tool):
  <dir>/<name>.tscb, .wfnlog, .xtb/.gbw/...   the latest run (not yet archived)
  <dir>/olex2/NoSpherA2_history/<name>_<YYYY-mm-dd_HH-MM-SS>/
                                              one earlier run each: the table,
                                              its .wfnlog and the wavefunction;
                                              the folder is named after the
                                              table's modification time
At the start of a run NoSpherA2 moves the files of the previous run from <dir>
into a history folder, so the latest run only reaches the history when the next
one starts.
"""

import datetime
import hashlib
import os
import re
import shutil

HISTORY_DIR = os.path.join("olex2", "NoSpherA2_history")
# the files NoSpherA2 archives (NoSpherA2.py, backup_endings)
BACKUP_ENDINGS = (".wfn", ".wfx", ".molden", ".gbw", ".fchk", ".owf.fchk", ".ffn",
                  ".xtb", ".tshb", ".tscb", ".tsc", ".wfnlog")
TABLE_ENDINGS = (".tshb", ".tscb", ".tsc")
WFN_ENDINGS = (".gbw", ".xtb", ".wfx", ".wfn", ".molden", ".fchk", ".owf.fchk", ".ffn")
_STAMP = "%Y-%m-%d_%H-%M-%S"

# programs whose method and basis set mean something; the others (pTB, xTB,
# DiSCaMB, Thakkar, ELMOdb, SALTED ...) have their own fixed model, while the
# table header still records whatever the GUI had selected
_QM_PROGRAMS = ("ORCA", "pySCF", "Psi4", "Tonto", "Gaussian", "fragHAR", "Hybrid", "XHARPy")

# generators that keep their own settings in the header (NSA2_<prefix><key>):
# program -> (prefix, header key for 'method', for 'basis_name', keys of the
# rest of the level of theory). XHARPy-QE: periodic DFT, no charge or
# multiplicity; the 'basis' is the kind of atomic datasets.
_OWN_SETTINGS = {
  "XHARPy-QE": ("XHARPY.", "functional", "family", ("partition", "ecutwfc", "ecutrho", "kpoints")),
}

# banner text in a .wfnlog -> program
_BANNERS = (
  ("O   R   C   A", "ORCA"),
  ("P T B", "pTB"),
  ("x T B", "xTB"),
  ("PySCF", "pySCF"),
  ("pyscf", "pySCF"),
  ("Psi4", "Psi4"),
  ("T O N T O", "Tonto"),
  ("Tonto", "Tonto"),
  ("ELMO", "ELMOdb"),
  ("DiSCaMB", "DiSCaMB"),
  ("discamb", "DiSCaMB"),
  ("Thakkar", "Thakkar"),
  ("Gaussian", "Gaussian"),
)

_BASIS_RE = re.compile(
  r"(?i)^(ma-)?(def2-|cc-p|aug-cc-|x2c-|jorge-|sto-|ano-|sapporo|dhf-|pc-?\d|"
  r"\d-\d+\+*G)")
_METHOD_RE = re.compile(
  r"(?i)(lyp|pbe|scan|tpss|m06|wb97|b97|bp86|^u?hf$|^r?hf$|mp2|ccsd|pw91|"
  r"x3lyp|bhandh|-3c$)")


def _read_head(path, size=65536):
  try:
    with open(path, "rb") as f:
      return f.read(size).decode("latin-1")
  except (IOError, OSError):
    return ""


def _binary_header(path):
  """The header text of a .tscb/.tshb: it is length-prefixed and the binary
  data follow straight after it, without a line break."""
  try:
    with open(path, "rb") as f:
      f.read(8 if path.endswith(".tshb") else 0)
      n = int.from_bytes(f.read(4), "little")
      return f.read(min(n, 1 << 20)).decode("latin-1")
  except (IOError, OSError):
    return ""


def read_table_header(path):
  """The NSA2_<key>: value lines of a table header as {key: value}; {} when the
  table carries none (tables made before the settings were recorded)."""
  found = {}
  head = _binary_header(path) if path.endswith((".tscb", ".tshb")) else _read_head(path)
  for line in head.splitlines():
    s = line.strip()
    if s.startswith("SOURCE_LABELS") or s.startswith("DATA:"):
      break
    if s.startswith("NSA2_") and ":" in s:
      k, v = s.split(":", 1)
      found[k[len("NSA2_"):].strip()] = v.strip()
  return found


def read_wfnlog(path):
  """What a .wfnlog says about its run: program, version, method, basis,
  charge, multiplicity, energy -- whatever can be found; missing keys are
  simply absent."""
  info = {}
  if not path or not os.path.exists(path):
    return info
  try:
    with open(path, "r", encoding="latin-1") as f:
      text = f.read()
  except (IOError, OSError):
    return info
  head = text[:6000]
  for banner, prog in _BANNERS:
    if banner in head:
      info["program"] = prog
      break
  m = re.search(r"Program Version\s+([\d.]+)", text)
  if m:
    info["version"] = m.group(1)
  if info.get("program") == "pTB":
    m = re.search(r"^\s*Version\s+([\d.]+)", head, re.M)
    if m:
      info["version"] = m.group(1)
  # ORCA echoes its input:  |  1> ! r2SCAN 3-21G ...
  keywords = []
  for m in re.finditer(r"^\|\s*\d+>\s*!(.*)$", text, re.M):
    keywords.extend(m.group(1).split())
  if keywords:
    basis = [k for k in keywords if _BASIS_RE.search(k) and "/" not in k]
    method = [k for k in keywords if k not in basis and _METHOD_RE.search(k)]
    # NoSpherA2 puts 3-21G on the ! line only as a placeholder and sends the real basis set as a %basis block
    # (newgto per element, Wfn_Job): then the line does not say what ran, the table header does (14 December
    # 2026: a def2-SVP run, 432 basis functions for sucrose, was filed as 3-21G)
    own_block = re.search(r"^\|\s*\d+>\s*%basis\b", text, re.M | re.I)
    if basis and not own_block:
      info["basis_name"] = basis[0]
    if method:
      info["method"] = method[0]
  m = re.search(r"^\|\s*\d+>\s*charge\s+(-?\d+)", text, re.M | re.I)
  if m:
    info["charge"] = m.group(1)
  m = (re.search(r"^\|\s*\d+>\s*mult\s+(\d+)", text, re.M | re.I)
       or re.search(r"Multiplicity\s*:\s*(\d+)", text))
  if m:
    info["multiplicity"] = m.group(1)
  m = re.search(r"^\s*nopen\s+(\d+)", text, re.M)
  if m and "multiplicity" not in info:
    info["multiplicity"] = str(int(m.group(1)) + 1)
  m = None
  for m in re.finditer(r"FINAL SINGLE POINT ENERGY\s+(-?[\d.]+)", text):
    pass
  if m:
    info["energy"] = m.group(1)
  if "energy" not in info:
    # pySCF: "converged SCF energy = -1234.5"; xTB: "| TOTAL ENERGY  -45.6 Eh |"
    m = None
    for m in re.finditer(r"(?:converged SCF energy\s*=|TOTAL ENERGY)\s+(-?\d+\.\d+)", text):
      pass
    if m:
      info["energy"] = m.group(1)
  # pTB is not self-consistent and prints no total energy, only the HOMO-LUMO gap
  m = None
  for m in re.finditer(r"gaps \(1st,2nd, eV\)\s*:\s*(-?[\d.]+)", text):
    pass
  if m:
    info["gap"] = m.group(1)
  # ORCA: what tells whether two energies can be compared (the size of the basis set: "3-21G" may come with another
  # one for the metal; the nuclear repulsion: the geometry), and whether the spin state is a clean one
  for key, pattern in (("nbf", r"Number of basis functions\s+\.\.\.\s+(\d+)"),
                       ("atoms", r"Number of atoms\s+\.\.\.\s+(\d+)"),
                       ("repulsion", r"Nuclear Repulsion\s*:\s+([\d.]+) Eh"),
                       ("s2", r"Expectation value of <S\*\*2>\s*:\s+([\d.]+)"),
                       ("s2_ideal", r"Ideal value S\*\(S\+1\) for S=[\d.]+\s*:\s+([\d.]+)")):
    found = re.findall(pattern, text)
    if found:
      info[key] = found[-1]
  return info


def program_name(source):
  """A short program name from a header 'source'/'origin' ('ORCA 6.1' ->
  'ORCA', 'discambMATTS2021' -> 'DiSCaMB')."""
  s = str(source or "").strip()
  low = s.lower()
  for key, name in (("xharpy", "XHARPy-QE"), ("orca", "ORCA"), ("ptb", "pTB"), ("xtb", "xTB"),
                    ("pyscf", "pySCF"), ("psi4", "Psi4"), ("tonto", "Tonto"),
                    ("elmo", "ELMOdb"), ("discamb", "DiSCaMB"),
                    ("thakkar", "Thakkar"), ("salted", "SALTED"),
                    ("gaussian", "Gaussian"), ("fraghar", "fragHAR"),
                    ("hybrid", "Hybrid")):
    if key in low:
      return name
  return s


def uses_basis(program):
  return any(program.startswith(p) for p in _QM_PROGRAMS)


def file_sha256(path, _cache={}):
  """sha256 of a file, cached by (path, mtime, size)."""
  try:
    st = os.stat(path)
  except OSError:
    return None
  key = (os.path.normcase(os.path.abspath(path)), st.st_mtime, st.st_size)
  if key not in _cache:
    h = hashlib.sha256()
    with open(path, "rb") as f:
      for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
    _cache[key] = h.hexdigest()
  return _cache[key]


def belongs(filename, name):
  """True for the files of structure `name` that NoSpherA2 archives: <name>.ext
  and, for disorder, the per-part <name>_part<N>.ext."""
  return (filename.endswith(BACKUP_ENDINGS)
          and (filename.startswith(name + ".")
               or re.match(re.escape(name) + r"_part\d+\.", filename) is not None))


def _find(folder, name, endings):
  """<name><ending>, else the first part's <name>_part1<ending>."""
  for stem in (name, name + "_part1"):
    for e in endings:
      p = os.path.join(folder, stem + e)
      if os.path.exists(p):
        return p
  return None


def _parts(folder, name):
  pat = re.compile(re.escape(name) + r"_part(\d+)\.wfnlog$")
  return len([f for f in os.listdir(folder) if pat.match(f)])


def _make_run(folder, name, label, when):
  table = None
  for e in TABLE_ENDINGS:
    if os.path.exists(os.path.join(folder, name + e)):
      table = os.path.join(folder, name + e)
      break
  if table is None:
    return None
  log = _find(folder, name, (".wfnlog",))
  wfn = _find(folder, name, WFN_ENDINGS)
  header = read_table_header(table)
  loginfo = read_wfnlog(log)
  program = program_name(header.get("source") or header.get("origin")
                         or loginfo.get("program") or "")
  if program in _OWN_SETTINGS:
    # writes no .wfnlog and no wavefunction: any beside its table are left
    # over from an earlier run (an ORCA energy must not be shown for it)
    log = wfn = None
    loginfo = read_wfnlog(None)
  if not program and wfn:
    program = {".gbw": "ORCA", ".xtb": "pTB"}.get(os.path.splitext(wfn)[1], "")
  run = dict(label=label, folder=folder, table=table, log=log, wfn=wfn,
             time=when, header=bool(header), program=program or "?",
             version=header.get("ORCA_Version") or loginfo.get("version", ""))
  for key in ("method", "basis_name", "charge", "multiplicity"):
    # the log says what really ran; the header what the GUI had set
    run[key] = loginfo.get(key) or header.get(key, "")
  run["extra"] = ""
  own = _OWN_SETTINGS.get(run["program"])
  if own:
    prefix, m_key, b_key, rest = own
    run["method"] = header.get(prefix + m_key, "")
    run["basis_name"] = header.get(prefix + b_key, "").upper()
    run["extra"] = " ".join(x for x in (_short(k, header.get(prefix + k, "")) for k in rest) if x)
  if not uses_basis(run["program"]):
    run["method"] = run["basis_name"] = ""
  run["energy"] = loginfo.get("energy", "")
  run["gap"] = loginfo.get("gap", "")
  for key in ("nbf", "atoms", "repulsion", "s2", "s2_ideal"):
    run[key] = loginfo.get(key, "")
  run["qmmm"] = header.get("ORCA_USE_CRYSTAL_QMMM", "") == "True"
  run["relativistic"] = header.get("Relativistic", "") == "True"
  # the solvent only acts in ORCA without embedding; elsewhere the header
  # still records the GUI's choice
  run["solvation"] = header.get("ORCA_Solvation", "") if run["program"] == "ORCA" and not run["qmmm"] else ""
  # disorder: one wavefunction per part; the first part's log is read
  run["parts"] = _parts(folder, name)
  run["fp"] = _fingerprint(folder, name)
  return run


def _short(key, value):
  """A setting as a chip has room for: 'embis_fixed_core' -> 'fc-EMBIS',
  ecutwfc 80.0 -> '80Ry'; k-points 'gamma' leave nothing."""
  v = str(value).strip()
  if key == "partition":
    return {"embis_fixed_core": "fc-EMBIS", "embis": "EMBIS", "mbis": "MBIS",
            "hirshfeld": "Hirshfeld"}.get(v.lower(), v)
  if key == "ecutwfc":
    try:
      return "%gRy" % float(v)
    except ValueError:
      return v
  if key == "ecutrho":
    return ""   # follows the wavefunction cutoff; the tip of the chip has it
  if key == "kpoints":
    return "" if v.lower() == "gamma" else "k" + v.replace(" ", "x")
  return v


def history_root(struct_dir):
  return os.path.join(struct_dir, HISTORY_DIR)


def scan(struct_dir, name):
  """All runs of structure `name` in `struct_dir`, oldest first. The latest,
  not yet archived run (the table in `struct_dir` itself) is included, with
  live=True, unless it is a copy of one in the history (a run switched to)."""
  runs = []
  root = history_root(struct_dir)
  prefix = name + "_"
  if os.path.isdir(root):
    for d in os.listdir(root):
      if not d.startswith(prefix):
        continue
      try:
        when = datetime.datetime.strptime(d[len(prefix):], _STAMP)
      except ValueError:
        continue
      run = _make_run(os.path.join(root, d), name, d, when)
      if run:
        runs.append(run)
  runs.sort(key=lambda r: r["time"])
  # a run switched to and then archived again by NoSpherA2 under a new name
  # (its table rewritten, so a new time): the same logs, shown once
  seen, unique = {}, []
  for r in runs:
    r["folders"] = [r["folder"]]
    if r["fp"] and r["fp"] in seen:
      # deleting the run shown deletes this copy too
      seen[r["fp"]]["folders"].append(r["folder"])
      continue
    seen[r["fp"]] = r
    unique.append(r)
  runs = unique
  top = _find(struct_dir, name, TABLE_ENDINGS)
  if top is not None and copy_of(runs, struct_dir, name) is None:
    when = datetime.datetime.fromtimestamp(os.path.getmtime(top)).replace(microsecond=0)
    run = _make_run(struct_dir, name, "latest (not archived)", when)
    if run:
      run["live"] = True
      runs.append(run)
  return runs


def _fingerprint(folder, name):
  """(file, size, mtime) of the logs and wavefunctions of the run in `folder`.
  These are copied with their times kept and never rewritten -- unlike the
  table, which Olex2 relabels to the current model when it takes it up."""
  fp = []
  for f in sorted(os.listdir(folder)):
    if belongs(f, name) and not f.endswith(TABLE_ENDINGS):
      st = os.stat(os.path.join(folder, f))
      fp.append((f, st.st_size, int(st.st_mtime)))
  return tuple(fp)


def copy_of(runs, struct_dir, name):
  """Index of the history run whose files are in `struct_dir` (a run switched
  to), or None. Told by the logs and wavefunctions; by the table only when
  there are none."""
  fp = _fingerprint(struct_dir, name)
  if fp:
    for i, r in enumerate(runs):
      if not r.get("live") and r["fp"] == fp:
        return i
    return None
  table = _find(struct_dir, name, TABLE_ENDINGS)
  if not table:
    return None
  size = os.path.getsize(table)
  sha = None
  for i, r in enumerate(runs):
    if r.get("live") or os.path.getsize(r["table"]) != size:
      continue
    if sha is None:
      sha = file_sha256(table)
    if file_sha256(r["table"]) == sha:
      return i
  return None


def active_index(runs, struct_dir, name):
  """Index of the run in use: the latest (not archived) one, or the one
  switched to."""
  for i, r in enumerate(runs):
    if r.get("live"):
      return i
  return copy_of(runs, struct_dir, name)


def _signature(run):
  return (run["program"], run["method"], run["basis_name"], run["charge"],
          run["multiplicity"], run["qmmm"], run["relativistic"], run["solvation"],
          run["parts"], run.get("extra", ""))


def _comparable(run):
  """Runs whose total energies can be compared: the same model of the same
  electrons -- everything of the signature but the multiplicity, so that the
  spin states of one level of theory are told apart by their energies; and
  the same size of the basis set, whatever its name says."""
  return (run["program"], run["method"], run["basis_name"], run["charge"],
          run["qmmm"], run["relativistic"], run["solvation"], run["parts"],
          run.get("extra", ""), run.get("nbf", ""), run.get("atoms", ""))


def group(runs, gap=None):
  """Split runs (oldest first) into series: a new series starts when the
  settings change -- an iterative refinement, however long it takes, and
  refinements repeated with the same settings stay one series. With `gap`
  (seconds), a pause longer than that starts a new one, too."""
  groups = []
  prev = None
  for r in runs:
    if (prev is None or _signature(r) != _signature(prev)
        or (gap is not None and (r["time"] - prev["time"]).total_seconds() > gap)):
      groups.append([])
    groups[-1].append(r)
    prev = r
  return groups


HARTREE_KJ = 2625.4996


def _float(value):
  try:
    return float(value)
  except (TypeError, ValueError):
    return None


def _changes(prev, run):
  """What the user changed from the series before (prev) to this one, as
  short items ("m=2", "def2-TZVP"); the whole setting when the program
  changed or there is no series before -- charge and multiplicity first, a
  chip has room for little more."""
  # a generator without charge and multiplicity (periodic XHARPy-QE) gets no "q=? m=?"
  q_m = (["q=%s" % (run["charge"] or "?"), "m=%s" % (run["multiplicity"] or "?")]
         if run["charge"] or run["multiplicity"] or run["program"] not in _OWN_SETTINGS else [])
  extra = run.get("extra", "")
  if prev is None or prev["program"] != run["program"]:
    level = "/".join(x for x in (run["method"], run["basis_name"]) if x)
    return q_m + ([level] if level else []) + ([extra] if extra else [])
  out = []
  if extra != prev.get("extra", ""):
    out.append(extra or "-")
  for key in ("method", "basis_name"):
    if run[key] != prev[key]:
      out.append(run[key] or "-")
  if run["charge"] != prev["charge"]:
    out.append(q_m[0])
  if run["multiplicity"] != prev["multiplicity"]:
    out.append(q_m[1])
  if run["qmmm"] != prev["qmmm"]:
    out.append("QM/MM" if run["qmmm"] else "no QM/MM")
  if run["relativistic"] != prev["relativistic"]:
    out.append("relat." if run["relativistic"] else "non-relat.")
  if run["solvation"] != prev["solvation"]:
    out.append(run["solvation"] or "no solvent")
  if run["parts"] != prev["parts"]:
    out.append("%d parts" % run["parts"])
  return out or ["same settings"]


def describe(groups):
  """One dict per series (groups from group()): its runs, what changed from
  the series before, its final energy (Eh, of its last run that has one) or
  pTB gap (eV), and -- among the series of the same comparable model -- the
  energy above the lowest (kJ/mol) and whether it is the lowest."""
  out = []
  prev = None
  for g in groups:
    last = g[-1]
    energies = [_float(r["energy"]) for r in g if _float(r["energy"]) is not None]
    gaps = [_float(r["gap"]) for r in g if _float(r["gap"]) is not None]
    out.append(dict(runs=g, run=last, changes=_changes(prev, last),
                    energy=energies[-1] if energies else None,
                    gap=gaps[-1] if gaps else None,
                    delta_kj=None, lowest=False))
    prev = last
  by_model = {}
  for s in out:
    if s["energy"] is not None:
      by_model.setdefault(_comparable(s["run"]), []).append(s)
  for same in by_model.values():
    if len(same) < 2:
      continue
    low = min(s["energy"] for s in same)
    for s in same:
      s["delta_kj"] = (s["energy"] - low) * HARTREE_KJ
      s["lowest"] = s["energy"] == low
  return out


def _top_files(struct_dir, name):
  return [f for f in os.listdir(struct_dir)
          if belongs(f, name) and os.path.isfile(os.path.join(struct_dir, f))]


def archive_top(struct_dir, name):
  """Clear the run in `struct_dir` into the history. A run switched to is
  already there: its copies are removed -- its table too, which Olex2 may
  have relabelled, the original staying in the history. Otherwise the files
  are moved as NoSpherA2 does at the start of a run: into <name>_<table
  mtime>. Returns the history folder, or None when there was nothing."""
  files = _top_files(struct_dir, name)
  table = _find(struct_dir, name, TABLE_ENDINGS)
  if not files or table is None:
    return None
  runs = scan(struct_dir, name)
  i = copy_of(runs, struct_dir, name)
  if i is not None:
    dest = runs[i]["folder"]
  else:
    stamp = datetime.datetime.fromtimestamp(os.path.getmtime(table)).strftime(_STAMP)
    dest = os.path.join(history_root(struct_dir), "%s_%s" % (name, stamp))
    if not os.path.isdir(dest):
      os.makedirs(dest)
  for f in files:
    src = os.path.join(struct_dir, f)
    dst = os.path.join(dest, f)
    if os.path.exists(dst) and (i is not None or os.path.getsize(dst) == os.path.getsize(src)):
      os.remove(src)
    else:
      shutil.move(src, dst)
  return dest


def switch_to(struct_dir, name, run):
  """Make `run` the current one: archive what is in `struct_dir`, then copy
  the run's files (table, .wfnlog, wavefunction) there, keeping their times so
  that NoSpherA2 archives them back into the same history folder. Returns the
  path of the table now in `struct_dir`."""
  if run.get("live"):
    return run["table"]
  archive_top(struct_dir, name)
  table = None
  for f in os.listdir(run["folder"]):
    if not belongs(f, name):
      continue
    dst = os.path.join(struct_dir, f)
    shutil.copy2(os.path.join(run["folder"], f), dst)
    if f.endswith(TABLE_ENDINGS):
      table = dst
  return table


# -- following a label table onto renamed atoms ------------------------------
# A table that names its columns by label (NoSpherA2 before July 2026) stops
# fitting once the atoms are renamed. Where the run kept the positions it was
# computed for, in column order (the ORCA log, a .wfn, a .molden), its columns
# are matched to the model's atoms by element and position instead, and the
# copied-in table gets those positions as scatterer ids: from then on it is an
# ordinary id table, and the refinement follows its atoms (and rotates the
# columns of atoms on a symmetry image) as it does any other.

BOHR = 0.529177210903


def _numbers(parts):
  try:
    return tuple(float(x) for x in parts)
  except ValueError:
    return None


def _orca_positions(text):
  key = "CARTESIAN COORDINATES (ANGSTROEM)"
  i = text.find(key)
  if i < 0:
    return None
  out = []
  for line in text[i:].splitlines()[2:]:
    p = line.split()
    xyz = _numbers(p[1:]) if len(p) == 4 else None
    if xyz is None:
      break
    out.append((p[0], xyz))
  return out or None


def _wfn_positions(text):
  # AIM .wfn: "  O    1    (CENTRE  1)   x y z  CHARGE =  8.0", in bohr
  out = []
  for m in re.finditer(r"(?m)^\s*([A-Za-z]{1,2})\s*\d+\s+\(CENTRE\s*\d+\)\s+"
                       r"(\S+)\s+(\S+)\s+(\S+)\s+CHARGE", text):
    xyz = _numbers(m.group(2, 3, 4))
    if xyz is None:
      return None
    out.append((m.group(1), tuple(v * BOHR for v in xyz)))
  return out or None


def _molden_positions(text):
  m = re.search(r"(?im)^\[Atoms\]\s*(\w*)", text)
  if not m:
    return None
  scale = BOHR if m.group(1).lower().startswith("au") else 1.0
  out = []
  for line in text[m.end():].splitlines()[1:]:
    p = line.split()
    if not p or p[0].startswith("["):
      break
    xyz = _numbers(p[3:6]) if len(p) >= 6 else None
    if xyz is None:
      return None
    out.append((p[0], tuple(v * scale for v in xyz)))
  return out or None


def run_positions(run):
  """[(element, (x, y, z) in A)] the run was computed for, in its table's
  column order, or None when it kept none (a pTB log, a .gbw)."""
  candidates = [(run.get("log"), _orca_positions)]
  folder, table = run.get("folder"), run.get("table")
  if folder and table:
    stem = os.path.splitext(os.path.basename(table))[0]
    candidates += [(os.path.join(folder, stem + ".wfn"), _wfn_positions),
                   (os.path.join(folder, stem + ".molden"), _molden_positions)]
  for path, reader in candidates:
    if not path or not os.path.exists(path):
      continue
    try:
      with open(path, errors="replace") as f:
        found = reader(f.read())
    except (IOError, OSError):
      continue
    if found:
      return found
  return None


def _mat(m, v):
  return tuple(sum(m[i][j] * v[j] for j in range(3)) for i in range(3))


def _wrap(d):
  return tuple(x - round(x) for x in d)


def _length(orth, d):
  return sum(x * x for x in _mat(orth, d)) ** 0.5


def align_columns(columns, model, ops, orth, tolerance=0.5):
  """Put the table's columns on the model's atoms by element and position.

  columns: [(Z, fractional xyz)] the table was computed for, in column order;
  model: [(Z, fractional xyz)] the atoms now; ops: [(R, t)] of the space group;
  orth: fractional -> cartesian (A).

  The run may have used another origin (a polar axis floats, a new solution
  starts anywhere) and other symmetry images of the atoms. One translation s
  is looked for that puts every column on a symmetry image of an atom of its
  element, each atom taken once. A translation changes nothing in an
  atom-centred table, so the column at x + s still describes that atom; one
  on an image R.x + t is rotated by the refinement as for any atom moved by
  symmetry. All or nothing, and two solutions that disagree are refused.

  Returns ([(model index, fractional xyz) per column], worst distance in A),
  or None.
  """
  images = {}
  for j, (z, f) in enumerate(model):
    for r, t in ops:
      images.setdefault(z, []).append((j, tuple(a + b for a, b in zip(_mat(r, f), t))))
  if any(z not in images for z, _f in columns):
    return None
  anchor = min(range(len(columns)), key=lambda c: len(images[columns[c][0]]))
  az, af = columns[anchor]
  found = None
  for _j, img in images[az]:
    s = tuple(a - b for a, b in zip(img, af))
    out, taken, worst = [], set(), 0.0
    for z, f in columns:
      p = tuple(a + b for a, b in zip(f, s))
      near = sorted((_length(orth, _wrap(tuple(a - b for a, b in zip(p, g)))), j, g)
                    for j, g in images[z])
      d, j, g = near[0]
      if d > tolerance or j in taken or any(
          d2 <= tolerance for d2, j2, _g in near[1:] if j2 != j):
        out = None
        break
      taken.add(j)
      worst = max(worst, d)
      out.append((j, tuple(a - round(a - b) for a, b in zip(p, g))))
    if out is None:
      continue
    if found is not None and [j for j, _p in found[0]] != [j for j, _p in out]:
      return None
    if found is None or worst < found[1]:
      found = (out, worst)
  return found


# -- tidying up ---------------------------------------------------------------

def folder_size(path):
  """Bytes in the files directly in `path` (a history folder holds no sub-folders)."""
  total = 0
  try:
    for e in os.scandir(path):
      if e.is_file():
        total += e.stat().st_size
  except OSError:
    return 0
  return total


def run_size(run):
  """Bytes a run takes in the history (with the copies shown as it); 0 for the
  latest, not yet archived run, which is not in the history."""
  if run.get("live"):
    return 0
  return sum(folder_size(f) for f in run.get("folders", [run["folder"]]))


def delete_run(struct_dir, run):
  """Remove a run's history folder(s). Only folders directly inside this
  structure's history are removed; the latest, not yet archived run (its
  files are the structure's own) never. Returns the folders removed."""
  if run.get("live"):
    raise ValueError("%s is the latest run, not in the history" % run["label"])
  root = os.path.normcase(os.path.abspath(history_root(struct_dir)))
  removed = []
  for f in run.get("folders", [run["folder"]]):
    path = os.path.abspath(f)
    if os.path.normcase(os.path.dirname(path)) != root:
      raise ValueError("%s is not a folder of %s" % (path, root))
    shutil.rmtree(path)
    removed.append(path)
  return removed


def human_size(n):
  for unit in ("B", "kB", "MB", "GB"):
    if n < 1024 or unit == "GB":
      return ("%d %s" if unit == "B" else "%.1f %s") % (n, unit)
    n /= 1024.0
