"""Nachlauf-Report: baut aus einem RunRecord (siehe run_record.py) einen
selbst-enthaltenen HTML-Report (Inline-CSS, Diagramme als base64-PNG) bzw.
exportiert ihn als PDF.

Bewusst kein externes Stylesheet und keine data:-URIs im PDF-Pfad (siehe
export_pdf) -- QTextDocument versteht nur ein Subset von HTML/CSS, Tabellen
mit Inline-Styles funktionieren dort zuverlaessig in beiden Faellen (Browser
und QTextDocument). Der Report ist bewusst theme-neutral (fester heller
Print-Look), damit er unabhaengig vom gerade aktiven App-Theme aussieht und
gut druckbar bleibt.
"""
from __future__ import annotations

import base64
import html
import time
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSizeF, QUrl
from PySide6.QtGui import QImage, QPageSize, QPdfWriter, QTextDocument

import requirements
import run_results
from i18n import tr
from paths import app_dir
from report_chart import fmt_elapsed, render_field_chart
from run_record import RunRecord
from testcase_model import (
    COND_FIELD_LABELS,
    TestStep,
    action_label,
    battsim_step_detail,
    check_summary,
    check_unit,
    confirm_text,
    kind_label,
    monitor_source,
    monitor_summary,
    release_summary,
    wait_since_summary,
)
from version import __version__

REPORTS_DIR = app_dir() / "reports"

_FIELDS = [("voltage", "V"), ("current", "A"), ("power", "W")]

_COLOR_PASS = "#16a34a"
_COLOR_FAIL = "#dc2626"
_COLOR_STOPPED = "#d97706"
_BG_PASS = "#dcfce7"
_BG_FAIL = "#fee2e2"
_TEXT_MUTED = "#6b7280"
_BORDER = "#e5e7eb"

_IMG_WIDTH = 650


def _slugify(name: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
    return safe.strip("_") or "testablauf"


def _fmt_hms(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _fmt_wall(ts: float) -> str:
    if not ts:
        return "–"
    return time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(ts))


def _png_data_uri(image: QImage) -> str:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    data = bytes(buffer.data())
    buffer.close()
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _render_charts(record: RunRecord) -> list[tuple[str, QImage]]:
    t0 = record.started_at
    t1 = record.ended_at if record.ended_at else time.time()
    step_marks = [
        (e.t, e.index + 1)
        for e in record.events
        if e.kind == "started" and 0 <= e.index < len(record.steps)
        and record.steps[e.index].step_type == "action"
    ]
    charts: list[tuple[str, QImage]] = []
    for field, unit in _FIELDS:
        if not any(s.field == field for s in record.samples):
            continue
        image = render_field_chart(field, unit, record.samples, record.device_meta, t0, t1, step_marks)
        title = tr(COND_FIELD_LABELS.get(field, field))
        charts.append((title, image))
    charts.extend(_render_setpoint_charts(record))
    charts.extend(_render_monitor_charts(record))
    charts.extend(_render_scope_charts(record))
    return charts


def _scope_value_text(entry: dict) -> str:
    import scope_steps
    value = entry.get("value")
    label = scope_steps.measurement_label(entry.get("measurement", ""))
    shown = f"{value:g} {entry.get('unit', '')}".rstrip() if value is not None else "–"
    return f"{label} {entry.get('channel', '')} = {shown}"


def _render_scope_charts(record: RunRecord) -> list[tuple[str, QImage]]:
    """Kurve je Oszilloskop-Warteschritt (1.0.1, PI-72 a), gezeichnet beim Abholen (scope_plot)."""
    charts = []
    for entry in getattr(record, "scope_captures", []):
        png = entry.get("png")
        if not png:
            continue
        image = QImage.fromData(png, "PNG")
        if image.isNull():
            continue
        device = _device_display(record, entry.get("kind", "picoscope"), entry.get("device_id", ""))
        title = tr("Schritt {n}: Oszilloskop {device} – {detail}", n=entry["index"] + 1, device=device,
                   detail=_scope_value_text(entry))
        charts.append((title, image))
    return charts


MAX_MONITOR_CHARTS = 20


def _render_monitor_charts(record: RunRecord) -> list[tuple[str, QImage]]:
    """Kurvenausschnitt je Zeitpruefung (FT-7) mit Band bzw. Schwelle; CAN-Luecken ohne Kurve."""
    from recording import Sample
    charts = []
    for result in record.monitors[:MAX_MONITOR_CHARTS]:
        config = result["config"]
        if config["mode"] == "can_gap" or not result.get("series"):
            continue
        index = result["index"]
        step = record.steps[index]
        labels = {device_id: label for device_id, (_kind, label) in record.device_meta.items()}
        source, unit = monitor_source(step, labels)
        samples = [Sample(t, "monitor", "monitor", v) for t, v in result["series"]]
        limits = [config["min"], config["max"]] if config["mode"] == "band" else [config["value"]]
        image = render_field_chart("monitor", unit, samples, {"monitor": ("", source)}, result["t_start"],
                                   max(result["t_end"], result["t_start"] + 0.1), [], limits=limits)
        title = tr("Schritt {n}: Überwachen – {detail}", n=index + 1, detail=monitor_summary(step, labels))
        charts.append((title, image))
    return charts


def _render_setpoint_charts(record: RunRecord) -> list[tuple[str, QImage]]:
    """Soll gegen Ist je Arbitraersignal-Schritt (0.62.0, FT-2): erste Ausfuehrung, Ist vom selben Geraet."""
    units = dict(_FIELDS)
    charts = []
    for item in run_results.setpoint_runs(record):
        run = item["executions"][0]
        step = record.steps[item["index"]] if 0 <= item["index"] < len(record.steps) else None
        duration = step.duration if step is not None else 0.0
        t_start = run[0][0]
        t_end = max(run[-1][0], t_start + duration) + 1.0
        if record.ended_at:
            t_end = min(t_end, max(record.ended_at, run[-1][0] + 0.1))
        field = run_results.SETPOINT_FIELDS.get(item["target"], "")
        samples = [s for s in record.samples if s.device_id == item["device_id"] and s.field == field]
        image = render_field_chart(field or "setpoint", units.get(field, ""), samples, record.device_meta,
                                   t_start, t_end, [], setpoints=run)
        title = tr("Schritt {n}: Soll gegen Ist – {target}", n=item["index"] + 1,
                   target=action_label(step.device_kind, item["target"]) if step is not None else item["target"])
        charts.append((title, image))
    return charts


def _device_display(record: RunRecord, kind: str, device_id: str) -> str:
    if device_id:
        return record.device_meta.get(device_id, ("", device_id))[1]
    return tr("{kind} (automatisch)", kind=kind_label(kind))


def _verdict(record: RunRecord) -> tuple[str, str]:
    if record.outcome == "passed":
        return _COLOR_PASS, tr("BESTANDEN ({total} Prüfungen)", total=record.checks_total)
    if record.outcome == "failed_checks":
        return _COLOR_FAIL, tr(
            "NICHT BESTANDEN ({failed}/{total} Prüfungen fehlgeschlagen)",
            failed=record.checks_failed, total=record.checks_total,
        )
    if record.outcome == "stopped":
        return _COLOR_STOPPED, tr("ABGEBROCHEN (durch Benutzer gestoppt)")
    if record.outcome == "error":
        return _COLOR_FAIL, tr(
            "FEHLER bei Schritt {index}: {message}",
            index=record.error_index + 1, message=record.error_message,
        )
    return _TEXT_MUTED, tr("Lauf noch nicht abgeschlossen")


def _step_started_text(record: RunRecord, index: int) -> str:
    step = record.steps[index]
    if step.step_type == "monitor":
        labels = {device_id: label for device_id, (_kind, label) in record.device_meta.items()}
        return tr("Schritt {n}: Überwachen – {detail}", n=index + 1, detail=monitor_summary(step, labels))
    if step.step_type in ("set_var", "inc_var"):
        op = "=" if step.step_type == "set_var" else "+="
        return tr("Schritt {n}: {var} {op} {value:g}", n=index + 1, var=step.var_name, op=op, value=step.value)
    if step.step_type == "wait":
        return tr("Schritt {n}: Warten ({duration:g} s)", n=index + 1, duration=step.duration)
    if step.step_type == "confirm":
        return tr("Schritt {n}: Bestätigung – {prompt}", n=index + 1, prompt=confirm_text(step) or "–")
    if step.step_type == "await_release":
        return tr("Schritt {n}: Warten auf Freigabe {detail}", n=index + 1, detail=release_summary(step))
    if step.step_type == "wait_since":
        device = record.device_meta.get(step.device_id, ("", ""))[1] if step.device_id else ""
        return tr("Schritt {n}: Warten {detail}", n=index + 1, detail=wait_since_summary(step, device))
    device = _device_display(record, step.device_kind, step.device_id)
    action = action_label(step.device_kind, step.action)
    if step.action == "CAN_SEND":
        id_text = f"0x{step.can_id:X}" if step.can_extended else f"0x{step.can_id:03X}"
        detail = f"ID {id_text}: {step.can_data or '–'}"
    elif step.action.startswith("RESTBUS_"):
        from testcase_model import restbus_summary
        detail = restbus_summary(step)
    elif step.device_kind == "hil":
        detail = (
            tr("Kanal {ch}: {value:g} mV", ch=step.hil_channel, value=step.value)
            if step.action == "HIL_AOUT"
            else tr("Kanal {ch}", ch=step.hil_channel)
        )
    elif step.device_kind == "fg":
        from testcase_model import ACTION_VALUE_RANGE, VALUELESS_ACTIONS
        detail = tr("Kanal {ch}", ch=step.hil_channel)
        if step.action not in VALUELESS_ACTIONS:   # Wert mit Einheit (auch Modulation/Last, 1.0.2)
            unit = ACTION_VALUE_RANGE.get(step.action, ("",))[0]
            detail += f": {step.value:g}" + (f" {unit}" if unit else "")
    elif step.device_kind == "battsim":
        detail = battsim_step_detail(step)
    elif step.device_kind == "dmm":
        from testcase_model import dmm_step_detail
        detail = dmm_step_detail(step)
    elif step.device_kind == "jlink":
        detail = Path(step.file_path).name if step.action == "JLINK_FLASH" else "–"
    elif step.device_kind == "uds":
        import uds_steps
        detail = uds_steps.summary(step.action, step.params) or "–"
    elif step.action in ("SCOPE_ARM", "SCOPE_WAIT"):
        import scope_steps
        detail = scope_steps.summary(step.action, step.params, step.device_kind)
    else:
        detail = f"{step.value:g}" if step.value else "–"
    return tr("Schritt {n}: {device} – {action} ({detail})", n=index + 1, device=device, action=action, detail=detail)


SHUTDOWN_MODE_TEXTS = {
    "block": "Abbruch-Block",
    "standard": "Standard-Abschaltung (geschaltete Geräte und Auslöser)",
    "watchdog": "Sicherheitsabschaltung (geschaltete Geräte und Auslöser)",
    "all_off": "ALLE AUS (alle Geräte)",
}


def shutdown_mode_text(shutdown: dict) -> str:
    text = tr(SHUTDOWN_MODE_TEXTS.get(shutdown.get("mode", ""), shutdown.get("mode", "")))
    if shutdown.get("fallback"):
        text += " – " + tr("Fehler im Block, danach Standard-Abschaltung")
    if shutdown.get("escalated") == "watchdog" and shutdown.get("mode") != "watchdog":
        text += " – " + tr("danach Sicherheitsabschaltung")
    elif shutdown.get("escalated") == "all_off" and shutdown.get("mode") != "all_off":
        text += " – " + tr("danach ALLE AUS")
    return text


def _shutdown_html(record: RunRecord, th, td) -> list[str]:
    """Abschnitt "Abschaltung beim Abbruch" (1.0.1, PI-76 a/PI-79 a): Art, Schritte des Abbruch-Blocks mit
    Ergebnis, abgeschaltete und nicht erreichbare Geraete."""
    shutdown = getattr(record, "shutdown", None)
    if not shutdown:
        return []
    labels = shutdown.get("labels") or {}

    def names(ids) -> str:
        return ", ".join(labels.get(d) or record.device_meta.get(d, ("", d))[1] for d in ids) or "–"

    parts = ['<h2>' + html.escape(tr("Abschaltung beim Abbruch")) + '</h2>',
             '<table style="width:100%; border-collapse:collapse;">']
    rows = [(tr("Art"), shutdown_mode_text(shutdown))]
    if shutdown.get("trigger"):
        rows.append((tr("Auslösendes Gerät"), names([shutdown["trigger"]])))
    if shutdown.get("mode") != "all_off":
        rows.append((tr("Abgeschaltet"), names(shutdown.get("off") or [])))
        rows.append((tr("Nicht erreichbar (Ausgang unbekannt)"), names(shutdown.get("unreachable") or [])))
    elif shutdown.get("unreachable"):
        # PI-81 a: ALLE AUS erreicht ein vorher getrenntes Geraet nicht -- der Bericht nennt es
        rows.append((tr("Nicht erreichbar (Ausgang unbekannt)"), names(shutdown["unreachable"])))
    if shutdown.get("timed_out"):
        rows.append((tr("Abbruch-Block"), tr("Höchstdauer überschritten")))
    for label, value in rows:
        parts.append('<tr>' + td(label, bold=True) + td(value) + '</tr>')
    parts.append('</table>')
    block = shutdown.get("block")
    if block:
        parts.append('<h3>' + html.escape(tr("Abbruch-Block")) + '</h3>')
        parts.append('<table style="width:100%; border-collapse:collapse;">')
        parts.append('<tr>' + th(tr("Schritt")) + th(tr("Ergebnis")) + th(tr("Meldung")) + '</tr>')
        for row in block:
            index = int(row.get("step", 0)) - 1
            text = _step_started_text(record, index) if 0 <= index < len(record.steps) else str(row.get("step"))
            bg = _BG_PASS if row.get("ok") else _BG_FAIL
            style = f'padding:4px 8px; border-bottom:1px solid {_BORDER}; background:{bg};'
            cells = (text, tr("ok") if row.get("ok") else tr("Fehler"), row.get("message") or "–")
            parts.append('<tr>' + ''.join(f'<td style="{style}">{html.escape(str(c))}</td>' for c in cells) + '</tr>')
        parts.append('</table>')
    return parts


def _iteration_suffix(event) -> str:
    # Dieselben Uebersetzungsschluessel wie testcase_tab.on_iteration_changed
    # (ohne Leerzeichen davor, damit beide Stellen sich eine Uebersetzung
    # teilen), das Leerzeichen wird hier beim Anhaengen ergaenzt.
    if event.iteration_total:
        return " " + tr("(Durchlauf {i}/{n})", i=event.iteration, n=event.iteration_total)
    if event.iteration:
        return " " + tr("(Durchlauf {i})", i=event.iteration)
    return ""


def _timeline_rows(record: RunRecord) -> list[tuple[str, str, str | None]]:
    """Liste von (Zeitversatz-Text, Ereignistext, Zeilenfarbe-oder-None)."""
    rows: list[tuple[str, str, str | None]] = []
    for event in record.events:
        offset = fmt_elapsed(event.t - record.started_at)
        if event.kind == "started":
            text = _step_started_text(record, event.index) + _iteration_suffix(event)
            rows.append((offset, text, None))
        elif event.kind == "result" and record.steps[event.index].step_type == "monitor":
            verdict = tr("bestanden") if event.passed else tr("verletzt")
            rows.append((offset, tr("Überwachung Schritt {n}: {verdict}", n=event.index + 1, verdict=verdict),
                         None if event.passed else _COLOR_FAIL))
        elif event.kind == "result":
            step = record.steps[event.index]
            unit = check_unit(step)
            verdict = tr("bestanden") if event.passed else tr("fehlgeschlagen")
            text = tr(
                "Prüfung Schritt {n}: {verdict}, gemessen {value:g} {unit}",
                n=event.index + 1, verdict=verdict, value=event.measured or 0.0, unit=unit,
            )
            rows.append((offset, text, None if event.passed else _COLOR_FAIL))
        elif event.kind == "failed":
            text = tr("FEHLER Schritt {n}: {message}", n=event.index + 1, message=event.message)
            rows.append((offset, text, _COLOR_FAIL))
        elif event.kind == "note":   # PI-71 a: bestaetigt/abgebrochen, tatsaechliche Wartezeit
            rows.append((offset, tr("Schritt {n}: {message}", n=event.index + 1, message=event.message), None))
    if record.events_dropped:
        rows.append(("", tr("… {n} weitere Ereignisse ausgelassen", n=record.events_dropped), None))
    return rows


def _step_result_rows(record: RunRecord) -> list[tuple[int, TestStep, bool, int, int, float | None]]:
    """Aggregierte Pruefungs-Ergebnisse je Schritt: (index, step-artige Felder
    als dict fuer die Anzeige, sticky_failed, total, failed, letzter Messwert)."""
    rows = []
    for index, step in enumerate(record.steps):
        if step.step_type != "action" or not step.check_enabled:
            continue
        results = [e for e in record.events if e.kind == "result" and e.index == index]
        total = len(results)
        failed = sum(1 for e in results if not e.passed)
        last_value = results[-1].measured if results else None
        rows.append((index, step, failed > 0, total, failed, last_value))
    return rows


def build_html(record: RunRecord, image_srcs: list[tuple[str, str]]) -> str:
    verdict_color, verdict_text = _verdict(record)
    duration = (record.ended_at - record.started_at) if record.ended_at else 0.0

    used_device_ids = {s.device_id for s in record.samples} | {
        step.device_id for step in record.steps if step.device_id
    }
    device_names = sorted(
        record.device_meta.get(did, ("", did))[1] for did in used_device_ids
    )

    parts: list[str] = []
    parts.append('<div style="font-family: \'Segoe UI\', \'DejaVu Sans\', Arial, sans-serif; color: #1e2530; '
                 'max-width: 900px;">')
    parts.append(f'<h1 style="margin-bottom:4px;">{html.escape(tr("Testablauf-Report"))}</h1>')
    parts.append(
        f'<p style="color:{_TEXT_MUTED}; margin-top:0;">'
        f'{html.escape(tr("Testablauf:"))} <b>{html.escape(record.testcase_name)}</b>'
        f' &middot; LAB CONTROL v{__version__}'
        f' &middot; {html.escape(tr("Erstellt:"))} {html.escape(_fmt_wall(time.time()))}</p>'
    )

    parts.append(
        f'<table style="width:100%; border-collapse:collapse; margin:12px 0;">'
        f'<tr><td style="background:{verdict_color}; color:#ffffff; font-weight:bold; '
        f'padding:10px 14px; border-radius:4px;">{html.escape(verdict_text)}</td></tr></table>'
    )
    if record.outcome in ("stopped", "error"):
        parts.append(
            f'<p style="color:{_COLOR_STOPPED};">'
            f'{html.escape(tr("Lauf wurde vorzeitig beendet – Report enthält Teildaten."))}</p>'
        )

    def th(text: str) -> str:
        return f'<th style="text-align:left; border-bottom:2px solid {_BORDER}; padding:4px 8px;">{html.escape(text)}</th>'

    def td(text: str, bold: bool = False) -> str:
        style = f'padding:4px 8px; border-bottom:1px solid {_BORDER};'
        if bold:
            style += 'font-weight:bold;'
        return f'<td style="{style}">{html.escape(str(text))}</td>'

    parts.append('<h2>' + html.escape(tr("Übersicht")) + '</h2>')
    parts.append('<table style="border-collapse:collapse;">')
    overview = [
        (tr("Start:"), _fmt_wall(record.started_at)),
        (tr("Ende:"), _fmt_wall(record.ended_at)),
        (tr("Dauer:"), _fmt_hms(duration)),
        (tr("Geräte:"), ", ".join(device_names) if device_names else "–"),
    ]
    meta = record.meta or {}
    if meta.get("description"):
        overview.insert(0, (tr("Beschreibung:"), meta["description"]))
    if meta.get("requirements"):
        overview.append((tr("Anforderungen:"), ", ".join(meta["requirements"])))
    if meta.get("variant"):
        overview.append((tr("Variante:"), meta["variant"]))
    if meta.get("parameters"):
        overview.append((tr("Parameter:"), ", ".join(f"{k} = {v:g}" for k, v in sorted(meta["parameters"].items()))))
    if record.interlock_groups:
        groups = "; ".join(" / ".join(record.device_meta.get(d, ("", d))[1] for d in group)
                           for group in record.interlock_groups)
        state = tr("aufgehoben (Quelle/Senke)") if meta.get("source_sink") else tr("aktiv")
        overview.append((tr("Verriegelung:"), f"{state}: {groups}"))
    for label, value in overview:
        parts.append(f'<tr>{td(label, bold=True)}{td(value)}</tr>')
    parts.append('</table>')

    if record.instruments:
        parts.append('<h2>' + html.escape(tr("Messmittel")) + '</h2>')
        expired = [r for r in record.instruments if r.get("expired")]
        if expired:
            parts.append(
                f'<p style="color:{_COLOR_FAIL}; font-weight:bold;">'
                + html.escape(tr("Kalibrierung abgelaufen: {devices}",
                                 devices=", ".join(f"{r['label']} ({r['due']})" for r in expired)))
                + '</p>')
        parts.append('<table style="width:100%; border-collapse:collapse;">')
        parts.append('<tr>' + th(tr("Gerät")) + th(tr("Typ")) + th(tr("Seriennr.")) + th(tr("Firmware"))
                     + th(tr("Inventar-Nr.")) + th(tr("Kalibriert")) + th(tr("Fällig")) + '</tr>')
        for row in record.instruments:
            due_cell = td(row.get("due") or "–", bold=bool(row.get("expired")))
            parts.append('<tr>' + td(row.get("label") or row["device_id"]) + td(row.get("model") or "–")
                         + td(row.get("serial") or "–") + td(row.get("firmware") or "–")
                         + td(row.get("inventory") or "–") + td(row.get("calibrated") or "–") + due_cell + '</tr>')
        parts.append('</table>')

    req_rows = requirements.verdicts(record, record.requirement_register)
    if req_rows:
        parts.append('<h2>' + html.escape(tr("Anforderungen")) + '</h2>')
        parts.append('<table style="width:100%; border-collapse:collapse;">')
        parts.append('<tr>' + th(tr("Anforderung")) + th(tr("Titel")) + th(tr("Urteil")) + th(tr("Prüfungen"))
                     + th(tr("Schritte")) + '</tr>')
        backgrounds = {requirements.PASSED: _BG_PASS, requirements.FAILED: _BG_FAIL}
        for item in req_rows:
            style = (f'padding:4px 8px; border-bottom:1px solid {_BORDER};'
                     f' background:{backgrounds.get(item["verdict"], "transparent")};')
            verdict = tr(requirements.VERDICT_DE[item["verdict"]])
            checks = tr("{n} gelaufen, {failed} verletzt", n=item["executions"], failed=item["failed"])
            steps = ", ".join(str(s) for s in item["steps"]) or tr("ganzer Ablauf")
            parts.append(''.join(f'<td style="{style}">{html.escape(str(v))}</td>'
                                 for v in (item["id"], item["title"] or "–", verdict, checks, steps)).join(
                ('<tr>', '</tr>')))
        parts.append('</table>')

    step_rows = _step_result_rows(record)
    parts.append('<h2>' + html.escape(tr("Schritt-Ergebnisse")) + '</h2>')
    if not step_rows:
        parts.append(f'<p style="color:{_TEXT_MUTED};">{html.escape(tr("Keine Prüfungen definiert"))}</p>')
    else:
        parts.append('<table style="width:100%; border-collapse:collapse;">')
        parts.append(
            '<tr>' + th("#") + th(tr("Gerät")) + th(tr("Aktion")) + th(tr("Prüfung"))
            + th(tr("Ausführungen")) + th(tr("Ergebnis")) + th(tr("Gemessen")) + '</tr>'
        )
        for index, step, sticky_failed, total, failed, last_value in step_rows:
            row_bg = _BG_FAIL if sticky_failed else _BG_PASS
            device = _device_display(record, step.device_kind, step.device_id)
            action = action_label(step.device_kind, step.action)
            unit = check_unit(step)
            result_text = (
                tr("{failed}/{total} fehlgeschlagen", failed=failed, total=total)
                if sticky_failed else tr("{total}/{total} bestanden", total=total)
            )
            measured_text = f"{last_value:g} {unit}".rstrip() if last_value is not None else "–"
            cell_style = f'padding:4px 8px; border-bottom:1px solid {_BORDER}; background:{row_bg};'
            parts.append(
                f'<tr>'
                f'<td style="{cell_style}">{index + 1}</td>'
                f'<td style="{cell_style}">{html.escape(device)}</td>'
                f'<td style="{cell_style}">{html.escape(action)}</td>'
                f'<td style="{cell_style}">{html.escape(check_summary(step))}</td>'
                f'<td style="{cell_style}">{total}</td>'
                f'<td style="{cell_style}">{html.escape(result_text)}</td>'
                f'<td style="{cell_style}">{html.escape(measured_text)}</td>'
                f'</tr>'
            )
        parts.append('</table>')

    parts.extend(_shutdown_html(record, th, td))

    timing = run_results.timing_rows(record)
    if timing:
        parts.append('<h2>' + html.escape(tr("Zeitprüfungen")) + '</h2>')
        parts.append('<table style="width:100%; border-collapse:collapse;">')
        parts.append('<tr>' + th("#") + th(tr("Prüfung")) + th(tr("Ergebnis")) + th(tr("Gemessen"))
                     + th(tr("Auflösung")) + th(tr("Meldung")) + '</tr>')
        for row in timing:
            bg = _BG_PASS if row["passed"] else _BG_FAIL
            style = f'padding:4px 8px; border-bottom:1px solid {_BORDER}; background:{bg};'
            resolution = (f'{row["resolution_ms"]:g} ms ({row["samples"]})' if row["resolution_ms"] is not None
                          else f'– ({row["samples"]})')
            cells = (row["step"], row["check"], tr("bestanden") if row["passed"] else tr("verletzt"),
                     f'{row["value"]:g} {row["unit"]}'.strip(), resolution, row["message"] or "–")
            parts.append('<tr>' + ''.join(f'<td style="{style}">{html.escape(str(c))}</td>' for c in cells) + '</tr>')
        parts.append('</table>')

    setpoint_items = run_results.setpoint_runs(record)
    if setpoint_items:
        parts.append('<h2>' + html.escape(tr("Sollwertverläufe")) + '</h2>')
        parts.append('<table style="width:100%; border-collapse:collapse;">')
        parts.append('<tr>' + th("#") + th(tr("Gerät")) + th(tr("Zielgröße")) + th(tr("Sollwerte"))
                     + th(tr("Von → bis")) + th(tr("Abstand min/mittel/max")) + '</tr>')
        for item in setpoint_items:
            step = record.steps[item["index"]]
            gaps = item["interval_ms"]
            gap_text = (f'{gaps["min"]:g} / {gaps["mean"]:g} / {gaps["max"]:g} ms' if gaps else "–")
            if len(item["executions"]) > 1:
                gap_text += " · " + tr("{n} Ausführungen", n=len(item["executions"]))
            cells = (item["index"] + 1, _device_display(record, step.device_kind, item["device_id"]),
                     action_label(step.device_kind, item["target"]), item["count"],
                     f'{item["first"]:g} → {item["last"]:g}', gap_text)
            style = f'padding:4px 8px; border-bottom:1px solid {_BORDER};'
            parts.append('<tr>' + ''.join(f'<td style="{style}">{html.escape(str(c))}</td>' for c in cells) + '</tr>')
        parts.append('</table>')

    scope_rows = run_results.scope_capture_rows(record)
    if scope_rows:
        parts.append('<h2>' + html.escape(tr("Oszilloskop-Erfassungen")) + '</h2>')
        parts.append('<table style="width:100%; border-collapse:collapse;">')
        parts.append('<tr>' + th("#") + th(tr("Gerät")) + th(tr("Scharf geschaltet")) + th(tr("Kennwert"))
                     + th(tr("Kurve (CSV)")) + '</tr>')
        for row, entry in zip(scope_rows, record.scope_captures):
            device = _device_display(record, entry.get("kind", "picoscope"), row["device_id"] or "")
            csv_path = row["csv_path"] or "–"
            cells = (row["step"], device, f'{tr("Schritt {n}", n=row["arm_step"])}: {row["summary"]}',
                     _scope_value_text(entry), csv_path)
            style = f'padding:4px 8px; border-bottom:1px solid {_BORDER};'
            parts.append('<tr>' + ''.join(f'<td style="{style}">{html.escape(str(c))}</td>' for c in cells) + '</tr>')
        parts.append('</table>')

    parts.append('<h2>' + html.escape(tr("Zeitverlauf")) + '</h2>')
    parts.append('<table style="width:100%; border-collapse:collapse;">')
    parts.append(f'<tr>{th(tr("Zeit"))}{th(tr("Ereignis"))}</tr>')
    for offset, text, color in _timeline_rows(record):
        style = f'padding:2px 8px; border-bottom:1px solid {_BORDER};'
        text_style = style + (f'color:{color}; font-weight:bold;' if color else '')
        parts.append(f'<tr><td style="{style}">{html.escape(offset)}</td><td style="{text_style}">{html.escape(text)}</td></tr>')
    parts.append('</table>')

    if image_srcs:
        parts.append('<h2>' + html.escape(tr("Messverlauf")) + '</h2>')
        for title, src in image_srcs:
            parts.append(f'<h3>{html.escape(title)}</h3>')
            parts.append(f'<img src="{src}" width="{_IMG_WIDTH}">')

    parts.append('</div>')
    return "\n".join(parts)


def write_html_report(record: RunRecord, path: Path | None = None) -> Path:
    """Schreibt den Bericht nach `path` (Kommandozeile --report) oder in den Berichtsordner."""
    charts = _render_charts(record)
    image_srcs = [(title, _png_data_uri(image)) for title, image in charts]
    content = build_html(record, image_srcs)
    if path is None:
        REPORTS_DIR.mkdir(exist_ok=True)
        slug = _slugify(record.testcase_name)
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(record.started_at or time.time()))
        path = REPORTS_DIR / f"report_{slug}_{stamp}.html"
    else:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
    full_html = f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(tr('Testablauf-Report'))}</title></head><body>{content}</body></html>"
    path.write_text(full_html, encoding="utf-8")
    return path


def export_pdf(record: RunRecord, path: Path) -> None:
    charts = _render_charts(record)
    doc = QTextDocument()
    for i, (_title, image) in enumerate(charts):
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(f"chart{i}.png"), image)
    image_srcs = [(title, f"chart{i}.png") for i, (title, _image) in enumerate(charts)]
    doc.setHtml(build_html(record, image_srcs))

    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setResolution(96)
    doc.setPageSize(QSizeF(writer.width(), writer.height()))
    doc.print_(writer)
