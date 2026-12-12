"""
PyToolLib/tests/test_cif_history.py: the History when a structure is refined straight from its CIF (in place).
A node keeps the CIF data block without its reflections, the reflections are stored once, and Revert writes
the whole old block back; other blocks of the file and the .res way of working stay as they were.

Olex2 (olx, olex, OV ...) is replaced by small fakes; History.py and cif_block.py are the real ones.

  D:/Python38/python.exe -m unittest discover -s util/pyUtil/PyToolLib/tests -p test_cif_history.py
"""
import io
import os
import pickle
import shutil
import sys
import tempfile
import types
import unittest
import zlib
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PYTOOLLIB = os.path.dirname(HERE)

RES = "TITL x in P-1\nCELL 0.71073 5 6 7 90 90 90\nFVAR %s\nHKLF 4\nEND"


def block_x(fvar='1.0', r1='0.05', creator='Olex2 1.5'):
  return """data_x
_audit_creation_method '%s'
_refine_ls_R_factor_gt %s
loop_
  _diffrn_refln_index_h
  _diffrn_refln_index_k
  _diffrn_refln_index_l
  _diffrn_refln_intensity_net
  _diffrn_refln_intensity_u
 1 0 0 10.5 1.2
 0 1 0 20.25 2.1

_iucr_refine_instructions_details
;
%s
;
""" % (creator, r1, RES % fvar)

BLOCK_Y = "data_y\n_cell_length_a 7\n"


class FakeOV(object):
  folder = None
  ext = 'cif'
  params = {}
  reaped = []

  @classmethod
  def FileFull(cls): return os.path.join(cls.folder, 'x.' + cls.ext)
  @classmethod
  def FilePath(cls): return cls.folder
  @classmethod
  def FileName(cls): return 'x'
  @classmethod
  def ModelSrc(cls): return 'x'
  @classmethod
  def StrDir(cls): return os.path.join(cls.folder, 'olex2')
  @classmethod
  def HKLSrc(cls): return os.path.join(cls.folder, 'x.hkl') if cls.ext != 'cif' else ''
  @classmethod
  def BaseDir(cls): return cls.folder
  @classmethod
  def DataDir(cls): return cls.folder
  @classmethod
  def GetParam(cls, name, default=None): return cls.params.get(name, default)
  @classmethod
  def SetParam(cls, name, value): cls.params[name] = value
  @staticmethod
  def IsClientMode(): return False
  @staticmethod
  def IsNoSpherA2(): return False
  @staticmethod
  def FindValue(name, default=None): return default
  @classmethod
  def Reap(cls, path, no_save=False): cls.reaped.append(path)
  @staticmethod
  def registerFunction(*a, **k): pass
  @staticmethod
  def getCompatibleProgramName(name): return name
  @classmethod
  def set_refinement_program(cls, prg, method): cls.params['snum.refinement.program'] = prg
  @staticmethod
  def set_solution_program(prg, method): pass
  @staticmethod
  def HasGUI(): return False


FAKED = ('olx', 'olex', 'olexFunctions', 'variableFunctions', 'FileSystem', 'History', 'ArgumentParser',
         'cif_block', 'cif_refine', 'olex_core')
_saved = {}
History = None


def setUpModule():
  global History
  for name in FAKED:
    _saved[name] = sys.modules.pop(name, None)
  olx = types.ModuleType('olx')
  olx.xf = types.SimpleNamespace(DataName=lambda i: 'x', CurrentData=lambda: 0)
  olx.Echo = lambda *a, **k: None
  olx.File = lambda *a: None
  sys.modules['olx'] = olx
  olex = types.ModuleType('olex')
  olex.f = lambda *a: ''
  olex.m = lambda *a: None
  sys.modules['olex'] = olex
  sys.modules['olex_core'] = types.ModuleType('olex_core')
  sys.modules['olexFunctions'] = types.SimpleNamespace(OV=FakeOV)
  vf = types.ModuleType('variableFunctions')

  def Pickle(item, path):
    with open(path, 'wb') as f:
      pickle.dump(item, f)

  def unPickle(path):
    with open(path, 'rb') as f:
      return pickle.load(f)
  vf.Pickle, vf.unPickle = Pickle, unPickle
  sys.modules['variableFunctions'] = vf
  sys.modules['FileSystem'] = types.ModuleType('FileSystem')
  FakeOV.folder = tempfile.gettempdir()   # History() looks at the loaded file when it is imported
  if PYTOOLLIB not in sys.path:
    sys.path.insert(0, PYTOOLLIB)
  import History as module
  History = module


def tearDownModule():
  for name in FAKED:
    sys.modules.pop(name, None)
    if _saved.get(name) is not None:
      sys.modules[name] = _saved[name]


def quiet(f, *a, **k):
  out = io.StringIO()
  with redirect_stdout(out):
    r = f(*a, **k)
  return r, out.getvalue()


class CifHistory(unittest.TestCase):

  def setUp(self):
    self.dir = tempfile.mkdtemp(prefix='cifhist_')
    os.mkdir(os.path.join(self.dir, 'olex2'))
    FakeOV.folder, FakeOV.ext = self.dir, 'cif'
    FakeOV.params = {'snum.refinement.program': 'olex2.refine', 'snum.refinement.method': 'Gauss-Newton',
                     'snum.refinement.last_R1': '0.05', 'snum.refinement.last_wR2': '0.12'}
    FakeOV.reaped = []
    History.tree = None
    self.cif = os.path.join(self.dir, 'x.cif')
    self.hist6 = os.path.join(self.dir, 'olex2', 'x.hist6')
    self.write(block_x())
    open(self.hist6, 'wb').close()   # Olex2 has a History for this structure already

  def tearDown(self):
    shutil.rmtree(self.dir, ignore_errors=True)

  def write(self, block, other=BLOCK_Y):
    with open(self.cif, 'w', newline='') as f:
      f.write("# test\n" + block + other)

  def read(self):
    with open(self.cif, newline='') as f:
      return f.read()

  def refine(self, fvar, r1):
    """What a refinement in the CIF does with its result."""
    FakeOV.params['snum.refinement.last_R1'] = r1
    return quiet(History.hist.write_refined_cif_block, block_x(fvar, r1))[0]

  def test_files_of_a_block(self):
    f = History.CifHistoryFiles(self.cif, 'x')
    self.assertIn(b'#olex2_history', f.block_data)
    self.assertNotIn(b'20.25 2.1', f.block_data)
    self.assertIn(b'20.25 2.1', f.hkl_data)
    self.assertEqual(f.res_data.decode(), RES % '1.0')
    self.assertTrue(f.hkl_digest.startswith('cif-'))

  def test_nodes_keep_blocks_reflections_once(self):
    first = self.refine('0.98', '0.045')
    second = self.refine('0.97', '0.041')
    tree = History.tree
    self.assertNotEqual(first, second)
    nodes = [n for n in tree._full_index.values() if getattr(n, 'cif_block', None)]
    self.assertGreaterEqual(len(nodes), 2)
    self.assertEqual(len(tree.hklFiles), 1)   # the same reflections, stored once
    node = tree._full_index[second]
    self.assertIn('FVAR 0.97', zlib.decompress(node.res).decode())   # node.res: the embedded instructions
    self.assertEqual(node.cif_block_name, 'x')
    # the CIF as it was before the first refinement in it is kept with the originals
    self.assertTrue(os.path.exists(os.path.join(self.dir, 'olex2', 'originals', 'x.cif')))

  def test_revert_writes_the_whole_block_back(self):
    first = self.refine('0.98', '0.045')
    state_first = self.read()
    self.refine('0.97', '0.041')
    self.assertNotEqual(self.read(), state_first)
    quiet(History.hist.revert_history, first)
    self.assertEqual(self.read(), state_first)       # block, reflections and the other block: all as before
    self.assertEqual(FakeOV.reaped[-1], self.cif)
    self.assertEqual(History.tree.active_node.name, first)

  def test_revert_restores_changed_reflections(self):
    first = self.refine('0.98', '0.045')
    state_first = self.read()
    self.write(block_x('0.97', '0.041').replace('20.25', '99.99'))
    quiet(History.hist.create_history)
    self.assertEqual(len(History.tree.hklFiles), 2)
    quiet(History.hist.revert_history, first)
    self.assertEqual(self.read(), state_first)

  def test_no_history_for_a_foreign_cif(self):
    self.write(block_x(creator='SHELXL-2018/3'))
    name, out = quiet(History.hist.create_history)
    self.assertIsNone(name)
    self.assertIn('not written by Olex2', out)
    before = self.read()
    name, out = quiet(History.hist.write_refined_cif_block, block_x('0.9', '0.04'))
    self.assertIsNone(name)
    self.assertIn('The CIF is not changed', out)
    self.assertEqual(self.read(), before)

  def test_no_history_without_an_olex2_history(self):
    os.remove(self.hist6)
    name, out = quiet(History.hist.create_history)
    self.assertIsNone(name)
    self.assertIn('no History', out)

  def test_res_node_is_not_reverted_into_the_cif(self):
    # an entry made the old way, from a .res, while the CIF is loaded now
    FakeOV.ext = 'res'
    with open(os.path.join(self.dir, 'x.res'), 'w') as f:
      f.write(RES % '1.1')
    with open(os.path.join(self.dir, 'x.hkl'), 'w') as f:
      f.write('   1   0   0   10.50    1.20\n   0   0   0    0.00    0.00\n')
    res_node, _ = quiet(History.hist.create_history)
    FakeOV.ext = 'cif'
    self.refine('0.98', '0.045')
    before = self.read()
    _, out = quiet(History.hist.revert_history, res_node)
    self.assertIn('made from a .res file', out)
    self.assertEqual(self.read(), before)

  def test_revert_to_original(self):
    original = self.read()
    self.refine('0.98', '0.045')
    self.refine('0.97', '0.041')
    self.write(block_x('0.97', '0.041'), other="data_y\n_cell_length_a 8\n")   # another block changed meanwhile
    _, out = quiet(History.hist.revert_to_original)
    self.assertIn('back as Olex2 first found it', out)
    now = self.read()
    self.assertEqual(now[:now.index('data_y')], original[:original.index('data_y')])   # block x as it first was
    self.assertTrue(now.endswith("_cell_length_a 8\n"))                               # block y left alone

  def test_revert_to_original_without_a_copy(self):
    _, out = quiet(History.hist.revert_to_original)
    self.assertIn('No original', out)

  def test_history_survives_saving(self):
    first = self.refine('0.98', '0.045')
    with open(self.hist6, 'rb') as f:
      tree = pickle.load(f)
    self.assertIsNotNone(tree._full_index[first].cif_block)


class FromCif(CifHistory):
  """start_from_cif: the state of a CIF becomes an entry before it is refined."""

  def fresh(self):
    os.remove(self.hist6)
    History.tree = None

  def start(self):
    return quiet(History.hist.start_from_cif)[0]

  def test_new_history_then_refine_and_back(self):
    self.fresh()
    self.write(block_x('1.0', creator='SHELXL'))
    before = self.read()
    self.assertTrue(self.start())
    first = History.tree.active_node.name
    self.assertTrue(self.start())   # the same state again: no second entry
    self.assertEqual(len(History.tree.link_table), 2)
    self.assertIsNone(quiet(History.hist.write_refined_cif_block, block_x('0.9'))[0])   # not Olex2's, no copy
    self.assertEqual(self.read(), before)

  def test_the_received_cif_stays_closed_once_it_has_a_working_copy(self):
    ok = lambda p: History.cif_in_place_allowed(p, 'x', self.hist6)[0]
    copy = self.cif[:-4] + '_olex2.cif'
    self.assertTrue(ok(self.cif))
    shutil.copy(self.cif, copy)
    self.assertFalse(ok(self.cif))
    self.assertTrue(ok(copy))

  def test_solution_entry_gets_the_model_refined_after_it(self):
    H = History
    res = os.path.join(FakeOV.folder, 'x.res')
    FakeOV.ext = 'res'
    was, H.make_history_bars = H.make_history_bars, lambda: None
    try:
      with open(res, 'w') as f:
        f.write('raw peaks')
      name, _ = quiet(H.hist.create_history, solution=True)
      node = H.tree.active_node
      self.assertTrue(node.solved)
      self.assertIsNone(node.R1)
      with open(res, 'w') as f:
        f.write('refined')
      self.assertTrue(H.hist.update_solution(node.name, res, 0.0678, 0.2272))
      self.assertEqual(zlib.decompress(node.res), b'refined')
      self.assertEqual((node.R1, node.wR2), (0.0678, 0.2272))
      quiet(H.hist.create_history)   # refined from it: from now on the entry stays as it is
      self.assertFalse(H.hist.update_solution(node.name, res, 0.01, 0.02))
    finally:
      H.make_history_bars = was

  def test_unrefined_solutions_of_earlier_sessions_go(self):
    H = History
    FakeOV.ext = 'res'
    res = os.path.join(FakeOV.folder, 'x.res')
    with open(res, 'w') as f:
      f.write('x')
    FakeOV.params.update({'snum.solution.program': 'olex2.solve', 'snum.solution.method': 'FLINT'})
    solve = lambda: (quiet(H.hist.create_history, solution=True), H.tree.active_node)[1]
    refine = lambda: (quiet(H.hist.create_history), H.tree.active_node)[1]
    first, old, kept, used = solve(), solve(), solve(), solve()
    kept.kept = True
    entry = refine()
    self.assertIn(old, H.tree.link_table)   # still the same session
    H._solved_now.clear()
    new, chosen = solve(), solve()
    last = refine()
    self.assertEqual(H.tree.children, [first, kept, used, new, chosen])
    self.assertNotIn(old.name, H.tree._full_index)
    self.assertIs(H.tree.active_node, last)
    self.assertIs(last.primary_parent_node, chosen)
    self.assertIs(entry.primary_parent_node, used)
    self.assertEqual(used.children, [entry])
    self.assertIs(entry.link_table, H.tree.link_table)

  def test_a_res_history_goes_on(self):
    self.fresh()
    History.tree = t = History.HistoryTree()
    files = History.CifHistoryFiles(self.cif, 'x')
    files.block_data = b'other'
    t.add_top_level_node(files)
    self.assertTrue(self.start())
    self.assertFalse(History.tree.active_node.is_solution)   # same instructions: same branch
    self.write(block_x('0.5'))
    self.assertTrue(self.start())
    self.assertTrue(History.tree.active_node.is_solution)    # changed elsewhere: a new one


class NoteZ(unittest.TestCase):
  """The Z test runs after the entry was stored: History.note_z puts its result there."""
  RES = ('C1 1 %s 0.2 0.3 11 0.02\nREM <olex2.extras>\nREM <ED <refinement beam_n="%s" method="N-Beam"> %s>\n'
         'REM </olex2.extras>\n')

  def note(self, header, model=('0.1', '20', ''), stored=('0.1', '20', '')):
    node = types.SimpleNamespace(is_solution=False, res=zlib.compress((self.RES % stored).encode()))
    d = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, d, ignore_errors=True)
    fn = os.path.join(d, 'x.res')
    with open(fn, 'w') as f:
      f.write(self.RES % model)
    ov = types.SimpleNamespace(IsEDData=lambda: True, FileFull=lambda: fn,
                               GetHeaderParam=lambda k, default=None: header.get(k, default))
    h = types.SimpleNamespace(saveHistory=lambda: None)
    with mock.patch.object(History, 'OV', ov), \
         mock.patch.object(History, 'tree', types.SimpleNamespace(active_node=node)):
      History.History.note_z(h)
    return getattr(node, 'ed_z', None)

  def test_noted(self):
    h = {'ED.z.value': '16.5', 'ED.z.deltaR1': '5.62'}
    self.assertEqual(self.note(h), dict(z=16.5, gap=5.62, inverted=False))
    self.assertTrue(self.note(h, model=('-0.1', '20', ''))['inverted'])

  def test_not_noted(self):
    h = {'ED.z.value': '16.5', 'ED.z.deltaR1': '5.62'}
    self.assertIsNone(self.note({'ED.z.value': 'ED'}))
    self.assertIsNone(self.note({}))
    self.assertIsNone(self.note(dict(h, **{'ED.z.refine_after_inversion': 'True'})))
    self.assertIsNone(self.note(h, model=('0.1', '30', '')))                             # tested with other settings
    self.assertIsNone(self.note(h, stored=('0.1', '20', '<z "16.5" deltaR1="5.62">')))   # gone back to this entry


if __name__ == '__main__':
  unittest.main()
