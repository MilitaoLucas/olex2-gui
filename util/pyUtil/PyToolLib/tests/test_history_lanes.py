"""
PyToolLib/tests/test_history_lanes.py: sorting a History into data sets, solutions and lanes, and the link of
an entry to its NoSpherA2 table. history_lanes.py is Olex2-free, so nothing has to be faked.

  python -m unittest discover -s util/pyUtil/PyToolLib/tests -p test_history_lanes.py
"""
import os
import shutil
import sys
import tempfile
import types
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import history_lanes as HL

ORCA = "snum {\n  NoSpherA2 {\n    use_aspherical = True\n    method = \"%s\"\n    multiplicity = \"%s\"\n" \
       "    source = \"ORCA 6.0\"\n  }\n}\n"


def res(wl=0.71073, beams=None, mask=False, hkl='x.hkl', head=''):
  ed = ('REM  <ED\nREM   <refinement beam_n="%s" met\nREM hod="N-Beam"\nREM    <int n_points="10">\nREM   >\n'
        'REM  >\n' % beams if beams else '')
  ed += head
  return ("TITL x in P2(1)/c\nCELL %s 5 6 7 90 90 90\n%sREM <olex2.extras>\nREM <Generic\n%sREM >\n"
          'REM <HklSrc "%%.\\\\%s">\nREM </olex2.extras>\nHKLF 4\nEND' % (wl, 'ABIN\n' if mask else '', ed, hkl))


class Tree(object):
  """A HistoryTree made by hand: add() continues from the active entry, as History does."""

  def __init__(self):
    self.link_table, self._children, self.hklFilesMap, self.hklFiles = [self], [], {}, {}
    self._primary_parent_node, self.active_node = None, None

  def add(self, parent=None, solution=False, r1=0.05, phil='', program='olex2.refine', hkl='h1', tsc=None, **kw):
    parent = 0 if solution else self.link_table.index(parent or self.active_node)
    n = types.SimpleNamespace(
      name='n%d' % len(self.link_table), label='Solution' if solution else None, is_solution=solution,
      _children=[], _primary_parent_node=parent, R1=None if solution else r1, wR2=None, program=program, hkl=hkl,
      res=zlib.compress(res(**kw).encode()), phil=zlib.compress(phil.encode()), tsc=tsc)
    self.link_table.append(n)
    self.link_table[parent]._children.append(len(self.link_table) - 1)
    self.active_node = n
    return n


def lanes(tree):
  return {l['label']: l for l in HL.build(tree)[0]['solutions'][-1]['lanes']}


class Lanes(unittest.TestCase):

  def setUp(self):
    self.t = Tree()
    self.t.add(solution=True)

  def test_going_back_to_a_method_continues_its_lane(self):
    t = self.t
    t.add(); t.add(phil=ORCA % ('r2SCAN', 1)); t.add()
    l = lanes(t)
    self.assertEqual(sorted(l), ['IAM', 'NoSpherA2 ORCA r2SCAN/def2-SVP m=1'])
    self.assertEqual(len(l['IAM']['entries']), 2)
    self.assertFalse(any(e['faded'] for x in l.values() for e in x['entries']))

  def test_entries_left_behind_are_faded_and_do_not_count(self):
    t = self.t
    a = t.add(r1=0.06); t.add(r1=0.02); t.add(r1=0.03)
    t.add(parent=a, r1=0.05)
    l = lanes(t)['IAM']
    self.assertEqual([e['faded'] for e in l['entries']], [False, True, True, False])
    self.assertEqual((l['best'], l['last']), (0.05, 0.05))

  def test_another_lane_started_from_an_earlier_entry_fades_nothing(self):
    t = self.t
    a = t.add(); t.add(); t.add(parent=a, phil=ORCA % ('r2SCAN', 1))
    self.assertFalse(any(e['faded'] for x in lanes(t).values() for e in x['entries']))

  def test_nosphera2_levels(self):
    t = self.t
    for m in (('r2SCAN', 1), ('R2SCAN', 1), ('r2SCAN', 3)):
      t.add(phil=ORCA % m)
    self.assertEqual([len(l['entries']) for l in lanes(t).values()], [2, 1])   # R2SCAN is r2SCAN

  def test_nosphera2_switched_on_for_another_program_is_iam(self):
    self.t.add(phil=ORCA % ('PBE', 1), program='ShelXL')
    self.assertEqual(list(lanes(self.t)), ['IAM'])

  def test_the_table_says_more_than_the_settings(self):
    level = dict(program='pTB', method='', basis_name='', charge='0', multiplicity='1')
    self.t.add(phil=ORCA.replace('ORCA 6.0', '  x.tscb') % ('PBE', 1))
    self.t.add(phil=ORCA % ('PBE', 1), tsc=dict(level=level))
    self.assertEqual(list(lanes(self.t)), ['NoSpherA2 ready-made table', 'NoSpherA2 pTB m=1'])

  def test_settings_in_the_header_come_first(self):
    head = ('REM  <NoSpherA2 Calculate="False" use_asp\nREM herical="%s"\nREM   <electron_density_generator '
            'method="PBE"\nREM  multiplicity="1" source="%s">\nREM   <table_of_form_factors origin="%s">\nREM  >\n')
    t = self.t
    t.add(head=head % ('True', 'ORCA 6.1', ''))
    t.add(head=head % ('False', 'ORCA 6.1', ''), phil=ORCA % ('r2SCAN', 1))
    t.add(head=head % ('True', '  x.tscb', 'pTB'))
    t.add(head=head % ('True', '  x.tscb', 'ORCA 6.1'))
    self.assertEqual(list(lanes(t)), ['NoSpherA2 ORCA PBE/def2-SVP m=1', 'IAM', 'NoSpherA2 pTB',
                                      'NoSpherA2 ready-made ORCA table'])

  def test_electrons(self):
    t = self.t
    t.add(wl=0.0251); t.add(wl=0.0251, beams=10); t.add(wl=0.0251, beams=30)
    l = lanes(t)
    self.assertEqual(list(l), ['Kinematic', 'N-Beam'])   # one lane whatever the number of beams
    self.assertEqual([e['info']['beams'] for e in l['N-Beam']['entries']], ['10', '30'])

  def test_mask(self):
    self.t.add(); self.t.add(mask=True)
    self.assertEqual(list(lanes(self.t)), ['IAM', 'IAM + mask'])

  def test_deep_history(self):
    for _ in range(3000):
      self.t.add()
    self.assertEqual(len(lanes(self.t)['IAM']['entries']), 3000)

  def test_data_sets(self):
    self.t.add(); self.t.add(hkl='h2')
    self.assertEqual(len(HL.build(self.t)), 2)
    self.assertEqual(len(HL.build(self.t, goes_by={'h2': 'h1'})), 1)


class DataSets(unittest.TestCase):
  ROWS = [(h, k, 1, 10.0 * h * h + 7 * k + 3) for h in range(-5, 6) for k in range(6)]

  def hkl(self, f=1.0, d=2, change=None, batch=''):
    rows = [(h, k, l, i * (change(h) if change else 1.0)) for h, k, l, i in self.ROWS]
    return '\r\n'.join('%4d%4d%4d%8.*f%8.2f%s' % (h, k, l, d, i * f, 1, batch) for h, k, l, i in rows) + \
        '\r\n   0   0   0    0.00    0.00\r\n_cell 1 2 3\r\n'

  def sets(self, *texts):
    files = {'d%d' % i: zlib.compress(t.encode()) for i, t in enumerate(texts)}
    return HL.data_sets(files)

  def test_another_scale_is_the_same_measurement(self):
    goes_by, counts = self.sets(self.hkl(), self.hkl(f=9.4862, d=3, batch='   3'))
    self.assertEqual(goes_by, {'d0': 'd0', 'd1': 'd0'})
    self.assertEqual(counts, {'d0': 66, 'd1': 66})

  def test_another_reduction_is_not(self):
    goes_by, _ = self.sets(self.hkl(), self.hkl(change=lambda h: 1 + 0.02 * h))
    self.assertEqual(goes_by['d1'], 'd1')

  def test_other_indices_are_not(self):
    self.assertEqual(self.sets(self.hkl(), self.hkl().replace('  -5', '  -6'))[0]['d1'], 'd1')

  def test_cif_loop(self):
    loop = "loop_\n _diffrn_refln_index_h\n" + ''.join(" %d %d %d %.2f 1.0\n" % r for r in self.ROWS)
    self.assertEqual(self.sets(self.hkl(), loop)[0]['d1'], 'd0')


class Tables(unittest.TestCase):
  """The link of an entry to its NoSpherA2 run, through the moves NoSpherA2 makes."""

  def setUp(self):
    self.runs = HL.nsa2_runs()
    if self.runs is None:
      self.skipTest('no NSA2Folder here')
    self.d = tempfile.mkdtemp(prefix='lanes_')
    self.addCleanup(shutil.rmtree, self.d)

  def make(self, method, when, log=True):
    head = "TITLE: x\nNSA2_source: ORCA 6.0\nNSA2_method: %s\nNSA2_basis_name: def2-SVP\nNSA2_charge: 0\n" \
           "NSA2_multiplicity: 1\nSCATTERERS: C1\nDATA:\n" % method
    for ext, text in (('.tsc', head),) + ((('.wfnlog', 'log of ' + method),) if log else ()):
      p = os.path.join(self.d, 'x' + ext)
      with open(p, 'w') as f:
        f.write(text)
      os.utime(p, (when, when))

  def test_found_again_after_archiving_and_brought_back(self):
    for log in (True, False):
      with self.subTest(log=log):
        shutil.rmtree(os.path.join(self.d, 'olex2'), ignore_errors=True)
        self.make('PBE', 1700000000 + log, log)
        first = HL.describe_table(self.d, 'x')
        self.assertEqual(HL.level_text(first['level']), 'ORCA PBE/def2-SVP m=1')
        self.runs.archive_top(self.d, 'x')
        self.make('r2SCAN', 1700001000 + log, log)
        second = HL.describe_table(self.d, 'x')
        found = self.runs.scan(self.d, 'x')
        run = HL.find_run(first, found)
        self.assertEqual(run['method'], 'PBE')
        self.assertTrue(HL.find_run(second, found).get('live'))
        self.runs.switch_to(self.d, 'x', run)
        with open(os.path.join(self.d, 'x.tsc')) as f:
          self.assertIn('PBE', f.read())
        self.assertEqual(HL.find_run(second, self.runs.scan(self.d, 'x'))['method'], 'r2SCAN')
        self.runs.archive_top(self.d, 'x')

  def test_without_logs_archived_under_another_name(self):
    self.make('PBE', 1700000000, log=False)
    table = HL.describe_table(self.d, 'x')
    self.runs.archive_top(self.d, 'x')
    root = self.runs.history_root(self.d)
    os.rename(os.path.join(root, os.listdir(root)[0]), os.path.join(root, 'x_2024-01-01_00-00-00'))
    self.assertEqual(HL.find_run(table, self.runs.scan(self.d, 'x'))['method'], 'PBE')

  def test_ids_rewritten_after_the_entry_was_made(self):
    p = os.path.join(self.d, 'x.tscb')
    numbers = bytes(range(256)) * 1000
    with open(p, 'wb') as f:
      f.write(b'labels C1 C2' + numbers)
    os.utime(p, (1700000000, 1700000000))
    table = HL.describe_table(self.d, 'x')
    with open(p, 'wb') as f:
      f.write(b'ids 1234567 2345678' + numbers)
    self.runs.archive_top(self.d, 'x')
    self.assertIsNotNone(HL.find_run(table, self.runs.scan(self.d, 'x')))

  def test_gone(self):
    self.make('PBE', 1700000000)
    table = HL.describe_table(self.d, 'x')
    t = Tree(); t.add(solution=True); t.add(tsc=table)
    run = self.runs.scan(self.d, 'x')[0]
    self.assertEqual(len(HL.entries_of_run(t, run)), 1)
    for f in os.listdir(self.d):
      os.remove(os.path.join(self.d, f))
    self.assertIsNone(HL.find_run(table, self.runs.scan(self.d, 'x')))
    self.assertIsNone(HL.describe_table(self.d, 'x'))


if __name__ == '__main__':
  unittest.main()
