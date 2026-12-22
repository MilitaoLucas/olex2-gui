"""checkCIF / PLATON: run PLATON on a CIF, read its .chk report, match the alerts with the CIF's validation reply
form (_vrf_ items).

  checkcif(cd, settings)  the report for this structure: alerts with replies, counts, PLATON's own R values,
                          or a dict saying why there is none. settings: run_platon (default False here: the
                          check only reads a report that is there), platon_exe, platon_ran, platon_error.
  parse_chk(text), chk_entries(text), vrf_replies(cd), cif_hash_matches(path), run_platon(cd, exe)

A report belongs to the CIF when <cif>.hash (written by StructureChecking: sha224 of the CIF as text) matches,
else when it is not older than the CIF. Ported from the Dashboard (dashboard_review.py), 2026-11-30.
"""

import os
import re
import shutil
import subprocess
import tempfile
import time

from .core import check, Skip

ALERT_LEVELS = {
  "A": "most likely a serious problem: resolve or explain",
  "B": "a potentially serious problem: consider carefully",
  "C": "check: make sure it is not caused by an omission or oversight",
  "G": "general information: check that it is not something unexpected",
}
ALERT_TYPES = {
  "1": "CIF construction / syntax error, inconsistent or missing data",
  "2": "the structure model may be wrong or deficient",
  "3": "the structure quality may be low",
  "4": "improvement, methodology, query or suggestion",
  "5": "informative message, check",
}
# PLATON writes '183_ALERT_1_A Missing ...' (number, type 1-5, level); the IUCr server 'PLAT183_ALERT_1_A',
# 'THETM01_ALERT_3_C'; very old reports '052_ALERT A ...'. Indented lines below an alert belong to it (hkl lists ...).
_ALERT = re.compile(r"^\s*([A-Z]{0,8}\d{2,3})_ALERT_([1-5])_([ABCG])\s+(.*?)\s*$")
_ALERT_OLD = re.compile(r"^\s*(\d{3})\\?_ALERT\s+([ABCG])\s+(.*?)\s*$")
_ENTRY = re.compile(r"^#\s*PLATON/CHECK.*?Entry:\s*(\S+)", re.M)


def _code(c):
  """The alert's name as the validation reply form uses it: 183 -> PLAT183."""
  return "PLAT" + c if c.isdigit() else c


def chk_entries(text):
  """{entry (data block) name: its part of the report}; a CIF with several structures gives several.
  A report without entry headers: {None: text}."""
  heads = list(_ENTRY.finditer(text))
  if not heads:
    return {None: text}
  out = {}
  for i, m in enumerate(heads):
    end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
    out[m.group(1)] = text[m.start():end]
  return out


PLATON_NAME_LENGTH = 16   # PLATON cuts entry names: data_m_sc_y_bn_c2_col1__twin1_hklf4 -> 'Entry: m_sc_y_bn_c2_col'


def entry_for(entries, block):
  """This data block's part of the report: the entry of the same name, else the entry whose name is PLATON's
  cut of the block name (exactly PLATON_NAME_LENGTH long and the start of the block name; only when one entry
  fits); None."""
  b = block.lower()
  same = [v for k, v in entries.items() if k and k.lower() == b]
  if same:
    return same[0]
  cut = [v for k, v in entries.items()
         if k and len(k) == PLATON_NAME_LENGTH and len(b) > PLATON_NAME_LENGTH and b.startswith(k.lower())]
  return cut[0] if len(cut) == 1 else None


def parse_chk(text):
  """Alerts from (one entry of) a PLATON .chk report: [dict(code, type, level, text, more)], header info."""
  alerts, seen, last = [], set(), None
  for line in text.splitlines():
    mm = _ALERT.match(line)
    mo = None if mm else _ALERT_OLD.match(line)
    if mm or mo:
      if mm:
        code, typ, lev, msg = mm.groups()
      else:
        (code, lev, msg), typ = mo.groups(), None
      code = _code(code)
      key = (code, lev, msg)
      last = None
      if key in seen:  # an alert listed twice
        continue
      seen.add(key)
      last = dict(code=code, type=typ, level=lev, text=re.sub(r"\s{2,}", "  ", msg), more=[])
      alerts.append(last)
    elif last is not None and line.startswith("  ") and line.strip() and not line.lstrip().startswith("#"):
      last["more"].append(re.sub(r"\s+", " ", line.strip()).rstrip(","))
    else:
      last = None
  info = {}
  m = re.search(r"^#\s*(PLATON/CHECK.*?)\s*$", text, re.M)
  info["version"] = m.group(1).rstrip(" ,") if m else None
  m = re.search(r"^#\s*Data:\s*(\S+)", text, re.M)
  info["data_file"] = m.group(1) if m else None
  m = re.search(r"^#\s*Refl:\s*(\S+)", text, re.M)
  info["refl_file"] = m.group(1) if m else None
  # PLATON's own R values from the CIF + Fo/Fc list: a cross-check of what the CIF reports
  m = re.search(r"^#\s*R=\s*([\d.]+)\(\s*(\d+)\),\s*wR2=\s*([\d.]+)\(\s*(\d+)\),\s*S\s*=\s*([\d.]+)\s*\(From CIF\+FCF",
                text, re.M)
  if m:
    info["fit"] = dict(r1=float(m.group(1)), n_gt=int(m.group(2)), wr2=float(m.group(3)), n=int(m.group(4)),
                       s=float(m.group(5)))
  m = re.search(r"Bond Precision\s+([A-Za-z]+-\s*[A-Za-z]+)\s*=\s*([\d.]+)\s*A", text)
  if m:
    info["bond_precision"] = dict(bond=m.group(1).replace(" ", ""), value=float(m.group(2)))
  m = re.search(r"^#\s*SumFormula\s+(.+?)\s*$", text, re.M)
  m2 = re.search(r"^#\s*SumFormula\s+.+\r?\n#\s*Reported\s+(.+?)\s*$", text, re.M)  # the line right after
  if m and m2:
    info["formula"] = dict(calc=m.group(1), reported=m2.group(1))
  m = re.search(r"^#\s*Calculated Rho\(min\)\s*=\s*(-?[\d.]+),\s*Rho\(max\)\s*=\s*(-?[\d.]+)", text, re.M)
  if m:
    info["rho"] = [float(m.group(1)), float(m.group(2))]
  return alerts, info


def _reply_text(v):
  """The RESPONSE of a VRF entry; None for the empty template ('RESPONSE: ...')."""
  v = str(v).strip().strip("'\";").strip()
  resp = re.search(r"RESPONSE:\s*(.*)", v, re.S | re.I)
  t = re.sub(r"\s+", " ", resp.group(1) if resp else v).strip()
  return None if not t or re.fullmatch(r"[.\s?]*", t) else t


def vrf_replies(cd):
  """{alert code: reply text} from the CIF's validation reply form (_vrf_<code>_<block> items)."""
  out = {}
  for key in cd.block.keys():
    mm = re.match(r"^_vrf_([A-Za-z]*\d+)_", key, re.I)
    if mm:
      t = _reply_text(cd.block[key])
      if t:
        out[_code(mm.group(1).upper())] = t
  return out


def cif_hash_matches(cif_path):
  """True / False when <cif>.hash exists (Olex2's StructureChecking writes it when it has PLATON check the CIF:
  sha224 of the CIF read as text), None without one."""
  import hashlib
  h = cif_path + ".hash"
  if not os.path.isfile(h):
    return None
  try:
    with open(h) as f:
      old = f.read().strip()
    with open(cif_path, "r") as f:  # as StructureChecking reads it: text mode, default encoding
      mine = hashlib.sha224(f.read().encode()).hexdigest()
  except (OSError, UnicodeDecodeError) as e:
    print("checks.platon: could not compare %s: %s" % (os.path.basename(h), e))
    return None
  return old == mine


def find_platon(exe=None):
  if exe and os.path.isfile(exe):
    return exe
  return shutil.which("platon") or shutil.which("platon.exe")


def same_formula(a, b, tol=0.01):
  """Two sum formulae with the same elements in the same proportions (PLATON's can be a multiple of the
  reported one, e.g. per cell or for Z' > 1); PLATON's '[+ solvent]' for a masked structure is ignored.
  Unreadable formulae are compared as text."""
  from .elements import parse_formula
  clean = lambda x: re.sub(r"\[\+\s*solvent\]", "", x or "", flags=re.I).strip()
  fa, fb = parse_formula(clean(a)), parse_formula(clean(b))
  if not fa or not fb:
    return re.sub(r"\s+", "", clean(a)).lower() == re.sub(r"\s+", "", clean(b)).lower()
  if set(fa) != set(fb):
    return False
  k = fa["C"] / fb["C"] if fa.get("C") and fb.get("C") else next(fa[e] / fb[e] for e in fa if fb[e])
  return all(abs(fa[e] - k * fb[e]) <= tol * max(fa[e], 1) for e in fa)


def _platon_until_chk(exe, cif_name, cwd, timeout):
  """Run 'platon -U <cif>' in cwd and wait for its .chk, not for PLATON: PLATON never quits by itself (it stays
  in its dialog window, also without a console). When the .chk exists and has stopped growing, PLATON is
  ended. Returns (exit code or None, the last lines PLATON printed)."""
  base = os.path.splitext(cif_name)[0]
  chk = os.path.join(cwd, base + ".chk")
  log = os.path.join(cwd, "olex2_platon.log")
  with open(log, "wb") as out:
    p = subprocess.Popen([exe, "-U", cif_name], cwd=cwd, stdin=subprocess.DEVNULL, stdout=out,
                         stderr=subprocess.STDOUT)
    t0, last, steady = time.time(), None, 0
    try:
      while time.time() - t0 < timeout:
        if p.poll() is not None:   # quit by itself after all
          break
        if os.path.isfile(chk):
          size = os.path.getsize(chk)
          steady = steady + 1 if size and size == last else 0
          last = size
          if steady >= 3:          # 1.5 s unchanged: the report is complete
            break
        time.sleep(0.5)
      else:
        raise RuntimeError("PLATON gave no complete %s.chk within %d s" % (base, timeout))
    finally:
      if p.poll() is None:
        p.kill()
        p.wait(10)
  try:
    with open(log, encoding="latin-1") as f:
      tail = f.read().strip().splitlines()[-3:]
  except OSError:
    tail = []
  return p.returncode, tail


def run_platon(cd, exe, timeout=300):
  """'platon -U' (validation without the documentation) on a copy of the CIF in a temporary folder; the .chk
  (and .vrf, .ckf) are copied next to the CIF, where PLATON leaves them when run there. PLATON is ended once
  its .chk is complete (_platon_until_chk)."""
  base = os.path.splitext(os.path.basename(cd.path))[0]
  tmp = tempfile.mkdtemp(prefix="olex2_platon_")
  try:
    shutil.copy(cd.path, os.path.join(tmp, base + ".cif"))
    code, tail = _platon_until_chk(exe, base + ".cif", tmp, timeout)
    chk = os.path.join(tmp, base + ".chk")
    if not os.path.isfile(chk):
      raise RuntimeError("PLATON wrote no %s.chk (exit %s)%s" % (base, code, ": " + " | ".join(tail) if tail else ""))
    for ext in (".vrf", ".ckf"):
      if os.path.isfile(os.path.join(tmp, base + ext)):
        try:
          shutil.copy(os.path.join(tmp, base + ext), os.path.join(cd.folder, base + ext))
        except OSError as e:  # read-only folder: the .chk is what matters
          print("checks.platon: could not keep %s%s next to the CIF: %s" % (base, ext, e))
    with open(chk, encoding="latin-1") as f:
      text = f.read()
    dest = os.path.join(cd.folder, base + ".chk")
    try:
      shutil.copy(chk, dest)
    except OSError as e:  # read-only folder: the page still shows the result
      print("checks.platon: could not keep %s.chk next to the CIF: %s" % (base, e))
      dest = chk
    return text, dest
  finally:
    shutil.rmtree(tmp, ignore_errors=True)


def chk_path(cd):
  """<cif name>.chk next to the CIF (PLATON names its report after the CIF it checked); None. Never a report
  named after the data block: in a folder with a multi-structure CIF, <block>.chk belongs to another CIF (one
  structure refined again and checked on its own) and must not stand in for the CIF's own report."""
  p = os.path.join(cd.folder, os.path.splitext(os.path.basename(cd.path))[0] + ".chk")
  return p if os.path.isfile(p) else None


def checkcif(cd, settings):
  """The checkCIF result for this CIF (its data block), or a dict saying why there is none.

  The report is <name>.chk next to the CIF. It belongs to this CIF when <name>.cif.hash (Olex2) matches, else
  when it is not older than the CIF. settings['run_platon']: the engine runs PLATON itself when the report is
  missing or stale (CLI). In Olex2 the glue has run it already (settings 'platon_ran' / 'platon_error') and
  passes run_platon False."""
  base = os.path.splitext(os.path.basename(cd.path))[0]
  have = chk_path(cd)
  hash_ok = cif_hash_matches(cd.path)
  fresh = have is not None and (hash_ok if hash_ok is not None else os.path.getmtime(have) >= cd.mtime)
  exe = find_platon(settings.get("platon_exe")) if settings.get("run_platon", True) else None
  out = dict(platon=bool(exe or settings.get("platon_available")), file=None, source=None, stale=False,
             proof=("hash" if hash_ok else "date") if fresh else None)
  text = None
  if exe and not fresh:
    try:
      text, dest = run_platon(cd, exe)
      out.update(source="run", file=os.path.basename(dest), proof="run")
    except Exception as e:
      out["run_error"] = str(e)
  if text is None and have:
    with open(have, encoding="latin-1") as f:
      text = f.read()
    out.update(source="run" if settings.get("platon_ran") else "file", file=os.path.basename(have), stale=not fresh)
  if text is None:
    err = settings.get("platon_error") or out.get("run_error")
    out["reason"] = ("PLATON ran but gave no report: %s" % err if err else
                     "no %s.chk next to the CIF and PLATON is not installed (or not asked to run it)" % base)
    return out
  entries = chk_entries(text)
  part = entries.get(None) or entry_for(entries, cd.name)
  if part is None:  # a report for another structure
    out["reason"] = "%s has no entry for data_%s (it has %s)" % (out["file"], cd.name, ", ".join(sorted(map(str, entries))))
    return out
  alerts, info = parse_chk(part)
  replies = vrf_replies(cd)
  for a in alerts:
    a["reply"] = replies.get(a["code"].upper())
    a["needs_reply"] = a["level"] in "AB" and not a["reply"]
  out.update(info, alerts=alerts, counts={l: sum(a["level"] == l for a in alerts) for l in "ABCG"},
             n_replies=len(replies), unmatched_replies=sorted(set(replies) - {a["code"].upper() for a in alerts}))
  if not alerts and "ALERT" not in part:
    out["warning"] = "no alert lines found in %s; is it a checkCIF report?" % out["file"]
  return out



def alert_text(t):
  """An alert's text for a sentence: PLATON's dot leaders become ' = ', its trailing '! Check' / 'Report' /
  'Note' go: 'Low Bond Precision on  C-C Bonds ......  0.01367 Ang.' -> 'Low Bond Precision on C-C Bonds = 0.01367 Ang.'"""
  t = re.sub(r"\s+", " ", t or "").strip()
  t = re.sub(r"\s*(?:!\s*)?\b(?:Check|Report|Note|Info|Do !|Please Do !)\s*$", "", t).strip()
  t = re.sub(r"\s*\.{2,}\s*$", "", t)
  return re.sub(r"\s*\.{2,}\s+", " = ", t).strip()


@check("checkcif", "checkcif", order=60)
def check_checkcif(cd, out):
  """Reads the report next to the CIF; never runs PLATON (a tool does that and passes the result)."""
  r = checkcif(cd, dict(run_platon=False))
  if not r.get("alerts"):
    raise Skip(r.get("reason") or r.get("warning") or "no alerts in the checkCIF report")
  n = r["counts"]
  open_ab = [a for a in r["alerts"] if a["needs_reply"]]
  txt = "%d A, %d B, %d C, %d G alerts" % (n["A"], n["B"], n["C"], n["G"])
  # every A and B alert by name, each with the reply the CIF gives to it (or that it has none)
  ab = [dict(code=a["code"], level=a["level"], text=alert_text(a["text"]), reply=a["reply"])
        for a in r["alerts"] if a["level"] in "AB"]
  listed = "; ".join("%s (%s) %s: %s" % (a["code"], a["level"], a["text"],
                                          'reply "%s"' % a["reply"] if a["reply"] else "no reply") for a in ab)
  if r.get("stale"):
    level, why = "warn", "the report is older than the CIF: run checkCIF again"
  elif open_ab:
    level = "bad" if any(a["level"] == "A" for a in open_ab) else "warn"
    why = "%d of %d A/B alerts without a reply in the CIF: %s" % (len(open_ab), len(ab),
                                                                  ", ".join(a["code"] for a in open_ab[:8]))
  else:
    level, why = ("good" if not (n["A"] or n["B"]) else "info"), "every A/B alert has a reply"
  out.add("checkcif", "checkCIF alerts", txt, "every A and B alert resolved or answered (_vrf_)", level,
          ["checkCIF", "IUCr", "journals"], why,
          "Answer the A and B alerts in the validation reply form, or fix their cause." if open_ab else "",
          note="checkCIF for %s (its entry in %s): %s; %s%s" % (cd.name, r["file"], txt, why,
                                                                  (". " + listed) if listed else ""),
          values=dict(counts=n, open=[a["code"] for a in open_ab], ab=ab, file=r["file"], stale=r.get("stale")),
          anchors=dict(items=["_vrf_%s_%s" % (a["code"], cd.name) for a in open_ab]))
  def alerts_naming(*words):
    """The alerts whose text holds all these words (lower case): the alert behind a finding, e.g. PLAT340."""
    return [a for a in r["alerts"] if all(w in a["text"].lower() for w in words)]

  def by_platon(alerts):
    """'PLATON PLAT340, B alert, answered' -- the alert, its grade and whether the CIF replies to it."""
    if not alerts:
      return "PLATON"
    return "PLATON " + "; ".join("%s, %s alert%s" % (a["code"], a["level"], (", answered" if a["reply"] else ", no reply")
                                                     if a["level"] in "AB" else "") for a in alerts)

  bp = r.get("bond_precision")
  if bp:
    g, o = cd.limits["bond_precision"]
    v = bp["value"]
    found = alerts_naming("bond precision")
    out.add("bond_precision", "Bond precision (PLATON)", "%s %.4f Å" % (bp["bond"], v), "≤ %g Å" % g,
            "good" if v <= g else ("warn" if v <= o else "bad"), ["checkCIF"], "",
            note="Bond precision %s = %.4f Å (%s)" % (bp["bond"], v, by_platon(found)),
            values=dict(bp, alerts=[a["code"] for a in found]))
  fo = r.get("formula")
  if fo:
    same = same_formula(fo["calc"], fo["reported"])
    found = alerts_naming("sumformula")
    out.add("chk_formula", "Formula (PLATON)", "reported %s, calculated %s" % (fo["reported"], fo["calc"]),
            "the same", "good" if same else "warn", ["checkCIF"], "",
            note="Formula: reported %s, PLATON calculates %s%s" % (
              fo["reported"], fo["calc"], "" if same else " (%s)" % by_platon(found)),
            values=dict(fo, alerts=[a["code"] for a in found]), anchors=dict(items=["_chemical_formula_sum"]))
