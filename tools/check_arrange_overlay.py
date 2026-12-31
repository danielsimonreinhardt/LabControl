"""Prueft "Anordnen" mit herausgezoomter Uebersicht (lab_gui/arrange_overlay.py, 0.51.0):

Nutzerfeedback 12.11.2026: im Modus "Anordnen" liess sich nicht wischen, Kacheln ausserhalb des sichtbaren
Bereichs waren nicht erreichbar.
- Anordnen an (Touch): ueber Uebersicht und Steuerung liegt ein Abbild ALLER Kacheln, ganz sichtbar
- Kachel im Abbild greifen und auf eine andere ziehen: Reihenfolge (Uebersicht) bzw. Zelle (Steuerung)
  aendert sich und wird gespeichert
- Tipp ohne Bewegung aendert nichts
- seit 1.0.5: schon beim Ziehen ruecken die anderen Kacheln zur Seite, abgelegt wird im gezeigten Platz
- Anordnen aus: Abbild weg

Offscreen, Simulation, keine Hardware.  Aufruf:  python tools/check_arrange_overlay.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "device-driver"), str(ROOT / "lab_gui")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DATA = Path(tempfile.mkdtemp(prefix="lc-arrange-check-"))
os.environ["LABCONTROL_DATA_DIR"] = str(DATA)
(DATA / "settings.json").write_text(json.dumps({"simulation_mode": True, "touch_mode": True}), encoding="utf-8")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if ok else 'FEHL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def pump(app, n: int = 20) -> None:
    for _ in range(n):
        app.processEvents()
        QTest.qWait(10)


def drag(overlay, start: QPointF, end: QPointF, before_release=None) -> None:
    a, b = start.toPoint(), end.toPoint()
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, a)
    for i in range(1, 6):
        QTest.mouseMove(overlay, a + (b - a) * i / 5)
    # Der Finger ruht kurz am Ziel: die 5 groben Spruenge allein messen die letzte Zelle noch an der Vorschau des
    # vorletzten Sprungs (Kachel landet vor einer zwei Zeilen hohen Kachel eine Zeile zu tief)
    QTest.mouseMove(overlay, b + QPoint(0, 1))
    QTest.mouseMove(overlay, b)
    if before_release is not None:
        before_release()
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b)


def main() -> int:
    app = QApplication.instance() or QApplication([])
    import no_hardware
    no_hardware.block()
    from arrange_overlay import ArrangeOverlay
    from i18n import Translator
    from main_window import MainWindow
    from settings import Settings

    settings = Settings()
    Translator.instance().set_language(settings.language)
    w = MainWindow(settings)
    w.resize(1024, 600)
    w.show()
    QTest.qWait(2000)
    pump(app)

    print("Anordnen an")
    w._top_bar._arrange_button.setChecked(True)
    w.tabs.setCurrentWidget(w._overview_page)
    pump(app)
    overlays = [o for o in w.findChildren(ArrangeOverlay) if o.isVisible()]
    check("Abbild ueber Uebersicht und Steuerung", len(w._arrange_overlays) == 2, str(len(w._arrange_overlays)))
    # Touch: die Seite um das Dashboard scrollt -- das Abbild muss ueber ihrem sichtbaren Ausschnitt liegen
    dash_overlay = next(o for o in w._arrange_overlays if o.parent() is w._overview_page)
    dash_overlay.refresh()
    rects = dash_overlay._rects
    check("Abbild zeigt alle sichtbaren Kacheln der Uebersicht", len(rects) >= 3
          and set(rects) == {d for d, p in w.dashboard._panels.items() if p.isVisible()}, str(sorted(rects)))
    inside = all(dash_overlay.rect().contains(dash_overlay._to_overlay(r).toAlignedRect()) for r in rects.values())
    on_screen = dash_overlay.height() <= w.height() and dash_overlay.width() <= w.width()
    content_h = w.dashboard.scroll_area().widget().height()
    check("alle Kacheln ganz im Bild (herausgezoomt)", inside and on_screen
          and (dash_overlay.scale() < 1.0 or content_h <= dash_overlay.height()),
          f"Massstab {dash_overlay.scale():.2f}, Abbild {dash_overlay.height()} px, Inhalt {content_h} px")
    check("Abbild ist sichtbar", dash_overlay in overlays)

    order_before = w.dashboard._current_order()
    first, last = order_before[0], [d for d in order_before if d in rects][-1]
    start = dash_overlay._to_overlay(rects[first]).center()
    QTest.mousePress(dash_overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start.toPoint())
    QTest.mouseRelease(dash_overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start.toPoint())
    pump(app)
    check("Tipp ohne Bewegung aendert nichts", w.dashboard._current_order() == order_before)

    target = dash_overlay._to_overlay(rects[last])
    during: dict = {}

    def look_dash() -> None:
        during["rects"] = dict(dash_overlay._rects)
        during["hidden"] = w.dashboard._panels[first].isHidden()
        during["order"] = w.dashboard._current_order()

    drag(dash_overlay, start, QPointF(target.right() - 2, target.center().y()), look_dash)
    moved = [d for d in rects if d != first and d in during["rects"] and during["rects"][d] != rects[d]]
    check("Uebersicht: beim Ziehen ruecken andere Kacheln zur Seite (1.0.5)", bool(moved) and during["hidden"]
          and during["order"].index(first) > during["order"].index(last), f"{moved} {during['order']}")
    pump(app)
    order_after = w.dashboard._current_order()
    check("Uebersicht: gezogene Kachel steht jetzt hinten", order_after.index(first) > order_after.index(last),
          f"{order_before} -> {order_after}")
    saved = json.loads((DATA / "settings.json").read_text(encoding="utf-8")).get("panel_order", [])
    check("Reihenfolge gespeichert", [d for d in saved if d in order_after] == order_after, str(saved))

    print("Steuerung")
    w.tabs.setCurrentWidget(w.control_tab)
    pump(app)
    ctrl_overlay = next(o for o in w._arrange_overlays if o.parent() is w.control_tab.scroll_area())
    ctrl_overlay.refresh()
    crects = ctrl_overlay._rects
    check("Abbild zeigt alle Kacheln der Steuerung", set(crects) == {d for d, s in w.control_tab._sections.items()
                                                                      if s.isVisible()}, str(sorted(crects)))
    inside = all(ctrl_overlay.rect().contains(ctrl_overlay._to_overlay(r).toAlignedRect()) for r in crects.values())
    check("Steuerung: alle Kacheln ganz im Bild", inside and ctrl_overlay.height() <= w.height(),
          f"Massstab {ctrl_overlay.scale():.2f}, Abbild {ctrl_overlay.height()} px")
    cells_before = dict(w.control_tab._positions(w.control_tab._placed_ids()))
    ids = sorted(crects, key=lambda d: (crects[d].y(), crects[d].x()))
    a = ids[0]
    # Ziel: die hinterste gleich grosse Kachel -- auf eine anders grosse Kachel abgelegt rueckt die gezogene
    # regelgerecht in die naechste freie Zelle (unter Linux sind die Kacheln wegen der Schrift hoeher, CI 12.11.)
    same = [d for d in ids[1:] if w.control_tab._tile_span(d) == w.control_tab._tile_span(a)]
    b = same[-1] if same else ids[-1]
    ct = w.control_tab
    ct._grid.activate()
    debug = (f"Abbild-Rechteck {b}: {crects[b].getRect()}, Raster-Zelle {ct._grid.cellRect(*cells_before[b]).getRect()}, "
             f"Ziel aus Abbild {ct._nearest_grid_cell(crects[b].x(), crects[b].y())}, touch={ct._touch_layout}")
    seen: dict = {}

    def look_ctrl() -> None:
        seen["preview"] = dict(ct._drag_preview_cells or {})
        seen["rects"] = dict(ctrl_overlay._rects)

    drag(ctrl_overlay, ctrl_overlay._to_overlay(crects[a]).topLeft() + QPointF(6, 6),
         ctrl_overlay._to_overlay(crects[b]).topLeft() + QPointF(6, 6), look_ctrl)
    pump(app)
    cells_after = dict(w.control_tab._positions(w.control_tab._placed_ids()))
    shifted = [d for d in crects if d != a and d in seen["rects"] and seen["rects"][d] != crects[d]]
    check("Steuerung: beim Ziehen ruecken andere Kacheln zur Seite (1.0.5)", bool(shifted), str(seen["preview"]))
    check("Steuerung: Kachel landet im beim Loslassen gezeigten Platz", seen["preview"].get(a) is not None
          and cells_after.get(a) == seen["preview"].get(a), f"{seen['preview'].get(a)} -> {cells_after.get(a)}")
    # Beim Ziehen nach unten ruecken die Kacheln darueber nach oben: unter dem Finger liegt am Ende hoechstens
    # eine Zeile weiter als die Zielkachel vorher
    check("Steuerung: Kachel hat die Zelle gewechselt (an der Zielkachel)",
          cells_after.get(a) != cells_before.get(a) and abs(cells_after[a][0] - cells_before[b][0]) <= 1
          and cells_after[a][1] == cells_before[b][1],
          f"{debug}; {a}: {cells_before.get(a)} -> {cells_after.get(a)}, Ziel {b} {cells_before.get(b)}, "
          f"Spannen {w.control_tab._tile_span(a)}/{w.control_tab._tile_span(b)}, Spalten {w.control_tab._max_cols}, "
          f"vorher {sorted(cells_before.items(), key=lambda kv: kv[1])}, nachher {sorted(cells_after.items(), key=lambda kv: kv[1])}")

    print("Anordnen aus")
    w._top_bar._arrange_button.setChecked(False)
    pump(app)
    check("Abbild weg", not w._arrange_overlays and not [o for o in w.findChildren(ArrangeOverlay) if o.isVisible()])

    w.close()
    pump(app)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} PRUEFUNG(EN) FEHLGESCHLAGEN: {FAILURES}")
        return 1
    print("Alles ok.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
