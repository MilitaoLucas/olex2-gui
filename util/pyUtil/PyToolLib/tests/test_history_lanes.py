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


class ModelExtras(unittest.TestCase):
  def test_off(self):
    self.assertEqual(HL.model_extras(res()), 'EXTI off, anharmonic off, DISP not refined')

  def test_on(self):
    r = ('EXTI46129.328125\r\nREM <olex2.extras>\r\nREM <anharmonics\r\nREM  <Pr01 Cijk="3.0e-07 1.9e-07\r\n'
         'REM  6.7e-08">\r\nREM >\r\nREM <dispersion\r\nREM  <Fe05 "-3.0063 2.6213">\r\nREM  <S1 "-0.01 2.4">\r\n'
         'REM >\r\nREM <HklSrc "%.\\x.hkl">\r\nREM </olex2.extras>\r\n')
    self.assertEqual(HL.model_extras(r), 'EXTI on, anharmonic: Pr01, DISP refined: Fe05 S1')


class SideLoops(unittest.TestCase):
  def loops(self, *steps):
    """steps: (what is on, R1 in percent)"""
    off = {'E': 'EXTI off', 'A': 'anharmonic off', 'D': 'DISP not refined'}
    return HL.side_loops([dict(R1=r / 100.0, kept=False, info=dict(
      extras=', '.join(v for k, v in off.items() if k not in on))) for on, r in steps])

  def test_tried_and_taken_off(self):
    self.assertEqual(self.loops(('', 4.21), ('E', 4.20), ('E', 4.20), ('', 4.21)), [(1, 2, 'EXTI')])

  def test_still_on_is_no_loop(self):
    self.assertEqual(self.loops(('', 4.21), ('E', 4.0), ('E', 4.0)), [])

  def test_work_on_the_structure_is_no_loop(self):
    self.assertEqual(self.loops(('', 24.1), ('E', 17.6), ('', 18.0)), [])          # R1 is not back
    self.assertEqual(self.loops(('', 4.2), *[('E', 4.1)] * 8 + [('', 4.2)]), [])    # long

  def test_two_things(self):
    self.assertEqual(self.loops(('', 4.2), ('E', 4.2), ('EA', 4.1), ('', 4.2), ('D', 4.2), ('', 4.2)),
                     [(1, 2, 'EXTI + anharmonic'), (4, 4, 'DISP')])

  def test_a_trial_on_top_of_exti(self):
    self.assertEqual(self.loops(('', 9.0), ('E', 4.2), ('EA', 4.1), ('E', 4.2)), [(2, 2, 'anharmonic')])

  def test_its_r1_is_not_the_best_of_the_lane(self):
    t = Tree()
    t.add(solution=True); t.add(r1=0.0421)
    t.add(r1=0.0419).res = zlib.compress(b'EXTI 0.001\n' + res().encode())
    inside = t.active_node
    t.add(r1=0.0421)
    self.assertEqual(lanes(t)['IAM']['best'], 0.0421)
    t.active_node = inside
    self.assertEqual(lanes(t)['IAM']['best'], 0.0419)   # gone back to it: it is open and counts


class Best(unittest.TestCase):
  def test_a_part_of_the_data_is_not_the_best(self):
    t = Tree(); t.add(solution=True)
    for r1, n in ((0.0275, 551), (0.0610, 3264), (0.0624, 3269)):
      t.add(r1=r1).res = zlib.compress((res() + '\nREM R1 = 0.06 for 99 Fo > 4sig(Fo) and 0.07 for all %d data' % n).encode())
    lane = lanes(t)['IAM']
    self.assertEqual((lane['best'], lane['last']), (0.0610, 0.0624))
    self.assertEqual([e['part'] for e in lane['entries']], [3269, None, None])


class Dynamical(unittest.TestCase):
  Z = 'REM   <z "%s" correct_hand_id="C2(S)" deltaR1="5.62">\n'

  def entries(self, t):
    return [e for l in HL.build(t)[0]['solutions'][0]['lanes'] for e in l['entries']]

  def test_settings(self):
    d = HL.ed_settings(res(0.0251, 20, head='REM   <thickness "1385.913" grad="true">\n'))
    self.assertEqual((d['edt'], d['edt_refined'], d['n'], d['p'], d['n_default']), (1385.913, True, '20', '10', False))
    d = HL.ed_settings(res(0.0251, 20).replace('beam_n="20" ', '').replace('<int n_points="10">', ''))
    self.assertEqual((d['edt'], d['n'], d['p'], d['n_default'], d['p_default']), (None, '10', '10', True, True))
    self.assertIsNone(HL.ed_settings(res(0.0251)))

  def test_z_of_an_older_entry_is_in_the_next_one(self):
    t = Tree(); t.add(solution=True)
    t.add(wl=0.0251, beams=20)
    t.add(wl=0.0251, beams=20, head=self.Z % '16.5')
    t.add(wl=0.0251, beams=20, head=self.Z % '16.5')   # carried along: no test of the entry before
    t.add(wl=0.0251, beams=20, head=self.Z % 'ED')
    self.assertEqual([e['z'] and (e['z']['z'], e['z']['gap']) for e in self.entries(t)], [(16.5, 5.62), None, None, None])

  def test_noted_z_comes_first_and_both_hands_refined_says_nothing(self):
    t = Tree(); t.add(solution=True)
    t.add(wl=0.0251, beams=20).ed_z = dict(z=3.0, gap=1.0, inverted=False)
    t.add(wl=0.0251, beams=20, head=self.Z % '16.5')
    t.add(wl=0.0251, beams=20, head=(self.Z % '9.1').replace('">', '" refine_after_inversion="true">'))
    self.assertEqual([e['z'] and e['z']['z'] for e in self.entries(t)], [3.0, None, None])

  def test_the_other_hand(self):
    a = 'C1    1    0.10000    0.200000    0.30000    11.0 0.02\nC2 1 10.25 0.1 0.4 11.0 0.02\n'
    self.assertFalse(HL.inverted(a, a.replace('0.10000', '0.10100')))
    self.assertTrue(HL.inverted(a, 'C1 1 -0.1 -0.2 -0.3 11.0 0.02\nC2 1 -0.25 -0.1 -0.4 11.0 0.02\n'))
    self.assertFalse(HL.inverted(a, ''))


class Wavefunctions(unittest.TestCase):
  def compare(self, *runs):
    found, lanes_ = [], []
    for n, (m, energy, nbf, rep, s2) in enumerate(runs):
      fp = (('x.wfnlog', n, n),)
      found.append(dict(label=str(n), fp=fp, program='ORCA', method='r2SCAN', basis_name='3-21G', charge='0',
                        multiplicity=str(m), qmmm=False, relativistic=False, solvation='', parts=0, energy=energy,
                        gap='', nbf=nbf, repulsion=rep, s2=s2, s2_ideal=str((m * m - 1) / 4.0)))
      node = types.SimpleNamespace(tsc=dict(fp=fp))
      lanes_.append(dict(entries=[dict(node=node, info=dict(nsa2={'multiplicity': m}))]))
    return HL.wavefunctions(lanes_, found)

  def test_spin_states(self):
    r = self.compare((2, '-100.00', '567', '50.00', '1.59'), (4, '-100.01', '567', '50.01', '3.78'),
                     (6, '-99.99', '567', '53.00', '8.76'))
    self.assertEqual([round(x['delta_kj'], 1) for x in r], [26.3, 0.0, 52.5])
    self.assertEqual([x['spin_ok'] for x in r], [False, True, True])
    self.assertEqual([x['geometry'] for x in r], [True, True, False])

  def test_another_basis_set_under_the_same_name(self):
    r = self.compare((2, '-3914.8', '567', '50', '0.75'), (6, '-3917.3', '1145', '50', '8.75'))
    self.assertEqual([x['delta_kj'] for x in r], [None, None])

  def test_facts_at_the_end_of_a_res(self):
    f = HL.res_facts('END\r\n  REM Highest difference peak 0.3608, deepest hole -0.3554\r\n  REM GOOF = 0.7214\r\n'
                     '  REM Flack = n/a\r\n')
    self.assertEqual(f, {'Peak': '0.3608', 'Hole': '-0.3554', 'GOOF': '0.7214'})


class SolvedBy(unittest.TestCase):
  def by(self, **k):
    return HL.solved_by(types.SimpleNamespace(**dict(dict(program='olex2.solve', method='FLINT'), **k)))

  def test_solved(self):
    self.assertEqual(self.by(label='Solution 12'), 'olex2.solve FLINT')
    self.assertEqual(self.by(label='Solution 1', solved=True), 'olex2.solve FLINT')
    self.assertEqual(self.by(label='the good one', first_label='Solution 12'), 'olex2.solve FLINT')

  def test_not_solved_here(self):
    for k in (dict(label='Solution 1'), dict(label='Solution 2', solved=False), dict(label='From x.cif', solved=True),
              dict(label='my branch'), dict(label=None), dict(label='Solution 2', program='Unknown')):
      self.assertEqual(self.by(**k), '')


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
