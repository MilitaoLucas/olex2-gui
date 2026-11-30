"""The refinement instructions a CIF embeds (_shelx_res_file, _iucr_refine_instructions_details), read once.

Only what the checks need; this is not a SHELX parser. Continuation lines ('=' at the end) are joined,
'!' comments dropped. Lines after HKLF/END are ignored.
"""

import re

_INT = re.compile(r"^-?\d+$")


def _floats(words):
  out = []
  for w in words:
    try:
      out.append(float(w))
    except ValueError:
      break
  return out


def _lines(text):
  """Instruction lines with continuations joined; (keyword, words, raw line)."""
  buf = ""
  for raw in (text or "").splitlines():
    line = raw.split("!")[0].rstrip()
    if buf:
      line = buf + " " + line.strip()
      buf = ""
    if line.endswith("="):
      buf = line[:-1]
      continue
    w = line.split()
    if w:
      yield w[0].upper(), w[1:], raw
  if buf.split():
    w = buf.split()
    yield w[0].upper(), w[1:], buf


def parse(text):
  """dict with the parts of the instructions the checks use. Absent parts are None / empty."""
  out = dict(
    sfac=[], unit=[],
    omit_hkl=[],            # [(h, k, l)]
    omit_s=None,            # OMIT s 2theta: (s, 2theta)
    shel=None,              # (d_low_res, d_high_res): sorted, whatever order the line had
    twin=None,              # None, or the 9 matrix elements (TWIN alone = -1 0 0 0 -1 0 0 0 -1) + 'n'
    basf=[],
    ls=None,                # ('L.S.' or 'CGLS', cycles)
    wght=[],                # every WGHT line in order: [a, b, ...]
    wght_after_end=None,    # the WGHT SHELXL suggests (written after HKLF / END in a .res)
    hklf=None,              # [code, scale, 9 matrix elements ...]
    acta=None,              # 2theta given on ACTA, or True
    eadp=[], afix=[], peaks=[], titl=None, rem=[],
  )
  after_end = False
  for k, w, raw in _lines(text):
    if after_end:
      # a SHELXL .res goes on after HKLF / END with the suggested weights and the difference peaks
      if k == "WGHT":
        out["wght_after_end"] = _floats(w)
      elif re.fullmatch(r"Q\d+", k) and len(w) >= 6:
        f = _floats(w)
        if len(f) >= 6:
          out["peaks"].append(dict(name=raw.split()[0], site=tuple(f[1:4]), height=f[-1]))
      continue
    if k == "TITL":
      out["titl"] = " ".join(w)
    elif k == "REM":
      out["rem"].append(" ".join(w))
    elif k == "SFAC":
      # 'SFAC C H N' or one element with its scattering factor coefficients
      # (element case as written in chemistry: SHELX accepts 'BA', 'CL')
      if len(w) > 1 and re.fullmatch(r"-?\d+(\.\d*)?", w[1]):
        out["sfac"].append(w[0].capitalize())
      else:
        out["sfac"] += [x.capitalize() for x in w]
    elif k == "UNIT":
      out["unit"] = _floats(w)
    elif k == "OMIT":
      if len(w) >= 3 and all(_INT.match(x) for x in w[:3]):
        out["omit_hkl"].append(tuple(int(x) for x in w[:3]))
      else:
        f = _floats(w)
        if len(f) >= 2:
          out["omit_s"] = (f[0], f[1])
    elif k == "SHEL":
      f = _floats(w)
      # SHELXL takes the two limits in either order: the larger d is the low-resolution limit
      if len(f) >= 2 and f[0] > 0 and f[1] > 0:
        out["shel"] = (max(f[0], f[1]), min(f[0], f[1]))
      elif len(f) == 1 and f[0] > 0:
        out["shel"] = (f[0], 0.0)
    elif k == "TWIN":
      f = _floats(w)
      m = f[:9] if len(f) >= 9 else [-1, 0, 0, 0, -1, 0, 0, 0, -1]
      n = int(f[9]) if len(f) >= 10 else (int(f[0]) if len(f) == 1 else 2)
      out["twin"] = dict(matrix=m, n=n, explicit=len(f) >= 9)
    elif k == "BASF":
      out["basf"] += _floats(w)
    elif k in ("L.S.", "CGLS"):
      f = _floats(w)
      out["ls"] = (k, int(f[0]) if f else None)
    elif k == "WGHT":
      out["wght"].append(_floats(w))
    elif k == "HKLF":
      out["hklf"] = _floats(w)
      after_end = True
    elif k == "ACTA":
      f = _floats(w)
      out["acta"] = f[0] if f else True
    elif k.startswith("EADP"):
      out["eadp"].append(" ".join(w))
    elif k == "END":
      after_end = True
    elif re.fullmatch(r"Q\d+", k) and len(w) >= 6:
      f = _floats(w)
      if len(f) >= 6:
        out["peaks"].append(dict(name=raw.split()[0], site=tuple(f[1:4]), height=f[-1]))
  return out


def is_inversion(matrix):
  return [round(x) for x in matrix] == [-1, 0, 0, 0, -1, 0, 0, 0, -1]


def weights(ins):
  """(used, suggested) WGHT pairs [a, b] from the instructions, as far as they tell.

  SHELXL's .res has the WGHT used in the header and the suggested one after HKLF / END. Without that second
  line the one in the header is taken as the suggested one (Olex2 writes the suggested weights there after a
  refinement); the weights used then come from the CIF (_refine_ls_weighting_details)."""
  def pair(x):
    return (list(x) + [0.0, 0.0])[:2] if x else None
  w = [x for x in ins["wght"] if x]
  if ins.get("wght_after_end"):
    return pair(w[0]) if w else None, pair(ins["wght_after_end"])
  if not w:
    return None, None
  if len(w) == 1:
    return None, pair(w[0])
  return pair(w[0]), pair(w[-1])
