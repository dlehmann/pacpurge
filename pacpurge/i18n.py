"""Minimal translation support. Source strings are English; a German
translation is used automatically when the system language is German."""

import os

GERMAN = {
    "Search programs, e.g. steam": "Programm suchen, z. B. steam",
    "Reload list": "Liste neu laden",
    "{n} programs": "{n} Programme",
    "Uninstall {name}…": "{name} deinstallieren…",
    "Select programs": "Programme auswählen",
    "{n} selected": "{n} ausgewählt",
    "Clear selection": "Auswahl aufheben",
    "Uninstall {n} programs…": "{n} Programme deinstallieren…",
    "Remove {n} programs completely": "{n} Programme vollständig entfernen",
    "Packages": "Pakete",
    "Remove {n} packages": "{n} Pakete entfernen",
    "(plus {n} unneeded dependencies)": "(plus {n} nicht mehr benötigte Abhängigkeiten)",
    "Remove {name} completely": "{name} vollständig entfernen",
    "Package": "Paket",
    "Remove {pkg}, including unneeded dependencies ({n})":
        "{pkg} entfernen, inkl. nicht mehr benötigter Abhängigkeiten ({n})",
    "Remove {pkg}": "{pkg} entfernen",
    "Remove flatpak {pkg} including its sandbox data":
        "Flatpak {pkg} samt Sandbox-Daten entfernen",
    "Also remove packages that depend on it: {pkgs}":
        "Auch Pakete entfernen, die davon abhängen: {pkgs}",
    "Leftovers found in your home folder": "Gefundene Reste in deinem Home-Ordner",
    "No leftovers found.": "Keine Reste gefunden.",
    "unsure": "unsicher",
    "May belong to another program. Check before removing.":
        "Gehört eventuell zu einem anderen Programm. Vor dem Entfernen prüfen.",
    "Move leftovers to the trash instead of deleting them permanently":
        "Reste in den Papierkorb verschieben statt endgültig löschen",
    "Space freed: about {size}": "Frei werdend: ca. {size}",
    "Cancel": "Abbrechen",
    "Remove": "Entfernen",
    "Scanning…": "Suche läuft…",
    "Loading programs…": "Programme werden geladen…",
    "The package could not be removed:": "Das Paket konnte nicht entfernt werden:",
    "Could not remove: {path}": "Konnte nicht entfernt werden: {path}",
    "Program not found: {id}": "Programm nicht gefunden: {id}",
    "Nothing selected.": "Nichts ausgewählt.",
    # progress view
    "Removing {names}…": "{names} werden entfernt…",
    "Step {i} of {n}": "Schritt {i} von {n}",
    "Confirm with your password": "Mit deinem Passwort bestätigen",
    "Password confirmed": "Passwort bestätigt",
    "The password prompt was cancelled.": "Die Passwortabfrage wurde abgebrochen.",
    "Remove 1 package": "1 Paket entfernen",
    "Remove 1 flatpak": "1 Flatpak entfernen",
    "Remove {n} flatpaks": "{n} Flatpaks entfernen",
    "Running system hooks…": "System-Hooks werden ausgeführt…",
    "{what} · {i} of {n}": "{what} · {i} von {n}",
    "Failed for {names}. See the details below.":
        "Fehlgeschlagen für {names}. Mehr dazu in den Details.",
    "Move 1 leftover to the trash": "1 Rest in den Papierkorb verschieben",
    "Move {n} leftovers to the trash": "{n} Reste in den Papierkorb verschieben",
    "Delete 1 leftover": "1 Rest löschen",
    "Delete {n} leftovers": "{n} Reste löschen",
    "Skipped because the programs are still installed.":
        "Übersprungen, weil die Programme noch installiert sind.",
    "{n} of them could not be removed.": "{n} davon konnten nicht entfernt werden.",
    "Keep this window open until it's done.": "Lass dieses Fenster offen, bis alles fertig ist.",
    "Details": "Details",
    "Open trash": "Papierkorb öffnen",
    "Close": "Schließen",
    "Nothing was removed": "Nichts wurde entfernt",
    "{name} was removed": "{name} wurde entfernt",
    "{n} programs removed": "{n} Programme entfernt",
    "{done} of {n} programs removed": "{done} von {n} Programmen entfernt",
    "{size} freed": "{size} freigegeben",
    "leftovers are in the trash": "Reste liegen im Papierkorb",
    "still installed": "noch installiert",
    "1 leftover": "1 Rest",
    "{n} leftovers": "{n} Reste",
    "The password prompt was cancelled, so {names} stayed installed.":
        "Die Passwortabfrage wurde abgebrochen. Nicht entfernt: {names}.",
    "{names} could not be removed. The details show why.":
        "Nicht entfernt: {names}. Die Details zeigen, warum.",
    # applications from the user's own menu folder
    "Manual": "Manuell",
    "Web app": "Web-App",
    "Menu entry": "Menüeintrag",
    "menu entry": "Menüeintrag",
    "icon": "Icon",
    "program": "Programm",
    "Files in your home folder": "Dateien in deinem Home-Ordner",
    "Part of a bigger installation.": "Teil einer größeren Installation.",
    "Deletes everything in this folder.": "Löscht alles in diesem Ordner.",
    "Your browser keeps {name} in its app list. Remove it at chrome://apps as well to "
    "delete its data there.":
        "Dein Browser führt {name} weiter in seiner App-Liste. Entferne die App auch unter "
        "chrome://apps, um ihre Daten dort zu löschen.",
    "pacpurge can only remove the menu entry of {name}, not the program it starts.":
        "pacpurge kann nur den Menüeintrag von {name} entfernen, nicht das Programm, "
        "das er startet.",
    "Uninstall {name} with Steam (Steam asks you to confirm)":
        "{name} über Steam deinstallieren (Steam fragt noch einmal nach)",
    "Uninstall {n} Steam games with Steam": "{n} Steam-Spiele über Steam deinstallieren",
    "Uninstall 1 Steam game with Steam": "1 Steam-Spiel über Steam deinstallieren",
    "Uninstall {name} with Steam": "{name} über Steam deinstallieren",
    "Steam asks you to confirm.": "Steam fragt noch einmal nach.",
    "Steam could not be started.": "Steam konnte nicht gestartet werden.",
    "Steam could not be started, so {names} stayed installed.":
        "Steam konnte nicht gestartet werden. Nicht entfernt: {names}.",
    "handed over to Steam": "an Steam übergeben",
    "Move 1 file to the trash": "1 Datei in den Papierkorb verschieben",
    "Move {n} files to the trash": "{n} Dateien in den Papierkorb verschieben",
    "Delete 1 file": "1 Datei löschen",
    "Delete {n} files": "{n} Dateien löschen",
    "1 file": "1 Datei",
    "{n} files": "{n} Dateien",
}

_lang = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES")
         or os.environ.get("LANG") or "")
_table = GERMAN if _lang.startswith("de") else {}


def tr(text: str, **kwargs) -> str:
    result = _table.get(text, text)
    return result.format(**kwargs) if kwargs else result
