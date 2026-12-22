import olex
import olx
import os
import time
import gui
from olexFunctions import OV
debug = OV.IsDebugging()

def threadPrint(str):
  olx.Schedule(1, "post \"%s\"" %str)

def extractHtmlValueFromLine(line, name):
  idx = line.find(name)
  if idx !=-1:
    toks = line[idx:].split('"')
    if len(toks) > 3 and toks[1].strip() == 'value=':
      return toks[2]
  return None

def GetCheckcifReport(outputtype='pdf', send_fcf=False):
  import HttpTools
  #t_ = time.time()
  output = OV.GetParam('user.cif.checkcif.format')
  if output:
    outputtype = output

  file_name = os.path.normpath(olx.file.ChangeExt(OV.FileFull(),'cif'))
  if not os.path.exists(file_name):
    threadPrint("\n ++ There is no cif file to check! Please add the 'ACTA' command to Shelx!")
    return
  out_file_name = "%s_cifreport.%s" %(OV.StructureName(), outputtype)
  eindex = 1
  while os.path.exists(out_file_name):
    try:
      os.remove(out_file_name)
    except:
      out_file_name = "%s_cifreport-%i.%s" %(OV.StructureName(), eindex, outputtype)
      eindex += 1

  metacif_path = '%s/%s.metacif' %(OV.StrDir(), OV.StructureName())
  OV.CifMerge(metacif_path)

  rFile = open(file_name, 'rb')
  cif = rFile

  params = {
    "file": cif,
    "runtype": "symmonly",
    "referer": "Olex2",
    "from_index": "from_index",
    "valout": OV.GetParam('user.cif.checkcif.valout'),
    "outputtype": outputtype.upper(),
    'validtype': 'checkcif_only'
  }
  headers = {'User-agent' : "Olex2, compiled " + olx.GetCompilationInfo()}
  fcf_name = os.path.normpath(olx.file.ChangeExt(OV.FileFull(),'fcf'))
  if send_fcf:
    if not os.path.exists(fcf_name):
      threadPrint("You have requested full Checkcif report, but unfortunately the FCF file could not be located."+\
                  "\nPlease make sure that there is LIST 4 instruction is in your INS file before the refinement.")
      send_fcf = False
    else:
      params['validtype'] = 'checkcif_with_hkl'
  response = None
  threadPrint('Sending report request')
  try:
    if send_fcf:
      url = OV.GetParam('user.cif.checkcif.hkl_url')
    else:
      url = OV.GetParam('user.cif.checkcif.url')
    response = HttpTools.make_url_call(url, params,
      headers=headers,
      http_timeout=120)
  except Exception as e:
    threadPrint('Failed to receive Checkcif report...')
  finally:
    rFile.close()

  if not response: return

  if send_fcf: #file exists, correct URL picked
    line = ''.join(response.readlines())
    cif_id = extractHtmlValueFromLine(line, "Qcifid")
    cif_data_block = extractHtmlValueFromLine(line, "Qdatablock")
    if cif_id is None or cif_data_block is None:
      threadPrint("Could not locate CIF identification fields, aborting...")
      return
    fcf_file = open(fcf_name, 'rb')
    params['filehkl'] = fcf_file
    params['Qcifid'] = cif_id
    params['Qdatablock'] = cif_data_block
    del params['file']
    try:
      response = HttpTools.make_url_call(url, params, http_timeout=120)
    except Exception as e:
      threadPrint('Failed to receive full Checkcif report...')
    finally:
      fcf_file.close()

  if not response: return

  #outputtype = 'htm'
  if outputtype == "html":
    with open(out_file_name,'w') as wFile:
      wFile.write(response.read().decode('utf-8'))
    threadPrint('Done')
  elif outputtype == "pdf":
    l = response.readlines()
    for line in l:
      if b"checkcif.pdf" in line:
        href = line.decode('utf-8').split('"')[1]
        if href.startswith("//"):
          href = "https:" + href
        threadPrint('Downloading PDF report')
        response = None
        try:
          response = HttpTools.make_url_call(href, headers=headers)
          threadPrint('Done')
        except Exception as e:
          threadPrint('Failed to download PDF report...')
          print(e)
        if not response:
          return
        with open(out_file_name,'wb') as wFile:
          wFile.write(response.read())
  fileName = '%s'%os.path.join(OV.FilePath(),out_file_name)
  olx.Schedule(1, "spy.threading.shell.run(\"%s\")" %fileName)
  #print time.time() -t_


#OV.registerFunction(GetCheckcifReport, False, 'cif')


def is_it_global(string):
  retVal = False
  if 'global' in string.lower():
    retVal = True
  elif 'general' in string.lower():
    retVal = True
  elif string == "":
    retVal = True
  return retVal

def get_snums_in_cif():
  snums = []
  if OV.FileExt() != "cif":
    return [OV.StructureName()]
  cnt = int(olx.xf.DataCount())
  for i in range(0, cnt):
    name = olx.xf.DataName(i)
    if not is_it_global(name):
      snums.append(name)
  return snums

def check_for_embedded_hkl():
  if olx.IsFileType('CIF') == 'false':
    return ""
  hklfile = os.path.join(olx.FilePath(), "%s%s" %(olx.xf.DataName(olx.xf.CurrentData()),".hkl"))
  if os.path.exists(hklfile):
    return "hkl file already exists"
  res = True
  res1 = olx.Cif('_shelx_hkl_file')
  res2 = olx.Cif('_iucr_refine_reflections_details')
  res3 = olx.Cif('_refln_index_h')
  res4 = olx.Cif('_diffrn_refln_index_h')
  res5 = twin_refln_in_cif() and 'loop' or 'n/a'  # HKLF 5 as the _twin_refln loop
  if res1 == 'n/a' and res2 == 'n/a' and res3 == 'n/a' and res4 == 'n/a' and res5 == 'n/a':
    res = olx.Cif('_refln', 0)
    res = False
  if res:
    reapfile = "%s%s" %(olx.xf.DataName(olx.xf.CurrentData()),".res")
    d = {'reapfile': reapfile}
    retVal = gui.tools.TemplateProvider.get_template('cif_export_gui',force=debug)%d
  else:
    retVal = "No hkl data embedded"

  return retVal
olex.registerFunction(check_for_embedded_hkl, False, "gui.cif")


def _current_block_text():
  """(CIF text, data name) of the loaded CIF, or (None, None)."""
  if olx.IsFileType('CIF') == 'false':
    return None, None
  try:
    with open(olx.FileFull(), encoding='utf-8', errors='replace') as f:
      return f.read(), olx.xf.DataName(olx.xf.CurrentData())
  except OSError as e:
    print("Could not read the CIF: %s" % e)
    return None, None


def twin_refln_in_cif():
  """True if the loaded CIF block has its HKLF 5 reflections as the _twin_refln loop."""
  text, name = _current_block_text()
  return bool(text) and ('_twin_refln_datum_id' in text or '_twin_refln.datum_id' in text)


def export_twin_refln_hkl():
  """After 'export': write <data name>.hkl (HKLF 5) from the block's _twin_refln loop, for programs that
  need the file (SHELXL and older Olex2). An .hkl already there is never overwritten."""
  text, name = _current_block_text()
  if not text or '_twin_refln' not in text:
    return
  hklfile = os.path.join(olx.FilePath(), "%s.hkl" % name)
  if os.path.exists(hklfile):
    return
  import twin_refln
  try:
    lines = twin_refln.hklf5_from_cif_text(text, block=name)
  except twin_refln.Hklf5Error as e:
    print("The _twin_refln loop of %s could not be written as an .hkl: %s" % (name, e))
    return
  if not lines:
    return
  with open(hklfile, 'w') as f:
    f.write('\n'.join(lines) + '\n')
  print("%s written from the _twin_refln loop (HKLF 5, %d reflections)" % (hklfile, len(lines) - 1))
olex.registerFunction(export_twin_refln_hkl, False, "gui.cif")


def convert_old_squeeze(base=None, model=None):
  """<base>.hkl (default: what 'export' wrote for the loaded CIF block) as an old SQUEEZE left it, which Olex2
  cannot read: made into the measured reflections, a .fab and ABIN in model (PyToolLib/old_squeeze.py).
  Returns (number of reflections, whether there is a .fab), or None: not such a file."""
  import old_squeeze
  if not base:
    base = os.path.join(olx.FilePath(), olx.xf.DataName(olx.xf.CurrentData()))
  if not old_squeeze.is_old_squeeze(base + '.hkl'):
    return None
  from cctbx_olex_adapter import OlexCctbxAdapter
  model = model or next((base + e for e in ('.res', '.ins') if os.path.exists(base + e)), None)
  done = old_squeeze.convert(base, OlexCctbxAdapter().xray_structure().crystal_symmetry(), model)
  if done:
    name = os.path.basename(base)
    print("These reflections were changed by an old version of SQUEEZE, which took the solvent out of them.")
    print("%s.hkl now has the %d reflections as measured%s." % (name, done[0],
          ", and %s.fab the solvent contribution (used through ABIN)" % name if done[1] else
          "; the solvent contribution could not be recovered"))
    print("The file as it was: %s_old_squeeze.hkl" % name)
  return done
olex.registerFunction(convert_old_squeeze, False, "gui.cif")


def after_export():
  """Runs after 'export' in the Extract links: what the program itself does not do."""
  export_twin_refln_hkl()
  convert_old_squeeze()
olex.registerFunction(after_export, False, "gui.cif")
