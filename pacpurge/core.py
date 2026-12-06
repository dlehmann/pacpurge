"""Core logic: discover installed applications, map them to packages and
find leftover files in the user's home directory."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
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

PACPURGE_ACTION_ID = "pacpurge-uninstall"
PACPURGE_MARKER = "X-Pacpurge-Source"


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
    source: str                # "pacman", "aur" or "flatpak"
    package: str               # pacman package name or flatpak app id
    size: int = 0              # installed size in bytes
    flatpak_scope: str = ""    # "user" or "system"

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


def is_generated_override(path: Path) -> bool:
    return PACPURGE_MARKER in parse_desktop_file(path)


def list_apps() -> list[App]:
    """Return all visible applications that belong to a pacman package or
    a flatpak. Desktop files shadowed by an earlier directory are skipped."""
    seen: set[str] = set()
    candidates: list[tuple[str, Path, dict[str, str]]] = []
    for base in application_dirs():
        for path in sorted(base.rglob("*.desktop")):
            desktop_id = _desktop_id(path, base)
            if desktop_id in seen:
                continue
            entry = parse_desktop_file(path)
            if PACPURGE_MARKER in entry:
                # Our own override: use the original file instead.
                original = Path(entry[PACPURGE_MARKER])
                if not original.exists():
                    continue
                path, entry = original, parse_desktop_file(original)
            seen.add(desktop_id)
            if entry.get("Type") != "Application":
                continue
            if entry.get("NoDisplay", "").lower() == "true" or entry.get("Hidden", "").lower() == "true":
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

    @property
    def display(self) -> str:
        try:
            return "~/" + str(self.path.relative_to(HOME))
        except ValueError:
            return str(self.path)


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
    def targets(self) -> list[str]:
        """pacman packages that were asked for (one per selected app)."""
        return list(dict.fromkeys(a.package for a in self.apps if a.source != "flatpak"))

    @property
    def size(self) -> int:
        seen: dict[str, int] = {a.package: a.size for a in self.apps}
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
    else:
        pkg = app.package
        strong.add(_normalize(pkg))
        for suffix in ("-bin", "-git", "-appimage", "-beta", "-nightly"):
            if pkg.endswith(suffix):
                strong.add(_normalize(pkg.removesuffix(suffix)))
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
        own = [l for l in find_leftovers(app, installed) if l.path not in seen]
        seen.update(l.path for l in own)
        plan.leftovers[app.desktop_id] = own
    return plan


@dataclass
class Step:
    command: list[str]
    apps: list[App]        # applications removed by this command


def removal_steps(plan: Plan, include_dependents: bool) -> list[Step]:
    """Commands that remove the packages: one pacman call for all pacman
    packages (a single password prompt) and one flatpak call per scope."""
    steps: list[Step] = []
    targets = plan.targets
    if targets and not plan.error:
        flags = "-Rcns" if include_dependents and plan.dependents else "-Rns"
        steps.append(Step(["pkexec", "pacman", flags, "--noconfirm", *targets],
                          [a for a in plan.apps if a.source != "flatpak"]))
    for scope in ("user", "system"):
        ids = [a.package for a in plan.flatpaks if (a.flatpak_scope == "user") == (scope == "user")]
        if ids:
            steps.append(Step(["flatpak", "uninstall", f"--{scope}", "-y", "--noninteractive",
                               "--delete-data", *ids],
                              [a for a in plan.apps if a.package in ids]))
    return steps


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"
