"""Small widget helpers shared by the windows."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont, QIcon, QPalette
from PySide6.QtWidgets import QLabel

from . import core


def app_icon(name: str) -> QIcon:
    if name and Path(name).is_absolute():
        return QIcon(name)
    return QIcon.fromTheme(name, QIcon.fromTheme("application-x-executable"))


def secondary_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
    return label


def bold_label(text: str) -> QLabel:
    label = QLabel(text)
    bold = label.font()
    bold.setWeight(QFont.Weight.DemiBold)
    label.setFont(bold)
    return label


def names(apps: list[core.App]) -> str:
    return ", ".join(a.name for a in apps)
