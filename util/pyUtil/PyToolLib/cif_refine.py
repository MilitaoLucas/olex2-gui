"""Refining a loaded CIF: Refine updates the CIF itself, the History is the way back.

MOCK-UP (user.refinement.refine_cif_in_place, off by default):

  start()    (from the refine macro, RunPrg.AnalyseRefinementSource)
             a CIF that is not Olex2's own gets a working copy <name>_olex2.cif, which is loaded
             the state of the CIF becomes a History entry, if it is not one already
             the CIF stays loaded; what the refinement writes goes to olex2/cif_refine/<name>/ (OV.work_file)
             only a working copy whose model was changed before its first refinement still goes through the
             exported .res, which is loaded from there
  finish()   (from RunPrg.do_refine)
             the refined block, with the refined .res embedded, replaces the structure's block in the CIF, the
             reflections stay as they are
             the CIF is loaded again, with a new History entry
             after a failed refinement the CIF is loaded again, unchanged

Design and decisions: dev-notes, dev/olex2/major-changes/cif-as-the-structure.md
"""
import os
import shutil

import olex
import olex_core
import olx
from olexFunctions import OV

import cif_block
import res_merge

SETTING = 'user.refinement.refine_cif_in_place'
WORK = 'cif_refine'
# what a refinement leaves in the working folder; NoSpherA2's tables and its history stay
_MADE = ('.ins', '.res', '.hkl', '.lst', '.fcf', '.cif', '.fab', '.sqf', '.metacif')
_DATA_FILES = ('.cif_od', '.cfx_LANA', '.cfx_LANA.cif', '_dyn.cif_cap')
_TABLES = ('.tsc', '.tscb', '.tshb')

_running = None   # between start() and finish(): dict(cif, index, block, name, work)


def switched_on():
  return bool(OV.GetParam(SETTING, False)) and OV.FileFull().lower().endswith('.cif')


def _stop(why):
  olx.Echo("The CIF is not refined: %s" % why, m="error")
  return False


def _load_cif(path, index):
  OV.Reap('%s#%s' % (path, index) if int(index) else path)


def start():
  """Get ready; True when the refinement can go ahead."""
  global _running
  _running = None
  OV.work_file = None
  from History import hist, cif_in_place_allowed, is_working_copy
  cif, index = OV.FileFull(), olx.xf.CurrentData()
  block = olx.xf.DataName(index)
  try:
    text = cif_block.get_block(cif_block.read_cif(cif), block)
  except (OSError, cif_block.CifBlockError) as err:
    return _stop(err)
  if cif_block.embedded_res(text) is None:
    return _stop("data_%s has no refinement instructions in it" % block)
  if cif_block.reflections(text) is None:
    return _stop("data_%s has no reflections in it" % block)
  if OV.GetParam('snum.refinement.program') != 'olex2.refine':
    return _stop("only olex2.refine can do this so far; choose it, or load the .res")
  now = _model()   # before anything is loaded again: it has the changes made since the CIF was loaded
  allowed, why = cif_in_place_allowed(cif, block, hist.cif_history_path())
  if not allowed and not is_working_copy(cif):
    copy = os.path.splitext(cif)[0] + '_olex2.cif'
    if os.path.exists(copy):
      return _stop("there is a working copy of it already; load %s" % os.path.basename(copy))
    settings = _settings()
    shutil.copyfile(cif, copy)
    print("%s is left as it is (%s); from now on the working copy %s is refined."
          % (os.path.basename(cif), why, os.path.basename(copy)))
    _load_cif(copy, index)
    _apply(settings)
    cif = copy
    if res_merge.changed(_model(), now):   # changed before its first refinement: the .res route takes that over
      if not hist.start_from_cif():
        return False
      return _to_files(cif, index, block, now)
  if not hist.start_from_cif():
    return False
  return _in_place(cif, index, block)


def _in_place(cif, index, block):
  """The CIF stays loaded; the refinement reads the reflections from a plain .hkl and writes into the work
  folder."""
  global _running
  settings = _settings()
  work, name = _prepare(cif)
  hkl = os.path.join(work, name + '.hkl')
  plain = cif_block.hkl_text(cif_block.get_block(cif_block.read_cif(cif), block))
  if plain is not None:
    with open(hkl, 'w', newline='\n') as f:
      f.write(plain)
  else:
    olex.m("export '%s'" % hkl)
    print("The reflections are used as Olex2 exports them, possibly on another scale.")
  if not os.path.exists(hkl):
    return _stop("its reflections could not be exported to %s" % work)
  olx.HKLSrc(hkl)
  _running = dict(cif=cif, index=index, block=block, name=name, work=work, settings=settings, in_place=True)
  OV.work_file = os.path.join(work, name)
  return True


def _model():
  """The loaded model as Olex2 writes it, see res_merge."""
  folder = os.path.join(OV.StrDir(), WORK)
  os.makedirs(folder, exist_ok=True)
  path = os.path.join(folder, 'model.tmp.res')
  olex.m("file '%s'" % path)
  with open(path, encoding='utf-8', errors='surrogateescape') as f:
    text = f.read()
  os.remove(path)
  return text


def _prepare(cif):
  """The work folder, emptied of what an earlier refinement left, with the tables and measured data of the
  structure: (folder, name)."""
  src, src_olex2 = OV.FilePath(), OV.StrDir()
  work, name = work_place()
  work_olex2 = os.path.join(work, 'olex2')
  os.makedirs(work_olex2, exist_ok=True)
  for path in [os.path.join(work, name + e) for e in _MADE] + \
      [os.path.join(work_olex2, name + e) for e in ('.hist6', '.phil', '.metacif')]:
    if os.path.exists(path):
      os.remove(path)
  for e in _TABLES:
    here, there = os.path.join(src, name + e), os.path.join(work, name + e)
    if os.path.exists(here) and not os.path.exists(there):
      shutil.copy2(here, there)
  for e in _DATA_FILES:
    here = data_file(src, (name, os.path.splitext(os.path.basename(cif))[0]), e)
    if here and not os.path.exists(os.path.join(work, name + e)):
      shutil.copy2(here, os.path.join(work, name + e))
  for e, there in (('.metacif', work_olex2),):
    here = os.path.join(src_olex2, name + e)
    if os.path.exists(here):
      shutil.copy2(here, there)
  return work, name


def _to_files(cif, index, block, now):
  global _running
  settings = _settings()
  work, name = _prepare(cif)
  res, hkl = os.path.join(work, name + '.res'), os.path.join(work, name + '.hkl')
  OV.Reap('%s#%s' % (cif, index) if int(index) else cif, no_save=True)
  then = _model()
  olex.m("export '%s'" % hkl)
  if not os.path.exists(res) or not os.path.exists(hkl):
    return _stop("its instructions and reflections could not be exported to %s" % work)
  if res_merge.changed(then, now):
    with open(res, encoding='utf-8', errors='surrogateescape', newline='') as f:
      own = f.read()
    try:
      own = res_merge.merge(then, now, own)
    except ValueError as err:
      return _stop(err)
    with open(res, 'w', encoding='utf-8', errors='surrogateescape', newline='') as f:
      f.write(own)
  plain = cif_block.hkl_text(cif_block.get_block(cif_block.read_cif(cif), block))
  if plain is not None:
    with open(hkl, 'w', newline='\n') as f:
      f.write(plain)
  else:
    print("The reflections are used as Olex2 exports them, possibly on another scale.")
  _running = dict(cif=cif, index=index, block=block, name=name, work=work, settings=settings)
  OV.Reap(res)
  if os.path.normcase(OV.FileFull()) != os.path.normcase(res):
    _running = None
    return _stop("%s could not be loaded" % res)
  olx.HKLSrc(hkl)
  _apply(settings)
  return True


def data_file(folder, names, ext):
  """The measured data file (.cif_od, ...) next to the CIF: under the structure's or the CIF's name, or, for a
  working copy, under the name of the CIF it was made from. None if there is none."""
  for name in names:
    for n in (name, name[:-len('_olex2')] if name.endswith('_olex2') else name):
      path = os.path.join(folder, n + ext)
      if os.path.exists(path):
        return path
  return None


def finish(refined):
  """After the refinement; refined: it gave a result. Always ends with the CIF loaded."""
  global _running
  run, _running = _running, None
  OV.work_file = None
  if run is None:
    return
  from History import hist
  new = None
  settings = _settings()
  if refined:
    made = os.path.join(run['work'], run['name'] + '.cif')
    try:
      text = cif_block.read_cif(made)
      new = cif_block.get_block(text, cif_block.blocks(text)[0][0])
      old = cif_block.get_block(cif_block.read_cif(run['cif']), run['block'])
      new = cif_block.refined_block(old, new, run['block'])
      if run.get('in_place'):   # nothing merged the refined .res in: the block would keep the old one
        with open(os.path.join(run['work'], run['name'] + '.res'), encoding='utf-8', errors='surrogateescape') as f:
          new = cif_block.set_embedded_res(new, f.read())
    except (OSError, IndexError, cif_block.CifBlockError) as err:
      new = None
      olx.Echo("The refinement made no CIF that could be taken over: %s" % err, m="error")
  _load_cif(run['cif'], run['index'])
  if new is None:
    _apply(run['settings'])
    if not refined:
      olx.Echo("The refinement gave no result%s." % _likely_reason(run), m="error")
    print("%s is unchanged." % os.path.basename(run['cif']))
    return
  # the settings as the refinement left them, R factors and all: the new entry keeps them
  _apply(settings)
  entry = hist.write_refined_cif_block(new, work=(run['work'], run['name']))
  if entry:
    OV.Reap(_path(run), no_save=True)   # shows the refined model
    _apply(settings)
    print("%s now holds the refined structure; the state before is in the History." % os.path.basename(run['cif']))


def _likely_reason(run):
  if OV.GetHeaderParam('ED.refinement.method', 'Kinematic') == 'N-Beam' and \
      not any(os.path.exists(os.path.join(run['work'], run['name'] + e)) for e in _DATA_FILES):
    return ": N-Beam needs the measured data (.cif_od or .cfx_LANA) next to the CIF"
  return ""


def _path(run):
  return '%s#%s' % (run['cif'], run['index']) if int(run['index']) else run['cif']


def work_place():
  """(folder, name) the loaded CIF is refined in; NoSpherA2 keeps its tables there."""
  name = OV.ModelSrc()
  return os.path.join(OV.StrDir(), WORK, name), name


def refining():
  """Whether what is loaded now is the CIF start() got ready, or its working .res (and not something loaded after
  a start() that led to no refinement)."""
  if _running is None:
    return False
  loaded = _running['cif'] if _running.get('in_place') else os.path.join(_running['work'], _running['name'] + '.res')
  if os.path.normcase(olx.FileFull()) == os.path.normcase(loaded):
    return True
  OV.work_file = None
  return False


# ------------------------------------------------------------ settings, which loading another file resets

def _settings():
  """The structure's settings as they are now: (settings text, {header key: value})."""
  from History import get_snum_data
  header = {}

  def walk(d, path):
    if not isinstance(d, dict):
      return
    if path and d.get('value'):
      header[path] = d['value']
    for k, v in (d.get('fields') or {}).items():
      header['%s.%s' % (path, k) if path else k] = v
    for k, v in d.items():
      if isinstance(v, dict) and k != 'fields':
        walk(v, '%s.%s' % (path, k) if path else k)
  walk(olex_core.GetStoredParams() or {}, '')
  return (get_snum_data() or b'').decode('utf-8'), header


def _apply(settings):
  phil, header = settings
  if phil:
    olx.phil_handler.reset_scope('snum', rebuild_index=True)
    olx.phil_handler.update(phil_string=phil)
  for k, v in header.items():
    olex_core.SetStoredParam(k, v)
