import htmlTools
import olx

from olexFunctions import OV
from variableFunctions import nsa2_get_param
from utilities import make_quick_button_gui, is_disordered

def begin_new_line(help_label="NoSpherA2_Options", scope="1", grid=False):
  # the help ID is help_label (a top-level heading of NoSpherA2.help.md); no -helpTxt,
  # which make_help_box would show verbatim instead of looking the ID up
  grid_mark = ' Xgrid="1"' if grid else ''
  # the boxes sit on the table background (lighter than the help column and
  # the rows), as the boxes of the ED panels do
  grid_bg = ' bgcolor="$GetVar(HtmlTableBgColour)"' if grid else ''
  return f'''<tr ALIGN='left' NAME='SNUM_REFINEMENT_NSFF' width='100%'>
  <td valign='top' width="$GetVar(HtmlTableFirstcolWidth)" align='center' bgcolor="$GetVar(HtmlTableFirstcolColour)">
  {htmlTools.MakeHoverButton(f'btn-info@{help_label}{scope}',f"spy.make_help_box -name='{help_label}' -popout='False'")}
  </td>
  <td colspan="1"{grid_bg}>
    <table border="0" width="100%" cellpadding="1" cellspacing="1" Xbgcolor="#ffaaaa"{grid_mark}{grid_bg}>
      <tr Xbgcolor="#aaffaa">'''

def end_line():
  return '''
      </tr>
    </table>
  </td>
</tr>'''

def input_combo(name,items,value,onchange):
  return f'''<font size="$GetVar('HtmlFontSizeControls')">
  <input
    type='combo'
    height='GetVar(HtmlComboHeight)'
    bgcolor='GetVar(HtmlInputBgColour)'
    fgcolor='GetVar(HtmlFontColour)'
    valign='center' 
    name="{name}"
    width="100%"
    value="{value}"
    setdefault='false'
    items="{items}"
    disabled='false'
    onchange="{onchange}"
    readonly='true'
    onchangealways='false'
    manage='false'
    custom='GetVar(custom_button)'
  >
</font>'''

def standalone_combo(name,items,value,onchange,width=20):
  return f'''
  <td width="{width}%" align="left">
    {input_combo(name,items,value,onchange)}
  </td>'''

def labeled_combo(name,label,items,value,onchange,width_label=20, width_combo=30):
  return f'''
  <td width="{width_label}%" align="left">
    <b>{label} </b>
  </td>  
  <td width="{width_combo}%" align='left'>
    {input_combo(name,items,value,onchange)}
  </td>'''

def checkbox(name,label,checked,oncheck,onuncheck,bgcolor="GetVar(HtmlTableRowBgColour)"):
  return f'''<font size="$GetVar('HtmlFontSizeControls')">
    <input
      type="checkbox"
      height="GetVar('HtmlCheckboxHeight')"
      fgcolor="GetVar(HtmlFontColour)"
      bgcolor="{bgcolor}"
      name="{name}"
      label="{label} "
      checked="{checked}"
      oncheck="{oncheck}"
      onuncheck="{onuncheck}"
      value=""
      onclick=""
      right="false"
      manage="false"
      disabled="false"
      custom="GetVar(custom_button)"
    >
  </font>'''

def labeled_checkbox(name,label,checked,oncheck,onuncheck,width=20):
  return f'''
  <td width='1%' align="left">
    {checkbox(name,label,checked,oncheck,onuncheck)}
  </td>  
  <td width="{width}%" align='left'>
    <b>{label} </b>
  </td>'''

def textbox(name,value,onchange):
  return f'''<font size="$GetVar('HtmlFontSizeControls')">
    <input
      type="text"
      height="GetVar('HtmlInputHeight')"
      bgcolor="GetVar('HtmlInputBgColour')"
      fgcolor="GetVar(HtmlFontColour)"
      valign="center"
      name="{name}"
      width="100%"
      value="{value}"
      onchange="{onchange}"
      onleave=""
      manage="false"
      password="false"
      multiline="false"
      disabled="false"
    >
  </font>'''

def labeled_text(name,label,value,onchange,width_label=20, width_textbox=30):
  return f'''
  <td width="{width_label}%" align="right">
    <b>{label} </b>
  </td>  
  <td width="{width_textbox}%" align='center'>
    {textbox(name,value,onchange)}
  </td>'''
  
def standalone_text(name,value,onchange,width=20):
  return f'''
  <td width="{width}%" align="center">
    {textbox(name,value,onchange)}
  </td>'''

def labeled_spin(name,label,value,onchange,width_label=20, width_spinbox=30, min_value=0, max_value=1000):
  return f'''
  <td width="{width_label}%" align="left">
    <b>{label} </b>
  </td>  
  <td width="{width_spinbox}%" align='left'>
    <font size="$GetVar('HtmlFontSizeControls')">
    <input
      type='spin'
      width='100%'
      height="GetVar('HtmlSpinHeight')"
      max='{max_value}'
      min='{min_value}'
      bgcolor='GetVar(HtmlInputBgColour)'
      name="{name}"
      value="{value}"
      onchange="{onchange}"
    >
    </font>
  </td>'''

def button(name,label,onclick,width=20,hint=""):
  return f'''
  <td width="{width}%" align='center'>
    <font size="$GetVar('HtmlFontSizeControls')">
      <b>
        <input
          type="button"
          name="{name}"
          value="{label}"
          width="100%"
          height="GetVar(HtmlComboHeight)"
          onclick="{onclick}"
          bgcolor="GetVar(HtmlTableRowBgColour)"
          fgcolor="GetVar(linkButton.fgcolor)"
          fit="false"
          flat="GetVar(linkButton.flat)"
          hint="{hint}"
          disabled="false"
          custom="GetVar(custom_button)"
        >
      </b>
    </font>
  </td>'''

# ---------------------------------------------------------------------------
# Layout of the NoSpherA2 Options rows: a common grid with group boxes.
#
# Every row is its own table (one row per help button), so controls only line
# up across rows if every row uses the same column widths. The grid has four
# columns, each a bold label cell and a control cell; GRID_COLS gives their
# widths in % of the row.
#
# A row holds cells, and a cell occupies one or more whole columns:
#   g_field        label + control (span > 1 widens the control)
#   g_check        checkbox with its label, filling the whole column(s)
#   g_check_field  checkbox label + control (e.g. Embed [Mol])
#   g_button / g_text / g_raw / g_empty
#   g_group        a titled box (the style of the ED panels) spanning columns,
#                  whose own rows of cells sit on the same columns
# grid_row() places the cells left to right and pads the rest of the row, so
# a column that is absent in one row leaves the following ones in place.
# Keep labels short: a label longer than its cell wraps and breaks the row.
#
# Each row has one 'i' button; its help_label is a top-level heading of
# NoSpherA2.help.md ("NoSpherA2_Wavefunction" -> "# NoSpherA2 Wavefunction").
# ---------------------------------------------------------------------------

GRID_COLS = ((11, 16), (11, 15), (10, 12), (12, 13))
# a full-width group box whose rows hold at most three columns of cells uses
# three wider columns instead (so its combo boxes show their text)
GRID_COLS_3 = ((13, 20), (11, 22), (11, 23))  # first label fits a tick box (Embed)
# empty space before every column but the first, in the units of GRID_COLS
GRID_GAP = 2
# Rows with their own columns add up to 100 units (gaps included) and start
# with the same 9-unit label, so the first controls (Basis, Charge, Grid) line
# up from row to row.
# Molecule (Charge, Mult., BrokenSym; Atoms, Spin below) | Model (two tick
# boxes): Charge and Mult. the same width, Model only as wide as its boxes
# (Charge and Mult. narrower than Basis: a number; the third column then holds
# BrokenSym or the spin note, spin_note)
MOL_ROW_COLS = ((9, 9), (9, 9), (6, 20), (15, 0), (15, 0))
# Integration (Grid) | Resources (CPUs, Mem/GB; WSL below for pySCF)
INT_ROW_COLS = ((9, 18), (9, 15), (10, 14), (10, 9))
# Wavefunction on one line: Basis, Adv. Basis, Method, Relativistic (the tick
# boxes take a whole column, no label cell)
WFN_COLS = ((9, 20), (0, 19), (10, 24), (0, 12))
# HAR | Partitioning: Iterative, Cycles or Update .tsc, pTB pre | Scheme
# (100 units, Partitioning from 68 on like Model in MOL_ROW_COLS)
HAR_ROW_COLS = ((12, 9), (11, 10), (20, 0), (11, 21))
# space inside the group boxes; a line around each box (header and controls),
# in the darker colour of the help-button column; headers as in the ED panels
GROUP_PADDING = 1
GROUP_FRAME = True
# headers in the normal text colour on the colour of the faint line around
# the box (the help-button column: a shade darker in the light look, a shade
# lighter in the dark look)
GROUP_HEADER_COLOUR = "$GetVar(HtmlTableFirstcolColour)"
GROUP_LINE_COLOUR = "$GetVar(HtmlTableFirstcolColour)"  # faint
# every row of a box at least as high as an input box, so boxes side by side
# (Molecule | Model) come out the same height
ROW_STRUT = '<td width="0%"><zimg src="blank.png" width="1" height="$GetVar(HtmlInputHeight)"></td>'

class _Frame:
  """Grid columns [first, first + n) of cols laid over a table that is 100%
  wide: the integer % widths of their gap, label and control cells. The cell
  edges are rounded, not the widths, so the widths of a row add up to 100."""
  def __init__(self, first=0, n=None, bgcolor="GetVar(HtmlTableRowBgColour)", cols=GRID_COLS):
    self.grid = cols
    self.first = first
    self.bgcolor = bgcolor
    cols = cols[first:] if n is None else cols[first:first + n]
    self.n = len(cols)
    edges, acc = [], 0
    for i, (l, c) in enumerate(cols):
      if i:
        acc += GRID_GAP
      edges.append(acc)   # label start
      acc += l
      edges.append(acc)   # control start
      acc += c
      edges.append(acc)   # column end
    self.edges = [int(round(100 * e / float(acc))) for e in edges]

  def gap(self, col):
    return self.edges[3 * col] - self.edges[3 * col - 1] if col else 0

  def label(self, col):
    return self.edges[3 * col + 1] - self.edges[3 * col]

  def span(self, col, span):
    """From the label of col to the end of col + span - 1, gaps included."""
    return self.edges[3 * (col + span - 1) + 2] - self.edges[3 * col]

def _bold(label):
  return f"<b>{label}&nbsp;</b>"

def _cells_html(cells, frame, context):
  """The <td>s of one row of cells on frame, padded to its full width."""
  col = 0
  html = []
  for span, render in cells:
    if col + span > frame.n:
      # a layout bug of the caller: render it anyway (the row wraps) but say so
      print("NoSpherA2 GUI: row '%s' has more than %d grid columns" % (context, frame.n))
      span = frame.n - col
      if span <= 0:
        break
    if col:
      html.append(f'''
  <td width="{frame.gap(col)}%"></td>''')
    html.append(render(frame, col, span))
    col += span
  if col < frame.n:
    html.append(f'''
  <td width="{frame.gap(col) + frame.span(col, frame.n - col)}%"></td>''')
  return "".join(html)

def g_field(label, control, span=1):
  def render(frame, col, span):
    width_label = frame.label(col)
    return f'''
  <td width="{width_label}%" align="left">{_label(label)}</td>
  <td width="{frame.span(col, span) - width_label}%" align="left">{control}</td>'''
  return (span, render)

# Tooltips for the labels in the boxes, from NoSpherA2.help.md: label ->
# (text, help section the click opens). Olex2 shows a link's target on hover;
# no double quotes and no % in the text (the hover decodes %xx).
_W, _M, _S, _E, _R, _P = ("NoSpherA2_Wavefunction", "NoSpherA2_Molecule_and_Resources", "NoSpherA2_SCF",
                          "NoSpherA2_Environment", "NoSpherA2_Refinement", "NoSpherA2_Partitioning")
TIPS = {
  "Basis": ("Basis set of the wavefunction; small ones are fast, large ones accurate. def2- and cc- up to Kr, x2c- up to Rn", _W),
  "Adv. Basis": ("A basis set per element instead of one for the whole molecule (Elements field)", _W),
  "Elements": ("The basis set per element", _W),
  "Method": ("Quantum mechanical method: Hartree-Fock or a density functional (B3LYP by default)", _W),
  "Rel.": ("Relativistic: DKH2 Hamiltonian, for heavy elements; use with x2c- basis sets", _W),
  "Grid": ("Integration grid of NoSpherA2: Low, Normal, High, Max. Check the number of electrons in the log", _W),
  "Temp./K": ("Electronic temperature passed to xTB", _W),
  "Purify": ("Runs pTB with its -purify option", _W),
  "DF Basis": ("Auxiliary basis for the density fitting (OCC)", _W),
  "Charge": ("Charge of the molecule or ion; must be right", _M),
  "Mult.": ("Multiplicity 2S+1: 1 for closed shell, 2 for one unpaired electron", _M),
  "BrokenSym": ("Broken-symmetry wavefunction (ORCA, experimental): Atoms with flipped spins, Spin of the high-spin state", _M),
  "Atoms": ("Atoms whose spins are flipped (broken symmetry)", _M),
  "Spin": ("Spin of the high-spin state (broken symmetry)", _M),
  "CPUs": ("CPUs for the wavefunction calculation; leave one free for Olex2", _M),
  "Mem/GB": ("Total memory NoSpherA2 may use, in GB; must not exceed the computer", _M),
  "WSL": ("WSL distribution in which pySCF or XHARPy runs on Windows", _M),
  "Thresh.": ("SCF convergence criterion of ORCA; NormalSCF for default calculations", _S),
  "Strategy": ("How the SCF converges: step size of the wavefunction updates", _S),
  "Damping": ("Damping of the SCF steps; can help a calculation that does not converge", _S),
  "DIIS": ("Convergence criterion of the Tonto wavefunction; lower is faster but riskier", _E),
  "Solvent": ("Continuum solvation model (CPCM) around the molecule; Vacuum switches it off", _E),
  "Epsilon": ("Dielectric constant of the custom solvent", _E),
  "Refr. n": ("Refractive index of the custom solvent", _E),
  "Probe r": ("Probe radius of the custom solvent, in Angstrom", _E),
  "Embed": ("Calculate the molecule inside point charges of its crystal (ORCA 5 and newer); Mol or Ion", _E),
  "Radius": ("Molecules within this radius become point charges (default 12 Angstrom)", _E),
  "Conv.": ("The point charges are updated until they change by less than this", _E),
  "HF lay.": ("Nearest shells of neighbours added as a HF/3-21G layer", _E),
  "ECP lay.": ("Effective core potentials on the boundary (Ion embedding)", _E),
  "Cluster r": ("Radius of the cluster of charges that mimics the crystal field (Tonto)", _E),
  "Complete Cluster": ("Complete molecular fragments for the charges (Tonto); not for network compounds", _E),
  "Iterative": ("Alternate wavefunction and least-squares cycles until convergence; time-consuming", _R),
  "Cycles": ("Maximum number of cycles", _R),
  "pTB pre": ("First refinement cycles with the fast pTB method; a green tick when done, tick again to repeat", _R),
  "H Aniso": ("Refine hydrogen atoms anisotropically (not under AFIX)", _R),
  "No Afix": ("Remove AFIX constraints from the model; use with caution", _R),
  "Scheme": ("How the density is divided into atoms: EMBIS (default), Hirshfeld, MBIS, RI-Fit, Becke", _P),
  "Aux.": ("Auxiliary basis for the RI-Fit", _P),
  "Restrain": ("Restrain the fitted atomic densities to another partitioning", _P),
  "Max l": ("Highest multipole held to the restraint: 0 charges, 1 dipoles, 2 quadrupoles", _P),
  ".tshb": ("olex2.refine receives the fitted densities (.tshb) instead of form factors (.tscb)", _P),
  "Groups": ("Disorder groups: which PARTs are calculated together", "NoSpherA2_Disorder"),
  "Rad. tol.": ("Tolerance in Angstrom added to the covalent radii when the caps are built", "NoSpherA2_Fragments"),
  "Test Frags.": ("Test the fragments that are built", "NoSpherA2_Fragments"),
  "H-bond": ("Include hydrogen-bonded neighbours in the caps", "NoSpherA2_Fragments"),
  "Min. H-bond": ("Keep only the minimal set of hydrogen-bonded neighbours", "NoSpherA2_Fragments"),
  "Model": ("SALTED model directory used to predict the density", _W),
  "Spacing": ("Spacing of the real-space grid, in Angstrom (XHARPy)", _W),
  "k-points": ("The k-points along a, b and c (XHARPy)", _W),
  "Center Gamma": ("Centre the k-point grid on the Gamma point (XHARPy)", _W),
}

def _label(label, tip="", href=""):
  """The bold label of a cell, with its tooltip from TIPS when it has one."""
  if not tip and label in TIPS:
    tip, section = TIPS[label]
    href = href or f"spy.make_help_box -name='{section}' -popout='False'"
  return _tip_label(label, tip, href) if tip else _bold(label)

# Labels with a tooltip as small framed chips (pictures, like the chips of the
# History Lanes panel) instead of underlined links; False: the links
CHIP_LABELS = True
_chips = {}   # (label, colours, scale) -> (image name, width, height)

def _hex_rgb(var, default):
  v = str(olx.GetVar(var, '') or '').lstrip('#')
  try:
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
  except ValueError:
    return default

def _chip(label, bold=True, slots=None):
  """(VFS image name, width, height) of label drawn as a chip: the text in the
  font colour, a thin frame between text and box colour, transparent inside.
  Drawn once per label, look and GUI size; again after the VFS was cleared
  (a theme change). slots: the d orbitals after the chip ('ud' a pair, 'u'
  one electron, '' empty), drawn as small boxes with arrows."""
  from PIL import Image, ImageDraw
  import OlexVFS
  from gui.lanes import _font, _tw
  from gui.theme import scale
  k = float(scale.current())
  fg = _hex_rgb('HtmlFontColour', (0, 0, 0))
  bg = _hex_rgb('HtmlTableGroupBgColour', (255, 255, 255))
  frame = tuple(int(round(a * 0.45 + b * 0.55)) for a, b in zip(fg, bg))
  key = (label, bold, fg, bg, k, tuple(slots or ()))
  got = _chips.get(key)
  if got and olx.fs.Exists(got[0]) == 'true':
    return got
  px = lambda v: int(round(v * k))
  font = _font(px(9), bold)
  probe = ImageDraw.Draw(Image.new('RGBA', (4, 4)))
  cw, h = _tw(probe, label, font) + px(6), px(13)
  bw, gap = px(14), px(2)   # orbital boxes
  w = cw + (px(5) + len(slots) * (bw + gap) - gap if slots else 0)
  im = Image.new('RGBA', (w, h), bg + (0,))
  d = ImageDraw.Draw(im)
  d.rectangle([0, 0, cw - 1, h - 1], outline=frame + (255,))
  top = d.textbbox((0, 0), label, font=font)[1] if hasattr(d, 'textbbox') else 0
  d.text((px(3), (h - font.size) // 2 - top // 2), label, font=font, fill=fg + (255,))
  ink, a = fg + (255,), max(1, px(2))
  def arrow(x, up):
    y0, y1 = px(2), h - px(3)
    d.line([x, y0, x, y1], fill=ink, width=max(1, px(1)))
    tip = y0 if up else y1
    sgn = 1 if up else -1
    d.polygon([(x, tip - sgn), (x - a, tip + sgn * (a + 1)), (x + a, tip + sgn * (a + 1))], fill=ink)
  x = cw + px(5)
  for slot in slots or ():
    d.rectangle([x, 0, x + bw - 1, h - 1], outline=frame + (255,))
    c = x + bw // 2
    if slot == 'ud':
      arrow(c - px(3), True)
      arrow(c + px(3), False)
    elif slot == 'u':
      arrow(c, True)
    x += bw + gap
  name = "nsa2chip_%d.png" % (len(_chips) + 1)
  OlexVFS.save_image_to_olex(im, name, 0)
  _chips[key] = (name, w, h)
  return _chips[key]

def _chip_html(label, tip, href, bold=True, slots=None):
  """The chip of label; the mouse over it shows tip, a click runs href (an
  image map, as the History Lanes panel uses)."""
  name, w, h = _chip(label, bold, slots)
  m = name[:-4] + "_map"
  return (f'<zimg border="0" src="{name}" usemap="{m}" width="{w}" height="{h}">'
          f'<map name="{m}"><area shape="rect" coords="0,0,{w},{h}" href="{href}" target="{tip}"></map>')

def _tip_label(label, tip, href):
  """A bold label with a tooltip: Olex2 shows a link's target when the mouse is
  over it (THtml::OnCellMouseHover); kept in the text colour, not the link's.
  With CHIP_LABELS a chip instead."""
  if CHIP_LABELS:
    try:
      return _chip_html(label, tip, href)
    except Exception as err:   # no picture: the link
      print("NoSpherA2 GUI: label chip failed (%s)" % err)
  return (f'<a target="{tip}" href="{href}">'
          f'<font color="$GetVar(HtmlFontColour)">{_bold(label)}</font></a>')

def _check_inline(name, label, checked, oncheck, onuncheck, bgcolor, mark="", tip="", tip_href=""):
  """mark: html shown after the label (not in the control's own label); tip: a
  tooltip on the label, whose click runs tip_href."""
  shown = _label(label, tip, tip_href)
  # the mark in a cell of its own: as text after a chip picture it would sit
  # on the text line and push the chip up
  mark_cell = f'\n    <td align="left" valign="middle" nowrap>{mark}</td>' if mark else ''
  return f'''<table border="0" cellpadding="0" cellspacing="0"><tr>
    <td>{checkbox(name, label, checked, oncheck, onuncheck, bgcolor)}</td>
    <td align="left" valign="middle">{shown}</td>{mark_cell}
  </tr></table>'''

def g_check(name, label, checked, oncheck, onuncheck, span=1, mark="", tip="", tip_href=""):
  return (span, lambda frame, col, span: f'''
  <td width="{frame.span(col, span)}%" align="left">{_check_inline(name, label, checked, oncheck, onuncheck, frame.bgcolor, mark, tip, tip_href)}</td>''')

def g_check_field(name, label, checked, oncheck, onuncheck, control, span=1):
  def render(frame, col, span):
    width_label = frame.label(col)
    return f'''
  <td width="{width_label}%" align="left">{_check_inline(name, label, checked, oncheck, onuncheck, frame.bgcolor)}</td>
  <td width="{frame.span(col, span) - width_label}%" align="left">{control}</td>'''
  return (span, render)

def g_button(name, label, onclick, span=1, hint=""):
  return (span, lambda frame, col, span: f'''
  <td width="{frame.span(col, span)}%" align="center">{button_input(name, label, onclick, hint)}</td>''')

def g_text(text, span=1, bold=True, align="left"):
  content = _bold(text) if bold else text
  return (span, lambda frame, col, span: f'''
  <td width="{frame.span(col, span)}%" align="{align}">{content}</td>''')

def g_raw(html, span=1, align="left"):
  return (span, lambda frame, col, span: f'''
  <td width="{frame.span(col, span)}%" align="{align}">{html}</td>''')

def g_empty(span=1):
  return (span, lambda frame, col, span: f'''
  <td width="{frame.span(col, span)}%"></td>''')

def g_group(title, rows, span=4, cols=None, compact=False):
  """A titled box over `span` grid columns; rows is a list of rows of cells,
  laid out on the same grid columns as the rows outside the box. A box over
  the whole grid whose rows need at most three columns gets GRID_COLS_3;
  cols=4 keeps the four columns (boxes that should line up with each other);
  a tuple of (label, control) widths gives the box its own columns.
  compact: rows of text only (the .tsc summary): no input-high rows, no padding."""
  rows = [cells for cells in rows if cells]
  needed = max([sum(s for s, _ in cells) for cells in rows] or [0])
  def render(frame, col, span):
    bgcolor = "GetVar(HtmlTableGroupBgColour)"
    if isinstance(cols, tuple):
      inner = _Frame(0, None, bgcolor, cols)
    elif cols is None and frame.grid is GRID_COLS and span == len(GRID_COLS) and needed <= 3:
      inner = _Frame(0, None, bgcolor, GRID_COLS_3)
    else:
      inner = _Frame(frame.first + col, span, bgcolor, frame.grid)
    padding, strut = (0, "") if compact else (GROUP_PADDING, ROW_STRUT)
    body = "".join(f'''
      <tr><td>
        <table Xgrid="1" border="0" width="100%" cellpadding="{padding}" cellspacing="0"><tr>{_cells_html(cells, inner, title)}{strut}
        </tr></table>
      </td></tr>''' for cells in rows if cells)
    box = f'''
    <table border="0" width="100%" cellpadding="{GROUP_PADDING}" cellspacing="0" bgcolor="$GetVar(HtmlTableGroupBgColour)">
      <tr><td bgcolor="{GROUP_HEADER_COLOUR}">{_bold(title)}</td></tr>{body}
    </table>'''
    if GROUP_FRAME:  # a 1 px line around the box: the table colour shows in
      # the cell spacing (as between the ED panel boxes), not in cell padding
      box = f'''
    <table border="0" width="100%" cellpadding="0" cellspacing="1" bgcolor="{GROUP_LINE_COLOUR}"><tr><td bgcolor="$GetVar(HtmlTableGroupBgColour)">{box}
    </td></tr></table>'''
    return f'''
  <td width="{frame.span(col, span)}%" valign="top">{box}
  </td>'''
  return (span, render)

def grid_row(cells, help_label="NoSpherA2_Options", scope="1", cols=GRID_COLS):
  """One NoSpherA2 Options row: the help button and the cells on the common grid
  (or on cols, for a row whose boxes need columns of their own)."""
  return begin_new_line(help_label, scope, grid=True) + _cells_html(cells, _Frame(cols=cols), help_label) + end_line()

# bare controls, for the grid cells

def spinbox(name, value, onchange, min_value=0, max_value=1000):
  # Olex2 sizes a spin box to its font (html/htmltags.cpp: AdjustSize after
  # creation; the height attribute is not used), so it takes the controls
  # font like the combo boxes, as the core spin inputs do (htmlTools)
  return f'''<font size="$GetVar('HtmlFontSizeControls')"><input
      type='spin'
      width='100%'
      height="GetVar('HtmlSpinHeight')"
      max='{max_value}'
      min='{min_value}'
      bgcolor='GetVar(HtmlInputBgColour)'
      name="{name}"
      value="{value}"
      onchange="{onchange}"
    ></font>'''

def button_input(name, label, onclick, hint=""):
  return f'''<font size="$GetVar('HtmlFontSizeControls')">
      <b>
        <input
          type="button"
          name="{name}"
          value="{label}"
          width="100%"
          height="GetVar(HtmlComboHeight)"
          onclick="{onclick}"
          bgcolor="GetVar(HtmlTableRowBgColour)"
          fgcolor="GetVar(linkButton.fgcolor)"
          fit="false"
          flat="GetVar(linkButton.flat)"
          hint="{hint}"
          disabled="false"
          custom="GetVar(custom_button)"
        >
      </b>
    </font>'''

def _param_combo(name, items, key, update=False):
  onchange = f"spy.nsa2_set_param('{key}', html.GetValue('~name~'))"
  if update:
    onchange += " >> html.Update()"
  return input_combo(name, items, f"spy.nsa2_get_param('{key}')", onchange)

def _param_text(name, key, update=False):
  onchange = f"spy.nsa2_set_param('{key}', html.GetValue('~name~'))"
  if update:
    onchange += " >> html.Update()"
  return textbox(name, f"spy.nsa2_get_param('{key}')", onchange)

def _param_spin(name, key, min_value, max_value, update=False):
  onchange = f"spy.nsa2_set_param('{key}', html.GetValue('~name~'))"
  if update:
    onchange += " >> html.Update()"
  return spinbox(name, f"spy.nsa2_get_param('{key}')", onchange, min_value, max_value)

def _param_check(name, label, key, update=False, span=1, tip="", tip_href=""):
  tail = " >> html.Update()" if update else ""
  return g_check(name, label, f"spy.nsa2_get_param('{key}')",
                 f"spy.nsa2_set_param('{key}', True){tail}",
                 f"spy.nsa2_set_param('{key}', False){tail}", span=span, tip=tip, tip_href=tip_href)

# item lists

SCF_THRESHOLDS = "'NoSpherA2SCF;SloppySCF;LooseSCF;NormalSCF;StrongSCF;TightSCF;VeryTightSCF;ExtremeSCF'"
SCF_STRATEGIES = "'EasyConv;NormalConv;SlowConv;VerySlowConv'"
ORCA_SOLVENTS = "'Vacuum;Water;Acetone;Acetonitrile;Ammonia;Benzene;CCl4;CH2CL2;Chloroform;Cyclohexane;DMF;DMSO;Ethanol;Hexane;Methanol;Octanol;Pyridine;THF;Toluene'"
ORCA_SOLVENTS_CUSTOM = ORCA_SOLVENTS[:-1] + ";Custom'"
PYSCF_SOLVENTS = "'Vacuum;Water;Acetonitrile;Methanol;Ethanol;IsoQuinoline;Quinoline;Chloroform;DiethylEther;Dichloromethane;DiChloroEthane;CarbonTetraChloride;Benzene;Toluene;ChloroBenzene;NitroMethane;Heptane;CycloHexane;Aniline;Acetone;TetraHydroFuran;DiMethylSulfoxide;Argon;Krypton;Xenon;n-Octanol;1,1,1-TriChloroEthane;1,1,2-TriChloroEthane;1,2,4-TriMethylBenzene;1,2-DiBromoEthane;1,2-EthaneDiol;1,4-Dioxane;1-Bromo-2-MethylPropane;1-BromoOctane;1-BromoPentane;1-BromoPropane;1-Butanol;1-ChloroHexane;1-ChloroPentane;1-ChloroPropane;1-Decanol;1-FluoroOctane;1-Heptanol;1-Hexanol;1-Hexene;1-Hexyne;1-IodoButane;1-IodoHexaDecane;1-IodoPentane;1-IodoPropane;1-NitroPropane;1-Nonanol;1-Pentanol;1-Pentene;1-Propanol;2,2,2-TriFluoroEthanol;2,2,4-TriMethylPentane;2,4-DiMethylPentane;2,4-DiMethylPyridine;2,6-DiMethylPyridine;2-BromoPropane;2-Butanol;2-ChloroButane;2-Heptanone;2-Hexanone;2-MethoxyEthanol;2-Methyl-1-Propanol;2-Methyl-2-Propanol;2-MethylPentane;2-MethylPyridine;2-NitroPropane;2-Octanone;2-Pentanone;2-Propanol;2-Propen-1-ol;3-MethylPyridine;3-Pentanone;4-Heptanone;4-Methyl-2-Pentanone;4-MethylPyridine;5-Nonanone;AceticAcid;AcetoPhenone;a-ChloroToluene;Anisole;Benzaldehyde;BenzoNitrile;BenzylAlcohol;BromoBenzene;BromoEthane;Bromoform;Butanal;ButanoicAcid;Butanone;ButanoNitrile;ButylAmine;ButylEthanoate;CarbonDiSulfide;Cis-1,2-DiMethylCycloHexane;Cis-Decalin;CycloHexanone;CycloPentane;CycloPentanol;CycloPentanone;Decalin-mixture;DiBromomEthane;DiButylEther;DiEthylAmine;DiEthylSulfide;DiIodoMethane;DiIsoPropylEther;DiMethylDiSulfide;DiPhenylEther;DiPropylAmine;e-1,2-DiChloroEthene;e-2-Pentene;EthaneThiol;EthylBenzene;EthylEthanoate;EthylMethanoate;EthylPhenylEther;FluoroBenzene;Formamide;FormicAcid;HexanoicAcid;IodoBenzene;IodoEthane;IodoMethane;IsoPropylBenzene;m-Cresol;Mesitylene;MethylBenzoate;MethylButanoate;MethylCycloHexane;MethylEthanoate;MethylMethanoate;MethylPropanoate;m-Xylene;n-ButylBenzene;n-Decane;n-Dodecane;n-Hexadecane;n-Hexane;NitroBenzene;NitroEthane;n-MethylAniline;n-MethylFormamide-mixture;n,n-DiMethylAcetamide;n,n-DiMethylFormamide;n-Nonane;n-Octane;n-Pentadecane;n-Pentane;n-Undecane;o-ChloroToluene;o-Cresol;o-DiChloroBenzene;o-NitroToluene;o-Xylene;Pentanal;PentanoicAcid;PentylAmine;PentylEthanoate;PerFluoroBenzene;p-IsoPropylToluene;Propanal;PropanoicAcid;PropanoNitrile;PropylAmine;PropylEthanoate;p-Xylene;Pyridine;sec-ButylBenzene;tert-ButylBenzene;TetraChloroEthene;TetraHydroThiophene-s,s-dioxide;Tetralin;Thiophene;Thiophenol;trans-Decalin;TriButylPhosphate;TriChloroEthene;TriEthylAmine;Xylene-mixture;z-1,2-DiChloroEthene'"
ELMO_BASIS_SETS = "'6-31G;6-31G**;6-311G;6-311G**;cc-pVDZ;extrabasis'"

# the common cells

def method_cell():
  return g_field("Method", _param_combo("NoSpherA2_method@refine", "spy.NoSpherA2.get_functional_list()", "method"))

def basis_cell():
  return g_field("Basis", _param_combo("NoSpherA2_basis@refine", "spy.NoSpherA2.getBasisListStr()", "basis_name", update=True))

def cpu_cell():
  return g_field("CPUs", _param_combo("NoSpherA2_cpus@refine", "spy.NoSpherA2.getCPUListStr()", "ncpus"))

def memory_cell():
  return g_field("Mem/GB", _param_text("NosPherA2_Memory", "mem"))

def charge_cell():
  return g_field("Charge", _param_spin("NoSpherA2_Charge@refine", "charge", -1000, 1000))

def multiplicity_cell():
  return g_field("Mult.", _param_spin("NoSpherA2_Multiplicity@refine", "multiplicity", 1, 200, update=True))

# Transition metals: group number (d electrons = group - oxidation state) and
# the usual oxidation states, most common first
_TM = {
  "Sc": (3, (3,)), "Ti": (4, (4, 3)), "V": (5, (3, 4, 5, 2)), "Cr": (6, (3, 2, 6)), "Mn": (7, (2, 3, 4)),
  "Fe": (8, (2, 3)), "Co": (9, (2, 3)), "Ni": (10, (2,)), "Cu": (11, (2, 1)), "Zn": (12, (2,)),
  "Y": (3, (3,)), "Zr": (4, (4,)), "Nb": (5, (5,)), "Mo": (6, (6, 4, 3, 2)), "Tc": (7, (7, 4)),
  "Ru": (8, (2, 3)), "Rh": (9, (3, 1)), "Pd": (10, (2, 0)), "Ag": (11, (1,)), "Cd": (12, (2,)),
  "Hf": (4, (4,)), "Ta": (5, (5,)), "W": (6, (6, 4)), "Re": (7, (7, 1, 3)), "Os": (8, (2, 4, 8)),
  "Ir": (9, (3, 1)), "Pt": (10, (2, 4)), "Au": (11, (1, 3)), "Hg": (12, (2,)),
}
_ROMAN = ("0", "I", "II", "III", "IV", "V", "VI", "VII", "VIII")
_UP, _DOWN = "\u2191", "\u2193"

def _note_label(label, tip, slots):
  """The spin note with its tooltip: one picture of the chip (not bold) and
  the d orbitals; else a link and a table of arrows."""
  if CHIP_LABELS:
    try:
      return _chip_html(label, tip, "", bold=False, slots=['ud' if x == _UP + _DOWN else 'u' if x else '' for x in slots])
    except Exception as err:
      print("NoSpherA2 GUI: label chip failed (%s)" % err)
  cells = "".join(f"<td align='center' width='20%' bgcolor='$GetVar(HtmlInputBgColour)'>"
                  f"<b>{x or '&nbsp;'}</b></td>" for x in slots)
  return (f'<table border="0" cellpadding="0" cellspacing="0" width="100%"><tr>'
          f'<td nowrap><a target="{tip}" href=""><font size="-1" color="$GetVar(HtmlFontColour)">{label}</font></a>&nbsp;</td>'
          f'<td><table border="0" cellpadding="0" cellspacing="1" width="100%"><tr>{cells}</tr></table></td>'
          f'</tr></table>')

def _spin_fit(n_d, unpaired):
  """'HS', 'LS', 'IS', '' (no high/low spin choice) or None (does not fit)."""
  most = n_d if n_d <= 5 else 10 - n_d
  least = n_d % 2
  if unpaired > most or (n_d - unpaired) % 2:
    return None
  if not 4 <= n_d <= 8 and unpaired == most:
    return ""
  return "HS" if unpaired == most else ("LS" if unpaired == least else "IS")

def _d_slots(n_d, unpaired):
  """The five d orbitals filled: pairs, then single (unpaired) electrons."""
  pairs = (n_d - unpaired) // 2
  slots = [_UP + _DOWN] * pairs + [_UP] * unpaired
  return slots + [""] * (5 - len(slots))

def _model_metals():
  """The transition metals of the current model (one entry per atom)."""
  n = int(olx.xf.au.GetAtomCount())
  return [t for t in (olx.xf.au.GetAtomType(i) for i in range(n)) if t in _TM]

def spin_state(mult):
  """'HS', 'LS' or 'IS' for multiplicity mult on the one transition metal of
  the current model, as the spin note works it out; '' when there is no such
  choice (no metal, several, d1-d3/d9/d10, or no usual state fits)."""
  try:
    unpaired = int(mult) - 1
    metals = _model_metals()
  except (ValueError, TypeError):
    return ""
  if len(metals) != 1 or unpaired < 0:
    return ""
  group, states = _TM[metals[0]]
  for ox in states:
    fit = _spin_fit(group - ox, unpaired)
    if fit is not None:
      return fit
  return ""

def spin_note(mult=None):
  """What Mult. means for the metal of the molecule: 'Ni(II) d8 HS' and a
  small diagram of the five d orbitals. The oxidation state is the first usual
  one the multiplicity fits (parity separates neighbouring states); nothing
  from the model, so it says 'assumes' in its tooltip. Several metals or none:
  the number of unpaired electrons only."""
  try:
    mult = int(nsa2_get_param('multiplicity') if mult is None else mult)
    metals = _model_metals()
  except (ValueError, TypeError):
    return ""   # no structure or no multiplicity yet
  if mult < 1:
    return ""   # 0: not set yet
  unpaired = mult - 1
  grey = OV.GetParam('gui.grey').hexadecimal
  if len(metals) != 1:
    if not unpaired:
      text = "closed shell"
    else:
      text = "%d unpaired e" % unpaired
    if len(metals) > 1:
      text += " (%d metals)" % len(metals)
    return f"<font size='-1' color='{grey}'>{text}</font>"
  el = metals[0]
  group, states = _TM[el]
  for ox in states:
    fit = _spin_fit(group - ox, unpaired)
    if fit is not None:
      break
  else:
    tip = "Mult. %d fits none of the usual oxidation states of %s; check Charge and Mult." % (mult, el)
    red = OV.GetParam('gui.red').hexadecimal
    return (f'<a target="{tip}" href=""><font size="-1" color="{red}">'
            f'<b>{el}: Mult. ?</b></font></a>')
  n_d = group - ox
  names = {"HS": "high spin", "LS": "low spin", "IS": "intermediate spin", "": ""}
  tip = "Assumes %s(%s), d%d, %s; %d unpaired electron%s" % (
    el, _ROMAN[ox], n_d, names[fit] or "one spin state", unpaired, "" if unpaired == 1 else "s")
  label = f"{el}({_ROMAN[ox]}) d{n_d}" + (f" {fit}" if fit else "")
  return _note_label(label, tip, _d_slots(n_d, unpaired))

def update_tsc_cell():
  return g_button("Update_TSC", "Update .tsc", "spy.NoSpherA2.launch() >> html.Update()",
                  hint="Generate new .tsc file with current settings")

def iterative_cells():
  """Iterative checkbox, then Update .tsc (one-off) or the cycle limit (iterative): two columns."""
  cells = [g_check("NoSpherA2_Iterative@refine", "Iterative",
                   "spy.nsa2_get_param('full_HAR')",
                   "spy.nsa2_set_param('full_HAR','True')>>html.Update()",
                   "spy.nsa2_set_param('full_HAR','False')>>html.Update()")]
  if nsa2_get_param('full_HAR') == True:
    cells.append(g_field("Cycles", _param_spin("NoSpherA2_Max_HAR_Cycles@refine", "Max_HAR_Cycles", 1, 100)))
  else:
    cells.append(update_tsc_cell())
  return cells

def relativistics_cell():
  # short label, the full name in its tooltip (TIPS)
  return _param_check("NoSpherA2_Relativistics@refine", "Rel.", "Relativistic")

def wfn_rows(relativistic=True, update=True, adv=None):
  """Basis, Adv. Basis, Method, Relativistic on one line (WFN_COLS); the
  per-element basis string below when Adv. Basis is ticked."""
  if adv is None:
    adv = nsa2_get_param('basis_adv') == True
  first = [basis_cell(),
           _param_check("NoSpherA2_baseset_adv@refine", "Adv. Basis", "basis_adv", update=True),
           method_cell()]
  if relativistic:
    first.append(relativistics_cell())
  rows = [first]
  if adv:
    rows.append([g_field("Elements", _param_text("NoSpherA2_Basis_Set_Extra@refine", "basis_adv_string", update=update), span=4)])
  return rows

def ptb_prerefine_cells():
  # pTB cycles before the selected QM source; the switch-over lives in CctbxLib/aaff.py.
  # Ticked means pTB runs on the next refinement: once done it shows unticked, and only a new tick repeats it.
  done = bool(str(nsa2_get_param('PTB_PREREFINE_DONE') or '').strip())
  armed = bool(nsa2_get_param('PTB_PREREFINE')) and not done
  cells = [g_check("NoSpherA2_ptb_prerefine@refine",
                   "pTB pre",
                   "true" if armed else "false",
                   "spy.nsa2_set_param('PTB_PREREFINE', True) >> spy.nsa2_set_param('PTB_PREREFINE_DONE', '') >> html.Update()",
                   "spy.nsa2_set_param('PTB_PREREFINE', False) >> html.Update()",
                   span=1,
                   # done: a dark green tick after the label
                   mark="<b><font color='$GetVar(gui.dark_green)'>\u2713</font></b>" if done else "")]
  if armed:
    cells.append(g_field("Cycles", _param_spin("NoSpherA2_ptb_prerefine_cycles@refine", "PTB_PREREFINE_CYCLES", 1, 100)))
  return cells

# the common rows

def wavefunction_row(rows, title="Wavefunction", cols=None):
  """The level of theory, a line of its own. The integration grid sits in the
  last row (integration_resources_row)."""
  return grid_row([g_group(title, rows, span=4, cols=cols)], "NoSpherA2_Wavefunction")

def integration_cell():
  return g_field("Grid", input_combo("NoSpherA2_becke_accuracy@refine", "'Low;Normal;High;Max'",
                                     "spy.nsa2_get_param('becke_accuracy')",
                                     "spy.nsa2_set_param('becke_accuracy', html.GetValue('~name~'))"))

def integration_resources_row(resource_rows=None):
  """The last row: the integration grid of NoSpherA2 | CPUs and memory of the job."""
  if resource_rows is None:
    resource_rows = [[cpu_cell(), memory_cell()]]
  return grid_row([g_group("Integration", [[integration_cell()]], span=1),
                   g_group("Resources", resource_rows, span=3)],
                  "NoSpherA2_Molecule_and_Resources", "resources", cols=INT_ROW_COLS)

def model_group():
  """H atoms of the model: anisotropic, AFIX removed (two tick boxes)."""
  return g_group("Model", [[_param_check("NoSpherA2_H_Aniso@refine", "H Aniso", "h_aniso"),
                            _param_check("NoSpherA2_Afix_remove@refine", "No Afix", "h_afix")]],
                 span=2)

def molecule_model_row(molecule_rows=None):
  """Charge and multiplicity of the molecule | the model (H atoms). The HAR row
  then comes without the model."""
  if molecule_rows is None:
    molecule_rows = [[charge_cell(), multiplicity_cell()]]
  note = spin_note()   # what Mult. means for the metal: beside it, else (BrokenSym there) a line below
  if note:
    if len(molecule_rows[0]) == 2:
      molecule_rows[0].append(g_raw(note))
    else:
      molecule_rows.append([g_empty(), g_raw(note, span=2)])
  return grid_row([g_group("Molecule", molecule_rows, span=3), model_group()],
                  "NoSpherA2_Molecule_and_Resources", cols=MOL_ROW_COLS)

def har_rows(ptb=False):
  """Iterative, then Cycles (iterative) or Update .tsc (one-off), then pTB pre;
  pTB's own cycles below while it is armed."""
  first = iterative_cells()
  rows = [first]
  if ptb:
    cells = ptb_prerefine_cells()
    first.append(cells[0])
    if len(cells) > 1:
      rows.append([g_empty(), cells[1]])
  return rows

def har_partitioning_row(ptb=False):
  """HAR | Partitioning on one line; RI-Fit brings more partitioning settings,
  then Partitioning gets a line of its own below HAR."""
  har = har_rows(ptb)
  part = partitioning_rows()
  if len(part) == 1 and len(part[0]) == 1:
    return grid_row([g_group("HAR", har, span=3), g_group("Partitioning", part, span=1)],
                    "NoSpherA2_Refinement", cols=HAR_ROW_COLS)
  return grid_row([g_group("HAR", har, span=4, cols=HAR_ROW_COLS[:3])], "NoSpherA2_Refinement") + \
         partitioning_scheme_line()

def refinement_row(iterative=True, ptb=False, model=True):
  """The HAR cycle (one-off .tsc or iterative, pTB first) | the model (H aniso, no AFIX)."""
  har = [iterative_cells() if iterative else [g_empty(), update_tsc_cell()]]
  if ptb:
    har.append(ptb_prerefine_cells())
  cells = [g_group("HAR", har, span=2 if model else 4)]
  if model:
    cells.append(model_group())
  return grid_row(cells, "NoSpherA2_Refinement")

def orca_scf_row(damping=False):
  cells = [g_field("Thresh.", _param_combo("NoSpherA2_ORCA_SCF_Conv@refine", SCF_THRESHOLDS, "ORCA_SCF_Conv")),
           g_field("Strategy", _param_combo("NoSpherA2_ORCA_SCF_Strategy@refine", SCF_STRATEGIES, "ORCA_SCF_Strategy"))]
  if damping:
    cells.append(_param_check("NoSpherA2_ORCA_damp@refine", "Damping", "ORCA_DAMP"))
  return grid_row([g_group("SCF Convergence", [cells])], "NoSpherA2_SCF")

def custom_solvent_cells():
  return [g_empty(),
          g_field("Epsilon", _param_text("NoSpherA2_ORCA_Solvation_Custom_epsilon@refine", "ORCA_Solvation_CPCM_epsilon")),
          g_field("Refr. n", _param_text("NoSpherA2_ORCA_Solvation_Custom_refractive@refine", "ORCA_Solvation_CPCM_refrac")),
          g_field("Probe r", _param_text("NoSpherA2_ORCA_Solvation_Custom_probe@refine", "ORCA_Solvation_CPCM_rsolv"))]

def orca_environment_row(embedding=False):
  """Solvation, or (new ORCA, ordered structure) the crystal embedding that replaces it."""
  embed = embedding and nsa2_get_param('ORCA_USE_CRYSTAL_QMMM')
  solvent = g_field("Solvent", _param_combo("NoSpherA2_ORCA_Solvation@refine", ORCA_SOLVENTS_CUSTOM, "ORCA_Solvation", update=True), span=2)
  first = []
  if embedding:
    embed_type = _param_combo("NoSpherA2_ORCA_embedding_type@refine", "Mol;Ion", "ORCA_CRYSTAL_QMMM_TYPE", update=True) if embed else ""
    first.append(g_check_field("NoSpherA2_ORCA_embedding@refine", "Embed",
                               "spy.nsa2_get_param('ORCA_USE_CRYSTAL_QMMM')",
                               "spy.nsa2_set_param('ORCA_USE_CRYSTAL_QMMM', True) >> html.Update()",
                               "spy.nsa2_set_param('ORCA_USE_CRYSTAL_QMMM', False) >> html.Update()",
                               embed_type))
  else:
    first.append(g_empty())
  rows = [first]
  if embed:
    first += [g_field("Radius", _param_text("NoSpherA2_ORCA_embedding_radius@refine", "ORCA_CRYSTAL_QMMM_RADIUS")),
              g_field("Conv.", _param_text("NoSpherA2_ORCA_convergence@refine", "ORCA_CRYSTAL_QMMM_CONV")),
              g_field("HF lay.", _param_spin("NoSpherA2_ORCA_HF_Layers@refine", "ORCA_CRYSTAL_QMMM_HF_LAYERS", 0, 100))]
    if nsa2_get_param('ORCA_CRYSTAL_QMMM_TYPE') == "Ion":
      rows.append([g_empty(), g_empty(), g_empty(),
                   g_field("ECP lay.", _param_spin("NoSpherA2_ORCA_ECP_Layers@refine", "ORCA_CRYSTAL_QMMM_ECP_LAYERS", 0, 100))])
  else:
    first.append(solvent)
    if nsa2_get_param('ORCA_Solvation') == "Custom":
      rows.append(custom_solvent_cells())
  return grid_row([g_group("Crystal Environment", rows)], "NoSpherA2_Environment")

def disorder_row():
  return grid_row([g_group("Disorder", [[g_field("Groups", _param_text("NoSpherA2_grouped_parts@refine", "Disorder_Groups"), span=4)]])],
                  "NoSpherA2_Disorder")

def disorder_groups_text():
  return disorder_row() if is_disordered() else ""

def wsl_distro_cell(span=2):
  return g_field("WSL", _param_combo("NoSpherA2_WSL_distro@refine", "spy.NoSpherA2.get_distro_list()", "distro"), span)

def partitioning_scheme_line():
  return grid_row([g_group("Partitioning", partitioning_rows())], "NoSpherA2_Partitioning")

def partitioning_rows():
  # TFVC and the charge-only restraints only with show_partitioning (guru mode), or when already chosen
  guru = OV.GetParam('user.NoSpherA2.show_partitioning') == True
  part = nsa2_get_param('NoSpherA2_Partition')
  schemes = "Hirshfeld;EMBIS;MBIS;RI-Fit;Becke" + (";TFVC" if guru or part == "TFVC" else "")
  rows = [[g_field("Scheme", _param_combo("NoSpherA2_partitioning_scheme@refine",
                                           "'%s'" % schemes, "NoSpherA2_Partition", update=True))]]
  if part == "RI-Fit":
    rows[0].append(g_field("Aux.", _param_combo("NoSpherA2_Aux_basis@refine",
                                                 "auto;combo_basis_fit;def2_universal_jkfit;def2_universal_jfit;def2_svp_rifit;hgbsp3_7;def2_qzvppd_rifit;tzvp_jkfit;cc-pvqz-jkfit",
                                                 "auxiliary_basis", update=True), span=2))
    restraint = nsa2_get_param('RI_restraint')
    tfvc = "TFVC;" if guru or restraint == "TFVC" else ""
    # Nuclear, Mulliken and Sanderson only restrain charges, NoSpherA2 ignores the order for them
    charges = ";Nuclear;Mulliken;Sanderson" if guru or restraint in ("Nuclear", "Mulliken", "Sanderson") else ""
    restrain = [g_field("Restrain", _param_combo("NoSpherA2_RI_restraint@refine",
                                                  "'Off;Hirshfeld;%sMBIS;EMBIS%s'" % (tfvc, charges),
                                                  "RI_restraint", update=True))]
    if restraint in ("Hirshfeld", "TFVC", "MBIS", "EMBIS"):
      restrain.append(g_field("Max l", _param_spin("NoSpherA2_RI_restraint_lmax@refine", "RI_restraint_lmax", 0, 8)))
    # hand olex2.refine the fitted densities instead of a form-factor table
    restrain.append(_param_check("NoSpherA2_use_tshb@refine", ".tshb", "use_tshb"))
    rows.append(restrain)
  return rows

def quick_buttons_row():
  return begin_new_line("NoSpherA2_Quick_Buttons") + make_quick_button_gui() + end_line()

# old-style helpers still used by the XCW block

def charge_spin():
  return labeled_spin("NoSpherA2_Charge@refine",
                      "Charge",
                      "spy.nsa2_get_param(\'charge\')",
                      "spy.nsa2_set_param(\'charge\',html.GetValue(\'~name~\'))",
                      width_label=11, width_spinbox=9, min_value=-1000, max_value=1000)

def multiplicity_spin():
  return labeled_spin("NoSpherA2_Multiplicity@refine",
                      "Multiplicity",
                      "spy.nsa2_get_param(\'multiplicity\')",
                      "spy.nsa2_set_param(\'multiplicity\',html.GetValue(\'~name~\'))",
                      width_label=14, width_spinbox=9, min_value=1, max_value=200)

# the per-program blocks

def make_hybrid_GUI(softwares_list_string, ptb=False):
  parts = OV.ListParts()
  if parts != None:
    parts = list(parts)
  if len(parts) <= 1:
    return grid_row([g_text("Hybrid is not possible with less than two parts!", span=4, bold=False)], "NoSpherA2_Hybrid")
  grid = g_field("Grid", input_combo("NoSpherA2_becke_accuracy@refine", "'Low;Normal;High;Max'",
                                     "spy.nsa2_get_param('becke_accuracy')",
                                     "spy.nsa2_set_param('becke_accuracy', html.GetValue('~name~'))"))
  t = grid_row([g_group("Integration", [[grid]], span=2), g_group("Resources", [[cpu_cell(), memory_cell()]], span=2)],
               "NoSpherA2_Molecule_and_Resources")
  t += refinement_row(ptb=ptb)
  t += partitioning_scheme_line()
  discamb = "  " + str(OV.GetParam('user.NoSpherA2.discamb_exe'))
  for i in parts:
    if i == 0:
      continue
    softwares_list = "Please Select" + str(softwares_list_string).replace("Hybrid;", "")
    rows = [[g_field("Program", input_combo("NoSpherA2_software_Part%d@refine" % (i + 1), softwares_list,
                                            "spy.nsa2_get_param('Hybrid.software_Part%d')" % i,
                                            "spy.nsa2_set_param('Hybrid.software_Part%d',html.GetValue('~name~'))>>html.Update()" % i),
                     span=2)]]
    selected_software = nsa2_get_param('Hybrid.software_Part%d' % i)
    if selected_software == discamb:
      rows.append([g_text("So far no further options for discambMATT", span=4, bold=False)])
    elif selected_software == "ELMOdb":
      # HAVE TO FINISH ELMO LATER
      rows.append([g_field("Basis", _param_combo("NoSpherA2_basis_Part%d@refine" % i, ELMO_BASIS_SETS, "Hybrid.basis_name_Part%d" % i))])
    else:
      rows.append([g_field("Basis", _param_combo("NoSpherA2_basis_Part%d@refine" % i, "spy.NoSpherA2.getBasisListStr()", "Hybrid.basis_name_Part%d" % i)),
                   g_field("Method", _param_combo("NoSpherA2_method_Part%d@refine" % i,
                                                  "spy.NoSpherA2.get_functional_list(spy.nsa2_get_param('Hybrid.software_Part%d'))" % i,
                                                  "Hybrid.method_Part%d" % i)),
                   _param_check("NoSpherA2_ORCA_Relativistics_PART%d@refine" % i, "Relativistic", "Hybrid.Relativistic_Part%d" % i)])
      rows.append([g_field("Charge", _param_spin("SET_CHARGE_PART%d@refine" % i, "Hybrid.charge_Part%d" % i, -1000, 1000)),
                   g_field("Mult.", _param_spin("SET_MULTIPLICITY_PART%d@refine" % i, "Hybrid.multiplicity_Part%d" % i, 1, 200))])
      if "ORCA" in selected_software:
        rows.append([g_field("SCF", _param_combo("NoSpherA2_ORCA_SCF_Conv_Part%d@refine" % i, SCF_THRESHOLDS, "Hybrid.ORCA_SCF_Conv_Part%d" % i)),
                     g_field("Strategy", _param_combo("NoSpherA2_ORCA_SCF_Strategy_Part%d@refine" % i, SCF_STRATEGIES, "Hybrid.ORCA_SCF_Strategy_Part%d" % i)),
                     g_field("Solvent", _param_combo("NoSpherA2_ORCA_Solvation@refine", ORCA_SOLVENTS, "ORCA_Solvation"), span=2)])
      elif "pySCF" in selected_software:
        rows.append([g_field("Damping", _param_combo("NoSpherA2_Hybrid_pySCF_Damping_Part%d@refine" % i, "'0.6;0.7;0.85;0.93'", "Hybrid.pySCF_Damping_Part%d" % i)),
                     g_field("Solvent", _param_combo("NoSpherA2_pyscf_Solvation@refine", PYSCF_SOLVENTS, "ORCA_Solvation"), span=3)])
    t += grid_row([g_group("Part %d" % i, rows, cols=4)], "NoSpherA2_Hybrid", str(i))
  return t

def make_xtb_GUI():
  t = wavefunction_row([[method_cell(), g_field("Temp./K", _param_text("NoSpherA2_xtb_temp@refine", "temperature"))]])
  t += molecule_model_row()
  t += har_partitioning_row()
  t += integration_resources_row()
  return t

def make_ptb_GUI():
  t = wavefunction_row([[_param_check("NoSpherA2_purification@refine", "Purify", "PTB_use_purify", update=True)]])
  t += molecule_model_row()
  t += disorder_groups_text()
  t += har_partitioning_row()
  t += integration_resources_row()
  return t

def make_SALTED_GUI():
  buttons = htmlTools.MakeHoverButton('toolbar-open', 'spy.NoSpherA2.appendDir(user.NoSpherA2.salted_models_list) >> html.Update()', 'on') + \
            "&nbsp;" + \
            htmlTools.MakeHoverButton('toolbar-delete', 'spy.NoSpherA2.removeDir(user.NoSpherA2.salted_models_list, html.GetValue(NoSpherA2_SALTED_model@refine)) >> html.Update()', 'on')
  t = grid_row([g_group("SALTED Model", [[g_field("Model", input_combo("NoSpherA2_SALTED_model@refine", "spy.NoSpherA2.get_SALTED_model_locations()", "spy.nsa2_get_param('selected_salted_model')",
                                            "spy.nsa2_set_param('selected_salted_model', html.GetValue('~name~')) >> spy.NoSpherA2.offer_salted_model()"), span=2),
                                          g_raw(buttons)]], span=3),
                g_group("Resources", [[cpu_cell()]], span=1)],
               "NoSpherA2_Wavefunction")
  t += refinement_row()
  return t

def make_Thakkar_GUI():
  return grid_row([g_group("Thakkar IAM", [[
                     g_field("Cations", _param_text("NoSpherA2_Thakkar_cations@refine", "Thakkar_Cations")),
                     g_field("Anions", _param_text("NoSpherA2_Thakkar_anions@refine", "Thakkar_Anions")),
                     g_empty(),
                     g_button("Update_Thakkar_Model", "Update Model", "spy.NoSpherA2.launch() >> html.Update()",
                              hint="Generate new Thakkar model with current settings")]])],
                  "NoSpherA2_Thakkar")

def make_ELMOdb_GUI():
  t = wavefunction_row([[g_field("Basis", _param_combo("NoSpherA2_basis@refine", ELMO_BASIS_SETS, "basis_name"))]])
  t += molecule_model_row()
  t += refinement_row(model=False)
  # ELMO specific options
  t += "<!-- #include ELMO_specific ../util/pyUtil/NoSpherA2/ELMO_specific.htm;help_ext=NoSpherA2 Extras;1; -->" + \
       partitioning_scheme_line()
  t += integration_resources_row()
  return t

def make_wfn_GUI():
  grid = g_field("Grid", input_combo("NoSpherA2_becke_accuracy@refine", "'Low;Normal;High;Max'",
                                     "spy.nsa2_get_param('becke_accuracy')",
                                     "spy.nsa2_set_param('becke_accuracy', html.GetValue('~name~'))"))
  return grid_row([g_group("Integration", [[grid]], span=2), g_group("Resources", [[cpu_cell(), memory_cell()]], span=2)],
                  "NoSpherA2_Molecule_and_Resources") + \
         refinement_row(iterative=False) + \
         partitioning_scheme_line()

def make_OCC_GUI(ptb=False):
  t = quick_buttons_row()
  t += wavefunction_row([[basis_cell(), method_cell()],
                         [g_field("DF Basis", _param_combo("NoSpherA2_OCC_DF_Basis@refine",
                                                           "'def2_universal_jkfit;cc-pvtz-jkfit;cc-pvqz-jkfit'",
                                                           "OCC_df_basis"), span=2)]])
  t += molecule_model_row()
  t += disorder_groups_text()
  t += har_partitioning_row(ptb=ptb)
  t += integration_resources_row()
  return t

def make_ORCA_GUI(new_ORCA = True, ptb=False):
  # Wfn_Job never embeds a disordered structure, and its Embed. switch is hidden there, so it must not hide Solvation
  disordered = is_disordered()
  t = quick_buttons_row()
  t += wavefunction_row(wfn_rows(), cols=WFN_COLS)
  molecule = [[charge_cell(), multiplicity_cell()]]
  # every disorder part gets its own wavefunction, each with the same spin flip
  if new_ORCA and nsa2_get_param('user.NoSpherA2.show_broken_sym'):
    molecule[0].append(_param_check("NoSpherA2_ORCA_use_brok_sym@refine", "BrokenSym", "ORCA_use_broken_sym", update=True))
    if nsa2_get_param('ORCA_use_broken_sym'):
      molecule.append([g_field("Atoms", _param_text("NoSpherA2_ORCA_brok_sym_atoms@refine", "ORCA_Broken_sym_atoms"), span=2),
                       g_field("Spin", _param_text("NoSpherA2_ORCA_brok_sym_spins@refine", "ORCA_Broken_sym_spin"))])
  t += molecule_model_row(molecule)
  t += orca_scf_row(damping=new_ORCA and not disordered)
  t += orca_environment_row(embedding=new_ORCA and not disordered)
  t += disorder_groups_text()
  t += har_partitioning_row(ptb=ptb)
  t += integration_resources_row()
  return t

def make_tonto_GUI():
  t = wavefunction_row([[basis_cell(), method_cell(), relativistics_cell()]])
  t += molecule_model_row()
  t += grid_row([g_group("SCF Convergence", [[g_field("DIIS", _param_combo("NoSpherA2_tonto_DIIS@refine", "'0.1;0.01;0.001;0.0001;0.00001'", "DIIS"))]], span=1),
                 g_group("Crystal Environment", [[g_field("Cluster r", _param_text("NoSpherA2_tonto_cluster_radius@refine", "cluster_radius")),
                                                  _param_check("NoSpherA2_tonto_cluster_grow@refine", "Complete Cluster", "cluster_grow", span=2)]], span=3)],
                "NoSpherA2_Environment")
  t += har_partitioning_row()
  t += integration_resources_row()
  return t

def make_frag_HAR_GUI():
  t = quick_buttons_row()
  t += wavefunction_row(wfn_rows(update=False, adv=OV.GetParam('user.NoSpherA2.basis_adv') == True), cols=WFN_COLS)
  t += molecule_model_row()
  t += orca_scf_row()
  t += orca_environment_row()
  t += grid_row([g_group("Fragments", [[
                   g_field("Rad. tol.", _param_text("NoSpherA2_frag_HAR_radius_tol@refine", "frag_HAR.radius_tolerance")),
                   _param_check("NoSpherA2_frag_HAR_test@refine", "Test Frags.", "frag_HAR.H_test"),
                   _param_check("NoSpherA2_frag_HAR_H_Box_Ex@refine", "H-bond", "frag_HAR.H_box_ex"),
                   _param_check("NoSpherA2_frag_HAR_min_H_bond@refine", "Min. H-bond", "frag_HAR.min_H_bond")]])],
                "NoSpherA2_Fragments")
  t += har_partitioning_row()
  t += integration_resources_row()
  return t

def make_pySCF_GUI(ptb=False):
  t = wavefunction_row([[basis_cell(), method_cell()]])
  t += molecule_model_row()
  t += grid_row([g_group("SCF Convergence", [[g_field("Damping", _param_combo("NoSpherA2_Hybrid_pySCF_Damping@refine", "'0.6;0.7;0.85;0.93'", "pySCF_Damping"))]], span=1),
                 g_group("Crystal Environment", [[g_field("Solvent", _param_combo("NoSpherA2_ORCA_Solvation@refine", PYSCF_SOLVENTS, "ORCA_Solvation"), span=3)]], span=3)],
                "NoSpherA2_Environment")
  t += disorder_groups_text()
  t += har_partitioning_row(ptb=ptb)
  t += integration_resources_row([[cpu_cell(), memory_cell()], [wsl_distro_cell()]])
  return t

def make_discambMATT_GUI():
  return refinement_row() + disorder_groups_text()

def make_xHARPY_GUI():
  k_boxes = "".join(
    "<td width='33%'>" + textbox("NoSpherA2_xHARPY_k_points%d" % k, "spy.nsa2_get_param('xharpy.k_points%d')" % k,
                                 "spy.nsa2_set_param('xharpy.k_points%d', html.GetValue('~name~'))" % k) + "</td>"
    for k in (1, 2, 3))
  k_table = f"<table border='0' width='100%' cellpadding='0' cellspacing='1'><tr>{k_boxes}</tr></table>"
  t = wavefunction_row([[method_cell(),
                         g_field("Spacing", textbox("NoSpherA2_xHARPY_grid_spacing", "spy.nsa2_get_param('xharpy.grid_spacing')",
                                                    "spy.nsa2_set_param('xharpy.grid_spacing', html.GetValue('~name~'))"))],
                        [g_field("k-points", k_table, span=2),
                         g_check("NoSpherA2_xHARPY_center_gamma", "Center Gamma",
                                 "spy.nsa2_get_param('xharpy.k_points_centre_gamma')",
                                 "spy.nsa2_set_param('xharpy.k_points_centre_gamma', True)",
                                 "spy.nsa2_set_param('xharpy.k_points_centre_gamma', False)", span=2)]],
                       title="Periodic Wavefunction")
  t += grid_row([g_group("Resources", [[wsl_distro_cell(), cpu_cell(), memory_cell()]])], "NoSpherA2_Molecule_and_Resources")
  t += refinement_row(iterative=False, model=False)
  return t


def make_CE_GUI():
  if OV.GetParam('user.NoSpherA2.show_CE') != True:
    return ""
  from crystal_energies import crystal_energies_status
  t = begin_new_line("CrystalEnergies") + \
    "<td width='13%' align='left'><b>Energies</b></td>" + \
    labeled_text("NoSpherA2_CE_cutoff@refine",
                 "Cutoff/&Aring;",
                 "spy.nsa2_get_param('CE_cutoff')",
                 "spy.nsa2_set_param('CE_cutoff', html.GetValue('~name~'))",
                 width_label=9, width_textbox=7) + \
    labeled_combo("NoSpherA2_CE_model@refine",
                  "Model",
                  "spy.NoSpherA2.get_SALTED_model_locations()",
                  "spy.nsa2_get_param('selected_salted_model')",
                  "spy.nsa2_set_param('selected_salted_model', html.GetValue('~name~'))",
                  width_label=7, width_combo=20) + \
    button("NoSpherA2_CE_calc", "Calculate", "spy.NoSpherA2.crystal_energies_calculate()", width=13,
           hint="Predict every molecule with the SALTED model in the background and draw the pair energies as rods; cached until an atom moves") + \
    button("NoSpherA2_CE_recalc", "Redo", "spy.NoSpherA2.crystal_energies_recalculate()", width=8,
           hint="Discard the cached energies of this geometry and calculate again") + \
    button("NoSpherA2_CE_clear", "Clear", "spy.NoSpherA2.crystal_energies_clear() >> html.Update()", width=8,
           hint="Remove the rods") + \
    f"<td width='15%' align='center'><i>{crystal_energies_status()}</i></td>" + \
  end_line() + \
  begin_new_line("CrystalEnergies", scope="2") + \
    "<td width='13%' align='left'><b>Framework</b></td>" + \
    labeled_combo("NoSpherA2_CE_kind@refine",
                  "Kind",
                  "total;elst;pol;disp;rep;xc",
                  "spy.nsa2_get_param('CE_kind')",
                  "spy.nsa2_set_param('CE_kind', html.GetValue('~name~')) >> spy.NoSpherA2.crystal_energies_redraw()",
                  width_label=6, width_combo=11) + \
    labeled_combo("NoSpherA2_CE_pair@refine",
                  "Pair",
                  "spy.NoSpherA2.crystal_energies_pairs()",
                  "spy.nsa2_get_param('CE_pair')",
                  "spy.nsa2_set_param('CE_pair', html.GetValue('~name~')) >> spy.NoSpherA2.crystal_energies_redraw()",
                  width_label=6, width_combo=14) + \
    button("NoSpherA2_CE_visible", "Molecules on screen", "spy.NoSpherA2.crystal_energies_draw()", width=25,
           hint="Rods of the selected energy kind for every contact of the molecules on screen (all cached pairs, or the one chosen); one colour per kind, radius proportional to the energy, repulsive pale") + \
    button("NoSpherA2_CE_block", "Framework 3x3x3", "spy.NoSpherA2.crystal_energies_framework()", width=25,
           hint="The energy framework of the 3x3x3 block of cells around the origin cell") + \
  end_line()
  return t


def _xcw_text(name, label, key, width_label, width_textbox):
  return labeled_text(f"NoSpherA2_XCW_{name}@refine", label,
                      f"spy.nsa2_get_param('XCW.{key}')",
                      f"spy.nsa2_set_param('XCW.{key}', html.GetValue('~name~'))",
                      width_label=width_label, width_textbox=width_textbox)

def _xcw_checkbox(name, label, key, width):
  return labeled_checkbox(f"NoSpherA2_XCW_{name}@refine", label,
                          f"spy.nsa2_get_param('XCW.{key}')",
                          f"spy.nsa2_set_param('XCW.{key}', True)",
                          f"spy.nsa2_set_param('XCW.{key}', False)",
                          width=width)

def _xcw_combo(name, label, key, items, width_label, width_combo, update=False):
  onchange = f"spy.nsa2_set_param('XCW.{key}', html.GetValue('~name~'))"
  if update:
    onchange += " >> html.Update()"
  return labeled_combo(f"NoSpherA2_XCW_{name}@refine", label, items,
                       f"spy.nsa2_get_param('XCW.{key}')", onchange,
                       width_label=width_label, width_combo=width_combo)

def make_XCW_GUI():
  """The X-ray constrained wavefunction block. Experimental: shown only with
  user.NoSpherA2.show_XCW, see xcw.py for what the buttons run."""
  if OV.GetParam('user.NoSpherA2.show_XCW') != True:
    return ""
  from xcw import xcw_status, xcw_tscb_list
  basis_items = ("spy.NoSpherA2.xcw_basis_list()" if nsa2_get_param('XCW.basis_adv') == True
                 else "spy.NoSpherA2.getBasisListStr()")
  # label widths: about 1.3 % per character keeps every label on one line
  # basis and reference: the settings-file keywords basis_set, df_basis, rhf/uhf
  t = begin_new_line("NoSpherA2_XCW", "1") + \
      _xcw_combo("basis", "Basis Set", "basis_name", basis_items, 13, 24) + \
      _xcw_text("df_basis", "DF Basis", "df_basis", 13, 16) + \
      _xcw_combo("reference", "Reference", "reference", "rhf;uhf", 14, 12) + \
      end_line()
  t += begin_new_line("NoSpherA2_XCW", "basis") + \
       labeled_checkbox("NoSpherA2_XCW_basis_adv@refine", "Adv. Basis",
                        "spy.nsa2_get_param('XCW.basis_adv')",
                        "spy.nsa2_set_param('XCW.basis_adv', True) >> html.Update()",
                        "spy.nsa2_set_param('XCW.basis_adv', False) >> html.Update()",
                        width=17)
  if nsa2_get_param('XCW.basis_adv') == True:
    t += _xcw_text("basis_adv_string", "Element / BSE Basis", "basis_adv_string", 25, 50)
  t += end_line()
  if nsa2_get_param('XCW.basis_adv') == True:
    t += begin_new_line("NoSpherA2_XCW", "basis-note") + \
         "<td><i>Basis functions only: non-relativistic SCF, no DKH2 Hamiltonian.</i></td>" + \
         end_line()
  # fit target (f/f2, weighted) and the electron count
  t += begin_new_line("NoSpherA2_XCW", "2") + \
       _xcw_combo("target", "Target", "target", "F;F2", 10, 10) + \
       _xcw_checkbox("weighted", "Weighted", "weighted", 13) + \
       charge_spin() + \
       multiplicity_spin() + \
       "<td width='23%'></td>" + \
       end_line()
  # the lambda scan: start, step_size, end; the parameter count of the chi-square comes from the model
  t += begin_new_line("NoSpherA2_XCW", "3") + \
       _xcw_text("start", "&lambda; Start", "start", 12, 14) + \
       _xcw_text("step", "Step", "step_size", 8, 14) + \
       _xcw_text("end", "End", "end", 7, 14) + \
       _xcw_combo("weight", "Weight", "weight", "sigma;shelx;shelx_opt;unit;stl;chebyshev_opt;robust;refinement", 10, 21) + \
       end_line()
  # SCF presets
  t += begin_new_line("NoSpherA2_XCW", "4") + \
       _xcw_combo("scf", "SCF", "scf_preset", "sloppy;normal;tight;very_tight", 7, 19) + \
       _xcw_combo("conv", "Convergence", "conv_preset", "slow_conv;normal_conv;fast_conv", 17, 22) + \
       _xcw_text("max_iter", "Max Iter", "max_iter", 13, 10) + \
       end_line()
  # resources
  t += begin_new_line("NoSpherA2_XCW", "5") + \
       labeled_combo("NoSpherA2_XCW_cpus@refine", "CPUs", "spy.NoSpherA2.getCPUListStr()",
                     "spy.nsa2_get_param('ncpus')",
                     "spy.nsa2_set_param('ncpus', html.GetValue('~name~'))",
                     width_label=8, width_combo=10) + \
       labeled_text("NoSpherA2_XCW_mem@refine", "Mem(Gb)",
                    "spy.nsa2_get_param('mem')",
                    "spy.nsa2_set_param('mem', html.GetValue('~name~'))",
                    width_label=12, width_textbox=12) + \
       _xcw_checkbox("use_gpu", "GPU", "use_gpu", 8) + \
       _xcw_text("i_tensor_mb", "I Tensor MB", "i_tensor_mb", 16, 12) + \
       "<td width='21%'></td>" + \
       end_line()
  # run options: the -xcw_* command line flags
  t += begin_new_line("NoSpherA2_XCW", "6") + \
       _xcw_checkbox("gaussian_halt", "Gaussian Halt", "gaussian_halt", 19) + \
       _xcw_checkbox("incremental", "Incremental", "incremental", 17) + \
       _xcw_checkbox("extrapolate", "Extrapolate", "extrapolate", 17) + \
       _xcw_checkbox("tshb", ".tshb", "tshb", 12) + \
       _xcw_combo("partition", "Partition", "partition", "hirshfeld;becke;tfvc;mbis;embis;ri", 14, 18) + \
       end_line()
  t += begin_new_line("NoSpherA2_XCW", "7") + \
       _xcw_text("strong_cutoff", "Strong I/&sigma;", "strong_cutoff", 15, 12) + \
       _xcw_text("int_precision", "Int. Precision", "int_precision", 19, 12) + \
       "<td width='42%'></td>" + \
       end_line()
  # free text appended to the settings file, for keywords the GUI has no control for
  t += begin_new_line("NoSpherA2_XCW", "8") + \
       _xcw_text("extra", "Extra Settings", "extra_settings", 19, 75) + \
       end_line()
  # action row: run, stop, status and the table picker of the last run
  t += begin_new_line("NoSpherA2_XCW", "9") + \
       button("NoSpherA2_XCW_run", "Run XCW", "spy.NoSpherA2.xcw_run() >> html.Update()", width=12,
              hint="Write the settings file and start NoSpherA2 -do_XCW in the background") + \
       button("NoSpherA2_XCW_stop", "Stop", "spy.NoSpherA2.xcw_stop() >> html.Update()", width=8,
              hint="Kill the running XCW job") + \
       f"<td width='34%' align='left'><i>{xcw_status()}</i></td>"
  tscbs = xcw_tscb_list()
  if tscbs:
    t += _xcw_combo("tscb", "Table", "selected_tscb", tscbs, 8, 24) + \
         button("NoSpherA2_XCW_use", "Use", "spy.NoSpherA2.xcw_use_tscb() >> html.Update()", width=8,
                hint="Copy the chosen NA2_<lambda>.tscb/.tshb next to the structure and make it the tsc source")
  else:
    t += "<td width='40%'></td>"
  t += end_line()
  return t


# ---------------------------------------------------------------------------
# Summary of a table chosen as the source: what it was made with, read from
# the NSA2_<param>: lines nsa2_settings_header wrote into its header. Laid out
# like the Options panel of a generator, with values instead of controls.
# ---------------------------------------------------------------------------

def _esc(value):
  return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def _yes_no(value):
  v = str(value).strip().lower()
  if v in ('true', '1', 'yes'):
    return "Yes"
  if v in ('false', '0', 'no'):
    return "No"
  return str(value)

def _space_group(hall):
  try:
    from cctbx import sgtbx
    return str(sgtbx.space_group_info(symbol="Hall: " + hall))
  except Exception:
    return hall  # an odd Hall symbol is still worth showing as it is

def _relativistic(rec, suffix=""):
  if _yes_no(rec.get('RELATIVISTIC' + suffix, '')) != "Yes":
    return "Off"
  return rec.get('ORCA_RELATIVISTIC') or "On"

def _value_rows(pairs, columns=4):
  """rows of g_field cells for the (label, value) pairs that have a value;
  values are text, except those given as ('html', ...) tuples"""
  cells = []
  for label, value in pairs:
    if isinstance(value, tuple):
      cells.append(g_field(label, value[1]))
    elif str(value).strip():
      cells.append(g_field(label, _esc(value)))
  return [cells[i:i + columns] for i in range(0, len(cells), columns)]

def _model_differences(rec, current):
  """what of the model the table was made for differs from the current one"""
  differ = []
  for key, name in (('CELL', "cell"), ('HALL', "space group"), ('WAVELENGTH', "wavelength"),
                    ('HKL_SHA256', "reflections")):
    then, now = str(rec.get(key, '')).strip(), str(current.get(key.lower(), '')).strip()
    if then and now and then != now:
      differ.append(name)
  from utilities import nsa2_hydrogen_model_difference
  if nsa2_hydrogen_model_difference(rec.get('H_MODEL'), current.get('h_model')):
    differ.append("hydrogen model")
  return differ

def make_tsc_summary_GUI(rec, file_name, repeat_source=None, why_not=""):
  """The settings a table was made with (rec: its NSA2_ header, keys upper-cased)
  and a button that sets them up again for a new calculation."""
  from utilities import nsa2_model_fingerprint
  help_label = "NoSpherA2_Extras"
  def box(*args, **kw):   # text only: rows as high as the text
    return g_group(*args, compact=True, **kw)
  if not rec:
    return grid_row([g_text("%s carries no record of the settings it was made with "
                            "(made outside Olex2, or by an older version)." % _esc(file_name),
                            span=4, bold=False)], help_label)

  # only what its own generator used: the header records every GUI setting
  try:
    from NoSpherA2.calc_log import foreign_keys
    rec = dict((k, v) for k, v in rec.items() if k not in foreign_keys(rec))
  except Exception as error:
    print("Note: could not tell which settings belong to %s (%s)." % (file_name, error))
  origin = rec.get('ORIGIN') or rec.get('SOURCE') or "?"
  if rec.get('ORCA_VERSION') and rec['ORCA_VERSION'] not in origin:
    origin = "%s %s" % (origin, rec['ORCA_VERSION'])
  date = rec.get('DATE', '')
  if len(date) == 19:  # 2026-11-12_10-11-12
    date = "%s %s" % (date[:10], date[11:16].replace('-', ':'))
  hybrid = str(rec.get('SOURCE', '')).strip() == "Hybrid"
  grid = rec.get('BECKE_ACCURACY', '')
  wfn = [] if hybrid else _value_rows([("Basis", rec.get('BASIS_NAME', '')),
                                       ("Method", rec.get('METHOD', '')),
                                       ("Relat.", _relativistic(rec) if 'RELATIVISTIC' in rec else ''),
                                       ("Model", rec.get('SELECTED_SALTED_MODEL', ''))], 3)
  calculation = [g_field("Program", _esc(origin), span=2 if wfn or not grid else 1),
                 g_field("Date", _esc(date), span=2)]
  if grid and not wfn:   # no Wavefunction box for the grid to sit beside
    calculation.append(g_field("Grid", _esc(grid)))
  t = grid_row([box("Calculation", [calculation])], help_label)
  if wfn:
    cells = [box("Wavefunction", wfn, span=3 if grid else 4)]
    if grid:
      cells.append(box("Integration", [[g_field("Grid", _esc(grid))]], span=1))
    t += grid_row(cells, help_label)

  if hybrid:
    parts = sorted(set(int(k.rsplit('_PART', 1)[1]) for k in rec
                       if k.startswith('HYBRID.') and k.rsplit('_PART', 1)[1].isdigit()))
    for part in parts:
      def p(key):
        return rec.get('HYBRID.%s_PART%d' % (key, part), '')
      rows = _value_rows([("Program", p('SOFTWARE')), ("Method", p('METHOD')), ("Basis", p('BASIS_NAME')),
                          ("Charge", p('CHARGE')), ("Mult.", p('MULTIPLICITY')),
                          ("Relat.", _relativistic(rec, '_PART%d' % part) if p('RELATIVISTIC') else '')], 3)
      if rows:
        t += grid_row([box("PART %d" % part, rows)], "NoSpherA2_Hybrid")

  molecule = [] if hybrid else _value_rows([("Charge", rec.get('CHARGE', '')),
                                            ("Mult.", rec.get('MULTIPLICITY', ''))], 2)
  if molecule and str(rec.get('MULTIPLICITY', '')).strip():
    note = spin_note(rec['MULTIPLICITY'])   # the metal in the current model
    if note:
      molecule.append([g_raw(note, span=2)])
  scf = _value_rows([("Thresh.", rec.get('ORCA_SCF_CONV', '')),
                     ("Strategy", rec.get('ORCA_SCF_STRATEGY', '')),
                     ("Damping", rec.get('PYSCF_DAMPING', '')),
                     ("DIIS", rec.get('DIIS', ''))], 2)
  partitioning = _value_rows([("Scheme", rec.get('NOSPHERA2_PARTITION', '')),
                              ("Restrain", '' if rec.get('RI_RESTRAINT') == 'Off' else rec.get('RI_RESTRAINT', '')),
                              ("XCW", rec.get('XCW.PARTITION', '')),
                              ("XCW tshb", _yes_no(rec['XCW.TSHB']) if rec.get('XCW.TSHB') else '')], 2)
  if rec.get('PTB_PREREFINE_DONE'):
    partitioning.append([g_text("pTB pre-refinement was run before this table", span=2, bold=False)])
  cells = []
  if molecule:
    cells.append(box("Molecule", molecule, span=2))
  if scf:
    cells.append(box("SCF Convergence", scf, span=2))
  elif partitioning:   # no SCF box: Partitioning takes its place
    cells.append(box("Partitioning", partitioning, span=2 if molecule else 4))
    partitioning = []
  if cells:
    t += grid_row(cells, help_label)

  env = []
  if _yes_no(rec.get('ORCA_USE_CRYSTAL_QMMM', '')) == "Yes":
    env.append(("Embed.", ('html', "%s, %s&nbsp;&Aring;" % (_esc(rec.get('ORCA_CRYSTAL_QMMM_TYPE', '?')),
                                                             _esc(rec.get('ORCA_CRYSTAL_QMMM_RADIUS', '?'))))))
  elif rec.get('ORCA_SOLVATION'):
    env.append(("Solvent", rec['ORCA_SOLVATION']))
  if rec.get('CLUSTER_RADIUS', '') not in ('', '0', '0.0'):
    env.append(("Cluster", ('html', "%s&nbsp;&Aring;" % _esc(rec['CLUSTER_RADIUS']))))
    env.append(("Grow", _yes_no(rec.get('CLUSTER_GROW', ''))))
  env += [("Cations", rec.get('THAKKAR_CATIONS', '')), ("Anions", rec.get('THAKKAR_ANIONS', ''))]
  env = _value_rows(env)
  if env:
    t += grid_row([box("Crystal Environment", env)], help_label)

  if partitioning:
    t += grid_row([box("Partitioning", partitioning)], help_label)

  model = []
  if rec.get('CELL'):
    model.append([g_field("Cell", _esc(rec['CELL']), span=4)])
  model += _value_rows([("Sp. grp", _space_group(rec['HALL']) if rec.get('HALL') else ''),
                        ("Lambda", rec.get('WAVELENGTH', '')),
                        ("HKL", rec.get('HKL', ''))], 3)
  if rec.get('H_MODEL'):
    model.append([g_field("H", _esc(rec['H_MODEL']), span=4)])
  if any(rec.get(k) for k in ('CELL', 'HALL', 'WAVELENGTH', 'HKL_SHA256', 'H_MODEL')):
    differ = _model_differences(rec, nsa2_model_fingerprint())
    if differ:
      status = "<b>Differs from the current model: %s.</b> The table may not fit this structure." % ", ".join(differ)
    else:
      status = "Matches the current model."
    model.append([g_raw(status, span=4)])
  if model:
    t += grid_row([box("Computed For", model)], help_label)

  if repeat_source:
    t += grid_row([g_button("NoSpherA2_setup_repeat@refine", "Setup Repeat Run",
                            "spy.NoSpherA2.setup_repeat_run()", span=2,
                            hint="Select %s with these settings for a new calculation" % _esc(repeat_source)),
                   g_text("with %s" % _esc(repeat_source), span=2, bold=False)], help_label)
  elif why_not:
    t += grid_row([g_text(_esc(why_not), span=4, bold=False)], help_label)
  return t
