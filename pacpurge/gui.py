"""Qt user interface."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QFile, QObject, QProcess, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont, QIcon, QPalette
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPushButton, QScrollArea, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from . import core, integration
from .i18n import tr

APP_ICON = "pacpurge"


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

class _Worker(QObject):
    finished = Signal(object)

    def __init__(self, fn: Callable[[], object]):
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        self.finished.emit(self._fn())


def run_in_thread(parent: QObject, fn: Callable[[], object],
                  done: Callable[[object], None]) -> None:
    """Run fn in a background thread and call done(result) in the GUI thread."""
    thread = QThread(parent)
    worker = _Worker(fn)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    worker.finished.connect(done)
    worker.finished.connect(thread.quit)
    thread.finished.connect(worker.deleteLater)
    thread.finished.connect(thread.deleteLater)
    parent._workers = getattr(parent, "_workers", []) + [worker]  # keep alive
    thread.start()


def app_icon(name: str) -> QIcon:
    if name and Path(name).is_absolute():
        return QIcon(name)
    return QIcon.fromTheme(name, QIcon.fromTheme("application-x-executable"))


def pacpurge_icon() -> QIcon:
    """The installed theme icon, or the one from the source tree when running
    without installing (e.g. `python -m pacpurge`)."""
    source_icon = Path(__file__).resolve().parent.parent / "data" / "pacpurge.svg"
    fallback = QIcon(str(source_icon)) if source_icon.is_file() else QIcon.fromTheme("edit-delete")
    return QIcon.fromTheme(APP_ICON, fallback)


def secondary_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
    return label


def pill(text: str, warning: bool = False) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * 0.85)
    label.setFont(font)
    color = "#b07d10" if warning else "palette(text)"
    label.setStyleSheet(
        f"QLabel {{ color: {color}; background: transparent;"
        " border: 1px solid rgba(127, 127, 127, 0.55); border-radius: 6px; padding: 1px 8px; }"
    )
    return label


SOURCE_LABELS = {"pacman": "pacman", "aur": "AUR", "flatpak": "Flatpak"}


# --------------------------------------------------------------------------
# Main window
# --------------------------------------------------------------------------

class AppRow(QWidget):
    def __init__(self, app: core.App):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 12, 6)
        layout.setSpacing(12)

        self.check = QCheckBox()
        layout.addWidget(self.check)

        icon = QLabel()
        icon.setPixmap(app_icon(app.icon).pixmap(32, 32))
        layout.addWidget(icon)

        text = QVBoxLayout()
        text.setSpacing(0)
        name = QLabel(app.name)
        bold = name.font()
        bold.setWeight(QFont.Weight.DemiBold)
        name.setFont(bold)
        text.addWidget(name)
        details = app.package + (f" · {core.human_size(app.size)}" if app.size else "")
        text.addWidget(secondary_label(details))
        layout.addLayout(text, 1)

        layout.addWidget(pill(SOURCE_LABELS.get(app.source, app.source)), 0,
                         Qt.AlignmentFlag.AlignVCenter)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("pacpurge")
        self.setWindowIcon(pacpurge_icon())
        self.resize(560, 640)
        self.apps: list[core.App] = []
        self.rows: dict[str, AppRow] = {}

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(12, 12, 12, 12)

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search programs, e.g. steam"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        top.addWidget(self.search)
        reload_button = QToolButton()
        reload_button.setIcon(QIcon.fromTheme("view-refresh"))
        reload_button.setToolTip(tr("Reload list"))
        reload_button.clicked.connect(self.load)
        top.addWidget(reload_button)
        layout.addLayout(top)

        self.stack = QStackedWidget()
        self.list = QListWidget()
        self.list.setIconSize(QSize(32, 32))
        # A click anywhere on a row ticks its checkbox.
        self.list.itemClicked.connect(self.toggle_item)
        self.loading = QLabel(tr("Loading programs…"))
        self.loading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.loading)
        self.stack.addWidget(self.list)
        layout.addWidget(self.stack, 1)

        self.integration_box = QCheckBox(tr("Show in start menu context menu"))
        self.integration_box.setChecked(integration.is_enabled())
        self.integration_box.toggled.connect(self.toggle_integration)
        layout.addWidget(self.integration_box)

        bottom = QHBoxLayout()
        self.count = secondary_label("")
        bottom.addWidget(self.count)
        bottom.addStretch()
        self.clear_button = QPushButton(tr("Clear selection"))
        self.clear_button.setFlat(True)
        self.clear_button.clicked.connect(self.clear_selection)
        bottom.addWidget(self.clear_button)
        self.button = QPushButton(QIcon.fromTheme("edit-delete"), tr("Select programs"))
        self.button.clicked.connect(self.uninstall)
        bottom.addWidget(self.button)
        layout.addLayout(bottom)

        self.setCentralWidget(central)
        self.load()

    def load(self) -> None:
        self.stack.setCurrentWidget(self.loading)
        run_in_thread(self, core.list_apps, self.on_loaded)

    def on_loaded(self, apps: list[core.App]) -> None:
        self.apps = apps
        self.rows = {}
        self.list.clear()
        for app in apps:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, app)
            row = AppRow(app)
            row.check.toggled.connect(self.update_selection)
            self.rows[app.desktop_id] = row
            item.setSizeHint(row.sizeHint())
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        self.stack.setCurrentWidget(self.list)
        self.apply_filter(self.search.text())

    def toggle_item(self, item: QListWidgetItem) -> None:
        app: core.App = item.data(Qt.ItemDataRole.UserRole)
        self.rows[app.desktop_id].check.toggle()

    def apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self.list.count()):
            item = self.list.item(i)
            app: core.App = item.data(Qt.ItemDataRole.UserRole)
            item.setHidden(bool(needle) and needle not in app.name.lower()
                           and needle not in app.package.lower())
        self.update_selection()

    def checked_apps(self) -> list[core.App]:
        return [a for a in self.apps if a.desktop_id in self.rows
                and self.rows[a.desktop_id].check.isChecked()]

    def update_selection(self, *_args) -> None:
        visible = sum(not self.list.item(i).isHidden() for i in range(self.list.count()))
        apps = self.checked_apps()
        text = tr("{n} programs", n=visible)
        if apps:
            text += " · " + tr("{n} selected", n=len(apps))
        self.count.setText(text)
        self.clear_button.setVisible(bool(apps))
        self.button.setEnabled(bool(apps))
        if not apps:
            self.button.setText(tr("Select programs"))
        elif len(apps) == 1:
            self.button.setText(tr("Uninstall {name}…", name=apps[0].name))
        else:
            self.button.setText(tr("Uninstall {n} programs…", n=len(apps)))

    def clear_selection(self) -> None:
        for row in self.rows.values():
            row.check.setChecked(False)

    def uninstall(self) -> None:
        apps = self.checked_apps()
        if not apps:
            return
        dialog = PlanDialog(apps, self)
        dialog.exec()
        if dialog.removed:
            self.load()

    def toggle_integration(self, checked: bool) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            integration.enable() if checked else integration.disable()
        finally:
            QApplication.restoreOverrideCursor()


# --------------------------------------------------------------------------
# Confirmation dialog
# --------------------------------------------------------------------------

def bold_label(text: str) -> QLabel:
    label = QLabel(text)
    bold = label.font()
    bold.setWeight(QFont.Weight.DemiBold)
    label.setFont(bold)
    return label


def section_title(icon: str, text: str) -> QWidget:
    widget = QWidget()
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 8, 0, 2)
    pic = QLabel()
    pic.setPixmap(QIcon.fromTheme(icon).pixmap(16, 16))
    layout.addWidget(pic)
    layout.addWidget(bold_label(text), 1)
    return widget


def names(apps: list[core.App]) -> str:
    return ", ".join(a.name for a in apps)


class PlanDialog(QDialog):
    def __init__(self, apps: list[core.App], parent: QWidget | None = None):
        super().__init__(parent)
        self.apps = apps
        self.plan: core.Plan | None = None
        self.removed = False
        self.package_box: QCheckBox | None = None
        self.dependents_box: QCheckBox | None = None
        self.leftover_boxes: list[tuple[QCheckBox, core.Leftover, core.App]] = []
        if len(apps) == 1:
            self.setWindowTitle(tr("Remove {name} completely", name=apps[0].name))
            self.setWindowIcon(app_icon(apps[0].icon))
        else:
            self.setWindowTitle(tr("Remove {n} programs completely", n=len(apps)))
        self.resize(580, 480 if len(apps) == 1 else 560)

        self.layout_ = QVBoxLayout(self)
        self.status = QLabel(tr("Scanning…"))
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout_.addWidget(self.status, 1)
        run_in_thread(self, lambda: core.build_plan(apps), self.on_plan)

    # -- building the view ---------------------------------------------
    def header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        if len(self.apps) == 1:
            app = self.apps[0]
            icon = QLabel()
            icon.setPixmap(app_icon(app.icon).pixmap(48, 48))
            header.addWidget(icon)
            header.addWidget(QLabel(f"<b>{app.name}</b><br>{app.package} · "
                                    f"{SOURCE_LABELS.get(app.source, app.source)}"), 1)
        else:
            for app in self.apps[:8]:
                icon = QLabel()
                icon.setPixmap(app_icon(app.icon).pixmap(32, 32))
                icon.setToolTip(app.name)
                header.addWidget(icon)
            label = QLabel(names(self.apps))
            label.setWordWrap(True)
            header.addWidget(label, 1)
        return header

    def package_text(self, plan: core.Plan) -> str:
        if len(self.apps) == 1:
            app = self.apps[0]
            if app.source == "flatpak":
                return tr("Remove flatpak {pkg} including its sandbox data", pkg=app.package)
            if len(plan.packages) > 1:
                return tr("Remove {pkg}, including unneeded dependencies ({n})",
                          pkg=app.package, n=len(plan.packages) - 1)
            return tr("Remove {pkg}", pkg=app.package)
        pkgs = plan.targets + [a.package for a in plan.flatpaks]
        text = tr("Remove {n} packages", n=len(pkgs))
        extra = len(plan.packages) - len(plan.targets)
        if extra > 0:
            text += " " + tr("(plus {n} unneeded dependencies)", n=extra)
        return text

    def on_plan(self, plan: core.Plan) -> None:
        self.plan = plan
        self.status.hide()
        lay = self.layout_
        lay.addLayout(self.header())

        lay.addWidget(section_title("package-x-generic",
                                    tr("Package") if len(self.apps) == 1 else tr("Packages")))
        if plan.error:
            err = QLabel(f"{tr('The package could not be removed:')}\n{plan.error}")
            err.setWordWrap(True)
            err.setStyleSheet("color: #d0453a;")
            lay.addWidget(err)
        if not plan.error or plan.flatpaks:
            self.package_box = QCheckBox(self.package_text(plan))
            self.package_box.setChecked(True)
            if plan.packages:
                self.package_box.setToolTip("\n".join(plan.packages))
            lay.addWidget(self.package_box)
            if len(self.apps) > 1:
                listing = secondary_label(", ".join(plan.packages + [a.package for a in plan.flatpaks]))
                listing.setWordWrap(True)
                listing.setContentsMargins(26, 0, 0, 0)
                lay.addWidget(listing)
        if plan.dependents:
            self.dependents_box = QCheckBox(
                tr("Also remove packages that depend on it: {pkgs}",
                   pkgs=", ".join(plan.dependents)))
            # A long list is unusual and deserves a closer look by the user.
            self.dependents_box.setChecked(len(plan.dependents) <= 3)
            self.dependents_box.setToolTip("\n".join(plan.dependents))
            lay.addWidget(self.dependents_box)
            if self.package_box is not None:
                self.package_box.toggled.connect(self.dependents_box.setEnabled)

        lay.addWidget(section_title("folder", tr("Leftovers found in your home folder")))
        if any(plan.leftovers.values()):
            frame = QFrame()
            inner = QVBoxLayout(frame)
            inner.setContentsMargins(8, 4, 8, 4)
            mono = QFont("monospace")
            mono.setStyleHint(QFont.StyleHint.Monospace)
            for app in self.apps:
                leftovers = plan.leftovers.get(app.desktop_id, [])
                if not leftovers:
                    continue
                if len(self.apps) > 1:
                    title = QHBoxLayout()
                    icon = QLabel()
                    icon.setPixmap(app_icon(app.icon).pixmap(16, 16))
                    title.addWidget(icon)
                    title.addWidget(bold_label(app.name), 1)
                    inner.addSpacing(4)
                    inner.addLayout(title)
                for leftover in leftovers:
                    row = QHBoxLayout()
                    if len(self.apps) > 1:
                        row.addSpacing(20)
                    box = QCheckBox(leftover.display)
                    box.setFont(mono)
                    box.setChecked(leftover.certain)
                    box.toggled.connect(self.update_summary)
                    row.addWidget(box, 1)
                    if not leftover.certain:
                        tag = pill(tr("unsure"), warning=True)
                        tag.setToolTip(tr("May belong to another program. Check before removing."))
                        box.setToolTip(tag.toolTip())
                        row.addWidget(tag)
                    row.addWidget(secondary_label(core.human_size(leftover.size)))
                    inner.addLayout(row)
                    self.leftover_boxes.append((box, leftover, app))
            inner.addStretch(1)
            scroll = QScrollArea()
            scroll.setWidget(frame)
            scroll.setWidgetResizable(True)
            lay.addWidget(scroll, 1)
        else:
            lay.addWidget(secondary_label(tr("No leftovers found.")))
            lay.addStretch(1)

        self.trash_box = QCheckBox(
            tr("Move leftovers to the trash instead of deleting them permanently"))
        self.trash_box.setChecked(True)
        lay.addWidget(self.trash_box)

        bottom = QHBoxLayout()
        self.summary = secondary_label("")
        bottom.addWidget(self.summary, 1)
        cancel = QPushButton(QIcon.fromTheme("dialog-cancel"), tr("Cancel"))
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        self.remove_button = QPushButton(QIcon.fromTheme("edit-delete"), tr("Remove"))
        self.remove_button.setDefault(True)
        self.remove_button.clicked.connect(self.remove)
        bottom.addWidget(self.remove_button)
        lay.addLayout(bottom)

        if self.package_box is not None:
            self.package_box.toggled.connect(self.update_summary)
        self.update_summary()

    def update_summary(self, *_args) -> None:
        size = sum(l.size for box, l, _ in self.leftover_boxes if box.isChecked())
        if self.package_box is not None and self.package_box.isChecked():
            size += self.plan.size
        self.summary.setText(tr("Space freed: about {size}", size=core.human_size(size)))

    # -- removal ---------------------------------------------------------
    def remove(self) -> None:
        remove_packages = self.package_box is not None and self.package_box.isChecked()
        leftovers = [(l, app) for box, l, app in self.leftover_boxes if box.isChecked()]
        if not remove_packages and not leftovers:
            QMessageBox.information(self, self.windowTitle(), tr("Nothing selected."))
            return
        self.remove_button.setEnabled(False)
        self.remove_button.setText(tr("Removing…"))
        self._leftovers = leftovers
        self._failed_apps: set[str] = set()
        self._steps: list[core.Step] = []
        if remove_packages:
            include_dependents = bool(self.dependents_box and self.dependents_box.isChecked())
            self._steps = core.removal_steps(self.plan, include_dependents)
        self.next_step()

    def next_step(self) -> None:
        if not self._steps:
            self.finish_leftovers()
            return
        self._step = self._steps.pop(0)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.finished.connect(self.on_step_finished)
        self.process.start(self._step.command[0], self._step.command[1:])

    def on_step_finished(self, exit_code: int, _status) -> None:
        output = bytes(self.process.readAll()).decode(errors="replace").strip()
        if exit_code != 0:
            self._failed_apps.update(a.desktop_id for a in self._step.apps)
            box = QMessageBox(QMessageBox.Icon.Warning, tr("Removal failed"),
                              tr("Removing failed or was cancelled for: {names}. "
                                 "Their leftovers were not touched.",
                                 names=names(self._step.apps)), parent=self)
            if output:
                box.setDetailedText(output)
            box.exec()
        else:
            self.removed = True
            for app in self._step.apps:
                integration.remove_override(app.desktop_id)
        self.next_step()

    def finish_leftovers(self) -> None:
        failed = []
        use_trash = self.trash_box.isChecked()
        for leftover, app in self._leftovers:
            if app.desktop_id in self._failed_apps:
                continue
            path = leftover.path
            ok = False
            if use_trash:
                result = QFile.moveToTrash(str(path))
                ok = result[0] if isinstance(result, tuple) else bool(result)
            elif path.exists():
                try:
                    if path.is_dir() and not path.is_symlink():
                        shutil.rmtree(path)
                    else:
                        path.unlink()
                    ok = True
                except OSError:
                    ok = False
            if not ok and path.exists():
                failed.append(leftover.display)
            else:
                self.removed = True
        done = [a for a in self.apps if a.desktop_id not in self._failed_apps]
        if not done:
            self.remove_button.setEnabled(True)
            self.remove_button.setText(tr("Remove"))
            return
        if len(done) == 1:
            message = tr("{name} was removed.", name=done[0].name)
        else:
            message = tr("Removed: {names}", names=names(done))
        if failed:
            message += "\n\n" + "\n".join(tr("Could not remove: {path}", path=p) for p in failed)
            QMessageBox.warning(self, self.windowTitle(), message)
        else:
            QMessageBox.information(self, self.windowTitle(), message)
        self.accept()


# --------------------------------------------------------------------------
# Entry points
# --------------------------------------------------------------------------

def make_app(argv: list[str]) -> QApplication:
    qt_app = QApplication.instance() or QApplication(argv)
    qt_app.setApplicationName("pacpurge")
    qt_app.setDesktopFileName("pacpurge")
    return qt_app


def run_main(argv: list[str]) -> int:
    qt_app = make_app(argv)
    window = MainWindow()
    window.show()
    return qt_app.exec()


def run_uninstall(argv: list[str], desktop_ids: list[str]) -> int:
    make_app(argv)
    apps = []
    for desktop_id in desktop_ids:
        app = core.find_app(desktop_id)
        if app is None:
            QMessageBox.warning(None, "pacpurge", tr("Program not found: {id}", id=desktop_id))
            return 1
        apps.append(app)
    PlanDialog(apps).exec()
    return 0


def take_screenshots(argv: list[str], out_dir: str, desktop_ids: list[str]) -> int:
    """Render the main window with desktop_ids ticked and the matching dialog
    into PNG files (used for the README)."""
    qt_app = make_app(argv)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    window = MainWindow()
    window.show()

    def wait_for(predicate: Callable[[], bool], then: Callable[[], None]) -> None:
        if predicate():
            then()
        else:
            QTimer.singleShot(100, lambda: wait_for(predicate, then))

    def shoot_main() -> None:
        last = None
        for i in range(window.list.count()):
            app = window.list.item(i).data(Qt.ItemDataRole.UserRole)
            if app.desktop_id in desktop_ids:
                window.rows[app.desktop_id].check.setChecked(True)
                last = i
        if last is not None:
            window.list.scrollToItem(window.list.item(last))
        QTimer.singleShot(300, lambda: (window.grab().save(str(out / "main-window.png")),
                                        open_dialog()))

    def open_dialog() -> None:
        dialog = PlanDialog(window.checked_apps(), window)
        dialog.show()
        wait_for(lambda: dialog.plan is not None,
                 lambda: QTimer.singleShot(300, lambda: (
                     dialog.grab().save(str(out / "confirm-dialog.png")), qt_app.quit())))

    wait_for(lambda: window.list.count() > 0, shoot_main)
    return qt_app.exec()
