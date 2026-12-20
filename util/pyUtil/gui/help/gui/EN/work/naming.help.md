# Naming
This tool tab is for naming atoms in a model structure. In some cases, however, it might be more convenient to use the command line to name atoms more efficiently.

## Using the Naming Tools
Clicking the **Name** button enters the naming mode. Once in this mode, the first atom clicked will be named with its element symbol according to the settings specified on this line, and any subsequently clicked atoms will be named in numerical sequence after the first. Press '<c>ESC</c>' to exit the mode, and '<c>CTRL+Z</c>' to undo the naming.

Note: When in this mode, the mouse pointer changes to indicate the type of label that would be attached to the next atom clicked.

### Start
The first atom clicked will be named with its element symbol and the number in this box (usually 1).

### Suffix
Appends an optional suffix (e.g., A, _, ') to the atom name.

### Type
If an element is specified in this box, any atom clicked will be converted to this element, and all other name settings on this line will be applied. If no element is specified here, any atom clicked will be named using its own element symbol.

### Autocomplete
With **ON** ticked, one click names more than one atom: Olex2 carries on from the clicked atom along the bonds and numbers the atoms it reaches. Hydrogen atoms and Q peaks are left out. Tick the boxes before you click **Name**.

- **Stop on type**: only goes on to atoms of the same element.
- **Stop on part**: only goes on to atoms in the same PART.
- **Stop on branch**: stops where there is more than one way to go on. Untick it to number the branches as well; Q peaks are then hidden.

## Using the Command Line
|`name sel type`| Will change all currently selected atoms into the element specified by *type*, e.g., '<c>name sel N</c>' will convert currently selected atoms to nitrogen. |

|`name sel integer`| Will renumber all currently selected atoms according to the order in which they were selected, starting from *integer*, e.g., selecting four carbon atoms and typing '<c>name sel 3</c>' will name them C3, C4, C5, and C6 in the order of selection. |

'<c>CTRL+Z</c>' undoes these changes.


# Automatic Hydrogen Naming
Olex2 automatically names all hydrogen atoms in a systematic way. This feature can be switched off by unticking the 'Automatic Hydrogen Naming' box if any hydrogens are to have special names.


# Match Naming
If the structure contains two or more equivalent fragments, it is only necessary to name one of them, as Olex2 is capable of applying the same naming scheme to the others. This is helpful when naming atoms in structures with *Z*' > 1 and also in structures containing a metal centre coordinated to more than one ligand of the same type. In the latter case it is necessary to set the maximum number of bonds for the metal to 0 before naming the equivalent fragments. This is done by right-clicking the metal, then setting **Bonds** to 0 in the menu that appears.

Name all the atoms in the first moiety. Enter a suffix in the **Suffix** box; this will be appended to atom names in a second identical moiety. Click **any one atom** of the *first* moiety, then the **corresponding atom** in the *other* moiety (or moieties). Click the **Equivalent Fragments (*Z*' > 1)** link to name all the atoms in the second moiety with the same naming scheme as the first, but with the suffix appended. If the **Invert for matching** box is ticked, the second moiety will be inverted before the naming scheme is applied. This process of copying the naming scheme of the first moiety can then be repeated with each of the other identical moieties in the structure. Reset the number of bonds to the metal centre, if necessary.

A few line commands useful for naming are described below. Some of these commands have no equivalent in the GUI.

## Add a Suffix
|`match sel -n=suffix`| Match naming can also be carried out from the command line. First select two corresponding atoms of two identical moieties. Typing this command will apply the naming scheme used for the first moiety to the second moiety; atom names in the second moiety will have the *suffix* character appended. For example, '<c>match sel -n=A</c>' will add the suffix 'A' to the names of the second moiety. |

## Replace a Suffix
|`match sel -n=\$suffix`| This is similar to *Add a Suffix*. However, instead of adding a suffix, this command replaces the first character of the original naming scheme with another character. This is useful, for example, if carbons in one ligand are named C101, C102, C103 ... and corresponding atoms in the other ligand are to be named C201, C202, C203 ...|

## Replace last character
|`match sel -n=-suffix`| As in *Replace a Suffix*, but the last character of the atom name is replaced instead. |

# IUPAC Labels
Labels that follow the IUPAC numbering of the molecule, worked out from how its atoms are bonded. **Preview** lists the new labels in the console; **Rename** renames the atoms (also *spy.gui.naming.iupac()* and *spy.gui.naming.iupac(apply)*). **Max. length** is the longest label it may give: 4 for SHELX files, up to 8 when you refine with olex2.refine only (with SHELXL it stays 4).

- The **parent** is the senior ring system (one with nitrogen, then any heteroatom, more rings, more ring atoms), or the longest carbon chain when there are no rings. It is numbered as IUPAC numbers it: fused systems such as naphthalene, quinoline, indole, purine or carbazole with their fixed numbering (the shared atoms are C4A, C8A ...), single rings from the most senior heteroatom, always with the lowest numbers for the substituted atoms. Hydro derivatives keep the numbering of their parent.
- **Substituents** are numbered from the parent atom they are on: a methoxy group on C4 is O41 and C42, a phenyl ring on C3 is C31 to C36.
- **Hydrogen atoms** are then named by Olex2 after their atoms (H41, or H41A, H41B, H41C), as with **Automatic Hydrogen Naming** below. With that box off, they keep their labels.
- With **several molecules** in the asymmetric unit, the copies get B, C ... (C41B). Other molecules, such as solvent, are left as they are. With an atom selected, only its molecule is renamed.

Labels that would be longer than **Max. length** keep their old label, and the console lists them. A ring system without a known IUPAC numbering is numbered in a systematic order, and the console says so.
