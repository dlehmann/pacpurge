"""Progress view shown inside the confirmation dialog while programs are
being removed, followed by a summary of what happened."""

from __future__ import annotations

import re
import shutil

from PySide6.QtCore import QFile, QPointF, QProcess, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy,
    QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from . import core
from .i18n import tr
from .widgets import app_icon, bold_label, names, secondary_label

POSITIVE = QColor("#27ae60")
NEGATIVE = QColor("#da4453")
NEUTRAL = QColor("#f67400")

# pkexec exits with 126 when the password dialog was dismissed and 127 when
# authorization failed; in both cases pacman never ran.
PKEXEC_NOT_AUTHORIZED = {126, 127}

# pacman reports each package (and later each hook) as "(2/4) removing foo".
COUNTER = re.compile(r"^\((\d+)/(\d+)\)\s+(.*)$")

PROGRESS_MAX = 1000


class StatusIcon(QWidget):
    """A small round status indicator; spins while its step is running."""

    PENDING, RUNNING, DONE, FAILED, SKIPPED, WARNING = range(6)

    def __init__(self, size: int = 22, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.state = self.PENDING
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)

    def set_state(self, state: int) -> None:
        self.state = state
        if state == self.RUNNING:
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 12) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        line = max(1.5, w / 12)
        r = QRectF(self.rect()).adjusted(line, line, -line, -line)
        muted = self.palette().color(QPalette.ColorRole.PlaceholderText)

        if self.state in (self.DONE, self.FAILED, self.WARNING):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush({self.DONE: POSITIVE, self.FAILED: NEGATIVE}.get(self.state, NEUTRAL))
            p.drawEllipse(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
            pen = QPen(QColor("white"), max(2.0, w / 10))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            path = QPainterPath()
            if self.state == self.DONE:
                path.moveTo(w * 0.29, w * 0.52)
                path.lineTo(w * 0.44, w * 0.67)
                path.lineTo(w * 0.72, w * 0.36)
            elif self.state == self.WARNING:
                path.moveTo(w * 0.5, w * 0.26)
                path.lineTo(w * 0.5, w * 0.56)
            else:
                path.moveTo(w * 0.34, w * 0.34)
                path.lineTo(w * 0.66, w * 0.66)
                path.moveTo(w * 0.66, w * 0.34)
                path.lineTo(w * 0.34, w * 0.66)
            p.drawPath(path)
            if self.state == self.WARNING:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("white"))
                p.drawEllipse(QPointF(w * 0.5, w * 0.74), w * 0.065, w * 0.065)
        elif self.state == self.RUNNING:
            faint = QColor(muted)
            faint.setAlpha(70)
            p.setPen(QPen(faint, line))
            p.drawEllipse(r)
            pen = QPen(self.palette().color(QPalette.ColorRole.Highlight), line)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(r, -self._angle * 16, 100 * 16)
        else:
            p.setPen(QPen(muted, line))
            p.drawEllipse(r)
            if self.state == self.SKIPPED:
                p.drawLine(int(w * 0.32), w // 2, int(w * 0.68), w // 2)


class StepRow(QWidget):
    """One line of the step list: status, title, detail line and a tag."""

    def __init__(self, title: str, subtitle: str = "", tag: str = ""):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(12)
        self.icon = StatusIcon()
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(1)
        self.title = QLabel(title)
        self.subtitle = secondary_label(subtitle)
        self.subtitle.setVisible(bool(subtitle))
        # Long pacman lines must not widen the dialog.
        self.subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        text.addWidget(self.title)
        text.addWidget(self.subtitle)
        layout.addLayout(text, 1)
        if tag:
            layout.addWidget(secondary_label(tag), 0, Qt.AlignmentFlag.AlignTop)
        self._apply_font()

    def set_state(self, state: int, title: str | None = None,
                  subtitle: str | None = None) -> None:
        self.icon.set_state(state)
        if title is not None:
            self.title.setText(title)
        if subtitle is not None:
            self.set_subtitle(subtitle)
        self._apply_font()

    def set_subtitle(self, text: str) -> None:
        self.subtitle.setText(text)
        self.subtitle.setVisible(bool(text))

    def _apply_font(self) -> None:
        font = self.title.font()
        font.setWeight(QFont.Weight.DemiBold if self.icon.state == StatusIcon.RUNNING
                       else QFont.Weight.Normal)
        self.title.setFont(font)
        role = (QPalette.ColorRole.PlaceholderText
                if self.icon.state in (StatusIcon.PENDING, StatusIcon.SKIPPED)
                else QPalette.ColorRole.WindowText)
        self.title.setForegroundRole(role)


class RemovalView(QWidget):
    """Runs the removal commands, shows their progress and finally a summary.

    `finished(bool)` is emitted when everything is done (True if anything was
    removed); `close_requested` when the user clicks Close."""

    finished = Signal(bool)
    close_requested = Signal()

    def __init__(self, plan: core.Plan, remove_packages: bool, include_dependents: bool,
                 leftovers: list[tuple[core.Leftover, core.App]], use_trash: bool,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.plan = plan
        self.apps = plan.apps
        self.steps = core.removal_steps(plan, include_dependents) if remove_packages else []
        self.leftovers = leftovers
        self.use_trash = use_trash
        self.running = False
        self.removed_anything = False
        self._failed_apps: set[str] = set()
        self._package_removed: set[str] = set()     # desktop ids
        self._leftovers_done: dict[str, list[core.Leftover]] = {}
        self._leftovers_failed: list[core.Leftover] = []
        self._problems: list[str] = []              # shown in the summary
        self._handed_over: set[str] = set()         # removed by Steam after we're done
        self._buffer = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSizeF(mono.pointSizeF() * 0.9)
        self.log.setFont(mono)
        self.log.hide()
        outer.addWidget(self.log, 2)

        bottom = QHBoxLayout()
        self.details_button = QToolButton()
        self.details_button.setText(tr("Details"))
        self.details_button.setCheckable(True)
        self.details_button.setAutoRaise(True)
        self.details_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.details_button.setArrowType(Qt.ArrowType.RightArrow)
        self.details_button.toggled.connect(self.show_details)
        bottom.addWidget(self.details_button)
        bottom.addStretch(1)
        self.hint = secondary_label(tr("Keep this window open until it's done."))
        bottom.addWidget(self.hint)
        self.trash_button = QPushButton(app_icon("user-trash"), tr("Open trash"))
        self.trash_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("trash:/")))
        self.trash_button.hide()
        bottom.addWidget(self.trash_button)
        self.close_button = QPushButton(app_icon("dialog-close"), tr("Close"))
        self.close_button.clicked.connect(self.close_requested)
        self.close_button.hide()
        bottom.addWidget(self.close_button)
        outer.addLayout(bottom)

        self.pages.addWidget(self._build_progress_page())

    # -- layout ----------------------------------------------------------
    def _header(self, title: str) -> tuple[QHBoxLayout, QLabel]:
        header = QHBoxLayout()
        header.setSpacing(8)
        size = 48 if len(self.apps) == 1 else 32
        for app in self.apps[:6]:
            icon = QLabel()
            icon.setPixmap(app_icon(app.icon).pixmap(size, size))
            icon.setToolTip(app.name)
            header.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(1)
        label = bold_label(title)
        label.setWordWrap(True)
        text.addWidget(label)
        sub = secondary_label("")
        text.addWidget(sub)
        header.addSpacing(4)
        header.addLayout(text, 1)
        return header, sub

    def _build_progress_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        header, self.step_label = self._header(
            tr("Removing {names}…", names=names(self.apps)))
        lay.addLayout(header)
        lay.addSpacing(8)

        self.bar = QProgressBar()
        self.bar.setRange(0, PROGRESS_MAX)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        lay.addWidget(self.bar)
        lay.addSpacing(6)

        # (row, step) pairs; step is None for the password and leftover rows.
        self.password_row: StepRow | None = None
        self.step_rows: list[StepRow] = []
        self.leftover_row: StepRow | None = None
        rows: list[StepRow] = []

        if any(s.command[0] == "pkexec" for s in self.steps):
            self.password_row = StepRow(tr("Confirm with your password"))
            rows.append(self.password_row)
        for step in self.steps:
            if step.detached:
                row = StepRow(tr("Uninstall {name} with Steam", name=step.apps[0].name), "", "Steam")
            elif "pacman" in step.command:
                n = len(self.plan.packages)
                if "-Rcns" in step.command:
                    n += len(self.plan.dependents)
                row = StepRow(tr("Remove {n} packages", n=n) if n != 1 else tr("Remove 1 package"),
                              ", ".join(self.plan.targets), "pacman")
            else:
                row = StepRow(tr("Remove {n} flatpaks", n=len(step.apps))
                              if len(step.apps) != 1 else tr("Remove 1 flatpak"),
                              names(step.apps), "Flatpak")
            self.step_rows.append(row)
            rows.append(row)
        if self.leftovers:
            self.leftover_row = StepRow(self._leftover_title(len(self.leftovers)),
                                        core.human_size(sum(l.size for l, _ in self.leftovers)))
            rows.append(self.leftover_row)

        self._row_count = len(rows)
        for row in rows:
            lay.addWidget(row)
        lay.addStretch(1)
        return page

    def _leftover_title(self, n: int) -> str:
        if any(l.kind == "program" for l, _ in self.leftovers):
            if self.use_trash:
                return tr("Move {n} files to the trash", n=n) if n != 1 \
                    else tr("Move 1 file to the trash")
            return tr("Delete {n} files", n=n) if n != 1 else tr("Delete 1 file")
        if self.use_trash:
            return tr("Move {n} leftovers to the trash", n=n) if n != 1 \
                else tr("Move 1 leftover to the trash")
        return tr("Delete {n} leftovers", n=n) if n != 1 else tr("Delete 1 leftover")

    def show_details(self, visible: bool) -> None:
        self.log.setVisible(visible)
        self.details_button.setArrowType(Qt.ArrowType.DownArrow if visible
                                         else Qt.ArrowType.RightArrow)

    # -- progress --------------------------------------------------------
    def _units(self) -> int:
        return max(1, len(self.steps) + (1 if self.leftovers else 0))

    def _set_progress(self, unit: int, fraction: float = 0.0) -> None:
        value = int(PROGRESS_MAX * (unit + min(max(fraction, 0.0), 1.0)) / self._units())
        self.bar.setValue(max(self.bar.value(), value))

    def _set_step_number(self, row: StepRow) -> None:
        rows = [r for r in (self.password_row, *self.step_rows, self.leftover_row) if r]
        self.step_label.setText(tr("Step {i} of {n}", i=rows.index(row) + 1, n=len(rows)))

    def start(self) -> None:
        self.running = True
        self._queue = list(self.steps)
        self._unit = -1
        self._next_step()

    def _next_step(self) -> None:
        if not self._queue:
            QTimer.singleShot(0, self._start_leftovers)
            return
        self._unit += 1
        self._step = self._queue.pop(0)
        self._row = self.step_rows[self._unit]
        self._got_output = False
        self._in_hooks = False
        self._buffer = ""
        is_pkexec = self._step.command[0] == "pkexec"
        if is_pkexec and self.password_row and self.password_row.icon.state == StatusIcon.PENDING:
            self.password_row.set_state(StatusIcon.RUNNING)
            self._set_step_number(self.password_row)
        else:
            self._row.set_state(StatusIcon.RUNNING)
            self._set_step_number(self._row)
        self._append_log(f"$ {' '.join(self._step.command)}\n")

        if self._step.detached:
            QTimer.singleShot(0, self._start_detached)
            return
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._on_output)
        self.process.finished.connect(self._on_finished)
        self.process.errorOccurred.connect(self._on_error)
        self.process.start(self._step.command[0], self._step.command[1:])

    def _start_detached(self) -> None:
        """Hand the step over to another program (Steam shows its own uninstall
        dialog) instead of waiting for it."""
        result = QProcess.startDetached(self._step.command[0], self._step.command[1:])
        started = result[0] if isinstance(result, tuple) else bool(result)
        if started:
            self._row.set_state(StatusIcon.DONE, subtitle=tr("Steam asks you to confirm."))
            self._package_removed.update(a.desktop_id for a in self._step.apps)
            self._handed_over.update(a.desktop_id for a in self._step.apps)
            self.removed_anything = True
        else:
            self._failed_apps.update(a.desktop_id for a in self._step.apps)
            self._row.set_state(StatusIcon.FAILED, subtitle=tr("Steam could not be started."))
            self._problems.append(tr("Steam could not be started, so {names} stayed installed.",
                                     names=names(self._step.apps)))
        self._append_log("\n")
        self._set_progress(self._unit, 1.0)
        self._next_step()

    def _append_log(self, text: str) -> None:
        cursor = self.log.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(text)
        self.log.setTextCursor(cursor)
        self.log.ensureCursorVisible()

    def _on_output(self) -> None:
        text = bytes(self.process.readAllStandardOutput()).decode(errors="replace")
        self._append_log(text.replace("\r", "\n"))
        self._buffer += text.replace("\r", "\n")
        *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            self._on_line(line.strip())

    def _on_line(self, line: str) -> None:
        if not line:
            return
        if not self._got_output:
            self._got_output = True
            if self.password_row and self.password_row.icon.state == StatusIcon.RUNNING:
                self.password_row.set_state(StatusIcon.DONE, tr("Password confirmed"))
                self._row.set_state(StatusIcon.RUNNING)
                self._set_step_number(self._row)
        if line.startswith("::") and "hook" in line.lower():
            self._in_hooks = True
            self._row.set_subtitle(tr("Running system hooks…"))
            return
        match = COUNTER.match(line)
        if match and not self._in_hooks:
            current, total = int(match.group(1)), int(match.group(2))
            self._row.set_subtitle(tr("{what} · {i} of {n}", what=match.group(3).rstrip("."),
                                      i=current, n=total))
            # The hooks after the last package take the remaining 10 %.
            self._set_progress(self._unit, 0.9 * (current - 1) / max(total, 1))
        elif not self._in_hooks and "pacman" not in self._step.command:
            self._row.set_subtitle(line[:80])

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._append_log(f"{self.process.errorString()}\n")
            self._on_finished(-1, QProcess.ExitStatus.CrashExit)

    def _on_finished(self, exit_code: int, status: QProcess.ExitStatus) -> None:
        if self.process.property("handled"):
            return
        self.process.setProperty("handled", True)
        if self._buffer:
            self._on_line(self._buffer.strip())
            self._buffer = ""
        ok = exit_code == 0 and status == QProcess.ExitStatus.NormalExit
        password_pending = (self.password_row is not None
                            and self.password_row.icon.state == StatusIcon.RUNNING)
        if ok:
            if password_pending:
                self.password_row.set_state(StatusIcon.DONE, tr("Password confirmed"))
            self._row.set_state(StatusIcon.DONE, subtitle="")
            self._package_removed.update(a.desktop_id for a in self._step.apps)
            self.removed_anything = True
        else:
            self._failed_apps.update(a.desktop_id for a in self._step.apps)
            if password_pending and exit_code in PKEXEC_NOT_AUTHORIZED:
                self.password_row.set_state(StatusIcon.FAILED,
                                            subtitle=tr("The password prompt was cancelled."))
                self._problems.append(tr("The password prompt was cancelled, so {names} "
                                         "stayed installed.", names=names(self._step.apps)))
                self._row.set_state(StatusIcon.SKIPPED, subtitle="")
            else:
                if password_pending:
                    self.password_row.set_state(StatusIcon.DONE, tr("Password confirmed"))
                self._row.set_state(StatusIcon.FAILED,
                                    subtitle=tr("Failed for {names}. See the details below.",
                                                names=names(self._step.apps)))
                self._problems.append(tr("{names} could not be removed. The details show why.",
                                         names=names(self._step.apps)))
                self.details_button.setChecked(True)
        self._append_log("\n")
        self._set_progress(self._unit, 1.0)
        self._next_step()

    # -- leftovers -------------------------------------------------------
    def _start_leftovers(self) -> None:
        if self.leftover_row is None:
            self._finish()
            return
        self._unit += 1
        # Leftovers of a program whose package could not be removed stay put:
        # the program is still installed and uses them.
        self._pending = [(l, a) for l, a in self.leftovers if a.desktop_id not in self._failed_apps]
        self._total_leftovers = len(self._pending)
        if not self._pending:
            self.leftover_row.set_state(StatusIcon.SKIPPED, subtitle=tr(
                "Skipped because the programs are still installed."))
            self._finish()
            return
        self.leftover_row.set_state(StatusIcon.RUNNING, self._leftover_title(len(self._pending)))
        self._set_step_number(self.leftover_row)
        QTimer.singleShot(0, self._remove_next_leftover)

    def _remove_next_leftover(self) -> None:
        if not self._pending:
            failed = len(self._leftovers_failed)
            if failed:
                self.leftover_row.set_state(StatusIcon.FAILED, subtitle=tr(
                    "{n} of them could not be removed.", n=failed))
                self.details_button.setChecked(True)
            else:
                self.leftover_row.set_state(StatusIcon.DONE, subtitle="")
            self._finish()
            return
        leftover, app = self._pending.pop(0)
        self.leftover_row.set_subtitle(leftover.display)
        if self._remove_leftover(leftover):
            self._leftovers_done.setdefault(app.desktop_id, []).append(leftover)
            self.removed_anything = True
            self._append_log(f"{'trashed' if self.use_trash else 'deleted'}: {leftover.display}\n")
        else:
            self._leftovers_failed.append(leftover)
            self._append_log(f"could not remove: {leftover.display}\n")
        done = self._total_leftovers - len(self._pending)
        self._set_progress(self._unit, done / self._total_leftovers)
        QTimer.singleShot(0, self._remove_next_leftover)

    def _remove_leftover(self, leftover: core.Leftover) -> bool:
        return all([self._remove_path(path) for path in leftover.paths])

    def _remove_path(self, path) -> bool:
        if self.use_trash:
            result = QFile.moveToTrash(str(path))
            ok = result[0] if isinstance(result, tuple) else bool(result)
        else:
            try:
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
                else:
                    path.unlink()
                ok = True
            except OSError:
                ok = False
        return ok or not path.exists()

    # -- summary ---------------------------------------------------------
    def _finish(self) -> None:
        self.running = False
        self.bar.setValue(PROGRESS_MAX)
        self.pages.addWidget(self._build_summary_page())
        self.pages.setCurrentIndex(1)
        self.hint.hide()
        self.trash_button.setVisible(self.use_trash and bool(self._leftovers_done))
        self.close_button.show()
        self.close_button.setDefault(True)
        self.close_button.setFocus()
        self.finished.emit(self.removed_anything)

    def _app_done(self, app: core.App) -> bool:
        return app.desktop_id not in self._failed_apps and (
            app.desktop_id in self._package_removed or app.desktop_id in self._leftovers_done)

    def _build_summary_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)

        done = [a for a in self.apps if self._app_done(a)]
        total = len(self.apps)
        icon = StatusIcon(48)
        icon.set_state(StatusIcon.FAILED if not done
                       else StatusIcon.DONE if len(done) == total and not self._leftovers_failed
                       else StatusIcon.WARNING)
        lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(6)

        if not done:
            title = tr("Nothing was removed")
        elif len(done) == total:
            title = (tr("{name} was removed", name=done[0].name) if total == 1
                     else tr("{n} programs removed", n=total))
        else:
            title = tr("{done} of {n} programs removed", done=len(done), n=total)
        heading = bold_label(title)
        font = heading.font()
        font.setPointSizeF(font.pointSizeF() * 1.25)
        heading.setFont(font)
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(heading)

        freed = self._freed_size()
        if freed:
            parts = [tr("{size} freed", size=core.human_size(freed))]
            if self.use_trash and self._leftovers_done:
                parts.append(tr("leftovers are in the trash"))
            sub = secondary_label(" · ".join(parts))
            sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(sub)
        for problem in self._problems:
            label = QLabel(problem)
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet(f"color: {NEGATIVE.name()};")
            lay.addWidget(label)
        lay.addSpacing(10)

        for app in self.apps:
            row = QHBoxLayout()
            row.setContentsMargins(4, 4, 4, 4)
            row.setSpacing(10)
            pic = QLabel()
            pic.setPixmap(app_icon(app.icon).pixmap(24, 24))
            row.addWidget(pic)
            row.addWidget(QLabel(app.name), 1)
            row.addWidget(secondary_label(self._app_info(app)))
            status = StatusIcon(18)
            status.set_state(StatusIcon.DONE if self._app_done(app) else StatusIcon.FAILED)
            row.addWidget(status)
            lay.addLayout(row)

        if self._leftovers_failed:
            lay.addSpacing(6)
            warning = QLabel("\n".join(tr("Could not remove: {path}", path=l.display)
                                       for l in self._leftovers_failed))
            warning.setWordWrap(True)
            warning.setStyleSheet(f"color: {NEGATIVE.name()};")
            lay.addWidget(warning)
        lay.addStretch(1)
        return page

    def _app_info(self, app: core.App) -> str:
        if app.desktop_id in self._failed_apps:
            return tr("still installed")
        parts = []
        done = self._leftovers_done.get(app.desktop_id, [])
        if app.desktop_id in self._handed_over:
            parts.append(tr("handed over to Steam"))
        elif app.desktop_id in self._package_removed and app.size:
            parts.append(core.human_size(app.size))
        elif app.from_user_menu and done:
            parts.append(core.human_size(sum(l.size for l in done)))
        n = len(done)
        if n and app.from_user_menu:
            parts.append(tr("{n} files", n=n) if n != 1 else tr("1 file"))
        elif n:
            parts.append(tr("{n} leftovers", n=n) if n != 1 else tr("1 leftover"))
        return " · ".join(parts)

    def _freed_size(self) -> int:
        # Steam frees its space only once the user confirms its dialog.
        packages = {a.package: a.size for a in self.apps if a.desktop_id in self._package_removed
                    and a.desktop_id not in self._handed_over}
        leftovers = sum(l.size for ls in self._leftovers_done.values() for l in ls)
        return sum(packages.values()) + leftovers
