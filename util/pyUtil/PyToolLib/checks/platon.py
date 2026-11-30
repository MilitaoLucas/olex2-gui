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


def run_platon(cd, exe, timeout=300):
  """Outside Olex2 (CLI): 'platon -U' (validation without the documentation) on a copy of the CIF in a
  temporary folder; the .chk is copied next to the CIF, where PLATON leaves it when run there. Inside Olex2 the
  glue has PLATON run the Olex2 way (OlexPlaton 'U') before the page is made."""
  base = os.path.splitext(os.path.basename(cd.path))[0]
  tmp = tempfile.mkdtemp(prefix="olex2_platon_")
  try:
    shutil.copy(cd.path, os.path.join(tmp, base + ".cif"))
    p = subprocess.run([exe, "-U", base + ".cif"], cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=timeout)
    chk = os.path.join(tmp, base + ".chk")
    if not os.path.isfile(chk):
      tail = p.stdout.decode("latin-1", "replace").strip().splitlines()[-3:]
      raise RuntimeError("PLATON wrote no %s.chk (exit %s)%s" % (base, p.returncode, ": " + " | ".join(tail) if tail else ""))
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
  """<cif name>.chk, else <data block>.chk, next to the CIF; None."""
  base = os.path.splitext(os.path.basename(cd.path))[0]
  return next((p for p in (os.path.join(cd.folder, b + ".chk") for b in dict.fromkeys((base, cd.name)))
               if os.path.isfile(p)), None)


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
  part = entries.get(None) or next((v for k, v in entries.items() if k and k.lower() == cd.name.lower()), None)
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



@check("checkcif", "checkcif", order=60)
def check_checkcif(cd, out):
  """Reads the report next to the CIF; never runs PLATON (a tool does that and passes the result)."""
  r = checkcif(cd, dict(run_platon=False))
  if not r.get("alerts"):
    raise Skip(r.get("reason") or r.get("warning") or "no alerts in the checkCIF report")
  n = r["counts"]
  open_ab = [a for a in r["alerts"] if a["needs_reply"]]
  txt = "%d A, %d B, %d C, %d G alerts" % (n["A"], n["B"], n["C"], n["G"])
  if r.get("stale"):
    level, why = "warn", "the report is older than the CIF: run checkCIF again"
  elif open_ab:
    level = "bad" if any(a["level"] == "A" for a in open_ab) else "warn"
    why = "A/B alerts without a reply in the CIF: " + ", ".join(a["code"] for a in open_ab[:8])
  else:
    level, why = ("good" if not (n["A"] or n["B"]) else "info"), "every A/B alert has a reply"
  out.add("checkcif", "checkCIF alerts", txt, "every A and B alert resolved or answered (_vrf_)", level,
          ["checkCIF", "IUCr", "RSC"], why,
          "Answer the A and B alerts in the validation reply form, or fix their cause." if open_ab else "",
          note="checkCIF (%s): %s; %s" % (r["file"], txt, why),
          values=dict(counts=n, open=[a["code"] for a in open_ab], file=r["file"], stale=r.get("stale")),
          anchors=dict(items=["_vrf_%s_%s" % (a["code"], cd.name) for a in open_ab]))
