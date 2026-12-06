"""Core logic: discover installed applications, map them to packages and
find leftover files in the user's home directory."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass, field
from pathlib import Path

HOME = Path.home()

# Directories in $HOME where applications usually leave data behind.
LEFTOVER_ROOTS = [
    HOME / ".config",
    HOME / ".cache",
    HOME / ".local" / "share",
    HOME / ".local" / "state",
    HOME,  # only hidden entries (".appname") are considered here
]

# Vendor directories that group several applications; we look one level deeper.
VENDOR_DIRS = {"mozilla", ".mozilla", "google", "jetbrains", "microsoft", "electron"}

# Entries that are shared infrastructure and must never be proposed for removal.
PROTECTED = {
    "applications", "icons", "fonts", "mime", "systemd", "autostart", "kde",
    "kdeglobals", "plasma", "dconf", "pulse", "pipewire", "trash", "flatpak",
    "fontconfig", "gtk-2.0", "gtk-3.0", "gtk-4.0", "menus", "desktop-directories",
    "kwalletd", "user-dirs.dirs", "user-dirs.locale", "mimeapps.list", "local",
    "config", "cache", "share", "state", "var", "ssh", "gnupg", "pki", "bash_history",
    "bashrc", "profile", "zshrc", "xdg-desktop-portal", "dbus-1", "keyrings",
    "recently-used.xbel", "baloo", "kservices5", "kxmlgui5", "color-schemes",
    "aurorae", "pacpurge", "sessions",
}

# Launcher commands that say nothing about the application itself.
GENERIC_EXECS = {"env", "sh", "bash", "flatpak", "python", "python3", "java", "electron",
                 "wine", "gtk-launch", "kioclient", "kioclient5", "xdg-open"}

# Packages that the desktop or the system needs. Their applications are hidden
# so that nobody removes their desktop by accident.
CRITICAL_PACKAGES = {
    "base", "filesystem", "glibc", "systemd", "pacman", "sudo", "polkit", "dbus",
    "plasma-desktop", "plasma-workspace", "kwin", "plasma-integration", "sddm",
    "systemsettings", "kscreen", "powerdevil", "plasma-nm", "plasma-pa",
    "networkmanager", "pipewire", "wireplumber", "mesa", "xdg-desktop-portal-kde",
    "kde-cli-tools", "cachyos-settings", "cachyos-hooks", "pacpurge", "flatpak",
}

# Sources of applications that were installed by hand instead of with a package
# manager. They are removed by deleting their files.
MANUAL_SOURCES = ("appimage", "manual")

# Applications that only have a menu entry in the user's applications folder:
# Steam games, browser web apps and entries for programs pacpurge can't remove.
ENTRY_SOURCES = ("steam", "webapp", "entry")

STEAM_GAME = re.compile(r"steam://rungameid/(\d+)")
WEB_APP = re.compile(r"--app-id=([a-z]{32})")

# Folder names that hold many programs and so never stand for a single one.
GENERIC_DIRS = {
    "bin", "sbin", "lib", "lib64", "libexec", "share", "local", "opt", "applications",
    "apps", "appimage", "appimages", "programs", "programme", "software", "tools",
    "downloads", "download", "desktop", "schreibtisch", "games", "spiele", "binaries",
    "linux", "linux64", "x86_64", "x64", "toolbox",
}

# Folders where single programs are dropped by hand. A program there is the whole
# installation; anywhere else it is probably part of a bigger one.
PROGRAM_DIRS = [HOME / ".local/bin", HOME / "bin", HOME / "Applications",
                HOME / "AppImages", HOME / "Apps", HOME / "apps"]

def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    env = dict(os.environ, LC_ALL="C")
    return subprocess.run(cmd, capture_output=True, text=True, env=env)


# --------------------------------------------------------------------------
# Desktop files
# --------------------------------------------------------------------------

def parse_desktop_file(path: Path) -> dict[str, str]:
    """Return the keys of the [Desktop Entry] group (unlocalised and the
    current locale's variants)."""
    entry: dict[str, str] = {}
    in_group = False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return entry
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            in_group = line == "[Desktop Entry]"
            continue
        if in_group and "=" in line:
            key, value = line.split("=", 1)
            entry.setdefault(key.strip(), value.strip())
    return entry


def localized(entry: dict[str, str], key: str) -> str:
    lang = os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    lang = lang.split(".")[0]
    for variant in (lang, lang.split("_")[0]):
        if variant and f"{key}[{variant}]" in entry:
            return entry[f"{key}[{variant}]"]
    return entry.get(key, "")


def user_application_dir() -> Path:
    data_home = os.environ.get("XDG_DATA_HOME") or str(HOME / ".local/share")
    return Path(data_home) / "applications"


def resolve_exec(exec_line: str) -> Path | None:
    """The program an Exec= line starts, skipping a leading `env VAR=value`."""
    try:
        tokens = shlex.split(exec_line)
    except ValueError:
        return None
    if tokens and tokens[0] == "env":
        tokens = tokens[1:]
        while tokens and "=" in tokens[0] and not tokens[0].startswith("/"):
            tokens = tokens[1:]
    if not tokens:
        return None
    program = os.path.expanduser(tokens[0])
    if not os.path.isabs(program):
        found = shutil.which(program)
        if not found:
            return None
        program = found
    return Path(program)


def _in_home(path: Path) -> bool:
    return path != HOME and HOME in path.parents


def menu_hidden_ids() -> set[str]:
    """Desktop ids the user removed from the start menu with the menu editor.

    The KDE menu editor doesn't delete the .desktop file: it adds an <Exclude>
    rule to ~/.config/menus/applications-kmenuedit.menu and lists the entry
    in a pseudo menu called ".hidden". Moving an entry to another folder also
    excludes it from the old one, but includes it in the new one, so only
    entries that are excluded and not included anywhere else count as hidden.
    """
    config = Path(os.environ.get("XDG_CONFIG_HOME") or str(HOME / ".config")) / "menus"
    excluded: set[str] = set()
    included: set[str] = set()

    def walk(menu: ElementTree.Element, hidden_menu: bool) -> None:
        name = (menu.findtext("Name") or "").strip()
        hidden_menu = hidden_menu or name == ".hidden"
        for rule in menu.findall("Include"):
            target = excluded if hidden_menu else included
            target.update((f.text or "").strip() for f in rule.iter("Filename"))
        for rule in menu.findall("Exclude"):
            excluded.update((f.text or "").strip() for f in rule.iter("Filename"))
        for child in menu.findall("Menu"):
            walk(child, hidden_menu)

    for path in sorted(config.rglob("*.menu")) if config.is_dir() else []:
        try:
            walk(ElementTree.parse(path).getroot(), False)
        except (ElementTree.ParseError, OSError):
            continue
    return excluded - included - {""}


def application_dirs() -> list[Path]:
    data_dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    dirs = [Path(d) / "applications" for d in data_dirs if d]
    for extra in (HOME / ".local/share/flatpak/exports/share/applications",
                  Path("/var/lib/flatpak/exports/share/applications")):
        if extra not in dirs:
            dirs.append(extra)
    return [d for d in dirs if d.is_dir()]


# --------------------------------------------------------------------------
# Applications
# --------------------------------------------------------------------------

@dataclass
class App:
    desktop_id: str            # e.g. "firefox.desktop"
    desktop_path: Path
    name: str
    icon: str
    exec_name: str             # basename of the executable
    wm_class: str
    source: str                # "pacman", "aur", "flatpak", "appimage" or "manual"
    package: str               # package name, flatpak app id or (manual) program path
    size: int = 0              # installed size in bytes
    flatpak_scope: str = ""    # "user" or "system"
    program: Path | None = None  # manual installs: the file the menu entry starts

    @property
    def is_package(self) -> bool:
        """Installed with pacman (repositories or AUR)."""
        return self.source in ("pacman", "aur")

    @property
    def is_manual(self) -> bool:
        return self.source in MANUAL_SOURCES

    @property
    def is_menu_entry_only(self) -> bool:
        return self.source in ENTRY_SOURCES

    @property
    def from_user_menu(self) -> bool:
        """Found only in the user's own applications folder."""
        return self.is_manual or self.is_menu_entry_only

    @property
    def key(self) -> str:
        return self.desktop_id


def _desktop_id(path: Path, base: Path) -> str:
    return str(path.relative_to(base)).replace("/", "-")


def _parse_size(text: str) -> int:
    m = re.match(r"([\d.,]+)\s*([KMGT]?i?B)", text.strip())
    if not m:
        return 0
    number = float(m.group(1).replace(",", "."))
    unit = m.group(2)
    factor = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4,
              "kB": 1000, "KB": 1000, "MB": 1000**2, "GB": 1000**3, "TB": 1000**4}
    return int(number * factor.get(unit, 1))


def pacman_owners(paths: list[Path]) -> dict[Path, str]:
    """Map files to the pacman package that owns them (one batch call)."""
    if not paths:
        return {}
    result = _run(["pacman", "-Qo", *map(str, paths)])
    owners: dict[Path, str] = {}
    for line in result.stdout.splitlines():
        m = re.match(r"(.+) is owned by (\S+) ", line)
        if m:
            owners[Path(m.group(1))] = m.group(2)
    return owners


def pacman_sizes(packages: list[str]) -> dict[str, int]:
    if not packages:
        return {}
    result = _run(["pacman", "-Qi", *packages])
    sizes: dict[str, int] = {}
    name = None
    for line in result.stdout.splitlines():
        if line.startswith("Name "):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("Installed Size") and name:
            sizes[name] = _parse_size(line.split(":", 1)[1])
    return sizes


def foreign_packages() -> set[str]:
    return set(_run(["pacman", "-Qqm"]).stdout.split())


def all_packages() -> set[str]:
    return set(_run(["pacman", "-Qq"]).stdout.split())


def flatpak_apps() -> dict[str, tuple[str, int]]:
    """Return {app_id: (scope, size)} for installed flatpak apps."""
    if not shutil.which("flatpak"):
        return {}
    result = _run(["flatpak", "list", "--app", "--columns=application,installation,size"])
    apps: dict[str, tuple[str, int]] = {}
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            apps[parts[0]] = (parts[1], _parse_size(parts[2]))
    return apps


def _display_path(path: Path) -> str:
    try:
        return "~/" + str(path.relative_to(HOME))
    except ValueError:
        return str(path)


def _writable(path: Path) -> bool:
    return os.access(path.parent, os.W_OK)


def steam_game_sizes() -> dict[str, int]:
    """{app id: size on disk} from the manifests in all Steam libraries."""
    steam = HOME / ".local/share/Steam"
    libraries = {steam}
    try:
        text = (steam / "steamapps/libraryfolders.vdf").read_text(errors="replace")
        libraries.update(Path(m) for m in re.findall(r'"path"\s+"([^"]+)"', text))
    except OSError:
        pass
    sizes: dict[str, int] = {}
    for library in libraries:
        for manifest in (library / "steamapps").glob("appmanifest_*.acf"):
            try:
                text = manifest.read_text(errors="replace")
            except OSError:
                continue
            app_id = re.search(r'"appid"\s+"(\d+)"', text)
            size = re.search(r'"SizeOnDisk"\s+"(\d+)"', text)
            if app_id:
                sizes[app_id.group(1)] = int(size.group(1)) if size else 0
    return sizes


def user_menu_apps(system_ids: set[str]) -> list[App]:
    """Applications that only have an entry in the user's own applications
    folder: programs installed by hand (AppImages, unpacked archives), Steam
    games, browser web apps and any other launcher. Entries that only
    override a system entry belong to the system application instead."""
    base = user_application_dir()
    if not base.is_dir():
        return []
    steam_sizes: dict[str, int] | None = None
    apps: list[App] = []
    for path in sorted(base.rglob("*.desktop")):
        desktop_id = _desktop_id(path, base)
        if desktop_id in system_ids:
            continue
        entry = parse_desktop_file(path)
        if entry.get("Type") != "Application":
            continue
        if entry.get("NoDisplay", "").lower() == "true" or entry.get("Hidden", "").lower() == "true":
            continue
        exec_line = entry.get("Exec", "")
        program = resolve_exec(exec_line)
        common = dict(
            desktop_id=desktop_id,
            desktop_path=path,
            name=localized(entry, "Name") or desktop_id,
            icon=entry.get("Icon", ""),
            exec_name=program.name if program else "",
            wm_class=entry.get("StartupWMClass", ""),
        )
        steam = STEAM_GAME.search(exec_line)
        web = WEB_APP.search(exec_line)
        if steam or web:
            # The launcher (steam, google-chrome) says nothing about the game or
            # app; searching for it would suggest the whole Steam or browser data.
            common["exec_name"] = ""
        if steam:
            if steam_sizes is None:
                steam_sizes = steam_game_sizes()
            game = steam.group(1)
            apps.append(App(**common, source="steam", package=game,
                            size=steam_sizes.get(game, 0)))
        elif web:
            apps.append(App(**common, source="webapp", package=web.group(1)))
        elif (program is not None and program.is_file() and program.name not in GENERIC_EXECS
              and (_in_home(program) or _writable(program))
              and not pacman_owners([program])):
            apps.append(App(**common,
                            source="appimage" if program.name.lower().endswith(".appimage")
                            else "manual",
                            package=_display_path(program), size=path_size(program),
                            program=program))
        else:
            apps.append(App(**common, source="entry",
                            package=_display_path(program) if program else exec_line))
    return apps


def list_apps() -> list[App]:
    """Return every application with a visible start menu entry: pacman
    packages, flatpaks and everything in the user's own applications folder.
    Desktop files shadowed by an earlier directory are skipped."""
    seen: set[str] = set()
    hidden = menu_hidden_ids()
    candidates: list[tuple[str, Path, dict[str, str]]] = []
    for base in application_dirs():
        for path in sorted(base.rglob("*.desktop")):
            desktop_id = _desktop_id(path, base)
            if desktop_id in seen:
                continue
            entry = parse_desktop_file(path)
            seen.add(desktop_id)
            if entry.get("Type") != "Application":
                continue
            if entry.get("NoDisplay", "").lower() == "true" or entry.get("Hidden", "").lower() == "true":
                continue
            if desktop_id in hidden:
                continue
            candidates.append((desktop_id, path, entry))

    flatpaks = flatpak_apps()
    owners = pacman_owners([p for _, p, _ in candidates if "flatpak" not in str(p)])
    foreign = foreign_packages()
    sizes = pacman_sizes(sorted(set(owners.values())))

    apps: list[App] = []
    for desktop_id, path, entry in candidates:
        exec_line = entry.get("Exec", "")
        try:
            exec_name = Path(shlex.split(exec_line)[0]).name if exec_line else ""
        except ValueError:
            exec_name = ""
        common = dict(
            desktop_id=desktop_id,
            desktop_path=path,
            name=localized(entry, "Name") or desktop_id,
            icon=entry.get("Icon", ""),
            exec_name=exec_name,
            wm_class=entry.get("StartupWMClass", ""),
        )
        if "flatpak" in str(path):
            app_id = desktop_id.removesuffix(".desktop")
            if app_id not in flatpaks:
                continue
            scope, size = flatpaks[app_id]
            apps.append(App(**common, source="flatpak", package=app_id, size=size,
                            flatpak_scope=scope))
        elif path in owners:
            pkg = owners[path]
            if pkg in CRITICAL_PACKAGES or pkg.startswith(("linux", "plasma-workspace")):
                continue
            apps.append(App(**common, source="aur" if pkg in foreign else "pacman",
                            package=pkg, size=sizes.get(pkg, 0)))

    apps.extend(a for a in user_menu_apps(seen) if a.desktop_id not in hidden)
    apps.sort(key=lambda a: a.name.lower())
    return apps


def find_app(desktop_id: str) -> App | None:
    desktop_id = Path(desktop_id).name
    if not desktop_id.endswith(".desktop"):
        desktop_id += ".desktop"
    for app in list_apps():
        if app.desktop_id == desktop_id:
            return app
    return None


# --------------------------------------------------------------------------
# Removal plan
# --------------------------------------------------------------------------

@dataclass
class Leftover:
    path: Path
    size: int
    certain: bool          # False = maybe shared with something else
    kind: str = "leftover"  # "program": the files of a manually installed program
    note: str = ""         # why it is unsure, shown as a tooltip
    extra: tuple[Path, ...] = ()  # more files removed together (an icon in all sizes)

    @property
    def paths(self) -> list[Path]:
        return [self.path, *self.extra]

    @property
    def display(self) -> str:
        if self.extra:
            # ~/.local/share/icons/hicolor/48x48/apps/foo.png -> ~/.local/share/icons/…/foo.png
            parts = self.path.parts
            root = Path(*parts[:parts.index("icons") + 1]) if "icons" in parts else self.path.parent
            return f"{_display_path(root)}/…/{self.path.name}"
        return _display_path(self.path)


@dataclass
class Plan:
    apps: list[App]
    packages: list[str] = field(default_factory=list)      # pacman: removed with -Rns
    dependents: list[str] = field(default_factory=list)    # pacman: additionally with -c
    flatpaks: list[App] = field(default_factory=list)
    error: str = ""
    # leftovers per application (desktop id), without duplicates across apps
    leftovers: dict[str, list[Leftover]] = field(default_factory=dict)

    @property
    def steam_games(self) -> list[App]:
        return [a for a in self.apps if a.source == "steam"]

    @property
    def targets(self) -> list[str]:
        """pacman packages that were asked for (one per selected app)."""
        return list(dict.fromkeys(a.package for a in self.apps if a.is_package))

    @property
    def size(self) -> int:
        """Size of what the package managers and Steam remove (manual installs
        are counted with their files)."""
        seen: dict[str, int] = {a.package: a.size for a in self.apps
                                if a.is_package or a.source in ("flatpak", "steam")}
        return sum(seen.values())


def path_size(path: Path) -> int:
    try:
        if path.is_symlink() or path.is_file():
            return path.lstat().st_size
        total = 0
        for root, _dirs, files in os.walk(path):
            for f in files:
                try:
                    total += os.lstat(os.path.join(root, f)).st_size
                except OSError:
                    pass
        return total
    except OSError:
        return 0


def _normalize(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def search_terms(app: App) -> tuple[set[str], set[str]]:
    """Return (strong, weak) normalized names that identify the application."""
    strong: set[str] = set()
    weak: set[str] = set()
    stem = app.desktop_id.removesuffix(".desktop")
    if app.source == "flatpak":
        strong.add(_normalize(app.package))
    elif app.is_manual:
        if app.source == "appimage" and app.program:
            strong.add(_normalize(appimage_name(app.program)))
        # Entries created by AppImage integration tools: appimagekit-<name>.desktop
        if stem.startswith("appimagekit-"):
            strong.add(_normalize(stem.removeprefix("appimagekit-")))
    else:
        pkg = app.package
        strong.add(_normalize(pkg))
        for suffix in ("-bin", "-git", "-appimage", "-beta", "-nightly"):
            if pkg.endswith(suffix):
                strong.add(_normalize(pkg.removesuffix(suffix)))
    if app.is_menu_entry_only:
        weak.add(_normalize(stem))
    else:
        strong.add(_normalize(stem))
    # reverse-DNS ids like org.kde.kate -> "kate"
    if "." in stem:
        weak.add(_normalize(stem.rsplit(".", 1)[-1]))
    exec_name = "" if app.exec_name in GENERIC_EXECS else app.exec_name
    for value in (exec_name, app.wm_class, app.name):
        if value:
            weak.add(_normalize(value))
    weak -= strong
    strong.discard("")
    weak.discard("")
    return strong, weak


def _entry_names(entry: str) -> set[str]:
    """Normalized names an entry could stand for (".foo", "foorc", "foo.conf")."""
    name = entry.lstrip(".")
    names = {_normalize(name)}
    for suffix in ("rc", ".conf", ".ini", ".json", ".toml", ".yaml", ".yml", ".cfg"):
        if name.lower().endswith(suffix) and len(name) > len(suffix):
            names.add(_normalize(name[: -len(suffix)]))
    return names


def appimage_name(program: Path) -> str:
    """"Foo-1.2.3-x86_64.AppImage" -> "Foo"."""
    name = re.sub(r"\.appimage$", "", program.name, flags=re.IGNORECASE)
    return re.split(r"[-_ .]v?\d", name, maxsplit=1)[0] or name


def _matches(path: Path, strong: set[str], weak: set[str]) -> str:
    names = _entry_names(path.name)
    if names & strong:
        return "strong"
    if names & weak:
        return "weak"
    return ""


def same_target(app: App, entry: dict[str, str]) -> bool:
    exec_line = entry.get("Exec", "")
    if app.source == "steam":
        match = STEAM_GAME.search(exec_line)
        return bool(match) and match.group(1) == app.package
    if app.source == "webapp":
        match = WEB_APP.search(exec_line)
        return bool(match) and match.group(1) == app.package
    return app.program is not None and resolve_exec(exec_line) == app.program


def program_files(app: App) -> list[Leftover]:
    """The files of an application from the user's own applications folder:
    its menu entries and icon and, for manual installs, the program itself
    and the folder it was installed into."""
    if not app.from_user_menu:
        return []
    strong, weak = search_terms(app)
    files: list[Leftover] = []

    def add(path: Path, certain: bool, note: str = "") -> None:
        if path.exists() and all(f.path != path for f in files):
            files.append(Leftover(path, path_size(path), certain, "program", note))

    # Menu entries starting the same program, game or web app (often a hidden
    # one for URL handlers, or a second shortcut for the same Steam game).
    base = user_application_dir()
    for desktop in sorted(base.rglob("*.desktop")) if base.is_dir() else []:
        if desktop == app.desktop_path or same_target(app, parse_desktop_file(desktop)):
            add(desktop, True)

    if app.icon:
        icon = Path(os.path.expanduser(app.icon))
        if icon.is_absolute():
            if _in_home(icon):
                add(icon, True)
        else:
            icons = [found for root in (HOME / ".local/share/icons", HOME / ".local/share/pixmaps")
                     if root.is_dir() for found in sorted(root.glob(f"**/{app.icon}.*"))]
            if icons:
                # One line for the icon in all its sizes.
                files.append(Leftover(icons[0], sum(path_size(i) for i in icons), True,
                                      "program", extra=tuple(icons[1:])))

    if app.program is None:
        return files

    # The folder the program lives in: the outermost one named after it.
    folder = None
    for parent in app.program.parents:
        if parent == HOME or os.path.ismount(parent) or not _writable(parent):
            break
        if parent in LEFTOVER_ROOTS or parent.name.lower() in GENERIC_DIRS | VENDOR_DIRS:
            continue
        if _normalize(parent.name.lstrip(".")) in {_normalize(p) for p in PROTECTED}:
            continue
        match = _matches(parent, strong, weak)
        if match:
            folder = (parent, match)

    if app.source == "appimage":
        add(app.program, True)
    elif folder is None:
        # A lone program in a shared folder like ~/.local/bin is the whole install;
        # anywhere else it is probably part of a bigger installation.
        alone = app.program.parent in PROGRAM_DIRS
        add(app.program, alone, "" if alone else "Part of a bigger installation.")
    if folder is not None:
        path, match = folder
        # AppImages often keep their data (downloads, models, …) next to them.
        certain = match == "strong" and app.source != "appimage"
        add(path, certain, "" if certain else "Deletes everything in this folder.")
    return files


def find_leftovers(app: App, installed: set[str] | None = None) -> list[Leftover]:
    strong, weak = search_terms(app)
    if installed is None:
        installed = all_packages()
    other_packages = {_normalize(p) for p in installed} - {_normalize(app.package)}

    found: dict[Path, Leftover] = {}

    def check(path: Path) -> bool:
        names = _entry_names(path.name)
        if _normalize(path.name.lstrip(".")) in {_normalize(p) for p in PROTECTED}:
            return False
        if names & strong:
            certain = not (names & other_packages)
        elif names & weak:
            certain = False
        else:
            return False
        if path not in found:
            found[path] = Leftover(path, path_size(path), certain)
        return True

    def scan(directory: Path, hidden_only: bool) -> None:
        try:
            entries = list(directory.iterdir())
        except OSError:
            return
        for entry in entries:
            if hidden_only and not entry.name.startswith("."):
                continue
            if check(entry):
                continue
            if entry.name.lower() in VENDOR_DIRS and entry.is_dir() and not entry.is_symlink():
                scan(entry, hidden_only=False)

    for root in LEFTOVER_ROOTS:
        scan(root, hidden_only=(root == HOME))

    if app.source == "flatpak":
        var_app = HOME / ".var" / "app" / app.package
        if var_app.exists():
            found[var_app] = Leftover(var_app, path_size(var_app), True)

    # Drop entries nested inside another found entry.
    paths = sorted(found)
    result = [found[p] for p in paths
              if not any(p != q and q in p.parents for q in paths)]
    result.sort(key=lambda l: (not l.certain, l.display.lower()))
    return result


def _pacman_print(args: list[str]) -> tuple[list[str], str]:
    result = _run(["pacman", *args, "--print", "--print-format", "%n"])
    if result.returncode != 0:
        return [], (result.stderr or result.stdout).strip()
    return result.stdout.split(), ""


def build_plan(apps: list[App]) -> Plan:
    plan = Plan(list(apps))
    targets = plan.targets
    if targets:
        packages, error = _pacman_print(["-Rs", *targets])
        if error:
            # Something depends on the packages: try a cascading removal.
            cascade, cascade_error = _pacman_print(["-Rcs", *targets])
            if cascade_error:
                plan.error = cascade_error
            else:
                direct = set(_pacman_print(["-Rdds", *targets])[0])
                plan.packages = [p for p in cascade if p in direct] or targets
                plan.dependents = [p for p in cascade if p not in direct]
        else:
            plan.packages = packages
    plan.flatpaks = list({a.package: a for a in apps if a.source == "flatpak"}.values())

    installed = all_packages()
    seen: set[Path] = set()
    for app in apps:
        program = program_files(app)
        covered = [f.path for f in program]
        others = [l for l in find_leftovers(app, installed)
                  if not any(l.path == p or p in l.path.parents for p in covered)]
        override = user_application_dir() / app.desktop_id
        if not app.from_user_menu and override.is_file():
            others.insert(0, Leftover(override, path_size(override), True))
        own = [l for l in program + others if l.path not in seen]
        seen.update(l.path for l in own)
        plan.leftovers[app.desktop_id] = own
    return plan


@dataclass
class Step:
    command: list[str]
    apps: list[App]        # applications removed by this command
    detached: bool = False  # hand over and don't wait (Steam shows its own dialog)


def removal_steps(plan: Plan, include_dependents: bool) -> list[Step]:
    """Commands that remove the packages: one pacman call for all pacman
    packages (a single password prompt), one flatpak call per scope and one
    Steam uninstall dialog per game."""
    steps: list[Step] = []
    targets = plan.targets
    if targets and not plan.error:
        flags = "-Rcns" if include_dependents and plan.dependents else "-Rns"
        steps.append(Step(["pkexec", "pacman", flags, "--noconfirm", *targets],
                          [a for a in plan.apps if a.is_package]))
    for scope in ("user", "system"):
        ids = [a.package for a in plan.flatpaks if (a.flatpak_scope == "user") == (scope == "user")]
        if ids:
            steps.append(Step(["flatpak", "uninstall", f"--{scope}", "-y", "--noninteractive",
                               "--delete-data", *ids],
                              [a for a in plan.apps if a.package in ids]))
    games: dict[str, list[App]] = {}
    for game in plan.steam_games:
        games.setdefault(game.package, []).append(game)
    for game_id, entries in games.items():
        steps.append(Step(["steam", f"steam://uninstall/{game_id}"], entries, detached=True))
    return steps


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"
