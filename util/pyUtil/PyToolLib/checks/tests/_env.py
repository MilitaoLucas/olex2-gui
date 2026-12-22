"""Make Olex2's cctbx and the checks package importable from a plain Python 3.8 (outside Olex2).

OLEX2_DIR: the Olex2 tree; default: the one these tests sit in (util/pyUtil/PyToolLib/checks/tests).
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PYTOOLLIB = os.path.dirname(os.path.dirname(HERE))
OLEX2_DIR = os.environ.get("OLEX2_DIR", os.path.dirname(os.path.dirname(os.path.dirname(PYTOOLLIB))))


def setup():
  for p in (os.path.join(OLEX2_DIR, "cctbx", "cctbx_sources"), os.path.join(OLEX2_DIR, "cctbx", "cctbx_build", "lib"),
            PYTOOLLIB):
    if p not in sys.path:
      sys.path.append(p)
  os.environ.setdefault("LIBTBX_BUILD", os.path.join(OLEX2_DIR, "cctbx", "cctbx_build"))
  if hasattr(os, "add_dll_directory"):
    for d in (os.path.join(OLEX2_DIR, "cctbx", "cctbx_build", "lib"), OLEX2_DIR):
      if os.path.isdir(d):
        os.add_dll_directory(d)
