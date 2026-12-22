"""Release an Olex2 extension (plugin) in one command, from a Windows PC.

  python -I release_plugin.py StructureChecking            check, build the dev, ask how far up
  python -I release_plugin.py StructureChecking -n         only look, change nothing
  python -I release_plugin.py StructureChecking --to alpha build the dev, promote up to alpha

(release_plugin.cmd next to this file does the "python -I" part.)

It runs, in order, what the dev-notes page "Extension releases" describes:

1. Local repository: tracked files must be committed; unpushed commits are
   offered for pushing. The server builds only what is pushed.
2. Login: Windows' OpenSSH (its agent holds the key) with agent forwarding,
   as distro@www.olex2.org; if that is refused, PuTTY's plink with the key
   in Pageant. The VPN must be on.
3. Dev: plugin_update.py <Name> -n, then (after a yes) the real build. If
   the server's clone has commits the remote does not, it stops: that needs
   a person (merge or reset).
4. How far up: promote.py <Name> <channel> -n for alpha, beta and release,
   i.e. the core-API check against each channel's core.  A module named in
   the server's ONLY_ON file goes only where that says (promote.py --targets),
   e.g. RODFolder only to ac7, the AutoChem line.
5. Promote: up to the channel chosen (asked; default alpha, never release),
   each compatible channel in turn, always from the dev build.

Nothing is changed without a yes, except with -y. Not shipped with Olex2.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

HOST = 'distro@www.olex2.org'
PLUGINS_PATH = '/var/www/plugins'
CHAIN = ['alpha', 'beta', 'release']   # promote targets, lowest first
CHANNEL_TAGS = {'alpha': '1.5-alpha', 'beta': '1.5-beta', 'release': '1.5', 'ac7': '1.5-ac7'}
WINDOWS_SSH = r'C:\Windows\System32\OpenSSH\ssh.exe'
# fallback: PuTTY's plink with the key held by Pageant (as git uses on the desktop)
PLINK = r'C:\Program Files\PuTTY\plink.exe'
# where the plugin repositories live (plugin-<Name>), first match wins
REPO_ROOTS = [
  os.path.expanduser(r'~\Dropbox\olex2_dev_bits\plugins'),
  os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pyUtil', 'PluginLib'),
]


class Stop(Exception):
  """A reason to stop, printed for the user; nothing further is done."""


# --- small helpers ---------------------------------------------------------

def ask(question, default=False, assume_yes=False):
  if assume_yes:
    print("%s yes (-y)" % question)
    return True
  hint = "[Y/n]" if default else "[y/N]"
  try:
    answer = input("%s %s " % (question, hint)).strip().lower()
  except EOFError:
    answer = ""
  if not answer:
    return default
  return answer in ('y', 'yes')


def choose(question, options, default):
  try:
    answer = input("%s [%s] (default %s) " % (question, "/".join(options), default)).strip().lower()
  except EOFError:
    answer = ""
  if not answer:
    return default
  if answer not in options:
    raise Stop("'%s' is not one of %s" % (answer, ", ".join(options)))
  return answer


def heading(text):
  print("\n== %s" % text)


def git(repo, *args, check=True):
  r = subprocess.run(['git', '-C', repo] + list(args), capture_output=True,
                     text=True, encoding='utf-8', errors='replace')
  if check and r.returncode != 0:
    raise Stop("git %s failed in %s:\n%s" % (" ".join(args), repo, (r.stderr or r.stdout).strip()))
  return r.stdout.strip()


# --- 1. the local repository -------------------------------------------------

def find_repo(name, repo=None):
  if repo:
    candidates = [repo]
  else:
    candidates = [os.path.join(root, 'plugin-' + name) for root in REPO_ROOTS]
  for c in candidates:
    if os.path.isdir(os.path.join(c, '.git')) or os.path.isfile(os.path.join(c, '.git')):
      return os.path.normpath(os.path.realpath(c))
  raise Stop("no git repository for plugin-%s; looked in:\n  %s\n(use --repo)"
             % (name, "\n  ".join(os.path.normpath(c) for c in candidates)))


def check_local(repo, dry, assume_yes):
  heading("Local repository: %s" % repo)
  changed = git(repo, 'status', '--porcelain', '--untracked-files=no')
  # a file that differs from HEAD only in its line endings (saved with CRLF on a
  # Windows machine; the repositories are shared via Dropbox) is not a change
  real, eol_only = [], []
  for line in changed.splitlines():
    path = line[2:].lstrip().split(' -> ')[-1].strip('"')
    same = subprocess.run(['git', '-C', repo, 'diff', '--quiet', '--ignore-cr-at-eol',
                           'HEAD', '--', path]).returncode == 0
    (eol_only if same else real).append(line)
  if eol_only:
    print("Only line endings differ (ignored): %s" % ", ".join(l[2:].lstrip() for l in eol_only))
  changed = "\n".join(real)
  if changed:
    raise Stop("tracked files have changes that are not committed:\n%s\n"
               "Commit them (or put them aside) first: the server builds only what is pushed."
               % changed)
  branch = git(repo, 'rev-parse', '--abbrev-ref', 'HEAD')
  upstream = git(repo, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}', check=False)
  if not upstream:
    raise Stop("branch %s has no upstream to push to" % branch)
  print("Fetching %s ..." % upstream)
  git(repo, 'fetch', '--quiet')
  ahead = int(git(repo, 'rev-list', '--count', '%s..HEAD' % upstream))
  behind = int(git(repo, 'rev-list', '--count', 'HEAD..%s' % upstream))
  print("%s: %d not pushed, %d on %s not here; untracked files are ignored."
        % (branch, ahead, behind, upstream))
  if behind:
    raise Stop("%s has commits this repository does not; pull or merge them first" % upstream)
  if ahead:
    print(git(repo, 'log', '--oneline', '%s..HEAD' % upstream))
    if dry:
      print("(dry run: not pushing; the server would not see these commits)")
    elif ask("Push these %d commit(s) now?" % ahead, False, assume_yes=False):
      r = subprocess.run(['git', '-C', repo, 'push'], text=True)
      if r.returncode != 0:
        raise Stop("push failed (olex2.org needs the VPN)")
    else:
      raise Stop("not pushed: the server would build the old state")
  print("HEAD %s" % git(repo, 'log', '--oneline', '-1'))


# --- 2. the server -------------------------------------------------------------

def ssh_commands():
  """The ways to log in, in the order they are tried: Windows OpenSSH (key
  in the Windows ssh-agent), then plink (key in Pageant). Each is the
  argument list that comes before host and command, with agent forwarding
  (the server's git fetch needs the key)."""
  out = []
  ssh = WINDOWS_SSH if os.path.isfile(WINDOWS_SSH) else shutil.which('ssh')
  if ssh:
    out.append(('OpenSSH', [ssh, '-A', '-o', 'BatchMode=yes',
                            '-o', 'ConnectTimeout=15']))
  plink = PLINK if os.path.isfile(PLINK) else shutil.which('plink')
  if plink:
    out.append(('plink/Pageant', [plink, '-batch', '-agent', '-A']))
  if not out:
    raise Stop("neither ssh nor plink found")
  return out


def remote(ssh, cmd, show=True, timeout=600):
  """Run cmd on the server (with agent forwarding) and return (exit code,
  output). The output is printed as it comes when show is set."""
  args = list(ssh) + [HOST, cmd]
  p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace')
  out = []
  try:
    for line in p.stdout:
      out.append(line)
      if show:
        sys.stdout.write("  | " + line)
    p.wait(timeout=timeout)
  except subprocess.TimeoutExpired:
    p.kill()
    raise Stop("the server did not finish within %d s" % timeout)
  return p.returncode, "".join(out)


def check_login():
  """Try each way to log in; return the first that works."""
  heading("Login: %s" % HOST)
  failures = []
  for label, ssh in ssh_commands():
    try:
      code, out = remote(ssh, 'cd %s && echo LOGIN-OK' % PLUGINS_PATH,
                         show=False, timeout=60)
    except Stop as e:
      failures.append((label, str(e)))
      continue
    if code == 0 and 'LOGIN-OK' in out:
      print("OK (%s)" % label)
      return ssh
    failures.append((label, out.strip()))
    print("%s: not accepted, trying the next way" % label)
  text = "\n".join("  %s: %s" % (l, o.splitlines()[-1] if o else '?')
                   for l, o in failures)
  if any('timed out' in o for _, o in failures):
    raise Stop("port 22 timed out: is the VPN on?\n" + text)
  raise Stop("no login worked. The key must be in the Windows OpenSSH agent "
             "(ssh-add -l in PowerShell) or in Pageant.\n" + text)


# --- 3. the dev build ----------------------------------------------------------

def tail(out, code, n=8):
  """the exit code and last lines of a server run, for a failure message"""
  lines = [l for l in out.splitlines() if l.strip()]
  return "\n(exit code %s; last lines from the server:)\n  %s" % (code, "\n  ".join(lines[-n:]) or "(none)")


def parse_update_dry_run(out):
  """From the plugin_update.py -n output: (local only, remote only) per
  Python variant, and whether it failed."""
  counts = [(int(a), int(b)) for a, b in re.findall(r'(\d+) local only, (\d+) remote only', out)]
  failed = 'UPDATE FAILED' in out
  return counts, failed


def build_dev(ssh, name, dry, assume_yes):
  heading("Dev: plugin_update.py %s -n" % name)
  code, out = remote(ssh, 'cd %s && python3 plugin_update.py %s -n </dev/null' % (PLUGINS_PATH, name))
  counts, failed = parse_update_dry_run(out)
  if failed or code != 0:
    hint = ""
    if 'Permission denied' in out:
      hint = "\nThe server could not fetch from git: agent forwarding (-A) did not get the key through."
    raise Stop("the dry run of the dev build failed" + hint + tail(out, code))
  if not counts:
    raise Stop("could not read the dry run (no 'N local only, M remote only' line)" + tail(out, code))
  if any(local for local, _ in counts):
    raise Stop("the server's clone has commits the remote does not (see above). That needs a "
               "decision (merge or reset): run plugin_update.py %s on the server by hand." % name)
  if not any(remote_only for _, remote_only in counts):
    print("The dev already has everything that is pushed: no build needed.")
    return False
  if dry:
    print("(dry run: the dev is not built)")
    return False
  if not ask("Build the dev now (dev users get it straight away)?", True, assume_yes):
    print("Dev not built.")
    return False
  heading("Dev: plugin_update.py %s" % name)
  # every question is a yes here: the dry run showed no local commits, so
  # none of them is the merge/reset question
  code, out = remote(ssh, 'cd %s && yes y | python3 plugin_update.py %s 2>&1 | grep -v "^Compiling\\|^Listing"'
                     % (PLUGINS_PATH, name), timeout=900)
  if 'UPDATE FAILED' in out or code != 0:
    raise Stop("the dev build failed" + tail(out, code))
  return True


def dev_release(ssh, name):
  code, out = remote(ssh, 'cat %s/1.5-dev/plugin-%s/release' % (PLUGINS_PATH, name), show=False, timeout=60)
  return out.strip() if code == 0 else "?"


# --- 4. how far up -----------------------------------------------------------

def check_channel(ssh, name, channel):
  """promote.py -n for one channel: ('ok' | 'unchecked' | 'there' | 'refused'
  | 'error', detail). 'unchecked': the channel has no API list, so promote.py
  would copy without knowing whether the plugin works there."""
  code, out = remote(ssh, 'cd %s && python3 promote.py %s %s -n </dev/null' % (PLUGINS_PATH, name, channel),
                     show=False, timeout=300)
  lines = [l.strip() for l in out.splitlines() if l.strip()]
  refused = [l for l in lines if l.startswith('REFUSED')]
  if refused:
    return 'refused', refused[0]
  if 'already there' in out:
    return 'there', next(l for l in lines if 'already there' in l)
  if code != 0:
    return 'error', "\n".join(lines[-5:]) or "exit code %d" % code
  if 'no API list' in out:
    return 'unchecked', ("no API list for %s: run publish_plugin_api.py %s on the server"
                         % (channel, CHANNEL_TAGS.get(channel, channel)))
  ok = [l for l in lines if l.startswith('OK:')]
  warnings = [l for l in lines if l.startswith('WARNING') and 'min_revision' not in l]
  return 'ok', "; ".join(ok + warnings) or "no API list to check against"


def targets(ssh, name):
  """The channels this module may go to, lowest first: promote.py --targets
  on the server (ONLY_ON there restricts some modules, e.g. RODFolder to
  ac7); the normal chain if the server's promote.py is older."""
  code, out = remote(ssh, 'cd %s && python3 promote.py %s --targets </dev/null' % (PLUGINS_PATH, name),
                     show=False, timeout=60)
  words = out.split()
  if code != 0 or not words or not all(re.fullmatch(r'[a-z0-9]+', w) for w in words):
    return list(CHAIN)
  if words != CHAIN:
    print("%s may go only to: %s (ONLY_ON on the server)" % (name, ", ".join(words)))
  return words


def check_chain(ssh, name, chain_list):
  heading("How far up: promote.py %s <channel> -n" % name)
  result = {}
  for ch in chain_list:
    state, detail = check_channel(ssh, name, ch)
    result[ch] = (state, detail)
    label = {'ok': 'can go', 'unchecked': 'UNCHECKED', 'there': 'already there',
             'refused': 'REFUSED', 'error': 'ERROR'}[state]
    print("  %-8s %-14s %s" % (ch, label, detail))
  return result


# --- 5. promote ------------------------------------------------------------------

def promote(ssh, name, chain, to, dry, assume_yes):
  todo, unchecked = [], []
  for ch in chain:
    state, _ = chain[ch]
    if state == 'refused' or state == 'error':
      raise Stop("%s is not possible (see the table); nothing promoted" % ch)
    if state in ('ok', 'unchecked'):
      todo.append(ch)
    if state == 'unchecked':
      unchecked.append(ch)
    if ch == to:
      break
  if unchecked:
    # only reached with an explicit --to: the automatic reach stops before
    print("WARNING: no API check possible for %s; promoting anyway because --to %s was given."
          % (", ".join(unchecked), to))
  if not todo:
    print("Everything up to %s already has this build." % to)
    return []
  heading("Promote: %s" % ", ".join(todo))
  if dry:
    print("(dry run: nothing promoted)")
    return []
  if 'release' in todo:
    print("Note: release reaches everybody.")
  if not ask("Promote %s to %s?" % (name, ", ".join(todo)), False, assume_yes):
    print("Nothing promoted.")
    return []
  done = []
  for ch in todo:
    code, out = remote(ssh, 'cd %s && python3 promote.py %s %s -y </dev/null' % (PLUGINS_PATH, name, ch))
    if code != 0 or 'REFUSED' in out:
      raise Stop("promoting to %s failed; promoted so far: %s%s"
                 % (ch, ", ".join(done) or "nothing", tail(out, code)))
    done.append(ch)
  return done


# --- main ----------------------------------------------------------------------

def main(argv=None):
  p = argparse.ArgumentParser(description="Release an Olex2 plugin: dev build, API check, promote.")
  p.add_argument('plugin', help="StructureChecking or plugin-StructureChecking")
  p.add_argument('--to', metavar='CHANNEL',
                 help="promote up to this channel without asking which: none, alpha, beta, release, "
                      "or a side channel like ac7 (still asks before changing anything unless -y)")
  p.add_argument('-n', '--dry-run', action='store_true', help="only look, change nothing")
  p.add_argument('-y', '--yes', action='store_true', help="do not ask before building and promoting (pushing is always asked)")
  p.add_argument('--no-build', action='store_true', help="skip the dev build, only check and promote the current dev")
  p.add_argument('--repo', help="the plugin's git repository (default: found by name)")
  a = p.parse_args(argv)

  name = a.plugin[len('plugin-'):] if a.plugin.startswith('plugin-') else a.plugin
  if not re.fullmatch(r'[A-Za-z0-9_]+', name):
    print("Not a plugin name: %s" % a.plugin)
    return 2
  try:
    check_local(find_repo(name, a.repo), a.dry_run, a.yes)
    ssh = check_login()
    built = False
    if not a.no_build:
      built = build_dev(ssh, name, a.dry_run, a.yes)
    rel = dev_release(ssh, name)
    print("Dev release of %s: %s" % (name, rel))
    if a.dry_run and not a.no_build:
      print("(the checks below are for the dev as it is now, before any build)")
    chain_list = targets(ssh, name)
    if a.to and a.to != 'none' and a.to not in chain_list:
      raise Stop("%s cannot go to %s; it may go to: %s" % (name, a.to, ", ".join(chain_list)))
    chain = check_chain(ssh, name, chain_list)
    if a.to:
      to = a.to
    else:
      # how far the unbroken run of checked, possible channels goes;
      # an unchecked channel (no API list) stops it
      reach = 'none'
      for ch in chain_list:
        if chain[ch][0] not in ('ok', 'there'):
          break
        reach = ch
      print("Compatible up to: %s" % reach)
      if reach == 'none' or a.dry_run:
        to = 'none'
      else:
        options = ['none'] + chain_list[:chain_list.index(reach) + 1]
        to = choose("Promote up to", options, 'alpha' if 'alpha' in options else 'none')
    done = [] if to == 'none' else promote(ssh, name, chain, to, a.dry_run, a.yes)
    heading("Done")
    print("plugin-%s: dev %s%s; promoted: %s"
          % (name, rel, " (just built)" if built else "", ", ".join(done) or "nothing"))
    return 0
  except Stop as err:
    print("\nSTOPPED: %s" % err)
    return 1
  except KeyboardInterrupt:
    print("\nInterrupted.")
    return 1


if __name__ == '__main__':
  sys.exit(main())
