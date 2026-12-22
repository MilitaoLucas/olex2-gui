"""
gui/checking.py

Olex2 entry point for the checking engine (PyToolLib/checks). The engine
itself has no Olex2 imports; this module finds the loaded CIF and prints
the findings in the console.

  spy.checks.run_checks()                    every structure in the loaded CIF
  spy.checks.run_checks(shelx_2574352)       one structure
  spy.checks.run_checks(warn,bad)            only the problems
  spy.checks.run_checks(C:/x/y.cif)          another CIF
  spy.checks.run_checks(shelx_2574352,bad)   combined, in any order

spy passes its arguments split at commas and by position, so they are
recognised by what they are: a level word is a level, a name ending in
.cif is a file, anything else a block. block=, levels=, path= also work.

The engine (cctbx) is imported on the first call, not at start-up.
"""

import os
import sys

from olexFunctions import OV

_LEVELS = ("good", "info", "warn", "bad")


def loaded_cif():
  """The CIF behind the loaded structure, or None. A multi-CIF file loaded
  in Olex2 is the file itself; for a .res/.ins the CIF of the same name."""
  full = OV.FileFull() or ""
  if full.lower().endswith(".cif") and os.path.isfile(full):
    return full
  if OV.FilePath() and OV.FileName():
    cif = os.path.join(OV.FilePath(), OV.FileName() + ".cif")
    if os.path.isfile(cif):
      return cif
  return None


def options():
  """How the checks write values into their notes, from the Olex2 settings: pass to checks.run(options=...).
  user.r_factors_in_percent: R1, wR2, R_int as 8.57% (default) or as 0.0857."""
  v = OV.GetParam('user.r_factors_in_percent', True)
  return dict(r_percent=v not in (False, "False", "false", 0))


def parse_args(args, kwargs):
  """(block, levels, path) from spy's positional pieces, or a message."""
  block, path, levels = "", "", []
  items = [str(a) for a in args] + ["%s=%s" % kv for kv in kwargs.items()]
  for item in items:
    item = item.strip().strip('"\'').strip()
    if not item:
      continue
    key, value = "", item
    if "=" in item:
      key, value = [s.strip().strip('"\'') for s in item.split("=", 1)]
      key = key.lower()
    if key == "levels" or (not key and value.lower() in _LEVELS):
      for l in value.split(","):
        if l.strip().lower() not in _LEVELS:
          return "unknown level %s (use %s)" % (l.strip(), ",".join(_LEVELS))
        levels.append(l.strip().lower())
    elif key == "path" or (not key and value.lower().endswith(".cif")):
      path = value
    elif key == "block" or not key:
      if block:
        return "two blocks given (%s, %s): one, or none for all" % (block, value)
      block = value
    else:
      return "unknown setting %s= (use block=, levels=, path=)" % key
  return block, tuple(levels) or ("warn", "bad", "info"), path


def run_checks(*args, **kwargs):
  """Check every structure of the loaded CIF (or one block, or another
  file) and print the findings per structure."""
  parsed = parse_args(args, kwargs)
  if isinstance(parsed, str):
    print("Checks: %s" % parsed)
    return
  block, want, path = parsed
  cif = path or loaded_cif()
  if not cif:
    print("Checks: no CIF for the loaded structure (%s)" % (OV.FileFull() or "nothing loaded"))
    return

  import checks
  try:
    names = [block] if block else checks.blocks(cif)
    print("Checks: %s, %d structure%s ..." % (os.path.basename(cif), len(names), "" if len(names) == 1 else "s"))
    rep = checks.run(cif, block=block or None, options=options())
  except checks.CheckError as err:
    # no CIF, unreadable CIF, no such block: a plain message
    print("Checks: %s" % err)
    return
  except Exception as err:
    print("Checks failed on %s: %s: %s" % (cif, type(err).__name__, err))
    if hasattr(sys, '_wing_debugger'):
      raise
    return

  text = checks.notes_text(rep, levels=want)
  print(text)
  counts = dict((l, 0) for l in _LEVELS)
  for f in rep.findings:
    counts[f.level] = counts.get(f.level, 0) + 1
  failed = sum(len(b.failed) for b in rep.blocks)
  summary = "%d bad, %d warn, %d info%s" % (
    counts["bad"], counts["warn"], counts["info"],
    ", %d check(s) failed" % failed if failed else "")
  print("Checks: %s" % summary)
  save_text(cif, block, want, text, summary)


def save_text(cif, block, levels, text, summary):
  """Write the notes next to the CIF as <CIF name>_checks.txt (replaced on
  each run). A write failure is printed; the console output stands."""
  import datetime
  import checks
  out = os.path.splitext(cif)[0] + "_checks.txt"
  head = [
    "Checks of %s" % os.path.basename(cif),
    "%s, checks engine version %s, levels %s%s" % (
      datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), checks.VERSION, ",".join(levels),
      ", block %s" % block if block else ""),
    summary,
    "",
  ]
  try:
    with open(out, "w", encoding="utf-8") as f:
      f.write("\n".join(head) + "\n" + text)
  except OSError as err:
    print("Checks: could not write %s: %s" % (out, err))
    return
  print("Checks: written to %s" % out)


OV.registerFunction(run_checks, False, 'checks')
