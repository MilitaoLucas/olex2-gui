# Select Atoms
*Draft by Claude, written from the code - not yet reviewed.*
The Select tool picks atoms and bonds by element, by property or by a condition you type. Press '<c>ESC</c>' at any time to unselect everything. Every pick prints the command it ran in the console, so you can repeat or change it there.

## Elements
The element buttons switch the atoms of one element on and off in the selection; click a second element to add it. **All** selects everything, **Non-H** all atoms but H and Q-peaks, **Metals** and **Halogens** those groups of elements.

## Command line
| `sel C1` | atom C1 |
| `sel -u` | unselect everything |

**sel &#36;C** selects all C atoms, **sel &#36;C &#36;N** all C and N atoms, **sel &#36;M** the metals and **sel &#36;X** the halogens.

# Selections
*Draft by Claude, written from the code - not yet reviewed.*
What to do with the current selection.

| **Invert** | select what is not selected, unselect what is (`sel -i`) |
| **Deselect** | unselect everything (`sel -u`, or '<c>ESC</c>') |
| **Previous** | bring back the previous selection (`selback`) |
| **Same element** | with one atom selected: all atoms of its element |
| **Fragment** | the whole fragment(s) of the selected atoms (`sel frag sel`) |
| **Delete** | delete the selected atoms (`kill sel`); '<c>CTRL+Z</c>' undoes it |

## Add
Without **Add**, each pick in this tool replaces the selection. With **Add** ticked, the picks are added to what is selected. The bond picks *of selected atoms* and *between selected* always add.

# Select Hydrogen
*Draft by Claude, written from the code - not yet reviewed.*
H atoms by how they are refined. Only visible atoms are searched: switch the H atoms on first.

| **Riding** | H atoms placed with an AFIX instruction |
| **Free** | freely refined H atoms (AFIX 0) |
| **Methyl** | H atoms of methyl groups (AFIX 137 and 33) |
| **Unbonded** | H atoms bonded to nothing, usually misplaced |

# Select Find
*Draft by Claude, written from the code - not yet reviewed.*
Atoms that often need a look.

| **Lone atoms** | atoms bonded to nothing (H and Q-peaks left out), e.g. a water O without its H |
| **Q-peaks** | all visible Q-peaks |
| **Isotropic** | isotropic atoms other than H |
| **Disordered** | all atoms in a PART other than 0 |
| **Minor part** | disordered atoms with an occupancy below 0.5 |
| **Asymmetric unit** | in a grown or packed picture: the atoms at their own position, not the symmetry copies |

# Select Bonds
*Draft by Claude, written from the code - not yet reviewed.*
| **to H** | all bonds to H atoms |
| **to metals** | all bonds to metal atoms |
| **of selected atoms** | adds every bond of the selected atoms |
| **between selected** | adds the bonds that join two selected atoms |

# Select Criteria
*Draft by Claude, written from the code - not yet reviewed.*
Select by a value: choose a property, a comparison and type a number, then click **Select** or press '<c>Enter</c>'.

| **Ueq** | U<sub>iso</sub>, or U<sub>eq</sub> of anisotropic atoms |
| **Occupancy** | chemical occupancy, 0 to 1 |
| **Q-peak height** | in e Å<sup>-3</sup> (Q-peaks only) |
| **Number of bonds** | bonds drawn to the atom, H included |
| **PART**, **AFIX** | the PART number, the AFIX code |
| **Atomic number** | e.g. > 17 for atoms heavier than Ar |
| **Bond length** | selects bonds, in Å |

The comparison **==** is exact: for U<sub>eq</sub> or lengths use **>=** and **<=** instead.

# Select Condition
*Draft by Claude, written from the code - not yet reviewed.*
Type any condition and click **Atoms** or **Bonds**. Olex2 tests it on every visible atom or bond.

## Writing a condition
- Comparisons: == != &lt; &lt;= &gt; &gt;=, joined with &amp;&amp; (and) or &#124;&#124; (or). They are read from left to right: use brackets, e.g. **(atom.type=='S'&#124;&#124;atom.type=='Co')&amp;&amp;atom.bc&gt;3**. The Condition field takes brackets as they are; on the command line, put the whole condition in double quotes.
- Text in single quotes; case does not matter: atom.label=='c1' finds C1.
- A single = is read as ==. There is no ! (not): use != instead.
- An atom condition may not contain the word *bond*, a bond condition not the word *atom*.

## Atom properties
atom.label, atom.type (also '&#36;M' for metals, '&#36;X' for halogens), atom.part, atom.afix, atom.uiso, atom.occu, atom.peak, atom.bc (number of bonds), atom.rc / atom.rn (RESI class and number), atom.symm, atom.selected, atom.bai.z (atomic number), atom.bai.mw (mass).

## Bond properties
bond.length, and bond.a. or bond.b. followed by an atom property for the two atoms (bond.a.type, bond.b.part and so on): bond.a is the heavier, bond.b the lighter atom. bond.b.bai.z==1 gives the bonds to H.

## Examples
| `sel atoms where atom.type=='C'&&atom.bc>=4` | C atoms with four or more bonds |
| `sel atoms where atom.peak>0&&atom.peak<0.5` | small Q-peaks |
| `sel atoms where atom.part!=0&&atom.occu<0.5` | the minor part of a disorder |
| `sel atoms where atom.uiso>0.08&&atom.type!='Q'` | atoms with a large U<sub>eq</sub> |
| `sel bonds where bond.length>2` | bonds longer than 2 Å |

# Select Rings
*Draft by Claude, written from the code - not yet reviewed.*
Select all rings of the given kind, e.g. C6, C5N, C5, C5O. Other rings can be typed into the box, e.g. C3N2 finds all five-membered rings of three C and two N atoms (imidazoles and pyrazoles). **Phenyl** and **Pyridine** are short cuts.
