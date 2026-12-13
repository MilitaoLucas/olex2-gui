"""Core Python API of an Olex2 build, and what a plugin uses of it.

  python olex2_api.py make <olex2 root> [-o api.txt]
      List the names the core ships (run by the build, published next to
      update/version.txt).
  python olex2_api.py check <plugin dir> <api.txt or URL>
      List the core names the plugin uses that the given build lacks.
      Exit 1 if any are missing.

api.txt has one name per line, sorted:
  mod:References                 a core module (importable name)
  mod:References:load_bib        a top-level name in it
  mod:gui.theme:Theme.apply      a method of a class in it
  OV:GetParam                    a method of OV (OlexFunctions + bases)
  spy:gui.tools.make_disorder_quicktools
                                 a spy function or macro the core registers
The first line is '# revision N' when version.txt is found.

Only the Python side is covered.  olx.* functions live in the C++ core
and cannot be listed from the source tree.

spy names: 'make' records every registerFunction(f, ..., 'namespace') and
registerMacro(f, ...) in the core whose function and namespace can be read
from the source (literal namespace; f a name or attribute).  'check' finds
'spy.a.b' in the plugin's .htm, .xld, .txt and .py files and reports those
the build lacks.  A namespace counts as core when its first part is used by
the core (spy.gui.anything, but not spy.sc.* or spy.reportplus.*).  Not
reported: names the plugin registers itself or under its own namespaces,
and lines marked 'api-optional'.  An api.txt without spy: lines (made before
this check) skips the spy part with a note.

Modules the build does not have: an import that is neither the plugin's own,
nor in the core, nor from Python, the bundled packages (EXTERNAL), the C++
core or another plugin (a 'plugin-X' folder beside this one) is reported as
missing.  So a plugin that needs a whole core module the build lacks is not
passed by mistake.  A package that Olex2 does bundle but that is reported
belongs in EXTERNAL.  Needed modules of other plugins are printed as a note;
promote.py checks that the target channel has them.

Limits of 'check': it sees static uses only (imports, from-imports,
module.attr, package.module.attr, OV.attr).  Uses inside try/except ImportError or after a
hasattr() test are still reported; mark such lines with '# api-optional'
to skip them.
"""
import ast
import os
import re
import sys

# where initpy puts core code on sys.path (initpy.py, initpy_funcs.py)
ROOTS = ['util/pyUtil', 'util/pyUtil/PyToolLib',
         'util/pyUtil/PyToolLib/FileReaders']
# folders under util/pyUtil that are not core code
SKIP_DIRS = {'PluginLib', 'plugins', 'regression', '__pycache__', 'misc'}
OV_CLASSES = ('olexFunctions', 'OlexFunctions')
# importable in Olex2 without being a file in ROOTS: the C++ core, the module
# folders the core adds to sys.path, cctbx, and the packages shipped with it
EXTERNAL = {
  'olex', 'olx', 'olexex', 'olex_core', 'olex_gui', 'olex_fs', 'olex_xgrid',
  'OlexVFS', 'cctbx_olex_adapter', 'cctbx_controller', 'olex2_refinement',
  'boost', 'boost_adaptbx', 'boost_adaptbx_boost', 'cctbx', 'chiltbx',
  'cma_es', 'fable', 'fftw3tbx', 'gltbx', 'iotbx', 'libtbx', 'mmtbx', 'omptbx',
  'rstbx', 'scitbx', 'smtbx', 'spotfinder', 'tbxx', 'wxtbx', 'fast_linalg',
  'numpy', 'scipy', 'PIL', 'matplotlib', 'wx', 'win32api', 'win32con',
  'win32gui', 'win32com', 'pywintypes', 'winreg', '_winreg', 'msvcrt',
  'requests', 'six', 'pip', 'setuptools', 'pkg_resources',
  # core files outside ROOTS that every channel has
  'PluginTools', 'OlexPlaton', 'refinement',
  # packages a plugin ships or installs itself
  'pdfminer', 'docx', 'mailmerge', 'olefile', 'pandas', 'pygal', 'imageio',
  'markitdown', 'spire', 'amd', 'pygments', 'resvg_py', 'future', 'gd', 'httplib2',
  'RPP',   # report renderer ReportPlus can use when it is there
  'google', 'google_auth_oauthlib', 'googleapiclient', 'apiclient', 'oauth2client',
  # Python 2 names in old fallback branches
  'HTMLParser', 'StringIO', 'ConfigParser', 'urllib2', 'urlparse', 'httplib',
  'cookielib', 'cPickle', 'Queue', 'Tkinter', '__builtin__',
}


def _stdlib():
  """Top-level module names of Python itself."""
  import sysconfig
  names = set(sys.builtin_module_names) | {'__future__'}
  names.update(getattr(sys, 'stdlib_module_names', ()))   # Python 3.10+
  lib = sysconfig.get_paths()['stdlib']
  for d in (lib, os.path.join(lib, 'lib-dynload'),
            os.path.join(os.path.dirname(lib), 'DLLs')):
    if os.path.isdir(d):
      names.update(fn.split('.')[0] for fn in os.listdir(d)
                   if fn != 'site-packages')
  return names


def _module_files(folder):
  """Names importable from a plugin folder."""
  out = set()
  for fn in os.listdir(folder):
    if fn.endswith('.py'):
      out.add(fn[:-3])
    elif os.path.exists(os.path.join(folder, fn, '__init__.py')):
      out.add(fn)
  return out


def sibling_modules(plugin_dir):
  """{module: plugin folder} of the other plugins beside this one."""
  plugin_dir = os.path.abspath(plugin_dir)
  root, out = os.path.dirname(plugin_dir), {}
  for d in sorted(os.listdir(root)):
    p = os.path.join(root, d)
    # 'plugin-X.before-promote' and the like are copies
    if d.startswith('plugin-') and '.' not in d and os.path.isdir(p) \
        and d != os.path.basename(plugin_dir):
      for m in _module_files(p):
        out.setdefault(m, d)
  return out


def _is_ident_path(rel):
  return all(p.isidentifier() for p in rel.split('.'))


def iter_core_modules(olex2_root):
  """Yield (module name, file path) for core modules on all ROOTS."""
  seen = set()
  roots = [os.path.normpath(os.path.join(olex2_root, r)) for r in ROOTS]
  for root in roots:
    for dp, dns, fns in os.walk(root):
      rel_dir = os.path.relpath(dp, root)
      # a nested ROOT is handled on its own pass
      dns[:] = [d for d in dns if d not in SKIP_DIRS
                and os.path.normpath(os.path.join(dp, d)) not in roots
                and d.isidentifier()]
      if rel_dir != '.' and not os.path.exists(os.path.join(dp, '__init__.py')):
        dns[:] = []
        continue
      pkg = '' if rel_dir == '.' else rel_dir.replace(os.sep, '.')
      for fn in fns:
        if not fn.endswith('.py'):
          continue
        stem = fn[:-3]
        if stem == '__init__':
          name = pkg
        else:
          name = (pkg + '.' + stem) if pkg else stem
        if not name or not _is_ident_path(name) or name in seen:
          continue
        seen.add(name)
        yield name, os.path.join(dp, fn)


_parse_failed = set()


def _parse(path):
  import warnings
  try:
    with open(path, 'rb') as f, warnings.catch_warnings():
      # old '\d'-style escapes in strings are not our business here
      warnings.simplefilter('ignore', SyntaxWarning)
      return ast.parse(f.read(), path)
  except (SyntaxError, ValueError) as e:
    if path in _parse_failed:
      return None
    _parse_failed.add(path)
    print("skipped (does not parse): %s: %s" % (path, e), file=sys.stderr)
    return None


def module_names(tree):
  """Top-level names and class methods: ({name}, {class: ({methods}, [bases])})"""
  names, classes = set(), {}
  def add_target(t):
    if isinstance(t, ast.Name):
      names.add(t.id)
    elif isinstance(t, (ast.Tuple, ast.List)):
      for e in t.elts:
        add_target(e)
  def visit(body):
    for node in body:
      if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        names.add(node.name)
      elif isinstance(node, ast.ClassDef):
        names.add(node.name)
        meths = set()
        def class_defs(body):
          # methods, also those defined under if/try in the class body
          for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
              meths.add(n.name)
            elif isinstance(n, (ast.If, ast.Try)):
              class_defs(n.body)
              class_defs(getattr(n, 'orelse', []))
              for h in getattr(n, 'handlers', []):
                class_defs(h.body)
        class_defs(node.body)
        # class attributes and instance attributes (self.x = ... in methods)
        for n in node.body:
          if isinstance(n, ast.Assign):
            meths.update(t.id for t in n.targets if isinstance(t, ast.Name))
        for n in ast.walk(node):
          if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) \
              and isinstance(n.value, ast.Name) and n.value.id == 'self':
            meths.add(n.attr)
        bases = [ast.unparse(b) if hasattr(ast, 'unparse') else
                 getattr(b, 'id', getattr(b, 'attr', '')) for b in node.bases]
        classes[node.name] = (meths, bases)
      elif isinstance(node, ast.Assign):
        for t in node.targets:
          add_target(t)
      elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        add_target(node.target)
      elif isinstance(node, ast.Import):
        for a in node.names:
          names.add((a.asname or a.name).split('.')[0])
      elif isinstance(node, ast.ImportFrom):
        for a in node.names:
          if a.name != '*':
            names.add(a.asname or a.name)
      elif isinstance(node, (ast.If, ast.Try)):
        # names defined conditionally (try: import x / except: x = None)
        visit(node.body)
        visit(getattr(node, 'orelse', []))
        for h in getattr(node, 'handlers', []):
          visit(h.body)
        visit(getattr(node, 'finalbody', []))
  visit(tree.body)
  return names, classes


REGISTER_CALLS = ('registerFunction', 'registerMacro')


def spy_registrations(tree):
  """({spy name}, [unresolved line numbers]) for registerFunction /
  registerMacro calls in a parsed file."""
  names, unresolved = set(), []
  for node in ast.walk(tree):
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in REGISTER_CALLS and node.args):
      continue
    f = node.args[0]
    # a wrapper such as _needs_smtbx(f) keeps the name of f
    while isinstance(f, ast.Call) and f.args:
      f = f.args[0]
    if isinstance(f, ast.Name):
      fname = f.id
    elif isinstance(f, ast.Attribute):
      fname = f.attr
    else:
      unresolved.append(node.lineno)
      continue
    ns = ''
    if node.func.attr == 'registerFunction':
      ns_node = node.args[2] if len(node.args) > 2 else None
      for k in node.keywords:
        if k.arg == 'namespace':
          ns_node = k.value
      if ns_node is not None:
        if isinstance(ns_node, ast.Constant) and isinstance(ns_node.value, str):
          ns = ns_node.value
        else:
          unresolved.append(node.lineno)
          continue
    names.add((ns + '.' + fname) if ns else fname)
  return names, unresolved


def core_spy_names(olex2_root):
  """spy names registered anywhere in the core's util/pyUtil (also in
  folders that are not on the module ROOTS, e.g. CctbxLib)."""
  base = os.path.join(olex2_root, 'util', 'pyUtil')
  names = set()
  for dp, dns, fns in os.walk(base):
    dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith('.')]
    for fn in fns:
      if not fn.endswith('.py'):
        continue
      path = os.path.join(dp, fn)
      tree = _parse(path)
      if tree is None:
        continue
      spy, unresolved = spy_registrations(tree)
      names.update(spy)
      if unresolved:
        print("spy names not readable: %s line %s"
              % (os.path.relpath(path, olex2_root),
                 ', '.join(map(str, unresolved))), file=sys.stderr)
  return names


def read_revision(olex2_root):
  try:
    with open(os.path.join(olex2_root, 'version.txt')) as f:
      return int(f.read().split()[-1])
  except (OSError, ValueError, IndexError):
    return None


def make_api(olex2_root):
  lines = set()
  all_classes = {}  # simple class name -> (methods, bases); for OV bases
  for mod, path in iter_core_modules(olex2_root):
    tree = _parse(path)
    if tree is None:
      continue
    lines.add('mod:' + mod)
    names, classes = module_names(tree)
    for n in names:
      lines.add('mod:%s:%s' % (mod, n))
    for c, (meths, bases) in classes.items():
      for m in meths:
        lines.add('mod:%s:%s.%s' % (mod, c, m))
      all_classes.setdefault(c, (meths, bases))
  lines.update('spy:' + n for n in core_spy_names(olex2_root))
  # OV = OlexFunctions(): its methods plus those of its core bases
  todo, done = [OV_CLASSES[1]], set()
  while todo:
    c = todo.pop()
    if c in done or c not in all_classes:
      continue
    done.add(c)
    meths, bases = all_classes[c]
    for m in meths:
      lines.add('OV:' + m)
    todo.extend(b.split('.')[-1] for b in bases)
  out = sorted(lines)
  rev = read_revision(olex2_root)
  if rev:
    out.insert(0, '# revision %d' % rev)
  return out


def load_api(src):
  if src.startswith('http://') or src.startswith('https://'):
    import urllib.request
    with urllib.request.urlopen(src, timeout=30) as r:
      text = r.read().decode('utf-8')
  else:
    with open(src, encoding='utf-8') as f:
      text = f.read()
  rev, names = None, set()
  for line in text.splitlines():
    line = line.strip()
    if line.startswith('# revision'):
      rev = int(line.split()[-1])
    elif line and not line.startswith('#'):
      names.add(line)
  return rev, names


def plugin_uses(plugin_dir, core_modules, others=None):
  """{required api line: [file:line, ...]} for the plugin's static uses of
  core modules and OV.  An import of unknown origin counts as a core module
  (see EXTERNAL).  others: filled with {(plugin folder, module): [where]} for
  modules of other plugins."""
  uses = {}
  outside = EXTERNAL | _stdlib()
  siblings = sibling_modules(plugin_dir)
  core_tops = {m.split('.')[0] for m in core_modules}
  # 'import palette' after adding gui/theme to sys.path
  core_leaves = {m.rsplit('.', 1)[-1] for m in core_modules}
  def add(key, where):
    uses.setdefault(key, []).append(where)
  own = set()  # the plugin's own module names win over core ones
  for dp, dns, fns in os.walk(plugin_dir):
    dns[:] = [d for d in dns if not d.startswith('.') and d != '__pycache__']
    own.update(fn[:-3] for fn in fns if fn.endswith('.py'))
    own.update(dns)
  for dp, dns, fns in os.walk(plugin_dir):
    # tests run outside Olex2 with stand-ins; they are not shipped behaviour
    dns[:] = [d for d in dns if not d.startswith('.')
              and d not in ('__pycache__', 'tests', 'test')]
    for fn in fns:
      if not fn.endswith('.py') or fn.startswith('test_') \
          or fn.endswith('_test.py') or fn == 'conftest.py':
        continue
      path = os.path.join(dp, fn)
      tree = _parse(path)
      if tree is None:
        continue
      with open(path, 'rb') as f:
        src_lines = f.read().decode('utf-8', 'replace').splitlines()
      rel = os.path.relpath(path, plugin_dir)
      # imports inside 'try: ... except ImportError/Exception' are guarded
      guarded = set()
      for t in ast.walk(tree):
        if isinstance(t, ast.Try) and any(
            h.type is None or any(
              getattr(x, 'id', '') in ('ImportError', 'ModuleNotFoundError',
                                       'Exception', 'AttributeError')
              for x in (h.type.elts if isinstance(h.type, ast.Tuple)
                        else [h.type]))
            for h in t.handlers):
          for b in t.body:
            for n in ast.walk(b):
              if isinstance(n, (ast.Import, ast.ImportFrom)):
                guarded.add(id(n))
      def optional(node):
        if id(node) in guarded:
          return True
        ln = getattr(node, 'lineno', 0)
        return 0 < ln <= len(src_lines) and '# api-optional' in src_lines[ln - 1]
      def is_core(mod):
        return (mod in core_modules and mod.split('.')[0] not in own)
      def unknown(mod, where):
        """An import from outside the core: note another plugin's module, and
        report what nobody is known to provide."""
        top = mod.split('.')[0]
        if top in own or top in outside or top in core_leaves:
          return
        if top in siblings:
          if others is not None:
            others.setdefault((siblings[top], top), []).append(where)
        else:
          add('mod:' + mod, where)
      alias = {}  # local name -> core module
      # a module that makes its own OV (a stand-in) is not using the core OV
      own_ov = any(isinstance(n, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id == 'OV' for t in n.targets)
        for n in ast.walk(tree))
      for node in ast.walk(tree):
        if optional(node):
          continue
        where = '%s:%s' % (rel, getattr(node, 'lineno', '?'))
        if isinstance(node, ast.Import):
          for a in node.names:
            if is_core(a.name):
              add('mod:' + a.name, where)
              # 'import gui.cif' binds 'gui'
              name = a.asname or a.name.split('.')[0]
              alias[name] = a.name if a.asname else name
            elif a.name.split('.')[0] in core_modules and \
                a.name.split('.')[0] not in own:
              add('mod:' + a.name, where)  # core package, missing submodule
            else:
              unknown(a.name, where)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
          if not is_core(node.module):
            top = node.module.split('.')[0]
            if top in core_tops and top not in own:
              add('mod:' + node.module, where)  # core package, missing submodule
            else:
              unknown(node.module, where)
            continue
          add('mod:' + node.module, where)
          for a in node.names:
            if a.name == '*':
              continue
            sub = node.module + '.' + a.name
            if sub in core_modules:
              add('mod:' + sub, where)
              alias[a.asname or a.name] = sub
            else:
              add('mod:%s:%s' % (node.module, a.name), where)
              if node.module == OV_CLASSES[0] and a.name == 'OV':
                alias[a.asname or 'OV'] = '__OV__'
      for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute) \
            and not optional(node):
          # gui.cif.f: the modules in front, then one name
          parts, n = [], node.value
          while isinstance(n, ast.Attribute):
            parts.insert(0, n.attr)
            n = n.value
          if isinstance(n, ast.Name) and alias.get(n.id, '__OV__') != '__OV__':
            mod = '.'.join([alias[n.id]] + parts)
            if mod in core_modules and mod + '.' + node.attr not in core_modules:
              add('mod:%s:%s' % (mod, node.attr), '%s:%s' % (rel, node.lineno))
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
            and not optional(node):
          tgt = alias.get(node.value.id)
          if node.value.id == 'OV' and tgt is None and not own_ov:
            tgt = '__OV__'
          if tgt is None:
            continue
          where = '%s:%s' % (rel, node.lineno)
          if tgt == '__OV__':
            add('OV:' + node.attr, where)
          elif tgt + '.' + node.attr not in core_modules:
            add('mod:%s:%s' % (tgt, node.attr), where)
  return uses


SPY_RE = re.compile(r'\bspy\.([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)')
SPY_EXT = ('.htm', '.html', '.xld', '.txt', '.py')


def _spy_root(name):
  """First part of the namespace; '' for a top-level name."""
  return name.split('.', 1)[0] if '.' in name else ''


def _spy_prefixes(names):
  """Every namespace in names: 'gui', 'gui.tools' for 'gui.tools.f'."""
  out = set()
  for n in names:
    parts = n.split('.')[:-1]
    out.update('.'.join(parts[:i]) for i in range(1, len(parts) + 1))
  return out


def _spy_mentions(path, text):
  """(line, name) for 'spy.name' in a file.  In .py files only string
  literals count (not comments, not docstrings)."""
  if not path.endswith('.py'):
    for i, line in enumerate(text.splitlines(), 1):
      if 'spy.' in line:
        for m in SPY_RE.finditer(line):
          if not line.startswith('.*', m.end()):   # 'spy.sc.*' names a namespace
            yield i, m.group(1)
    return
  tree = _parse(path)
  if tree is None:
    return
  docs = set()
  for node in ast.walk(tree):
    if (isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                          ast.AsyncFunctionDef)) and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)):
      docs.add(id(node.body[0].value))
  for node in ast.walk(tree):
    if (isinstance(node, ast.Constant) and isinstance(node.value, str)
        and id(node) not in docs and 'spy.' in node.value):
      for m in SPY_RE.finditer(node.value):
        if node.value.startswith('.*', m.end()):
          continue
        # line of the match inside a multi-line string
        yield node.lineno + node.value.count(chr(10), 0, m.start()), m.group(1)


def plugin_spy_uses(plugin_dir, core_spy):
  """{'spy:name': [file:line, ...]} for spy calls in the plugin that fall
  in a core namespace and are not registered by the plugin itself.
  Olex2 looks spy names up ignoring case, so all comparisons do too."""
  core = {n.lower() for n in core_spy}
  # a namespace new in a later core (gui.disorder) still has a core root
  core_roots = {_spy_root(n) for n in core}
  files, own = [], set()
  for dp, dns, fns in os.walk(plugin_dir):
    dns[:] = [d for d in dns if not d.startswith('.')
              and d not in ('__pycache__', 'tests', 'test')]
    for fn in fns:
      if not fn.lower().endswith(SPY_EXT):
        continue
      path = os.path.join(dp, fn)
      files.append(path)
      if fn.endswith('.py'):
        tree = _parse(path)
        if tree is not None:
          own.update(n.lower() for n in spy_registrations(tree)[0])
  own_ns = {n.rsplit('.', 1)[0] for n in own if '.' in n}
  # the plugin's own roots, unless the core uses them too (gui)
  own_roots = {_spy_root(n) for n in own} - core_roots
  # 'spy.gui.theme' in a comment names a namespace, not a function
  namespaces = _spy_prefixes(core) | _spy_prefixes(own)
  # plugins register under self.p_name / NAMESPACE = the folder name
  me = os.path.basename(os.path.normpath(plugin_dir))
  me = me[len('plugin-'):] if me.startswith('plugin-') else me
  if me.lower() not in core_roots:
    own_roots.add(me.lower())
    namespaces.add(me.lower())
  uses = {}
  for path in files:
    fn = os.path.basename(path)
    if fn.endswith('.py') and (fn.startswith('test_') or fn.endswith('_test.py')
                               or fn == 'conftest.py'):
      continue
    with open(path, 'rb') as f:
      text = f.read().decode('utf-8', 'replace')
    rel = os.path.relpath(path, plugin_dir)
    src_lines = text.splitlines()
    for i, name in _spy_mentions(path, text):
      if 0 < i <= len(src_lines) and 'api-optional' in src_lines[i - 1]:
        continue
      low = name.lower()
      ns = low.rsplit('.', 1)[0] if '.' in low else ''
      r = _spy_root(low)
      if (low in own or low in namespaces or ns in own_ns
          or r in own_roots or r not in core_roots):
        continue
      uses.setdefault('spy:' + name, []).append('%s:%d' % (rel, i))
  return uses


def check(plugin_dir, api_src):
  rev, api = load_api(api_src)
  core_modules = {l[4:] for l in api if l.startswith('mod:') and l.count(':') == 1}
  others = {}
  uses = plugin_uses(plugin_dir, core_modules, others)
  for (plugin, mod), where in sorted(others.items()):
    print("note: uses %s of %s (%s)" % (mod, plugin, where[0]))
  core_spy = {l[4:] for l in api if l.startswith('spy:')}
  if core_spy:
    uses.update(plugin_spy_uses(plugin_dir, core_spy))
  else:
    print("note: %s has no spy: names (made before the spy check); "
          "spy calls not checked" % api_src)
  api_spy = {l.lower() for l in api if l.startswith('spy:')}
  missing = sorted(k for k in uses if k not in api and not (
    k.startswith('spy:') and k.lower() in api_spy))
  label = 'revision %s' % rev if rev else api_src
  if not missing:
    print("OK: all %d core names used by %s exist in %s"
          % (len(uses), os.path.basename(os.path.normpath(plugin_dir)), label))
    return True
  print("MISSING in %s (%d of %d used):" % (label, len(missing), len(uses)))
  for k in missing:
    w = uses[k]
    print("  %-50s %s%s" % (k, ', '.join(w[:3]), ' ...' if len(w) > 3 else ''))
  return False


if __name__ == '__main__':
  a = sys.argv[1:]
  if len(a) >= 2 and a[0] == 'make':
    lines = make_api(a[1])
    out = a[a.index('-o') + 1] if '-o' in a else None
    text = '\n'.join(lines) + '\n'
    if out:
      with open(out, 'w', encoding='utf-8') as f:
        f.write(text)
      print("%d names written to %s" % (len(lines), out))
    else:
      sys.stdout.write(text)
  elif len(a) == 3 and a[0] == 'check':
    sys.exit(0 if check(a[1], a[2]) else 1)
  else:
    print(__doc__)
    sys.exit(2)
