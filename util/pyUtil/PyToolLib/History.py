import sys, os
import hashlib
import os.path
import shutil
import FileSystem as FS
from ArgumentParser import ArgumentParser

try:
  import olx
  import olex
except:
  pass
import variableFunctions
from olexFunctions import OV

import time
import zlib

tree = None

timing = False #bool(OV.GetParam('gui.timing'))

# manufacturer CIFs stored in the cif_od slot, the extension travels with the node
manu_cif_exts = (".cif_od", ".cfx_LANA", ".cfx_LANA.cif")

class HistoryFiles(object):
  def from_list(self, files):
    self.hkl = None
    self.dyn = None
    self.res = None
    self.cif_od = None
    self.cif_od_ext = ".cif_od"
    self.hkl_ext = ".hkl"
    self.files = []
    for f in files:
      if not os.path.exists(f):
        continue
      ext = os.path.splitext(f)[1].lower()
      if ext in (".hkl", ".hklm"):   # .hklm: (3+1)D data with an m index
        self.hkl, self.hkl_ext = f, ext
      elif f.lower().endswith(tuple(e.lower() for e in manu_cif_exts)):
        self.cif_od = f
        self.cif_od_ext = [e for e in manu_cif_exts if f.lower().endswith(e.lower())][0]
      elif ext == ".cif_cap":
        self.dyn = f
      elif ext == ".res" or ext == ".ins":
        self.res = f
      else:
        raise Exception("Undefined file found in the list!")
      self.files.append(f)

  def __init__(self, hkl_name, res_name):
    data_base = os.path.splitext(hkl_name)[0]
    self.from_list([hkl_name, res_name, data_base + "_dyn.cif_cap"] +
                   [data_base + e for e in manu_cif_exts])

class CifHistoryFiles(object):
  """What a History node keeps of a CIF data block when the structure is refined straight from its CIF (in
  place): the whole block without its reflections (so Revert gives back a CIF that agrees with itself), the
  embedded instructions as the node's .res (so everything that reads node.res works as before), and the
  reflections, which the tree stores once per set, as it does with .hkl files."""

  def __init__(self, cif_path, block_name):
    import cif_block
    text = cif_block.read_cif(cif_path)
    block = cif_block.get_block(text, block_name)
    kept, refl = cif_block.split_reflections(block)
    enc = lambda t: t.encode('utf-8', 'surrogateescape')
    self.cif_path, self.block_name = cif_path, block_name
    self.block_data = enc(kept)
    self.res_data = enc(cif_block.embedded_res(block) or '')
    self.hkl_data = enc(refl) if refl is not None else None
    self.hkl_digest = 'cif-' + cif_block.reflections_digest(block) if refl is not None else None
    self.hkl = self.dyn = self.res = self.cif_od = None
    self.hkl_ext, self.cif_od_ext = ".hkl", ".cif_od"
    self.files = [cif_path]   # saveOriginals keeps the CIF as it was


def cif_in_place_allowed(cif_path, block_name, history_path):
  """(True, '') when the structure may be refined in its CIF, in place: Olex2 wrote the block and keeps a
  History for it; else (False, why). A CIF from elsewhere (CCDC download, a received manuscript) is never
  changed: it gets a working copy first."""
  import cif_block
  try:
    block = cif_block.get_block(cif_block.read_cif(cif_path), block_name)
  except (OSError, cif_block.CifBlockError) as e:
    return False, str(e)
  if not cif_block.made_by_olex2(block) and not is_working_copy(cif_path):
    return False, "data_%s was not written by Olex2 (_audit_creation_method)" % block_name
  copy = os.path.splitext(cif_path)[0] + '_olex2.cif'
  if os.path.exists(copy):
    # the History is named after the block: in a CIF with several it may be the working copy's
    return False, "it is refined in its working copy %s" % os.path.basename(copy)
  if not os.path.exists(history_path):
    return False, "Olex2 has no History for data_%s" % block_name
  return True, ''


def is_working_copy(cif_path):
  """A copy Olex2 made to refine a CIF it did not write (cif_refine.start)."""
  return cif_path.lower().endswith('_olex2.cif')


class History(ArgumentParser):
  def __init__(self):
    super(History, self).__init__()

  def _getItems(self):
    self.solve = False
    self.basedir = OV.BaseDir()
    self.filefull = OV.FileFull()
    self.filepath = OV.FilePath()
    self.filename = OV.ModelSrc()
    if os.path.exists(self.filefull):
      self.strdir = OV.StrDir()
    else:
      self.strdir = None
    self.datadir = OV.DataDir()
    self.history_filepath = os.path.join(self.strdir,self.filename) + ".hist6"
    self.rename = OV.FindValue('rename')
    self.his_file = None

  def create_history(self, solution=False, label=None, work=None):
    self._getItems()
    self.solve = solution
    global tree
    if not tree:
      tree = HistoryTree()
    if OV.IsClientMode():
      return
    if os.path.splitext(self.filefull)[-1].lower() == '.cif':
      # refined straight from the CIF: only an Olex2 CIF, and the node keeps its data block
      block_name = olx.xf.DataName(olx.xf.CurrentData())
      ok, why = cif_in_place_allowed(self.filefull, block_name, self.history_filepath)
      if not ok:
        print("No History entry for this CIF: %s" % why)
        return
      files = CifHistoryFiles(self.filefull, block_name)
      files.work = work
    else:
      files = HistoryFiles(OV.HKLSrc(), self.filefull)
    if self.solve or not tree.children:
      tree.add_top_level_node(files, is_solution=True, label=label)
      # without: the model that was there when the History began
      tree.active_node.solved = bool(self.solve)
      _solved_now.add(tree.active_node.name)
    if not self.solve:
      tree.add_node(files)
      prune_unrefined()
    self.his_file = tree.active_node.name
    OV.SetParam('snum.history.current_node', tree.active_node.name)
    if timing:
      t = time.time()
    if timing:
      print(time.time() - t)
    self.saveHistory()
    return tree.active_node.name

  def rename_history(self, name, label=None):
    if label is None: return
    label = label.strip()
    if not label: return
    node = tree._full_index.get(name)
    assert node is not None
    node.label = label

  def describe_node(self, node_id):
    try:
      node = tree._full_index.get(node_id)
      assert node is not None
      if node.is_root:
        return node_id
      if node.is_solution:
        return "%s-%s" %(node.program, node.method)
      else:
        import olex_core
        import phil_interface
        from phil_interface import phil_handler
        name = ""
        res = decompressFile(node.res).decode("utf-8")
        st = res.index("<olex2.extras>")
        end = res.index("</olex2.extras>")
        edr = src = None
        if st >= 0 and end >=0:
          params = res[st+14:end].replace("REM", "").replace("\n", "").replace("\r", "").strip()
          src = olex_core.GetStoredParams(params).get('Generic', None)
        if src:
          edr = OV.GetHeaderParam("ED.refinement.method", "Kinematic", src=src) != "Kinematic" and\
              node.program.startswith("olex2.refine")
        phil = None
        try:
          phil = phil_handler(master_phil=phil_interface.parse(
            file_name=os.path.join(olx.BaseDir(), "params.phil")),
            parse=phil_interface.parse)
          phil.adopt_phil(phil_file=os.path.join(olx.BaseDir(), "util", "pyUtil", "NoSpherA2", "NoSpherA2.phil"))
          phil.update(phil_string=zlib.decompress(node.phil).decode("utf-8"))
          olx.phil_handler.rebuild_index()
        except:
          phil = None
          if OV.IsDebugging():
            sys.stdout.formatExceptionInfo()
        if phil:
          nsf = phil.get_validated_param("snum.NoSpherA2.use_aspherical")
          if (edr or nsf) and src: #only olex2.refine
            name = "Dyn-" + OV.GetACI().EDI.get_method_name(src=src)
          else:
            rp = phil.get_validated_param("snum.refinement.program")
            name += rp
          if phil.get_validated_param("snum.refinement.use_solvent_mask"):
            name += "-mask"
          if nsf:
            name += "-NSF"
        else:
          if node.is_solution:
            name = node.program
          else:
            sn = node.solution_node
            name = "%s-%s" %(sn.program, node.program)
        if not node.is_solution:
          name += "-R-%.2f(%.2f)" %(node.R1*100, node.wR2*100)
        return name
    except:
      if OV.IsDebugging():
        sys.stdout.formatExceptionInfo()
      return node_id


  def create_archive(self, name, node_id):
    import zipfile
    if node_id:
      node = tree._full_index.get(node_id)
      assert node is not None
      filename = OV.FileName()
      with zipfile.ZipFile(name, 'w') as zout:
        res = decompressFile(node.res).decode("utf-8").split("\n")
        hkl_ext = getattr(node, "hkl_ext", ".hkl")
        OV.update_HklSrc(res, filename+hkl_ext)
        zout.writestr(filename+".res", "\n".join(res), zipfile.ZIP_DEFLATED)
        zout.writestr(filename+hkl_ext, decompressFile(tree.getHklData(node)), zipfile.ZIP_DEFLATED)
        try:
          if node.dyn is not None:
            zout.writestr(filename+"_dyn_.cif_cap", decompressFile(tree.getDynData(node)), zipfile.ZIP_DEFLATED)
        except AttributeError:
          pass
        try:
          if node.cif_od is not None:
            zout.writestr(filename+getattr(node, "cif_od_ext", ".cif_od"), decompressFile(tree.getCifODData(node)), zipfile.ZIP_DEFLATED)
        except AttributeError:
          pass
        try:
          if node.phil:
            zout.writestr("olex2/"+filename+".phil", zlib.decompress(node.phil), zipfile.ZIP_DEFLATED)
        except AttributeError:
          pass
        if node.lst is not None:
          zout.writestr(filename+".lst", decompressFile(node.lst), zipfile.ZIP_DEFLATED)
    else:
      file_exts = [".cif", ".fcf", "_dyn_.cif_cap", ".lst", ".log", ".tsc", ".tscb", ".tshb"] + list(manu_cif_exts)
      filename = OV.FileName()
      filepath = OV.FilePath()
      ffilename = os.path.join(filepath, filename)
      hkl_ext = ".hklm" if OV.HKLSrc().lower().endswith(".hklm") else ".hkl"
      with zipfile.ZipFile(name, 'w') as zout:
        res_fn = ffilename + ".res"
        if os.path.exists(res_fn):
          res = [l.rstrip('\r\n') for l in open(res_fn, "r").readlines()]
          OV.update_HklSrc(res, filename+hkl_ext)
          zout.writestr(filename+".res", '\n'.join(res), zipfile.ZIP_DEFLATED)
        try:
          zout.writestr("olex2/"+filename+".phil", get_snum_data(), zipfile.ZIP_DEFLATED)
        except:
          pass
        metacif = os.path.join(filepath, "olex2", filename) + ".metacif"
        if os.path.exists(metacif):
          zout.write(metacif, "olex2/"+filename+".metacif", zipfile.ZIP_DEFLATED)
        hklSrc = OV.HKLSrc()
        if os.path.exists(hklSrc):
          zout.write(hklSrc, filename + hkl_ext, zipfile.ZIP_DEFLATED)
        for e in file_exts:
          fn = ffilename + e
          if os.path.exists(fn):
            zout.write(fn, filename + e, zipfile.ZIP_DEFLATED)

  def revert_to_original(self):
    if os.path.splitext(OV.FileFull())[1].lower() == '.cif':
      return self._revert_cif_to_original()
    node = tree._full_index.get(OV.FileName())
    self.revert_history(node.children[0].name)

  def revert_history(self, node_index):
    node = tree._full_index.get(node_index)
    assert node is not None
    if node.is_root or node == tree.active_node:
      return
    if os.path.splitext(OV.FileFull())[1].lower() == '.cif':
      return self._revert_cif(node)
    if getattr(node, 'cif_block', None) is not None:
      # its reflections are kept as the CIF's loop, nothing to write into an .hkl
      print("This History entry was made from the CIF, not from a .res file: load the CIF to go back to it.")
      return
    tree.active_node = node
    node.set_params()
    filepath = OV.FilePath()
    filename = OV.FileName()
    resFile = os.path.join(filepath, filename + ".res")

    resFileData = decompressFile(node.res)
    with open(resFile, 'wb') as wFile:
      wFile.write(resFileData)

    lstFile = os.path.join(filepath, filename + ".lst")
    if node.lst is not None:
      lstFileData = decompressFile(node.lst)
      with open(lstFile, 'wb') as wFile:
        wFile.write(lstFileData)
    else:
      ## remove lst file if no lst file was saved in history
      if os.path.exists(lstFile):
        os.remove(lstFile)
    try:
      if node.phil:
        phil = zlib.decompress(node.phil) #.decode("utf-8")
        phil_fn = os.path.join(OV.StrDir(), OV.ModelSrc()) + ".phil"
        with open(phil_fn, "wb") as out:
          out.write(phil)
    except AttributeError:
      node.phil = None
    except:
      print("Failed to revert SNUM PHIL")

    original_sg = olex.f("sg()")
    #new syntax
    #olex.run(True, "reap", resFile, no_save=True)
    #compatibility syntax
    OV.Reap(resFile, no_save=True)
    hklSrc = OV.HKLSrc()
    if not tree.isTheSameHklDigest(node, hklSrc):
      olx.Echo("Current HKL does not match the one from history - updating!", m='warning')
      hklFileData = decompressFile(tree.getHklData(node))
      node_ext = getattr(node, "hkl_ext", ".hkl")
      if os.path.splitext(hklSrc)[1].lower() != node_ext:
        # 3 vs 4 indices: never write one format over a file of the other
        hklSrc = os.path.splitext(hklSrc)[0] + node_ext
        OV.HKLSrc(hklSrc)
      with open(hklSrc, 'wb') as wFile:
        wFile.write(hklFileData)
      try:
        if node.dyn is not None:
          dynFile = os.path.splitext(hklSrc)[0] + "_dyn_.cif_cap"
          dynFileData = decompressFile(tree.getDynData(node))
          with open(dynFile, 'wb') as wFile:
            wFile.write(dynFileData)
      except AttributeError:
        node.dyn = None

    try:
      if node.cif_od is not None:
        cif_odFile = os.path.splitext(hklSrc)[0] + getattr(node, "cif_od_ext", ".cif_od")
        if not os.path.exists(cif_odFile) and not tree.isTheSameCifODDigest(node, cif_odFile):
          cif_odFileData = decompressFile(tree.getCifODData(node))
          with open(cif_odFile, 'wb') as wFile:
            wFile.write(cif_odFileData)
    except AttributeError:
      node.cif_od = None

    restore_tsc(node, filepath, filename)
    olx.File() ## needed to make new .ins file
    if OV.HasGUI() and original_sg != olex.f("sg()"):
      olex.m("spy.run_skin sNumTitle")

  def _revert_cif(self, node):
    """Revert with the structure's CIF loaded: its data block goes back to what the node kept (the whole
    block, reflections included), written in place; the other blocks of the file are not touched."""
    import cif_block
    kept = getattr(node, 'cif_block', None)
    if kept is None:
      print("This History entry was made from a .res file, not from the CIF: "
            "load the .res to go back to it.")
      return
    cif_path = OV.FileFull()
    block_name = getattr(node, 'cif_block_name', None) or olx.xf.DataName(olx.xf.CurrentData())
    block = zlib.decompress(kept).decode('utf-8', 'surrogateescape')
    refl = None
    if node.hkl is not None:
      refl = decompressFile(tree.getHklData(node)).decode('utf-8', 'surrogateescape')
    block = cif_block.join_reflections(block, refl)
    tree.active_node = node
    node.set_params()
    cif_block.write_block(cif_path, block_name, block)
    try:
      if node.phil:
        phil_fn = os.path.join(OV.StrDir(), OV.ModelSrc()) + ".phil"
        with open(phil_fn, "wb") as out:
          out.write(zlib.decompress(node.phil))
    except AttributeError:
      node.phil = None
    self.saveHistory()   # before loading, which may read it again
    self._reload_cif(cif_path)
    import cif_refine
    restore_tsc(node, *cif_refine.work_place())

  @staticmethod
  def _reload_cif(cif_path):
    i = int(olx.xf.CurrentData())
    OV.Reap('%s#%d' % (cif_path, i) if i else cif_path, no_save=True)

  def cif_history_path(self):
    self._getItems()
    return self.history_filepath

  def load_cif_history(self):
    """With a CIF loaded: its History, when there is one. None is made here, a CIF is mostly only looked at."""
    global tree
    self._getItems()
    if not self.strdir or not os.path.exists(self.history_filepath):
      tree = None
      return
    if tree is not None and getattr(tree, 'path', None) == self.history_filepath:
      return   # the same one, as it is in memory
    tree = variableFunctions.unPickle(self.history_filepath)
    if tree is None or getattr(tree, 'name', None) != OV.ModelSrc() or tree.active_node is None:
      tree = None
      return
    tree.upgrade()
    tree.path = self.history_filepath

  def start_from_cif(self):
    """Before the first refinement of a CIF, or after it was changed elsewhere: its state becomes an entry, so
    that there is a way back to it. It carries on from the current entry when that holds the same instructions,
    else it starts a new branch. True when the state is in the History."""
    global tree
    self._getItems()
    cif_path = OV.FileFull()
    files = CifHistoryFiles(cif_path, olx.xf.DataName(olx.xf.CurrentData()))
    if tree is None:
      self.load_cif_history()
    if tree is None:
      if os.path.exists(self.history_filepath):
        print("The History of this structure cannot be read: %s" % self.history_filepath)
        return False
      tree = HistoryTree()
    active = tree.active_node
    if active is not None:
      kept = getattr(active, 'cif_block', None)
      if kept is not None and zlib.decompress(kept) == files.block_data:
        return True
    words = lambda t: t.replace(b'REM', b' ').split()
    if active is not None and active.res is not None and words(decompressFile(active.res)) == words(files.res_data):
      tree.add_node(files)
    else:
      tree.add_top_level_node(files, is_solution=True, label='From %s' % os.path.basename(cif_path))
    tree.path = self.history_filepath
    self.saveHistory()
    return True

  def write_refined_cif_block(self, block_text, label=None, work=None):
    """The one way a refinement result goes into the loaded CIF (in place): keeps the CIF as Olex2 first
    found it (originals/, before the first such write), replaces the structure's data block (the other
    blocks stay as they are), then makes the History entry for the new state. work: (folder, name) the
    refinement ran in, where its NoSpherA2 table is. Returns the entry's name, or
    None when this CIF may not be changed (not Olex2's, or no History for it)."""
    import cif_block
    self._getItems()   # sets history_filepath
    cif_path = OV.FileFull()
    block_name = olx.xf.DataName(olx.xf.CurrentData())
    ok, why = cif_in_place_allowed(cif_path, block_name, self.history_filepath)
    if not ok:
      print("The CIF is not changed: %s" % why)
      return None
    if not os.path.exists(os.path.join(OV.StrDir(), "originals", os.path.basename(cif_path))):
      saveOriginals(CifHistoryFiles(cif_path, block_name))
    cif_block.write_block(cif_path, block_name, block_text)
    return self.create_history(label=label, work=work)

  def _revert_cif_to_original(self):
    """With a CIF loaded: the structure's data block goes back to what it was before Olex2 first refined in
    the CIF. saveOriginals kept that file as originals/<name>.cif (later copies get _1, _2 ...); only this
    block is written back, the other blocks of the file are not touched."""
    import cif_block
    cif_path = OV.FileFull()
    original = os.path.join(OV.StrDir(), "originals", os.path.basename(cif_path))
    if not os.path.exists(original):
      print("No original of %s is kept: it has not been refined in place." % os.path.basename(cif_path))
      return
    block_name = olx.xf.DataName(olx.xf.CurrentData())
    block = cif_block.get_block(cif_block.read_cif(original), block_name)
    cif_block.write_block(cif_path, block_name, block)
    if tree is not None:
      kept, _ = cif_block.split_reflections(block)
      kept = kept.encode('utf-8', 'surrogateescape')
      for node in tree.link_table:
        data = getattr(node, 'cif_block', None)
        if data is not None and zlib.decompress(data) == kept:
          tree.active_node = node   # the History shows where the CIF is now
          break
      self.saveHistory()
    print("data_%s is back as Olex2 first found it (%s)." % (block_name, original))
    self._reload_cif(cif_path)

  def update_solution(self, name, res_path, R1=None, wR2=None):
    """The solution entry name gets the model in res_path and its R factors: for a method that goes on refining
    after the entry was made (FLINT). Only while it is the current entry with nothing made from it."""
    node = tree._full_index.get(name) if tree else None
    if node is None or not node.is_solution or node is not tree.active_node or node.children:
      return False
    if not os.path.exists(res_path):
      return False
    node.res = compressFile(res_path)
    node.R1, node.wR2 = R1, wR2
    phil = get_snum_data()
    if phil:
      node.phil = zlib.compress(phil)
    self.saveHistory()
    make_history_bars()
    return True

  def note_z(self):
    """The Z score and R gap of the Z test, into the current entry: the test runs after the entry was stored, and
    the next refinement clears them from the header."""
    import history_lanes
    node = tree.active_node if tree else None
    if node is None or node.is_solution or not OV.IsEDData() or not os.path.exists(OV.FileFull()):
      return False
    try:
      z = float(OV.GetHeaderParam('ED.z.value', 0))
    except (TypeError, ValueError):   # 'ED': no test made
      return False
    if not z or OV.GetHeaderParam('ED.z.refine_after_inversion', 'False').lower() == 'true':
      return False   # both hands refined: the test does not say which entry it kept
    stored = history_lanes._text(node.res)
    made_with = history_lanes.ed_settings(stored)
    if not made_with:
      return False
    try:
      gap = float(OV.GetHeaderParam('ED.z.deltaR1', ''))
    except (TypeError, ValueError):
      gap = None
    old, own = getattr(node, 'ed_z', None), history_lanes.z_header(stored)
    if old and (abs(old['z']), old['gap']) == (abs(z), gap):
      return False
    if own and own == (z, gap):   # gone back to an entry: that is the test of the one before it
      return False
    with open(OV.FileFull(), errors='replace') as f:
      now = f.read()
    tested = history_lanes.ed_settings(now)
    if not tested or any(tested[k] != made_with[k] for k in ('n', 'p')):
      return False   # a test with other settings, e.g. after a refinement that failed
    node.ed_z = dict(z=z, gap=gap, inverted=history_lanes.inverted(stored, now))
    self.saveHistory()
    return True

  def saveHistory(self):
    if tree == None: # cif is loaded or no history
      return
    if timing:
      t = time.time()
    self._getItems()
    if self.strdir:
      variableFunctions.Pickle(tree,self.history_filepath + ".tmp")
      if os.path.exists(self.history_filepath):
        os.remove(self.history_filepath)
      os.rename(self.history_filepath + ".tmp", self.history_filepath)
    if timing:
      print("saveHistory took %4fs" %(time.time() - t))

  def loadHistory(self):
    if timing:
      t = time.time()
    self._getItems()
    global tree
    if os.path.exists(self.history_filepath):
      history_path = self.history_filepath
    else: # older versions
      history_path = os.path.join(self.strdir,self.filename) + ".hist5"
      if not os.path.exists(history_path):
        history_path = os.path.join(self.strdir,self.filename) + ".hist"
    if os.path.exists(history_path):
      tree = variableFunctions.unPickle(history_path)
      if tree is None:
        # Not sure why this ever happens though...
        self._createNewHistory()
      try:
        historyName = tree.name
      except AttributeError:
        historyName = OV.ModelSrc()
        tree.name = historyName

      tree.upgrade()

      if tree.active_node is None or tree.name != OV.ModelSrc():
        self._createNewHistory()
      if tree.active_node:
        OV.SetParam('snum.history.current_node', tree.active_node.name)
    else:
      self._createNewHistory()

    if timing:
      print("loadHistory took %4fs" %(time.time() - t))

  def _createNewHistory(self):
    self.filename = OV.ModelSrc()
    global tree
    tree = HistoryTree()
    tree.add_top_level_node(HistoryFiles(OV.HKLSrc(), OV.FileFull()),
                            is_solution=True)
    tree.active_node.program = 'Unknown'
    tree.active_node.method = 'Unknown'

  def make_graph(self):
    full_tree = not OV.GetParam('snum.history.condensed_tree')
    OV.write_to_olex(
      'history_tree.ind', ''.join(make_html_tree(tree, [], 0, full_tree)))
    from Analysis import HistoryGraph
    HistoryGraph(tree)

  def _update_history_display(self):
    pass


hist = History()
#OV.registerFunction(hist.delete_history)
OV.registerFunction(hist.make_graph, False, 'History')
OV.registerFunction(hist.rename_history)
OV.registerFunction(hist.revert_history)
OV.registerFunction(hist.create_history)
OV.registerFunction(hist.saveHistory)
OV.registerFunction(hist.loadHistory)


def describe_tsc(files):
  """For a new entry: which NoSpherA2 table it was refined against, None without NoSpherA2. Never the reason
  for a missing entry."""
  try:
    if not OV.IsNoSpherA2():
      return None
    import history_lanes
    # refined from a CIF: the table is in the working folder
    folder, name = getattr(files, 'work', None) or (OV.FilePath(), OV.FileName())
    return history_lanes.describe_table(folder, name)
  except Exception as err:
    print("The NoSpherA2 table could not be noted in the History: %s" % err)
    if hasattr(sys, '_wing_debugger'):
      raise
    return None


def restore_tsc(node, folder, name):
  """After going back to an entry: the NoSpherA2 table it was refined against becomes the one in use again, so
  that model and table fit. The table in use now goes to the NoSpherA2 history, where nothing is lost."""
  table = getattr(node, 'tsc', None)
  if not table:
    return
  try:
    import history_lanes
    runs = history_lanes.nsa2_runs()
    if runs is None:
      return
    found = runs.scan(folder, name)
    run = history_lanes.find_run(table, found)
    level = history_lanes.level_text(table['level'])
    if run is None:
      olx.Echo("The NoSpherA2 table of this entry (%s) is no longer in the NoSpherA2 history: it has to be "
               "calculated again before refining." % level, m="warning")
      return
    i = runs.active_index(found, folder, name)
    if i is not None and found[i] is run:
      return
    runs.switch_to(folder, name, run)
    print("The NoSpherA2 table of this entry (%s) is in use again." % level)
  except Exception as err:
    olx.Echo("The NoSpherA2 table of this entry could not be brought back: %s" % err, m="warning")
    if hasattr(sys, '_wing_debugger'):
      raise


class Node(object):
  is_root = False
  link_table = []
  _children = []
  _active_child_node = None
  _primary_parent_node = None

  def __init__(self,
               link_table=None,
               name=None,
               files: HistoryFiles=None,
               label=None,
               is_solution=False,
               primary_parent_node=None,
               history_leaf=None):
    if link_table is None:
      # XXX backwards compatibility 2010-12-12
      # this should only happen if we are unpickling an old-style object of Node
      return
    self.link_table = link_table
    self._children = []
    self._active_child_node = None
    self.name = name
    self.label = label
    self.primary_parent_node = primary_parent_node
    self.is_solution = is_solution
    self.R1 = None
    self.wR2 = None
    self.lst = None
    self.res = None
    self.hkl = None
    self.dyn = None
    self.cif_od = None
    self.cif_od_ext = ".cif_od"
    self.hkl_ext = ".hkl"
    self.cif_block = None        # refined from a CIF: its data block without reflections (CifHistoryFiles)
    self.cif_block_name = None
    self.time = time.time()
    self.kept = False            # named and starred by the user (History Lanes)
    self.tsc = describe_tsc(files)   # the NoSpherA2 table refined against (history_lanes.describe_table)

    if files:
      if getattr(files, 'hkl_data', None) is not None:
        self.hkl = files.hkl_digest
      if files.hkl:     self.hkl, self.hkl_ext = digestPath(files.hkl), files.hkl_ext
      if files.dyn:     self.dyn = digestPath(files.dyn)
      if files.cif_od:  self.cif_od, self.cif_od_ext = digestPath(files.cif_od), files.cif_od_ext

    if history_leaf is None:
      if getattr(files, 'res_data', None) is not None:
        self.res = zlib.compress(files.res_data, 6)
        self.cif_block = zlib.compress(files.block_data, 6)
        self.cif_block_name = files.block_name
      elif files.res:
        self.res = compressFile(files.res)

      if self.is_solution:
        self.program = OV.GetParam('snum.solution.program')
        self.method = OV.GetParam('snum.solution.method')
      else:
        self.program = OV.GetParam('snum.refinement.program')
        self.method = OV.GetParam('snum.refinement.method')

        try:
          self.R1 = float(OV.GetParam('snum.refinement.last_R1'))
          self.wR2 = float(OV.GetParam('snum.refinement.last_wR2'))
        except:
          pass
      try:
        self.phil = zlib.compress(get_snum_data())
      except:
        self.phil = None

  def get_node_index(self, node):
    if node not in self.link_table:
      self.link_table.append(node)
      return len(self.link_table) -1
    else:
      return self.link_table.index(node)

  @property
  def active_child_node(self):
    if self._active_child_node is None:
      return None
    return self.link_table[self._active_child_node]
  @active_child_node.setter
  def active_child_node(self, node):
    self._active_child_node = self.get_node_index(node)
    if self._active_child_node not in self._children:
      self._children.append(self._active_child_node)

  @property
  def children(self):
    return [self.link_table[i] for i in self._children]
  @children.setter
  def children(self, children):
    for i, child in enumerate(children):
      children[i] = self.get_node_index(child)
    self._children = children

  @property
  def primary_parent_node(self):
    if self._primary_parent_node is None:
      return None
    return self.link_table[self._primary_parent_node]
  @primary_parent_node.setter
  def primary_parent_node(self, node):
    self._primary_parent_node = self.get_node_index(node)

  @property
  def solution_node(self):
    nd = self
    while nd and not nd.is_solution:
      nd = nd.primary_parent_node
    return nd

  def _null(self):
    for ch in self.children:
      ch._null()
    self._children = []
    self._active_child_node = None
    self._primary_parent_node = None

  def _reindex(self, old_table, new_index):
    self.link_table = new_index
    children = self._children
    self._children = []
    for ch in children:
      self._children.append(new_index.index(old_table[ch]))
    if self._active_child_node is not None:
      self._active_child_node = new_index.index(old_table[self._active_child_node])
    if self._primary_parent_node is not None:
      pn = old_table[self._primary_parent_node]
      self._primary_parent_node = new_index.index(pn)

  def set_params(self):
    OV.SetParam('snum.refinement.last_R1',self.R1)
    OV.SetParam('snum.refinement.last_wR2',self.wR2)
    if self.is_solution:
      OV.set_solution_program(OV.getCompatibleProgramName(self.program), self.method)
    else:
      if self.program != 'Unknown':
        OV.set_refinement_program(OV.getCompatibleProgramName(self.program), self.method)

  def __setstate__(self, state):
    self.__dict__.update(state)

class HistoryTree(Node):
  is_root = True

  def __init__(self):
    self._primary_parent_node = None
    self.link_table = []
    self._children = []
    self._active_child_node = None
    self._active_node = None
    self.name = OV.ModelSrc()
    self._full_index = {self.name: self}
    # 2.1 - the HKL digest is only,
    # 2.2 - the digest of actual reflections up to the end
    # 2.3 - fixing the digests as the other would stop when sum hkl=0, not abs
    # 2.4 - fixing so that 2.2-3 actually proceed to the end
    # 2.5 - add dyn support, use cif_od register
    # 2.6 - added snum phil
    self.version = 2.6
    self.hklFiles, self.dynFiles, self.cif_odFiles = {}, {}, {}
    #maps simple digest of the file timestamp and path to full one
    self.hklFilesMap, self.dynFilesMap, self.cif_odFilesMap = {}, {}, {}
    self.label = "root"
    self.next_sol_num = 1

  def _updateData(self, node: Node, files: HistoryFiles):
    if getattr(files, 'hkl_data', None) is not None and node.hkl is not None:
      # reflections from a CIF block: stored once, under the digest of the data itself
      if node.hkl not in self.hklFiles:
        self.hklFiles[node.hkl] = zlib.compress(files.hkl_data, 6)
      self.hklFilesMap.setdefault(node.hkl, node.hkl)
    if node.hkl is not None and node.hkl not in self.hklFiles:
      full_md = self.hklFilesMap.get(node.hkl, None)
      if full_md is None:
        full_md = digestHKLFile(files.hkl)
        self.hklFiles.setdefault(full_md, compressFile(files.hkl))
        self.hklFilesMap[node.hkl] = full_md
    if node.dyn is not None and node.dyn not in self.dynFiles:
      full_md = self.dynFilesMap.get(node.dyn, None)
      if full_md is None:
        full_md = digestFile(files.dyn)
        self.dynFiles.setdefault(full_md, compressFile(files.dyn))
        self.dynFilesMap[node.dyn] = full_md
    if node.cif_od is not None and node.cif_od not in self.cif_odFiles:
      full_md = self.cif_odFilesMap.get(node.cif_od, None)
      if full_md is None:
        full_md = digestFile(files.cif_od)
        self.cif_odFiles.setdefault(full_md, compressFile(files.cif_od))
        self.cif_odFilesMap[node.cif_od] = full_md

  def add_top_level_node(
    self, files: HistoryFiles, is_solution=True, label=None):
    if len(self.children) == 0:
      saveOriginals(files)

    if label is None:
      label = 'Solution %s' %self.next_sol_num
      self.next_sol_num += 1
    name = _node_name()
    node = Node(self.link_table, name, files, label=label,
                is_solution=is_solution, primary_parent_node=self)
    self.children.append(node)
    self.active_child_node = node
    self.active_node = node
    self._full_index.setdefault(name, node)
    self._updateData(node, files)
    return self.active_child_node.name

  def add_node(self, files: HistoryFiles):
    ref_name = _node_name()
    node = Node(self.link_table, ref_name, files,
                primary_parent_node=self.active_node)
    self.active_node.active_child_node = node
    self.active_node = node
    self._full_index.setdefault(ref_name, node)
    self._updateData(node, files)

  @property
  def active_node(self):
    if self._active_node is None: return None
    return self.link_table[self._active_node]

  @active_node.setter
  def active_node(self, node):
    self._active_node = self.get_node_index(node)
    OV.SetParam('snum.history.current_node', node.name)
    while node._primary_parent_node is not None:
      node.primary_parent_node.active_child_node = node
      node = node.primary_parent_node

  def find_solution_node_by_label(self, label):
    for ndi in self._children:
      if self.link_table[ndi].label == label:
        return self.link_table[ndi]
    return None

  def del_leaves(self, nodes):
    """Takes out entries nothing was made from, all at once; the current entry is not among them."""
    doomed, active, shown = set(id(n) for n in nodes), self.active_node, self.active_child_node
    old = self.link_table
    new = [n for n in old if id(n) not in doomed]
    at = {id(n): i for i, n in enumerate(new)}
    move = lambda i: None if i is None else at.get(id(old[i]))
    for n in new:
      n._children = [move(c) for c in n._children if move(c) is not None]
      n._active_child_node = move(n._active_child_node)
      n._primary_parent_node = move(n._primary_parent_node)
      n.link_table = new
    self.link_table = new
    self._active_node = at[id(active)]
    if shown is not None and id(shown) in doomed:
      self.active_child_node = active.solution_node
    for n in nodes:
      self._full_index.pop(n.name, None)

  def del_node(self, child):
    # store old index
    old_table = [x for x in self.link_table]
    if child._primary_parent_node is not None:
      n_idx = self.link_table.index(child)
      pn = child.primary_parent_node
      pn._children.remove(n_idx)
      if pn._active_child_node == n_idx:
         pn._active_child_node = None
    child._null()
    new_lt = [self]
    for n in self.link_table:
      if n._primary_parent_node is not None:
        new_lt.append(n)
    self.link_table = new_lt
    for n in self.link_table:
      n._reindex(old_table, new_lt)
    self._full_index = index_node(self, {})

  def isTheSameHklDigest(self, node: Node, hklPath: str):
    md5 = self.hklFilesMap.get(node.hkl, node.hkl)
    return os.path.exists(hklPath) and digestHKLFile(hklPath) == md5

  def isTheSameDynDigest(self, node: Node, dynPath: str):
    md5 = self.dynFilesMap.get(node.dyn, node.dyn)
    return os.path.exists(dynPath) and digestFile(dynPath) == md5

  def isTheSameCifODDigest(self, node: Node, cif_odPath: str):
    md5 = self.cif_odFilesMap.get(node.cif_od, node.cif_od)
    return os.path.exists(cif_odPath) and digestFile(cif_odPath) == md5

  def getHklData(self, node):
    return self.hklFiles[self.hklFilesMap.get(node.hkl, node.hkl)]

  def getDynData(self, node):
    return self.dynFiles[self.dynFilesMap.get(node.dyn, node.dyn)]

  def getCifODData(self, node):
    return self.cif_odFiles[self.cif_odFilesMap.get(node.cif_od, node.cif_od)]

  def delete_solution_node_by_label(self, label):
    node = self.find_solution_node_by_label(label)
    if not node:
      return False
    self._active_node = None
    self.del_node(node)
    if len(self._children) == 0:
      self._active_node = None
    else:
      self._active_node = self._children[0]
    self._full_index = index_node(self, {})
    return True

  def __setstate__(self, state):
    Node.__setstate__(self, state)

  def _build_cif_od_register_etc(self, node: Node, call_id=0):
    """For upgrade from 2.4->2.5 only"""
    try:
      node.dyn = None
      if call_id > 0 and node.cif_od:
        if len(node.cif_od) != 32: # already upgraded?
          md = digestData(decompressFile(node.cif_od))
          self.cif_odFiles.setdefault(md, node.cif_od)
          node.cif_od = md
    except AttributeError:
      node.cif_od = None
    call_id += 1
    for c in node.children:
      self._build_cif_od_register_etc(c, call_id=call_id)

  def upgrade(self):
    current_version = 2.6 # current version
    if self.version == current_version:
      return
    start_time = time.time()
    if self.version < 2.2:
      new_index = {}
      self.hklFilesMap = {}
      for k,v in self.hklFiles.items():
        if not isinstance(v, (bytes, bytearray)):
          v = v.encode('latin1')
        md = digestHKLData(decompressFile(v))
        new_index.setdefault(md, v)
        self.hklFilesMap[k] = md
      self.hklFiles = new_index
    elif self.version < 2.4:
      new_index = {}
      r_index = {}
      # build reverse index
      for k,v in self.hklFilesMap.items():
        r_index.setdefault(v, list()).append(k)
      for k,v in self.hklFiles.items():
        if not isinstance(v, (bytes, bytearray)):
          v = v.encode('latin1')
        md = digestHKLData(decompressFile(v))
        new_index.setdefault(md, v)
        if k in r_index: # unbound HKL file?
          for hkl_d in r_index[k]:
            self.hklFilesMap[hkl_d] = md
      self.hklFiles = new_index
    if self.version < 2.5: # create cif_od register
      self.dynFiles, self.cif_odFiles = {}, {}
      self.dynFilesMap, self.cif_odFilesMap = {}, {}
      self._build_cif_od_register_etc(self)
    self.version = current_version
    print("History has been upgraded in: %.2f ms" %((time.time() - start_time)*1000))
    print("History contains %s HKL file(s), %s cif_od files and %s nodes" %(
      len(self.hklFiles),len(self.cif_odFiles),len(self._full_index)))


def _node_name():
  """A new node's name: 32 hex digits as before, but unique. It was the md5 of time.asctime(), which counts
  in whole seconds: two refinements within one second gave two nodes one name, and the second could not be
  found by it (_full_index keeps the first)."""
  import uuid
  return uuid.uuid4().hex


def index_node(node, full_index):
  if node.name not in full_index:
    full_index.setdefault(node.name, node)
  for child in node.children:
    index_node(child, full_index)
  return full_index

_solved_now = set()   # solutions made since Olex2 was started


def prune_unrefined():
  """With a refinement, the solutions from earlier sessions that were never refined go (history_lanes.unrefined).
  Those of this session stay: the user may still compare them, and AutoChem goes back to them."""
  try:
    import history_lanes
    gone = history_lanes.unrefined(tree, _solved_now)
    if gone:
      tree.del_leaves(gone)
      print("History: %d unrefined solution%s of earlier sessions removed (%s)"
            % (len(gone), "s" if len(gone) > 1 else "", ", ".join(n.label for n in gone)))
  except Exception as err:
    print("The unrefined solutions could not be removed from the History: %s" % err)
    if hasattr(sys, '_wing_debugger'):
      raise


def delete_history(node_name):
  node = tree._full_index.get(node_name)
  if not node:
    for nd in tree.link_table:
      if nd.label == node_name:
        node = nd
        break
  if not node:
    print("Unknown branch: %s" %(node_name))
    return
  parent = node.primary_parent_node
  tree.del_node(node)
  if len(parent._children) == 0:
    active_node = None
  else:
    active_node = parent.children[0]
    while active_node.active_child_node is not None:
      active_node = active_node.active_child_node
  tree.active_node = active_node
  tree._full_index = index_node(tree, {})
  hist.revert_history(active_node.name)

def saveOriginals(originals: HistoryFiles):
  backupFolder = os.path.join(OV.StrDir(), "originals")
  if not os.path.exists(backupFolder):
    os.mkdir(backupFolder)
  duplicates = 0
  for filePath in originals.files:
    dest_base = os.path.join(backupFolder, os.path.basename(filePath))
    dest_file = dest_base
    src_stat = os.stat(filePath)
    src_sha256 =None
    #find unique backup name
    inc = 1
    do_copy = True
    while os.path.exists(dest_file):
      dest_stat = os.stat(dest_file)
      if src_stat.st_size == dest_stat.st_size:
        if src_stat.st_mtime == dest_stat.st_mtime:
          do_copy = False
          break
        else: # fall back to digests
          import hashlib
          if src_sha256 is None:
            src_sha256 = hashlib.sha256(open(filePath, 'rb').read()).hexdigest()
          if src_sha256 == hashlib.sha256(open(dest_file, 'rb').read()).hexdigest():
            do_copy = False
            break
      dest_file = "%s_%s" %(dest_base, inc)
      inc += 1
      duplicates += 1
    if do_copy:
      shutil.copy2(filePath, dest_file)
  if duplicates > 0:
    olx.Echo("%s Previous backups found!" %(duplicates), m="warning")

def compressFile(filePath):
  # every new history deflates the whole hkl: level 9 takes 10x the time of
  # level 6 for 0.3 % fewer bytes, and decompressFile reads either
  return zlib.compress(open(filePath, "rb").read(), 6)

def decompressFile(fileData):
  if not isinstance(fileData, (bytes, bytearray)):
    fileData = fileData.encode('latin1')
  return zlib.decompress(fileData)

def digestHKLData(fileData):
  import io
  md = hashlib.md5()
  input = io.BytesIO(fileData)
  l = input.readline()
  while l:
    try:
      s = abs(int(l[0:4])) + abs(int(l[4:8])) + abs(int(l[8:12]))
      if s == 0:
        break
    except:
      break
    md.update(l)
    l = input.readline()
  return md.hexdigest()

def digestHKLFile(filePath):
  return digestHKLData(open(filePath, "rb").read())

def digestFile(filePath):
  md = hashlib.md5()
  md.update(open(filePath, "rb").read())
  return md.hexdigest()

def digestData(fileData):
  import io
  md = hashlib.md5()
  input = io.BytesIO(fileData)
  md.update(input.read())
  return md.hexdigest()

def digestPath(filePath):
  return hashlib.md5(b'%f%s' %(os.path.getmtime(filePath),
                               filePath.encode('utf-8'))).hexdigest()
def get_snum_data():
  try:
    from io import StringIO
    out = StringIO()
    olx.phil_handler.save_param_file(
      file_name=None, out_stream=out,
        scope_name='snum', diff_only=True)
    return out.getvalue().encode("utf-8")
  except:
    return None

def make_history_bars():
  if olx.GetVar("update_history_bars", 'true') == 'false':
    olx.UnsetVar("update_history_bars")
    return
  hist.make_graph()
OV.registerFunction(make_history_bars)

def get(where, what):
  if tree:
    if where == 'solution':
      acn = tree.active_child_node
      solution = True
    else:
      acn = tree.active_node
      solution = False
    if acn and acn.is_solution == solution:
      if what == 'program':
        if acn.program.lower().startswith('shelx'):
          return acn.program.upper()
        return acn.program
      elif what == 'method':
        return acn.method
  return 'Unknown'
OV.registerFunction(get, namespace="history")

def popout_history_tree(width=800, height=500):
  width = int(width)
  height = int(height)
  font_colour = OV.GetParam('gui.html.font_colour')
  font_size = OV.GetParam('HtmlGuiFontSize')
  html = r"""
<html>
  <body>
  <font color=%s size=%s face="Arial">
<!-- #include history-tree gui\snippets\snippet-history-tree.htm;width=%i;height=%i;prefix=POPUP;popup=history-tree.;1; -->
  </body>
  </font>
</html>
""" %(font_colour, font_size, width, height)
  htm_location = "popout-history-tree.htm"
  pop_name = 'history-tree'
  pop_str = "popup %s %s -b=stci -t='History Tree' -w=%s -h=%s -x=1 -y=50" %(
    #pop_name, htm_location, int(width), int(height))
    pop_name, htm_location, int(width*1.033), int(height*1.1))
  OV.write_to_olex(htm_location, html)
  olex.m(pop_str)
  OV.SetPopBorder(pop_name,0)
  olex.m(pop_str)
OV.registerFunction(popout_history_tree)


def make_html_tree(node, tree_text, indent_level, full_tree=False,
                   start_count=0, end_count=0):
  indent = indent_level * '\t'
  if node.is_root:
    label = node.name
  elif node.label is not None:
    label = node.label
  else:
    label = '%s (%s)' %(node.program, node.method)
    try:
      label += ' - %.2f%%' %(node.R1 * 100)
    except (ValueError, TypeError):
      pass
  if full_tree:
    tree_text.append(indent + label + '\n' + indent + node.name + '\n')
    indent_level += 1
  elif (node.active_child_node is not None and
        len(node.active_child_node.children) > 1 or
        len(node.children) == 0):
    if start_count != end_count:
      label = "refinements %i - %i" %(start_count, end_count)
    child = node
    while (child.active_child_node is not None and
           len(child.active_child_node.children) <=1):
      child = child.active_child_node
    tree_text.append(indent + label + '\n' + indent + child.name + '\n')
    indent_level += 1
  elif (node.is_root or
        node.primary_parent_node.is_root or
        len(node.children) > 1
          #or node.program != node.primary_parent_node.program

        # or
        #len(node.primary_parent_node.children) > 1
        ):
    start_count = end_count + 1
    tree_text.append(indent + label + '\n' + indent + node.name + '\n')
    indent_level += 1
  end_count +=1
  #tree_text.append(indent + label + '\n' + indent + node.name + '\n')
  for node in node.children:
    make_html_tree(
      node, tree_text, indent_level, full_tree, start_count, end_count)
  return tree_text

OV.registerFunction(delete_history, False, "history")
