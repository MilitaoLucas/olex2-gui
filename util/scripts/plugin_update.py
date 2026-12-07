"""Release a plugin module on the plugin server.

Run on the server:  python3 plugin_update.py <module> [-n]

Builds the DEV only (1.5-dev and its -pyNN twins).  Alpha, beta and
release get a plugin only through promote.py, which copies the dev build.

A module named in the ONLY_ON file (see read_only_on) is built on the dev
too, but not offered there: its entry lives in restricted.xml in the dev
folders instead of available.xml, and promote.py takes it only to the
channels ONLY_ON names (e.g. RODFolder = ac7).
-n: dry run -- shows the git state and what would happen, changes nothing.

For each Python flavour (py38, py313) the module's git clone is
  1. cleaned: changes to tracked files (left by the update instructions of
     the last release) are discarded, untracked files (.pyc) are kept,
  2. brought up to date with its upstream branch (see sync_with_upstream),
  3. compiled, the update instructions run, and the release stamp written.

Kept in svn in util/scripts with promote.py, compile.py, olex2_api.py and
publish_plugin_api.py -- the set deployed to /var/www/plugins; not shipped.
Successor of update.py (server copy of 2026-11-20).
"""
import subprocess
import sys
import os
import shutil

nqa = False  # "no questions asked": every question is answered "no"

git_cmd = "git"
# identity for the merge commit that sync_with_upstream may make on the server
merge_identity = ["-c", "user.name=olex2 plugin server",
                  "-c", "user.email=plugins@olex2.invalid"]

def query_yes_no(question, default="yes"):
  """Ask a yes/no question via raw_input() and return their answer.

  "question" is a string that is presented to the user.
  "default" is the presumed answer if the user just hits <Enter>.
  It must be "yes" (the default), "no" or None (meaning
  an answer is required of the user).

  The "answer" return value is True for "yes" or False for "no".
  """
  global nqa
  if nqa:
    print("Bye!")
    return False

  valid = {"yes": True, "y": True, "ye": True, "no": False, "n": False}
  if default is None:
    prompt = " [y/n] "
  elif default == "yes":
    prompt = " [Y/n] "
  elif default == "no":
    prompt = " [y/N] "
  else:
    raise ValueError("invalid default answer: '%s'" % default)

  while True:
    sys.stdout.write(question + prompt)
    choice = input().lower()
    if default is not None and choice == '':
      return valid[default]
    elif choice in valid:
      return valid[choice]
    else:
      sys.stdout.write("Please respond with 'yes' or 'no' (or 'y' or 'n').\n")

def read_scope():
  """The p_scope value from def.txt, or None."""
  if not os.path.exists("def.txt"):
    return None
  with open("def.txt", 'r') as f:
    for line in f:
      if "p_scope" in line and "=" in line:
        return line.split("=", 1)[1].strip()
  return None

def do_update_instructions():
  from subprocess import call
  fp = "update_instructions.txt"
  if not os.path.exists(fp):
    print("No special update instructions!")
    return

  o_scope = read_scope()
  print("============")
  print("The original scope of this plugin is: %s" %o_scope)

  scope = None
  ##RUN UPDATE INSTRUCTIONS
  print("**** %s" %fp)
  with open(fp, 'r') as f:
    rFile = f.readlines()
  for instruction in rFile:
    if not instruction.strip():
      continue
    print("%s" %instruction)
    if "=" not in instruction:
      call(instruction.split())

    elif ">" in instruction:
      if not scope:
        scope = read_scope()
        print("============")
        print("The scope of this plugin will be: %s" %scope)
      if not o_scope or not scope:
        raise RuntimeError("No p_scope in def.txt, cannot do: %s" %instruction.strip())

      f_src = instruction.split("=>")[0].strip()
      f_dst = instruction.split("=>")[1].strip()
      print(("%s: Replacing '%s' in file with '%s'" %(f_src, o_scope, scope)))
      with open(f_src, 'r') as f:
        t = f.read()
      t = t.replace(o_scope, scope)
      with open(f_dst, 'w') as wFile:
        wFile.write(t)
      if f_src != f_dst:
        os.remove(f_src)

    else:
      print("Not an os call")
      ins = instruction.strip().split("=")[0]
      arg = instruction.strip().split("=")[1].split(",")
      arg.append('olex2')
      arg.append('default')
      arg.append('tables')
      print(ins)
      print(arg)
      a_dir = r"./%s"%ins
      l = [name for name in os.listdir(a_dir) if os.path.isdir(os.path.join(a_dir, name))]
      print(l)
      for item in l:
        if item in arg:
          continue
        else:
          print("deleting %s" %item)
          shutil.rmtree(os.path.join(a_dir, item))  # works on Windows too

ONLY_ON = "ONLY_ON"            # in the plugins path
RESTRICTED_XML = "restricted.xml"  # in the dev folders, available.xml format

def read_only_on(plugins_path):
  """{module name: [channels]} from the ONLY_ON file in plugins_path.

  One line per module, '#' starts a comment:
    RODFolder = ac7          # an AutoChem-only extension
  A module listed there is built on the dev but not offered to dev users
  (its entry is kept in restricted.xml, not available.xml), and promote.py
  takes it only to the channels named.  No file: no restrictions."""
  d = {}
  fp = os.path.join(plugins_path, ONLY_ON)
  if not os.path.exists(fp):
    return d
  with open(fp) as f:
    for line in f:
      line = line.split('#')[0].strip()
      if not line:
        continue
      if '=' not in line:
        print("%s: ignoring bad line '%s'" % (ONLY_ON, line))
        continue
      k, v = [x.strip() for x in line.split('=', 1)]
      if k.startswith('plugin-'):
        k = k[7:]
      d[k] = v.replace(',', ' ').split()
  return d

def remove_entry(s, m):
  """available.xml text s without the entry of module m."""
  import xml.dom.minidom
  import io
  dom = xml.dom.minidom.parse(io.StringIO(s))
  for bit in ('module', 'internal_module'):
    for module in dom.getElementsByTagName(bit):
      name = module.getElementsByTagName("name")[0]
      if name.childNodes and name.childNodes[0].wholeText.strip() == m:
        module.parentNode.removeChild(module)
  return dom.toxml()

def get_current_timestamp():
  import datetime
  return datetime.datetime.now().strftime("%Y%m%d%H%M")

def git(*args):
  sys.stdout.flush()  # keep our prints and git's output in order
  return subprocess.check_call([git_cmd] + list(args))

def git_out(*args):
  return subprocess.check_output([git_cmd] + list(args), universal_newlines=True).strip()

def clean_working_tree():
  """Discard changes to tracked files (from the last run's update
  instructions). Untracked files are left alone. Returns False to stop."""
  dirty = git_out("status", "--porcelain", "--untracked-files=no")
  if not dirty:
    print("Working tree clean.")
    return True
  print("Changed tracked files (normally left by the last update instructions):")
  print(dirty)
  if not query_yes_no("Discard these changes (git reset --hard HEAD)?"):
    return False
  git("reset", "--hard", "HEAD")
  return True

def sync_with_upstream():
  """Bring the current branch up to date with its upstream branch.

  - nothing new: nothing to do
  - only the remote has new commits: fast-forward
  - the local branch has commits the remote does not (diverged, or a commit
    was pushed here from elsewhere): show both sides and ask whether to merge
    the remote in (keeps the local commits), reset to the remote (drops them;
    a backup branch is kept) or stop.
  Returns False to stop the update."""
  git("fetch", "--prune")
  try:
    branch = git_out("rev-parse", "--abbrev-ref", "HEAD")
    upstream = git_out("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
  except subprocess.CalledProcessError:
    print("The current branch has no upstream branch; set one with"
          " 'git branch -u <remote>/<branch>'.")
    return False
  ahead, behind = [int(x) for x in
    git_out("rev-list", "--left-right", "--count", "HEAD...@{u}").split()]
  print("Branch %s, upstream %s: %d local only, %d remote only."
        %(branch, upstream, ahead, behind))

  if ahead == 0 and behind == 0:
    print("Already up to date.")
    return True
  if ahead == 0:
    git("log", "--oneline", "HEAD..@{u}")
    git("merge", "--ff-only", "@{u}")
    return True

  print("\nOnly here (%s):" %branch)
  git("log", "--oneline", "@{u}..HEAD")
  if behind:
    print("Only on %s:" %upstream)
    git("log", "--oneline", "HEAD..@{u}")
  if behind and query_yes_no("Merge %s into %s (keeps both sides)?" %(upstream, branch), "no"):
    try:
      git(*(merge_identity + ["merge", "--no-edit", "@{u}"]))
      return True
    except subprocess.CalledProcessError:
      # conflicts: leave the clone as it was, not half merged
      subprocess.call([git_cmd, "merge", "--abort"])
      print("The merge has conflicts and was undone. Merge the branches in the"
            " plugin's own repository, push, and run this again.")
      return False
  if query_yes_no("Reset %s to %s and drop the commits that are only here?"
                  %(branch, upstream), "no"):
    backup = "backup-%s" %get_current_timestamp()
    git("branch", "-f", backup, "HEAD")
    print("Old state kept as branch %s." %backup)
    git("reset", "--hard", "@{u}")
    return True
  print("Nothing changed; sort out the branches and run again.")
  return False

def replace_time_stamp(s, m, t):
  import xml.dom.minidom
  import io

  dom = xml.dom.minidom.parse(io.StringIO(s))
  l = ['module', 'internal_module']
  found = False
  for bit in l:
    for module in dom.getElementsByTagName(bit):
      name = module.getElementsByTagName("name")[0]
      if name.childNodes[0].wholeText != m:
        continue
      release = module.getElementsByTagName("release")[0]
      # this is the <release> ... </release> and ... is a child text node
      # of that object
      release.childNodes[0].replaceWholeText(t)
      found = True
      print("XML date updated")
  if not found:
    print("WARNING: %s has no entry here; its release stamp is not listed" % m)
  return dom.toxml()

def dry_run(dp):
  """Show what a real run would do in clone dp; change nothing (fetch only
  updates the remote-tracking refs)."""
  dirty = git_out("status", "--porcelain", "--untracked-files=no")
  print("Tracked changes that would be discarded:" if dirty else "Working tree clean.")
  if dirty:
    print(dirty)
  git("fetch", "--prune")
  try:
    ahead, behind = [int(x) for x in
      git_out("rev-list", "--left-right", "--count", "HEAD...@{u}").split()]
  except subprocess.CalledProcessError:
    print("No upstream branch: a real run would stop here.")
    return
  print("%d local only, %d remote only." % (ahead, behind))
  if behind:
    print("Would bring in:")
    git("log", "--oneline", "HEAD..@{u}")
  if ahead:
    print("Only here (a real run would ask: merge / reset / stop):")
    git("log", "--oneline", "@{u}..HEAD")
  print("Then: compile, update instructions, new release stamp in available.xml"
        " (restricted.xml for a module named in %s)." % ONLY_ON)

def update(base_dir, pythons_exe, modules_path, olex2_tag, module, dry=False):
  print("Updating: " + module + (" (DRY RUN, nothing is changed)" if dry else ""))

  if not dry and not query_yes_no("This will update the modules printed above. Continue?", "no"):
    return False

  for python_def in pythons_exe:
    try:
      print(f"modules_path: {modules_path}")
      print(f"olex2_tag: {olex2_tag}")
      print(f"python_def[1]: {python_def[1]}")
      print(f"module: {module}")

      dp = os.path.join(os.path.join(modules_path, olex2_tag) + python_def[1], module)
      #dp = os.path.join(os.path.join(modules_path, olex2_tag), module)
      print(dp)
      if not os.path.exists(dp):
        print("This module does not exist %s" %dp)
        continue

      print("Updating module %s" %dp)
      os.chdir(dp)
      if dry:
        dry_run(dp)
        continue
      if not clean_working_tree():
        return False
      if not sync_with_upstream():
        return False
      git("log", "--oneline", "-3")

      if subprocess.call([python_def[0], os.path.join(base_dir, "compile.py"), dp]) != 0:
        raise RuntimeError("Failed to compile the sources")
      ## Run Updating instructions
      if not query_yes_no("Continue running the update instructions?"):
        return False
      do_update_instructions()

      if not query_yes_no("Release this update?"):
        return False
      t_str = get_current_timestamp()
      with open("release",'w') as wFile:
        wFile.write(t_str)
      os.chdir("..")
      m_name = os.path.split(module)[1][7:]
      only_on = read_only_on(modules_path).get(m_name)
      if only_on:
        # built here, but not offered to dev users: see ONLY_ON
        print("%s goes only to %s (%s): its entry is kept in %s"
              % (m_name, ", ".join(only_on), ONLY_ON, RESTRICTED_XML))
        t = open('available.xml', 'r').read()
        if ">%s<" % m_name in t:
          print("Removing %s from available.xml" % m_name)
          with open('available.xml', 'w') as f:
            f.write(remove_entry(t, m_name))
        xml_file = RESTRICTED_XML
      else:
        xml_file = 'available.xml'
      if not os.path.exists(xml_file):
        raise RuntimeError("%s is missing in %s" % (xml_file, os.getcwd()))
      t = open(xml_file, 'r').read()
      xml = replace_time_stamp(t, m_name, t_str)
      with open(xml_file, 'w') as f:
        f.write(xml)
    except Exception as e:
      print("UPDATE FAILED!: %s" %e)
      return False
  return True

if __name__ == '__main__':
  from optparse import OptionParser

  parser = OptionParser(usage='plugin_update.py module [-n]')
  parser.add_option('--plugins-path',
      dest='plugins_path',
      default="/var/www/plugins",
      help='the path to the directory that contains the modules')
  parser.add_option('-n', '--dry-run', dest='dry', action='store_true',
      default=False, help='show what would happen, change nothing')
  options, args = parser.parse_args()

  print("Now running this script: %s" %sys.argv[0])
  if len(args) == 0:
    print("Please provide <module>.")
    print("Bye.")
    exit(1)
  module = args[0]
  olex2_version = "1.5-dev"
  if len(args) > 1 and args[1] != olex2_version:
    print("plugin_update.py builds the dev only. To bring %s to %s:"
          % (module, args[1]))
    print("  python3 promote.py %s <alpha|beta|release|ac7>" % module)
    exit(1)
  print("Olex2 tag: " + olex2_version)
  if "plugin-" not in module:
    module = "plugin-" + module
  if sys.platform[:3] == "win":
    py_def = [("d:/python38x64/python.exe", ""), ("d:/python313x64/python.exe", "-py313")]
    os.environ['GIT_SSH'] = "C:/Program Files/PuTTY/plink.exe"
    git_cmd = "C:/Program Files/Git/bin/git.exe"
  else:
    py_def = [("python3.8", ""), ("python3.13", "-py313")]
  if not update(os.path.dirname(os.path.abspath(__file__)), py_def, options.plugins_path, olex2_version, module,
                options.dry):
    exit(1)
  exit(0)