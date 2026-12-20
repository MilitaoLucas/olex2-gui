"""Tests for the pure-Python parts of gui/disorder/fixiso.py.
Loads the file on its own, so neither Olex2 nor the gui package is needed."""
import importlib.util
import pathlib

import pytest

_path = pathlib.Path(__file__).resolve().parents[1] / 'fixiso.py'
_spec = importlib.util.spec_from_file_location('fixiso_under_test', _path)
fx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fx)


def make(*rows):
  """rows: (type, part, neighbours, extra) -> the atoms dict"""
  out = {}
  for i, (kind, part, nb, *extra) in enumerate(rows):
    out[i] = dict(id=100 + i, tag=i, label='%s%i' % (kind, i), type=kind, part=part, iso=True,
                  uiso=0.03, owner=None, nb=nb, fixed=False, afixed=False)
    if extra:
      out[i].update(extra[0])
  return out


def test_words_takes_bytes_and_drops_empty():
  assert fx.words([b'1', '21', b'', 'FixIso']) == ['1', '21', 'fixiso']


@pytest.mark.parametrize('word, expected', [
  ('free', ('free', None, None)), ('0.5', ('start', 0.5, None)), ('1', ('start', 1, None)),
  ('10.5', ('fix', 0.5, None)), ('11', ('fix', 1, None)),
  ('21', ('var', 1, 2)), ('-21', ('var', 1, -2)), ('20.5', ('var', 0.5, 2)),
  ('-30.25', ('var', 0.25, -3)), ('121', ('var', 1, 12))])
def test_occupancy(word, expected):
  assert fx.parse_occupancy(word) == expected


@pytest.mark.parametrize('word', ['x', '0', '20', '-0.5', '-11', '3', '19'])
def test_occupancy_refused(word):
  with pytest.raises(fx.BadInput):
    fx.parse_occupancy(word)


def test_dpart_arguments():
  assert fx.parse_dpart(['1'], 0.05) == (1, None, None)
  assert fx.parse_dpart(['-1', '10.5'], 0.05) == (-1, ('fix', 0.5, None), None)
  assert fx.parse_dpart(['2', '-21', 'fixiso', '0.03'], 0.05) == (2, ('var', 1, -2), 0.03)
  assert fx.parse_dpart(['1', 'fixiso'], 0.05) == (1, None, 0.05)
  for bad in ([], ['a'], ['1', '21', '0.05'], ['1', '21', 'fixiso', '5']):
    with pytest.raises(fx.BadInput):
      fx.parse_dpart(bad, 0.05)


def test_fitsplit_arguments():
  assert fx.parse_fitsplit(['same', 'fixiso'], 0.05) == (['same'], 0.05)
  assert fx.parse_fitsplit(['fixiso', '0.04', 'rigu'], 0.05) == (['rigu'], 0.04)
  assert fx.parse_fitsplit([], 0.05) == ([], None)
  with pytest.raises(fx.BadInput):
    fx.parse_fitsplit(['sane'], 0.05)


AF = dict(afixed=True)


def test_h_scales():
  atoms = make(('C', 1, [1, 2, 3]), ('H', 1, [0], AF), ('H', 1, [0], AF), ('H', 1, [0], AF),
               ('O', 1, [5]), ('H', 1, [4], AF), ('C', 1, [7]), ('H', 1, [6], AF))
  assert fx.loose_h(atoms, [0, 4, 6]) == [(1, 1.5), (2, 1.5), (3, 1.5), (5, 1.5), (7, 1.2)]


def test_h_left_alone():
  atoms = make(('C', 1, [1, 2, 3, 4]),
               ('H', 1, [0], dict(owner=0, afixed=True)),   # rides already
               ('H', 1, [0]),                               # refined freely
               ('H', 1, [0], dict(fixed=True)),             # fixed by 'fix uiso'
               ('H', 1, [0, 5], AF),                        # two parents
               ('C', 1, [4]))
  assert [h for h, k in fx.loose_h(atoms, [0, 5])] == [3]


def test_split_atoms():
  atoms = make(('C', 0, []), ('C', 1, []), ('C', 0, []), ('C', 2, []))
  # 102 was selected but did not move, so it stays in PART 0
  assert fx.split_atoms(atoms, {100, 101, 102}, {101, 102}) == [1, 3]
  assert fx.split_atoms(atoms, {100, 101, 102, 103}, {101}) == []
