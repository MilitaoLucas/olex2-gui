"""A radial falloff shared by f' and f'', refined with the structure.

f' and f'' are stored per atom as constants and enter Fc unchanged at every
scattering angle, while f0 decays. The resonant scattering comes from core
electrons of finite extent, so it decays too, and with the same shape for both
parts since they come from the same oscillator strengths. This gives them one:

    f'_eff  = fp  R_g
    f''_eff = fdp R_g
    R_g     = 1 + c_{g,1} u + c_{g,2} u^2 + ...

where u is 1 - cos(2 theta) by default, or sin(theta)/lambda. The two are not
merely different units: cos(2 theta) = 1 - 2 lambda^2 s^2, so a polynomial in
the first is exactly a polynomial of the same degree in s^2 -- the even powers
of s and only those -- whereas powers of s span the odd ones too, and those are
not polynomials in cos(2 theta) at all. Choosing cos(2 theta) restricts the
model to what the physics asks for; it does not merely rewrite it.

The coefficients start at zero, where R is 1 and nothing has changed, and refine
as ordinary least-squares parameters alongside f' and f'' themselves. g is a
group: one per element, or one per atom.

There is no constant term. It would be exactly degenerate with f' and f'':
scaling f' by a constant is changing f'. Both choices of u vanish at theta = 0,
so R(0) = 1 and the tabulated values stand untouched at forward scattering,
which is where they are by definition right.

A caveat worth stating plainly, since the numbers this produces will end up in
a paper: f' and f'' are dominated by core electrons and are genuinely close to
constant in s. One empirical function shared by both is a phenomenological
correction, not a physical model of dispersion.

Macros, all under the disprad namespace, which python plugins reach through
spy:

    spy.disprad.setup elements=Br,I n=2
    spy.disprad.setup atoms=Pd1 n=3
    spy.disprad.print_current
    spy.disprad.remove

C.f. cctbx/xray/dispersion_radial.h for the refinement machinery.
"""
import json
import hashlib
import os

import olex
import olx
import gui

from cctbx import xray
from cctbx.array_family import flex

from olexFunctions import OV
from PluginTools import PluginTools as PT

if OV.HasGUI():
  get_template = gui.tools.TemplateProvider.get_template

try:
  p_path = os.path.dirname(os.path.abspath(__file__))
except Exception:
  p_path = os.path.dirname(os.path.abspath("__file__"))

p_name = "DispRadial"
p_htm = "DispRadial"
p_img = [("DispRadial", 'h1')]
p_scope = "DispRadial"

MAX_TERMS = 4


def _split(text):
  """Element symbols or atom labels, however the macro argument spelt them."""
  if not text:
    return []
  return [t for t in text.replace(',', ' ').split() if t]


_ALIASES = {'element': 'elements', 'atom': 'atoms', 'groups': 'group'}


def _bare_is_atom(token):
  """Where a bare token belongs: "Sn" is an element, "Sn1" is an atom label."""
  return 'atoms' if any(c.isdigit() for c in token) else 'elements'


def _named(args, given, bare=None):
  """Fold dash-less "name=value" parameters into the keyword arguments.

  Olex2 only turns a token into a macro option if it starts with a dash, so
  "disprad.setup elements=Pd n=2" reaches the macro as two positional
  parameters and silently lands in the first two slots of the signature -- the
  Pd goes to elements and the n=2 to atoms, and the macro then complains about
  being given both. Everyone types it without the dash, so take it that way.

  `bare` decides which option a token carrying no '=' at all belongs to, so
  that "disprad.setup Sn" and "disprad.setup Sn Pd" work; without it such a
  token is an error. Singular option names are accepted as well as plural.
  """
  named = dict(given)
  for a in args:
    a = a.decode() if isinstance(a, bytes) else str(a)
    name, sep, value = a.partition('=')
    if not sep:
      if bare is None:
        raise ValueError("DispRadial: '%s' is not name=value" % a)
      name, value = bare(a.strip()), a.strip()
      if named.get(name):  # "disprad.setup Sn Pd" is one list, not two options
        value = '%s,%s' % (named[name], value)
    name = name.strip().lower()  # every option here is lower case
    named[_ALIASES.get(name, name)] = value.strip()
  return named


def _has_anomalous_scattering(sc):
  """Whether this scatterer can contribute a gradient at all.

  An atom with f' = f'' = 0 leaves dR/dc multiplied by zero, so a group made
  only of those has an identically zero column and would make the normal matrix
  singular. use_fp_fdp is tested as well because the spherical and the tabulated
  structure factor paths honour it differently, and a group has to mean the same
  thing on both.
  """
  return sc.flags.use_fp_fdp() and (sc.fp != 0 or sc.fdp != 0)


def _assign_groups(xray_structure, mode, selection, log=True):
  """scatterer -> group index, -1 for the ones left alone.

  Returns (groups, n_groups, names), names labelling each group for reporting.
  """
  scatterers = xray_structure.scatterers()
  groups = flex.int(scatterers.size(), -1)
  wanted = set(s.upper() for s in selection)
  names = []
  by_key = {}
  skipped_no_anomalous = []
  skipped_not_selected = 0

  for i, sc in enumerate(scatterers):
    if mode == 'atom':
      key = sc.label
    else:
      key = sc.scattering_type
    if wanted and key.upper() not in wanted:
      skipped_not_selected += 1
      continue
    if not _has_anomalous_scattering(sc):
      skipped_no_anomalous.append(sc.label)
      continue
    if key not in by_key:
      by_key[key] = len(names)
      names.append(key)
    groups[i] = by_key[key]

  if log and skipped_no_anomalous:
    print("DispRadial: no f' or f'' on %s, left out -- a group of those alone"
          " would have no gradient at all"
          % ', '.join(skipped_no_anomalous[:12])
          + (' ...' if len(skipped_no_anomalous) > 12 else ''))
  if log and wanted:
    missing = wanted - set(n.upper() for n in names)
    if missing:
      print("DispRadial: nothing selected by %s" % ', '.join(sorted(missing)))
  return groups, len(names), names


def _stored_coefficients():
  """Whatever is in the phil, or an empty list if it is unusable."""
  try:
    values = json.loads(OV.GetParam('snum.DispRadial.coefficients', '') or '[]')
    return [float(c) for c in values]
  except (ValueError, TypeError):
    return []


def coefficient_label(dc, i):
  """Which coefficient parameter `i` of `dc` is, for a shift report.

  The coefficients are independent scalars, so they are not in the block of the
  Jacobian that carries the per-scatterer annotations and nothing else names
  them. Without a name of their own a shift on one is reported as a shift on
  whatever the annotations happen to run out at.
  """
  n = int(getattr(dc, 'n_terms', 0)) or 1
  names = list(getattr(dc, 'group_names', None) or [])
  g, k = divmod(int(i), n)
  return 'DISP.%s.c%i' % (names[g] if g < len(names) else 'g%i' % (g + 1), k + 1)


def refined_coefficients(dc=None):
  """(labels, coefficients, s.u.) as the last refinement left them.

  Read from the phil rather than from the reparametrisation, so that a caller
  watching the coefficients move across a refinement -- the HAR loop's
  convergence test -- can ask both before and after, when there is no
  reparametrisation to ask. `dc` only supplies the group names; without it the
  groups are numbered. The s.u. come back empty unless there is one per
  coefficient, since a partial list cannot be matched up.
  """
  coefficients = _stored_coefficients()
  try:
    esds = [float(e) for e in
            json.loads(OV.GetParam('snum.DispRadial.esds', '') or '[]')]
  except (ValueError, TypeError):
    esds = []
  if len(esds) != len(coefficients):
    esds = []
  if dc is None:
    dc = _PhilOnly(int(OV.GetParam('snum.DispRadial.n_terms', 2)))
  return ([coefficient_label(dc, i) for i in range(len(coefficients))],
          coefficients, esds)


class _PhilOnly(object):
  """Enough of a correction to name its coefficients, from the phil alone."""
  group_names = None

  def __init__(self, n_terms):
    self.n_terms = n_terms


def _wavelength():
  """The radiation, which the cos(2 theta) basis is a function of."""
  try:
    return float(olx.xf.exptl.Radiation())
  except Exception:
    return 0.


def _hash(xray_structure, mode, selection, n_terms, basis, wavelength):
  """What the stored coefficients were refined for.

  Reusing them after the model has changed underneath would warm-start the
  refinement from somewhere that no longer means anything. The basis and the
  wavelength are in here because a coefficient of s^k and a coefficient of
  (1 - cos 2theta)^k are different numbers for the same curve.
  """
  h = hashlib.md5()
  h.update(mode.encode())
  h.update(','.join(sorted(s.upper() for s in selection)).encode())
  h.update(str(n_terms).encode())
  h.update(basis.encode())
  h.update(('%.6f' % wavelength).encode())
  for sc in xray_structure.scatterers():
    h.update(("%s|%s|%.6f|%.6f;"
              % (sc.label, sc.scattering_type, sc.fp, sc.fdp)).encode())
  return h.hexdigest()


"""Table mode: f' + i f'' as a fixed function of the scattering angle.

A .dispang file (V2/disp_table.py) holds, per element, the polarisation-folded
effective value f_eff(2theta) of a calculation that resolves the two channels,
and its forward value iso. f' and f'' of every scatterer of a tabulated element
are set to iso and the correction multiplies them by the complex ratio
R(u) = f_eff/iso, u = 1 - cos(2theta), so that Fc carries f0 + f_eff(2theta).
Nothing is refined: the table is a model held fixed, and refining f' or f'' of
an atom under it is refused.
"""
TABLE_POINTS = 2001  # u in [0, 2], du = 0.001: linear interpolation error < 1e-7


def table_path():
  """table_file, or <structure>.dispang beside the .ins; relative to it."""
  if OV.GetParam('snum.DispRadial.table_cache', False):
    return cache_path(_wavelength(), _tc_mode())
  name = str(OV.GetParam('snum.DispRadial.table_file', '') or '')
  if not name:
    name = OV.FileName() + '.dispang'
  if not os.path.isabs(name):
    name = os.path.join(OV.FilePath(), name)
  return name


def read_table(path):
  with open(path, 'r', encoding='utf-8') as f:
    table = json.load(f)
  if table.get('format') != 'dispang 1':
    raise ValueError("%s is not a 'dispang 1' table" % path)
  return table


def table_wavelength(table):
  """The weighted mean over the lines the table was made for (Ka1:Ka2 2:1)."""
  wl = [float(w) for w in table['wavelength_A']]
  weights = [float(w) for w in (table.get('line_weights') or [1.]*len(wl))]
  return sum(w*x for w, x in zip(weights, wl))/sum(weights[:len(wl)])


"""Kleemiss tables from the DataDir cache: one file per wavelength and
total_cor mode, elements added as structures need them."""
DISPANG_SCRIPT = os.environ.get('OLEX2_DISPANG_SCRIPT',
  r'E:\Dropbox\Disp_Exchange\NewCode\V2\disp_table.py')
# the f'/f'' tree each model reads: V4, V4 + damping (V4.1), V5-crystal;
# OLEX2_DISPANG_V4 etc. point elsewhere on machines without these drives
TREES = dict((m, os.environ.get('OLEX2_DISPANG_' + m.upper(), p)) for m, p in
             (('v4', r'D:\V4r_v4'), ('v41', r'C:\V41r_v41'), ('v5', r'C:\V5r_v5')))
LINES = {'CuKa': (1.540593, 1.544414), 'MoKa': (0.709317, 0.713607),
         'AgKa': (0.559422, 0.563813), 'GaKa': (1.340083, 1.343990),
         'InKa': (0.512113, 0.516544)}
_declined = set()


def _tc_mode():
  if not OV.GetParam('snum.DispRadial.total_cor', True):
    return 'none'
  if OV.GetParam('snum.DispRadial.total_cor_angular', False):
    return 'angular'
  return 'const'


def _dirac():
  return bool(OV.GetParam('snum.DispRadial.dirac_sea', False))


def _model():
  m = str(OV.GetParam('snum.DispRadial.model', 'v4'))
  return m if m in TREES else 'v4'


def _line(wl):
  """The Ka line whose 2:1 mean is wl, or None."""
  for name, (a1, a2) in LINES.items():
    if abs(wl - (2*a1 + a2)/3) < 1e-4:
      return name
  return None


def cache_path(wl, tc_mode):
  key = _line(wl) or 'wl%.5f' % wl
  # one directory per model: _compute merges into an existing file and keeps
  # its model string, so a shared directory would mix models silently
  return os.path.join(olx.DataDir(), 'dispang', _model(),
                      '%s_%s%s.dispang' % (key, tc_mode,
                                           '_dirac' if _dirac() else ''))


def _compute(elements, wl, tc_mode, path, doc):
  """Run V2/disp_table.py for elements and merge them into the cache file."""
  import subprocess
  line = _line(wl)
  tmp = path + '.tmp'
  os.makedirs(os.path.dirname(path), exist_ok=True)
  cmd = ['py', '-3', DISPANG_SCRIPT] + list(elements)
  cmd += ['--line', line] if line else ['--wl', '%.6f' % wl]
  cmd += ['--total-cor', tc_mode, '--data', TREES[_model()], '-o', tmp]
  cmd += ['--dirac'] if _dirac() else []
  # Olex2's embedded python must not leak into the system one
  env = dict((k, v) for k, v in os.environ.items()
             if k not in ('PYTHONHOME', 'PYTHONPATH'))
  print('DispRadial: calculating %s at %.5f A ...' % (', '.join(elements), wl))
  try:
    r = subprocess.run(cmd, env=env, capture_output=True, text=True,
                       encoding='utf-8', errors='replace',
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
  except Exception as e:
    print('DispRadial: could not run %s: %s' % (DISPANG_SCRIPT, e))
    return None
  if r.stderr.strip():
    print(r.stderr.strip())
  if r.returncode != 0 or not os.path.exists(tmp):
    print('DispRadial: the calculation failed (exit %s)' % r.returncode)
    return None
  new = read_table(tmp)
  os.remove(tmp)
  if doc:
    doc['elements'].update(new['elements'])
    doc['warnings'] = doc.get('warnings', []) + new.get('warnings', [])
  else:
    doc = new
  with open(path, 'w', encoding='utf-8') as f:
    json.dump(doc, f, separators=(',', ':'))
  return doc


def cached_table(elements, wl, tc_mode, ask=True):
  """The cache file for wl and tc_mode, after computing missing elements.

  Asks first when there is a GUI; ask=False (Fc for maps and statistics)
  takes what is there. None if there is no file.
  """
  path = cache_path(wl, tc_mode)
  doc = read_table(path) if os.path.exists(path) else None
  have = set(doc['elements']) if doc else set()
  missing = sorted(set(elements) - have - set(('H', 'D')))
  key = (path, tuple(missing))
  if missing and ask and key not in _declined:
    msg = ("Angular f'/f'' (Kleemiss) are not cached yet for %s at %.5f A"
           " (total_cor %s%s).\nCalculate them now? It takes a few seconds per"
           " element; the result is kept in %s"
           % (', '.join(missing), wl, tc_mode, ', Dirac sea' if _dirac() else '',
              os.path.dirname(path)))
    if OV.HasGUI() and olx.Alert('Kleemiss dispersion', msg, 'YN', False) != 'Y':
      _declined.add(key)
    else:
      doc = _compute(missing, wl, tc_mode, path, doc) or doc
  return path if doc else None


# replaces DISP in the .ins under Kleemiss; not a SHELXL instruction
KEYWORD = 'DISPTAB'


def _drop_disp():
  """Removes every DISP line, the table gives f' and f''."""
  els = sorted(set(_element(p.split(':')[0])
                   for p in str(olx.xf.GetFormula('list')).split(',') if p))
  if els:
    olx.Fix('DISP', *['$' + e for e in els], c=True)


def _kleemiss_disp():
  olx.DelIns(KEYWORD)
  OV.AddIns('%s Kleemiss %s %s%s' % (KEYWORD, _model(), _tc_mode(),
                                      ' dirac' if _dirac() else ''), quiet=True)
  _drop_disp()


def _keyword_args():
  try:
    args = str(olx.Ins(KEYWORD)).split()
  except Exception:
    return []
  return [] if args == ['n/a'] else args


def has_keyword():
  return bool(_keyword_args())


def _from_keyword():
  """DISPTAB selects Kleemiss whatever snum says, e.g. on another machine."""
  args = _keyword_args()
  if not args:
    return
  tc = ([a for a in args if a in ('none', 'const', 'angular')] + ['const'])[0]
  OV.SetParam('snum.DispRadial.dirac_sea', 'dirac' in args)
  OV.SetParam('snum.DispRadial.model', ([a for a in args if a in TREES] + ['v4'])[0])
  OV.SetParam('snum.DispRadial.total_cor', tc != 'none')
  OV.SetParam('snum.DispRadial.total_cor_angular', tc == 'angular')
  OV.SetParam('snum.DispRadial.mode', 'table')
  OV.SetParam('snum.DispRadial.table_cache', True)
  OV.SetParam('snum.DispRadial.enabled', True)
  # the F(calc) hook for maps and statistics checks the user switch
  OV.SetParam('user.refinement.dispradial', True)


def _element(scattering_type):
  """'Te', 'Fe3+', 'O2-' -> 'Te', 'Fe', 'O'."""
  return ''.join(c for c in scattering_type if c.isalpha()).capitalize()


def _table_ratio(entry):
  """(iso, R on the uniform u grid) for one element of the table."""
  import numpy as np
  iso = complex(*entry['iso'])
  re, im = entry['fp_fdp']['eff']
  r = (np.asarray(re, float) + 1j*np.asarray(im, float))/iso
  u_src = 1 - np.cos(np.radians(np.asarray(entry['two_theta'], float)))
  u = np.linspace(0., 2., TABLE_POINTS)
  return iso, np.interp(u, u_src, r.real) + 1j*np.interp(u, u_src, r.imag)


def table_R(info, name, d_star_sq):
  """R of group `name` at d*^2, from the Python copy of what C++ was given.

  dc.R_at is the polynomial and says 1 for a table, so the report and the plot
  read it from here.
  """
  import numpy as np
  u = info['wavelength']**2*d_star_sq/2
  r = info['ratio'][name]
  return complex(np.interp(u, info['u'], r.real),
                 np.interp(u, info['u'], r.imag))


def _build_table(xray_structure, log=True):
  """The correction for table mode, or None. Sets f' and f'' to iso in place."""
  import numpy as np
  if OV.GetParam('snum.DispRadial.table_cache', False):
    wl = _wavelength()
    els = set(_element(sc.scattering_type)
              for sc in xray_structure.scatterers() if sc.flags.use_fp_fdp())
    path = cached_table(els, wl, _tc_mode(), ask=log) if wl > 0 else None
    if path is None:
      if log:
        print("DispRadial: WARNING no Kleemiss table, Brennan f' and f''"
              " are used")
      return None
    if log:
      _drop_disp()  # GenDisp -source=auto may have put them back
  else:
    path = table_path()
  if not os.path.exists(path):
    if log:
      print('DispRadial: no angular table at %s; make one with'
            ' V2/disp_table.py' % path)
    return None
  table = read_table(path)
  wl_table = table_wavelength(table)
  wavelength = _wavelength()
  if wavelength <= 0:
    wavelength = wl_table
  elif abs(wavelength - wl_table) > 1e-4:
    print('DispRadial: WARNING the table is for %.5f A but the data are'
          ' %.5f A; make a table for this wavelength' % (wl_table, wavelength))

  scatterers = xray_structure.scatterers()
  groups = flex.int(scatterers.size(), -1)
  names, ratios, isos, missing, refined = [], {}, {}, set(), []
  for i, sc in enumerate(scatterers):
    if not sc.flags.use_fp_fdp():
      continue
    el = _element(sc.scattering_type)
    if el not in ratios:
      entry = table['elements'].get(el)
      if entry is None or complex(*entry['iso']) == 0:
        if _has_anomalous_scattering(sc):
          missing.add(el)
        continue
      isos[el], ratios[el] = _table_ratio(entry)
      names.append(el)
    if sc.flags.grad_fp() or sc.flags.grad_fdp():
      refined.append(sc.label)
    groups[i] = names.index(el)
  # refused before anything is touched, so a failed build leaves f', f'' as is
  if refined:
    raise ValueError("f' and f'' cannot be refined under the angular table,"
                     " fix them on %s" % ', '.join(refined[:12]))
  if missing and log:
    print("DispRadial: %s not in the table, left with constant f' and f''"
          % ', '.join(sorted(missing)))
  if not names:
    if log:
      print('DispRadial: no element of the structure is in %s' % path)
    return None
  for i, sc in enumerate(scatterers):
    if groups[i] >= 0:
      sc.fp, sc.fdp = isos[names[groups[i]]].real, isos[names[groups[i]]].imag

  values = flex.complex_double()
  for el in names:
    values.extend(flex.complex_double(list(ratios[el])))
  dc = xray.dispersion_radial_correction(groups, len(names), 1, False, 0., 0.1,
                                         True, wavelength)
  dc.set_table(values, 2./(TABLE_POINTS - 1))
  dc.group_names = names
  s_max = 0.
  try:
    d_star_sq = xray_structure.unit_cell().d_star_sq
    s_max = max(d_star_sq(h) for h in olex_hkl_indices())**0.5/2
  except Exception:
    pass
  dc.table_info = {
    'path': path, 'model': table.get('model', '?'), 'K': table.get('K', 1),
    'line': table.get('line'), 'wavelength': wavelength,
    'wavelength_table': wl_table, 'u': np.linspace(0., 2., TABLE_POINTS),
    'ratio': ratios, 'iso': isos, 's_max': s_max}
  if log:
    print("DispRadial: angular f'/f'' table %s (%s, K = %s) for %s"
          % (os.path.basename(path), dc.table_info['model'],
             dc.table_info['K'], ', '.join(names)))
  return dc


def build_correction(xray_structure, log=True):
  """The correction to hand to the reparametrisation, or None.

  None whenever there is nothing sensible to refine, which is the normal way of
  saying so: the caller carries on without it.
  """
  _from_keyword()
  if not OV.GetParam('snum.DispRadial.enabled', False):
    return None
  mode = str(OV.GetParam('snum.DispRadial.mode', 'element'))
  if mode == 'table':
    return _build_table(xray_structure, log)
  selection = _split(OV.GetParam('snum.DispRadial.selection', ''))
  n_terms = int(OV.GetParam('snum.DispRadial.n_terms', 2))
  basis = str(OV.GetParam('snum.DispRadial.basis', 'cos_2theta'))
  if n_terms < 1 or n_terms > MAX_TERMS:
    print('DispRadial: n_terms must be between 1 and %i, got %i'
          % (MAX_TERMS, n_terms))
    return None

  in_cos_two_theta = (basis == 'cos_2theta')
  wavelength = _wavelength()
  if in_cos_two_theta and wavelength <= 0:
    print('DispRadial: the cos(2theta) basis is a function of theta and so'
          ' needs the wavelength, which could not be read. Set it, or use'
          ' basis=stol.')
    return None

  groups, n_groups, names = _assign_groups(xray_structure, mode, selection, log)
  if n_groups == 0:
    if log:
      print('DispRadial: no atom to correct, skipping')
    return None

  # the outermost sin(theta)/lambda of the data, which is what keeps R from
  # being pulled through zero at a resolution nothing was measured at
  s_max = 0.
  try:
    d_star_sq = xray_structure.unit_cell().d_star_sq
    s_max = max(d_star_sq(h) for h in olex_hkl_indices())**0.5/2
  except Exception as e:
    print('DispRadial: could not work out the resolution limit (%s), so R is'
          ' left unconstrained' % e)

  refine = bool(OV.GetParam('snum.DispRadial.refine', True))
  dc = xray.dispersion_radial_correction(groups, n_groups, n_terms, refine,
                                         s_max, 0.1, in_cos_two_theta,
                                         wavelength)
  dc.group_names = names

  """Where the starting values come from.

  Refining, the stored values are only a warm start and are worth having only
  if they were refined for this same model, hence the hash. Held fixed they are
  the user's assertion about the structure, so they stand whatever else has
  changed -- an atom moving does not make a belief about Pd's dispersion wrong.
  The length is checked either way, since n_terms may have changed underneath
  them and a short or long list would silently mean something else.
  """
  stored = _stored_coefficients()
  if refine and stored:
    if _hash(xray_structure, mode, selection, n_terms, basis,
             wavelength) != OV.GetParam('snum.DispRadial.coefficients_hash',
                                        ''):
      stored = []
  if stored:
    if len(stored) == dc.n_param:
      for i, c in enumerate(stored):
        dc.coefficients[i] = float(c)
    elif log:
      print('DispRadial: %i stored coefficient(s) but %i are wanted, so they'
            ' are ignored; set them again with disprad.set'
            % (len(stored), dc.n_param))

  if log:
    print('DispRadial: %i coefficient(s), %i term(s) in %s for %s%s'
          % (dc.n_param, n_terms,
             '1 - cos(2theta)' if in_cos_two_theta else 'sin(theta)/lambda',
             ', '.join(names),
             '' if refine else ' -- held fixed, not refined'))
    correlated = [xray_structure.scatterers()[i].label
                  for i in range(groups.size())
                  if groups[i] >= 0
                  and xray_structure.scatterers()[i].flags.grad_fp()]
    if correlated:
      print("DispRadial: f' and f'' are also being refined on %s; they and the"
            " coefficients both scale the anomalous part, so expect them to"
            " correlate" % ', '.join(correlated))
  return dc


def save_coefficients(xray_structure, dc, esds=None):
  """Keep the refined coefficients for the next run."""
  mode = str(OV.GetParam('snum.DispRadial.mode', 'element'))
  selection = _split(OV.GetParam('snum.DispRadial.selection', ''))
  n_terms = int(OV.GetParam('snum.DispRadial.n_terms', 2))
  basis = str(OV.GetParam('snum.DispRadial.basis', 'cos_2theta'))
  OV.SetParam('snum.DispRadial.coefficients',
              json.dumps([float(c) for c in dc.coefficients]))
  OV.SetParam('snum.DispRadial.coefficients_hash',
              _hash(xray_structure, mode, selection, n_terms, basis,
                    _wavelength()))
  if esds is not None:
    OV.SetParam('snum.DispRadial.esds',
                json.dumps([float(e) for e in esds]))


def report(xray_structure, dc, esds=None, out=None):
  """The coefficients, and what they do to R over the data's own range.

  R going negative somewhere in range means f' and f'' change sign there, which
  is not a refinement one should report without noticing.
  """
  import sys
  if out is None:
    out = sys.stdout
  info = getattr(dc, 'table_info', None)
  if info is not None:
    _report_table(info, out)
    return
  names = getattr(dc, 'group_names', None) or \
    ['group %i' % g for g in range(dc.n_groups)]
  d_star_sq = [xray_structure.unit_cell().d_star_sq(h)
               for h in _indices(xray_structure)]
  if d_star_sq:
    lo, hi = min(d_star_sq), max(d_star_sq)
  else:
    lo, hi = 0., 4.
  if dc.in_cos_two_theta:
    variable = 'u = 1 - cos(2theta)'
  else:
    variable = 'u = sin(theta)/lambda'
  print("Radial correction of f' and f'' -- R = 1 + c1 u + c2 u^2 + ...,"
        " %s%s" % (variable, '' if dc.grad else '   [FIXED, not refined]'),
        file=out)
  n = dc.n_terms
  for g, name in enumerate(names):
    terms = []
    for k in range(n):
      c = dc.coefficients[g*n + k]
      if esds is not None and len(esds) == dc.n_param:
        terms.append('c%i = %9.5f(%.5f)' % (k + 1, c, esds[g*n + k]))
      else:
        terms.append('c%i = %9.5f' % (k + 1, c))
    print('  %-6s %s' % (name, '  '.join(terms)), file=out)
    r_lo, r_hi = dc.R_at(lo, g), dc.R_at(hi, g)
    print('  %-6s R(%.3f) = %.4f   R(%.3f) = %.4f'
          % ('', lo**0.5/2, r_lo, hi**0.5/2, r_hi), file=out)
    worst = _smallest_R(dc, g, lo, hi)
    if worst <= 0:
      print("  %-6s WARNING: R falls to %.4f inside the data range, so f' and"
            " f'' change sign there" % ('', worst), file=out)


def _report_table(info, out):
  """iso and f_eff at the data's limit, per element of the table."""
  import math
  print("Angular f'/f'' table %s -- %s, K = %s, made for %.5f A, data %.5f A"
        "   [FIXED, not refined]"
        % (info['path'], info['model'], info['K'], info['wavelength_table'],
           info['wavelength']), file=out)
  s = info['s_max']
  if s > 0:
    two_theta = 2*math.degrees(math.asin(min(1., info['wavelength']*s)))
    print("  %-4s %19s   %s" % ('', "f'  f'' at 2theta 0",
          "at the data's limit, 2theta %.1f, sin(theta)/lambda %.3f"
          % (two_theta, s)), file=out)
  for name, iso in info['iso'].items():
    line = '  %-4s %9.4f %9.4f' % (name, iso.real, iso.imag)
    if s > 0:
      f = iso*table_R(info, name, 4*s*s)
      line += '   %9.4f %9.4f' % (f.real, f.imag)
    print(line, file=out)


def add_cif_items(cif_block, dc):
  """The angular table in the CIF, in 1 degree steps up to the data's limit.

  _atom_type_scat_dispersion_real/imag are '.' (table based), the loop holds
  the f' and f'' each reflection was given; par/orth let the values be rebuilt
  for another polarisation ratio.
  """
  import hashlib, math
  import numpy as np
  from iotbx.cif import model
  info = getattr(dc, 'table_info', None)
  if info is None:
    return
  table = read_table(info['path'])
  with open(info['path'], 'rb') as f:
    md5 = hashlib.md5(f.read()).hexdigest()
  names = list(info['iso'])
  source = "table based, %s, K = %s, see _olex2_atom_type_scat_dispersion_angular" \
    % (info['model'], info['K'])
  if '_atom_type_symbol' in cif_block:
    symbols = cif_block['_atom_type_symbol']
    for i in range(symbols.size()):
      if _element(symbols[i]) not in names:
        continue
      for key, value in (('_atom_type_scat_dispersion_real', '.'),
                         ('_atom_type_scat_dispersion_imag', '.'),
                         ('_atom_type_scat_dispersion_source', source)):
        if key in cif_block:
          cif_block[key][i] = value

  s = info['s_max']
  tt_max = 2*math.degrees(math.asin(min(1., info['wavelength']*s))) if s > 0 \
    else 180.
  tt = np.arange(0., min(180., math.ceil(tt_max)) + 0.5)
  prefix = '_olex2_atom_type_scat_dispersion_angular_'
  loop = model.loop(header=[prefix + k for k in (
    'type_symbol', '2theta', 'real', 'imag', 'real_par', 'imag_par',
    'real_orth', 'imag_orth')])
  for el in names:
    entry = table['elements'][el]
    src = np.asarray(entry['two_theta'], float)
    cols = [np.interp(tt, src, np.asarray(entry['fp_fdp'][ch][k], float))
            for ch in ('eff', 'par', 'orth') for k in (0, 1)]
    for j, t in enumerate(tt):
      loop.add_row([el, '%.0f' % t] + ['%.4f' % c[j] for c in cols])
  cif_block.add_loop(loop)
  cif_block['_olex2_dispersion_angular_model'] = info['model']
  cif_block['_olex2_dispersion_angular_line'] = str(info.get('line') or '?')
  cif_block['_olex2_dispersion_angular_wavelength'] = \
    '%.6f' % info['wavelength_table']
  cif_block['_olex2_dispersion_angular_polarisation_K'] = str(info['K'])
  cif_block['_olex2_dispersion_angular_table_md5'] = md5
  cif_block['_olex2_dispersion_angular_generator_md5'] = \
    str(table.get('md5', '?'))

  special = ("f' and f'' of %s depend on the scattering angle and were taken"
             " from the %s angular table (polarisation ratio K = %s), held"
             " fixed (table based, no constant DISP). The values used are in"
             " _olex2_atom_type_scat_dispersion_angular."
             % (', '.join(names), info['model'], info['K']))
  try:
    previous = cif_block['_refine_special_details']
  except (KeyError, TypeError):
    previous = None
  cif_block['_refine_special_details'] = (
    special if not previous else "%s\n%s" % (previous, special))


def _indices(xray_structure):
  try:
    return list(olex_hkl_indices())
  except Exception:
    return []


def olex_hkl_indices():
  """The reflections actually being refined against, for the range of s."""
  from cctbx_olex_adapter import OlexCctbxAdapter
  return OlexCctbxAdapter().reflections.f_sq_obs_filtered.indices()


def _smallest_R(dc, group, d_star_sq_lo, d_star_sq_hi, n=100):
  values = []
  for i in range(n + 1):
    x = d_star_sq_lo + (d_star_sq_hi - d_star_sq_lo)*i/n
    values.append(dc.R_at(x, group))
  return min(values)


def candidates():
  """Element symbols -- atom labels in atom mode -- worth correcting at all.

  What the GUI dropdown offers. Atoms with neither f' nor f'' are left out for
  the same reason _assign_groups leaves them out: a group of those has no
  gradient.
  """
  try:
    from cctbx_olex_adapter import OlexCctbxAdapter
    scatterers = OlexCctbxAdapter().xray_structure().scatterers()
  except Exception:
    return []
  atom_mode = str(OV.GetParam('snum.DispRadial.mode', 'element')) == 'atom'
  keys = []
  for sc in scatterers:
    if not _has_anomalous_scattering(sc):
      continue
    key = sc.label if atom_mode else sc.scattering_type
    if key not in keys:
      keys.append(key)
  return sorted(keys)


def element_list():
  """The dropdown's items, and its selection if it has none yet."""
  keys = candidates()
  if keys and OV.GetVar('disprad_el', None) not in keys:
    OV.SetVar('disprad_el', keys[0])
  return ';'.join(keys)


def _selected():
  """The groups the correction is on for, the empty selection spelt out.

  An empty selection means every candidate, which is fine for the refinement
  but not for a checkbox: taking one element out of "all of them" has to leave
  the others named.
  """
  if not OV.GetParam('snum.DispRadial.enabled', False):
    return []
  return _split(OV.GetParam('snum.DispRadial.selection', '')) or candidates()


def is_on(key):
  """Whether the checkbox beside the dropdown is ticked."""
  return str(str(key) in _selected())


def toggle(key, state):
  """Put this element in the correction, or take it out.

  Goes through setup/remove rather than writing the phil, so that changing the
  groups from the GUI does what changing them from the command line does --
  including dropping coefficients that were refined for a different grouping.
  """
  key = str(key)
  if not key:
    return
  keys = _selected()
  if str(state).lower() in ('true', '1', 'yes'):
    if key not in keys:
      keys.append(key)
  elif key in keys:
    keys.remove(key)
  if not keys:
    disp_radial_instance.remove()
  elif str(OV.GetParam('snum.DispRadial.mode', 'element')) == 'atom':
    disp_radial_instance.setup(atoms=','.join(keys))
  else:
    disp_radial_instance.setup(elements=','.join(keys))


def set_terms(n):
  """How many powers, from the dropdown.

  Coefficients refined for a different number of terms are a different model,
  so they go; the hash would reject them anyway and dashes say so plainly.
  """
  n = int(n)
  if n < 1 or n > MAX_TERMS:
    print('DispRadial: n must be between 1 and %i' % MAX_TERMS)
    return ''
  if n != int(OV.GetParam('snum.DispRadial.n_terms', 2)):
    OV.SetParam('snum.DispRadial.n_terms', n)
    OV.SetParam('snum.DispRadial.coefficients', '')
    OV.SetParam('snum.DispRadial.coefficients_hash', '')
    OV.SetParam('snum.DispRadial.esds', '')
  return ''


def set_refine(state):
  """The refine/fix checkbox, through the macros so the s.u. follow."""
  if str(state).lower() in ('true', '1', 'yes'):
    disp_radial_instance.refine()
  else:
    disp_radial_instance.fix()
  return ''


def pick_table():
  """The file picker of the panel's Table link."""
  path = olx.FileOpen("Angular f'/f'' table", '*.dispang', OV.FilePath(), '')
  if path:
    disp_radial_instance.table(file=path)
  return ''


SOURCES = ('Brennan', 'Sasaki', 'Henke', 'Kleemiss')


def _on(state):
  return str(state).lower() in ('true', '1', 'yes')


def current_source():
  """What the source combo shows: Kleemiss is table mode on the cache."""
  if has_keyword():
    return 'Kleemiss'
  if OV.GetParam('snum.DispRadial.enabled', False) and \
     OV.GetParam('snum.DispRadial.table_cache', False) and \
     str(OV.GetParam('snum.DispRadial.mode', 'element')) == 'table':
    return 'Kleemiss'
  name = str(OV.GetParam('snum.smtbx.resonant_form_factor_table', 'brennan'))
  return 'Brennan' if name in ('auto', 'brennan') else name.capitalize()


def set_source(name):
  """The source combo: a constant DISP table, or Kleemiss angular v4 tables.

  Kleemiss replaces the DISP lines by DISPTAB; the other sources remove it.
  """
  name = str(name)
  if name not in SOURCES:
    print('DispRadial: unknown source %s' % name)
    return ''
  table = 'brennan' if name == 'Kleemiss' else name.lower()
  OV.SetParam('snum.smtbx.resonant_form_factor_table', table)
  if name == 'Kleemiss':
    OV.SetParam('snum.DispRadial.mode', 'table')
    OV.SetParam('snum.DispRadial.table_cache', True)
    OV.SetParam('snum.DispRadial.coefficients', '')
    OV.SetParam('snum.DispRadial.coefficients_hash', '')
    OV.SetParam('snum.DispRadial.esds', '')
    OV.SetParam('snum.DispRadial.enabled', True)
    OV.SetParam('user.refinement.dispradial', True)
    _kleemiss_disp()
    return ''
  olx.DelIns(KEYWORD)
  olx.GenDisp(source=table, force=True)
  if OV.GetParam('snum.DispRadial.table_cache', False):
    OV.SetParam('snum.DispRadial.table_cache', False)
    if str(OV.GetParam('snum.DispRadial.mode', 'element')) == 'table':
      OV.SetParam('snum.DispRadial.enabled', False)
  return ''


def set_total_cor(state):
  """Kleemiss only: the total correction in f'. Constant tables are untouched."""
  OV.SetParam('snum.DispRadial.total_cor', _on(state))
  if current_source() == 'Kleemiss':
    _kleemiss_disp()
  return ''


def set_model(model):
  """Kleemiss only: v4 (default), v41 (V4 + damping) or v5 (V5-crystal)."""
  model = str(model).lower().replace('.', '')
  if model not in TREES:
    print('DispRadial: model must be one of %s' % ', '.join(TREES))
    return ''
  OV.SetParam('snum.DispRadial.model', model)
  if current_source() == 'Kleemiss':
    _kleemiss_disp()
  return ''


def set_total_cor_angular(state):
  OV.SetParam('snum.DispRadial.total_cor_angular', _on(state))
  if current_source() == 'Kleemiss':
    _kleemiss_disp()
  return ''


def set_dirac_sea(state):
  """Kleemiss only: V6's Dirac-sea angular term on f' (Z 1-92)."""
  OV.SetParam('snum.DispRadial.dirac_sea', _on(state))
  if current_source() == 'Kleemiss':
    _kleemiss_disp()
  return ''


"""The anomalous dispersion plot (Analysis.AnomDispPlot) with Kleemiss curves:
V2/kleemiss_curves.py, cached per setting in DataDir/dispang/curves, and the
structure's own EXAFS next to the structure."""
CURVES_SCRIPT = os.path.join(os.path.dirname(DISPANG_SCRIPT), 'kleemiss_curves.py')


def models():
  """The Kleemiss models whose f'/f'' tree is on this machine, ';'-joined."""
  return ';'.join(m for m in TREES if os.path.isdir(TREES[m]))


def _guru():
  return bool(OV.IsDebugging() or OV.GetParam('user.NoSpherA2.guru_mode') == True)


def kleemiss_table_ui():
  """Kleemiss as the refinement's f'/f'' source: guru or debug mode, the py
  launcher, disp_table.py and a model tree present."""
  import shutil
  return bool(_guru() and shutil.which('py') and os.path.isfile(DISPANG_SCRIPT)
              and models())


def kleemiss_ui():
  """The Kleemiss plot controls: guru or debug mode, and what they run present -
  the py launcher, kleemiss_curves.py and exafs_lf.py, and a model tree."""
  import shutil
  if not _guru():
    return False
  here = os.path.dirname(CURVES_SCRIPT)
  return bool(shutil.which('py') and os.path.isfile(CURVES_SCRIPT)
              and os.path.isfile(os.path.join(here, 'exafs_lf.py')) and models())


def anom_sources():
  """The plot's f'/f'' sources; Kleemiss only where kleemiss_ui() allows it."""
  return 'Brennan;Sasaki;Henke' + (';Kleemiss' if kleemiss_ui() else '')

def anom_source():
  s = str(OV.GetParam('snum.DispRadial.anom_source', 'Brennan'))
  return s if s in anom_sources().split(';') else 'Brennan'


def set_anom(name, value):
  """The plot's own knobs: source, tth, delta."""
  if name == 'delta':
    value = _on(value)
  elif name == 'tth':
    value = min(180.0, max(0.0, float(value or 0)))
  OV.SetParam('snum.DispRadial.anom_' + name, value)
  return ''


def _symbol(t):
  import re
  m = re.match('[A-Z][a-z]?', str(t))
  return m.group(0) if m else str(t)


def _run_curves(args):
  import subprocess
  env = dict((k, v) for k, v in os.environ.items()
             if k not in ('PYTHONHOME', 'PYTHONPATH'))
  r = subprocess.run(['py', '-3', '-W', 'ignore', CURVES_SCRIPT] + args, env=env,
                     capture_output=True, text=True, encoding='utf-8',
                     errors='replace',
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
  if r.returncode != 0:
    print('DispRadial: %s failed:\n%s' % (CURVES_SCRIPT, (r.stdout + r.stderr)[-2000:]))
  return r.returncode == 0


def _merge(path, new_args, missing):
  """Run kleemiss_curves.py for missing elements and merge into path."""
  doc = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else None
  tmp = path + '.tmp'
  if missing and _run_curves(new_args + sorted(missing) + ['-o', tmp]):
    new = json.load(open(tmp, encoding='utf-8'))
    os.remove(tmp)
    if doc:
      doc['elements'].update(new['elements'])
    else:
      doc = new
    with open(path, 'w', encoding='utf-8') as f:
      json.dump(doc, f, separators=(',', ':'))
  return doc['elements'] if doc else {}


def kleemiss_curves(elements):
  """{symbol: (lam, fp, fdp)} at the current settings, computing what is missing.
  From the console: spy.disprad.kleemiss_curves('Au C N O')."""
  if isinstance(elements, str):
    elements = elements.replace(',', ' ').split()
  tth = float(OV.GetParam('snum.DispRadial.anom_tth', 0))
  tc = _tc_mode() != 'none'
  delta = bool(OV.GetParam('snum.DispRadial.anom_delta', True))
  args = ['curves', '--data', TREES[_model()], '--tth', '%g' % tth]
  args += [] if tc else ['--no-tc']
  args += [] if delta else ['--no-delta']
  args += ['--dirac'] if _dirac() else []
  key = '%s_t%g%s%s%s' % (_model(), tth, '' if tc else '_notc',
                          '' if delta else '_nodelta', '_dirac' if _dirac() else '')
  path = os.path.join(olx.DataDir(), 'dispang', 'curves', key + '.json')
  os.makedirs(os.path.dirname(path), exist_ok=True)
  els = set(_symbol(e) for e in elements)
  have = set(json.load(open(path, encoding='utf-8'))['elements']) \
    if os.path.exists(path) else set()
  if els - have:
    print('DispRadial: Kleemiss curves for %s ...' % ', '.join(sorted(els - have)))
  got = _merge(path, args, els - have)
  return dict((e, got[e]) for e in els if e in got)


def _exafs_path():
  return os.path.join(OV.FilePath(), '%s_exafs_%s.json' % (OV.FileName(), _model()))


def _write_cif(xs, path):
  """The minimum exafs_lf.read_cif needs: cell, symmetry operators, sites."""
  a, b, c, al, be, ga = xs.unit_cell().parameters()
  with open(path, 'w') as f:
    f.write('data_x\n')
    for k, v in zip(('length_a', 'length_b', 'length_c', 'angle_alpha',
                     'angle_beta', 'angle_gamma'), (a, b, c, al, be, ga)):
      f.write('_cell_%s %.6f\n' % (k, v))
    f.write('loop_\n_space_group_symop_operation_xyz\n')
    for op in xs.space_group().all_ops():
      f.write("'%s'\n" % op.as_xyz())
    f.write('loop_\n_atom_site_label\n_atom_site_type_symbol\n_atom_site_fract_x\n'
            '_atom_site_fract_y\n_atom_site_fract_z\n_atom_site_occupancy\n')
    for sc in xs.scatterers():
      f.write('%s %s %.6f %.6f %.6f %.4f\n' % ((sc.label, _symbol(sc.scattering_type))
                                              + tuple(sc.site) + (sc.occupancy,)))


def structure_exafs(element=None):
  """EXAFS of every site of element (default: the plot's element) in the
  current structure, on the Kleemiss model base. Kept in <name>_exafs_<model>.json
  next to the structure; press again after the geometry changed."""
  import tempfile
  from cctbx_olex_adapter import OlexCctbxAdapter
  el = _symbol(element or OV.GetVar('anom_disp_el', ''))
  if not el or el in ('H', 'D'):
    print('DispRadial: pick an element for the EXAFS')
    return ''
  xs = OlexCctbxAdapter().xray_structure()
  cif = os.path.join(tempfile.gettempdir(), 'olex2_exafs_%s.cif' % OV.FileName())
  _write_cif(xs, cif)
  path = _exafs_path()
  doc = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else None
  if doc:
    doc['elements'].pop(el, None)
    with open(path, 'w', encoding='utf-8') as f:
      json.dump(doc, f, separators=(',', ':'))
  print('DispRadial: EXAFS of the %s sites (%s base), about a minute per site ...'
        % (el, _model()))
  got = _merge(path, ['exafs', '--cif', cif, '--data', TREES[_model()]], set([el]))
  if not got.get(el):
    print('DispRadial: no %s edge between 0.3 and 2.5 A, no EXAFS' % el)
  else:
    print('DispRadial: EXAFS for %s, kept in %s' % (', '.join(got[el]), path))
  return ''


def exafs_curves():
  """{element: {site: (lam, dfp, dfdp)}} for the current structure and model."""
  path = _exafs_path()
  return json.load(open(path, encoding='utf-8'))['elements'] \
    if os.path.exists(path) else {}


def _table_rows():
  """The panel's status lines in table mode: which table, made for what."""
  path = table_path()
  if not os.path.exists(path):
    if OV.GetParam('snum.DispRadial.table_cache', False):
      return ("<tr><td>Kleemiss f'/f'' are calculated for this wavelength"
              " when you refine</td></tr>")
    return ('<tr><td>Table mode, but there is no %s. Make one with'
            ' V2/disp_table.py, or pick one with Table.</td></tr>' % path)
  try:
    table = read_table(path)
  except Exception as e:
    return '<tr><td>Table %s unreadable: %s</td></tr>' % (path, e)
  wl, data = table_wavelength(table), _wavelength()
  rows = ['<tr><td>Table <b>%s</b>: %s, K = %s, %.5f &Aring;, %s</td></tr>'
          % (os.path.basename(path), table.get('model', '?'),
             table.get('K', 1), wl, ', '.join(sorted(table['elements'])))]
  if data > 0 and abs(data - wl) > 1e-4:
    rows.append('<tr><td><font color="red">The data are %.5f &Aring;: make a'
                ' table for that wavelength</font></td></tr>' % data)
  rows.append("<tr><td><i>f' and f'' follow the table and are not"
              " refined</i></td></tr>")
  return '\n'.join(rows)


def coefficient_table():
  """The rows of the GUI panel's table: a group per row, a term per column.

  Read from the phil rather than from a correction object, since the panel is
  redrawn on every click and building one reads the reflections. A group whose
  coefficients are not there yet -- set up but not yet refined -- gets dashes
  rather than a table that is not shown at all.
  """
  if OV.GetParam('snum.DispRadial.enabled', False) and \
     str(OV.GetParam('snum.DispRadial.mode', 'element')) == 'table':
    return _table_rows()
  n = int(OV.GetParam('snum.DispRadial.n_terms', 2))
  names = _selected()
  if not names:
    return ('<tr><td>Off. Pick an element and tick Correct to correct f\' and'
            ' f\'\' of every atom of it.</td></tr>')
  coefficients = _stored_coefficients()
  esds = refined_coefficients()[2]
  rows = ['<tr><td><b>Group</b></td>%s</tr>'
          % ''.join('<td align="center"><b>c%i</b></td>' % (k + 1)
                    for k in range(n))]
  for g, name in enumerate(names):
    cells = []
    for k in range(n):
      i = g*n + k
      if i >= len(coefficients):
        cells.append('&mdash;')
      elif i < len(esds) and esds[i] > 0:
        cells.append('%.5f(%.5f)' % (coefficients[i], esds[i]))
      else:
        cells.append('%.5f' % coefficients[i])
    rows.append('<tr><td>%s</td>%s</tr>'
                % (name, ''.join('<td align="center">%s</td>' % c
                                 for c in cells)))
  if not OV.GetParam('snum.DispRadial.refine', True):
    rows.append('<tr><td colspan="%i"><i>Held fixed: the correction'
                ' still applies, it just refines nothing</i></td></tr>'
                % (n + 1))
  return '\n'.join(rows)


class DispRadial(PT):
  def __init__(self):
    super(DispRadial, self).__init__()
    self.p_name = p_name
    self.p_htm = p_htm
    self.p_img = p_img
    self.p_scope = p_scope
    self.p_path = p_path
    # set here rather than in the phil: p_scope is DispRadial but the phil
    # scope is snum.DispRadial, so setup_gui's GetParam fallback would look up
    # a path that does not exist -- and it is not inside its try
    self.p_location = 'tools'
    self.p_before = 'images'
    self._load_phil()
    self.register_methods()
    # deal_with_phil is deliberately not used: the parameters live under
    # snum.DispRadial, which it cannot read into self.params, and _load_phil
    # has already adopted them. The HAR loop imports this module whatever
    # user.refinement.dispradial says, so the panel waits for the switch here.
    if OV.GetParam('user.refinement.dispradial', False):
      self.setup_gui()

  def _load_phil(self):
    phil_path = os.path.join(p_path, 'DispRadial.phil')
    with open(phil_path, 'r', encoding='utf-8') as f:
      phil = f.read()
    olx.phil_handler.adopt_phil(phil_string=phil)

  def register_methods(self):
    # OV.registerMacro has no namespace argument, so these go through olex
    # directly, the way leverage.py does
    olex.registerMacro(self.setup,
      "elements-element symbols to give a shared radial function, e.g. Br,I"
      "&;atoms-atom labels to give one each, e.g. Pd1"
      "&;n-how many powers of the variable (1..%i, default 2)" % MAX_TERMS
      + "&;basis-cos_2theta (default) or stol",
      False, "disprad")
    olex.registerMacro(self.set,
      "group-which group to set, by element symbol or atom label; omit to give"
      " every coefficient at once"
      "&;c-the coefficients, comma separated, in order c1,c2,..."
      "&;fix-also stop refining them (default False)",
      False, "disprad")
    olex.registerMacro(self.fix, "", False, "disprad")
    olex.registerMacro(self.refine, "", False, "disprad")
    olex.registerMacro(self.print_current, "", False, "disprad")
    olex.registerMacro(self.plot, "", False, "disprad")
    olex.registerMacro(self.remove, "", False, "disprad")
    olex.registerMacro(self.table,
      "file-the .dispang table, relative to the structure's folder (default"
      " <structure>.dispang)", False, "disprad")
    # what the GUI panel calls; functions rather than macros because the html
    # wants their return value
    for f in (element_list, is_on, toggle, set_terms, set_refine,
              coefficient_table, pick_table, current_source, set_source,
              set_total_cor, set_total_cor_angular, set_model, set_dirac_sea,
              anom_source, set_anom, structure_exafs, kleemiss_curves, kleemiss_ui,
              models, kleemiss_table_ui, anom_sources):
      OV.registerFunction(f, False, "disprad")

  def setup(self, *args, **kwds):
    """Turn the correction on for a set of elements or of atoms."""
    try:
      kwds = _named(args, kwds, _bare_is_atom)
    except ValueError as e:
      print(e)
      return
    elements, atoms = kwds.pop('elements', None), kwds.pop('atoms', None)
    n, basis = kwds.pop('n', None), kwds.pop('basis', None)
    if kwds:
      print('DispRadial: no such option: %s' % ', '.join(sorted(kwds)))
      return
    if elements and atoms:
      print('DispRadial: give elements or atoms, not both')
      return
    if basis is not None:
      basis = str(basis)
      if basis not in ('cos_2theta', 'stol'):
        print("DispRadial: basis must be cos_2theta or stol, got '%s'" % basis)
        return
      OV.SetParam('snum.DispRadial.basis', basis)
    # Check the selection against the structure before anything is written.
    # Setting up again clears the coefficients, so a selection that matches
    # nothing -- a typo, a label that is Sn01 rather than Sn1, "setup plot"
    # meant as "plot" -- would otherwise throw away a refined group and leave
    # the correction enabled with nothing in it.
    selection = _split(str(atoms or elements or ''))
    if selection:
      try:
        from cctbx_olex_adapter import OlexCctbxAdapter
        xs = OlexCctbxAdapter().xray_structure()
      except Exception as e:
        xs = None
        print('DispRadial: no structure to check the selection against (%s),'
              ' taking it as given' % e)
      if xs is not None:
        if _assign_groups(xs, 'atom' if atoms else 'element', selection)[1] == 0:
          print('DispRadial: nothing set up, what was there is unchanged')
          return
    if atoms:
      OV.SetParam('snum.DispRadial.mode', 'atom')
      OV.SetParam('snum.DispRadial.selection', str(atoms))
    elif elements:
      OV.SetParam('snum.DispRadial.mode', 'element')
      OV.SetParam('snum.DispRadial.selection', str(elements))
    else:
      OV.SetParam('snum.DispRadial.mode', 'element')
      OV.SetParam('snum.DispRadial.selection', '')
    if n is not None:
      n = int(n)
      if n < 1 or n > MAX_TERMS:
        print('DispRadial: n must be between 1 and %i' % MAX_TERMS)
        return
      if n > 2:
        print('DispRadial: %i terms of an unnormalised s span three decades by'
              ' the highest power; expect the coefficients to be poorly'
              ' determined' % n)
      OV.SetParam('snum.DispRadial.n_terms', n)
    # a different selection makes any stored coefficients meaningless, and the
    # hash would catch it anyway; clearing them says so plainly. Refining is
    # reset with them: setting up again and silently inheriting a fix from
    # whatever was there before is not what anyone means by it.
    OV.SetParam('snum.DispRadial.coefficients', '')
    OV.SetParam('snum.DispRadial.coefficients_hash', '')
    OV.SetParam('snum.DispRadial.esds', '')
    OV.SetParam('snum.DispRadial.refine', True)
    OV.SetParam('snum.DispRadial.enabled', True)
    self.print_current()

  def print_current(self):
    """What is set up, and what the last refinement made of it."""
    if not OV.GetParam('snum.DispRadial.enabled', False):
      print('DispRadial: not enabled')
      return
    from cctbx_olex_adapter import OlexCctbxAdapter
    xs = OlexCctbxAdapter().xray_structure()
    dc = build_correction(xs, log=False)
    if dc is None:
      print('DispRadial: enabled but nothing to refine')
      return
    try:
      esds = json.loads(OV.GetParam('snum.DispRadial.esds', '') or '[]')
    except ValueError:
      esds = []
    report(xs, dc, esds if len(esds) == dc.n_param else None)

  def set(self, *args, **kwds):
    """Put values of your own into one group, or into all of them.

    disprad.set group=Pd c=-1.8,2.0     one group, by element or atom label
    disprad.set c=-1.8,2.0,-0.3,0.1     every coefficient, group-major
    disprad.set group=Pd c=-1.8,2.0 fix=True

    Setting values does not by itself stop them being refined -- they may be a
    starting point rather than an answer. Add fix=True, or say disprad.fix.
    """
    try:
      kwds = _named(args, kwds)
    except ValueError as e:
      print(e)
      return
    group, c, fix = kwds.pop('group', None), kwds.pop('c', None), kwds.pop('fix', None)
    if kwds:
      print('DispRadial: no such option: %s' % ', '.join(sorted(kwds)))
      return
    if c is None:
      print('DispRadial: give the coefficients, e.g. disprad.set group=Pd'
            ' c=-1.8,2.0')
      return
    try:
      values = [float(v) for v in _split(str(c))]
    except ValueError:
      print("DispRadial: could not read '%s' as a list of numbers" % c)
      return
    if not OV.GetParam('snum.DispRadial.enabled', False):
      print('DispRadial: not enabled; run disprad.setup first so there are'
            ' groups to set')
      return
    if str(OV.GetParam('snum.DispRadial.mode', 'element')) == 'table':
      print('DispRadial: the angular table has no coefficients to set')
      return

    from cctbx_olex_adapter import OlexCctbxAdapter
    xs = OlexCctbxAdapter().xray_structure()
    dc = build_correction(xs, log=False)
    if dc is None:
      print('DispRadial: nothing set up to put values into')
      return
    names = getattr(dc, 'group_names', [])
    n = dc.n_terms

    if group is None:
      if len(values) != dc.n_param:
        print('DispRadial: %i coefficient(s) wanted, %i given. The order is'
              ' %s, %i term(s) each.'
              % (dc.n_param, len(values), ', '.join(names), n))
        return
      coefficients = values
    else:
      group = str(group)
      matching = [i for i, name in enumerate(names)
                  if name.upper() == group.upper()]
      if not matching:
        print("DispRadial: no group called '%s'; there is %s"
              % (group, ', '.join(names) or 'none'))
        return
      if len(values) != n:
        print('DispRadial: %i term(s) per group, %i given' % (n, len(values)))
        return
      # the ones already in place stay put, so groups can be set one at a time
      coefficients = [dc.coefficients[i] for i in range(dc.n_param)]
      g = matching[0]
      coefficients[g*n:(g + 1)*n] = values

    OV.SetParam('snum.DispRadial.coefficients', json.dumps(coefficients))
    # by hand, so no longer the output of any refinement
    OV.SetParam('snum.DispRadial.coefficients_hash', '')
    OV.SetParam('snum.DispRadial.esds', '')
    if fix is not None and str(fix).lower() in ('true', '1', 'yes'):
      OV.SetParam('snum.DispRadial.refine', False)
    self.print_current()

  def fix(self):
    """Hold the coefficients where they are; the correction still applies."""
    OV.SetParam('snum.DispRadial.refine', False)
    # they are no longer what any refinement produced, and no s.u. describes
    # a number that is not being refined
    OV.SetParam('snum.DispRadial.esds', '')
    self.print_current()

  def refine(self):
    """Let the coefficients refine again, starting from where they are."""
    if str(OV.GetParam('snum.DispRadial.mode', 'element')) == 'table':
      print("DispRadial: the angular table is held fixed; leave table mode"
            " with disprad.setup to refine a correction instead")
      return
    OV.SetParam('snum.DispRadial.refine', True)
    self.print_current()

  def table(self, *args, **kwds):
    """Hold f' and f'' at an angle-dependent table made by V2/disp_table.py.

    disprad.table                   <structure>.dispang beside the .ins
    disprad.table file=Te_MoKa.dispang
    """
    try:
      kwds = _named(args, kwds, lambda token: 'file')
    except ValueError as e:
      print(e)
      return
    name = kwds.pop('file', None)
    if kwds:
      print('DispRadial: no such option: %s' % ', '.join(sorted(kwds)))
      return
    if name is not None:
      OV.SetParam('snum.DispRadial.table_file', str(name))
    olx.DelIns(KEYWORD)  # an explicit file wins over DISPTAB
    OV.SetParam('snum.DispRadial.table_cache', False)
    path = table_path()
    try:
      read_table(path)
    except Exception as e:
      print('DispRadial: no usable table at %s (%s); make one with'
            ' V2/disp_table.py' % (path, e))
      return
    OV.SetParam('snum.DispRadial.mode', 'table')
    OV.SetParam('snum.DispRadial.coefficients', '')
    OV.SetParam('snum.DispRadial.coefficients_hash', '')
    OV.SetParam('snum.DispRadial.esds', '')
    OV.SetParam('snum.DispRadial.enabled', True)
    if not OV.GetParam('user.refinement.dispradial', False):
      print('DispRadial: set user.refinement.dispradial to True, or the'
            ' refinement will not apply the table')
    self.print_current()

  def plot(self):
    """f' and f'' against sin(theta)/lambda: flat before, curved after."""
    # imported here rather than at the top: it pulls in the whole Analysis
    # module, which is not worth doing on every Olex2 start
    from disp_radial_plot import make_plot
    make_plot()

  def remove(self):
    """Switch it off and forget the coefficients."""
    OV.SetParam('snum.DispRadial.enabled', False)
    OV.SetParam('snum.DispRadial.coefficients', '')
    OV.SetParam('snum.DispRadial.coefficients_hash', '')
    OV.SetParam('snum.DispRadial.esds', '')
    OV.SetParam('snum.DispRadial.refine', True)
    print('DispRadial: off')


disp_radial_instance = DispRadial()
