# NoSpherA2
The acronym NoSpherA2 stands for Non-Spherical Atoms in Olex2. When this box is ticked, **non-spherical atomic form factors** (stored in a **.tsc** file) will be used during refinement. It is more sophisticated than the spherical independent atom model used in ordinary refinement, leading to significantly more accurate crystal structures, especially hydrogen atom positions. See **Literature** section below for more information and computational details.

## Literature
* Jayatilaka & Dittrich, Acta Cryst. 2008, A64, 383 &nbsp; URL[http://scripts.iucr.org/cgi-bin/paper?s0108767308005709,PAPER]
* Capelli et al., IUCr J. 2014, 1, 361 &nbsp; URL[http://journals.iucr.org/m/issues/2014/05/00/fc5002/index.html,PAPER]
* Kleemiss et al., Chem. Sci., 2021, 12, 1675 &nbsp; URL[https://pubs.rsc.org/en/content/articlehtml/2021/sc/d0sc05526c,PAPER]
* Landeros-Rivera & Kleemiss, J. Appl. Cryst. 2026, 59, 1467 (crystal embedding, see **Embed** in **NoSpherA2 Environment**) &nbsp; URL[https://doi.org/10.1107/S160057672600717X,PAPER]

## Hirshfeld Atom Refinement
The term **Hirshfeld Atom Refinement** (HAR), which is the principle underlying NoSpherA2, refers to X-ray crystal structure refinement using atomic electron density fragments derived from so-called Hirshfeld partitioning of the quantum mechanically calculated electron density of the whole structure. There are three steps to this procedure:

1. The molecular wavefunction is obtained for the input model by a quantum mechanical calculation, with one of the programs listed under **Update Table** below.
2. The non-spherical atomic form factors are extracted from the molecular wavefunction by Hirshfeld partitioning of the atoms in the molecule (by default NoSpherA2 uses the **EMBIS** variant, see **NoSpherA2 Partitioning**).
3. olex2.refine uses these non-spherical form factors for the next refinement cycles. All normal commands for refinement can be used as usual, including restraints and constraints.

After the refinement cycles have completed, a new structure model will be obtained. This **will** require re-calculation of the molecular wavefunction before proceeding to further refinement because the geometry of the structure will have changed, affecting the electron density distribution. The three steps above need to be repeated until there is no more change and the model has completely settled. This process can be automated with the **Iterative** switch. This procedure is called *rigid body fitting*.
<br><br>
If multiple CPUs are to be used, the proper MPI must be installed. For Windows users, MS-MPI version 10 or higher is needed, while for Linux users, openMPI version 4 or higher is required. MacOS users will need to refer to Homebrew and install the appropriate versions of openMPI. The mpiexec(.exe) must be found in the PATH, either through Settings or Environment Variables.

## Recommended settings
Some recommended strategies for efficient refinement using ORCA are:

1. PBE/SVP and Normal Grids
2. PBE/TZVPP and Normal Grids
3. PBE/TZVPP and High Grids

To ensure that the fit is optimal, it may be advantageous to try finishing up with meta or hybrid functionals. For atoms lighter than Kr it is best to use the **def2-** family of basis sets. If heavy elements are present, significant relativistic effects come into play, and it is recommended to use the **x2c-** family of basis sets and turn **Relativistics** on.

## Update Table
After ticking the 'NoSpherA2' box, the option **Update Table** will appear. The wavefunction is then calculated with one of these programs:

- **OCC** - compiled into NoSpherA2, so nothing needs to be installed; the default.
- **ORCA** - the *recommended* package, thoroughly benchmarked (versions 4.1.0 and up, obtainable from URL[https://orcaforum.kofo.mpg.de/index.php,WEB]).
- **Tonto** - shipped with Olex2.
- **pySCF** and **Psi4** - need to be installed separately; pySCF requires WSL-Ubuntu on Windows.
- **xTB**, **pTB**, **ELMOdb**, **XHARPy** and **discambMATTS** - further sources, listed when installed.
- **Thakkar IAM** - spherical atomic densities, see **NoSpherA2 Thakkar**.
- **fragHAR** and, for disordered structures, **Hybrid** - see **NoSpherA2 Fragments** and **NoSpherA2 Hybrid**.
- **Gaussian** (various versions) - implemented but not maintained, and not tested thoroughly.
- an imported **.wfn** file - care must be taken to ensure that the geometry of the calculated structure **exactly** matches the geometry of the structure at the current stage of refinement in Olex2.

The programs appear automatically in Olex2 if they have been properly installed (check Settings and PATH). Once a program has been chosen, the Extras have to be adjusted accordingly, in order not to use minimal settings.
<br><br>
If **Update Table** is deactivated, a drop-down menu appears showing all .tsc files available in the current folder for refinement, without updating the files.


# NoSpherA2 Quick Buttons
Depending on whether the molecule contains only light atoms (e.g., organics), or contains any intermediate or heavy elements, different settings are required. Further, there are different levels of options within these settings, all of which can be adjusted in this options panel.

## Test
This allows for a quick test run of NoSpherA2 on a structure, to obtain a rapid assessment of what happens and eliminate basic errors before setting up more time-consuming runs.

## Work
This button is used when working on a structure with NoSpherA2; with these settings, it is possible to evaluate, for example, whether constraints or restraints are necessary.

## Final
When all settings are finalized, a final NoSpherA2 job is run by clicking this button. The final job can take a long time, since it is generally run with a large basis set and continues until everything is completely settled.

# NoSpherA2 Options
All the settings for calculating the .tsc file are found under this tool tab. They depend on the program chosen as **Source of .tsc**, and are grouped by what they belong to; each row has its own help button, and every label shows a short explanation when the mouse is over it (a click on it opens this help):

- **Wavefunction** - the level of theory: basis set, **Adv. Basis**, method, **Rel.** (relativistic).
- **Molecule** and **Model** - charge and multiplicity of the calculated molecule; the refinement model (H atoms, AFIX).
- **SCF Convergence** - how the wavefunction calculation converges (ORCA).
- **Crystal Environment** - solvation model or crystal embedding, which mimic the surroundings of the molecule.
- **HAR** and **Partitioning** - the refinement cycle (one-off or iterative, pTB first) and how the density is divided into atoms.
- **Disorder** - only for structures with PART instructions.
- **Integration** and **Resources** - the last row: the integration grid of NoSpherA2; CPUs and memory of the job.

## Experimental features
Some parts of the NoSpherA2 interface are hidden by default and switched on per user. Each has its own flag in the **user.NoSpherA2** scope, set from the console with **spy.SetParam('user.NoSpherA2.&lt;flag&gt;', True)** followed by **html.Update()**, or in your user phil file:

- **show\_partitioning** - adds the experimental **TFVC** scheme to the **Partitioning** row, and TFVC plus the charge-only **Nuclear**, **Mulliken** and **Sanderson** to the RI-Fit **Restrain** list.
- **show\_broken\_sym** - shows the **BrokenSym** switch in the **Molecule** box (ORCA).
- **show\_CE** - shows the **Energies** row (SALTED interaction energies) in NoSpherA2 Properties.
- **show\_XCW** - shows the **NoSpherA2 XCW** block for X-ray constrained wavefunction fitting (see below).

The SALTED source predicts the density with a machine-learned model, without a wavefunction calculation. The model GARLIC\_v1 (H to Cm) is downloaded once, after a question that states its size.

# NoSpherA2 Wavefunction
The level of theory of the wavefunction calculation and the integration grid used to partition its density. Which controls appear depends on the program.

## Basis
This specifies a basis set to be used for calculating the theoretical electron density and wavefunction. The basis sets in this drop-down menu are arranged in approximate order of size from small (top) to large (bottom). Smaller basis sets will yield rapid but approximate results, whereas calculations with the larger bases will be slower but more accurate. The default basis set is **def2-SVP**. The small basis **STO-3G** is recommended only for test purposes.

- **def2-** and **cc-** - defined only for atoms up to Kr. For atoms beyond Kr, ECPs (Effective Core Potentials) would be needed to use these basis sets, which are by the nature of the HAR method not compatible.
- **x2c-** - defined up to Rn without any ECPs, but due to their size, calculations with them are slow.

It is **highly** recommended to run trial calculations using the smaller split-valence basis sets mentioned above before proceeding to finalize the structure with a larger basis.

## Method
The default quantum mechanical method for the calculation of the theoretical wavefunction/electron density is the density functional **B3LYP**; **Hartree-Fock** and, depending on the program, further functionals can be selected instead. B3LYP may be superior to Hartree-Fock in some cases (especially for the treatment of hydrogen atoms), but tends to be unstable in Tonto in some cases. Both can be used in ORCA without such problems.

## Relativistic
The **Rel.** box. Use the DKH2 relativistic Hamiltonian (important when heavy elements are present in the structure). This option should only be used with **x2c-** family of basis sets, but for them it is highly recommended.

## Adv. Basis (ORCA, fragHAR)
Ticking this shows the **Elements** field, where a basis set can be given per element instead of one basis for the whole molecule.

## Integration: Grid
Select the level of accuracy to be used for the integration of electron density (the integration grid of NoSpherA2). This affects the time needed for calculating .tsc files.

- **Low** - can be used if the number of electrons after integration is still correct, and will usually suffice for organic molecules.
- **Normal** - should generally be sufficient.
- **High** - a denser grid than Normal, at a higher cost.
- **Max** - mainly for benchmarking and testing purposes; if you have high symmetry or very heavy elements and high resolution data it might improve results.

Always check that the number of electrons is correct in the log files!

## Program specific
- **Temp./K** (xTB) - the electronic temperature passed to xTB.
- **Purify** (pTB) - runs pTB with its **-purify** option.
- **DF Basis** (OCC) - the auxiliary basis for the density fitting.
- **SALTED Model** (SALTED) - the model used to predict the density: a model by its name, which Olex2 offers to download when it is not installed yet, or a model directory; the buttons add a model directory to the list or remove the selected one.
- **Periodic Wavefunction** (XHARPy) - **Spacing** of the real-space grid in &Aring;, the three **k-points** along a, b and c, and whether the k-point grid is **Center Gamma** (centred on the &Gamma; point).

# NoSpherA2 Molecule and Resources
The **Molecule** box describes the molecule (or ion) whose wavefunction is calculated; the **Resources** box what the calculation may use of the computer.

## Charge
The charge on the molecule or ion used in the wavefunction calculation. This **must** be properly assigned.

## Mult.
The multiplicity (2*S*+1) of the wavefunction, where *S* is the total spin angular momentum quantum number of the configuration; it is important to assign it correctly, and it is at least 1. A closed-shell species (no unpaired electrons, like most organic molecules in their ground states) has *S* = 0 and a multiplicity of 1, one unpaired electron (*S* = 1/2) gives 2, two unpaired electrons (*S* = 1/2 + 1/2 = 1) give 3, and so forth.

Beside **Mult.** Olex2 says what the multiplicity means for a structure with one transition metal, e.g. *Ni(II) d8 HS*, with the five d orbitals filled as small arrows. The oxidation state is not taken from the model: it is the first usual one of the metal that the multiplicity fits (hover for the assumption). A red *Mult. ?* means it fits none of them, so check **Charge** and **Mult.**. With no metal or several, it gives the number of unpaired electrons.

## Broken Symmetry (ORCA, experimental)
Calculates a broken-symmetry wavefunction (the **BrokenSym** box). **Atoms** lists the atoms whose spins are flipped and **Spin** the spin of the high-spin state. Shown only with **show\_broken\_sym** (see **NoSpherA2 Options**).

## CPUs
This specifies the number of CPUs to use during the wavefunction calculation. It is usually a good idea *not* to use *all* of them -- unless the computer is not used for anything else while it runs NoSpherA2! One CPU is needed for copying files and other such overhead tasks, so make sure one is available for these purposes. Olex2 will be locked during the calculation to prevent file inconsistencies.
<br><br>
Note: It is not recommended to run NoSpherA2 jobs in a Dropbox folder, they tend to misbehave.

## Mem/GB
The maximum memory (in GB) that NoSpherA2 is allowed to use is entered here. This **must not** exceed the capabilities of the computer. If ORCA is used, the memory needs per core are calculated automatically; this input is the **total** memory used in the NoSpherA2 computations.

## WSL (pySCF, XHARPy)
The WSL distribution (Windows Subsystem for Linux) in which pySCF or XHARPy is run on Windows.

# NoSpherA2 SCF
How the self-consistent field (SCF) calculation of the wavefunction converges in ORCA.

## Thresh.
This option sets the convergence criterion for the SCF wavefunction calculation in ORCA.

- **NormalSCF** - for default calculations.
- **Tight** or **Very Tight** - for very precise high-level calculations.
- **Extreme** - basically the numerical limit of the computer; its use is strongly discouraged, as this convergence criterion is practically unreachable except for tiny systems (fewer than 3 atoms).

## Strategy
Selects the mechanism by which the SCF calculation converges to the energy minimum. Refers to the step size used in applying calculated gradients to the wavefunction.

## Damping (ORCA 5 and newer)
Lets ORCA change the damping factor dynamically between calculation steps. This can help in tricky cases when the wavefunction does not want to converge normally, or might allow going one level up (e.g. Easy instead of NormalConv), since the damping factor will "breathe".

# NoSpherA2 Environment
A molecule in a crystal is surrounded by its neighbours, which polarise its electron density. The **Crystal Environment** box chooses how this is mimicked: by a solvent model, by embedding the molecule in point charges of its crystal (ORCA), or by a cluster of charges (Tonto).

## Solvent
A continuum solvation model (CPCM) around the molecule. **Vacuum** switches it off. With **Custom** (ORCA), give the dielectric constant (**Epsilon**), the refractive index (**Refr. n**) and the probe radius in &Aring; (**Probe r**) of the medium.

## Embed (ORCA 5 and newer)
**Off by default.** The QM molecule is calculated inside its crystal. This approximates bulk effects, e.g. the polarisation in strong hydrogen bonds that otherwise makes X&ndash;H bonds come out too short, at a fraction of the cost of a periodic calculation. It replaces **Solvent**. Disordered structures (PART instructions) are always calculated without embedding.

- **Radius** (default 12 &Aring;) - the symmetry-equivalent molecules within it are represented by ESP-derived point charges, which are updated self-consistently.
- **Conv.** - the charges are updated until they change by less than this.
- **HF lay.** - adds the nearest shells of neighbours as a HF/3-21G layer (multi-layer embedding).
- **Mol** / **Ion** - **Mol** is for molecular crystals; use **Ion** for ionic and network structures, where **ECP lay.** puts effective core potentials on the boundary.

When using it, please cite:

* Landeros-Rivera, B. & Kleemiss, F. (2026). Application of electrostatic and multi-layer embedding in Hirshfeld atom refinements: a cost-effective approach for approximating bulk effects in crystalline environments. *J. Appl. Cryst.* **59**, 1467&ndash;1477. &nbsp; URL[https://doi.org/10.1107/S160057672600717X,PAPER]

## Cluster *r* (Tonto)
If Tonto is used for wavefunction calculations a cluster of **explicit charges** calculated in a self-consistent procedure is used to mimic the crystal field for the wavefunction calculation. This option defines the radius *r* beyond which no charges are included.

## Complete Cluster (Tonto)
For refinement of molecular structures, this switch will try to complete molecular fragments for the charges calculation (see **Cluster r** above) based on reasonable interatomic distances. If the structure being refined is a network compound whose molecular boundary cannot be simply defined, i.e., there is no way to grow the structure without having dangling bonds, this procedure will fail when the computer runs out of memory. Therefore, this option is highly recommended for molecular crystals but must be turned off for network compounds.

## SCF Convergence: DIIS (Tonto)
This option defines the convergence criterion for the wavefunction calculations. A lower value will cause the calculations to finish faster but will also drastically increase the likelihood of generating unreasonable wavefunctions, especially with complicated structures.

## SCF Convergence: Damping (pySCF)
The damping factor of the pySCF SCF iterations; a larger value damps more strongly, which can help a calculation that does not converge.

# NoSpherA2 Refinement
The **HAR** box sets up the refinement cycle, the **Model** box what is refined.

## Iterative
Check this box to continue full cycles of alternating wavefunction and least squares refinement calculations until final convergence is achieved. Convergence criteria are as defined in the options. This is a time-consuming option! If using ORCA, however, the last calculated wavefunction is used as the initial guess for the next calculation, which saves a lot of time in the consecutive steps.

## Cycles
With **Iterative**, this defines a criterion for the NoSpherA2 process to halt if convergence is not achieved. In such cases, it may be necessary to use restraints or constraints, better parameters, resolution cutoffs or other improvements to the model to achieve convergence.

## Update .tsc
Without **Iterative**, clicking this button will only generate a new **.tsc** and **.wfn** file, without running a least squares refinement. This is useful after a converged model has been found, to get the most up-to-date wavefunction for property plotting or to test things before submitting a more time-consuming calculation.

## pTB pre-refine
Runs (the **pTB pre** box) the first refinement cycles (**Cycles**) with the fast pTB method before the selected program takes over, so that the expensive calculation starts from a model that has already moved most of the way. Ticked means pTB runs on the next refinement; once done, a green tick follows **pTB pre** and the box is unticked; only a new tick repeats it.

## H Aniso
Refine hydrogen atoms anisotropically. Make sure they are not restricted by AFIX commands to obtain reasonable results.

## No Afix
Remove any AFIX constraints from the current model. Use with caution, but highly useful for starting from the independent atom model.

# NoSpherA2 Disorder

## Groups (for disordered structures with PART instructions)
If the structure model contains disorder, it is necessary to specify which disordered atoms form a *group* in the wavefunction calculations. A group in this sense refers to PARTs that resemble the same functional space.
<br><br>
Note: Groups are specified using the following syntax: 1-4,9,10;5-7;8 would mean Group1=[1,2,3,4,9,10], Group2=[5,6,7], and Group3=[8].

### Example
Consider disorder resulting from a sodium ion and two other singly charged ions in a certain position in the structure - these form a group. Let's say PARTs 1, 2 and 3 describe the three possibilities of this disorder. These different PARTs do not interact with one another in this molecular structure. Now suppose that at a second position in this structure there is a carboxylate in a disordered state consisting in turn of two PARTs, of which one (PART 4) interacts with these disordered ions, but the second (PART 5) does not.
<br><br>
For this example a reasonable grouping would be: 1-3;4,5. This means PARTs 1-3 do not interact with one another, but each of them interacts individually with both 4 and 5, leading to the calculations:

- PART 1 & 4
- PART 1 & 5
- PART 2 & 4
- PART 2 & 5
- PART 3 & 4
- PART 3 & 5

In this example, interactions between PARTs 1 and 2 would be unphysical, each PART represents an ion occupying a position *by itself*. Thus, the correct definition of disorder groups is crucial for occurrences of disorder at one or more positions.
<br><br>
<font color='red'>**IMPORTANT: Superposition of two atoms with partial occupancy freely refined without assignment to PARTs will lead to SEVERE problems during the wavefunction calculation, as this will involve two overlapping atoms. In such cases, the SCF wavefunction calculation will most probably fail, but in any case, it will NEVER give reasonable results!**</font>

# NoSpherA2 Partitioning

## Scheme
**Scheme** chooses how the molecular density is divided into atoms: **EMBIS** is the default; **Hirshfeld** (classic HAR), **MBIS**, **RI-Fit** and **Becke** are the alternatives (TFVC only with **show\_partitioning**, see **NoSpherA2 Options**).

## RI-Fit
With **RI-Fit** (wavefunctions from OCC or ORCA 5 and newer) the density is fitted in an auxiliary basis (**Aux.**).

- **Restrain** - restrains the fitted atomic densities to another partitioning, up to multipole order **Max l** (TFVC and the charge-only Nuclear, Mulliken and Sanderson with **show\_partitioning**).
- **Max l** (default 2) - the highest multipole of each fitted atomic density held to the restraint: 0 restrains only the charges, 1 adds the dipoles, 2 the quadrupoles. Nuclear, Mulliken and Sanderson always restrain the charges only.
- **.tshb** - when ticked, olex2.refine receives the fitted densities themselves (.tshb) instead of a table of form factors (.tscb).

Tested with EMBIS: at 2 the atomic densities come out about twice as close to the EMBIS atoms as without a restraint, for a 10-30 % poorer fit of the total density (twice the misfit with **Aux.** auto at SVP); higher orders cost far more (at most 3 with def2-universal-jkfit, 2 with **Aux.** auto at SVP).

# NoSpherA2 Fragments
Options of fragment HAR (fragHAR), which calculates the wavefunction of the structure in capped fragments.

- **Rad. tol.** - the tolerance in &Aring; added to the sum of covalent radii when bonded neighbours are searched for the caps.
- **Test Frags.** - tests the fragments that are built.
- **H-bond** - includes hydrogen-bonded neighbours in the caps; **Min. H-bond** keeps only the minimal set of them.

# NoSpherA2 Hybrid
With **Hybrid**, each PART of a disordered structure gets its own wavefunction calculation; the box of each part chooses its **Program** and the level of theory, charge and multiplicity of that part, as described in **NoSpherA2 Wavefunction** and **NoSpherA2 Molecule and Resources**.

# NoSpherA2 Thakkar
The Thakkar independent atom model uses spherical atomic densities.

- **Cations** and **Anions** - list the elements to be treated as ions (passed to NoSpherA2 as -Cations and -Anions).
- **Update Model** - writes a new .tsc file with these settings.

# NoSpherA2 Extras
Additional settings of the selected program.

- **Tailor made residues** (**ELMOdb**) - defines residues that are not in the ELMO database.

## Settings of a table
When a .tsc/.tscb file is the source, this shows the settings it was calculated with, as recorded in the file when Olex2 made it: program, level of theory, charge and multiplicity, SCF convergence, crystal environment and partitioning. Tables made outside Olex2 carry no such record.

- **Computed For** - the cell, space group, wavelength and reflection file of the calculation, with a warning when these differ from the current model.
- **Setup Repeat Run** - selects that program again with these settings, so you can check them in the Options and calculate a new table. If the recorded program version is not installed, another version of the same program is used.

# NoSpherA2 Properties
The utilities in this tool tab are for plotting and visualizing the results of NoSpherA2. A calculated wavefunction must be present in the main work folder for the structure (all calculated .wfn files are stored within the olex2 folder).

1. Select the desired resolution of the grid to be calculated and the properties to be evaluated.
2. Click **Calculate** to start the background generation of grids.
3. When done, the calculated maps become available from the **Plot** drop-down menu: choose *wire* from the **View** drop-down menu and select the desired map from the **Plot** menu.
4. It may be necessary to drag the **Level** slider to view the map.

# NoSpherA2 Properties Details
The calculation of maps can be time-consuming and Olex2 might become unresponsive, so please be patient.
<br><br>
So far the calculation can only happen in the unit cell and on the wavefunction in the folder. If an updated wavefunction is needed (e.g., due to moved atoms or a different spin state) click the **Update .tsc & .wfn** button.
<br><br>
n^<font color='red'>**The available plots depend on the calculated wavefunction, so it is critical that the wavefunction is reasonably accurate. If multiple CPUs are in use, the progress bar *might* behave in non-linear ways as all CPUs report progress while the computations are executed in parallel. Some parts of the calculation might be completed faster than others.**</font>^n

## Lap
Takes the Laplacian of the electron density. This map shows regions of electron accumulation (negative values) and electron depletion (positive values), as it is the calculated curvature of the electron density function. This may be used to gain insight into the polarisation of bonds, positions of lone-pairs, etc.

## ELI
Calculates the Electron Localizability Indicator. In brief, this estimates the volume needed to find a different electron from the one at position *r*. This measure of localization corresponds closely to chemically intuitive features such as lone-pairs and bonds. The shape of isosurfaces is usually a useful indicator of bonding. In Olex2 the ELI-D of same-spin electrons is used.
<br><br>
A nice collection of papers about these types of indicators by the original authors is available at this website:

* URL[https://www.cpfs.mpg.de/2019352/eli,PAPER]

## ELF
Calculates the Electron Localisation Function, arbitrarily scaled between 0 and 1. There is no general rule for how to select isovalues. It is only included here for legacy reasons; in general, it is recommended to use ELI instead.

## ESP
Calculation of the total electrostatic potential. This is a complex calculation, since the potential *V* involves an integral over the whole wavefunction:

* V<sub>tot</sub>(<b>r</b>) = V<sub>nuc</sub>(<b>r</b>) + V<sub>el</sub>(<b>r</b>) = &Sigma;<sub>A</sub> Z<sub>A</sub> / &#124;<b>r</b> - <b>R</b><sub>A</sub>&#124; - &int; &rho;(<b>r</b>') / &#124;<b>r</b> - <b>r</b>'&#124; d<b>r</b>'

The ESP represents the potential at each point in space due to all nuclei and electrons in the wavefunction. Every grid point needs an integral over the whole electron density, so the cost grows with the number of grid points times the number of basis function pairs, which makes fine grids of large molecules time consuming.
<br><br>
If multiple maps, including ESP, are selected from this menu, the .cube output files of all other calculations are saved before the ESP calculation is started. Thus, if the job is cancelled during the ESP calculation, those output files will be available and it will only be necessary to restart the ESP calculation.

## Res
Defines the resolution of the grid used for map calculations. Note that the time required for a calculation grows cubically as resolution increases, so caution must be exercised when going to very high resolution.

## Calculate
Calculates the maps of the selected fields using NoSpherA2. Simply clicking this button does not display the calculated map - a map has to be selected for display from the **Plot** menu.

## Plot
Select a map to be displayed from this drop-down menu. Only maps that have already been calculated will be shown. If none are available, calculate a new wavefunction (or copy an existing .wfn file from the olex2 subfolder to the main working folder for the structure) and check for LIST 3 or 6 in the .ins file, as a .fcf file with phases is needed.

## Disable Map
Clears the map display.

## View
Selects the map display format: plane (2D), contour + plane (2D), wire (3D), surface (3D) or points (3D). The wire, surface, and points display are well-suited to many of the 3D types of maps calculated here (LAP, ELI, ESP, etc.).

## Edit Style
Click this button to edit the colours of the various map surfaces displayed.

## Level
When a 3D map is displayed, this slider bar adjusts the level of detail shown in the map. If no map is on the screen, move this slider to check whether the level setting is too low or too high. Specific values of the level can also be typed into the text box next to the slider.

## Min
This sets the minimum value of the displayed parameter on a 2D map (plane and contour + plane formats). The slider increments or decrements this minimum in quarter-integer steps, but a specific value can be entered manually in the text box next to it.

## Step
This defines the step size of a 2D map between two adjacent contours/colours. As with **Min**, this slider has pre-defined increments/decrements (0.02), but specific values of the step size can also be manually entered in the box next to the slider.

## Depth
This slider moves a displayed 2D map into or out of the screen. At very negative values of the depth, the map moves 'behind' the model (away from the viewer) and at very positive values the map moves in front of the model (towards the viewer).
<br><br>
Select three or more atoms and click the **Depth** button to display a map that lies in the mean plane (also displayed) through these atoms. To delete the mean plane itself, click on it and press the '<c>Delete</c>' key.

## Size
This slider controls the size of the plotted 2D map. Larger values decrease the size of the map on the screen, but increase the resolution of the map. Again, specific values of the map size can be manually entered in the text box next to the slider.

# NoSpherA2 XCW
Experimental. X-ray constrained wavefunction (XCW) fitting: the wavefunction of the model is refined against the measured structure factors with a Lagrange multiplier &lambda; that weights the agreement with the data against the energy. NoSpherA2 scans &lambda; from *start* to *end* in steps and writes one form-factor table **NA2\_&lambda;.tscb** per step, so any of them can then be used for a HAR-type refinement. The block is shown only with **user.NoSpherA2.show\_XCW** and all settings live in **snum.NoSpherA2.XCW**.

## Basis Set
- **Basis Set** - the orbital basis of the SCF (the **basis\_set** keyword of the settings file). The dropdown uses the same basis list as the NoSpherA2 options panel; the XCW selection is stored separately in **snum.NoSpherA2.XCW.basis\_name**.
- **DF Basis** - an optional density-fitting auxiliary basis.
- **Target** - whether F or F<sup>2</sup> is fitted.
- **weighted** - applies the &sigma; weights of the data.
- **Ref.** - a restricted (rhf) or unrestricted (uhf) reference.

## Adv. Basis (advanced orbital bases, including SARC-DKH2)
Enable **Adv. Basis** to enter element/BSE basis pairs, for example **Pt SARC-DKH2; O def2-TZVP**. Symbols or atomic numbers are accepted. Use the BSE name **SARC-DKH2**, not the ORCA-only spelling **SARC-DKH2-TZVP**. BSE defines this set for La-Rn and Ac-Lr; it does not cover light atoms.
<br><br>
The main **Basis Set** remains the fallback for elements without an override. With advanced bases enabled, the dropdown is not filtered by every element of the model, since an override can supply a missing heavy element. Select a fallback supported by the XCW backend, such as **def2-SVP** or **STO-3G**. Overrides replace, rather than augment, the fallback shells of each named element. They are downloaded from Basis Set Exchange when **Run XCW** is pressed and written to **olex2/XCW/xcw\_basis\_overrides.json**. Invalid pairs, absent elements, ECP bases and failed downloads stop preparation with an error.
<br><br>
XCW uses its own **snum.NoSpherA2.XCW.basis\_adv** and **basis\_adv\_string**, independent of the HAR advanced-basis settings. A NoSpherA2 build with the **basis\_overrides** settings keyword is required; older executables are rejected before downloading. The same assembled orbital basis is used for the SCF, atomic grids and output wavefunction.
<br><br>
If **NoSpherA2\_XCW.exe** (or **NoSpherA2\_XCW** on Unix) is installed beside the normal executable, advanced XCW runs use that backend. Standard XCW and HAR continue to use the original executable. This allows a separately validated CPU build for advanced bases without replacing the existing GPU-enabled distribution.
<br><br>
**SARC-DKH2 basis support does not enable a DKH2 Hamiltonian.** The present XCW backend still runs its non-relativistic Hartree-Fock Hamiltonian. Do not interpret such a run as a scalar-relativistic DKH2 calculation.

## Lambda scan
- **&lambda; start**, **step** and **end** - define the scan; &lambda; = 0 is the unconstrained wavefunction.
- **Params** - the number of refined parameters of the crystallographic model, needed for the goodness of fit; 0 takes the count of the last refinement.
- **Charge** - the total charge of the molecule.

## SCF
- **SCF** - the convergence preset (sloppy, normal, tight, very\_tight).
- **Conv.** - the damping preset (slow\_conv, normal\_conv, fast\_conv).
- **Max iter** - the SCF iteration limit.
- **CPUs** and **Mem(Gb)** - passed to NoSpherA2 like every other run.

## Run options
- **Gaussian halt** - stops the scan at the Gaussian halting criterion instead of running to *end*; **strong cutoff** is the I/&sigma; threshold for the strong reflections used by that criterion.
- **incremental** - starts every &lambda; step from the previous wavefunction.
- **int. precision** - the integral screening threshold.
- **extrapolate** - extrapolates the starting density between steps.
- **GPU** - uses the device for the integrals when NoSpherA2 was built with GPU support.

## I tensor MB
- **I tensor MB** - memory cap for the stored I tensor in MB (0 = automatic).
- **Anom. disp. file** - an optional file with anomalous dispersion corrections (**-anom\_disp**), a path relative to the structure.
- **Multiplicity** - the spin multiplicity.

## Extra settings
Anything typed here is appended verbatim to the end of the settings file, one line per entry, so keywords the GUI has no control for (**conv 1e-7**, **gradient 1e-5**, **damp 0.5**, **shift 0.3**, **diis\_damping**, **diis\_shift**, **read**, **load\_wfn &lt;file&gt;**, **nbo**, **save**, **i\_float**, ...) can still reach **NoSpherA2 -do\_XCW**. Separate several entries with a semicolon. A value keyword repeated here overrides the one the GUI wrote above it, because NoSpherA2 keeps the last value it reads.

## Run XCW
**Run XCW** writes the cif, the hkl file and the settings file into **olex2/XCW** next to the structure and starts **NoSpherA2 -do\_XCW** in the background; **Stop** kills it. The status cell shows the last &lambda; row of the log while running and the recommended halting &lambda; afterwards.

- **Table** - once tables exist, lists the **NA2\_&lambda;.tscb** files of the last run.
- **Use** - copies the chosen one next to the structure and makes it the NoSpherA2 source.
