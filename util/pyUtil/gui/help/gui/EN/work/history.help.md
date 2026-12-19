# history-target
All refinements and
solution of the structure
are available from here.


# History
Every step along the process of structure solution and refinement (i.e., every click of the **Refine** button) is automatically recorded by Olex2 in a "History" database. Each coloured vertical bar in this graph represents a single step along the refinement process. The height of each vertical bar represents the R1 value at that step in the refinement process. Clicking on any of the vertical bars reverts the structure back to its status at that previous step in the refinement. Re-refining at this point creates a new branch in the refinement history (see **History Tree** below).

## Left Arrow
Click on the left arrow to see steps further back in the refinement process.

## Right Arrow
Click on the right arrow to see more-recent steps in the refinement process.

## Show All Bars
Click this link to show *all* the steps in the refinement process.

## Split Display
Click this link to show only the last few steps in the refinement process.

## Scale
Larger numbers of **Scale** increase the height of the vertical bars, making it easier to distinguish small changes in R1 value between steps in the refinement.

## Reload .ins
Clicking this link will reload the original .ins file from the current working folder for the structure.

## Create Branch
Starts a new branch of the history from the current state of the structure and continues in it. A name for the branch is asked for.

## Create Snapshot
Stores the current state of the structure as a branch of its own, in the same way, but continues in the present branch.


# History Tree
Every time a structure is solved, a new history branch is created. Using the drop-down menu, the latest structure stored in the selected branch will automatically be loaded. It is possible to delete and rename branches. Click on the appropriate structure solution or refinement branch to return to an earlier structure solution or to an entirely different branch of the refinement process.

## Condensed
When this box is ticked, an abbreviated version of the history tree will be displayed. If it is left unticked, refinement details for each step will be displayed in the tree.

## Popout
Click this link to open a large pop-up window containing the history tree.

# History Lanes
Every refinement is a small square, coloured by its R1 value. The squares are sorted into lanes, one for each way of refining the structure: IAM or NoSpherA2 (with its program, method, basis set, charge and multiplicity), Kinematic or N-Beam for electron data, and with or without a solvent mask. Olex2 starts a lane by itself with the first refinement after a change; going back to a way used before continues its lane.

**Click a square** to go back to that refinement. For a NoSpherA2 refinement, the table (.tsc) it was made with comes back, too.

## Faded squares
These were left behind: you went back to an earlier refinement and continued from there. They can still be clicked.

## What else is in the model
Hold the mouse over a square to see its R values, the program, the time, and whether the model has an extinction parameter (EXTI or SWAT), anharmonic atoms, or refined dispersion values (DISP).

## Side loops: E, A, D
When you switch on EXTI (E), anharmonic refinement (A) or DISP (D), and take it off again because it made no difference, these refinements are folded into one small mark. Hold the mouse over it to see the R1 values; click to show or fold the refinements. A + stands for more than one of them.

## Colours
**fixed** uses the same R1 limits for every structure. With **+5%**, **+1%** or **+0.2%**, green is the best R1 of the solution and red is that much above it, so that small differences show for a good structure, too.

## Click: loads or shows
With **loads**, a click on a square goes back to that refinement. With **shows**, its details appear below the lanes and the model stays as it is: R values, peaks, parameters, and the energy of the wavefunction. **load it** then goes back to it.

## Best values
The best refinement of a lane has a bar below its square. The best lane, the best solution and the best value in each column of Compare are green. Click **best** next to a solution or a lane to go to that refinement (or to see its details, with **shows**). The solution with the best refinement is always in the list. A refinement against only a part of the data does not count as the best.

## Compare
The best refinement of each lane is listed, with more than one NoSpherA2 level or after a dynamical (N-Beam) refinement:
- **Z** is the Z score of the stereochemistry test and **R gap** the difference in R1 between the two hands, in percent. A negative Z means that the test took the other hand. In brackets: the test was made with another refinement of this lane.
- **EDT**, **N** and **P** are the thickness, the number of beams and the number of integration points.
- **kJ/mol** is the energy above the lowest one, for the same method, basis set and charge. A red ~ means that it was calculated for another geometry: calculate both for one model before you compare them.
- **gap eV** is the HOMO-LUMO gap from pTB, which gives no energy. A very small gap hints at a wrong spin state.
- **S2** shows whether the spin state is a clean one; red means that it is not.

## Solutions and data sets
Each structure solution has its own lanes. The square at the top is the solution itself, with the program and method it was solved with. It is coloured when the method refines its model and gives an R1 value (FLINT), otherwise grey. The first lane appears with the first refinement. Click the name of a solution to open or fold its lanes. When the structure was refined against different data, each data set has its own heading.

Solutions that were never refined are removed by themselves: when you refine, those from earlier Olex2 sessions go. The first one, the current one and those with a star stay.

## Name and star
Both are for the current refinement or solution, the one with the orange frame.
- **Name** is shown when you hold the mouse over the square, and for a solution in its heading. An empty field takes the name away.
- **Add star** marks the square, so that you find it again. Olex2 never folds it away, and never removes a solution with a star.

Nothing else changes: every refinement stays in the History, with or without a star.
