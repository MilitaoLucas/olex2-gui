# settings-target
The main settings for Olex2.


# Atom Settings
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

How atoms are drawn.

## Atom r
The slider scales the size of all atoms, from 10 to 200 percent of their normal size, in any drawing style. **Set** keeps the value as your default. The same can be done from the command line, also for selected atoms only:

| `azoom 120` | Scales the selected atoms (or all atoms) to 120 percent of their normal size. |

| `azoom 100` | Back to the normal size. |

| `arad 0.2` | Sets the radius of the selected atoms to 0.2 in *Ball and Stick* mode (`pers`), instead of the radius of their element. |

Note: scaled atoms no longer show the ORTEP convention of 50 percent probability ellipsoids. To draw the ellipsoids at a given probability level:

| `telp 50` | Ellipsoids at the 50 percent probability level. |

## Style
Choose a drawing style for the whole structure from the drop-down (the styles in *etc/styles*). The ellipsoids are then shown at the 50 percent probability level.


# Bond Settings
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

How bonds are drawn.

## Bond r
The slider changes the radius of the bonds. **Set** keeps the value as your default. Note that this changes *all bonds of the same type*.

| `individualise` | To change one bond only: select it and use this command first, then change its radius. |

## Colour
The colour of the bonds. The default, *elements*, draws each half of a bond in the colour of its atom; the drop-down offers other choices.


# GUI Theme
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

The look of Olex2. A theme sets the colours of the panel, the fonts, the icons and the 3D view (atom style, scene and background). Choose a theme from the drop-down; **Light** and **Dark** switch between its two looks, if it has both. Your choice is kept and is there at the next start.

**Olex2** is the theme that comes with Olex2 and evolves with it; **Classic** keeps the original Olex2 look, with the hand-drawn icons. Your own themes follow. Themes downloaded from the web are listed under **--- Downloaded from the web ---**. **Look for themes on the web...** at the end of the list adds the themes available for download under **--- On the web, not downloaded ---**; choosing one of them downloads and installs it. A theme's light and dark look share fonts, icons and sizes and differ only in their colours.


# GUI Size
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

Makes the whole Olex2 panel larger, for high-resolution screens: **1x** is the normal size, **2x** twice as large. Everything grows together -- the panel width, the text, the images and the controls -- and nothing gets blurred, because the images are drawn anew at the new size. The size belongs to your screen, not to a theme: it stays when you change the theme. **0.85x** is for small screens (laptops and projectors 1366 or 1280 pixels wide). On the first start Olex2 picks the size for the screen itself, from its resolution and Windows display scaling, and never larger than needed; after that it is yours to change.


# Background
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

A choice of backgrounds for the structure view. Depending on the context, a dark background works better than a light one, or a graduated one is best; you can switch between them quickly.

## Colour/White
**F2** toggles between the solid background colour (as set in the scene properties: right-click in the display area, *Draw style*, *Scene Properties...*) and white.

## Graduated
**F4** toggles between the solid and the graduated background.

## Graduated Colours
Sets the colours of the four corners of the graduated background: double-click a box to choose its colour.

| `grad` | The same from the command line. |

Note: with **grad -p=filename.png** a picture becomes the background. This is useful to compare two views of one structure, or two structures, side by side:

1. Make a picture of the first view, e.g. **pict 3.png 3** (a larger number gives a larger picture; **help pict** tells you more). It is saved in the current folder (type **user** to see which one).

2. Turn the structure, or open another one, then type **grad -p=3.png**. The picture stays in the background while the structure moves as normal.

3. **grad -p** removes the picture again.


# GUI Width
[location]: < Home / Settings >

The width of the GUI (i.e., the panel containing all the Olex2 tool tabs and commands; see image below) can be adjusted to any desired value.

![0.6 The Olex2 GUI](images/gui.jpg)

<br>
<br>

Click one of the built-in links (**Default**, **Narrow**, or **Wide**), or enter an arbitrary value. The font size of the items on the GUI will adjust automatically.

## Value < 1
| `panel 0.33` | If the value entered in the box is less than 1, the GUI width will be set to that fraction of the total width. For example, entering **0.33** will divide the display so that the GUI takes up 1/3 of the width and the structure takes up 2/3. |

## Value > 100
| `panel 520` | If the value entered in the box is greater than 100, the absolute width of the GUI will be set to that value, in pixels. |


# GUI Side
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

Moves the Olex2 panel to the other side of the window, to the left or the right of the structure view.

| `htmlpanelswap` | The same from the command line. |


# GUI Tab Layouts
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

[web]: <>

The Olex2 panel has five tabs -- Home, Work, View, Tools and Info -- and each holds a column of tools. A tab layout arranges them the way you work: hide the tools you never use, move the ones you need to the tab where you need them, put them in your own order and give the tabs your own names. You can keep several layouts and switch between them with a key.

[/web]: <>

**Edit** opens the **Tab layouts** window. Every change shows in the panel at once; there is nothing to apply.

## The window
- **Use** -- the layout in use. *Default* is the arrangement Olex2 comes with.
- **Save as** -- type a name and click **Save** to keep the current arrangement as a new layout.
- **List** / **Side by side** (top right) -- the tabs one below the other, or next to each other in a wide window. Olex2 remembers your choice.
- For each tab:
  - **Name** -- the name on the tab. Type a new one and press Enter, or click elsewhere. Leave it empty to get the original name back.
  - One row per tool. The tick box shows or hides the tool. The drop-down moves it to another tab, where it goes to the end. The arrows move it up or down.
- **Delete** -- removes the layout in use; Olex2 goes back to *Default*. The *Default* layout itself cannot be deleted.

## Good to know
- *Default* never changes. The first change you make to it creates a copy called *My layout*, and that copy becomes the layout in use.
- A hidden tool keeps its place: show it again and it is back where it was.
- A tool you move keeps its open or closed state.
- Tools that come later -- with a new Olex2 version or a new extension module -- appear at the end of their own tab.
- Layouts belong to you, not to a structure. They are kept in the file *gui_layouts.json* in the Olex2 data folder and stay after a restart or a change of theme.

## Keys
- **Alt+1** ... **Alt+9** -- switch to the layouts in the order of the **Use** list.
- **Alt+0** -- back to *Default*.

## Commands
- `spy.gui.layout.editor()` -- opens the Tab layouts window.
- `spy.gui.layout.list()` -- prints the layouts and which tool is on which tab.
- `spy.gui.layout.use(Default)` -- switches layout: give a name, or 0 to 9 as with the keys.


# GUI Links
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

How the links in the Olex2 panel are drawn: as **HTML Links** (text links) or as **Buttons**. The panel is redrawn at once.


# GUI Icons
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

The icon set of the panel buttons: **Classic** (the original Olex2 icons) or **Flat** (plain icons drawn in the colours of the current theme). **Designer...** (only when the ThemeBuilder extension module is installed) opens the theme designer, where you can make your own themes.


# GUI File Type Mark
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

How the structure title shows which kind of file is open (e.g. ins/res or cif): **Stripes** draws a striped band in the title, **Colour** colours the whole title.


# Tooltips
[location]: < Home / Settings >

If selected, tooltips will be shown when hovering over items in the GUI.


# Legend
[location]: < Home / Settings >

If this box is ticked, a pictogram of all current atom types appears in the main window. With the left mouse button and the SHIFT key pressed, this legend can be moved to any position.

| `legend` | Switch the legend display on or off. |

| `legend -r` | Resets the legend display. Very useful for making an inadvertently moved or deleted legend reappear at the top left of the structure display area. |


# Info Bar
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

If ticked, a narrow bar along the top of the structure view shows more information on the structure.

| `showwindow info` | Shows or hides the bar from the command line. |


# Reset Alerts
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

Some questions Olex2 asks have a box to not ask again, e.g. before deleting or overwriting history, before uninstalling an extension module, or before solving a structure anyway. **Reset All Alerts** brings all of these questions back.


# Console Lines
[location]: < Home / Settings >

In order to avoid too much clutter on the GUI, we have decided to provide the console output behind the molecule. Here the number of lines of output can be set to any convenient value. The commands:

| `lines 10` | Will set the console to only show 10 lines. A different number of lines can be chosen. |

| `lines -1` | Will show all lines of output in the display area. |


# Auto MORE
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

Instructions that are added to the refinement before every refinement, separated by commas. The default is **MORE -1, CONF, BOND $H**. Each one is only added when the model does not have it yet:

- **MORE -1** -- the amount of information written to the .lst file
- **CONF** -- a table of torsion angles
- **BOND $H** -- bond lengths and angles including those to H atoms (only when there are H atoms)
- **ACTA** -- writes a CIF to the structure folder (unless ACTA has been switched off for the refinement)

Any other instruction in the list is added as it is.


# Auto Save View
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

When ticked, the current view of the structure (its orientation and zoom) is saved when you leave a structure, and restored the next time you open it. The view is kept in a file next to the structure (*.oxv*).


# Load Last
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

When ticked, Olex2 opens the structure you had open last when it starts.


# Start Olex2 In
[location]: < Home / Settings >

On startup, Olex2 will open the tab selected from this drop-down menu. This takes effect the next time Olex2 is restarted.


# Solo Mode
[location]: < Home / Settings >

When opening a new tool, all other open tools will automatically be closed.


# Modules Update Notification
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

When ticked, Olex2 shows a dialogue when updates for installed extension modules are available. Untick it to update modules only by hand.


# Unit Cell Style
[location]: < Home / Settings >

The unit cell can be displayed in different ways. First, to make the cell visible:

| `cell` | Switches the unit cell display on. |

## Cylinder
The unit cell box will be made out of cylinders (i.e., 3D objects).

## Lines
The unit cell box will be composed of simple lines.

## Width
This sets the thickness of the cylinders or lines.

## Colour
Right-click on either the cylinders or lines, then choose **Draw Styles**. For the lines, there is only a single object to modify; for the cylinders, the little spheres in the corners as well as the cylinders themselves can be modified independently.


# User Database
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

Olex2 keeps a database of people and their institutions, used for the report and the CIF (operator, submitter, contact author). **Location** sets where this sqlite database is (a restart is needed); **Manage** opens it to add, edit or remove entries.


# Enable Network
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

When this box is not ticked, Olex2 does not use the internet for its network operations: checkCIF, CSD deposition, installing and updating extension modules, downloading themes and the news banner. It does **not** switch off the check for Olex2 updates, which has its own options.


# Debug Mode
[location]: < Home / Settings >

This setting is for developers only. The switch is to be left *off* by ordinary users. Olex2 must be restarted for the change to take effect.


# WSL Mode
[location]: < Home / Settings >
*Draft by Claude, written from the code - not yet reviewed.*

Windows only: runs external programs that need Linux (e.g. some quantum-chemistry back ends) through the Windows Subsystem for Linux and a Conda environment. Olex2 must be restarted for the change to take effect.


# PATH
[location]: < Home / Settings >

Semicolon-separated strings entered in this box will be added to the **System Path** as new values *before* any existing folders. This means that any crystallographic software in the folders listed here will be found by Olex2 *first* and therefore will be used.


# OpenMP
This tool allows for multiprocessing during refinement with olex2.refine using the OpenMP API.

Note: This feature is still under development and may be unstable.
