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
    "Removing…": "Wird entfernt…",
    "Removing failed or was cancelled for: {names}. Their leftovers were not touched.":
        "Entfernen fehlgeschlagen oder abgebrochen für: {names}. "
        "Deren Reste wurden nicht angefasst.",
    "Removed: {names}": "Entfernt: {names}",
    "Show in start menu context menu": "Im Rechtsklick-Menü des Startmenüs anzeigen",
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
    "{name} was removed.": "{name} wurde entfernt.",
    "Removal failed": "Entfernen fehlgeschlagen",
    "The package could not be removed:": "Das Paket konnte nicht entfernt werden:",
    "Could not remove: {path}": "Konnte nicht entfernt werden: {path}",
    "Program not found: {id}": "Programm nicht gefunden: {id}",
    "Uninstall completely": "Vollständig deinstallieren",
    "Nothing selected.": "Nichts ausgewählt.",
}

_lang = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES")
         or os.environ.get("LANG") or "")
_table = GERMAN if _lang.startswith("de") else {}


def tr(text: str, **kwargs) -> str:
    result = _table.get(text, text)
    return result.format(**kwargs) if kwargs else result
