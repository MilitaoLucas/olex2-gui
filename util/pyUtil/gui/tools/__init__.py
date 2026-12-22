import olex
import olx
import olexex
import olex_core
import os
import sys
import OlexVFS
from olexFunctions import OV
import numpy as np

debug = OV.IsDebugging()
timer = debug
import glob
global have_found_python_error
have_found_python_error = False

from ImageTools import IT

global last_formula
last_formula = ""

global last_element_html
last_element_html = ""

global current_sNum
current_sNum = ""

global custom_scripts_d
custom_scripts_d = {}

global known_materials
known_materials = {}

haveGUI = OV.HasGUI()

import olexex
import gui
import shutil

import re

import time
import math
global regex_l

regex_l = {}

global cache
cache = {}

from gui.theme.live import on_skin_change, survives_vfs_clear

def _skin_colours():
  # read again after every skin change (gui.theme.live)
  global gui_green, gui_orange, gui_red, gui_grey, gui_yellow, gui_light_grey
  gui_green = OV.GetParam('gui.green')
  gui_orange = OV.GetParam('gui.orange')
  gui_red = OV.GetParam('gui.red')
  gui_grey = OV.GetParam('gui.grey')
  gui_yellow = OV.GetParam('gui.dark_yellow')
  gui_light_grey = OV.GetParam('gui.light_grey')
on_skin_change(_skin_colours)

import subprocess

class FolderView:
  root = None

  class node:
    name = None
    full_name = None
    parent = None
    content = None

    def __init__(self, name, full_name=None):
      self.name = name
      if full_name:
        self.full_name = full_name
      else:
        self.full_name = name

    def toStr(self, prefix=""):
      s = prefix + self.name
      s += "\n%s" % (self.full_name)
      if self.content:
        prefix += '\t'
        for c in self.content:
          s += '\n%s%s' % (prefix, c.toStr(prefix))
      return s

    def expand(self, mask, fname=""):
      self.content = []
      if not fname:
        fname = self.name
      for i in os.listdir(fname):
        dn = os.path.normpath(fname + '/' + i)
        if os.path.isdir(dn) and i != '.olex' and i != 'olex2':
          dr = FolderView.node(i, dn)
          dr.expand(mask, dn)
          if len(dr.content):
            self.content.append(dr)
        else:
          if(os.path.splitext(i)[1] in mask):
            self.content.append(FolderView.node(i, dn))

  def list(self, mask=".ins;.res;.cif;.oxm"):
    r = OV.GetParam('user.folder_view_root')
    if not r:
      r = "."
    try:
      f = olx.ChooseDir('Select folder', '%s' % r)
    except RuntimeError:
      f = None
    if f:
      self.root = FolderView.node(f)
      self.root.expand(mask=set(mask.split(';')))
      OV.UpdateHtml()

  def generateHtml(self):
    import OlexVFS
    if not self.root:
      return "&nbsp;"
    OV.SetParam('user.folder_view_root', self.root.name)
    data = self.root.toStr()
    OlexVFS.write_to_olex('folder_view.data', data.encode('utf-8'))
    return "<input type='tree' manage noroot src='folder_view.data' name='fvt'" +\
           " onselect='spy.gui.tools.folder_view.loadStructure(html.GetValue(~name~))'" +\
           " height=200 width=" + str(int(olx.html.ClientWidth('self')) - 50) + ">"

  def loadStructure(self, v):
    if os.path.isfile(v):
      olex.m("reap '%s'" % v)

fv = FolderView()
olex.registerFunction(fv.list, False, "gui.tools.folder_view")
olex.registerFunction(fv.generateHtml, False, "gui.tools.folder_view")
olex.registerFunction(fv.loadStructure, False, "gui.tools.folder_view")

def start_where():
  if olx.IsFileLoaded() == "false":
    return
  from gui import SwitchPanel
#  if olx.xf.au.GetAtomCount() == "0" and olx.IsFileType('ires') == "true":
#    SwitchPanel('work')
#    flash_gui_control('btn-solve')
#    print "Use 'Solve' button in tab 'Work' to solve the structure."
#    return

  if olx.IsVar('start_where') == 'false':
    where = OV.GetParam('user.start_where').lower()
    SwitchPanel(where)
    olx.SetVar('start_where', False)

olex.registerFunction(start_where, False, "gui.tools")

def flash_def_button(control, wait, n):
  highlight_c = OV.GetParam('gui.html.highlight_colour', '##ff0000')
  off_colour = OV.GetParam('gui.action_colour')

  for i in range(n):
    OV.SetControlBG(control, highlight_c)
    OV.Refresh()
    olx.Wait(wait)
    OV.SetControlBG(control, off_colour)
    OV.Refresh()
    olx.Wait(wait)

def flash_gui_control(control, wait=300):
  ''' Flashes a control on the GUI in order to highlight it's position '''
  highlight_c = OV.GetParam('gui.html.highlight_colour', '##ff0000')
  if ';' in control:
    n = int(control.split(';')[1])
    control = control.split(';')[0]
  else:
    n = 2

  if 'DEFBTN' in control:
      flash_def_button(control, wait, n)
      return

  control_name = "IMG_%s" % control.upper()
  if '@' in control:
    print("@ in control")
    control_image = control.lower().split('@')[0]
  else:
    control_image = control

  if not olx.fs.Exists("%son.png" % control_image):
    print("This image %s does not exist. So I can't make it blink" % control_image)
    return

  for i in range(n):
    if "element" in control:
      new_image = "up=%son.png" % control_image
      OV.SetImage(control_name, new_image)
    elif control.endswith('_bg'):
      cmd = 'html.setBG(%s,%s)' % (control_image.rstrip('_bg'), highlight_c)
      olex.m(cmd)
    else:
      new_image = "up=%soff.png" % control_image
      OV.SetImage(control_name, new_image)
    OV.Refresh()
    olx.Wait(wait)

    if "element" in control:
      new_image = "up=%soff.png" % control
      OV.SetImage(control_name, new_image)
    elif control.endswith('_bg'):
      cmd = 'html.setBG(%s,%s)' % (control.rstrip('_bg'), '#fffff')
      olex.m(cmd)
    elif 'cbtn' in control:
      new_image = "up=%son.png" % control_image
      OV.SetImage(control_name, new_image)
    else:
      new_image = "up=%shighlight.png" % control_image
      OV.SetImage(control_name, new_image)
    OV.Refresh()
    olx.Wait(wait)

  if not control.endswith('_bg'):
    new_image = "up=%soff.png" % control_image
    OV.SetImage(control_name, new_image)

olex.registerFunction(flash_gui_control, False, "gui.tools")

_key_base = {'keep': False, 'value': None}

def timage_key_base(keep):
  """keep=True: _timage_key reads its common part (the gui phil, the fonts)
  once for all the images that follow, until keep=False (theme.live)."""
  _key_base.update(keep=keep, value=None)

def _timage_key(img_txt, img_type):
  import hashlib
  common = _key_base['value']
  if common is None:
    common = _timage_key_common()
    if _key_base['keep']:
      _key_base['value'] = common
  if not common:
    return None
  s = '\n'.join((img_txt, img_type, common))
  return hashlib.sha1(s.encode('utf-8', 'surrogatepass')).hexdigest()

def _timage_key_common():
  # Everything make_timage reads for a plugin header: the gui phil (and gui.* values kept in
  # structure_params), panel width, dpi scale, language encoding, Pillow, the drawing code and fonts.
  # '' (no caching) when a value has no stable text form.
  import PIL, PilTools, ImageTools, FontInstances
  if not IT.dpi_scale:
    IT.get_available_width() # what the first resize_image would do anyway
  out = [PIL.__version__, repr(PilTools.TI.width), repr(IT.dpi_scale),
         repr(ImageTools.dpi_scaling), str(IT.gui_language_encoding)]
  # image labels are translated (PilTools.translate_label): the language and its dictionary
  try:
    out.append(str(olx.CurrentLanguage()))
  except Exception as err:
    print("Image cache key without the language: %s" % err)
    if hasattr(sys, '_wing_debugger'):
      raise
  dictionary = os.path.join(OV.BaseDir(), 'dictionary.txt')
  if os.path.exists(dictionary):
    st = os.stat(dictionary)
    out.append('%s %d %d' % (dictionary, st.st_mtime_ns, st.st_size))
  out += sorted("%s=%s" % kv for kv in olx.structure_params.items() if kv[0].startswith('gui'))
  def walk(o):
    if isinstance(o, list):
      out.append('[%d' % len(o))
      for x in o:
        walk(x)
    elif '__phil_name__' in getattr(o, '__dict__', ()):
      for k in sorted(o.__dict__):
        if not k.startswith('__phil_'):
          out.append(k)
          walk(o.__dict__[k])
    elif isinstance(o, (int, float, str, tuple, type(None))):
      out.append(repr(o))
    else:
      out.append(str(o)) # colour -> hex, Auto -> 'Auto'
  walk(OV.GuiParams())
  from gui.theme import fontfiles
  fonts = [e.path for d in fontfiles.font_dirs() if os.path.isdir(d)
           for e in os.scandir(d) if e.is_file()]
  for f in [PilTools.__file__, ImageTools.__file__, FontInstances.__file__, OlexVFS.__file__, __file__] +\
           sorted(fonts):
    st = os.stat(f)
    out.append('%s %d %d' % (f, st.st_mtime_ns, st.st_size))
  s = '\n'.join(out)
  return '' if ' at 0x' in s else s

@survives_vfs_clear
def make_single_gui_image(img_txt="", img_type='h2', force=False):
  import PilTools
  import OlexVFS
  import marshal
  TI = PilTools.TI
  # The six PNGs depend only on _timage_key's inputs, so a start where none changed reuses the last
  # start's bytes (~0.15 s per header on a Cortex-A53). One file per header and look (light, dark):
  # a resize overwrites it, a look switch finds its own.
  from gui.skin import skin_is_dark
  cache = os.path.join(OV.DataDir(), 'gui_image_cache', '%s-%s%s.bin' % (
    img_type, img_txt.lower(), '-dark' if skin_is_dark() else ''))
  key = None if force or TI.advertise_new else _timage_key(img_txt, img_type)
  if key:
    try:
      with open(cache, 'rb') as f:
        k, files = marshal.load(f)
    except Exception:
      k = None
    if k == key:
      # the TI state make_timage would have left behind and other TI methods read
      TI.params = OV.GuiParams()
      TI.scale = OV.GetParam('gui.internal_scale')
      TI.highlight_colour = TI.params.html.highlight_colour.rgb
      for name, data in files:
        olex.writeImage(name, data, 0)
      return
  files = []
  states = ["on", "off", "highlight", "", "hover", "hoveron"]
  alias = img_type
  for state in states:
    if img_type == "h2":
      alias = "h1"
    elif img_type == "h1":
      alias = img_type
      img_type = "h2"
    image = TI.make_timage(item_type=alias, item=img_txt, state=state, titleCase=False, force=force)
    if image is None:
      continue
    name = "%s-%s%s.png" % (img_type, img_txt.lower(), state)
    files.append((name, OlexVFS.save_image_to_olex(image, name, 0)))
  if key:
    try:
      os.makedirs(os.path.dirname(cache), exist_ok=True)
      with open(cache + '.%d' % os.getpid(), 'wb') as f:
        marshal.dump((key, files), f)
      os.replace(cache + '.%d' % os.getpid(), cache)
    except OSError:
      pass

def inject_into_tool(tool, t, where, befaf='before'):
  import OlexVFS
  txt = OlexVFS.read_from_olex('%s/%s' % (OV.BaseDir(), tool))
  if befaf == 'before':
    txt = txt.replace(where, "%s%s" % (t, where))
  else:
    txt = txt.replace(where, "%s%s" % (where, t))
  OlexVFS.write_to_olex('%s/%s' % (OV.BaseDir(), tool), txt)

def __inject_into_tool(tool, t, where, befaf='before'):
  import OlexVFS
  txt = OlexVFS.read_from_olex('%s/%s' % (OV.BaseDir(), tool))
  if befaf == 'before':
    txt = txt.replace(where, "%s%s" % (t, where))
  else:
    txt = txt.replace(where, "%s%s" % (where, t))
  OlexVFS.write_to_olex('%s%s' % (OV.BaseDir(), tool), u, txt)

@survives_vfs_clear
def add_tool_to_index(scope="", link="", path="", location="", before="", filetype="", level="h2", state="2", image="", onclick=""):
  import OlexVFS
  if not OV.HasGUI:
    return

  if not scope:
    return

  if not link:
    return

  if not path:
    return

  ''' Automatically add a link to GUI to an Olex2 index file. '''
  if not location:
    location = OV.GetParam('%s.gui.location' % scope)
  if not before:
    before = OV.GetParam('%s.gui.before' % scope)
  if not location:
    return

  _ = r"%s/%s" % (OV.BaseDir(), location)
  if os.path.exists(_):
    file_to_write_to = _
  else:
    file_to_write_to = r'%s/etc/gui/blocks/index-%s.htm' % (OV.BaseDir().replace(r"//", "/"), location)
  if not os.path.exists(file_to_write_to):
    print("This location does not exist: %s" % file_to_write_to)
    file_to_write_to = '%s/etc/gui/blocks/index-%s.htm' % (OV.BaseDir().replace(r"//", "/"), "tools")
    before = "top"

  file_to_write_to = file_to_write_to.replace(r"//", "/")
  txt = OlexVFS.read_from_olex(file_to_write_to).decode()

  if onclick:
    OlexVFS.write_to_olex('%s/%s.htm' % (path, link), "")

  if not filetype:
    t = r'''
<!-- #include %s-%s-%s-%s "'%s/%s.htm'";gui\blocks\tool-off.htm;image=%s;onclick=%s;%s; -->''' % (level, location, scope, link, path, link, image, onclick, state)
  else:
    t = r'''
<!-- #includeif IsFileType('%s') %s-%s-%s-%s %s/%s.htm;gui\blocks\tool-off.htm;image=%s;onclick=%s;%s; -->''' % (filetype, level, location, scope, link, path, link, image, onclick, state)

  if t not in txt:
    if before.lower() == "top":
      u = "%s\n%s" % (t, txt)
    elif before not in txt or before.lower() == "end":
      u = "%s\n%s" % (txt, t)
    else:
      u = ""
      # splitlines: the index is written back below with \n only, so a second tool would otherwise see the whole
      # index as one line and land at the very top of the tab (above the solve/refine toolbar)
      placed = False   # once, before the first match: "history" is also in the name of History Lanes
      for line in txt.strip().splitlines():
        if not line:
          continue
        li = line
        if r"<!-- #include" not in line:
          li = ""
        if placed:
          u += "%s\n" % line.strip()
        elif "%s-%s" % (location, before) in line or before in line:
          placed = True
          u += "%s\n%s\n" % (t, li)
        else:
          u += "%s\n" % line.strip()
    OlexVFS.write_to_olex(file_to_write_to, u, 0)
  else:
    OlexVFS.write_to_olex(file_to_write_to, txt, 0)

  # a user layout (gui.layout) may put this tool on another tab or hide it
  from gui import layout
  layout.tool_added()

  make_single_gui_image(link, img_type=level)

def checkErrLogFile():
  logfile = "%s/PythonError.log" % OV.DataDir()
  logfile = logfile.replace("\\\\", "\\")
  global have_found_python_error
  if not have_found_python_error:
    f = open(logfile, 'r')
    if len(f.readlines()) > 0:
      have_found_python_error = True
    f.close()
  if have_found_python_error:
    return '''
    <a href='external_edit "%s"'>
    <zimg border='0' src='toolbar-stop.png'></a>
    ''' % (logfile)
  else:
    return ""

OV.registerFunction(checkErrLogFile, True, 'gui.tools')

_have_CAP = None

def haveCAP():
  if sys.platform[:3] != "win":
    return False
  global _have_CAP
  if _have_CAP:
    return True
  if _have_CAP is None:
    try:
      import olex_reg as reg
      par_association = reg.Read(".par", "", "HKCR")
      if not par_association or "CrysAlis" not in par_association:
        _have_CAP = False
        return False
      if par_association:
        if not reg.ListKeys("Software\\Rigaku\\", "HKLM"):
          _have_CAP = False
        else:
          _have_CAP = True
    except:
      _have_CAP = False
  return _have_CAP

OV.registerFunction(haveCAP, True, 'gui.tools')

def checkPlaton():
  retVal = '''
  $spy.MakeHoverButton('toolbar-platon', "platon")
  '''
  try:
    if olx.GetVar("HavePlaton") == "True":
      return retVal
    else:
      return ""
  except:
    pass
  prg_name = "platon"
  if sys.platform[:3] == "win":
    prg_name += ".exe"
  have_platon = olx.file.Which(prg_name)
  if have_platon:
    olx.SetVar("HavePlaton", True)
    return retVal
  else:
    olx.SetVar("HavePlaton", False)
    return ""

OV.registerFunction(checkPlaton, True, 'gui.tools')

def MakeElementButtonsFromFormula(action='mode', scope=""):
  # Produces buttons for all atom types currently present in the model. Action 'mode' will go to 'change atom type' mode, action 'select' will simply select the atom types in question

  if debug:
    # print "--- Making Element Formulae"
    t1 = time.time()

  from PilTools import TI
  global last_formula
  global last_element_html
  model_formula = olexex.OlexRefinementModel().currentFormula()
  mf = ["%s:%s" % (x, model_formula[x]) for x in model_formula.keys()]
  mf.sort()

  formula = olx.xf.GetFormula('list')
  if mf == last_formula:
    if olx.fs.Exists("btn-elementHoff.png") == "true":
      return last_element_html

#  from PilTools import ButtonMaker
#  icon_size = OV.GetParam('gui.skin.icon_size')
  totalcount = 0
  btn_dict = {}
  if not formula:
    return
  f = formula.split(',')

  Z_prime = float(olx.xf.au.GetZprime())
  Z = float(olx.xf.au.GetZ())
  html = ""

  isSame = True
  formula_l = []
  for element in f:
    symbol = element.split(':')[0]
    max_ele = float(element.split(':')[1])
    max_ele = round(max_ele, 2)
    present = round(model_formula.get(symbol, 0), 2)

    if symbol != "H":
      totalcount += max_ele

    max_ele = max_ele * Z_prime
    c = ""
    if present < max_ele:
      bgcolour = (250, 250, 250)
      c = 'b'
      isSame = False
    elif present == max_ele:
      bgcolour = (210, 255, 210)
      c = 'g'
    else:
      bgcolour = (255, 210, 210)
      c = 'r'
      isSame = False

    if c:
      img_name = "btn-element%s_%s" % (symbol, c)

    name = "btn-element%s#%s" % (symbol, action)
    if action == "mode":
      target = OV.TranslatePhrase('change_element-target')
      command = 'spy.ElementButtonStates(%s)' % symbol
      namelower = 'btn-element%s' % (name)
    if action == "select":
      target = OV.TranslatePhrase('change_element-target')
      command = 'spy.ElementButtonSelectStates(%s)' % symbol
      namelower = 'btn-element%s' % (name)

    d = {}
    d.setdefault('name', name)
    d.setdefault('scope', scope)
    d.setdefault('img_name', img_name)
    d.setdefault('symbol', symbol)
    d.setdefault('cmds', command)
    d.setdefault('target', target + symbol)
    d.setdefault('bgcolor', OV.GetParam('gui.html.table_firstcol_colour'))

    control = "IMG_%s" % name.upper()
    if debug:
      pass
      # print "  EB1(%s): %.5f" %(control,(time.time() - t1))
    if olx.fs.Exists("%s.png" % img_name) != "true":
      TI.make_element_buttons(symbol)

    if OV.IsControl(control):
      OV.SetImage(control, "up=%soff.png,down=%son.png,hover=%shover.png" % (img_name, img_name, img_name))

    html += '''
<input
  name=IMG_BTN-ELEMENT%(symbol)s@%(scope)s
  type="button"
  image="up=%(img_name)soff.png,down=%(img_name)son.png,hover=%(img_name)shover.png"
  hint="%(target)s"
  onclick="%(cmds)s"
  bgcolor=%(bgcolor)s
>
''' % d

  if action == "mode":
    d['namelower'] = 'Table'
    html += '''
  <input
    name=IMG_BTN-ELEMENT...%(scope)s
    type="button"
    image="up=%(namelower)soff.png,down=%(namelower)son.png,hover=%(namelower)shover.png"
    hint="Chose Element from the periodic table"
    onclick="spy.ElementButtonStates('')"
    bgcolor=%(bgcolor)s
  >
  ''' % d

#  OV.write_to_olex('element_buttons.htm', html, 0)

  im_name = 'IMG_BTN-ELEMENT%s' % symbol
  OV.SetImage(im_name, name)

  if isSame:
    OV.SetImage("IMG_TOOLBAR-REFRESH", "up=toolbar-blank.png,down=toolbar-blank.png,hover=toolbar-blank.png")
  else:
    OV.SetImage("IMG_TOOLBAR-REFRESH", "up=toolbar-refresh.png,down=toolbar-refresh.png,hover=toolbar-refresh.png")

  olexex.SetAtomicVolumeInSnumPhil(totalcount)
  last_element_html = html
  f.sort()
  last_formula = f
  return html

def ElementButtonStates(symbol):
  if not symbol:
    e = olx.ChooseElement()
    if not e:
      return
    symbol = e
  if OV.GetParam('olex2.full_mode') == 'name -t=%s' % symbol:
    olex.m('mode off')
  else:
    if olex.f('Sel()') == '':
      olex.m('mode name -t=%s' % symbol)
    else:
      olex.m('name sel %s' % symbol)
      olex.m('sel -u')

global sel_element
global sel_list
sel_element = ""
sel_list = []

def ElementButtonSelectStates(symbol):
  global sel_element
  global sel_list
  control = "IMG_BTN-ELEMENT%s" % symbol
  img_name = "btn-element%s" % (symbol)

  if sel_element == symbol or symbol in sel_list:
    olex.m('sel $%s -u' % symbol)
    sel_element = ""
    sel_list.remove(symbol)
    onoff = "off"
  else:
    olex.m('sel $%s' % symbol)
    sel_element = symbol
    sel_list.append(symbol)
    onoff = "on"
  if OV.IsControl(control):
    OV.SetImage(control, "up=%s%s.png,hover=%son.png" % (img_name, onoff, img_name))

if haveGUI:
  OV.registerFunction(ElementButtonStates)
  OV.registerFunction(ElementButtonSelectStates)
  OV.registerFunction(MakeElementButtonsFromFormula)

def add_mask_content(i, which):
  is_CIF = (olx.IsFileType('cif') == 'true')
  i = int(i)
  global current_sNum
  bases = ['smtbx', 'squeeze']
  base = bases[0]
  current_sNum = OV.ModelSrc()
  contents = olx.cif_model[current_sNum].get('_%s_masks_void_%s' % (base, which))
  if not contents:
    base = bases[1]
    contents = olx.cif_model[current_sNum].get('_%s_masks_void_%s' % (base, which))
    if not contents:
      if is_CIF:
        contents = olx.Cif('_%s_void_nr' % base).split(",")
  user_value = str(OV.GetUserInput(0, "Edit Mask %s for Void No %s" % (which, i), contents[i - 1]))
  idx = i - 1
  _ = list(contents)
  _[idx] = user_value
  olx.cif_model[current_sNum]['_%s_masks_void_content' % base] = _
  OV.UpdateHtml()

OV.registerFunction(add_mask_content)

def copy_mask_infro_from_comment():
  pass

def get_mask_info_old():

  global current_sNum
  import gui
  current_sNum = OV.ModelSrc()
  header_row = gui.tools.TemplateProvider.get_template('mask_output_table_header', force=debug)
  d = {}
  bases = ['smtbx_masks', 'platon_squeeze']
  base = bases[0]
  is_CIF = (olx.IsFileType('cif') == 'true')

  numbers = olx.cif_model[current_sNum].get('_%s_void_nr' % base, None)

  if numbers == ['n/a']:
    return "no mask info"

  if not numbers:
    base = bases[1]
    numbers = olx.cif_model[current_sNum].get('_%s_void_nr' % base)
    if not numbers:
      if is_CIF:
        numbers = olx.Cif('_%s_void_nr' % base).split(",")
        if not numbers:
          return "No mask information"
      else:
        return "No mask information"

  if is_CIF:
    volumes = olx.Cif('_%s_void_volume' % base).split(",")
    electrons = olx.Cif('_%s_void_count_electrons' % base).split(",")
    contents = olx.Cif('_%s_void_content' % base).split(",")
    details = olx.Cif('_%s_details' % base).split(",")

  else:
    volumes = olx.cif_model[current_sNum].get('_%s_void_volume' % base)
    electrons = olx.cif_model[current_sNum].get('_%s_void_count_electrons' % base)
    contents = olx.cif_model[current_sNum].get('_%s_void_content' % base)
    details = olx.cif_model[current_sNum].get('_%s_details' % base)

  t = "<table>"
  t += gui.tools.TemplateProvider.get_template('mask_output_table_header', force=debug)

  for number, volume, electron, content in zip(numbers, volumes, electrons, contents):
    d = {}
    d['number'] = number
    d['electron'] = electron
    d['volume'] = volume
    content = content.strip("'")

    if volume == "n/a":
      return

    if float(volume) < 20:
      continue
    if float(electron) != 0:
      v_over_e = float(volume) / float(electron)
      if v_over_e < 3:
        v_over_e_html = "<font color='red'><b>%.2f</b></font>" % v_over_e
      elif v_over_e > 7:
        v_over_e_html = "<font color='red'><b>%.2f</b></font>" % v_over_e
      else:
        v_over_e_html = "<font color='green'><b>%.2f</b></font>" % v_over_e
    else:
      v_over_e_html = "n/a"

    d['v_over_e'] = v_over_e_html

    content = '%s <a target="Please enter the contents that are present in this void. After re-caluclating the mask, this information will get lost, so please enter it once all solvent masking work has been done." href="spy.add_mask_content(%s,content)">(Edit)</a>' % (content, number)
    details = '<a href="spy.add_mask_content(%s,detail)"> (Edit)</a>' % (number)
    d['content'] = content
    d['details'] = details

    t += gui.tools.TemplateProvider.get_template('mask_output_table_row', force=debug) % d
#  t += "<tr><td>%(details)s</td></tr></table>" %d
  t += "</table>"
  return t

OV.registerFunction(get_mask_info_old, False, 'gui.tools')

def is_masked_moiety_in_formula(txt_formula):
  isSame = False
  if len(txt_formula) > 100:
    return "Too Much Stuff"
  present = olx.xf.au.GetFormula()
  regex = re.compile(r"(?P<ele>[a-zA-Z]) (\s|\b)", re.X | re.M | re.S)
  txt_formula = regex.sub(r'\g<ele>1 ', txt_formula).strip()
  present = regex.sub(r'\g<ele>1 ', present).strip()
  present_l = present.split()
  txt_formula_l = txt_formula.split()
  present_l.sort()
  txt_formula_l.sort()
  isSame = False
  if present_l == txt_formula_l:
    isSame = True
  return isSame

olex.registerFunction(is_masked_moiety_in_formula, False, "gui.tools.is_masked_moiety_in_formula")

def makeFormulaForsNumInfo():
  global current_sNum
  if timer:
    t1 = time.time()

  txt_formula = olx.xf.GetFormula('', 3)
  # if OV.GetVar("makeFormulaForsNumInfo", "") == txt_formula and not OV.GetParam("snum.refinement.use_solvent_mask"):
    # if debug:
      ###print("Formula sNum (2): %.5f" %(time.time() - t1))
    # return OV.GetVar("makeFormulaForsNumInfo_retVal")
  # else:
    #OV.SetVar("makeFormulaForsNumInfo", txt_formula)

  if olx.FileName() == "Periodic Table":
    return "Periodic Table"
  colour = ""

  isSame = gui.tools.is_masked_moiety_in_formula(txt_formula)
  # I don't know why this was here -- it might bite back!
    # if current_sNum != OV.FileName():
      ##current_sNum = OV.FileName()

  l = ['3333', '6667']
  for item in l:
    if item in txt_formula:
      colour = OV.GetParam('gui.red').hexadecimal
  if not colour:
    colour = OV.GetParam('gui.html.formula_colour').hexadecimal
  font_size = OV.GetParam('gui.html.formula_size')
  panelwidth = int(olx.html.ClientWidth('self'))
  q = len(txt_formula) / (panelwidth - (0.60 * panelwidth))
  if q > 0.26:
    font_size -= 4
  elif q > 0.23:
    font_size -= 3
  elif q > 0.20:
    font_size -= 2
  elif q > 0.16:
    font_size -= 1
  if font_size < 1:
    font_size = 1

  html_formula = olx.xf.GetFormula('html', 1).replace("</sub>", "<font size='2'></font></sub>")
  formula_string = "<font size=%s color=%s>%s</font>" % (font_size, colour, html_formula)
  d = {}
  d.setdefault('cmds', "fixunit xf.au.GetZprime()>>spy.MakeElementButtonsFromFormula()>>html.Update")

  if OV.GetParam("snum.refinement.use_solvent_mask"):
    if isSame:
      img_name = 'toolbar-mask_same'
      OV.SetImage("IMG_TOOLBAR-REFRESH", "up=toolbar-mask_same.png,down=toolbar-mask_same.png,hover=toolbar-mask_same.png")
      d.setdefault('target', "A solvent mask has been used, but your sum formula only shows what is in your model. Please make sure include what has been masked in the formula!")
      d['cmds'] = "html.ItemState * 0 tab* 2 tab-work 1 logo1 1 index-work* 1 info-title 1>>html.ItemState cbtn* 1 cbtn-refine 2 *settings 0 refine-settings 1"
      OV.SetVar("mask_but_same", True)
    else:
      img_name = 'toolbar-mask_ok'
      OV.SetImage("IMG_TOOLBAR-REFRESH", "up=toolbar-mask_ok.png,down=toolbar-mask_ok.png,hover=toolbar-mask_ok.png")
      d.setdefault('target', "A solvent mask has been used, and therefore the formula should differ from what is in the model. Nothing to do!")
      OV.SetVar("mask_but_same", False)

  else:
    if not isSame:
      img_name = 'toolbar-refresh'
      OV.SetImage("IMG_TOOLBAR-REFRESH", "up=toolbar-refresh.png,down=toolbar-refresh.png,hover=toolbar-refresh.png")
      d.setdefault('target', "Update Formula with current model")
    else:
      d = {}
      refresh_button = ""
      #img_name = 'toolbar-blank'
      #OV.SetImage("IMG_TOOLBAR-REFRESH", "up=blank.png,down=blank.png,hover=blank.png")
      #formula = olx.xf.au.GetFormula()
      #d.setdefault('target', "Everything is up-to-date")

  if d:
    d.setdefault('img_name', img_name)
    d.setdefault('bgcolor', OV.GetParam('gui.html.table_firstcol_colour'))
    refresh_button = '''
    <input
      name=IMG_TOOLBAR-REFRESH
      type="button"
      image="up=%(img_name)soff.png,down=%(img_name)son.png,hover=%(img_name)shover.png"
      hint="%(target)s"
      onclick="%(cmds)s"
      bgcolor="%(bgcolor)s"
    >''' % d

  # the formula starts where the sNum title's text does (gui.timage.snumtitle.left),
  # less the two cellspacing='1' of the tables around it (snum-info.htm)
  indent = max(0, int(OV.GetParam('gui.timage.snumtitle.left') or 0) - 2)
  spacer = "<td width='%i'><font size='1'>&nbsp;</font></td>" % indent if indent else ""
  update = '<table border="0" cellpadding="0" cellspacing="0"><tr>%s<td>%s</td><td>%s</td></tr></table>' % (spacer, formula_string, refresh_button)
  #fn = "%s_snumformula.htm" %OV.ModelSrc()
  fn = "snumformula.htm"
  OV.write_to_olex(fn, update)
  # if debug:
    ##print("Formula sNum (2): %.5f" %(time.time() - t1))
  retVal = "<!-- #include snumformula %s;1 -->" % fn
  OV.SetVar("makeFormulaForsNumInfo_retVal", retVal)
  return retVal

OV.registerFunction(makeFormulaForsNumInfo)

def make_cell_dimensions_display():
  t1 = time.time()

  global current_sNum
  l = ['a', 'b', 'c', 'alpha', 'beta', 'gamma']
  d = {}
  for x in l:
    val = olx.xf.uc.CellEx(x)
    if "90.0" in val and "(" in val or '90(' in val and not "." in val:
      help_txt = "Help from File does not exist. Apologies."
      help = '''
$spy.MakeHoverButton('btn-info@cell@%s',"spy.make_help_box -name=cell-not-quite-90 -popout='False' -helpTxt='%s'")''' % (x, help_txt)
      _ = os.path.join(OV.BaseDir(), "etc", "gui", "help", "cell_angle_not_quite_90.htm")
      if os.path.exists(_):
        help_txt = open(_, 'r').read()
      href = "spy.make_help_box -name=cell-angle-not-quite-90 -popout=False -helpTxt='%s'" % help_txt
      val = '<a href="%s"><font color="%s"><b>%s</b></font></a>' % (href, OV.GetParam('gui.red').hexadecimal, val)
    d[x] = val

  d['volume'] = olx.xf.uc.VolumeEx()
  d['Z'] = olx.xf.au.GetZ()
  d['Zprime'] = olx.xf.au.GetZprime()

  t = gui.tools.TemplateProvider.get_template('snum_cell_display', force=debug) % d
  OV.write_to_olex('celldimensiondisplay.htm', t)
  # if debug:
    # print "Cell: %.5f" %(time.time() - t1)
  return "<!-- #include celldimensiondisplay celldimensiondisplay.htm;1 -->"

OV.registerFunction(make_cell_dimensions_display, True, "gui.tools")

def weightGuiDisplay_FK():
  if olx.IsFileType('ires').lower() == 'false':
    return ''
  if 'shelx' not in OV.GetParam('snum.refinement.weighting_scheme').lower() and 'default' not in OV.GetParam('snum.refinement.weighting_scheme').lower():
      return "<td width='35%' align='left'>No parameters applicable</td>"
  total = """
    <td width='4%' align='left'>
      BUTTON
    </td>
    <td width='31%' align='left'>
      TEMPLATE
    </td>"""
  tol_green, tol_orange = 0.01, 0.1
  current_weight = olx.Ins('weight')
  if current_weight == "n/a":
    return ""
  current_weight = current_weight.split()
  if len(current_weight) == 1:
    current_weight = [current_weight[0], '0']
  length_current = len(current_weight)
  suggested_weight = OV.GetParam('snum.refinement.suggested_weight')
  if suggested_weight is None:
    suggested_weight = []
  if len(suggested_weight) < length_current:
    for i in range(length_current - len(suggested_weight)):
      suggested_weight.append(0)
  d = {}
  if suggested_weight:
    for i, (curr, sugg) in enumerate(zip(current_weight, suggested_weight)):
      curr = float(curr)
      _curr = abs(curr)
      if _curr == 0:
        prec = 3
      else:
        prec = min(3, max(0, 2 - int(math.floor(math.log10(_curr)))))

      if sugg >= curr * (1 - tol_green) and sugg <= curr * (1 + tol_green):
        colour = gui_green
      elif sugg >= curr * (1 - tol_orange) and sugg <= curr * (1 + tol_orange):
        colour = gui_orange
      else:
        colour = gui_red

      _ = "%%.%sf" % prec
      curr = (_ % curr).lstrip('0')
      sugg = (_ % sugg).lstrip('0')

      dd = {'curr_%i' % (i + 1): curr,
            'sugg_%i' % (i + 1): sugg,
            'col_%i' % (i + 1): colour,
            }
      d.update(dd)

  weight_display = gui.tools.TemplateProvider.get_template('weight_button', force=debug) % d
  weight_button = gui.tools.TemplateProvider.get_template('weight_toggle')
  new = total.replace("TEMPLATE", weight_display).replace("BUTTON", weight_button)
  return new

OV.registerFunction(weightGuiDisplay_FK, True, "gui.tools")

def weightGuiDisplay():
  if olx.IsFileType('ires').lower() == 'false':
    return ''
  d = {}
  weight_display = ""
  current_weight = olx.Ins('weight')
  if current_weight:
    if current_weight == "n/a":
      olex.m('spy.gui.UpdateWeight')
      current_weight = olx.Ins('weight')
      if current_weight == "n/a":
        return ""
    try:
      current_weight = current_weight.split()
    except:
      current_weight = "No Weights"

  total = gui.tools.TemplateProvider.get_template('weight_total', force=debug)

  if len(current_weight) == 1:
    current_weight.append('0')
  length_current = len(current_weight)
  width = f"{int(90 / length_current)}"

  suggested_weight = OV.GetParam('snum.refinement.suggested_weight')
  if suggested_weight is None:
    suggested_weight = []
  if len(suggested_weight) < length_current:
    for i in range(length_current - len(suggested_weight)):
      suggested_weight.append(0)

  if not OV.GetParam('snum.refinement.weighting_scheme', None):
    OV.SetParam('snum.refinement.weighting_scheme', 'default')
  if 'shelx' not in OV.GetParam('snum.refinement.weighting_scheme').lower() and 'default' not in OV.GetParam('snum.refinement.weighting_scheme').lower():
      return "<td width='35%' align='left'>No parameters applicable</td>"
  tol_green, tol_orange = 0.01, 0.1
  d = {}
  if suggested_weight:
    for i, (curr, sugg) in enumerate(zip(current_weight, suggested_weight)):
      try:
        curr = float(curr)
      except:
        return f"{curr}"
      _curr = abs(curr)
      if _curr == 0:
        prec = 3
      else:
        prec = min(3, max(0, 2 - int(math.floor(math.log10(_curr)))))

      ## Sort out colours; no rating if the update is disabled: plain text in
      ## a colour that reads on the button (was #000000, invisible on dark themes)
      if OV.GetParam('snum.refinement.update_weight') == False:
        colour = plain_text_on(gui_light_grey)
      else:
        if sugg >= curr * (1 - tol_green) and sugg <= curr * (1 + tol_green):
          colour = gui_green
        elif sugg >= curr * (1 - tol_orange) and sugg <= curr * (1 + tol_orange):
          colour = gui_orange
        else:
          colour = gui_red

      _ = "%%.%sf" % prec
      curr = (_ % curr).lstrip('0')
      sugg = (_ % sugg).lstrip('0')
      name = f"Weight_{i + 1}"
      if OV.GetParam('snum.refinement.update_weight'):
        click = "UpdateWght>>spy.gui.tools.weightGuiDisplay()"
      else:
        click = "spy.gui.tools.user_input_weight()>>spy.gui.tools.weightGuiDisplay()"
      d = {'curr': curr,
           'sugg': sugg,
           'fg': colour,
           'bg': gui_light_grey,
           'click': click,
           'width': width,
           'name': name,
           }
      weight_display += gui.tools.TemplateProvider.get_template('weight_button', force=debug) % d

      if OV.IsControl(name):
        OV.SetControlValue(name, "%(curr)s | %(sugg)s" % d)
        OV.SetControlFG(name, "%(fg)s" % d)

  weight_button = gui.tools.TemplateProvider.get_template('weight_toggle')
  weight_display = total.replace("TEMPLATE", weight_display).replace("BUTTON", weight_button)

  return weight_display

OV.registerFunction(weightGuiDisplay, True, "gui.tools")

def _luminance(colour):
  try:
    r, g, b = colour.rgb[:3]
  except AttributeError:
    c = str(colour).lstrip('#')
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0

def plain_text_on(bg):
  """The theme's text colour if it reads on bg, else black or white."""
  fg = OV.GetParam('gui.html.font_colour')
  try:
    lb = _luminance(bg)
    if abs(_luminance(fg) - lb) >= 0.4:
      return fg.hexadecimal
    return '#000000' if lb > 0.5 else '#ffffff'
  except (ValueError, IndexError, AttributeError, TypeError) as err:
    print("Weight text colour: %s" % err)
    if hasattr(sys, '_wing_debugger'):
      raise
    return '#000000'

_WEE_N = [0]

def wee_button(text, onclick, hint="", colour=None, name=None, width=None):
  """A 'wee button': a small flat button in the skin's link-button colours,
  just wider than its label, sitting on the text line, for clickable values
  in running text and tables (as CifPlus' manuscript buttons). colour: the
  label colour (default the skin's link colour). The GUI's Enlarge factor
  scales the size; the font is the small one."""
  try:
    from gui.theme.scale import current
    f = current()
  except Exception as err:  # an Olex2 without gui.theme: unscaled
    print("wee_button: no GUI scale (%s)" % err)
    f = 1.0
  if name is None:
    _WEE_N[0] += 1
    name = "WEE_BTN_%d" % _WEE_N[0]
  text = str(text)
  if width is None:  # ~4.9 px a character at scale 1, plus a little padding
    width = int((6 + 4.9 * len(text)) * f)
  def esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "&apos;")
  return ("<font size='-1'><input type='button' name='%s' value='%s' width='%d' height='%d' "
          "flat valign='bottom' bgcolor='%s' fgcolor='%s' hint='%s' onclick='%s'></font>" % (
            name, esc(text), width, int(10 * f), OV.GetVar('linkButton.bgcolor'),
            colour or OV.GetVar('linkButton.fgcolor'), esc(hint), onclick.replace("'", "&apos;")))

def user_input_weight():
  current_weight = olx.Ins("weight")
  if current_weight == "n/a":
    current_weight = 0.2
    if OV.IsEDData():
      current_weight = 0.05
  res = OV.GetUserInput(1,"Weight", current_weight)
  if res:
    args = list(map(float, res.split()))
    olx.UpdateWght(*args)

OV.registerFunction(user_input_weight, True, "gui.tools")

def number_non_hydrogen_atoms():
  return sum(atom['occu'][0] for atom in self.atoms() if atom['type'] not in ('H', 'Q'))

def getExpectedPeaks():
  orm = olexex.OlexRefinementModel()
  return orm.getExpectedPeaks()

def make_exti_swat_gui():
  html = ""
  if OV.IsEDRefinement():
    html = gui.tools.TemplateProvider.get_template('edt_gui', force=debug)
    import olex_gui
    html = olex_gui.PreprocessHtml(html)
  else:
    exti = olx.xf.rm.Exti()
    if exti and exti != "n/a":
      html = gui.tools.TemplateProvider.get_template('exti_gui', force=debug)
      from NoSpherA2.utilities import dev_features
      from cctbx_olex_adapter import exti_aniso_correction
      if dev_features() and exti_aniso_correction:
        html += gui.tools.TemplateProvider.get_template('exti_aniso_gui', force=debug)
    else:
      swat = olx.xf.rm.SWAT()
      if swat and swat != "n/a":
        html = gui.tools.TemplateProvider.get_template('swat_gui', force=debug)
    if not html:
      html = gui.tools.TemplateProvider.get_template('exti_or_swat_gui', force=debug)
  return html

OV.registerFunction(make_exti_swat_gui, True, "gui.tools")

def exti_aniso_on():
  return bool(OV.GetHeaderParam('exti.aniso'))

OV.registerFunction(exti_aniso_on, True, "gui.tools")

def set_exti_aniso_gui(on):
  # the tensor starts from X = EXTI*I, the isotropic model; EXTI keeps tr(X)/3
  if str(on).lower() == 'true':
    from cctbx_olex_adapter import set_exti_aniso
    x = float(olx.xf.rm.Exti().split('(')[0])
    set_exti_aniso((x, x, x, 0, 0, 0))
  else:
    OV.ClearHeaderParam('exti.aniso')
    OV.ClearHeaderParam('exti.aniso_su')

OV.registerFunction(set_exti_aniso_gui, True, "gui.tools")

def exti_aniso_str():
  values = OV.GetHeaderParam('exti.aniso')
  if not values:
    return ''
  values = [float(x) for x in values.split(',')]
  names = ('11', '22', '33', '12', '13', '23')  # order of set_exti_aniso
  sus = OV.GetHeaderParam('exti.aniso_su')
  if not sus:
    return ' '.join('X%s %.3g' % (n, v) for n, v in zip(names, values))
  from libtbx.utils import format_float_with_standard_uncertainty as fmt
  sus = [float(x) for x in sus.split(',')]
  return ' '.join('X%s %s' % (n, fmt(v, s)) for n, v, s in zip(names, values, sus))

OV.registerFunction(exti_aniso_str, True, "gui.tools")

def exti_aniso_row():
  # the tensor on a second line under EXTI: in the weight/EXTI/ACTA row it
  # pushed the row past 100 % and squeezed the weight buttons flat
  if olx.xf.rm.Exti() in ('', 'n/a'):
    return ''
  if OV.IsEDRefinement():
    # the first line has the EDT here; EXTI is refined only on request (refinement.py)
    if not OV.GetHeaderParamBool('ED.refinement.refine.exti'):
      return ''
    txt = "EXTI: <b>%s</b>" % refine_extinction()
  else:
    from NoSpherA2.utilities import dev_features
    txt = exti_aniso_str()
    if not txt or not dev_features():
      return ''
    txt = "X(EXTI): %s" % txt
  # a table of its own: a colspan cell in the first line's table widened the
  # Weight column; no bgcolor, the first line shows the panel colour.
  # row_table_off closes the </tr></table> opened here
  return ("</tr></table><table width='100%%' cellpadding='0' cellspacing='2'><tr>"
          "<td align='left'>%s</td>" % txt)

OV.registerFunction(exti_aniso_row, True, "gui.tools")

def refine_swat():
  retVal = ""
  _ = olx.xf.rm.SWAT()
  if "n/a" not in _.lower() and _ != '0':
    if " " in _:
      l = _.split(" ")
    else:
      l = [_]
    for item in l:
      if "(" in item:
        _ = item.split('(')
        swat = _[0]
        esd = _[1].rstrip(')')
        #swat_f = float(swat)
        #_ = len(swat) - len(esd) -2
        #esd_f = float("0.%s%s" %(_*"0", esd))
        #esd = "(%s)"
      else:
        swat = round(float(item), 3)
        esd = ""
        OV.SetParam('snum.refinement.refine_swat', 1)
        OV.SetParam('snum.refinement.refine_swat_tickbox', True)
      if esd:
        retVal += "%s(%s) " % (swat, esd)
      else:
        retVal += "%s " % (swat)
  else:
    OV.SetParam('snum.refinement.refine_swat', 0)
    OV.SetParam('snum.refinement.refine_swat_tickbox', False)
  return retVal

OV.registerFunction(refine_swat, True, "gui.tools")

def parse_value_su(text):
  """'0.00123(5)' -> (0.00123, 0.00005); '12.3' -> (12.3, None); None if no number.
  The digits in brackets count in units of the value's last decimal."""
  text = (text or '').strip()
  value, _, su = text.partition('(')
  try:
    v = float(value)
  except ValueError:
    return None
  su = su.rstrip(')').strip()
  if not su:
    return v, None
  decimals = len(value.split('.')[1]) if '.' in value else 0
  try:
    return v, int(su) * 10.0 ** -decimals
  except ValueError:
    return v, None

def format_value_su(value, su, eng_from=1000.0):
  """value(su) by the crystallographic rule: the su keeps two digits if they
  are 19 or less, else one; the value is rounded to the su's last digit.  From
  eng_from on, engineering notation: the exponent a multiple of 3, the digits
  in brackets counting in units of the mantissa's last digit (123(2)e3)."""
  import math
  if su is None or not (su > 0) or math.isinf(su) or math.isnan(value):
    if abs(value) >= eng_from:
      e = 3 * int(math.floor(math.log10(abs(value)) / 3))
      return '%.4ge%d' % (value / 10.0 ** e, e)
    return '%g' % value
  p = int(math.floor(math.log10(su)))
  n = int(round(su / 10.0 ** (p - 1)))
  if n <= 19:
    last = p - 1
  else:
    last = p
    n = int(round(su / 10.0 ** p))  # 2 to 10
  value = round(value / 10.0 ** last) * 10.0 ** last
  e = 0
  if value and abs(value) >= eng_from:
    e = 3 * int(math.floor(math.log10(abs(value)) / 3))
  shift = last - e
  if shift >= 0:
    txt = '%d(%d)' % (int(round(value / 10.0 ** e)), n * 10 ** shift)
  else:
    txt = '%.*f(%d)' % (-shift, value / 10.0 ** e, n)
  return txt + ('e%d' % e if e else '')

def refine_extinction():
  retVal = ""
  _ = olx.xf.rm.Exti()

  if "n/a" not in _.lower() and _ != '0':
    parsed = parse_value_su(_)
    if parsed is None:
      return _
    exti, su = parsed
    if su is None:
      OV.SetParam('snum.refinement.refine_extinction', 1)
      OV.SetParam('snum.refinement.refine_extinction_tickbox', True)
      # EXTI loses its su when the file is loaded again, as Auto Stereochem does
      # after an ED refinement; refinement.py keeps it in the header, with its value
      kept = (OV.GetHeaderParam('exti.su') or '').split()
      if len(kept) == 2 and abs(float(kept[0]) - exti) <= 1e-5 * abs(exti) + 1e-6:
        su = float(kept[1])
    # ED structures can have very large EXTI values and su's: rounded to the
    # su, engineering notation from 1000 on (format_value_su)
    retVal = format_value_su(exti, su)
  else:
    OV.SetParam('snum.refinement.refine_extinction', 0)
    OV.SetParam('snum.refinement.refine_extinction_tickbox', False)
  return retVal

  # The stuff below needs careful thinking about. For now, revert back to simple on/off operation. Sorry Guys!

  # snmum.refine_extinction 0: DO NOT refine extinction AGAIN
  # snmum.refine_extinction 1: Try and refine extinction
  # snmum.refine_extinction 2: Refine in any case

  # if getExpectedPeaks() > 2:
    # OV.SetParam('snum.refinement.refine_extinction',1)
    # return "Not Tested"

  #retVal = "n/a"
  #_ = olx.xf.rm.Exti()
  # if "n/a" not in _.lower() and _ != '0':
    #_ = _.split('(')
    #exti = _[0]
    #esd = _[1].rstrip(')')
    #exti_f = float(exti)
    #_ = len(exti) - len(esd) -2
    #esd_f = float("0.%s%s" %(_*"0", esd))

    #_ = OV.GetParam('snum.refinement.refine_extinction',1)
    # if _ == 3:
      #retVal = "%s(%s)"%(exti,esd)
      #retVal += "<font color=%s><b>*&nbsp;</b></font>" %gui_green
    # if _ == 0:
      # OV.SetParam('snum.refinement.refine_extinction_tickbox',False)
      #retVal="not refined<font color=%s><b>*&nbsp;</b></font>" %gui_red
    # else:
      #OV.SetParam('snum.refinement.refine_extinction_tickbox', True)

      # if exti_f/esd_f < 2:
        # print "Extinction was refined to %s(%s). From now on, it will no longer be refined, unless you tick the box in the refinement settings" %(exti, esd)
        # OV.SetParam('snum.refinement.refine_extinction',1)
        #olex.m("DelIns EXTI")
        #retVal = "%s(%s)"%(exti,esd)
      # else:
        #retVal = "%s(%s)"%(exti,esd)
  # else:
    # if OV.GetParam('snum.refinement.refine_extinction_tickbox'):
      #olex.m("AddIns EXTI")

  # return retVal

OV.registerFunction(refine_extinction, True, "gui.tools")

def deal_with_gui_phil(action):
  skin_name = OV.GetParam('gui.skin.name', 'default')
  skin_extension = OV.GetParam('gui.skin.extension', None)

  gui_phil_path = "%s/gui.phil" % (OV.DataDir())
  if action == 'load':
    #OV.SetHtmlFontSize()
    OV.SetHtmlFontSizeControls()
    skin_phils = []
    gui_skin_phil_path = "%s/etc/skins/%s.phil" % (OV.BaseDir(), skin_name)
    if not os.path.isfile(gui_skin_phil_path):
      gui_skin_phil_path = "%s/gui.params" % (OV.BaseDir())
    if os.path.isfile(gui_skin_phil_path):
      skin_phils.append(open(gui_skin_phil_path, 'r', encoding="utf-8").read())

    if skin_extension:
      gui_skin_phil_path = "%s/etc/skins/%s.phil" % (OV.BaseDir(), skin_extension)
      if os.path.isfile(gui_skin_phil_path):
        skin_phils.append(open(gui_skin_phil_path, 'r', encoding="utf-8").read())
    # same layers as gui.skin.deal_with_gui_phil: skin, extension, overlay,
    # scale (each plugin reloads the gui scope through here at start-up)
    from gui.theme import overlay, scale
    skin_phils.append(overlay.phil_for(skin_name))
    skin_phils = scale.with_scaled(olx.gui_phil_handler, skin_name, skin_phils)
    olx.gui_phil_handler.reset_scope_and_update('gui', skin_phils)
  else:
    olx.gui_phil_handler.save_param_file(
      file_name=gui_phil_path, scope_name='gui', diff_only=True)

def get_regex_l(src_file, base=None):
  global regex_l
  if not src_file:
    return False

  # if not src_file in regex_l:
  re_l = []
  l = None
  try:
    l = gui.file_open(src_file, base=base, readlines=True)
  except:
    l = open(src_file, 'r').readlines()
  if not l:
    return None
  for item in l:
    item = item.strip()
    if item.startswith('#') or not item:
      continue
    item_l = item.split("::")
    find = item_l[0].strip().strip("%%")
    replace = item_l[1].strip()
    re_l.append((find, replace))
  regex_l.setdefault('%s' % src_file, re_l)
  return regex_l[src_file]

def run_regular_expressions(txt, src_file=None, re_l=None, specific="", base=None):
  try:
    global regex_l
    if not re_l:
      re_l = get_regex_l(src_file, base=base)

    if timer:
      t_timer = time.time()
    for pair in re_l:
      if specific:
        if pair[0] != specific:
          continue
      regex = re.compile(r"%s" % pair[0], re.X | re.M | re.S | re.U)
      replace = pair[1].strip("'")
      replace = pair[1].strip('"')
      try:
        txt = regex.sub(r"%s" % replace, txt)
      except Exception as err:
        print(err)
    if timer:
      print_timer(tt, t_timer, pad="    ", sep="..")
  except Exception:
    if debug:
      PrintException()
  finally:
    return txt

class LogListen():
  def __init__(self):
    self.printed = []
    OV.registerCallback("onlog", self.onListen)

  def onListen(self, txt):
    self.printed.append(txt)

  def endListen(self):
    OV.unregisterCallback("onlog", self.onListen)
    l = []
    for item in self.printed:
      item = item.split('\r\n')
      for tem in item:
        if type(tem) == str:
          l.append(tem)
        else:
          for em in tem:
            l.append(em)
    return l

class Templates():
  def __init__(self):
    self.templates = {}
    self.get_all_templates()

  def get_template(self, name=None, force=debug, path=None, mask="*.*", marker='{-}', base=None, template_file=None):
    '''
    Returns a particular template from the Template.templates dictionary. If it doesn't exist, then it will try and get it, and return a 'not found' string if this does not succeed.
    -- if force==True, then the template will be reloaded
    -- if path is provided, then this location will also be searched.
    '''
    if not name:
      self.get_all_templates(path=path, mask=mask, marker=marker, template_file=template_file)
      return

    retVal = self.templates.get(name, None)
    if not retVal or force:
      self.get_all_templates(path=path, mask=mask, marker=marker, template_file=template_file)
      retVal = self.templates.get(name, None)
    # if not retVal:
      #import OlexVFS
      #path = os.path.join(path, name)
      #path = path.replace("\\","/")
      #retVal = OlexVFS.read_from_olex(path)
    if not retVal:
      return "Template <b>%s</b> has not been found." % name
    else:
      return retVal

  def get_all_templates(self, template_file=None, path=None, mask="*.*", marker='{-}'):
    '''
    Parses the path for template files.
    '''

    if template_file:
      g = []
      if not os.path.exists(template_file):
        template_file = os.path.join(path, template_file)
      g.append(template_file)

    else:
      if not path:
        path = os.path.join(OV.BaseDir(), 'util', 'pyUtil', 'gui', 'templates')
      if path[-4:-3] != ".":  # i.e. a specific template file has been provided
        g = glob.glob("%s%s%s" % (path, os.sep, mask))
      else:
        g = [path]
      _ = os.path.join(OV.DataDir(), 'custom_templates.html')
      if os.path.exists(_):
        g.append(_)

    for f_path in g:
      include = ["txt", "html", "htm"]
      ext = f_path.split(".")[-1:][0]
      if ext:
        if ext not in include:
          continue
      fc = gui.file_open(f_path, mode='r', base=path)
      if not fc:
        continue
      if not self._extract_templates_from_text(fc, marker=marker):
        name = os.path.basename(os.path.normpath(f_path))
        self.templates[name] = fc
    # for name in self.templates:
      #OlexVFS.write_to_olex(name, self.templates[name])

  def _extract_templates_from_text(self, t, marker):
    mark = marker.split('-')
    regex = re.compile(r't:(.*?)\%s(.*?)\%s' % (mark[0], mark[1]), re.DOTALL)
    m = regex.findall(t)
    if m:
      for item in m:
        name = item[0]
        content = item[1]
        self.templates[name] = content
      return True
    else:
      return False

TemplateProvider = Templates()

def get_diagnostics_colour(scope, item, val, number_only=False):
  grade_1_colour = OV.GetParam('gui.skin.diagnostics.colour_grade1').hexadecimal
  grade_2_colour = OV.GetParam('gui.skin.diagnostics.colour_grade2').hexadecimal
  grade_3_colour = OV.GetParam('gui.skin.diagnostics.colour_grade3').hexadecimal
  grade_4_colour = OV.GetParam('gui.skin.diagnostics.colour_grade4').hexadecimal

  try:
    val = float(val)
    if "shift" in item:
      if val < 0:
        val = -val
  except:
    val = 0

  mindfac = 1
  # if item == 'MinD':
    #mindfac = float(olx.xf.exptl.Radiation())/0.71

  op = OV.get_diag('%s.%s.op' % (scope, item))
  if op == "between":
    soll = OV.get_diag('%s.%s.soll' % (scope, item))
  for i in range(4):
    i += 1
    if op == "greater":
      if val >= OV.get_diag('%s.%s.grade%s' % (scope, item, i)) * mindfac:
        break
    elif op == 'smaller':
      if val <= OV.get_diag('%s.%s.grade%s' % (scope, item, i)) * mindfac:
        break
    elif op == 'between':
      if val - (OV.get_diag('%s.%s.grade%s' % (scope, item, i))) * mindfac <= soll <= val + (OV.get_diag('%s.%s.grade%s' % (scope, item, i))) * mindfac:
        break

  if number_only:
    return i

  if i == 1:
    retVal = grade_1_colour
  elif i == 2:
    retVal = grade_2_colour
  elif i == 3:
    retVal = grade_3_colour
  elif i == 4:
    retVal = grade_4_colour

  return retVal

def get_battery_image(colour, colourize=True):
  from PIL import Image, ImageDraw
  from ImageTools import IT as IT
  name = "battery_%s.png" % colour
  if OlexVFS.exists(name):
    return name
  d_col = {'green': gui_green,
           'yellow': gui_yellow,
           'orange': gui_orange,
           'red': gui_red}
  max_dots = 4
  d_dots = {'green': 4,
            'yellow': 3,
            'orange': 2,
            'red': 1}
  n_dots = d_dots[colour]

  src_battery = os.path.join(OV.BaseDir(), "etc", "gui", "images", "src", "battery_rgb.png")

  IM_battery = Image.open(src_battery).convert('RGBA')

  # only the shape is taken from the source, a dark case with a white inside:
  # the inside shows the panel, the case has the colour of the theme's icons
  from PIL import ImageChops
  from gui.theme import flaticons
  bg = Image.new('RGBA', IM_battery.size, OV.GetParam('gui.html.table_bg_colour').rgb)
  case = IM_battery.convert('L').point(lambda v: min(255, int((255 - v) * 255 / (255 - 89))))
  ink = flaticons.resolved_colours(OV.GuiParams())['ink'][0]
  im = bg.copy()
  im.paste(Image.new('RGBA', bg.size, ink),
           mask=ImageChops.multiply(case, IM_battery.getchannel('A')))

  draw = ImageDraw.Draw(im)
  width, height = bg.size

  col = d_col[colour].rgb
  top_gap = int(height * 0.11)
  bot_gap = int(height * 0.04)
  gaps = int(height * 0.06)

  avail_height = height - top_gap - bot_gap - gaps * (max_dots + 1)
  boxHeight = int(avail_height / max_dots)
  boxWidth = int(width * 0.6)
  for dot in range(n_dots):
    i = max_dots - dot
    top = height - bot_gap - (boxHeight + gaps) * (dot + 1)
    left = int((width - boxWidth) / 2)
    box = (left, top, boxWidth + left, boxHeight + top)
    draw.rectangle(box, fill=col)
  # gui.battery_width (grows with the GUI scale, gui/theme/scale.py); the
  # source is drawn a little squat, hence 20/18
  new_width = max(8, int(OV.GetParam('gui.battery_width', 18) or 18))
  new_height = int(im.size[1] / im.size[0] * new_width * 20 / 18)
  IM = im.resize((new_width, new_height), Image.LANCZOS)
  OlexVFS.save_image_to_olex(IM, name, 0)
  return name

def get_data_number():
  try:
    import olex_core
    hkl_stats = olex_core.GetHklStat()
    data = OV.GetParam('snum.refinement.data', None)
    if not data:
      data = hkl_stats.get('DataCount', None)
    if not data:
      try:
        data = int(olx.Cif('_reflns_number_gt'))
      except:
        return data
    if OV.GetParam('user.diagnostics.refinement.dpr.halve_for_non_centro'):
      if not olex_core.SGInfo()['Centrosymmetric']:
        data = int(data / 2)
    return data
  except Exception as err:
    print("An error occured: %s" % err)

def get_Z_prime_from_fraction(string):
  val = string
  if "/" in val:
    _ = val.split("/")
    val = int(_[0]) / int(_[1])
  olx.xf.au.SetZprime(val)

olex.registerFunction(get_Z_prime_from_fraction, False, "gui")

def get_parameter_number():
  var_v = OV.GetVar(olx.var_name_param_N, "")
  if var_v:
    return int(var_v)

  parameters = OV.GetParam('snum.refinement.parameters', None)
  if not parameters:
    try:
      parameters = int(olx.Cif('_refine_ls_number_parameters'))
    except:
      pass
  return parameters

def GetNParams():
  if OV.GetParam('snum.refinement.program') != "olex2.refine":
    return
  from refinement import FullMatrixRefine
  fmr = FullMatrixRefine()
  is_dyn = OV.GetHeaderParam("ED.refinement.method", "Kinematic") != "Kinematic"
  rpm = fmr.run(reparametrisation_only=True, ed_refinement=is_dyn)
  if rpm is None:
    retVal = 0
  try:
    retVal = rpm.jacobian_transpose_matching_grad_fc().n_rows
  except:
    retVal = 0

  OV.SetVar(olx.var_name_param_N, retVal)

  if OV.IsControl("NParameters"):
    OV.SetControlLabel("NParameters", retVal, check=False)
    OV.SetControlFG("NParameters", gui_red, check=False)

OV.registerFunction(GetNParams)

def GetDPRInfo():
  hklsrc = OV.HKLSrc()
  retVal = ""
  data = get_data_number()
  parameters = get_parameter_number()
  dpr = None
  if data and parameters:
    dpr = data / parameters
  else:
    dpr = data
    parameters = 0
  if dpr:
    if dpr > OV.GetParam('user.diagnostics.refinement.dpr.show_if_lower_than', 8):
      return gui.tools.TemplateProvider.get_template('no_battery_gui', force=debug)
    if dpr in cache:
      return cache[dpr]

  else:
    return

  dpr_col_number = gui.tools.get_diagnostics_colour('refinement', 'dpr', dpr, number_only=True)
  text_output = ["Data/Parameter ratio is very good",
                 "Data/Parameter ratio is adequate",
                 "Data/Parameter ratio is low",
                 "Data/Parameter ratio is VERY LOW"]
  colour_txt = ["green",
                "yellow",
                "orange",
                "red"]

  idx = 4 - dpr_col_number
  colour = colour_txt[idx]
  img_name = "battery_%s.png" % colour
  if not OlexVFS.exists(img_name):
    try:
      img_name = get_battery_image(colour)
    except:
      img_name = os.path.join(OV.BaseDir(), "etc", "gui", "images", "src", "battery_%s.png" % colour)

  if dpr <= 10:
    disp_dpr = "%.2f" % dpr
  else:
    disp_dpr = "%.1f" % dpr
  font_size = max(OV.GetVar('HtmlGuiFontSize') + OV.GetParam('gui.battery_font_adjust', 1), 1)
  d = {
    'dpr': disp_dpr,
    'img_name': img_name,
    'hint': text_output[idx],
    'label': f"{data}/{parameters}",
    'data': f"{data}",
    'parameters': f"{parameters}",
    'font_size': f"{font_size}"
  }

  t = gui.tools.TemplateProvider.get_template('battery_gui', force=debug) % d

  retVal = t
  cache[dpr] = t
  return retVal

OV.registerFunction(GetDPRInfo)

def _get_R_values():
  R1 = 'n/a'
  wR2 = 'n/a'

  if olx.IsFileType('cif') == "true":
    R1 = olx.Cif('_refine_ls_R_factor_gt')
    wR2 = olx.Cif('_refine_ls_wR_factor_ref')

  else:
    R1 = OV.GetParam('snum.refinement.last_R1')
    wR2 = OV.GetParam('snum.refinement.last_wR2')
    if not R1 or R1 == 'n/a' or not wR2 or wR2 == 'n/a':
      R1 = olex.f('Ins(R1)')
      wR2 = olex.f('Ins(wR2)')
    if not R1 or R1 == 'n/a' or not wR2 or wR2 == 'n/a':
      import History
      try:
        _ = History.tree.active_node
      except:
        return R1, wR2
      if _ is not None:
        if _.R1:
          R1 = _.R1
        if _.wR2:
          wR2 = _.wR2
      else:
        try:
          look = olex.f('IsVar(snum_refinement_last_R1)')
          if look == "true":
            R1 = olex.f('GetVar(snum_refinement_last_R1)')
          else:
            if olx.IsFileType('cif') == "true":
              R1 = olx.Cif('_refine_ls_R_factor_gt')
            else:
              R1 = olex.f('Lst(R1)')
        except:
          return R1, wR2
  return R1, wR2

def has_digit(s):
  return any(char.isdigit() for char in s)

def parse_atominfo(atominfo):
  atom = atominfo.split(":")[0].strip()
  if not has_digit(atom):
    import random
    atom += str(random.randint(100, 999))
  rs = atominfo.split(":")[1].split("(")[0].strip()
  try:
    sort = int(re.split('(\d+)', atom)[1])
  except ValueError:
    sort = atom
  return sort, atom, rs

def format_chiral_atoms(chiral_list):
  if not chiral_list:
    return "", ""
  if len(chiral_list) == 1:
    return chiral_list[0], chiral_list[0]
  elif len(chiral_list) == 2:
    listing = " and ".join(chiral_list)
  else:
    listing = ", ".join(chiral_list[:-1]) + " and " + chiral_list[-1]
  description = "The chiral atoms in this structure are: %s" % ", ".join(chiral_list)
  return description, listing

_rsa_cache = {'key': None, 'text': None}

def _rsa_model_key():
  """What the CIP descriptors depend on: cell, atom names and positions
  (rounded to 0.01 in fractions, so refinement noise does not count; an
  inversion, a new or renamed atom does)"""
  key = [olx.xf.au.GetCell()]
  for i in range(int(olx.xf.au.GetAtomCount())):
    crd = tuple(round(float(v), 2) for v in olx.xf.au.GetAtomCrd(i).split(','))
    key.append((olx.xf.au.GetAtomName(i), crd))
  return tuple(key)

def rsa_listing():
  """The core's rsa() text, computed again only when the model changed.
  rsa() is slow on big structures and prints its warnings ('RSA algorithms
  do not agree ...') on every call; panels ask for it on each redraw (ED
  chirality button: three times), so a refinement scan filled the console."""
  try:
    key = _rsa_model_key()
  except Exception as err:
    print("rsa: cannot read the model (%s), not cached" % err)
    return olex.f("rsa()")
  if key != _rsa_cache['key']:
    _rsa_cache['text'] = olex.f("rsa()")
    _rsa_cache['key'] = key
  return _rsa_cache['text']

def get_chiral_atom_info(return_what=""):
  l = []
  d = {}
  cmd = "RSA"

  try:
    atominfos = rsa_listing().split('\n')
    if not atominfos:
      t = "There are no chiral atoms in this structure"
      d.update({
        "chiral_atoms": t,
        "chiral_atoms_listing": "",
        "additional_chiral.txt": "",
        "additional_chiral": ""
      })
      OV.SetVar('chiral_first_atom', "")
      return ""

    for atominfo in atominfos:
      if ":" not in atominfo:
        continue
      sort, atom, rs = parse_atominfo(atominfo)
      l.append((sort, "%s(%s)" % (atom, rs)))
      d.setdefault("chiral_atoms", {})[atom] = rs

    l.sort()
    chiral_atoms_list = [cont for _, cont in l]
    description, listing = format_chiral_atoms(chiral_atoms_list)

    d.update({
      "chiral_atoms": description,
      "chiral_atoms_listing": listing,
      "chiral_first_atom": chiral_atoms_list[0] if chiral_atoms_list else ""
    })

    OV.SetVar('chiral_first_atom', d['chiral_first_atom'])

  except Exception as err:
    d["chiral_atoms"] = "There is a problem with finding the chiral atoms"
    print("An error occurred: %s" % err)

  return d.get(return_what, d)

OV.registerFunction(get_chiral_atom_info)

def GetRInfo(txt="", d_format='html'):
  if not OV.HasGUI():
    return
  R1, wR2 = _get_R_values()
  if R1 == cache.get('R1', None) and wR2 == cache.get('wR2', None) and 'GetRInfo' in cache:
    if d_format == 'html':
      return cache.get('GetRInfo', 'XXX')
  return FormatRInfo(R1, wR2, d_format)

OV.registerFunction(GetRInfo)

def FormatRInfo(R1, wR2, d_format):
  cache['R1'] = R1
  cache['wR2'] = wR2
  font_size_R1 = olx.GetVar('HtmlFontSizeExtraLarge')
  font_size_wR2 = olx.GetVar('HtmlFontSizeMedium')
  if 'html' in d_format:
    try:
      if R1 == "n/a":
        col_R1 = gui.tools.get_diagnostics_colour('refinement', 'R1', 100)
      else:
        R1 = float(R1)
        col_R1 = gui.tools.get_diagnostics_colour('refinement', 'R1', R1)
        R1 = "%.2f" % (R1 * 100)
      if wR2 == "n/a":
        col_wR2 = gui.tools.get_diagnostics_colour('refinement', 'wR2', 100)
      else:
        wR2 = float(wR2)
        col_wR2 = gui.tools.get_diagnostics_colour('refinement', 'wR2', wR2)
        wR2 = "%.2f" % (wR2 * 100)

      d = {
        'R1': R1,
        'wR2': wR2,
        'font_size_R1': font_size_R1,
        'font_size_wR2': font_size_wR2,
        'font_size_label': str(int(font_size_wR2) - 1),
        'font_colour_R1': col_R1,
        'font_colour_wR2': col_wR2,
        'grey': gui_grey
      }

      if 'report' in d_format:
        t = gett('R_factor_display_report') % d
      else:
        t = gett('R_factor_display') % d
    except:
      disp = R1
      t = "ERROR!"
      if not R1:
        disp = "ERROR!"
      if R1 == "Solution":
        disp = R1
      d = {'font_size': font_size_wR2, 'colour': gui_grey, 'disp': disp} 
      t =  gett('R_factor_display_no_R') % d
    finally:
      return t

  elif d_format == 'float':
    try:
      t = float(R1)
    except:
      t = 0
    finally:
      retVal = t
  cache['GetRInfo'] = retVal
  return retVal

def launchWithoutConsole(command, args):
  """Launches 'command' windowless and waits until finished"""
  startupinfo = subprocess.STARTUPINFO()
  startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
  return subprocess.Popen([command] + args, startupinfo=startupinfo).wait()

def resize_pdf(f_in, setting='printer'):
  if ".pdf" in f_in:
    small_file = f_in.split(".")[0] + "_small" + f_in.split(".")[1]
    big_file = f_in
  else:
    small_file = f_in + "_small.pdf"
    big_file = f_in + ".pdf"

  options = "-sDEVICE=pdfwrite -dCompatibilityLevel=1.4 -dPDFSETTINGS=/%s -dNOPAUSE -dQUIET -dBATCH -sOutputFile=%s %s" % (setting, small_file, big_file)
  cmd = r'"C:\Program Files\gs\gs9.06\bin\gswin64" ' + options
  os.system(cmd)

OV.registerFunction(resize_pdf, False, 'gui.tools')

gett = TemplateProvider.get_template

def make_input_html_tool(scope, tool):
  fn = "%s_%s_tool.htm" % (scope, tool)
  if OlexVFS.exists(fn) and not debug:
    return fn
  name = "%s_%s" % (scope.upper(), tool.upper())
  d = {'scope': scope,
       'tool': tool,
       'image': tool,
       'name': name,
       'onclick': "", }
  OlexVFS.write_to_olex(fn, gett('input_html_tool') % d)
  return fn

OV.registerFunction(make_input_html_tool, False, 'gui.tools')

def scrub(cmd):
  log = gui.tools.LogListen()
  olex.m(cmd)
  return log.endListen()

from .GetMaskInfo import get_mask_info

global twinlawsfromhklsrc
twinlawsfromhklsrc = {}

def get_twin_law_from_hklf5():
  try:
    global twinlawsfromhklsrc
    src = OV.HKLSrc()
    if src not in twinlawsfromhklsrc:
      cmd = "HKLF5 -e '%s'" % src
      res = scrub(cmd)
      if "HKLF5 file is expected" in " ".join(res):
        htm = "This is not an HKLF5 format hkl file."
      elif "negative batch numbers" in " ".join(res):
        htm = "This is not an HKLF5 format hkl file (no negative batch numbers)."
      elif len(res) < 9:  # HKLF5 says nothing about an ordinary hkl file
        htm = "This is not an HKLF5 format hkl file."
      else:
        htm = "<b>Batch %s </b>: " % res[2][-1]
        htm += " | ".join([res[4], res[6], res[8]])

      twinlawsfromhklsrc.setdefault(src, htm)
    return twinlawsfromhklsrc[src]
  except:
    return "ERR: Please check 'tools.get_twin_law_from_hklf5'"

OV.registerFunction(get_twin_law_from_hklf5, False, 'tools')

def hklf_5_to_4(filename):
  '''
  Creates a hklf4 file corresponding to the first component of the structure

  This function will only retrieve component 1.

  Need to seperate double-lines based on basf which is harder - making seperate function (Laura Midgely)
  '''

  hklf4name = "%s_hklf4.hkl" % filename
  hklf4 = open(hklf4name, "w")
  # put in a thing to note 'you seem to have positive numbers which correlate to things not in the first component - maybe try with basfs'.
  base_file = open("%s.hkl" % filename, "r")
  for line in base_file:
    line = line.rstrip()
    right = line[-2:]
    if (right == " 1" or right == "-1"):
      hklf4.write(line[:-2] + "\n")
  base_file.close()
  hklf4.close()
  print("done. HKLF4 base file at %s" % hklf4name)
  return

OV.registerFunction(hklf_5_to_4, False, 'tools')

def record_commands():
  res = scrub()

def show_nsff():
  retVal = False
  if OV.have_nsff():
    retVal = True
  return retVal

OV.registerFunction(show_nsff, False, 'tools')

def get_custom_scripts_combo(phil_scope):
  global custom_scripts_d
  if not custom_scripts_d:
    get_custom_scripts()

  _ = "%s.classes.filter" % phil_scope
  filter_s = OV.GetParam(_.lower(), None)

  control = phil_scope + "_SCRIPTS"

  if OV.IsControl(control):
    filter_s = OV.GetControlValue(control + "_FILTER")
  scopes = []
  t_l = []
  for script in custom_scripts_d:
    scope = custom_scripts_d[script].get('scope')
    if scope not in scopes:
      scopes.append(scope)
    if filter_s != 'ALL':
      if not scope == filter_s:
        continue
    t_l.append(script)

  s_l = ";".join(scopes)

  t_l.sort()
  return ";".join(t_l)

OV.registerFunction(get_custom_scripts_combo, False, 'gui.tools')

def get_custom_scripts(file_name, globule, scope):
  global custom_scripts_d
  import gui
  dev_mode = OV.GetParam("olex2.dev_mode", False)
  gui_t = "<b>%s</b>: Please select a script from the above choices." % scope
  OV.write_to_olex("%s_SCRIPT_GUI.htm" % scope, gui_t)

  with open(file_name, 'r') as rFile:
    _ = rFile.readlines()
  for line in _:
    line = line.rstrip()
    if line:
      if line.startswith("s:"):
        script = line[2:]
        script_s = scope + ":" + line[2:]
        if "<-" in script:
          script = script.split("<-")[1]
        try:
          if '.' in script:
            toks = script.split('.')
            script_src = globule[toks[0]]
            script_obj = getattr(script_src, toks[1])
          else:
            script_obj = globule[script]
          custom_scripts_d.setdefault(script, {})
          custom_scripts_d[script].setdefault('obj', script_obj)
        except:
          print("Could not obtain script object %s for %s" % (script, script_s))
          if debug:
            sys.stderr.formatExceptionInfo()
          continue
        try:
          custom_scripts_d[script].setdefault('docstring', script_obj.__doc__)
        except:
          print("Could not evaluate script docstring for %s" % script)
        custom_scripts_d[script].setdefault('display', script_s)
        custom_scripts_d[script].setdefault('scope', scope)
        try:
          gui_t = gui.tools.TemplateProvider.get_template(script + "_gui", template_file=file_name, force=dev_mode)
          custom_scripts_d[script].setdefault('gui', gui_t)
          custom_scripts_d[script]['gui'] = gui_t
        except:
          print("Could not create gui for script %s" % script)

def set_custom_gui(f, scope):
  global custom_scripts_d
  f in custom_scripts_d
  try:
    doc = custom_scripts_d[f].get('docstring')
    gui_t = custom_scripts_d[f].get('gui')
    if "has not been found" in gui_t:
      gui_t = "<b>%s</b>: %s" % (scope, doc)
    OV.write_to_olex("%s_SCRIPT_GUI.htm" % scope, gui_t)
    OV.SetVar("active_custom_function_%s" % scope, f)
  except:
    _ = "--> %s is missing" % f

  #OV.SetControlValue("INFO_DOCSTRING_%s" %scope, _)
OV.registerFunction(set_custom_gui, False, 'gui.tools')

def run_custom_script(*args):
  global custom_scripts_d
  script = args[0]
  # This doesn't work unless these scripts are standalone (as they used to be) so now calling with spy.
  # if script in custom_scripts_d:
    # custom_scripts_d[script]['obj']()
  olex.m("spy.%s()" % script)

OV.registerFunction(run_custom_script, False, 'gui.tools')

def find_movie_folder_b(directory, directory_l):
  directory = os.sep.join(directory_l[:-3] + ["*.vzs"])
  g = glob.glob(directory)
  i = 1
  while not g:
    directory = os.sep.join(directory_l[:-(3 - i)] + ["*.vzs"])
    g = glob.glob(directory)
    i += 1
    if i > 3:
      return None

  zip_file = g[0]
  import zipfile
  l = []
  try:
    with zipfile.ZipFile(zip_file, "r") as z:
      for filename in z.namelist():
        if filename and ".jpg" in filename:
          l.append(r'%s/%s' % (g[0], filename))
    return l
  except:
    return None

def find_movie_folder_r(directory, directory_l):
  i = 1
  while not os.path.exists(directory + os.sep + "movie"):
    directory = os.sep.join(directory_l[:-(i)])
    i += 1
    if i == 5:
      return None
  directory = directory + os.sep + "movie"
  if OV.FileName() not in directory:
    print("Crystal images found, but structure name is not in path!")
  return gui.report.sort_images_with_integer_names(OV.ListFiles(os.path.join(directory, "*.jpg")))

def find_movie_folder(directory=None, directory_l=None):
  if not directory:
    directory = OV.FilePath()
  if not directory_l:
    directory_l = os.path.normpath(OV.FileFull()).split(os.path.sep)
  if not directory or not directory_l:
    return None, None
  cif_od = olx.file.ChangeExt(OV.HKLSrc(), "cif_od")
  l = None
  if os.path.exists(cif_od):
    l = find_movie_folder_r(directory=directory, directory_l=directory_l)
  else:
    l = find_movie_folder_b(directory=directory, directory_l=directory_l)
  if not l:
    OV.SetParam("snum.metacif.list_crystal_images_files", [])
    return None, None
  OV.SetParam("snum.metacif.list_crystal_images_files", l)
  OV.SetParam('snum.report.crystal_image', l[0])
  return l[0], l

OV.registerFunction(find_movie_folder, False, 'gui.tools')

def load_res_from_cif():
  reapfile = "%s%s" % (olx.xf.DataName(olx.xf.CurrentData()), ".res")
  if not os.path.exists(reapfile):
    olex.m("export")
    olex.m("spy.gui.cif.after_export()")
  olex.m("reap %s" % reapfile)

OV.registerFunction(load_res_from_cif, False, 'gui.tools')

def _is_etc_styles(path):
  """True for the shipped styles folder (any Olex2 installation), whatever the
  separators or a trailing slash: 'basedir()/etc/styles/' arrives with '/'."""
  norm = os.path.normcase(os.path.normpath(str(path)))
  return norm.endswith(os.path.normcase(os.path.join("etc", "styles")))


def _copy_missing_files(src, dst):
  """Copy the files of src that dst lacks; never overwrite one the user changed."""
  os.makedirs(dst, exist_ok=True)
  for fn in os.listdir(src):
    s, d = os.path.join(src, fn), os.path.join(dst, fn)
    if os.path.isfile(s) and not os.path.exists(d):
      shutil.copyfile(s, d)


def set_style_and_scene(style=None, scene=None, src_dir=None):
  ETC_STYLES = os.path.join("etc", "styles")
  etc_dir = os.path.join(OV.BaseDir(), ETC_STYLES)

  # --- resolve source directory ---
  # The shipped folder cannot be written to (Program Files), so styles are
  # used from DataDir/styles, which gets whatever shipped file it lacks.
  if not src_dir or _is_etc_styles(src_dir):
    src_dir = OV.GetParam('user.def_style_scene_src_dir') or etc_dir
    if _is_etc_styles(src_dir):
      src_dir = os.path.join(OV.DataDir(), 'styles')
      try:
        _copy_missing_files(etc_dir, src_dir)
      except OSError as err:
        print("Could not copy the shipped styles to %s: %s" % (src_dir, err))

  os.makedirs(src_dir, exist_ok=True)

  # --- resolve defaults ---
  style = style or OV.GetParam('user.def_style')
  scene = scene or OV.GetParam('user.def_scene')

  # --- persist parameters ---
  OV.SetParam('user.def_style', style)
  OV.SetParam('user.def_scene', scene)
  OV.SetParam('user.def_style_scene_src_dir', src_dir)

  olex.m('grad false')

  # --- paths ---
  style_p = os.path.join(src_dir, f"{style}.glds")
  scene_p = os.path.join(src_dir, f"{scene}.glsp")

  # --- ensure files exist, then load ---
  for path, kind in ((style_p, 'style'), (scene_p, 'scene')):
    if not os.path.exists(path):
      shipped = os.path.join(etc_dir, os.path.basename(path))
      if not os.path.exists(shipped):
        print("No %s file %s" % (kind, path))
        continue
      shutil.copyfile(shipped, path)
    olex.m(f'load {kind} "{path}"')


OV.registerFunction(set_style_and_scene, False, 'gui.tools')

def load_periodic_table():
  olex.m('Freeze True')
  olx.Atreap(os.path.join(OV.DataDir(), 'samples', 'Periodic Table', 'Periodic Table.cif'))
  olex.m("mask bonds 0")
  olex.m("rota 2 180")
  olex.m("rota 3 90")
  olex.m("legend false")
  olex.m('Freeze False')

OV.registerFunction(load_periodic_table, False, 'gui.tools')

def load_matplotlib():
  try:
    import matplotlib.pyplot as plt
    return plt
  except ModuleNotFoundError:
    selection = olx.Alert("matplotlib not found",
                          """Error: No working matplotlib installation found!.
Do you want to install this now?""", "YN", False)
    if selection == 'Y':
      if sys.platform[:3] == 'win':
        from olexex import GetHttpFile
        #import zipfile
        from zipfile import ZipFile
        import platform
        architecture = platform.architecture()[0]
        arch = '32'
        if not architecture:
          pass
        elif architecture == '64bit':
          arch = '64'
        pv = sys.version_info
        py_version = "%s%s" %(pv.major, pv.minor)
        fn = "site-packages-%sx%s.zip" %(py_version, arch)
        fn = GetHttpFile("http://www2.olex2.org/olex2-distro/",
                         fn,
                         os.path.join(OV.DataDir(), "tmp"))
        if not fn:
          raise Exception("matplotlib is required by this functionality!")
        with ZipFile(fn) as zip:
          zip.extractall(path=OV.DataDir())
        os.remove(fn)
      else:
        olex.m("pip matplotlib==3.5.1")
      # clear cache to discover the new module
      import importlib
      importlib.invalidate_caches()
      import matplotlib.pyplot as plt
      return plt
    else:
      return None
  else:
    print("Failed to initialise matplotlib: %s" % str(err))
    return None

def plot_xy_xy(xy=[], filename='test.png', title="", marker_size='5', graphing="matplotlib"):

  xs = np.array(xy[0][:])
  y_l = []
  for i in range(len(xy) - 1):
    y_l.append(np.array(xy[i + 1][:]))

  if graphing == 'matplotlib':

    #import matplotlib.pyplot as plt
    import numpy as np
    plt = load_matplotlib()
    plt.style.use('seaborn-whitegrid')
    if not plt:
      return

    # Create some mock data
    t = np.arange(0.01, 10.0, 0.01)
    t = xs
    data1 = y_l[0]
    data2 = y_l[1]
    data3 = y_l[2]
    data4 = y_l[3]

    fig, ax1 = plt.subplots()
    fig, ax2 = plt.subplots()

    color = 'tab:red'
    ax1.set_xlabel('N Beams')
    ax1.set_ylabel('thickness', color=color)
    ax1.plot(t, data1, 'x', color=color)
    ax1.tick_params(axis='y', labelcolor=color)

    color = 'tab:red'
    ax2.set_xlabel('N Beams')
    ax2.set_ylabel('thickness', color=color)
    ax2.plot(t, data2, 'o', color=color)
    ax2.tick_params(axis='y', labelcolor=color)

    ax3 = ax1.twinx()  # instantiate a second axes that shares the same x-axis
    ax4 = ax1.twinx()  # instantiate a second axes that shares the same x-axis

    color = 'tab:blue'
    ax3.set_ylabel('R_1', color=color)  # we already handled the x-label with ax1
    ax3.plot(t, data3, 'x', color=color)
    ax3.tick_params(axis='y', labelcolor=color)

    ax4.set_ylabel('R_1', color=color)  # we already handled the x-label with ax1
    ax4.plot(t, data4, 'o', color=color)
    ax4.tick_params(axis='y', labelcolor=color)

    fig.tight_layout()  # otherwise the right y-label is slightly clipped

    p = os.path.join(OV.FilePath(), filename)
    plt.savefig(p, bbox_inches='tight', pad_inches=0.3)
    olx.Shell(p)

def plot_xy(xs,
            ys,
            labels=None,
            filename='test.png',
            title="",
            graphing="matplotlib",
            colours=None,
            ax2_colours=None,
            x_type='float',
            y_type='float',
            ax2_y_type='float',
            max_major_ticks=6,
            use_dual=[],
            dual_stacked=False,
            dual_style='bar',
            terms=None,
            use_highlight=[],
            lim_x=False,
            marker=None,
            ax2_marker=None,
            markersize=None,
            ax2_markersize=None,
            linestyle=None,
            ax2_linestyle=None,
            ylabel="",
            ax2_ylabel="",
            ):

  if not colours:
    colours = get_N_HexCol(len(ys))
  if not ax2_colours:
    ax2_colours = get_N_HexCol(len(ys))

  if not labels:
    labels = [{'x-label': "",
              'y-label': "",
               "series": ["", ""]},
              {'x-label': "",
              'y-label': "",
               "series": ["", ""]},
              ]

  import numpy as np

  if x_type == 'float':
    xs = np.array([float(x) for x in xs])
  elif x_type == 'list':
    xs = np.array(xs, dtype=float)
  elif x_type == 'strings':
    xs = np.array(xs, dtype=str)
  elif x_type == 'int':
    xs = np.array(xs, dtype=int)
  else:
    xs = np.array(xs, dtype=int)
    xs = np.around(xs, 8)

  if graphing == 'matplotlib':
    plt_params = OV.GetParam('user.graphs.matplotlib')
    plt = load_matplotlib()
    from matplotlib.dates import YearLocator, DateFormatter
    from matplotlib.ticker import MaxNLocator
    import matplotlib.ticker as ticker
    if not plt:
      return
    plt.style.use(plt_params.style)
    plt.grid(plt_params.grid)
    colour = 'grey'
    ax_colour = plt_params.ax_colour

    if not marker:
      marker = plt_params.ax1.marker
    if not ax2_marker:
      ax2_marker = plt_params.ax2.marker

    if not markersize:
      markersize = plt_params.ax1.marker_size
    if not ax2_markersize:
      ax2_markersize = plt_params.ax2.marker_size

    if not linestyle:
      linestyle = plt_params.ax1.linestyle
    if not ax2_linestyle:
      ax2_linestyle = plt_params.ax2.linestyle

    plt_size = (plt_params.fig_width, plt_params.fig_height)
    if use_dual and not dual_stacked:
      fig, ax1 = plt.subplots(sharex=True, figsize=plt_size)  #plots them on top of each other.

    elif use_dual and dual_stacked:
      fig, (ax2, ax1) = plt.subplots(2, 1, sharex=True, figsize=plt_size, gridspec_kw={'height_ratios': [1, plt_params.subplot_ratio]})  #plots them on top of each other.
    else:
      fig, ax1 = plt.subplots(figsize=plt_size)

    i = 0
    for y in ys:
      if not use_dual or i not in use_dual:
        if plt_params.ax1.colour == "auto_scale":
          colour = colours[i]
        if i in use_highlight:
          colour = plt_params.highlight_colour
        else:
          colour = "#ababab"
        label = "n"
        if len(xs) == 1:
          xses = xs[0]
        #if type(xs) == 'list' and len(xs) == 1:
          #xses = xs[0]
        else:
          xses = xs[i]
        ax1.plot(xses,
                 y,
                 marker=marker,
                 color=colour,
                 markersize=markersize,
                 linewidth=plt_params.ax1.line_width,
                 label=label,
                 linestyle=linestyle,
                 markerfacecolor=plt_params.ax1.marker_face_colour,
                 markeredgecolor=colour,
                 markeredgewidth=plt_params.ax1.marker_edge_width,
                 )
        if plt_params.ax1.style == 'bar':
          ax1.bar(xs, ys, colour)
          plt.xlim(-0.5, len(xs) - .5)
        ax1.tick_params(axis='y', labelcolor=ax_colour)
        ax1.set_xlabel(label, fontweight='bold')
        ax1.set_ylabel(ylabel, fontweight='bold')
        ax1.xaxis.set_major_locator(MaxNLocator(max_major_ticks))
        ax1.yaxis.set_major_formatter(ticker.FormatStrFormatter('%.1f'))
        ax1.grid(plt_params.grid)
      elif i in use_dual:
        if not dual_stacked:
          ax2 = ax1.twinx()
        if plt_params.ax2.colour == "auto_scale":
          ax2_colour = ax2_colours[i]
        if use_highlight and i in use_highlight:
          colour = plt_params.highlight_colour

        label = "ax2"
        xses = xs
        if len(xs) != len(y):
          xses = xs[:len(y)][0]

        ax2.plot(xses,
                 y,
                 marker=ax2_marker,
                 color=ax2_colour,
                 markersize=ax2_markersize,
                 linewidth=1,
                 label=label,
                 linestyle=ax2_linestyle,
                 markerfacecolor='white',
                 markeredgecolor=colour,
                 markeredgewidth=plt_params.ax2.line_width,
                 )
        if plt_params.ax2.style == 'bar':
          ax2.bar(np.array(xs[0], dtype='str'), np.array(ys[0]), colour)
          plt.xlim(-0.5, len(xs) - .5)
        ax2.tick_params(axis='y', labelcolor=ax_colour)
        #ax2.yaxis.set_major_formatter(ticker.FormatStrFormatter('%.0f'))
        ax2.xaxis.set_major_formatter(ticker.ScalarFormatter(useMathText=True))
        ax2.xaxis.set_major_locator(MaxNLocator(max_major_ticks))
        ax2.grid(plt_params.grid)
        ax2.set_ylabel(ax2_ylabel, fontweight='bold')
      i += 1

    if use_dual:
      ax1.set_zorder(ax2.get_zorder() + 1)
      ax1.set_frame_on(True)
      ax2.set_frame_on(True)
    else:
      ax1.set_frame_on(True)

    #loc = "%s %s %s" %(plt_params.legend_in_out,  plt_params.legend_vertical, plt_params.legend_horizontal)
    #loc = loc.strip()
    #ax1.set_title(title, fontname=plt_params.font_name, loc="Left")

    i = 0

    if terms:
      for term in terms:
        term = term.strip("'")
        plt.text(0.02, 0.95 - i * 0.045, term, color=colours[i + 1], fontname="Consolas", fontsize=10, ha='left', transform=plt.gca().transAxes)
        i += 1

    #lines2, labels2 = ax1.get_legend_handles_labels()
    #if len(y_ll) > 1 and use_dual:
      #lines3, labels3 = ax2.get_legend_handles_labels()
      #ax1.legend(lines2 + lines3, labels2 + labels3, loc=loc, bbox_to_anchor=(1, 0.25))
    #else:
      #ax1.legend(lines2, labels2 , loc=loc, bbox_to_anchor=(1, 0.25))

    #plt.figure(figsize=(plt_params.fig_width, plt_params.fig_height))
    if dual_stacked:
      plt.suptitle(title, fontsize=12, fontname=plt_params.font_name)
    else:
      plt.title(title, fontsize=12, fontname=plt_params.font_name)
    if lim_x:
      plt.xlim(-1 * lim_x, lim_x)
    p = os.path.join(OV.FilePath(), filename)
    plt.savefig(p, bbox_inches='tight', pad_inches=0.3)
    #olx.Shell(p)
    plt.close()
    return p

  elif graphing == 'plotly':
    import plotly
    print(plotly.__version__)  # version >1.9.4 required
    from plotly.graph_objs import Scatter, Layout
    import plotly.graph_objs as go

    y_title = "Fred"

    data = []
    raw_1 = go.Scatter(
      x=xs,
      y=ys,
      mode='markers',
      marker=dict(size=4,
                  ),
      name='XS_YS'
    )
    data.append(raw_1)

    layout = go.Layout(
      # annotations=[annotation],
      title=title,
      titlefont=dict(
          family='Bahnschrift',
          size=28,
          color='#7f7f7f'
      ),
        xaxis=dict(
            title='Normalised Intensity',
            tickfont=dict(
                family='Bahnschrift',
                size=18,
                color='#7f7f7f'
            ),
            titlefont=dict(
                family='Bahnschrift',
                size=28,
                color='#7f7f7f'
            )
        ),
        yaxis=dict(
            title=y_title,
            tickfont=dict(
                family='Bahnschrift',
                size=18,
                color='#7f7f7f'
            ),
            titlefont=dict(
                family='Bahnschrift',
                size=28,
                color='#7f7f7f'
            )
        )
    )

    fig = go.Figure(data=data, layout=layout)
    p = plotly.offline.plot(fig, filename=filename + '.html')

def is_outlier(points, thresh=3.5):
  import numpy as np
  """
  Returns a boolean array with True if points are outliers and False
  otherwise.

  Parameters:
  -----------
      points : An numobservations by numdimensions array of observations
      thresh : The modified z-score to use as a threshold. Observations with
          a modified z-score (based on the median absolute deviation) greater
          than this value will be classified as outliers.

  Returns:
  --------
      mask : A numobservations-length boolean array.

  References:
  ----------
      Boris Iglewicz and David Hoaglin (1993), "Volume 16: How to Detect and
      Handle Outliers", The ASQC Basic References in Quality Control:
      Statistical Techniques, Edward F. Mykytka, Ph.D., Editor.
  """
  if len(points.shape) == 1:
    points = points[:, None]
  median = np.median(points, axis=0)
  diff = np.sum((points - median)**2, axis=-1)
  diff = np.sqrt(diff)
  med_abs_deviation = np.median(diff)

  modified_z_score = 0.6745 * diff / med_abs_deviation

  return modified_z_score > thresh

def _clean_scrub(scrub):
  t = " ".join(scrub).strip()
  while "  " in t:
    t = t.replace("  ", " ")
  return t

def get_polyhedra_tau():
  # A very basic implementation of the Geometry Index, currently only for 4-coordinate atoms. https://en.wikipedia.org/wiki/Geometry_index

  cmd = "sel"
  _ = gui.tools.scrub(cmd)[1:]
  t = _clean_scrub(_)
  if not t:
    print("Please select one central atom (usually a metal) or the bonds of interest")
    return
  if not " " in t:
    central_atom = t
    cmd = "sel bonds where '((xbond.a.selected==true) || (xbond.b.selected==true))'"
    olex.m(cmd)
    cmd = "sel bond atoms -u"
    olex.m(cmd)
    cmd = "sel"
    t = _clean_scrub(gui.tools.scrub(cmd)[1:])
  l = t.split()
  l = list(dict.fromkeys(l))
  if l[0] != central_atom:
    l.remove(central_atom)
    l.insert(0, central_atom)

  angles = []
  order = int(len(l) - 1)

  if order in (4, 5):
    ks = [(i, j) for i in range(1, order + 1) for j in range(i + 1, order + 1)]
  else:
    print("Sorry, only 4-coordinate or 5-coordinate Geometry indices are currently implemented")
    return

  for pair in ks:
    cmd = "sel -u"
    olex.m(cmd)
    for idx in pair:
      cmd = "sel  %s %s" % (l[0], l[idx])
      olex.m(cmd)
      cmd = "sel atom bonds"
    olex.m(cmd)
    cmd = "sel atoms -u"
    olex.m(cmd)
    cmd = "sel"
    _ = gui.tools.scrub(cmd)[1:]
    angle = float(_[3].split(":")[1])
    angles.append(angle)

  cmd = "sel -u"
  olex.m(cmd)

  angles.sort(reverse=True)
  for item in angles:
    print(item)

  if order == 4:
    tau = -0.00709 * float(angles[0]) - 0.00709 * float(angles[1]) + 2.55
    tau_prime = -0.00399 * float(angles[0]) - 0.01019 * float(angles[1]) + 2.55
    print(">>> tau = %.4f <<<" % tau)
    print("When tau4 is close to 0 the geometry is similar to square planar, while if tau4 is close to 1 then the geometry is similar to tetrahedral.")
    print(">>> tau' = %.4f <<<" % tau_prime)
    print("Extreme values of tau4 and tau4′ denote exactly the same geometries, however tau4′ is always less or equal to tau4 so the deviation from ideal tetrahedral geometry is more visible. If for tetrahedral complex the value of tau4′ parameter is low, then one should check if there are some additional interactions within coordination sphere.")
  elif order == 5:
    tau5 = -0.01667 * float(angles[0]) + 0.01667 * float(angles[1])
    print(">>> tau5 = %.4f <<<" % tau5)
    print("When tau5 is close to 0 the geometry is similar to square pyramidal, while if tau5 is close to 1 the geometry is similar to trigonal bipyramidal")
  print("Source: https://en.wikipedia.org/wiki/Geometry_index")

OV.registerFunction(get_polyhedra_tau, False, "tools")

def get_refinement_stats_value(which):
  try:
    stats = olx.xf.RefinementInfo()
    d1 = dict(x.split("=") for x in stats.split(";"))
    d2 = olex_core.GetHklStat()
    d = {**d1, **d2}
    return d.get(which, "n/a")
  except:
    return ("...")

OV.registerFunction(get_refinement_stats_value, False, "tools")

def label_rsa():
  import olx
  import olexex
  olex.m("rsa")
  args = []
  for a in olexex.OlexRefinementModel()._atoms:
    rsa = a.get('rsa', None)
    if rsa:
      args.append("%s=%s*%s" % (a['label'], a['label'], rsa))
  if OV.HasGUI() and args:
    olx.Label(*args, a=True)

OV.registerFunction(label_rsa, False, "tools")

def set_data_parameter_stats_display(target):
  parameters = get_refinement_stats('Parameters')
  #reflections_all = get_refinement_stats('Reflections_all')
  #data_count = get_refinement_stats('DataCount')
  OV.SetControlLabel(target, f"Parameters: {parameters}")

OV.registerFunction(set_data_parameter_stats_display, False, "tools")

def get_refinement_stats(which):
  try:
    stats = olx.xf.RefinementInfo()
    d1 = dict(x.split("=") for x in stats.split(";"))
    d2 = olex_core.GetHklStat()
    d = {**d1, **d2}
    return d.get(which, "n/a")
  except:
    return ("...")

def copy_directory(src, dst):
  try:
    shutil.copytree(src, dst)
    print(f"Directory copied from {src} to {dst}")
  except OSError as e:
    print(f"Error: {e}")

def get_N_HexCol(N=5, a=1, b=0.5, c=0.5):
  import colorsys
  HSV_tuples = [(x * a / N, b, c) for x in range(N)]
  hex_out = []
  for rgb in HSV_tuples:
    rgb = map(lambda x: int(x * 255), colorsys.hsv_to_rgb(*rgb))
    hex_out.append('#%02x%02x%02x' % tuple(rgb))
  return hex_out

def generate_color_palette(n):
  import colorsys
  """Generate a color palette with n colors distributed evenly around the color wheel."""
  hues = [i * (360 / n) for i in range(n)]  # Distribute hues evenly

  # Convert HSL colors to RGB colors
  colors = [colorsys.hsv_to_rgb(hue / 360, 1.0, 1.0) for hue in hues]

  return colors

def get_news_image_src():
  import olex_fs
  img_path = "news/news-1.5"
  disk_image = os.path.join(OV.BaseDir(), "etc", "news", "news-1.5.png")
  if olex_fs.Exists(img_path):
    # resize when the panel width or the downloaded image changed; the old 7-day check on
    # olex_fs.Timestamp always fired (22000+ days) and cost 0.26 s per UpdateHtml on a tablet
    key = (olx.html.ClientWidth('self'), os.path.getmtime(disk_image))
    if key != getattr(get_news_image_src, "key", None):
      import marshal, PIL, PilTools, ImageTools
      olx.SetVar('olex2.news_img_link_url', "www.olexsys.org")
      # the resized PNG depends only on these, so a start where none changed reuses the last
      # start's bytes (0.23 s on a Cortex-A53)
      if not IT.dpi_scale:
        IT.get_available_width() # what resize_image would do anyway
      name = 'news/news-%s' % OV.GetBaseTag()
      out = [name, PIL.__version__, key[0], repr(OV.GetParam('gui.htmlpanelwidth_margin_adjust')),
             repr(IT.dpi_scale), repr(ImageTools.dpi_scaling)]
      for f in (disk_image, PilTools.__file__, ImageTools.__file__, OlexVFS.__file__):
        st = os.stat(f)
        out.append('%s %d %d' % (f, st.st_mtime_ns, st.st_size))
      # a start sees two panel widths (layout, then final), so keep the last few
      cache = os.path.join(OV.DataDir(), 'gui_image_cache', 'news.bin')
      try:
        with open(cache, 'rb') as f:
          entries = [e for e in marshal.load(f) if isinstance(e, tuple) and len(e) == 2]
      except Exception:
        entries = []
      data = next((d for k, d in entries if k == out), None)
      if data is not None:
        OlexVFS.write_to_olex(name, data, 2)
      else:
        OlexVFS.write_to_olex(img_path + "_tmp", open(disk_image, 'br').read(), 2)
        PilTools.TI.resize_news_image(vfs=True)
        data = OlexVFS.read_from_olex(name)
        if data:
          try:
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            with open(cache + '.%d' % os.getpid(), 'wb') as f:
              marshal.dump([(out, bytes(data))] + list(entries[:3]), f)
            os.replace(cache + '.%d' % os.getpid(), cache)
          except OSError:
            pass
      get_news_image_src.key = key
    return img_path
  else:
    return disk_image

olex.registerFunction(get_news_image_src, False, "gui.tools")

def _blend(c1, c2, f):
  """#rrggbb between c1 (f=0) and c2 (f=1)."""
  a = [int(c1.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)]
  b = [int(c2.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)]
  return '#%02x%02x%02x' % tuple(int(round(x + (y - x) * f)) for x, y in zip(a, b))

def panel_is_dark():
  """True when the html panel (gui.html.bg_colour) is dark: a dark look."""
  v = OV.GetParam('gui.html.bg_colour')
  v = getattr(v, 'hexadecimal', v)
  if not (isinstance(v, str) and v.startswith('#') and len(v) == 7):
    return False
  r, g, b = (int(v[i:i + 2], 16) for i in (1, 3, 5))
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0 < 0.5

def graphs_use_theme():
  """Graphs (matplotlib and the Analysis ones) in the theme's colours: with
  user.graphs.use_theme_bg_colour on, and by themselves in a dark look unless
  user.graphs.dark_follows_theme is off."""
  if OV.GetParam('user.graphs.use_theme_bg_colour', False):
    return True
  return bool(OV.GetParam('user.graphs.dark_follows_theme', True)) and panel_is_dark()
olex.registerFunction(graphs_use_theme, False, "gui.tools")

def set_graphs_use_theme(state):
  """The 'Use theme colours' checkbox: on sets both switches, off clears both,
  so a dark look then gives Olex2's own white graphs as well."""
  on = str(state).lower() in ('true', '1', 'on')
  OV.SetParam('user.graphs.use_theme_bg_colour', on)
  OV.SetParam('user.graphs.dark_follows_theme', on)
olex.registerFunction(set_graphs_use_theme, False, "gui.tools")

def graph_theme_colours():
  """The theme's graph colours (gui.graph) for matplotlib graphs, or None
  when the graphs are not in the theme's colours (graphs_use_theme: Olex2's
  own white graphs, as the Analysis graphs do)."""
  if not graphs_use_theme():
    return None
  def colour(name, default):
    v = OV.GetParam('gui.graph.%s' % name)
    v = getattr(v, 'hexadecimal', v)
    return v if isinstance(v, str) and v.startswith('#') and len(v) == 7 else default
  bg = colour('graph_bg_colour', '#ffffff')
  label = colour('axislabel_colour', '#888888')
  return {'page': colour('page_colour', bg), 'bg': bg,
          'outline': colour('outline_colour', '#666666'), 'axislabel': label,
          'title': colour('title_colour', '#777777'), 'filename': colour('filename_colour', '#bbbbbb'),
          'grid': _blend(bg, label, 0.3)}

class PlotIt():
  def __init__(self):
    self.theme = None
    # size factor for text, lines and markers (plot_it: figure width / fig_width
    # times user.graphs.matplotlib.size_scale): a "gui" graph is drawn about
    # twice the panel width and shown shrunk to it
    self.s = 1.0
    self.plt_params = OV.GetParam('user.graphs.matplotlib')
    self.fontname_proc = self.plt_params.font_name
    if self.fontname_proc == "default":
      self.fontname_proc = None
    self.fontsizetitle_proc = self.plt_params.title_fontsize
    if self.fontsizetitle_proc == "default":
      self.fontsizetitle_proc = None

  def use_style(self):
    """The matplotlib style of user.graphs.matplotlib, the fonts, and, with
    user.graphs.use_theme_bg_colour on, the theme's graph colours (gui.graph)
    over it, so graphs sit on the panel in light and dark looks alike."""
    # from the defaults each time: the style sets only some keys, and the
    # scaling below must not pile up when get_ax calls this again
    self.plt.rcdefaults()
    self.plt.style.use(self.plt_params.style)
    rc = self.plt.rcParams
    s = self.s
    rc['xtick.labelsize'] = self.plt_params.tick_fontsize * s
    rc['ytick.labelsize'] = self.plt_params.tick_fontsize * s
    rc['axes.labelsize'] = self.plt_params.axis_fontsize * s
    rc['legend.fontsize'] = self.plt_params.axis_fontsize * s
    rc['font.family'] = [self.plt_params.font_name]
    # lines, frames and ticks of the style, to the size of the figure
    for key in ('lines.linewidth', 'lines.markersize', 'lines.markeredgewidth',
                'axes.linewidth', 'grid.linewidth', 'patch.linewidth',
                'xtick.major.size', 'xtick.major.width', 'xtick.minor.size', 'xtick.minor.width',
                'ytick.major.size', 'ytick.major.width', 'ytick.minor.size', 'ytick.minor.width',
                'xtick.major.pad', 'ytick.major.pad', 'axes.labelpad'):
      if key in rc:
        rc[key] = rc[key] * s
    self.theme = graph_theme_colours()
    if not self.theme:
      return
    t = self.theme
    rc.update({
      'figure.facecolor': t['page'], 'savefig.facecolor': t['page'],
      'axes.facecolor': t['bg'], 'axes.edgecolor': t['outline'],
      'axes.labelcolor': t['axislabel'], 'text.color': t['title'],
      'xtick.color': t['axislabel'], 'ytick.color': t['axislabel'],
      'grid.color': t['grid'],
      'legend.facecolor': t['bg'], 'legend.edgecolor': t['outline'],
    })
    if 'legend.labelcolor' in rc:  # matplotlib 3.5 on
      rc['legend.labelcolor'] = t['axislabel']

  def size(self, v, factor=1.0):
    """A marker size or line width of the parameters, to the figure's size
    (numbers only: 'default' and None stay as they are)."""
    try:
      return float(v) * self.s * factor
    except (TypeError, ValueError):
      return v

  def plot_it(self, dd):
    dpi = 100
    if OV.HasGUI():
      import olex_gui
      dpi = olex_gui.GetPPI()[0]

    try:
      self.plt = load_matplotlib()
    except Exception as err:
      print("PlotIt: matplotlib could not be loaded: %s" % err)
      return

    plt_size = dd.get("plt_size")
    if not plt_size:
      plt_size = (self.plt_params.fig_width, self.plt_params.fig_height)
    elif plt_size == "gui":
      w = OV.GetParam('gui.htmlpanelwidth') - OV.GetParam('gui.htmlpanelwidth_margin_adjust')
      plt_size = (2 * w / dpi, 2 * w / dpi)
    W, H = plt_size
    ref_width = float(self.plt_params.fig_width or 8)  # the width the sizes are meant for
    self.s = s = W / ref_width * float(getattr(self.plt_params, 'size_scale', 1.0) or 1.0)
    self.use_style()

    filename = dd["filename"]
    title = dd["title"]
    second_title = dd.get("second_title", "")
    comment = dd.get('comment', "")
    byline = ""
    if self.plt_params.print_byline:
      byline = dd.get('byline', "")

    n_plots = len(dd['data'])
    if dd.get("stack_type") == "stacked":
      subplot_ratio = dd.get("subplot_ratio") or []
      if n_plots != len(subplot_ratio):
        subplot_ratio = [1] * n_plots
      self.fig, axes = self.plt.subplots(n_plots, 1, sharex=True, figsize=plt_size, dpi=dpi,
                                         gridspec_kw={'height_ratios': subplot_ratio})
      if n_plots == 1:
        axes = [axes]
    else:
      self.fig, ax = self.plt.subplots(figsize=plt_size, dpi=dpi)
      axes = [ax]

    for i, series in enumerate(dd['data']):
      d = dd['data'][series]
      if i >= len(axes) or not isinstance(d, dict):
        continue  # one panel per series; an unstacked graph has one
      d['lim_x'] = dd.get('lim_x', 1)
      try:
        self.get_ax(axes[i], **d)
      except Exception as err:
        print("PlotIt: %s not drawn: %s" % (series, err))
        if OV.IsDebugging():
          raise

    # title, subtitle and comment on top, each in the room its size needs
    def height(pt):
      return pt * s * 1.4 / 72.0 / H
    title_pt = self.plt_params.title_fontsize
    sub_pt = self.plt_params.subtitle_fontsize
    pad = 0.015
    y = 1 - pad
    # fig.text, not suptitle: tight_layout would keep room for a suptitle again
    self.fig.text(.5, y, title, ha='center', va='top', fontsize=title_pt * s, fontname=self.fontname_proc)
    y -= height(title_pt)
    if second_title:
      self.fig.text(.5, y, second_title, ha='center', va='top', fontname=self.fontname_proc,
                    fontsize=sub_pt * s)
      y -= height(sub_pt)
    if comment:
      self.fig.text(.5, y, comment, ha='center', va='top', fontname=self.fontname_proc,
                    fontsize=(sub_pt - 2) * s)
      y -= height(sub_pt - 2)
    # the byline runs up the right-hand side of the graph
    byline_pt = max(sub_pt - 2, 6)
    right = 1.0
    if byline:
      right = 1 - byline_pt * s * 2.0 / 72.0 / W
    self.plt.tight_layout(rect=[0, 0, right, y - pad])

    if byline:
      all_axes = self.fig.get_axes()
      x1 = max(a.get_position().x1 for a in all_axes)
      top = max(a.get_position().y1 for a in all_axes)
      byline_colour = self.theme['filename'] if self.theme else "#bebebe"
      self.fig.text(x1 + byline_pt * s * 0.5 / 72.0 / W, top, byline, rotation=90,
                    va='top', ha='left', fontname="Arial", fontstretch='condensed',
                    fontsize=byline_pt * s, color=byline_colour)

    self.fig.align_ylabels()

    _ = dd.get('vertical_line', None)
    if _ is not None:
      if type(_) != list:
        _ = [_]
      for x in _:
        self.plt.axvline(x=x, color=self.theme['grid'] if self.theme else 'lightgray',
                         linestyle='dashdot', linewidth=1.5 * s)

    p = filename
    if not ":\\" in filename:
      p = os.path.join(OV.FilePath(), filename)
    self.plt.savefig(p, bbox_inches='tight', pad_inches=0.2 * s)
    self.plt.close()
    return p

  def get_ax(self,
             ax,
             xs,
             ys,
             label=None,
             filename='test.png',
             title="",
             graphing="matplotlib",
             colour=None,
             max_major_ticks=6,
             terms=None,
             use_highlight=[],
             lim_x=False,
             lim_y=False,
             xlim=False,
             ylim=False,
             marker=None,
             markersize=None,
             linestyle=None,
             line_width=None,
             ylabel="",
             xlabel="",
             y_tick_rotation=0,
             x_tick_rotation=0,
             series={},
             labels=[],
             colours=[],
             x_type="",
             y_type="",
             legend=[],
             colourscheme='auto',
             plot_type=None,
             **kwargs
             ):

    from matplotlib.ticker import MaxNLocator
    import matplotlib.ticker as ticker
    import numpy as np
    self.plt_params = OV.GetParam('user.graphs.matplotlib')
    self.use_style()
    self.plt.grid(self.plt_params.grid)

    ax_colour = self.theme['axislabel'] if self.theme else self.plt_params.ax_colour

    if not marker:
      marker = self.plt_params.ax1.marker
    if not markersize:
      markersize = self.plt_params.ax1.marker_size
    if not linestyle:
      linestyle = self.plt_params.ax1.linestyle
    if not line_width:
      line_width = self.plt_params.ax1.line_width

    if not isinstance(xs[0], list):
      xs = ([xs])
      ys = ([ys])

    colour = False
    if colours:
      cmap = colours
    else:
      cmap = OV.GetParam('user.graphs.matplotlib.colour_map', 'get_N_HexCol')
      if cmap == 'get_N_HexCol':
        cmap = False
      else:
        cmap = self.plt.cm.get_cmap(cmap)

    if colourscheme == "auto":
      cmap = False
      colour = None

    i = 0
    c_count = 0
    y_list = []
    x_list = []
    legend_handles = []  # the scatter path makes none

    j = 0
    if use_highlight:
      highlight_idx_l = []
      use_highlight = use_highlight[::-1]
      for item in use_highlight:
        xs.append(xs[item[1]['idx']])
        ys.append(ys[item[1]['idx']])
        highlight_idx_l.append((item[1]['idx'], item[1]['legend']))
        j += 1
      for item in use_highlight:
        xs.remove(xs[item[1]['idx']])
        ys.remove(ys[item[1]['idx']])

    if plot_type == "scatter":
      x = xs[0]
      ys = ys[0]
      polyfit = kwargs.get('polyfit', 2)

      for i, y in enumerate(ys):
        coeffs = np.polyfit(x, y, polyfit)
        trend = np.poly1d(coeffs)

        # Make a smooth set of x values for the trendline
        x_fit = np.linspace(min(x), max(x), 200)
        ax.plot(x_fit, trend(x_fit), linestyle="--", lw=self.size(line_width, 1.5), label="_nolegend_")
        ## --- compute R² ---
        y_pred = trend(x)
        ss_res = np.sum((y - y_pred)**2)
        ss_tot = np.sum((y - np.mean(y))**2)
        r2 = 1 - ss_res/ss_tot

        x = np.asarray(x)
        y = np.asarray(y)
        ss_res_id = np.sum((y - x) ** 2)
        r2_identity = 1.0 - ss_res_id / ss_tot if ss_tot != 0 else (1.0 if ss_res_id == 0 else 0.0)
        label = f"{legend[i]} (R²={r2:.3f}, R²(identity)={r2_identity:.3f})"
        # s is an area (points²): the marker size times the figure's size, squared
        ax.scatter(x, y, s=float(markersize) * 2.5 * self.s ** 2, linewidths=0, label=label)
      ax.axline((0, 0), slope=1, color=self.theme['outline'] if self.theme else "gray",
                linestyle="--", lw=self.size(line_width, 1.2), label="_nolegend_")

      if xlim:
        ax.set_xlim(0, xlim)
      if ylim:
        ax.set_ylim(0, ylim)

      ax.tick_params(
          axis="both",
          which="both",
          bottom=True,
          left=True,
          labelbottom=False,
          labelleft=False
      )

      #self.plt.tight_layout()
      ax.set_xlabel(labels[0], fontname=self.fontname_proc, fontsize=self.plt_params.axis_fontsize * self.s)
      ax.set_ylabel(labels[1], fontname=self.fontname_proc, fontsize=self.plt_params.axis_fontsize * self.s)
      ax.legend(markerscale=2)

    else:
      lines_labels = [ax.get_legend_handles_labels() for ax in self.fig.axes]
      lines, labels = [sum(lol, []) for lol in zip(*lines_labels)]
      lenx = len(xs)
      labl = None
      lw = self.plt_params.ax1.line_width
      i = 0
      for x, y in zip(xs, ys):
        label = None
        y_list.append(y)
        x_list.append(x)
        colour_proc = None
        if colours:
          colour_proc = get_property(colours, i)
          if colour_proc == "default" or not colour_proc:
            colour_proc = None
        if use_highlight:
          colour_proc = OV.GetParam('user.graphs.non_highlight_colour', '#dedede')
          lw = self.plt_params.ax1.line_width
          if lenx - i <= j:
            colour_proc = OV.GetParam('user.graphs.highlight_colour', 'auto')
            if colour_proc == 'auto':
              colour_proc = None
            labl = repr(highlight_idx_l[lenx - i - 1][1])
            if not line_width:
              lw = int(self.plt_params.ax1.line_width * OV.GetParam('user.graphs.non_highlight_width_factor', 2))
            else:
              lw = line_width
        _, = ax.plot(x,
                     y,
                     marker=get_property(marker, i),
                     markersize=self.size(get_property(markersize, i)),
                     color=colour_proc,
                     linewidth=self.size(get_property(line_width, i), 1.5),
                     linestyle=get_property(linestyle, i),
                     markerfacecolor=self.plt_params.ax1.marker_face_colour,
                     markeredgecolor=get_property(colour, i),
                     markeredgewidth=self.size(self.plt_params.ax1.marker_edge_width),
                     label=labl
                     )
        if j and lenx - i <= j:
          legend_handles.append(_)
        i += 1



      try:
        ## LAbel datapiont?
        ax.plot.xticks(range(len(x)), y, rotation=x_tick_rotation) # Redefining x-axis labels
        for i, v in enumerate(y):
          ax.text(i, v + 25, "%d" % v, ha="center",  fontname=self.fontname_proc,)
      except:
        pass


      colour = None
      ax.set_xlabel(xlabel, fontname=self.fontname_proc, fontsize=self.plt_params.axis_fontsize * self.s, labelpad=7 * self.s)
      ax.set_ylabel(ylabel, fontname=self.fontname_proc, fontsize=self.plt_params.axis_fontsize * self.s, labelpad=7 * self.s)
      #ax.xaxis.set_major_locator(MaxNLocator(max_major_ticks))
      #ax.xaxis.set_major_locator(MaxNLocator(integer=True))

    if lim_x and y_list:  # the limits of THIS panel (plt.ylim would set the last one's)
      try:
        lim_x = 1 if lim_x == "auto" else float(lim_x)
        margin = 0.06
        lo = min(min(y) for y in y_list)
        hi = max(max(y) for y in y_list)
        span = (hi - lo) or (abs(hi) * 0.1) or 1.0  # a flat series: some room around it
        # room above the data for a legend in the upper right
        top = 0.45 if (legend and not legend_handles) else margin
        ax.set_ylim(lo - margin * span, hi + top * span)
        if lim_x != 1:
          ax.set_xlim(-0.94 * lim_x, 0.95 * lim_x)
        else:
          xlo = min(min(x) for x in x_list)
          xhi = max(max(x) for x in x_list)
          if xhi > xlo:
            ax.set_xlim(xlo - margin * (xhi - xlo), xhi + margin * (xhi - xlo))
      except (TypeError, ValueError) as err:  # non-numeric data: matplotlib's own limits
        print("PlotIt: no axis limits for %s: %s" % (ylabel, err))

    if legend_handles:
      ax.legend(handles=legend_handles, loc='upper right', ncol=1)
    elif legend and plot_type != "scatter":  # the scatter legend (with R²) is made above
      ax.legend(legend, loc='best', ncol=2)
    ax.tick_params(axis='y', labelcolor=ax_colour, rotation=y_tick_rotation)
    ax.tick_params(axis='x', labelcolor=ax_colour, rotation=x_tick_rotation)
    ax.grid(self.plt_params.grid)

def get_property(prop, i):
  retVal = prop
  if type(prop) == list:
    retVal = prop[i]
  if retVal == "default":
    retVal = None
  return retVal

def move_nth_to_end(lst, n):
  if 0 <= n < len(lst):  # Ensure n is within valid range
    lst.append(lst.pop(n))  # Remove the nth element and append it to the end
  return lst

def on_sg_change(args):
  if not OV.HasGUI():
    return
  #print("changing sg:" " ".join(args))
  olex.m("spy.run_skin sNumTitle")
  olx.html.Refresh("SNUMTITLE")

OV.registerCallback("sgchange", on_sg_change)



