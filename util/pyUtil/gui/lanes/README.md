# History Lanes

The panel `etc/gui/history-lanes.htm` (Work tab), next to the old History, which is unchanged.
Agreed with Horst on 12 December 2026.

| File | What |
|---|---|
| `PyToolLib/history_lanes.py` | sorts a History into data set > solution > lane > entry; finds an entry's NoSpherA2 table. No Olex2 imports |
| `gui/lanes/__init__.py` | draws the picture and its map, `spy.gui.lanes.*` |
| `PyToolLib/History.py` | `Node.tsc`, `Node.kept`, `Node.time`, `Node.ed_z` are new; `note_z`; `describe_tsc`, `restore_tsc` |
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
  `History.prune_unrefined`). Not the first or current one, those with a star, nor those of this session (AutoChem returns to them).
- **EXTI, anharmonic, DISP** make no lanes; they are in the tooltip (`model_extras`).
- **Side loop** = EXTI, anharmonic or DISP switched on and off again: up to 5 entries, R1 back within 0.1 % (or 2 % of
  its value), none kept (`side_loops`). Drawn as one mark (E, A, D, + for several); a click opens it. Nothing is
  deleted. It does not count for "best", unless the current entry is in it. In 3290 real lanes there are 268 such
  on/off stretches; the long ones hold real work, hence the limits.
- **Colours**: `user.lanes.colour_range` (lanes.phil). 0 = the fixed limits `user.diagnostics.refinement.R1.grade1-3`;
  otherwise green is the best R1 of the solution, red that many percent above it. The first line of the picture sets it.
- **Best** = the lowest R1 of the lane's entries that are not faded, not in a side loop and use at least 90 % of the
  reflections of its latest one (`PART`; a test on 551 of 3269 reflections gave 2.75 % in a real lane). It has a bar
  below its square. The best lane, solution and value of a Compare column are bold and green.
- **Electrons**: EDT, N (beams) and P (integration points) come from the .res header (`ed_settings`); Olex2 writes N
  and P only when they are not the default. The Z score and R gap (the difference in R1 between the hands) are
  computed after the entry is stored and cleared by the next refinement, so `History.note_z` puts them into
  `Node.ed_z`: after a refinement (RunPrg) and when the panel is drawn (the test's own button). For older entries they
  are read from the header of the next entry, when they are new there (`z_result`). Not when the test refined both
  hands (`refine_after_inversion`): nothing says which entry was kept. When the test inverted the structure, the entry
  shows a negative Z. In brackets in Compare: from another entry of the lane.
- **Compare** (below the lanes of a solution with more than one NoSpherA2 level, or any N-Beam lane): the best entry of
  every lane with R1, wR2, the electron values, energy above the lowest, pTB gap and <S**2> (`wavefunctions`). Energies are compared only within one
  method, charge, size of basis set and number of atoms (`nsa2_runs._comparable`): "3-21G" may come with another
  basis set on the metal (567 and 1145 functions for Co110, 2.5 Eh apart). "~" in red: the nuclear repulsion
  differs by more than 0.1 Eh, so another geometry (one refinement of Co110 moved the energy by 735 kJ/mol).
- **Name and star** (below the picture; the star was called Keep): `Node.label` and `Node.kept` of the current entry.
  A star only means: never folded away, never pruned. A named solution keeps its own label in `Node.first_label`,
  which says how it was solved.
- **best** is a link (`best`): opens the solution, then loads or shows its best entry. The solution with the best
  entry is always listed; if it is not among the first ones it takes the last place before "more".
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
