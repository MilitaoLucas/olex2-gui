[comment]: < Help for the SAME on Matching Copies row (etc/gui/h3-disorder-tools.htm) and the allmatch / match_all macro. Code: same_matching.py. Compiled into the help index by gui/help/help_index.py. >

# Same Matching
For structures with several copies of one molecule: Z' > 1, a molecule disordered over two PARTs, or both. All copies are restrained to the same geometry, and a restraint put on one copy goes on all of them. No residues (RESI) are needed.

## SAME on Matching Copies
1. Click one atom of any copy of the molecule.
2. Click **SAME on Matching Copies**.

Every copy of that molecule in the structure gets SAME, with the clicked copy as the reference. Copies are found by how their atoms are bonded, so the labels may differ, and PART 1 and PART 2 copies count as copies. It makes no difference whether a copy is shown, hidden or left out by *uniq*.

SAME already in the model for these copies is replaced, so clicking again never doubles it. If there is SAME for other atoms too, everything is kept and the console says so.

Restraints that lie inside one copy (FLAT, DFIX, DANG, SADI, CHIV, DELU, SIMU, RIGU, ISOR, EADP, EXYZ) are copied to every copy that does not have them yet. So: put a restraint on any one copy, then click the button again. This is what RESI is normally used for.

The console gives one line: how many copies, which atoms start each copy, and what was replaced or copied.

## allmatch
Type the restraint after **allmatch**, with the atoms selected or named. The restraint goes on those atoms and on the matching atoms of every other copy, shown or not. A restraint that is already there is not added again. **match_all** does the same.

**allmatch flat 0.01**, with the atoms of one amide group selected: FLAT on them and on the same atoms of every other copy.

**allmatch dfix 1.33 0.02 C3 N5**: DFIX 1.33 between C3 and N5, and between the matching atoms of every other copy.

## Hydrogen atoms
H atoms are left out of the matching: HADD before or after makes no difference. SAME ignores H atoms anyway. *allmatch* leaves selected H atoms out of the restraint. When the button copies a restraint that includes an H atom, it goes only to copies whose atom carries the same number of H atoms. The console counts the copies left out.

## If a copy is missing
A copy is only found if it is bonded exactly like the clicked one. A bond that is too long (and so not drawn), or an extra bond, makes it a different molecule. Check the copies named in the console line. If one is missing, look at its bonds.
