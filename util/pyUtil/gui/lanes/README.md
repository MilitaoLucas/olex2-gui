# History Lanes

The panel `etc/gui/history-lanes.htm` (Work tab), next to the old History, which is unchanged.
Agreed with Horst on 12 December 2026.

| File | What |
|---|---|
| `PyToolLib/history_lanes.py` | sorts a History into data set > solution > lane > entry; finds an entry's NoSpherA2 table. No Olex2 imports |
| `gui/lanes/__init__.py` | draws the picture and its map, `spy.gui.lanes.*` |
| `PyToolLib/History.py` | `Node.tsc`, `Node.kept`, `Node.time` are new; `describe_tsc`, `restore_tsc` |
| `PyToolLib/res_merge.py` | changes made while a CIF is loaded, put into its instructions |
| `PyToolLib/cif_refine.py` | refining a loaded CIF (mock-up); its entries show in the same panel |
| `PyToolLib/tests/test_history_lanes.py`, `test_cif_history.py`, `test_cif_block.py` | tests |

## Rules

- **Lane** = NoSpherA2 off / its level x Kinematic / N-Beam x mask. The number of beams is only in the tooltip.
  Nothing about lanes is stored; they are worked out from each entry's .res and settings, so old histories have
  them. NoSpherA2 settings in the .res header come before those in the settings text.
- **Solution** = a square of its own above the lanes, with the method (`solved_by`). FLINT refines its solution after
  the run; `RunPrg.after_tidy` then puts the final model, R1 and wR2 into the entry (`History.update_solution`).
- **Pruning**: a refinement removes solutions of earlier Olex2 sessions that were never refined (`unrefined`,
  `History.prune_unrefined`). Not the first, current or kept ones, nor those of this session (AutoChem returns to them).
- **EXTI, anharmonic, DISP** make no lanes; they are in the tooltip (`model_extras`).
- **Side loop** = EXTI, anharmonic or DISP switched on and off again: up to 5 entries, R1 back within 0.1 % (or 2 % of
  its value), none kept (`side_loops`). Drawn as one mark (E, A, D, + for several); a click opens it. Nothing is
  deleted. It does not count for "best", unless the current entry is in it. In 3290 real lanes there are 268 such
  on/off stretches; the long ones hold real work, hence the limits.
- **Colours**: `user.lanes.colour_range` (lanes.phil). 0 = the fixed limits `user.diagnostics.refinement.R1.grade1-3`;
  otherwise green is the best R1 of the solution, red that many percent above it. The last line of the picture sets it.
- **Compare** (below the lanes of a solution with more than one NoSpherA2 level): the latest entry of every lane with
  R1, wR2, energy above the lowest, pTB gap and <S**2> (`wavefunctions`). Energies are compared only within one
  method, charge, size of basis set and number of atoms (`nsa2_runs._comparable`): "3-21G" may come with another
  basis set on the metal (567 and 1145 functions for Co110, 2.5 Eh apart). "~" in red: the nuclear repulsion
  differs by more than 0.1 Eh, so another geometry (one refinement of Co110 moved the energy by 735 kJ/mol).
- **Click** loads or shows (`user.lanes.click_shows`): Olex2's html has no right or double click.
- **Faded** = the latest entry of the lane was not made from it.
- **Data set** = another measurement or reduction. The same data on another scale (same indices, one factor) are
  one data set: `same_measurement`.
- **Tables** are not kept in the History (up to some 100 MB), only how to find their run: by the logs, else by the
  end of the table. Olex2 rewrites the start of a table (atom ids) and its time after the entry is made.
  For the coming small table format inside the CIF, `Node.tsc` is the place to say so.
- RODFolder data sets could become further headings: one more item in the list `build()` returns.

## Ideas, not decided
- **Other solutions as coloured chips**, folded away as in the old History's tree view.
