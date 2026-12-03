"""
gui/disorder/_core.py

Pure-Python core for the disorder package -- no Olex2 dependencies.
Everything here is fully testable without a running Olex2 instance.
"""

from __future__ import annotations
import re


# ---------------------------------------------------------------------------
# Is a 'uniq' view in effect?
# ---------------------------------------------------------------------------
# The core cannot tell atoms hidden by 'uniq' from atoms hidden by 'ShowP':
# both are just invisible.  ShowP -v keeps the view to the visible fragments,
# which is right after a uniq but wrong in a full view (a molecule that is all
# PART 2, hidden by 'ShowP 0 1', would never come back).  So -v is used only
# when the screen shows fewer atoms than the PARTs on it account for.

_SYMM_SUFFIX = re.compile(r'_?\$\d+$')
_NOT_COUNTED = {'H', 'D', 'Q'}


def site_label(label: str) -> str:
  """An atom name from sel() as an asymmetric-unit label: the symmetry code
  ('C1_$2', 'C1_3$2') and a chain prefix ('A:C1_3') dropped."""
  label = _SYMM_SUFFIX.sub('', label.strip())
  return label.split(':', 1)[-1]


def uniq_in_effect(visible_labels, au_atoms) -> bool:
  """
    True when fragments are hidden for a reason other than their PART.

    visible_labels : atom names on screen, as sel() gives them
    au_atoms       : (label, part, element) for every atom of the
                     asymmetric unit

    The PARTs on screen are those of the visible atoms.  If an atom of
    one of those PARTs is nowhere on screen, something else hid it --
    in practice 'uniq'.  H, D and Q peaks are not counted: they are
    hidden on their own.  Symmetry copies cannot be told apart here, so
    a uniq of one copy in a grown picture is not seen (core limitation).
    """
  seen = {site_label(l) for l in visible_labels if l.strip()}
  if not seen:
    return False
  atoms = [(site_label(str(l)), int(p), str(e)) for l, p, e in au_atoms]
  parts_on_screen = {p for l, p, e in atoms if l in seen}
  for label, part, element in atoms:
    if element in _NOT_COUNTED or label.startswith('Q'):
      continue
    if part in parts_on_screen and label not in seen:
      return True
  return False


def _parse_atom_table(lines: list[str]) -> dict[str, dict[str, str]]:
  """
    Parse the tabular output of the Olex2 'info' command into a dict.

    Input  : list of strings (lines from the info command output).
    Output : {atom_name: {header: value, ...}, ...}

    The table starts with a line beginning 'Atom Type' and ends at
    'Mean Uiso'. Each data row must have the same number of columns as
    the header row; mismatched rows are silently skipped.

    Example
    -------
    >>> _parse_atom_table([
    ...     'Atom Type    x         y         z         Ueq',
    ...     'C1   C    0.123   0.234   0.345   0.032',
    ...     'Mean Uiso  0.033',
    ... ])
    {'C1': {'Type': 'C', 'x': '0.123', 'y': '0.234', 'z': '0.345', 'Ueq': '0.032'}}
    """
  atoms: dict[str, dict[str, str]] = {}
  headers: list[str] = []
  in_table = False

  for line in lines:
    line = line.strip()
    if not line:
      continue
    if line.startswith('Atom Type'):
      headers = line.split()
      in_table = True
      continue
    if line.startswith('Mean Uiso'):
      break
    if in_table and headers:
      parts = line.split()
      if len(parts) == len(headers):
        atom_name = parts[0]
        atoms[atom_name] = dict(zip(headers[1:], parts[1:]))

  return atoms
