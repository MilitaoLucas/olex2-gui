[comment]: < Help for the moiety formula tool (Toolbox Work > Finishing). Compiled into the help index by gui/help/help_index.py. The [web] blocks are shown on the OlexSys website only, the [olex2] blocks in the help box only; see gui/help/README.md. >

# Moiety Formula
[location]: < Work / Toolbox Work / Finishing >

The **moiety formula** (_chemical_formula_moiety) lists the chemically distinct units of the structure -- molecules and ions -- each with its charge, as the IUCr asks for it in the CIF, e.g. *C12 H10 N2 O4, 2(Cl -)*.

This tool works it out from the model: it splits the structure into fragments, infers a charge for each one and checks that the charges balance.

[web]: <>

Writing the moiety formula by hand means counting fragments, assigning charges and making sure that they add up to zero. The tool does this for you. You find it under **Work › Toolbox Work › Finishing**. It reads the model, but never changes it: there is no need to edit or restore the connectivity (`CONN`).

[/web]: <>

Metals are separated from their ligands to do this, with one exception: a metal with only single-atom ligands whose formula is a known ion stays whole, for example chromate *(Cr O4 2-)*, permanganate, tetrathiomolybdate or tetrachlorocobaltate. Such a unit may be bonded to another metal as well; it still counts as the ion.

[web]: <>

So a complex cation such as *\[Cu(NH3)4\]2+* appears in the table as one *Cu* and four *H3 N*, each with a charge of its own.

Atoms on partly occupied sites are handled too: two water sites at half occupancy become *0.5(H2 O)*. The occupancy changes how many units there are, never the formula of the unit itself.

[/web]: <>

## The table
The drop-down at the top selects the formula (see *Suggested moiety formulae*). The table then lists every fragment:

- **n** -- how many times the fragment occurs
- **Formula** -- the fragment's formula (a partial occupancy is shown in brackets)
- **Total** -- n x charge
- **Charge** -- the charge of one fragment, editable (see below)
- **Confidence** -- where the charge came from

Below the fragments, the **balance equation** adds up the charges, first per fragment and then the charges alone, with positive charges in red and negative ones in blue; for a sensible formula the total is 0.

## Confidence
- **lookup** -- a known ion or molecule (built-in table)
- **user lookup** -- a charge you entered for this formula earlier (see *Your own charges*)
- **user** -- a charge you entered for this structure
- **balance** -- the only unknown charge, worked out so that everything adds up to 0
- **element** / **ambiguous!** -- a lone element (often a metal) with its most common oxidation state, or an ion such as Mn O4 with its most common charge; *ambiguous* means other values are common too -- check it
- **assumed neutral** -- no metal or ion in the structure, so the fragment is taken as neutral
- **SUSPECT** -- balance gives a charge that is chemically unlikely for this fragment; usually a metal's oxidation state is wrong
- **???** -- no charge could be worked out: enter it yourself

[web]: <>

> [!WARNING]
> **The chemistry is up to you.** The tool knows formulae, not chemistry. It cannot tell Fe(II) from Fe(III), or a neutral ligand from its deprotonated form, unless the balance decides it. Look at every row that is not *lookup* or *user*, in particular at **ambiguous!**, **SUSPECT** and **???**.

[/web]: <>

## Editing charges
Every charge is an input box. Type a charge -- **2+**, **+2**, **2-**, **-1** or **0** -- and press **Enter** or leave the box: the fragment's confidence becomes *user* and the balance, the suggested formulae and **Apply to CIF** are updated. If one unknown charge is left, it is worked out from the balance.

Type **?** (or clear the box) to go back to the inferred charge. **Clear user-supplied charges** (below the balance equation) undoes all charges entered for this structure.

## Your own charges

[olex2]: <>

Charges you enter for multi-atom fragments are remembered in the file *user_charges.csv* (in DataDir()/gui/moiety) and used again for the same formula in later structures, shown as **user lookup**. Single elements are never remembered -- a metal's oxidation state belongs to one structure, not to the element. Typing **?** for a *user lookup* charge removes it from the file.

[/olex2]: <>

[web]: <>

Charges you enter for fragments with more than one atom are remembered and used again for the same formula in later structures, where they are shown as **user lookup**. Over time, the tool learns the ligands and counter-ions you work with. Single elements are never remembered: a metal's oxidation state belongs to one structure, not to the element. Typing **?** for a *user lookup* charge forgets it again.

> [!NOTE]
> The charges are kept in the file *user_charges.csv* in the *gui/moiety* folder of the Olex2 data directory. It is a plain text file, so you can copy it to another computer or share it with colleagues.

[/web]: <>

## Suggested moiety formulae
The drop-down offers:

- **Best guess** -- the charges in the table, with mixed valence if that is what balances
- **All nx M as +q** -- every ambiguous metal in one oxidation state
- **Grown structure as displayed** -- the formula of what is on the screen, when the structure is grown and this gives a different formula. It uses the charges determined for the fragments, including any you typed in; a fragment that is only partly displayed shows **?**. The total charge of the displayed structure follows the formula. Whichever entry is selected, this formula and charge are shown below the formula in the tab. They are also printed in the console below the proposed formula, again after each refinement. A structure grown after the tab was drawn appears the next time the tab is redrawn, for example on closing and opening Finishing
- **No charges** -- the formula as it stands, without charges

## Charge and multiplicity of what is displayed
Below the formula, **Displayed** gives the charge, the number of electrons and the spin multiplicity of the atoms on the screen, grown or not. These are the atoms a NoSpherA2 calculation uses, and it needs exactly these two numbers. **To NoSpherA2** puts them into its settings.

The multiplicity is worked out from the metals: their oxidation states (the charges in the table) give the d or f electrons, and simple rules give the unpaired ones -- 4d and 5d metals low spin, 3d metals high spin unless bonded to carbon (cyanide, carbonyl) or Co(III), d8 square planar (from the angles) without unpaired electrons, f elements by Hund's rule. With several metals, the spins can pair up: the guess is all spins parallel (high spin), the state a normal calculation describes; **possible** lists the others, down to the lowest one, which many bridged complexes really have. An odd number of electrons always needs an even multiplicity (2, 4, ...).

[web]: <>

> [!WARNING]
> This is a guess from formal oxidation states. Spin crossover, intermediate spin, radical ligands and magnetic coupling are chemistry that the tool cannot see. Check the multiplicity whenever the metals are not closed shell.

[/web]: <>

**Apply to CIF** writes the selected formula to _chemical_formula_moiety. Contents of masked solvent regions (from the solvent mask or SQUEEZE) are included in the formula when they could be identified.

[web]: <>

See [Solvent Masking](/olex2/docs/tasks/solvent-masking/) for how such regions are treated.

## The console report
When the tab is drawn, the same analysis is printed in the console: the fragments with their charges and confidences, the balance and, if the charges do not balance, suggestions on what may be wrong -- a metal's oxidation state, a missing counter-ion or masked solvent. It is a quick way to keep a record of how a formula was arrived at.

[/web]: <>
