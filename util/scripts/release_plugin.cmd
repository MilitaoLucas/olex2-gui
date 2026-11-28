@echo off
rem release_plugin <Name> [-n] [--to alpha|beta|release] [-y] [--no-build]
rem -I: ignore PYTHONPATH/PYTHONHOME, which may point at Olex2's own Python
python -I "%~dp0release_plugin.py" %*
