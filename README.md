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
- Follow the removal step by step: password, packages, Flatpaks and
  leftovers, with the current package and pacman's full output one click
  away. Afterwards a summary shows what was removed and how much space was
  freed. If pacman fails, the leftovers of the affected programs are kept.
- English and German user interface (picked automatically from your system
  language).

| One program | Several programs |
| --- | --- |
| ![Removing one program](docs/screenshots/confirm-dialog.png) | ![Removing several programs](docs/screenshots/confirm-dialog-multiple.png) |

## Installation

Every release on GitHub comes with a ready-built pacman package, so pacpurge
is installed like any other package and can be removed cleanly again.

Install the latest release with one command:

```bash
sudo pacman -U "$(curl -s https://api.github.com/repos/dlehmann/pacpurge/releases/latest | grep -o 'https://[^"]*\.pkg\.tar\.zst' | head -n 1)"
```

Or do it by hand:

1. Open the [latest release](https://github.com/dlehmann/pacpurge/releases/latest)
   and download `pacpurge-<version>-1-any.pkg.tar.zst`.
2. Install it:

   ```bash
   sudo pacman -U ~/Downloads/pacpurge-*-any.pkg.tar.zst
   ```

pacman installs the dependencies (`python`, `pyside6`, `polkit`) from the
official repositories. Each release also lists a `sha256sums.txt` if you
want to check the download with `sha256sum -c sha256sums.txt`.

pacpurge now shows up in your start menu under **System**. You can also start
it from a terminal with `pacpurge`.

### Updating

Run the install command again. pacman replaces the old version.

### Uninstalling

```bash
sudo pacman -Rns pacpurge
```

### Building from source

If you'd rather build the package yourself:

```bash
sudo pacman -S --needed base-devel git
git clone https://github.com/dlehmann/pacpurge.git
cd pacpurge
makepkg -si
```

## Usage

1. Start **pacpurge**.
2. Tick the programs you want to remove. A click anywhere on a row ticks it;
   use the search field to find programs quickly.
3. Click **Uninstall …**.
4. Check the list. Untick anything you want to keep, e.g. a config folder you
   might need again.
5. Click **Remove** and enter your password.

### Command line

```bash
pacpurge                                   # open the main window
pacpurge --uninstall firefox.desktop       # open the removal dialog directly
pacpurge --scan firefox.desktop steam.desktop   # show what would be removed, change nothing
pacpurge --list                            # list detected programs and their desktop IDs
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

## Project layout

```
pacpurge/core.py          finding programs, packages and leftovers
pacpurge/gui.py           main window and confirmation dialog
pacpurge/progress.py      progress view and summary shown while removing
pacpurge/widgets.py       small shared widget helpers
pacpurge/i18n.py          German translation
data/                     .desktop file and icons
PKGBUILD                  package build script
.github/workflows/         release build
```

## Releasing

Releases are built by the GitHub workflow in
`.github/workflows/release.yml`. To publish a new version:

1. Set the same version in `PKGBUILD` (`pkgver`) and
   `pacpurge/__init__.py` (`__version__`) and commit.
2. Tag the commit and push the tag:

   ```bash
   git tag v1.2.3
   git push origin v1.2.3
   ```

The workflow checks that the tag matches both versions, builds the package
in an Arch Linux container and creates the release with the package and its
checksum attached.

## License

MIT, see [LICENSE](LICENSE).
