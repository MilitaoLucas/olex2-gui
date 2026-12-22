# Shelx Restraints
[comment]: < en-fp: 1832c5a4 >
Dies sind die Restraints von SHELX. Sie gelten alle auch bei einer Verfeinerung mit olex2.refine. Die Schaltfläche **go** wendet den Restraint auf die ausgewählten Atome an.


# DFIX
[comment]: < en-fp: 8cd72485 >
Verwendung: **DFIX d s[0.02] Atompaar(e)**<br>
Zieht den Abstand zwischen Atompaaren per Restraint auf den Wert **d** in &Aring;, mit einer Standardunsicherheit von &plusmn; **s** (Standard 0.02 &Aring;).

**Beispiel:** &nbsp; *DFIX 1.54 0.01 C1 C2 C2 C3 C3 C4*<br>
Hält die C-C-Bindungslängen benachbarter Kohlenstoffatome einer Butylgruppe bei 1.54 &plusmn; 0.01 &Aring;, also zwischen 1.53 und 1.55 &Aring;.
![0.3 n-Butan](images/butane.jpg)


# DANG
[comment]: < en-fp: 6b631940 >
Verwendung: **DANG d s[0.04] Atompaare**<br>
Zieht den "1,3-Abstand" oder "Winkelabstand" (den Abstand zweier Atome, die an ein drittes, zentrales Atom gebunden sind) per Restraint auf den Wert **d**, mit einer Standardunsicherheit von &plusmn; **s** (Standard 0.04 &Aring;).

**Beispiel:** &nbsp; *DANG  1.33 0.02 H1 H2*<br>
Hält den H-H-Abstand in einem Wassermolekül bei 1.33 &plusmn; 0.02 &Aring;.


# SADI
[comment]: < en-fp: 0ad4e0b7 >
Verwendung: **SADI s[0.02] Atompaare**

Hält die Bindungslängen der angegebenen Atompaare per Restraint gleich, mit einer Standardunsicherheit von &plusmn; **s** (Standard 0.02 &Aring;).

**Beispiel:** &nbsp; *SADI 0.005&nbsp;&nbsp;C1 F1&nbsp;&nbsp;&nbsp;C1 F2&nbsp;&nbsp;&nbsp;C1 F3*<br>
Hält die C-F-Abstände einer CF<sub>3</sub>-Gruppe gleich (innerhalb &plusmn;0.005 &Aring;).


# CHIV
[comment]: < en-fp: 85022ca2 >
Verwendung: **CHIV V[0] s[0.1] Atomnamen**

Zieht das "chirale Volumen" der genannten Atome per Restraint auf das Volumen **V** &Aring;<sup>3</sup>, innerhalb &plusmn; **s** &Aring;<sup>3</sup>. Das "chirale Volumen" ist das Volumen des Parallelepipeds, dessen Kanten die drei kürzesten Bindungen vom genannten Atom zu genau drei anderen Nicht-Wasserstoffatomen sind.


# FLAT
[comment]: < en-fp: 198c5dff >
Verwendung: **FLAT s[0.1] vier oder mehr Atome**

Hält die genannten Atome per Restraint in einer Ebene.

**Beispiel:** &nbsp; *FLAT C1 C2 C3 C4 C5 C6 C7*<br>
Hält die sieben Kohlenstoffatome eines Toluolmoleküls in einer Ebene.


# DELU
[comment]: < en-fp: 4c9be5ee >
Verwendung: **DELU s1[0.01] s2[0.01] Atomnamen**

Wendet einen "Rigid-Bond"-Restraint auf die Bindungen zwischen den genannten Atomen an. Für benachbarte Atome werden die Komponenten der anisotropen Auslenkungsparameter in Bindungsrichtung innerhalb &plusmn; **s1** &Aring;<sup>2</sup> gleich gehalten. Ein ähnlicher Restraint mit **s2** gilt für 1,3-Abstände.


# SIMU
[comment]: < en-fp: 90573a09 >
Verwendung: **SIMU s[0.04] st[0.08] dmax[2.0] Atomnamen**

Genannte Atome, die näher als **dmax** beieinander liegen, erhalten per Restraint gleiche Uij-Komponenten (anisotrope Auslenkungsparameter, ADPs), innerhalb &plusmn; **s** &Aring;.

**Beispiel:** &nbsp; *SIMU C1 C2 C3 O1*<br>
Hält die ADPs der Atome eines Acetonmoleküls ähnlich.


# ISOR
[comment]: < en-fp: b7005479 >
Verwendung: **ISOR s[0.1] st[0.2] Atomnamen**

Zieht die Uij-Komponenten der genannten Atome per Restraint auf isotrope Werte, innerhalb &plusmn; **s** &Aring;<sup>2</sup> (&plusmn; **st** für endständige oder isolierte Atome). Die betroffenen Atome erhalten annähernd kugelförmige ADPs. Nützlich, um stark verformte oder nicht positiv definite (NPD) ADPs zu verhindern, aber nicht wahllos einzusetzen.

**Beispiel:** &nbsp; *ISOR C5 C6*<br>
Hält die ADPs der Atome C5 und C6 annähernd kugelförmig.


# RIGU
[comment]: < en-fp: f3659010 >
Verwendung: **RIGU s1[0.004] s2[0.004] Atomnamen**

Wendet verstärkte "Rigid-Bond"-Restraints (siehe **DELU** oben) auf Bindungen zwischen benachbarten Atomen und auf 1,3-Abstände an, mit den Standardunsicherheiten **s1** bzw. **s2**.

**Beispiel:** &nbsp; *RIGU C1 Cl1 Cl2*<br>
Wendet verstärkte Rigid-Bond-Restraints auf ein Dichlormethanmolekül an.
