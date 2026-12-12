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
- **Faded** = the latest entry of the lane was not made from it.
- **Data set** = another measurement or reduction. The same data on another scale (same indices, one factor) are
  one data set: `same_measurement`.
- **Tables** are not kept in the History (up to some 100 MB), only how to find their run: by the logs, else by the
  end of the table. Olex2 rewrites the start of a table (atom ids) and its time after the entry is made.
  For the coming small table format inside the CIF, `Node.tsc` is the place to say so.
- RODFolder data sets could become further headings: one more item in the list `build()` returns.
