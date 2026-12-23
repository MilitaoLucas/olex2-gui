"""SALTED models Olex2 offers for download. The model list and the structure's header hold the name,
the files are in Olex2Data/SALTED_models/<name>, shared by all Olex2 installations of the user."""
import hashlib
import os
import shutil
import time
import zipfile

import olx
from olexFunctions import OV
from variableFunctions import nsa2_get_param

# name in the model list: address of the zip, its size and md5, the folder in it that NoSpherA2 takes
MODELS = {
  "GARLIC_v1": ("https://zenodo.org/api/records/25560842/files/GARLIC_v1_model.zip/content",
                709008630, "fcea8f221eaf9ab776cf5c1d848b034d", "GARLIC_v1_model/model/"),
}
DEFAULT = "GARLIC_v1"

_busy = False


def _folder(name):
  return os.path.join(olx.app.SharedDir(), "SALTED_models", name)


def model_dir(model):
  """The folder of a model given by its name or path (also relative to the structure), None if it is not there."""
  model = str(model or '').strip()
  if not model:
    return None
  for d in ((_folder(model),) if model in MODELS else (model, os.path.join(OV.FilePath(), model))):
    if os.path.exists(d):
      return d
  return None


def ensure_model(model):
  """model_dir, after offering the download of a model from the list that is not installed yet."""
  model = str(model or '').strip()
  d = model_dir(model)
  if d or model not in MODELS:
    return d or model
  size = MODELS[model][1]/1e6
  if not OV.HasGUI():
    print("The SALTED model %s is not installed. spy.NoSpherA2.install_salted_model(%s) downloads it (%.0f MB)"
          % (model, model, size))
    return None
  if _busy:
    print("The SALTED model %s is still being downloaded" % model)
    return None
  if olx.Alert("Download %s" % model,
               "The SALTED model %s is not installed yet.\n\n"
               "Download it now? The download is %.0f MB and is needed only once.\n"
               "It is kept in %s" % (model, size, _folder(model)), "YN", False) != 'Y':
    return None
  return install_salted_model(model)


def install_salted_model(name=DEFAULT):
  """Download, check and unpack a model of MODELS; returns its folder or None."""
  global _busy
  url, size, md5, sub = MODELS[name]
  dest = _folder(name)
  if os.path.isdir(dest):
    print("%s is already installed in %s" % (name, dest))
    return dest
  part, tmp = dest + ".zip.part", dest + ".part"
  _busy = True
  try:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    free = shutil.disk_usage(os.path.dirname(dest)).free
    if free < 2.5*size:   # the zip and the unpacked files
      raise IOError("%.1f GB are needed in %s, %.1f GB are free" % (2.5*size/1e9, os.path.dirname(dest), free/1e9))
    _download(url, part, size, md5, name)
    print("Unpacking %s" % name)
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(part) as z:
      for m in z.infolist():
        if m.filename.startswith(sub) and not m.is_dir():
          m.filename = m.filename[len(sub):]
          z.extract(m, tmp)
          _pump()
    os.rename(tmp, dest)   # last, so that an existing folder is a complete model
    print("%s is installed in %s" % (name, dest))
    return dest
  except Exception as e:
    if hasattr(e, 'code'):   # the text of an HTTPError carries all headers
      e = "the server answered with error %s for\n%s" % (e.code, url)
    msg = "The SALTED model %s could not be installed:\n%s" % (name, e)
    olx.Echo(msg.replace("\n", " "), m="error")
    if OV.HasGUI():
      olx.Alert("Download %s" % name, msg, "O", False)
    return None
  finally:
    _busy = False
    shutil.rmtree(tmp, ignore_errors=True)
    if os.path.exists(part):
      os.remove(part)


def _pump():
  # keeps the window alive; Ctrl+Break or the stop button end the download
  from utilities import is_pause_break_pressed, consume_interrupt_request
  if OV.HasGUI():
    olx.Refresh()
  if OV.GetVar("stop_current_process", False) or is_pause_break_pressed():
    OV.SetVar("stop_current_process", False)
    consume_interrupt_request()
    raise IOError("stopped by the user")


def _download(url, dest, size, md5, name):
  import HttpTools
  print("Downloading %s, %.0f MB" % (name, size/1e6))
  got, step, t, h, res, fails = 0, 5, time.time(), hashlib.md5(), None, 0
  with open(dest, 'wb') as out:
    while got < size:
      try:
        if res is None:   # also after a stall or a lost connection, from where it stopped
          res = HttpTools.make_url_call(url, headers={'Range': 'bytes=%d-' % got}, http_timeout=30)
        chunk = res.read(256*1024)
        if not chunk:
          raise IOError("the connection was closed")
      except Exception as e:
        res, fails = None, fails + 1
        if fails > 5 or hasattr(e, 'code'):   # code: the server answered with an error
          raise
        print("  %s: %s, trying again" % (name, e))
        for _ in range(20):
          _pump()
          time.sleep(0.1)
        continue
      fails = 0
      out.write(chunk)
      h.update(chunk)
      got += len(chunk)
      if 100*got >= step*size:
        print("  %s: %d %%" % (name, 100*got//size))
        step = 5*(20*got//size) + 5
      if time.time() - t > 0.1:
        _pump()
        t = time.time()
  if h.hexdigest() != md5:
    raise IOError("the downloaded file is incomplete or damaged (%d of %d bytes)" % (got, size))


def offer_salted_model():
  """After a model was picked in the list."""
  if ensure_model(nsa2_get_param('selected_salted_model')):
    olx.html.Update()


OV.registerFunction(install_salted_model, False, "NoSpherA2")
OV.registerFunction(offer_salted_model, False, "NoSpherA2")
