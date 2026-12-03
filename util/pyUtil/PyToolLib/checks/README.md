# checks — one checking engine for Olex2

A CIF goes in; short findings come out. CifPlus, StructureChecking, the Dashboard, the structure-quality
panel, NoSpherA2 and others each show them their own way. The plan is in the developer notes
("One checking engine for Olex2: discussion plan", www.olexsys.org/dev/checking-engine/).

## Rules

- **The CIF is the only input:** what it holds and what it embeds (instructions, reflections, Fo/Fc, .fab).
- **No network, ever.** No Olex2 imports in the engine: it runs anywhere Olex2's cctbx runs.
- **Findings, not prose.** Each finding has a one-line `note` with the numbers, plus `values` and `anchors`.
- **One set of limits:** `core.LIMITS`, overridable per call (`run(..., limits={...})`).

## Use

```python
import checks
rep = checks.run("download.cif")              # every structure in the file; block="name" for one
for b in rep.blocks:
  for f in b.findings:                         # f["id"], f["level"], f["note"], f["values"], f["anchors"] ...
    if f["level"] != "good":
      print(b.name, f["note"])
print(checks.notes_text(rep))                  # plain '- [warn] note' lines per structure
```

In Olex2 (`util/pyUtil/gui/checking.py`, imported at start-up; the engine loads on the first call):

```
spy.checks.run_checks()                      every structure in the loaded CIF (a multi-CIF too)
spy.checks.run_checks(shelx_2574352)         one structure
spy.checks.run_checks(warn,bad)              only the problems (default warn,bad,info)
spy.checks.run_checks(C:/x/y.cif)            another CIF
spy.checks.run_checks(shelx_2574352,bad)     combined, any order
```

spy splits arguments at commas and passes them by position, so they are recognised by what they are:
level words, a `.cif` path, else a block name. Each run also writes the notes to `<CIF name>_checks.txt` next to
the CIF (replaced each time).

A `Finding` is a dict: `id, group, level (good/info/warn/bad), note, label, value, limit, detail, todo,
sources, values, anchors (atoms / items / hkl), block`. The `label … todo` fields are the Dashboard's row
format. A check that can't run says why in `BlockReport.skipped`; a crash goes to `BlockReport.failed`
(re-raised under the Wing debugger).

## Files

| file | what |
|---|---|
| `core.py` | Finding, the `@check` registry, `LIMITS`, the runner |
| `cifdata.py` | `CifFile` (read once) and `CifData` (one structure and what it embeds) |
| `instructions.py` | the embedded SHELX instructions: SHEL (either order), OMIT, TWIN, WGHT used/suggested, L.S., peaks after END |
| `connectivity.py` | bonds from distances: symmetry, site symmetry, disorder groups, assemblies, negative groups |
| `hydrogens.py` | missing H atoms, too many neighbours, water without H; impossible geometry |
| `refinement.py` | instructions vs CIF, TWIN in a centrosymmetric group, weights, L.S. cycles, OMIT analysis |
| `publication.py` | journal / checkCIF criteria (from the Dashboard's review) |
| `practice.py` | good practice checkCIF does not test: mask, formula, software, resolution supported by the data, Ueq, peaks (from the Dashboard) |
| `cifitems.py` | the CIF items: required items per topic (`items_data`, `items_refinement`, ...), superseded items, default temperature, pressure, crystal size, absorption correction needed, Ueq range, restraints described, weighting scheme (moved from CifPlus) |
| `bondref.py` | bond lengths against typical values (Allen et al. 1987, Allen & Bruno 2010, Cordero et al. 2008) |
| `consistency.py` | recomputed against reported: R values, reflection counts, instructions vs atoms and cell, raw reflections, Rint, residual density; the NoSpherA2 `.tsc` hash |
| `platon.py` | checkCIF: run PLATON, read the `.chk`, match the `_vrf_` replies; the check only reads a report that is there |
| `maps.py` | residual map from the Fo/Fc list (IAM phases), cube file, fractal dimension plot via NoSpherA2 |
| `stats.py`, `fcalc.py`, `elements.py` | merging statistics (`data_quality`: R_meas, R_p.i.m., CC½, CC*, CC_work, Bijvoet differences by shell), Fc from the model, element helpers |

## Adding a check

```python
from .core import check, Skip

@check("my_check", "model", order=50)
def my_check(cd, out):
  if not cd.instructions:
    raise Skip("the CIF embeds no instructions")
  out.add("my_check", "Label", "value", "limit", "warn", ["practice"], note="one line with the numbers",
          values=dict(...), anchors=dict(atoms=[...]))
```

Import the module in `__init__.py`. Add a test in `tests/test_checks.py`.

## Tests

```
D:/Python38/python.exe -W ignore -m unittest discover -s util/pyUtil/PyToolLib/checks/tests
```

Outside Olex2, with Olex2's cctbx (`tests/_env.py`). `tests/data`: sucrose (P2₁) and malbac (P-1)
from the samples. `TestBenchmark` runs only where its (confidential) test case exists.

## How the hydrogen check decides

- **Neighbours come from distances** (covalent radii + 0.45 Å), not from `_geom_bond`, because SHELXL leaves the bonds to H out. Different groups of one disorder (assembly) are never bonded to each other. In a negative group, nothing bonds to a symmetry copy of that group. An atom on a special position also gets the neighbours its site symmetry generates.
- **H atoms count by occupancy**, relative to the atom's own occupancy: six half-H atoms of a rotating methyl count as three. They count from every group that can coexist with the atom, because the H atoms of a disordered region are often put of a disordered region into other groups than the heavy atoms.
- **How many H the geometry asks for** comes from the non-H neighbours of each disorder configuration: their number, the bond lengths and the angles. Only clear cases count. An atom is reported only when it is short of H atoms in every configuration.
- **Left out:** atoms bonded to a metal; atoms of disorder across a symmetry element without a negative PART; atoms with an impossible bond nearby (the geometry check reports those instead).

## Status (2026-11-30)

- **First version:** ported from the Dashboard (publication, practice, stats, fcalc), plus the new checks:
  - missing H atoms
  - impossible geometry
  - TWIN in a centrosymmetric space group
  - weights against the suggested ones
  - L.S. cycles
  - OMIT analysis (beamstop shadow, strong reflections, low-angle gaps)
- **SHEL fix:** SHEL in either order, everywhere the engine reads it.
- **CC½ in `resolution_real`:** σ-τ CC½ per shell from unmerged data (multiplicity ≥ 3 in the outer shells), significance at p = 0.001, reported in the note and `values`; changes a level only when `cc_half_soften` is set (default `None`). Why: developer notes, "What the checks test".
- **Tested on real cases:** the hydrogen and geometry checks were run on about 350 real structures. The remaining reports were looked at and are mostly real.
- **The Dashboard uses this engine** (2026-11-30): it keeps no copy of the checks, the CIF reader, the statistics,
  the bond table, the maps or the PLATON code; only its page.
- **CifPlus' analysis moved here** (2026-11-30): every threshold CifPlus' panel sections used is now a core
  check or limit (`cifitems.py`; residual density by the heaviest element in three tiers; mean shift/su;
  PLATON's bond precision and formula from the `.chk`). CifPlus keeps only the display: values from the CIF,
  colours and texts from these findings. Its own limits are gone.
  Not moved: the solvent-accessible-void calculation (needed the live Olex2 model; it was switched off in CifPlus).
- **Twins and PLATON codes** (2026-12-01): `CifData.twinned()` also counts HKLF 5 and refined twin fractions;
  HKLF 5 data without R_int (`CifData.hklf5()`) get an info finding `rint_twin` instead of a missing item;
  inversion and merohedral twins (HKLF 4) still need R_int. Findings taken from PLATON's report
  (`bond_precision`, `chk_formula`) name the alert behind them with its grade and whether the CIF answers it
  ("PLATON PLAT340, B alert, answered"). The `checkcif` note names every A/B alert with its reply or "no reply"
  (`values["ab"]`).
- **R factors in per cent** (2026-12-01): `core.OPTIONS["r_percent"]` (default True) decides how notes write
  R1, wR2 and R_int (`fmt_r`, `fmt_r_limit`); values and limits stay fractions. `run(options=...)` overrides it;
  in Olex2 `gui.checking.options()` reads the setting `user.r_factors_in_percent`.
- **Not yet done:**
  - Limits in a core phil scope.
- **Olex2 command:** `spy.checks.run_checks()` prints the notes for the loaded CIF (tested outside Olex2 on the benchmark; not yet in a live Olex2).
