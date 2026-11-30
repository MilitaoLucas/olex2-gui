0<0# : ^
'''
@echo off
rem release_plugin <Name> [-n] [--to alpha^|beta^|release] [-y] [--no-build]
rem Works both as "release_plugin ..." (cmd runs the lines here) and as
rem "python release_plugin.cmd ..." (Python skips them as a string).
rem -I: ignore PYTHONPATH/PYTHONHOME, which may point at Olex2's own Python
python -I "%~dp0release_plugin.py" %*
exit /b %errorlevel%
'''
import os
import runpy
import sys
sys.argv[0] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'release_plugin.py')
runpy.run_path(sys.argv[0], run_name='__main__')
