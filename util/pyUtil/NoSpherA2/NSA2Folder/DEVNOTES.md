# NSA2Folder: development notes

Chips for the NoSpherA2 runs of the loaded structure; a click makes that run's
table the current one. Self-contained: nothing in NoSpherA2 (Florian's code)
imports or knows about this folder. Delete the folder and it is gone.

## Loading

Automatic: `NoSpherA2/__init__.py` imports `nsa2_folder` at startup when this
folder exists (a guarded hook at its end; a failure only prints a message).
That is the only line outside this folder. Delete the folder and the tool is
gone. (In fast-startup mode, OLEX2_FAST_STARTUP, NoSpherA2 and so this tool
load on first use.)

To reload after editing:

    py.run basedir()/util/pyUtil/NoSpherA2/NSA2Folder/start.py

It appears as an h3 block,
"NoSpherA2-Runs", at the bottom of NoSpherA2's own refine panel (only shown
when NoSpherA2 is switched on). To get there, `_inject_h3()` reads
`NoSpherA2_refine_interface.htm` from disk, inserts one `#include` line before
its closing `row_table_off`, and writes the result into Olex2's virtual file
system only. The file on disk is not changed.

Not yet confirmed inside Olex2: under which VFS key the include of
`..\util\pyUtil\NoSpherA2\NoSpherA2_refine_interface.htm` is looked up.
`_inject_h3` writes the text under several spellings of the path. If the
block does not appear, that is the place to look.

(The first version was an h2 tool in the Tools tab via `add_tool_to_index`;
`_remove_old_h2()` takes it out of the index for the running session.)

## Files

- `nsa2_runs.py`: reading the history, grouping, switching. No Olex2 imports.
- `nsa2_folder.py`: the Olex2 part (chips, image map, `spy.nsa2folder.*`).
- `nsa2folder.htm` (the h3 block), `nsa2folder-tidy.htm` (the Tidy row; put in the VFS
  under that bare name by `_inject_h3`, `#includeif spy.nsa2folder.is_tidy()`),
  `nsa2folder.phil` (columns, chip height, hide_unusable).
- `tests/test_nsa2_runs.py`: unittest on a synthetic history in a temp dir.

## How the data hangs together

- `olex2/NoSpherA2_history/<name>_<table mtime>/` holds one wavefunction run:
  `.tscb`, `.wfnlog`, and `.gbw`/`.xtb`/... NoSpherA2 moves the files of the
  previous run there at the start of the next one, so the latest run sits in
  the structure folder until then (the chip marked `*`).
- Disorder: one log and wavefunction per part, `<name>_part<N>.wfnlog/.xtb`,
  and one merged `<name>.tscb`. `belongs()` decides which files are a run's.
- `olex2/Wfn_job/backup_N` is the job folder of run N (input geometry,
  ORCA .inp / pTB .log). Not used here yet.
- One history entry per wavefunction calculation: a refinement with 5
  iterations makes 5 entries. They are grouped into *series* (`group()`):
  consecutive runs with the same settings (program, method/basis, charge,
  multiplicity, QM/MM, relativistic, solvent, parts), however long the
  pauses -- an iterative refinement, or one repeated, is one series.
- Top row: one chip per series (program xN / what changed from the series
  before, e.g. `m=2`; q/m and level of theory when the program changed /
  energy). Click: switches to the series' latest run (unless one of its runs
  is in use already) and shows its runs in a second row (notch on the opened
  chip); a run chip switches to that run (`use_run`).
- Energy (`describe()`): the series' last run's final energy. Series of the
  same program, method, basis, charge, QM/MM, relativistic, solvent and parts
  are compared (so spin states of one level of theory): the lowest gets a dot
  and "lowest E", the others "+x kJ/mol". pTB writes no total energy (shows
  its HOMO-LUMO gap); SALTED leaves no log ("no energy").
- Settings come from the table's `NSA2_*` header lines, and from the .wfnlog
  when the table has none (older tables) or when the log knows better.
  Method and basis are hidden for programs that do not use them (pTB etc.);
  the header records the GUI's choice regardless.

## Switching (`use_run`)

0. A table that names its columns by label (before July 2026) whose labels
   the model no longer has (`_label_problem`; e.g. O001 -> O1) is matched by
   position instead: the positions the run was computed for, in column order
   (ORCA log "CARTESIAN COORDINATES (ANGSTROEM)", .wfn, .molden;
   `run_positions`), are put on the model's atoms by element with one common
   translation (another origin -- a polar axis floats -- and symmetry images
   allowed; `align_columns`, all or nothing). After the copy (step 2) the
   table gets those positions as scatterer ids (`update_scatterers_in_file`):
   an ordinary id table from then on, and the refinement rotates the columns
   of atoms on a symmetry image as for any symmetry move. The history copy is
   not touched. Refused, with nothing changed, when the run kept no positions
   (pTB logs), is disordered (parts), or does not match one to one.
   Sucrose 2026-11-24: 10 of 13 such runs matched (0.09-0.43 A); the O001
   runs sit at origin + b/2 and on the 2(1) image.
1. What is in the structure folder is cleared into the history
   (`archive_top`). A run switched to earlier is recognised by its logs and
   wavefunctions (`copy_of`, by name, size and time); its copies are removed.
   Anything else is moved as NoSpherA2 would (folder named by the table's
   mtime).
2. The chosen run's files are copied in with their times kept.
3. As choosing the file under "Source of tsc" (`change_tsc_generator`):
   `source` is set to the table, the other generators' flags reset, and
   `nsa2_adopt_tsc_file(<name>.tscb, normalise=False)` takes it up with its
   history run as origin. NoSpherA2 Options is opened on it.
4. Only the table, log and wavefunction are switched, never the model: the
   next refinement refines the current model against that table. The table
   header records the H model it was computed for (`NSA2_h_model`: n H, riding,
   anisotropic; utilities.nsa2_hydrogen_model, written since 2026-11-12); a
   difference (riding vs free H moves the H, so the table is off) is warned
   about here and again when a refinement reads the table
   (cctbx_olex_adapter._report_table_fingerprint). Warned, not refused, like
   the cell/hkl checks. Older tables carry no H record and pass silently.

## Usable or not, hiding, tidying up

- `_verdict(run)`: ('', '') or (problem, why), cached per (table, mtime, size,
  model labels); the model context (ids, cell, ops) is cached per labels too.
  Unusable = label table whose labels the model lacks AND no position match.
- Unusable chips are faded (colour 35 %, text 55 % towards the background),
  the tooltip says why, a click prints it. A series is faded only when none of
  its runs can be used; its click uses its latest usable run.
- `nsa2folder.hide_unusable`: hides those series / runs (not while tidying).
- Tidy (session state, not saved): a run click marks / unmarks (red frame and
  cross); Mark unusable, Clear marks, Delete marked (asks, with the size).
  `nsa2_runs.delete_run` removes only folders directly in this structure's
  history, never the live run; copies shown as one run (same logs, `folders`)
  go with it. The run in use is never deleted.

## Pitfalls

- Olex2 ships Pillow 7.1.2: no `ImageDraw.rounded_rectangle`, no `textbbox`.
  `nsa2_folder.py` falls back to drawing by hand / `font.getsize`. A system
  Python has a newer Pillow, so test renders there can hide this.
- Olex2 rewrites a table soon after taking it up (labels to the current
  model; sucrose: 17 s after the switch, size changed). So a copied table is
  not byte-identical to its history original. Runs are matched by their
  logs/wavefunctions instead, and a run NoSpherA2 later re-archives under
  a new name is shown once (`scan` drops repeats of the same logs).
- 2026-10-25: the first switch code ignored `_part<N>` files and left a
  disordered structure (Mo, HECRA workshop) with run 1's table next to the
  latest run's wavefunctions. Put right by hand; `belongs()` fixes the cause.

## Open

- No quality figures yet (R1, wR2, residual density): `<name>.NoSpherA2`
  has them (and an SCF Energy column) for the *last* refinement only; it is
  overwritten. A copy per series would be needed to show R1 on the chips.
- Charge is unknown for pTB runs whose table has no header (log has none).
- Wfn_job/backup_N could be linked to its chip (same N, same times).
