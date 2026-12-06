<p align="center">
  <img src="data/pacpurge.svg" width="128" height="128" alt="pacpurge logo">
</p>

<h1 align="center">pacpurge</h1>

Uninstall programs on CachyOS / Arch Linux **completely**: the package, its
unneeded dependencies *and* the leftovers it created in your home folder
(`~/.config`, `~/.cache`, `~/.local/share`, `~/.local/state`, `~/.appname`).

`pacman -Rns` only removes files that belong to the package. Everything a
program writes into your home folder stays behind forever. pacpurge finds
those leftovers, shows them to you and removes them together with the package.

![Main window](docs/screenshots/main-window.png)

## Features

- Lists every program from your start menu with icon, package name, size and
  origin (pacman, AUR or Flatpak). Critical system packages (Plasma, systemd,
  kernel, …) are hidden so you can't break your desktop by accident.
- Tick one or several programs and remove them in one go. All pacman packages
  are removed in a single transaction, so you enter your password only once.
- Shows what's going to be removed before anything happens:
  - the package and its no longer needed dependencies (`pacman -Rns`)
  - packages that depend on it, e.g. language packs (only with your OK)
  - leftovers in your home folder, grouped per program
- Leftovers that might belong to another program are marked **unsure** and
  are not ticked by default.
- Leftovers go to the trash by default, so you can restore them.
- Optional: an **Uninstall completely** entry in the right-click menu of the
  Plasma start menu.
- English and German user interface (picked automatically from your system
  language).

| One program | Several programs |
| --- | --- |
| ![Removing one program](docs/screenshots/confirm-dialog.png) | ![Removing several programs](docs/screenshots/confirm-dialog-multiple.png) |

## Installation

pacpurge comes with a `PKGBUILD`, so it's installed as a regular pacman
package and can be removed cleanly again.

1. Install the build tools (only needed once):

   ```bash
   sudo pacman -S --needed base-devel git
   ```

2. Get the source and change into the folder:

   ```bash
   git clone https://github.com/dlehmann/pacpurge.git
   cd pacpurge
   ```

   If you already have the folder, just `cd` into it.

3. Build and install the package:

   ```bash
   makepkg -si
   ```

   `makepkg` installs the dependencies (`python`, `pyside6`, `polkit`), builds
   the package and asks for your password to install it.

pacpurge now shows up in your start menu under **System**. You can also start
it from a terminal with `pacpurge`.

### Updating

Pull the new version and build again:

```bash
git pull
makepkg -si
```

### Uninstalling

Turn off the start menu integration first (if you enabled it), then remove
the package:

```bash
pacpurge --unintegrate
sudo pacman -Rns pacpurge
```

## Usage

1. Start **pacpurge**.
2. Tick the programs you want to remove. A click anywhere on a row ticks it;
   use the search field to find programs quickly.
3. Click **Uninstall …**.
4. Check the list. Untick anything you want to keep, e.g. a config folder you
   might need again.
5. Click **Remove** and enter your password.

### Start menu integration

Tick **Show in start menu context menu** at the bottom of the main window.
After that, right-click any program in the Plasma start menu and choose
**Uninstall completely**.

How it works: Plasma shows the "actions" of an application's `.desktop` file
in the right-click menu. pacpurge writes a copy of each application's
`.desktop` file with one extra action to `~/.local/share/applications`. Each
copy is marked with `X-Pacpurge-Source=…`, so pacpurge only ever touches files
it created itself; your own customised entries are left alone.

A systemd user unit (`pacpurge-sync.path`) watches the system's application
folders and updates the copies when you install, update or remove programs.
Unticking the option removes all copies and disables the unit again.

### Command line

```bash
pacpurge                                   # open the main window
pacpurge --uninstall firefox.desktop       # open the removal dialog directly
pacpurge --scan firefox.desktop steam.desktop   # show what would be removed, change nothing
pacpurge --list                            # list detected programs and their desktop IDs
pacpurge --integrate                       # enable the start menu entry
pacpurge --unintegrate                     # disable it again
```

## How leftovers are found

For each program pacpurge collects identifying names: the package name (also
without suffixes like `-bin` or `-git`), the `.desktop` file name, the
Flatpak app ID, the executable, `StartupWMClass` and the display name. It then
looks for matching entries in `~/.config`, `~/.cache`, `~/.local/share`,
`~/.local/state` and hidden entries directly in `~`, including files like
`konsolerc` or `app.conf` and vendor folders like `~/.config/mozilla/firefox`.

- Matches on the package name, `.desktop` name or Flatpak ID count as **sure**.
- Matches only on the executable, window class or display name, and matches
  whose name is also the name of another installed package, are marked
  **unsure** and are not ticked by default.
- Shared folders (`~/.config/autostart`, `~/.local/share/applications`, fonts,
  icons, keyrings, …) are never suggested.

The search is a heuristic: always look at the list before you click
**Remove**. With the trash option enabled (default) you can restore anything
that was removed by mistake.

## Requirements

- CachyOS, Arch Linux or another Arch-based distribution
- Python 3 and PySide6 (Qt 6)
- polkit (`pkexec`) for the password prompt
- Optional: Flatpak, to remove Flatpak applications
- The start menu integration is made for KDE Plasma, but works with every
  desktop that shows `.desktop` file actions (e.g. GNOME's dash).

## Project layout

```
pacpurge/core.py          finding programs, packages and leftovers
pacpurge/gui.py           Qt user interface
pacpurge/integration.py   start menu integration
pacpurge/i18n.py          German translation
data/                     .desktop file, icons, systemd user units
PKGBUILD                  package build script
```

## License

MIT, see [LICENSE](LICENSE).
