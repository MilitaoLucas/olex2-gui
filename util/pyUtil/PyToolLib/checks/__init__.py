"""One checking engine for Olex2: a CIF in, short findings out.

  from checks import run
  report = run("structure.cif")                 # every structure in the file
  for f in report.findings:                     # Finding: id, level, note, values, anchors, block ...
    print(f.level, f.note)

Rules (see the plan in the developer notes, 'One checking engine for Olex2'):
  - the CIF is the only input: what it holds and what it embeds (.res, .hkl, .fcf, .fab text);
  - no network, ever; no Olex2 imports in the engine, so it runs anywhere cctbx runs;
  - findings, not prose: each tool shows them its own way;
  - one set of limits (core.LIMITS), overridable per call.
"""

import os

from .core import LIMITS, OPTIONS, LEVELS, Finding, CheckError, Skip, check, registry, run_checks
from .cifdata import CifFile, CifData

# the checks register themselves on import
from . import hydrogens  # noqa: F401
from . import refinement  # noqa: F401
from . import publication  # noqa: F401
from . import practice  # noqa: F401
from . import bondref  # noqa: F401
from . import consistency  # noqa: F401
from . import platon  # noqa: F401
from . import cifitems  # noqa: F401

VERSION = 1


class BlockReport(object):
  def __init__(self, name, findings, skipped, failed):
    self.name, self.findings, self.skipped, self.failed = name, findings, skipped, failed

  def notes(self, levels=("warn", "bad", "info")):
    return [f.note for f in self.findings if f.level in levels]


class Report(object):
  """The findings for one CIF file, per structure (data block)."""

  def __init__(self, path):
    self.path = path
    self.blocks = []   # [BlockReport] in file order

  @property
  def findings(self):
    return [f for b in self.blocks for f in b.findings]

  def block(self, name):
    return next((b for b in self.blocks if b.name.lower() == str(name).lower()), None)


def blocks(path):
  """The data blocks of a CIF that hold a structure."""
  return CifFile(path).structure_blocks


def run(path, block=None, limits=None, only=None, skip=None, options=None):
  """Check one structure (block) or every structure of a CIF. Returns a Report.
  options: how notes write values (core.OPTIONS), e.g. dict(r_percent=False) for R factors as fractions."""
  cf = CifFile(path)
  names = [block] if block else cf.structure_blocks
  rep = Report(os.path.abspath(path))
  for name in names:
    try:
      cd = CifData(cf, name)
    except CheckError:
      raise
    except Exception as e:  # cctbx could not build this structure: the other blocks are still checked
      rep.blocks.append(BlockReport(name, [], {}, {"read": "%s: %s" % (type(e).__name__, e)}))
      continue
    found, skipped, failed = run_checks(cd, limits=limits, only=only, skip=skip, options=options)
    rep.blocks.append(BlockReport(cd.name, found, skipped, failed))
  return rep


def notes_text(report, levels=("warn", "bad", "info")):
  """The findings as plain lines per structure: '**block**' then '- note' lines."""
  out = []
  for b in report.blocks:
    out.append("**%s**" % b.name)
    for f in b.findings:
      if f.level in levels:
        out.append("- [%s] %s" % (f.level, f.note))
    for k, v in sorted(b.failed.items()):
      out.append("- [check failed] %s: %s" % (k, v))
    out.append("")
  return "\n".join(out)
