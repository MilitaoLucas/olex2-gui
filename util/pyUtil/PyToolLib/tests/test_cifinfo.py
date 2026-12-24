"""
PyToolLib/tests/test_cifinfo.py: CifInfo.py (MergeCif, ExtractCifInfo, CifTools) outside Olex2.

Olex2 itself (olx, olex, OV, gui, History ...) is replaced by small fakes; cctbx (iotbx.cif) and
References are the real ones. A structure lives in a temporary folder: x.res, the refinement's x.cif,
olex2/ for the metacif. OV.CifMerge is recorded, not run (it is C++).

  D:/Python38/python.exe -m unittest discover -s util/pyUtil/PyToolLib/tests -p test_cifinfo.py
"""
import io
import os
import pickle
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
PYTOOLLIB = os.path.dirname(HERE)
OLEX2_DIR = os.path.dirname(os.path.dirname(os.path.dirname(PYTOOLLIB)))
sys.path.insert(0, os.path.join(PYTOOLLIB, 'checks', 'tests'))
import _env  # noqa: E402
_env.setup()


class FakeOV(object):
  """The parts of olexFunctions.OV that CifInfo uses."""
  folder = None          # the structure folder
  name = 'x'
  ext = 'res'
  params = {}
  merges = []            # the argument lists OV.CifMerge was given
  registered = []        # (function name, namespace)
  cif_items = {}

  @classmethod
  def reset(cls, folder, ext='res'):
    cls.folder, cls.ext = folder, ext
    cls.params = {'snum.refinement.use_solvent_mask': False, 'snum.metadata.force_metacif': False}
    cls.merges = []
    cls.cif_items = {}

  # files
  @classmethod
  def FileFull(cls): return os.path.join(cls.folder, '%s.%s' % (cls.name, cls.ext))
  @classmethod
  def FilePath(cls): return cls.folder
  @classmethod
  def FileName(cls): return cls.name
  @classmethod
  def FileExt(cls): return cls.ext
  @classmethod
  def ModelSrc(cls, force_cif_data=False): return cls.name
  @classmethod
  def StructureName(cls): return cls.name
  @classmethod
  def StrDir(cls): return os.path.join(cls.folder, 'olex2')
  @classmethod
  def HKLSrc(cls): return os.path.join(cls.folder, cls.name + '.hkl')
  @classmethod
  def BaseDir(cls): return OLEX2_DIR
  @classmethod
  def DataDir(cls): return os.path.join(cls.folder, 'datadir')
  @staticmethod
  def file_ChangeExt(path, ext): return os.path.splitext(path)[0] + '.' + ext
  @staticmethod
  def ListFiles(pattern):
    import glob
    return glob.glob(pattern)
  @staticmethod
  def standardizePath(p): return p.replace('\\', '/')

  # settings
  @classmethod
  def GetParam(cls, name, default=None): return cls.params.get(name, default)
  @classmethod
  def SetParam(cls, name, value): cls.params[name] = value
  @classmethod
  def get_cif_item(cls, key, default=None): return cls.cif_items.get(key, default)
  @classmethod
  def set_cif_item(cls, key, value): cls.cif_items[key] = value
  @staticmethod
  def get_bool_from_any(v): return v not in (False, 'False', 'false', 0, '0', None)

  # the program
  @staticmethod
  def IsDebugging(): return False
  @staticmethod
  def GetProgramVersionByName(name, returnFlag=False): return ('1.5-test', False) if returnFlag else '1.5-test'
  @staticmethod
  def GetTag(): return '1.5-test'
  @staticmethod
  def GetCompilationInfo(): return 'test build'
  @staticmethod
  def GetSVNVersion(): return 1
  @staticmethod
  def IsEDData(): return False
  @staticmethod
  def IsEDRefinement(): return False
  @staticmethod
  def IsNoSpherA2(): return False
  @staticmethod
  def GetCifMergeFilesList(): return []
  @staticmethod
  def getCompatibleProgramName(name): return name

  @classmethod
  def CifMerge(cls, merge_with):
    cls.merges.append(list(merge_with))

  @classmethod
  def registerFunction(cls, f, *args):
    cls.registered.append((getattr(f, '__name__', str(f)), args[1] if len(args) > 1 else ''))

  @staticmethod
  def registerMacro(*args): pass
  @staticmethod
  def UpdateHtml(): pass
  @staticmethod
  def write_to_olex(*args): pass


FAKED = ('olx', 'olex', 'gui', 'olexFunctions', 'variableFunctions', 'userDictionaries', 'ExternalPrgParameters',
         'History', 'twin_details', 'CifInfo', 'ArgumentParser')
_saved = {}
CifInfo = None


def setUpModule():
  """The fakes are in sys.modules only while these tests run: other test modules need the real gui etc."""
  global CifInfo
  for name in FAKED:
    _saved[name] = sys.modules.pop(name, None)
  _install_fakes()
  if PYTOOLLIB not in sys.path:
    sys.path.insert(0, PYTOOLLIB)
  import CifInfo as module
  CifInfo = module


def tearDownModule():
  for name in FAKED:
    sys.modules.pop(name, None)
    if _saved.get(name) is not None:
      sys.modules[name] = _saved[name]


def _install_fakes():
  olx = types.ModuleType('olx')
  olx.cif_model = None
  olx.SetVar = lambda *a: None
  olx.HasGUI = lambda: 'false'
  olx.Ins = lambda what: 'n/a'
  olx.xf = types.SimpleNamespace(exptl=types.SimpleNamespace(Temperature=lambda: 'n/a', Size=lambda: '0x0x0'))
  sys.modules['olx'] = olx
  olex = types.ModuleType('olex')
  olex.m = lambda *a: None
  sys.modules['olex'] = olex
  gui = types.ModuleType('gui')
  gui.tools = types.SimpleNamespace(find_movie_folder=lambda directory, directory_l: (None, []))
  sys.modules['gui'] = gui
  sys.modules['olexFunctions'] = types.SimpleNamespace(OV=FakeOV)
  sys.modules['variableFunctions'] = types.ModuleType('variableFunctions')
  ud = types.ModuleType('userDictionaries')
  ud.people = None
  ud.localList = types.SimpleNamespace(dictionary={'diffractometers': {}})
  sys.modules['userDictionaries'] = ud
  epp = types.ModuleType('ExternalPrgParameters')
  epp.get_program_dictionaries = lambda: (None, None)
  epp.get_managed_reference_set = lambda: set()
  sys.modules['ExternalPrgParameters'] = epp
  history = types.ModuleType('History')
  history.tree = None
  sys.modules['History'] = history
  twin = types.ModuleType('twin_details')
  twin.update_metacif = lambda: None
  sys.modules['twin_details'] = twin


REFINEMENT_CIF = """data_x
_audit_creation_method 'olex2.refine'
_cell_length_a 10.0
_computing_structure_refinement 'olex2.refine 1.5'
"""


def quiet(f, *args, **kwargs):
  """Call f with its prints caught; returns (result, printed text)."""
  out = io.StringIO()
  with redirect_stdout(out):
    result = f(*args, **kwargs)
  return result, out.getvalue()


class Structure(unittest.TestCase):
  """A fresh structure folder for every test: x.res and a refinement x.cif just written after it."""

  def setUp(self):
    self.dir = tempfile.mkdtemp(prefix='cifinfo_')
    os.mkdir(os.path.join(self.dir, 'olex2'))
    os.mkdir(os.path.join(self.dir, 'datadir'))
    FakeOV.reset(self.dir)
    sys.modules['olx'].cif_model = None
    CifInfo.ExtractCifInfo.last = None
    with open(os.path.join(self.dir, 'x.res'), 'w') as f:
      f.write('TITL x\nCELL 0.71073 10 10 10 90 90 90\nEND\n')
    self.cif = os.path.join(self.dir, 'x.cif')
    with open(self.cif, 'w') as f:
      f.write(REFINEMENT_CIF)

  def tearDown(self):
    shutil.rmtree(self.dir, ignore_errors=True)

  def metacif(self):
    return os.path.join(self.dir, 'olex2', 'x.metacif')


class MergeCifTest(Structure):

  def test_merge_writes_metacif_and_merges_it(self):
    quiet(CifInfo.MergeCif, edit=False, force_create=False, evaluate_conflicts=False)
    self.assertEqual(len(FakeOV.merges), 1)
    self.assertEqual([m.split('&')[0] for m in FakeOV.merges[0]], [self.metacif()])
    with open(self.metacif()) as f:
      text = f.read()
    self.assertIn('_audit_creation_date', text)
    self.assertIn('_computing_publication_material', text)

  def test_each_merge_has_its_own_list(self):
    """The default merge list was shared: every merge of a session added the metacif once more."""
    for _ in range(3):
      quiet(CifInfo.MergeCif, edit=False, force_create=False, evaluate_conflicts=False)
    self.assertEqual([len(m) for m in FakeOV.merges], [1, 1, 1])

  def test_caller_list_left_alone(self):
    extra = os.path.join(self.dir, 'z-score.cif')
    mine = [extra]
    quiet(CifInfo.MergeCif, merge_with=mine, edit=False, force_create=False, evaluate_conflicts=False)
    self.assertEqual(mine, [extra])
    self.assertEqual(FakeOV.merges[0][0], extra)
    self.assertEqual(len(FakeOV.merges[0]), 2)

  def test_loaded_cif_is_never_merged_into(self):
    """With a CIF loaded, the merge used to rewrite that very file."""
    FakeOV.ext = 'cif'
    before = open(self.cif).read()
    _, out = quiet(CifInfo.MergeCif, edit=False, force_create=True)
    self.assertEqual(FakeOV.merges, [])
    self.assertEqual(open(self.cif).read(), before)
    self.assertIn('loaded CIF', out)
    self.assertFalse(os.path.exists(self.metacif()))

  def test_out_of_date_cif_not_merged(self):
    old = time.time() - 3600
    os.utime(self.cif, (old, old))
    quiet(CifInfo.MergeCif, edit=False, force_create=False)
    self.assertEqual(FakeOV.merges, [])

  def test_ed_papers_cited_while_used(self):
    """N-Beam for a dynamical refinement, the absorption paper only when the refinement says it was applied."""
    def cited(ed, absorption):
      with open(self.cif, 'w') as f:
        f.write(REFINEMENT_CIF + ("_olex2_refine_ed_absorption exact\n" if absorption else ''))
      with mock.patch.object(FakeOV, 'IsEDRefinement', staticmethod(lambda: ed)):
        quiet(CifInfo.MergeCif, edit=False, force_create=True, evaluate_conflicts=False)
      text = ''.join(open(self.metacif()).read().split())
      return 'Dolomanov,O.V.,Pr' in text, 'Colmey,B.' in text
    self.assertEqual(cited(True, True), (True, True))
    self.assertEqual(cited(True, False), (True, False))
    self.assertEqual(cited(True, True), (True, True))
    self.assertEqual(cited(False, False), (False, False))

  def test_one_refresh_per_merge(self):
    """MergeCif and the ExtractCifInfo it makes both refreshed the managed items."""
    calls = []
    original = CifInfo.CifTools.update_manageable

    def counting(self_):
      calls.append(1)
      return original(self_)
    CifInfo.CifTools.update_manageable = counting
    try:
      quiet(CifInfo.MergeCif, edit=False, force_create=False, evaluate_conflicts=False)
    finally:
      CifInfo.CifTools.update_manageable = original
    # once in CifTools.__init__ of the merge, once at the end of ExtractCifInfo.run (it reads the sources)
    self.assertEqual(len(calls), 2)

  def test_spy_functions_registered_once(self):
    before = len(FakeOV.registered)
    for _ in range(2):
      quiet(CifInfo.MergeCif, edit=False, force_create=False, evaluate_conflicts=False)
    self.assertEqual(len(FakeOV.registered), before)
    names = [n for n, ns in FakeOV.registered if ns == 'extractcifinfo']
    # registered at import (this module may have been imported more than once by unittest discovery)
    self.assertIn('conflict_evaluation', names)
    self.assertIn('reset_conflicts', names)

  def test_conflict_evaluation_with_a_loaded_cif(self):
    """spy.extractcifinfo.conflict_evaluation crashed (no evaluate_conflicts) when a CIF was loaded."""
    FakeOV.ext = 'cif'
    quiet(CifInfo.conflict_evaluation, True)
    eci = CifInfo.ExtractCifInfo(run=True)
    self.assertEqual(eci.conflict_d, {})
    eci.conflict_evaluation(True)


class MetacifTest(Structure):

  def test_unreadable_metacif_kept_aside(self):
    with open(self.metacif(), 'w') as f:
      f.write("data_x\n_a 'unclosed\n_b ;\n")
    _, out = quiet(CifInfo.MergeCif, edit=False, force_create=False, evaluate_conflicts=False)
    self.assertTrue(os.path.exists(self.metacif() + '.unreadable'))
    self.assertIn('Could not read the metadata file', out)
    self.assertEqual(len(FakeOV.merges), 1)  # the merge went on with a fresh metacif

  def test_metacif_values_survive(self):
    with open(self.metacif(), 'w') as f:
      f.write("data_x\n_exptl_crystal_colour_primary red\n_exptl_crystal_description block\n")
    quiet(CifInfo.MergeCif, edit=False, force_create=False, evaluate_conflicts=False)
    with open(self.metacif()) as f:
      text = f.read()
    self.assertIn('_exptl_crystal_description', text)
    self.assertIn("_exptl_crystal_colour", text)

  def test_state_cache(self):
    path = os.path.join(self.dir, 'state.pickle')
    self.assertIsNone(CifInfo._load_state(path))
    with open(path, 'wb') as f:
      f.write(b'not a pickle')
    state, out = quiet(CifInfo._load_state, path)
    self.assertIsNone(state)
    self.assertIn('not read', out)
    files = CifInfo.MetacifFiles()
    files.curr_abs = (1.0, 'a.abs')
    with open(path, 'wb') as f:
      pickle.dump(files, f)
    self.assertEqual(CifInfo._load_state(path).curr_abs, (1.0, 'a.abs'))


class SourcesTest(Structure):

  def eci(self):
    return quiet(CifInfo.ExtractCifInfo, evaluate_conflicts=False)[0]

  def test_exclude_cif_items_removes_neighbours(self):
    """Deleting while walking the block skipped the item after each deleted one."""
    import iotbx.cif
    block = list(iotbx.cif.reader(input_string="""data_d
_cell_length_a 1
_cell_length_b 2
_cell_angle_alpha 90
_diffrn_measurement_device_type 'Kappa'
_symmetry_space_group_name_H-M 'P 1'
_atom_type_symbol C
""").model().values())[0]
    self.eci().exclude_cif_items(block)
    self.assertEqual(list(block.keys()), ['_diffrn_measurement_device_type'])

  def test_definition_file_curly_quotes(self):
    path = os.path.join(self.dir, 'def.cif')
    with open(path, 'w', encoding='utf-8') as f:
      f.write("_diffrn_measurement_device_type \u2018Kappa \u201cAPEX\u201d\u2019\n")
    block = CifInfo.read_definition_cif(path)
    self.assertEqual(block['_diffrn_measurement_device_type'], 'Kappa "APEX"')
    with open(path, 'wb') as f:  # a Windows editor
      f.write("_diffrn_radiation_monochromator \u201cgraphite\u201d\n".encode('cp1252'))
    self.assertEqual(CifInfo.read_definition_cif(path)['_diffrn_radiation_monochromator'], 'graphite')

  def test_get_def_accepts_unknown_programs(self):
    with open(os.path.join(self.dir, 'datadir', 'cif_info.def'), 'w') as f:
      f.write("_computing_data_collection 'APEX'\n=sad=2016/2=     'SADABS-2016/2'\n=newprog=1.0=     'New 1.0'\n=bad\n")
    eci = self.eci()
    versions = eci.get_def()
    self.assertIn('2016/2', versions['sad'])
    self.assertEqual(versions['newprog']['1.0'].strip(), "'New 1.0'")

  def test_sort_out_path_newest_then_parent(self):
    eci = self.eci()
    eci.userInputVariables = None
    old, new = os.path.join(self.dir, 'old.abs'), os.path.join(self.dir, 'new.abs')
    for p, age in ((old, 100), (new, 0)):
      open(p, 'w').close()
      os.utime(p, (time.time() - age, time.time() - age))
    p, pp, update = eci.sort_out_path(self.dir, 'abs')
    self.assertEqual(p, new.replace('\\', '/'))
    self.assertTrue(update)
    # the same file again: nothing to update
    self.assertFalse(eci.sort_out_path(self.dir, 'abs')[2])
    # nothing here, one in the parent folder
    sub = os.path.join(self.dir, 'sub')
    os.mkdir(sub)
    p, _, _ = eci.sort_out_path(sub, 'p4p')
    self.assertIsNone(p)
    open(os.path.join(self.dir, 'x.p4p'), 'w').close()
    p, _, _ = eci.sort_out_path(sub, 'p4p')
    self.assertTrue(p.endswith('x.p4p'))
    self.assertEqual(eci.sort_out_path(self.dir, 'no such tool'), (None, None, None))

  def test_sort_out_path_named_after_hkl(self):
    eci = self.eci()
    eci.userInputVariables = None
    open(os.path.join(self.dir, 'x.cif_od'), 'w').close()
    open(os.path.join(self.dir, 'other.cif_od'), 'w').close()
    p, _, _ = eci.sort_out_path(self.dir, 'cif_od')
    self.assertTrue(p.endswith('/x.cif_od'))

  def test_absorption_text_keeps_cif_lambda(self):
    eci = self.eci()
    text = eci.prepare_exptl_absorpt_process_details(
      {'abs_type': 'SADABS', 'version': 'SADABS-2016/2', 'R_name': 'wR2(int)', 'Rint_before': '0.1',
       'Rint_after': '0.05', 'ratiominmax': '0.8', 'lambda_correction': '0.0015'}, 'SADABS-2016/2')
    self.assertIn('The \\l/2 correction factor is 0.0015.', text)
    self.assertEqual(eci.prepare_exptl_absorpt_process_details({'abs_type': 'other'}, ''), '')

  def test_temperature_from_ins(self):
    eci = self.eci()
    exptl = sys.modules['olx'].xf.exptl
    try:
      exptl.Temperature = lambda: '-173(2)'
      self.assertEqual(eci.temperature_from_ins(), '100(2)')
      exptl.Temperature = lambda: '-173.0'
      self.assertEqual(eci.temperature_from_ins(), '100.15')
      exptl.Temperature = lambda: 'n/a'
      self.assertIsNone(eci.temperature_from_ins())
    finally:
      exptl.Temperature = lambda: 'n/a'


class TextTest(unittest.TestCase):

  def test_unicode_to_cif(self):
    self.assertEqual(CifInfo.unicode_to_cif('M\u00fcller'), ('M\\"uller', []))
    self.assertEqual(CifInfo.unicode_to_cif('\u03b1 \u00b0 \u2013'), ('\\a \\% --', []))
    text, unknown = CifInfo.unicode_to_cif('\u4e2d')
    self.assertEqual((text, unknown), ('?', ['\u4e2d']))

  def test_cif_text_reports_unknown(self):
    text, out = quiet(CifInfo.cif_text, 'a\u4e2d', '_x')
    self.assertEqual(text, 'a?')
    self.assertIn('_x', out)
    self.assertEqual(CifInfo.cif_text(3), 3)


if __name__ == '__main__':
  unittest.main()
