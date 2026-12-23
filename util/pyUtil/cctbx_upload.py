import fnmatch
import os
import platform
import shlex
import shutil
import subprocess
import sys
import zipfile
from optparse import OptionParser

IS_WIN = sys.platform.startswith('win')

parser = OptionParser(usage='cctbx_upload.py [options]')
parser.add_option('--dest',
                  dest='dest',
                  action='store',
                  help='specifies where the upload goes to - [py313], dev')
parser.add_option('--upload',
                  dest='upload',
                  action='store_true',
                  default=False,
                  help='upload the zips after building (default: build only)')
option, args = parser.parse_args()

if option.dest == 'dev':
  destination = 'distro@10.8.0.1:/var/distro/bin_dir_dev/'
else:
  destination = 'distro@10.8.0.1:/var/distro/bin_dir-py313/'

if IS_WIN:
  upload_cmd = r'C:\Program Files\PuTTY\pscp.exe'
else:
  upload_cmd = 'scp'

# removed from the bundle before signing and zipping: VCS folders and files,
# and the *-info metadata folders (both break signing)
EXCLUDE = ('.git', '.git*', '.svn', '*.egg-info', '*.edd-info')

build_def = {
  'linux-64bit':
  (('/mnt/devel/cctbx/cctbx_latest/build_lin64_py313/', '/mnt/devel/cctbx/cctbx_latest/modules/cctbx_project/',
    '/tmp/cctbx/', 'cctbx-linux64-py313.zip', '-j7'),),
  'darwin-64bit':
    (('~/build/svn/cctbx/build_mac64_py313/', '~/build/svn/cctbx/modules/cctbx_project/',
    '/tmp/cctbx/', 'cctbx-mac64-py313.zip', '-j3'),),
  'darwin-64bit-arm':
    (('~/build/repo/cctbx/build/', '~/build/repo/cctbx/modules/cctbx_project/',
    '/tmp/cctbx/', 'cctbx-mac64-arm-py313.zip', '-j15'),),
  'win32-64bit':
    [('d:/devel/cctbx/cctbx_latest/build_win64_py313/', 'd:/devel/cctbx/cctbx_latest/modules/cctbx_project/',
      'd:/tmp/cctbx/', 'cctbx-win64-py313.zip', '-j20')],
}

if platform.processor() == "arm":
  build_def['darwin-64bit'] = build_def['darwin-64bit-arm']


def _win_arg(a):
  # quote like the old command strings did; cmd treats space ; , = & as separators
  return '"%s"' % a if any(c in a for c in ' ;,=&()^') else a


def run(args, cwd=None):
  """ Runs a command given as a list, returns True on success.
      On Windows it goes through cmd, as os.system did, so .bat wrappers
      such as libtbx.scons and sign are found.
  """
  if IS_WIN:
    cmd = ' '.join(_win_arg(a) for a in args)
    print('> ' + cmd)
    return subprocess.run(cmd, cwd=cwd, shell=True).returncode == 0
  print('> ' + shlex.join(args))
  return subprocess.run(args, cwd=cwd).returncode == 0


def excluded(name):
  return any(fnmatch.fnmatch(name, p) for p in EXCLUDE)


def prune_bundle(root):
  """ Deletes everything matching EXCLUDE from the bundle """
  removed = 0
  for dir_path, dir_names, file_names in os.walk(root):
    for d in [d for d in dir_names if excluded(d)]:
      shutil.rmtree(os.path.join(dir_path, d))
      dir_names.remove(d)
      removed += 1
    for f in file_names:
      if excluded(f):
        os.remove(os.path.join(dir_path, f))
        removed += 1
  print('Removed %d excluded entries from the bundle' % removed)


def build(_platform):
  zip_names = []
  for d in build_def[_platform]:
    build_dir = os.path.expanduser(d[0])
    src_dir = os.path.expanduser(d[1])
    tmp_dir = os.path.expanduser(d[2])
    bin_dir = build_dir + 'bin/'

    if IS_WIN:
      ok = run([bin_dir + 'libtbx.scons', d[4]], cwd=build_dir)
    else:
      ok = run(['bash', '-c', 'source ./setpaths.sh && libtbx.scons ' + d[4]],
               cwd=build_dir)
    if not ok:
      print('Scons returned non zero...')
      return []

    bundle_dir = tmp_dir + 'bundle'
    if os.path.exists(bundle_dir):
      shutil.rmtree(bundle_dir)
    os.makedirs(bundle_dir)
    if not run([bin_dir + 'libtbx.python', src_dir + 'libtbx/bundle/copy_all.py',
                'cctbx', '--skip_src=langchain;maptbx/bcr'], cwd=bundle_dir):
      print('Failed to create a distribution...')
      return []

    prune_bundle(bundle_dir)

    if IS_WIN:
      print("Signing cctbx...")
      lib_dir = os.path.join(bundle_dir, 'cctbx_build', 'lib')
      if not run(['sign', '*.dll', '*.pyd'], cwd=lib_dir):
        print('Failed to sign a distribution...')
        return []

    zip_name = tmp_dir + d[3]
    print('Creating ' + zip_name + ':')
    with zipfile.ZipFile(zip_name, mode='w',
                         compression=zipfile.ZIP_DEFLATED) as dest_zip:
      for dir_path, dir_names, file_names in os.walk(bundle_dir):
        dir_names.sort()
        rel = os.path.relpath(dir_path, bundle_dir).replace('\\', '/')
        for f in sorted(file_names):
          arc = 'cctbx/' + (f if rel == '.' else rel + '/' + f)
          dest_zip.write(os.path.join(dir_path, f), arc)
    zip_names.append(zip_name)
    shutil.rmtree(bundle_dir)
  return zip_names


if __name__ == '__main__':
  plat = sys.platform + '-' + platform.architecture()[0]
  print('Compiling for: ' + plat)
  zip_names = build(plat)
  if not zip_names:
    print('Compilation failed. Aborting...')
    sys.exit(1)

  up = [upload_cmd] + zip_names + [destination]
  if not option.upload:
    print('Built: ' + ', '.join(zip_names))
    print('Not uploading (add --upload to send to %s)' % destination)
    sys.exit(0)
  if not run(up):
    print('Upload has failed...')
    sys.exit(1)
  print('Done...')