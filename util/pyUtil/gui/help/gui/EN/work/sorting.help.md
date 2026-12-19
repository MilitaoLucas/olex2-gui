# Sort Order
Sort atoms in the structure according to the categories shown in the drop-down menus. Atoms are sorted starting with the left-most category, then by further sub-categories proceeding to the right. For example, suppose the first category is **Part**, the second **Z**, the third **Label**, and the fourth **Suffix**. When the **Sort** button is clicked, the atoms will be sorted according to increasing PART number first, then according to decreasing atomic number *Z*, then according to increasing label number, and finally according to increasing suffix.

Note: Any hydrogen atoms attached to other atoms will be sorted along with the atoms to which they are attached, unless the **Treat H atoms independently** box is ticked.


# Moiety
If **None** is selected in the **Moiety** drop-down menu, all atoms in the structure will be sorted regardless of which fragment they are in, according to the categories chosen in **Sort Order**. If a category is chosen here, all fragments composing the structure will first be sorted based on the chosen category, after which atoms will be sorted within each moiety according to the **Sort Order** categories. For example, suppose a structure has two fragments, one large and one small, and **Size** is selected from the moiety drop-down menu. When the **Sort** button is clicked, the atoms in the large fragment will be listed first in sort order, followed by the atoms in the small fragment, also in sort order.


# Specific Order
*Draft by Claude, written from the code - not yet reviewed.*

Put particular atoms or moieties in an order of your choice. Type at least two atom names into a box, separated by spaces, then click **Sort**. The order given here is applied after the sorting set in the rows above. The atoms not named keep the order that this sorting gives them.

### Atoms
The atoms are put one after the other, in the order typed, at the place of whichever of them comes first in the list. Example: *C5 C3 C4*.

### Reorder
The named atoms only swap places among themselves; all other atoms stay where they are.

### Move to first
The named atoms are put at the place of the first atom typed, rather than of the one that comes first in the list.

### Moieties
Type the name of one atom from each moiety. These moieties come first, in the order typed; the others follow.
