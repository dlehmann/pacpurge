"""Start menu integration.

Plasma shows the "Desktop Actions" of a .desktop file in the right-click menu
of the start menu. To add "Uninstall completely" to every application, we
write a copy of each application's .desktop file to
~/.local/share/applications (which takes precedence over the system copy)
with one extra action. Every generated copy carries a marker key pointing to
the original file, so pacpurge only ever touches files it created itself.

A systemd user path unit calls `pacpurge --sync` whenever the system's
application directories change, so the copies follow package updates and
disappear when an application is removed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import core
from .i18n import GERMAN

USER_APPS = Path(os.environ.get("XDG_DATA_HOME", core.HOME / ".local/share")) / "applications"
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", core.HOME / ".local/state")) / "pacpurge"
FLAG = STATE_DIR / "integration-enabled"
SYNC_UNIT = "pacpurge-sync.path"


def is_enabled() -> bool:
    return FLAG.exists()


def _override_text(app: core.App) -> str | None:
    try:
        lines = app.desktop_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None

    out: list[str] = []
    in_entry = False
    has_actions = False

    def close_entry() -> None:
        if not has_actions:
            out.append(f"Actions={core.PACPURGE_ACTION_ID};")
        out.append(f"{core.PACPURGE_MARKER}={app.desktop_path}")

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            if in_entry:
                close_entry()
            in_entry = stripped == "[Desktop Entry]"
            out.append(line)
            continue
        if in_entry and stripped.split("=", 1)[0].strip() == "Actions":
            value = stripped.split("=", 1)[1].strip()
            if value and not value.endswith(";"):
                value += ";"
            out.append(f"Actions={value}{core.PACPURGE_ACTION_ID};")
            has_actions = True
            continue
        out.append(line)
    if in_entry:
        close_entry()

    name_en = "Uninstall completely"
    out += [
        "",
        f"[Desktop Action {core.PACPURGE_ACTION_ID}]",
        f"Name={name_en}",
        f"Name[de]={GERMAN[name_en]}",
        "Icon=pacpurge",
        f"Exec=pacpurge --uninstall {app.desktop_id}",
        "",
    ]
    return "\n".join(out)


def generated_files() -> list[Path]:
    if not USER_APPS.is_dir():
        return []
    return [p for p in USER_APPS.glob("*.desktop") if core.is_generated_override(p)]


def _refresh_menu() -> None:
    for tool in ("kbuildsycoca6", "kbuildsycoca5"):
        if shutil.which(tool):
            subprocess.Popen([tool], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return


def sync() -> int:
    """Bring the generated copies in line with the installed applications.
    Returns the number of copies present afterwards."""
    if not is_enabled():
        return 0
    USER_APPS.mkdir(parents=True, exist_ok=True)
    apps = {a.desktop_id: a for a in core.list_apps()}

    for path in generated_files():
        if path.name not in apps:
            path.unlink(missing_ok=True)

    count = 0
    for desktop_id, app in apps.items():
        target = USER_APPS / desktop_id
        if target.exists() and not core.is_generated_override(target):
            continue  # the user's own customised copy: leave it alone
        text = _override_text(app)
        if text is None:
            continue
        if not target.exists() or target.read_text(encoding="utf-8") != text:
            target.write_text(text, encoding="utf-8")
        count += 1
    _refresh_menu()
    return count


def _systemctl(*args: str) -> None:
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", *args, SYNC_UNIT],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def enable() -> int:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    FLAG.touch()
    count = sync()
    _systemctl("enable", "--now")
    return count


def disable() -> None:
    _systemctl("disable", "--now")
    FLAG.unlink(missing_ok=True)
    for path in generated_files():
        path.unlink(missing_ok=True)
    _refresh_menu()


def remove_override(desktop_id: str) -> None:
    path = USER_APPS / desktop_id
    if path.exists() and core.is_generated_override(path):
        path.unlink(missing_ok=True)
        _refresh_menu()
