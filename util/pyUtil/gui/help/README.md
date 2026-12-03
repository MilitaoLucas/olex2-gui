# Olex2 help (the 'i' buttons)

Set up 2026-10-01; replaces the startup walk over all `.md` files, the
`DataDir()/all_help_d.pickle` cache and `help.zip` / `HELP_EN.htm`.

## Writing help

- Help lives in files named **`*.help.md`** -- next to the code they
  describe (e.g. `gui/moiety/moiety.help.md`) or in the central tree
  `gui/help/gui/EN/<tab>/`. Plain `.md` files (READMEs, notes) are never help.
- Each top-level heading is one entry. Its **ID** is the heading in upper
  case with spaces as underscores: `# Moiety Formula` -> `MOIETY_FORMULA`.
  Sub-headings (`##`) belong to the entry.
- The 'i' button of tool `h3-xyz` shows entry `XYZ`; any other button:
  `$spy.MakeHoverButton('btn-info@Name',"spy.make_help_box -name='Name' -popout='False'")`
  shows `NAME` (`-` -> `_`).
- **Drafts:** an entry written by Claude from the code carries the line
  `*Draft by Claude, written from the code - not yet reviewed.*` right under
  its heading. The help box then shows a (translated) draft note, other
  languages show the English draft, and `help_index.py <BaseDir> --check`
  lists all drafts. To approve an entry, delete the line.
- **IDs must be unique** across all help files -- the build reports
  duplicates (the later file wins). `# Moiety` already exists (Sorting),
  hence `# Moiety Formula`.
- **Images** sit next to the help file (e.g. an `images/` folder beside it)
  and are referenced relatively: `![0.5 caption](images/x.png)` -- the
  optional leading number is the width as a fraction of the help box.
  Fallback: `gui/help/images/`.
- **Inline code is a command**: `` `refine 4` `` becomes a button that runs
  it (sized to its text). Don't use inline code for anything else -- CIF
  items, values, paths: use bold or italics.
- **Plugins**: tool names are often generic (Settings, Collections). Pass
  the plugin's scope to the 'i' button (`scope=reportplus` in the
  `tool-h3` / `tool-row-help` include) and the help is looked up as
  `REPORTPLUS_<NAME>` first, then `<NAME>`. Write the headings with the
  prefix: `# ReportPlus Settings 1`.
- Hyphens in a button's name become `_` in the lookup, but a heading keeps
  them: write `# ReportPlus Image` for `help_ext=ReportPlus-Image`.
- Text before the first heading (YAML front matter, `[comment]: < ... >`) is
  ignored. A heading ending in `-target` (e.g. `# start-target`) is raw
  text, not markdown (old format, still used).

- **Website and help box from one file.** The OlexSys website shows help
  entries on its pages (`{{% olexhelp "MOIETY_FORMULA" %}}`, see below), so
  write in plain markdown. Text for only one of the two goes between marker
  lines, each on a line of its own with blank lines around it (they are
  empty link definitions, invisible in any markdown viewer):

      [web]: <>

      Website only: where the tool is, longer explanations, links to
      other website pages (/olex2/docs/...), boxes such as
      > [!NOTE]
      > ...

      [/web]: <>

      [olex2]: <>

      Help box only, e.g. text with DataDir() or "this tab".

      [/olex2]: <>

  Right under the heading, a location line gives the website byline
  ("In Olex2: Work › Toolbox Work › Finishing"); the help box ignores it:

      [location]: < Work / Toolbox Work / Finishing >

  **Screenshots** for the website need no markdown: put them in a
  `_screenshots/` folder next to the help file, named after the entry in
  lower case -- `moiety_formula_light.png` and `moiety_formula_dark.png`
  (shown with the website's light / dark theme), or `moiety_formula.png` for
  both (.png, .jpg, .webp). The export finds them and the page shows them
  under the byline. They are for the website only and are versioned there (the
  export copies them into the website's git): never svn add them.

  Website-only text is not part of the translation fingerprint: adding or
  changing it does not make translations out of date. Website shortcodes
  (`{{< term >}}` etc.) do not work in help files; use **bold** and
  inline code (shown as `>> command` on the website).

- **Generated, numbered rows** (e.g. ReportPlus additional items,
  `help_ext=...Images_%(n)s`): one entry without the number covers them --
  `..._IMAGES_3` falls back to `..._IMAGES`.
- **Legacy help files**: help written before this convention in plain
  `.md` files (AC7, ACED, FragmentDB, NoSpherA2, DrawPlus, SISYPHOS, ...) is
  listed in `LEGACY_HELP_FILES` in `help_index.py` and compiled like
  `*.help.md`. Rename a file to `*.help.md` and drop it from the list.
- **Which buttons have no help?**
  `python util/pyUtil/gui/help/help_index.py <BaseDir> --check` lists every
  'i' button in `etc/gui` and `util/pyUtil` (incl. plugin snippets) whose
  help ID has no entry, by GUI file.

## Translations

- **Core help:** same file name in a language folder, `gui/help/gui/DE/...`,
  `gui/moiety/DE/moiety.help.md`. **Plugins:** next to the English file,
  `plugin.DE.help.md` (a `DE/` folder works too). Codes: DE FR ES RU EL JA
  ZH AR PT. `#` headings stay English (they are the IDs).
- **Up to date?** Each translated entry has, right under its heading,
  `[comment]: < en-fp: 1a2b3c4d >` -- the fingerprint of the English entry
  it was made from. When the English changes, Olex2 shows the translation
  with a note that the English has changed.
  - `help_index.py <BaseDir> --status=DE` lists out-of-date, unstamped and
    untranslated entries;
  - `help_index.py <BaseDir> --stamp=DE` adds the line to new translations;
    after bringing a translation up to date, `--stamp=DE --force`.
- **Drafts are not translated:** other languages show the English draft.
- **Plugin GUI text:** a plugin ships `<plugin>.lang.tsv` in its folder, in
  the layout of `dictionary.txt` (header row `OlexID<TAB>English<TAB>German...`,
  an encoding row, then one row per string). `gui.lang` adds it to the
  translation table (dictionary.txt wins), also for tab/header images.

## How it is built and loaded

| | |
|---|---|
| `help_index.py` | compiler: `*.help.md` -> `help_index.json` (plain Python) |
| `help_index.json` | the compiled help, shipped with Olex2 |
| `__init__.py` | `GetHelp`: lookup, help box |
| `test_help_index.py` | tests: `python -m unittest test_help_index` (here) |

- **Release:** `util/scripts/unleash_olex2.py` runs
  `python help_index.py <working copy>` before gathering files and ships
  `help_index.json` (svn property `olex-update`). `help.zip` is no longer
  built or shipped.
- **Startup:** nothing is read. The index is loaded on the **first** 'i'
  click (a few ms).
- **Plugins / modules** (`util/pyUtil/PluginLib`, `DataDir()/modules`):
  their `*.help.md` are compiled on that first click if not in the shipped
  index, and cached in `DataDir()/help_extra_index.json` until the files
  change. Core help wins over plugin help with the same ID.
- **Development** (debug or developer mode): an entry whose help file
  changed since it was indexed is recompiled when shown; the box shows
  *Edit* / *Recompile* links. New help files: `spy.help.rebuild()` (also
  rewrites `help_index.json` when writable). Without a shipped index the
  help is compiled in memory on the first click.
- Compatibility: `gui.help.gh.git_help(quick, specific)` (ACED, the
  *Recompile* link) -- a help file is recompiled; a folder has *all* its
  `.md` files added as help (explicit request).

## On the website

Only what a website page asks for leaves Olex2. To put a help entry online,
write a page in the website (`content/olex2/...`) with front matter,
`categories: [Olex2 Help]` and the line `{{% olexhelp "ID" %}}`, then run
in the website folder

    .\tools\export-olex2-help.ps1 -Olex2 <Olex2 source tree>

(= `python util/pyUtil/gui/help/help_index.py <BaseDir> --export-web=<site>`).
It finds the IDs the pages use and copies just those entries -- not the rest
of their help files -- to `assets/olex2-help` (read by the build, never
published) and their images and screenshots to `static/olex2-help`; both
folders are rewritten each time. An ID no help file has is reported and the
script fails. Plugin help works the same way: a page asking for it is the
decision to publish it.

Edit the help here, never the copies, then export again. The shortcode
(`layouts/shortcodes/olexhelp.html`) adds the "Olex2 Help" badge and the
location byline, and the build warns about a page without the category.
`index.json` also records each help file's last-changed svn revision and
svn status (`revisions`) and which pages use each entry (`pages`).

## Shipping a new help file

A file only ships if it is in svn with the release property, like the
code next to it:

    svn add path/to/thing.help.md
    svn propset olex-update "" path/to/thing.help.md
    svn propset olex-install "" path/to/thing.help.md

Images next to it need the same.
