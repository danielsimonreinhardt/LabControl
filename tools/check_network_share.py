"""Prueft die Netzwerk-Freigabe (siehe lab_gui/share_server.py) auf allen
vier Ebenen -- reine Logik, echter Socket, Einstellungen, ganze App.

Nicht Teil der laufenden App und kein Testframework: das Projekt kommt
bewusst ohne pytest aus, deshalb ein eigenstaendiges Skript nach dem
Muster der uebrigen tools/-Skripte. Von Hand aufzurufen, nachdem an
share_api.py, share_render.py, share_server.py, live_state.py oder am
Netzwerk-Reiter in settings_tab.py etwas geaendert wurde.

    python tools/check_network_share.py              # alles
    python tools/check_network_share.py pure server  # nur diese Abschnitte

Abschnitte:
  pure      share_api/share_render -- Routing, Zugriffspruefung, Freigabe-
            liste, HTML-Escaping. Laeuft OHNE QApplication und OHNE Socket;
            faellt dieser Abschnitt beim Import um, hat sich versehentlich
            ein Qt-Import in die reine Schicht geschlichen.
  remote    Schreib-Endpoints (Fernsteuerung) der reinen API-Schicht mit einem
            Stub-Executor: Token, Reihenfolge der Abweisungen, Validierung,
            Sicherheits-Grenzwerte, ALLE AUS. Ohne Qt, ohne Socket.
  scopes    Oszilloskop-Endpoints (/scopes, /captures) mit echtem ScopeService
            und simuliertem Scope: Freigabe "Messen", Token, Fehlercodes,
            Testablauf-Vorrang, Trennen. Ohne Socket, ohne Hardware.
  server    ShareServer an einem echt gebundenen Port: Start/Stopp,
            Portwechsel, belegter Port, Nebenlaeufigkeit, sauberes Beenden.
  settings  Der Freigabe-Block in settings.py inkl. Deep-Merge gegen eine
            kaputt editierte settings.json.
  i18n      Vollstaendigkeit der Sprachdateien und Live-Umschaltung.
  windowed  Anfragen bei sys.stderr is None -- so verhaelt sich die
            gebaute .exe (--windowed). Faengt den Absturz ab, der sonst
            NUR im Release auftritt.
  app       Die komplette App im Simulationsmodus gegen echte HTTP-Anfragen.

settings.json und device_labels.json werden fuer die Abschnitte "settings"
und "app" in ein Temp-Verzeichnis umgelenkt -- der echte Stand des Nutzers
bleibt unberuehrt.
"""
from __future__ import annotations

import ast
import json
import os
import pathlib
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))                    # fuer scope_api, labcontrol_mcp, ...
sys.path.insert(0, str(ROOT / "device-driver"))  # fuer microhil, can_bus, ...
sys.path.insert(0, str(ROOT / "lab_gui"))        # fuer share_api, live_state, ...

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("  OK   " if ok else "  FEHL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILURES.append(name)


def head(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


# ---------------------------------------------------------------- pure ----

class _Stub:
    """Ersetzt LiveState: liefert einen festen Schnappschuss."""

    def __init__(self, snap):
        self._snap = snap

    def snapshot(self, device_ids=None):
        return self._snap


def _snap(lock="free", read_token=False, token=""):
    return {
        "devices": {
            "psu:SIM": {"kind": "psu", "label": "Netzteil 1", "online": True,
                        "fields": {"voltage": 12.003, "current": 0.512, "mode": "CV"},
                        "age_s": 0.12, "stale": False},
            # Label mit Markup: Geraetenamen sind Nutzereingaben und muessen
            # im HTML escaped werden.
            "load:SIM": {"kind": "load", "label": "Last <b>1</b>", "online": True,
                         "fields": {"voltage": 11.9, "current": 1.25,
                                    "power": 14.875, "mode": "CC"},
                         "age_s": 0.2, "stale": False},
            "hil:SIM": {"kind": "hil", "label": "HIL", "online": True,
                        "fields": {"ain1": 1234.0}, "age_s": 0.1, "stale": False},
        },
        "share": {
            "read_requires_token": read_token, "token": token,
            "devices": {"psu:SIM": {"read": True, "control": False},
                        "load:SIM": {"read": True, "control": False},
                        "hil:SIM": {"read": False, "control": False}},
        },
        "labels": {("psu", "voltage"): "Voltage", ("psu", "current"): "Current",
                   ("psu", "mode"): "Mode"},
        "lock": lock, "safety": "armed", "test_running": lock == "test_running",
    }


def section_pure() -> None:
    head("pure -- share_api / share_render (ohne Qt, ohne Socket)")
    import share_api
    import share_render

    check("keine Qt-Abhaengigkeit in der reinen Schicht", "PySide6" not in sys.modules)

    app_info = {"version": "0.0.0", "simulation": True, "uptime_s": 1.0,
                "base_url": "http://127.0.0.1:8420"}
    no_header = lambda _name: None

    def get(path, hdr=no_header, snap=None):
        return share_api.dispatch("GET", path, hdr, _Stub(snap or _snap()), app_info)

    def body(resp):
        return json.loads(resp.body.decode("utf-8"))

    check("status zaehlt nur freigegebene Kacheln", body(get("/api/v1/status"))["tiles"] == 2)
    check("Schreibzugriff immer tokenpflichtig",
          body(get("/api/v1/status"))["auth"]["control_token_required"] is True)

    ids = [t["id"] for t in body(get("/api/v1/tiles"))["tiles"]]
    check("nicht freigegebene Kachel fehlt in der Liste", "hil:SIM" not in ids, str(ids))

    tile = body(get("/api/v1/tiles/psu:SIM"))
    check("Feldreihenfolge aus dem Katalog",
          [f["key"] for f in tile["fields"]] == ["voltage", "current", "mode"])
    check("uebersetzter Feldname wird benutzt", tile["fields"][0]["name"] == "Voltage")
    check("numerisch -> value, Text -> text",
          "value" in tile["fields"][0] and "text" not in tile["fields"][0]
          and "text" in tile["fields"][2] and "value" not in tile["fields"][2])

    a, b = get("/api/v1/tiles/hil:SIM"), get("/api/v1/tiles/psu:GIBTESNICHT")
    check("gesperrt und nicht existent sind ununterscheidbar",
          (a.status, a.body) == (b.status, b.body) == (404, b'{"v":1,"error":"unknown_tile"}'))

    check("prozentkodierte Geraete-ID", get("/api/v1/tiles/psu%3ASIM").status == 200)
    check("Sammelabruf filtert Nichtfreigegebenes",
          [t["id"] for t in body(get("/api/v1/values?tiles=psu:SIM,hil:SIM"))["tiles"]] == ["psu:SIM"])
    check("Obergrenze von 20 Kachel-IDs greift",
          len(share_api._requested_ids({"tiles": [",".join(f"x{n}" for n in range(50))]},
                                       "tiles")) == 20)

    guarded = _snap(read_token=True, token="geheim")
    bearer = lambda n: "Bearer geheim" if n == "Authorization" else None
    wrong = lambda n: "Bearer falsch" if n == "Authorization" else None
    check("ohne Token abgewiesen", get("/api/v1/tiles", snap=guarded).status == 401)
    check("WWW-Authenticate gesetzt",
          bool(get("/api/v1/tiles", snap=guarded).headers.get("WWW-Authenticate")))
    check("Token als Query akzeptiert", get("/api/v1/tiles?token=geheim", snap=guarded).status == 200)
    check("Token als Bearer akzeptiert", get("/api/v1/tiles", bearer, guarded).status == 200)
    check("falscher Token abgewiesen", get("/api/v1/tiles", wrong, guarded).status == 401)
    check("auch /display ist geschuetzt", get("/display", snap=guarded).status == 401)
    check("Token verlangt aber keiner gesetzt -> 503 statt 401",
          get("/api/v1/tiles", snap=_snap(read_token=True, token="")).status == 503)

    check("POST auf einen Lese-Pfad -> 405",
          share_api.dispatch("POST", "/api/v1/tiles", no_header, _Stub(_snap()), app_info).status == 405)
    check("GET auf .../actions -> 404 (nur POST)",
          get("/api/v1/tiles/psu:SIM/actions").status == 404)
    check("kein Dateisystem-Pfad erreichbar",
          get("/etc/passwd").status == 404 and get("/../../settings.json").status == 404)

    display = get("/display?tile=psu:SIM&refresh=5")
    check("Display-Seite unter 1500 Byte", len(display.body) < 1500, f"{len(display.body)} Byte")
    check("Meta-Refresh gesetzt", b'http-equiv="refresh" content="5"' in display.body)
    check("refresh=0 laesst Meta-Refresh weg",
          b"http-equiv" not in get("/display?tile=psu:SIM&refresh=0").body)

    escaped = get("/display?tile=load:SIM").body.decode("utf-8")
    check("Geraetelabel wird HTML-escaped", "<b>1</b>" not in escaped and "&lt;b&gt;" in escaped)

    text = get("/display?tile=psu:SIM&fmt=text").body.decode("utf-8")
    check("Textformat liefert key=value",
          text.startswith("lock=free") and "voltage=12.003 V" in text and "mode=CV" in text)

    stale = _snap()
    stale["devices"]["psu:SIM"].update({"online": False, "stale": True, "age_s": 7.5})
    marked = get("/display?tile=psu:SIM", snap=stale).body.decode("utf-8")
    check("getrennter Wert wird markiert", 'class="v s"' in marked and "getrennt" in marked)
    check("Sperrgrund steht auf der Seite",
          "Sicherheitsabschaltung" in
          get("/display?tile=psu:SIM", snap=_snap(lock="safety_tripped")).body.decode("utf-8"))

    index = get("/").body.decode("utf-8")
    check("Startseite listet nur Freigegebenes",
          "/display?tile=psu:SIM" in index and "hil:SIM" not in index)
    check("Token ist eindeutig", share_api.new_token() != share_api.new_token())

    fv = share_render.format_value
    check("Zahlformatierung je Einheit",
          (fv(12.0, "V"), fv(14.875, "W"), fv(1234.0, "mV"), fv(42, ""), fv(True, ""))
          == ("12.000", "14.88", "1234", "42", "1"))


# -------------------------------------------------------------- remote ----

class _Executor:
    """Ersetzt share_remote.RemoteBridge: merkt sich Aufrufe und liefert ein
    vorgegebenes Ergebnis."""

    def __init__(self, share_api):
        self.api = share_api
        self.calls: list = []
        self.locals: list = []
        self.all_off_calls: list = []
        self.next_result = share_api.RemoteResult("ok")

    def submit_action(self, device_id, kind, action, value, channel, client, local=False, verbund=False, program=False):
        self.calls.append((device_id, kind, action, value, channel, client))
        self.locals.append(local)
        return self.next_result

    def submit_all_off(self, client):
        self.all_off_calls.append(client)
        return self.next_result


def _snap_rw(lock="free", remote=True, token="tok", control=True, online=True, limits=None,
             local_bypass=False):
    """Schnappschuss mit Fernsteuer-Zustand. psu:SIM/load:SIM/hil:SIM/can:SIM
    sind lesbar; steuerbar sind sie nur, wenn `control` gesetzt ist."""
    snap = _snap(token=token)
    snap["devices"]["psu:SIM"]["online"] = online
    snap["devices"]["hil:SIM"] = {"kind": "hil", "label": "HIL", "online": True,
                                  "fields": {"out1": 0}, "age_s": 0.1, "stale": False}
    snap["devices"]["can:SIM"] = {"kind": "can", "label": "CAN", "online": True,
                                  "fields": {"tx_count": 1}, "age_s": 0.1, "stale": False}
    snap["share"]["devices"] = {
        "psu:SIM": {"read": True, "control": control},
        "load:SIM": {"read": True, "control": control},
        "hil:SIM": {"read": True, "control": control},
        "can:SIM": {"read": True, "control": True},   # von Hand editiert: darf NIE steuerbar sein
    }
    snap["lock"] = lock
    snap["test_running"] = lock == "test_running"
    snap["remote"] = {"active": remote, "remaining_s": 1800.0 if remote else 0.0}
    snap["safety_limits"] = limits or {}
    snap["share"]["local_bypass"] = local_bypass
    return snap


def section_remote() -> None:
    head("remote -- Schreib-Endpoints der reinen API-Schicht (Stub-Executor)")
    import share_api
    import remote_actions

    app_info = {"version": "0.0.0", "simulation": True, "uptime_s": 1.0, "base_url": ""}
    bearer = lambda n: "Bearer tok" if n == "Authorization" else None
    no_header = lambda _n: None

    def post(path, payload=None, snap=None, hdr=bearer, raw=None, executor=None, local=False):
        ex = executor or _Executor(share_api)
        body = raw if raw is not None else json.dumps(payload if payload is not None else {}).encode()
        resp = share_api.dispatch("POST", path, hdr, _Stub(snap or _snap_rw()), app_info,
                                  body=body, executor=ex, client="10.0.0.9", local=local)
        return resp, ex

    def data(resp):
        return json.loads(resp.body.decode("utf-8"))

    act = "/api/v1/tiles/psu:SIM/actions"
    good = {"action": "PSU_VOLT", "value": 12.0}

    # -- Token --------------------------------------------------------------
    check("ohne Token -> 401", post(act, good, hdr=no_header)[0].status == 401)
    check("falscher Token -> 401",
          post(act, good, hdr=lambda n: "Bearer falsch" if n == "Authorization" else None)[0].status == 401)
    query_only = share_api.dispatch("POST", act + "?token=tok", no_header, _Stub(_snap_rw()), app_info,
                                    body=json.dumps(good).encode(), executor=_Executor(share_api))
    check("Token in der URL gilt beim Schreiben NICHT", query_only.status == 401)
    check("kein Token konfiguriert -> 503 statt 401",
          post(act, good, snap=_snap_rw(token=""))[0].status == 503)
    open_read = _snap_rw()
    open_read["share"]["read_requires_token"] = False
    check("Lesen tokenfrei macht Schreiben nicht tokenfrei",
          post(act, good, snap=open_read, hdr=no_header)[0].status == 401)

    # -- Routen -------------------------------------------------------------
    check("POST auf Lese-Pfad -> 405 (auch ohne Token)",
          post("/api/v1/tiles", hdr=no_header)[0].status == 405)
    check("POST auf unbekannten Pfad -> 404", post("/api/v1/gibtesnicht")[0].status == 404)
    check("Unterpfad-Injektion -> 404", post("/api/v1/tiles/psu:SIM/x/actions", good)[0].status == 404)
    hidden, nonexist = post("/api/v1/tiles/nicht:da/actions", good)[0], None
    snap_hidden = _snap_rw()
    snap_hidden["share"]["devices"]["psu:SIM"]["read"] = False
    nonexist = post("/api/v1/tiles/nicht:da/actions", good, snap=snap_hidden)[0]
    hidden = post(act, good, snap=snap_hidden)[0]
    check("nicht freigegeben und nicht existent sind ununterscheidbar",
          (hidden.status, hidden.body) == (nonexist.status, nonexist.body) and hidden.status == 404)

    # -- Reihenfolge der Abweisungen -------------------------------------------
    resp, ex = post(act, good, snap=_snap_rw(control=False))
    check("Kachel nicht fuer Steuern freigegeben -> 403",
          resp.status == 403 and data(resp)["error"] == "control_not_permitted" and not ex.calls)
    resp, ex = post(act, good, snap=_snap_rw(remote=False))
    check("Hauptschalter aus -> 403",
          resp.status == 403 and data(resp)["error"] == "remote_control_inactive" and not ex.calls)
    resp, ex = post(act, good, snap=_snap_rw(lock="test_running"))
    check("Testlauf -> 409 mit Sperrgrund",
          resp.status == 409 and data(resp)["lock"] == "test_running" and not ex.calls)
    resp, ex = post(act, good, snap=_snap_rw(lock="safety_tripped"))
    check("Sicherheitsabschaltung -> 409", resp.status == 409 and data(resp)["lock"] == "safety_tripped")
    resp, ex = post(act, good, snap=_snap_rw(online=False))
    check("Geraet offline -> 409", resp.status == 409 and data(resp)["error"] == "device_offline")
    resp, ex = post("/api/v1/tiles/can:SIM/actions", {"action": "CAN_SEND"})
    check("CAN nie steuerbar, auch wenn von Hand freigegeben",
          resp.status == 403 and not ex.calls)

    # -- Rumpf ---------------------------------------------------------------
    for label, raw in (("kein JSON", b"{kaputt"), ("leer", b""), ("Liste statt Objekt", b"[1,2]"),
                       ("zu gross", b'{"action":"' + b"x" * 5000 + b'"}')):
        resp, ex = post(act, raw=raw)
        check(f"Rumpf {label} -> 400", resp.status == 400 and data(resp)["error"] == "invalid_body"
              and not ex.calls)

    # -- Validierung -----------------------------------------------------------
    cases = [
        ({"action": "GIBTESNICHT"}, "unknown_action"),
        ({"action": "CAN_SEND"}, "unknown_action"),
        ({"action": "OUT_ON"}, "unknown_action"),              # Last-Aktion an einem Netzteil
        ({}, "unknown_action"),
        ({"action": 5}, "unknown_action"),
        ({"action": "PSU_VOLT"}, "value_required"),
        ({"action": "PSU_VOLT", "value": "12"}, "invalid_value"),
        ({"action": "PSU_VOLT", "value": True}, "invalid_value"),
        ({"action": "PSU_VOLT", "value": 0.5}, "value_out_of_range"),   # < 1 V wuerde ignoriert
        ({"action": "PSU_VOLT", "value": 60.1}, "value_out_of_range"),
        ({"action": "PSU_CURR", "value": -1}, "value_out_of_range"),
    ]
    for payload, expected in cases:
        resp, ex = post(act, payload)
        check(f"{payload} -> {expected}",
              resp.status == 400 and data(resp)["error"] == expected and not ex.calls,
              f"{resp.status} {data(resp).get('error')}")
    resp, _ = post(act, raw=b'{"action":"PSU_VOLT","value":NaN}')
    check("NaN wird abgelehnt", resp.status == 400 and data(resp)["error"] == "invalid_value")
    resp, _ = post(act, raw=b'{"action":"PSU_VOLT","value":Infinity}')
    check("Infinity wird abgelehnt", resp.status == 400)

    hil = "/api/v1/tiles/hil:SIM/actions"
    for payload, expected in (({"action": "HIL_OUT_ON"}, "channel_required"),
                              ({"action": "HIL_OUT_ON", "channel": 0}, "channel_out_of_range"),
                              ({"action": "HIL_OUT_ON", "channel": 9}, "channel_out_of_range"),
                              ({"action": "HIL_RELAY_ON", "channel": 5}, "channel_out_of_range"),
                              ({"action": "HIL_OUT_ON", "channel": "1"}, "invalid_channel"),
                              ({"action": "HIL_AOUT", "channel": 1}, "value_required"),
                              ({"action": "HIL_AOUT", "channel": 3, "value": 100}, "channel_out_of_range"),
                              ({"action": "HIL_AOUT", "channel": 1, "value": 99999}, "value_out_of_range")):
        resp, ex = post(hil, payload)
        check(f"HIL {payload} -> {expected}",
              resp.status == 400 and data(resp)["error"] == expected and not ex.calls,
              f"{resp.status} {data(resp).get('error')}")

    # -- Sicherheits-Grenzwerte ---------------------------------------------------
    limits = {"psu:SIM": {"max_voltage": {"enabled": True, "value": 12.0},
                          "max_current": {"enabled": False, "value": 1.0}}}
    resp, ex = post(act, {"action": "PSU_VOLT", "value": 12.5}, snap=_snap_rw(limits=limits))
    check("Sollwert ueber aktivem Grenzwert -> 400",
          resp.status == 400 and data(resp)["error"] == "exceeds_safety_limit"
          and data(resp)["limit"] == 12.0 and not ex.calls)
    resp, ex = post(act, {"action": "PSU_VOLT", "value": 12.0}, snap=_snap_rw(limits=limits))
    check("Sollwert genau auf dem Grenzwert erlaubt", resp.status == 200 and len(ex.calls) == 1)
    resp, ex = post(act, {"action": "PSU_CURR", "value": 9.0}, snap=_snap_rw(limits=limits))
    check("nicht aktivierter Grenzwert zaehlt nicht", resp.status == 200)

    # -- Erfolg ----------------------------------------------------------------
    resp, ex = post(act, {"action": "PSU_VOLT", "value": 12, "channel": 7, "extra": "ignoriert"})
    check("Aktion wird an den Executor uebergeben",
          resp.status == 200 and ex.calls == [("psu:SIM", "psu", "PSU_VOLT", 12.0, 0, "10.0.0.9")],
          str(ex.calls))
    check("Antwort nennt Geraet, Aktion, Wert",
          data(resp)["ok"] is True and data(resp)["device"] == "psu:SIM"
          and data(resp)["action"] == "PSU_VOLT" and data(resp)["value"] == 12.0)
    resp, ex = post("/api/v1/tiles/load:SIM/actions", {"action": "OUT_ON", "value": 99})
    check("Aktion ohne Wert: Wert wird ignoriert",
          resp.status == 200 and ex.calls[0][3] == 0.0 and "value" not in data(resp))
    resp, ex = post(hil, {"action": "HIL_AOUT", "channel": 2, "value": 5000})
    check("HIL: Kanal wird uebergeben", resp.status == 200 and ex.calls[0][4] == 2)
    check("Kachel-ID prozentkodiert",
          post("/api/v1/tiles/psu%3ASIM/actions", good)[0].status == 200)

    # -- Ergebnis des Executors ------------------------------------------------------
    R = share_api.RemoteResult
    for result, status, err in ((R("pending"), 202, None),
                                (R("error", "device_error", "Netzteil nicht verbunden"), 502, "device_error"),
                                (R("error", "locked"), 409, "locked"),
                                (R("error", "inactive"), 403, "remote_control_inactive"),
                                (R("error", "rate_limited"), 429, "rate_limited"),
                                (R("error", "busy"), 429, "busy")):
        ex = _Executor(share_api)
        ex.next_result = result
        resp, _ = post(act, good, executor=ex)
        body_ = data(resp)
        check(f"Executor {result.status}/{result.code} -> HTTP {status}",
              resp.status == status and body_.get("error") == err,
              f"{resp.status} {body_}")
    ex = _Executor(share_api)
    ex.next_result = R("error", "rate_limited")
    check("429 nennt Retry-After", post(act, good, executor=ex)[0].headers.get("Retry-After") == "1")
    ex = _Executor(share_api)
    ex.next_result = R("error", "device_error", "Netzteil nicht verbunden")
    check("Fehlermeldung des Geraets wird durchgereicht",
          data(post(act, good, executor=ex)[0])["message"] == "Netzteil nicht verbunden")

    # -- ALLE AUS ------------------------------------------------------------------
    for label, snap in (("normal", _snap_rw()),
                        ("Hauptschalter aus", _snap_rw(remote=False)),
                        ("Testlauf", _snap_rw(lock="test_running")),
                        ("nach Abschaltung", _snap_rw(lock="safety_tripped")),
                        ("nichts steuerbar freigegeben", _snap_rw(control=False))):
        resp, ex = post("/api/v1/all-off", snap=snap)
        check(f"ALLE AUS geht: {label}", resp.status == 200 and ex.all_off_calls == ["10.0.0.9"])
    check("ALLE AUS braucht trotzdem den Token",
          post("/api/v1/all-off", hdr=no_header)[0].status == 401)
    ex = _Executor(share_api)
    ex.next_result = R("error", "all_off_incomplete", "psu:COM6;load:X")
    resp, _ = post("/api/v1/all-off", executor=ex)
    check("ALLE AUS meldet fehlgeschlagene Geraete",
          resp.status == 502 and data(resp)["failures"] == ["psu:COM6", "load:X"], str(data(resp)))
    check("ALLE AUS ohne Executor -> 501",
          share_api.dispatch("POST", "/api/v1/all-off", bearer, _Stub(_snap_rw()), app_info).status == 501)

    # -- Lesende Antworten: Fernsteuer-Zustand sichtbar ----------------------------------
    def get(path, snap, local=False):
        return json.loads(share_api.dispatch("GET", path, no_header, _Stub(snap), app_info,
                                             local=local).body)

    tile = get("/api/v1/tiles/psu:SIM", _snap_rw())
    check("Kachel listet ihre Aktionen", {a["action"] for a in tile["actions"]}
          == set(remote_actions.REMOTE_ACTIONS["psu"]))
    check("Kachel meldet: steuerbar jetzt", tile["control"] is True and tile["control_available"] is True
          and tile["control_blocked"] == "")
    volt = next(a for a in tile["actions"] if a["action"] == "PSU_VOLT")
    check("Aktionsbeschreibung nennt Bereich und Einheit",
          volt["value"] == {"unit": "V", "min": 1, "max": 60})
    for snap, reason in ((_snap_rw(remote=False), "remote_control_inactive"),
                         (_snap_rw(lock="test_running"), "locked"),
                         (_snap_rw(online=False), "device_offline")):
        t = get("/api/v1/tiles/psu:SIM", snap)
        check(f"Kachel nennt Sperrgrund {reason}",
              t["control_available"] is False and t["control_blocked"] == reason)
    t = get("/api/v1/tiles/psu:SIM", _snap_rw(control=False))
    check("ohne Steuern-Freigabe keine Aktionen", t["actions"] == [] and t["control"] is False)
    check("CAN-Kachel zeigt nie Aktionen",
          get("/api/v1/tiles/can:SIM", _snap_rw())["actions"] == [])
    status = get("/api/v1/status", _snap_rw())
    check("Status nennt den Hauptschalter",
          status["remote_control"]["active"] is True and status["remote_control"]["remaining_s"] == 1800.0
          and status["remote_control"]["effective"] is True)
    check("Status: Hauptschalter aus",
          get("/api/v1/status", _snap_rw(remote=False))["remote_control"]["active"] is False)

    # -- Lokaler Zugriff (selber Rechner) ohne Hauptschalter --------------------------------------
    off = _snap_rw(remote=False, local_bypass=True)
    resp, ex = post(act, good, snap=off, local=True)
    check("lokal + Ausnahme an + Hauptschalter aus -> 200",
          resp.status == 200 and ex.locals == [True], f"{resp.status} {data(resp)}")
    resp, ex = post(act, good, snap=off, local=False)
    check("von aussen bei aktiver Ausnahme + Hauptschalter aus -> weiter 403",
          resp.status == 403 and data(resp)["error"] == "remote_control_inactive" and not ex.calls)
    resp, ex = post(act, good, snap=_snap_rw(remote=False, local_bypass=False), local=True)
    check("lokal, Ausnahme AUS + Hauptschalter aus -> 403",
          resp.status == 403 and data(resp)["error"] == "remote_control_inactive" and not ex.calls)
    check("lokal, Hauptschalter an: geht wie bisher",
          post(act, good, snap=_snap_rw(remote=True, local_bypass=True), local=True)[0].status == 200)
    # Alles andere gilt fuer lokale Aufrufer unveraendert
    check("lokal: Token bleibt Pflicht",
          post(act, good, snap=off, hdr=no_header, local=True)[0].status == 401)
    check("lokal: falscher Token -> 401",
          post(act, good, snap=off, local=True,
               hdr=lambda n: "Bearer falsch" if n == "Authorization" else None)[0].status == 401)
    resp, _ = post(act, good, snap=_snap_rw(remote=False, control=False, local_bypass=True), local=True)
    check("lokal: 'Steuern' bleibt Pflicht", resp.status == 403 and data(resp)["error"] == "control_not_permitted")
    resp, ex = post(act, good, snap=_snap_rw(remote=False, lock="test_running", local_bypass=True), local=True)
    check("lokal: Testlauf sperrt trotzdem (409)", resp.status == 409 and not ex.calls)
    resp, ex = post(act, good, snap=_snap_rw(remote=False, lock="safety_tripped", local_bypass=True), local=True)
    check("lokal: Sicherheitsabschaltung sperrt trotzdem (409)", resp.status == 409 and not ex.calls)
    check("lokal: Geraet offline -> 409",
          post(act, good, snap=_snap_rw(remote=False, online=False, local_bypass=True), local=True)[0].status == 409)
    check("lokal: Wertebereich gilt weiter",
          post(act, {"action": "PSU_VOLT", "value": 999}, snap=off, local=True)[0].status == 400)
    lim = {"psu:SIM": {"max_voltage": {"enabled": True, "value": 12.0}}}
    check("lokal: aktiver Sicherheits-Grenzwert gilt weiter",
          post(act, {"action": "PSU_VOLT", "value": 20.0},
               snap=_snap_rw(remote=False, limits=lim, local_bypass=True), local=True)[0].status == 400)
    check("lokal: CAN bleibt nie steuerbar",
          post("/api/v1/tiles/can:SIM/actions", {"action": "CAN_SEND"}, snap=off, local=True)[0].status == 403)
    # Lesende Antworten sagen, was fuer DIESEN Aufrufer gilt
    mine = get("/api/v1/tiles/psu:SIM", off, local=True)
    theirs = get("/api/v1/tiles/psu:SIM", off, local=False)
    check("Kachel: fuer lokalen Aufrufer steuerbar, fuer fremden gesperrt",
          mine["control_available"] is True and mine["control_blocked"] == ""
          and theirs["control_available"] is False and theirs["control_blocked"] == "remote_control_inactive")
    st_local = get("/api/v1/status", off, local=True)["remote_control"]
    st_remote = get("/api/v1/status", off, local=False)["remote_control"]
    check("Status: 'effective' unterscheidet lokal und fremd",
          st_local == {"active": False, "remaining_s": 0.0, "effective": True, "local": True, "local_bypass": True,
                       "verbund": False, "program": ""}
          and st_remote["effective"] is False and st_remote["local"] is False, f"{st_local} {st_remote}")
    check("Status: Hauptschalter an -> effective auch fuer fremde",
          get("/api/v1/status", _snap_rw(remote=True), local=False)["remote_control"]["effective"] is True)
    for label, snap_ in (("Hauptschalter aus", _snap_rw(remote=False)),
                         ("Testlauf", _snap_rw(remote=False, lock="test_running"))):
        check(f"ALLE AUS bleibt unabhaengig davon ({label})",
              post("/api/v1/all-off", snap=snap_, local=True)[0].status == 200)

    # -- Nennwerte des Geraets (GMAX) ersetzen den statischen Rahmen ------------------------------
    rated = _snap_rw()
    rated["devices"]["psu:SIM"]["ratings"] = {"max_voltage": 16.2, "max_current": 33.0}
    for payload, want, label in (
            ({"action": "PSU_CURR", "value": 25.0}, 200, "25 A an einem 33-A-Netzteil"),
            ({"action": "PSU_CURR", "value": 33.0}, 200, "genau das Strom-Maximum"),
            ({"action": "PSU_CURR", "value": 33.1}, 400, "knapp ueber dem Strom-Maximum"),
            ({"action": "PSU_VOLT", "value": 16.2}, 200, "genau das Spannungs-Maximum"),
            ({"action": "PSU_VOLT", "value": 20.0}, 400, "20 V an einem 16-V-Netzteil")):
        resp, ex = post(act, payload, snap=rated)
        check(f"Nennwerte: {label} -> {want}", resp.status == want, f"{resp.status} {data(resp)}")
    resp, _ = post(act, {"action": "PSU_VOLT", "value": 20.0}, snap=rated)
    check("Nennwerte: Fehler nennt das Geraete-Maximum",
          data(resp)["error"] == "value_out_of_range" and data(resp)["max"] == 16.2, str(data(resp)))
    tile = get("/api/v1/tiles/psu:SIM", rated)
    ranges = {a["action"]: a["value"] for a in tile["actions"] if "value" in a}
    check("Nennwerte: Aktionsliste zeigt die Maxima des Geraets",
          ranges["PSU_VOLT"]["max"] == 16.2 and ranges["PSU_CURR"]["max"] == 33.0, str(ranges))
    check("Nennwerte: Kachel nennt sie ausdruecklich",
          tile.get("ratings") == {"max_voltage": 16.2, "max_current": 33.0})
    unrated = get("/api/v1/tiles/psu:SIM", _snap_rw())
    ranges = {a["action"]: a["value"] for a in unrated["actions"] if "value" in a}
    check("ohne Nennwerte: statischer Rahmen (60 V / 40 A), keine ratings-Angabe",
          ranges["PSU_VOLT"]["max"] == 60 and ranges["PSU_CURR"]["max"] == 40 and "ratings" not in unrated)
    check("ohne Nennwerte: 25 A gehen (frueher faelschlich bei 10 A gedeckelt)",
          post(act, {"action": "PSU_CURR", "value": 25.0})[0].status == 200)
    check("Nennwert gilt nur fuer das eigene Feld (Last-Strom unberuehrt)",
          post("/api/v1/tiles/load:SIM/actions", {"action": "CURR", "value": 30.0}, snap=rated)[0].status == 200)

    # -- Katalog gegen den Testeditor ------------------------------------------------------
    # Nur hier wird Qt geladen (testcase_model importiert i18n); "pure" prueft
    # vorher, dass die reine Schicht es nicht braucht.
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    import testcase_model as tm
    mismatch = []
    for kind, actions in remote_actions.REMOTE_ACTIONS.items():
        for code, definition in actions.items():
            expected = tm.ACTION_VALUE_RANGE.get(code)
            if expected is None:
                mismatch.append(f"{code}: fehlt in testcase_model")
            elif definition.needs_value and expected != (definition.unit, definition.minimum, definition.maximum):
                mismatch.append(f"{code}: {expected} != {(definition.unit, definition.minimum, definition.maximum)}")
    check("Wertebereiche stimmen mit testcase_model.ACTION_VALUE_RANGE ueberein",
          not mismatch, "; ".join(mismatch))
    check("HIL-Kanalzahlen stimmen mit testcase_model.HIL_CHANNEL_COUNTS ueberein",
          all(remote_actions.REMOTE_ACTIONS["hil"][c].channels == n
              for c, n in tm.HIL_CHANNEL_COUNTS.items() if c in remote_actions.REMOTE_ACTIONS["hil"]))
    known = (set(tm.LOAD_ACTIONS) | set(tm.PSU_ACTIONS) | set(tm.HIL_ACTIONS) | set(tm.FG_ACTIONS)
             | set(tm.BATTSIM_ACTIONS) | set(tm.DMM_ACTIONS))
    check("jede Fernsteuer-Aktion ist ein bekannter Testeditor-Aktionscode",
          all(c in known for a in remote_actions.REMOTE_ACTIONS.values() for c in a))
    check("nie enthalten: CAN_SEND, PICO_*, ARB, microHIL-Lesen",
          not any(c in {"CAN_SEND", "ARB", "PSU_ARB", "HIL_IN_READ", "HIL_AIN_READ"} or c.startswith("PICO_")
                  for a in remote_actions.REMOTE_ACTIONS.values() for c in a))
    reads = {c for a in remote_actions.REMOTE_ACTIONS.values() for c, d in a.items() if d.reads}
    check("Lese-Aktionen ueber das Netz: nur Batterie-Simulator (1.0.8, IO-131) und Multimeter (1.0.14)",
          reads == {"BS_CELL_READ", "BS_STACK_READ"} | set(tm.DMM_READ_ACTIONS), str(sorted(reads)))
    check("Lese-Aktionen sind Lese-Aktionen des Testeditors",
          reads <= set(tm.READ_ACTIONS))


# -------------------------------------------------------------- scopes ----

def _snap_scope(measure=True, read=True, remote=False, token="tok", online=True):
    """Schnappschuss mit dem simulierten Oszilloskop. Hauptschalter standardmaessig
    AUS und Aufruf nicht lokal: Messen darf ihn nicht brauchen (E1)."""
    snap = _snap_rw(remote=remote, token=token, control=False)
    snap["devices"]["picoscope:SIM"] = {"kind": "picoscope", "label": "Oszi", "online": online,
                                        "fields": {"status": "free"}, "age_s": 0.1, "stale": False}
    snap["share"]["devices"]["picoscope:SIM"] = {"read": read, "control": False, "measure": measure}
    return snap


def section_scopes() -> None:
    head("scopes -- Oszilloskop-Endpoints mit echtem ScopeService (simuliertes Scope)")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    import share_api
    from picoscope2000 import mock as pico_mock
    import scope_service
    from scope_service import ScopeService

    pico_mock.MockPicoScope2000.signals = pico_mock.default_signals()
    tmp = tempfile.TemporaryDirectory()
    service = ScopeService(pathlib.Path(tmp.name) / "captures")
    sid = "picoscope:SIM"
    service.on_picoscope_connected(sid, True)
    service.on_picoscope_state(sid, "free", "2204A", "SIM-2204A-0001")

    app_info = {"version": "0.0.0", "simulation": True, "uptime_s": 1.0, "base_url": ""}
    bearer = lambda n: "Bearer tok" if n == "Authorization" else None
    no_header = lambda _n: None

    def call(method, path, payload=None, snap=None, hdr=bearer, scopes=service, raw=None):
        body = raw if raw is not None else (json.dumps(payload).encode() if payload is not None else b"")
        resp = share_api.dispatch(method, path, hdr, _Stub(snap or _snap_scope()), app_info,
                                  body=body, client="10.0.0.9", local=False, scopes=scopes)
        try:
            return resp.status, json.loads(resp.body.decode("utf-8"))
        except ValueError:
            return resp.status, {}

    acq = f"/api/v1/scopes/{sid}/acquire"
    good = {"channels": [{"name": "A", "range_v": 5}, {"name": "B", "range_v": 2}],
            "timing": {"duration_s": 0.01, "pre_trigger_pct": 20},
            "trigger": {"mode": "single", "source": "A", "level_v": 1.65},
            "measurements": ["frequency", "duty", "vpp"]}

    # -- Lesen -------------------------------------------------------------
    status, body = call("GET", "/api/v1/scopes")
    check("GET /scopes listet das Oszilloskop", status == 200 and [x["id"] for x in body["scopes"]] == [sid],
          str(body))
    entry = body["scopes"][0]
    check("Zustand: messbar, idle, Modell", entry["measure"] and entry["measure_available"]
          and entry["state"] == "idle" and entry["model"] == "2204A", str(entry))
    status, body = call("GET", "/api/v1/scopes", snap=_snap_scope(measure=False))
    check("ohne Messen: measure_blocked = measure_not_permitted",
          body["scopes"][0]["measure_blocked"] == "measure_not_permitted")
    status, body = call("GET", "/api/v1/scopes", snap=_snap_scope(read=False))
    check("ohne Lesen unsichtbar", status == 200 and body["scopes"] == [])
    status, body = call("GET", f"/api/v1/scopes/{sid}/capabilities")
    check("Faehigkeiten ohne Oeffnen", status == 200 and len(body["channels"]) == 2
          and body["trigger"]["modes"] == ["none", "auto", "single"], str(body)[:200])
    check("GET einzelnes Oszilloskop", call("GET", f"/api/v1/scopes/{sid}")[0] == 200)
    check("unbekanntes Oszilloskop -> 404", call("GET", "/api/v1/scopes/picoscope:X/capabilities")[0] == 404)
    check("psu ist kein Oszilloskop -> 404", call("GET", "/api/v1/scopes/psu:SIM")[0] == 404)
    check("ohne Dienst -> 501", call("GET", "/api/v1/scopes", scopes=None)[0] == 501)

    # -- Methoden / Pfade ------------------------------------------------------
    check("GET auf acquire -> 405", call("GET", acq)[0] == 405)
    check("POST auf /scopes -> 405", call("POST", "/api/v1/scopes", {})[0] == 405)
    check("unbekannter Unterpfad -> 404", call("GET", f"/api/v1/scopes/{sid}/foo")[0] == 404)
    check("zu tiefer Pfad -> 404", call("GET", f"/api/v1/scopes/{sid}/a/b")[0] == 404)

    # -- Erfassen: Abweisungen ------------------------------------------------
    check("ohne Token -> 401", call("POST", acq, good, hdr=no_header)[0] == 401)
    check("falscher Token -> 401",
          call("POST", acq, good, hdr=lambda n: "Bearer x" if n == "Authorization" else None)[0] == 401)
    check("ohne Messen -> 403", call("POST", acq, good, snap=_snap_scope(measure=False)) ==
          (403, {"v": 1, "error": "measure_not_permitted"}))
    check("ohne Lesen -> 404 (unsichtbar)", call("POST", acq, good, snap=_snap_scope(read=False))[0] == 404)
    check("kaputter Rumpf -> 400", call("POST", acq, raw=b"{kein json")[0] == 400)
    status, body = call("POST", acq, {**good, "timing": {}})
    check("ungueltige Anfrage -> 400 invalid_request", status == 400 and body["error"] == "invalid_request")
    status, body = call("POST", acq, {**good, "measurements": ["thd"]})
    check("unbekannter Kennwert -> 400", status == 400 and body["error"] == "unknown_measurement")
    status, body = call("POST", acq, {**good, "channels": [{"name": "A", "range_v": 50}]})
    check("Bereich zu gross -> 400 mit max_range_v",
          status == 400 and body["error"] == "setting_not_supported" and body["max_range_v"] == 20.0, str(body))

    # -- Erfassen: Erfolg ---------------------------------------------------------
    status, body = call("POST", acq, good)
    check("Erfassung ohne Hauptschalter und nicht lokal -> 200", status == 200 and body["ok"] is True,
          str(body)[:300])
    cid = body.get("capture_id", "")
    check("Bericht: 1 kHz, Tastgrad, triggered", body.get("triggered") is True
          and abs(body["channels"]["A"]["frequency"] - 1000) < 5 and abs(body["channels"]["A"]["duty"] - 50) < 2)
    check("Bericht: Huellkurve 200 Punkte, CSV vorhanden", body["envelope"]["points"] == 200
          and pathlib.Path(body["csv_path"]).is_file())
    check("Bericht klein (< 25 KB)", len(json.dumps(body)) < 25_000, str(len(json.dumps(body))))
    status, body = call("GET", "/api/v1/scopes")
    check("danach verbunden mit Restzeit", body["scopes"][0]["state"] == "connected"
          and 0 < body["scopes"][0]["disconnect_in_s"] <= scope_service.IDLE_CLOSE_S, str(body["scopes"][0]))
    status, body = call("POST", acq, {**good, "envelope_points": 0})
    check("envelope_points=0 ohne Huellkurve", status == 200 and "envelope" not in body)

    # -- Erfassungen lesen ------------------------------------------------------
    status, body = call("GET", f"/api/v1/captures/{cid}?channel=A&max_points=100")
    check("Ausschnitt min/max", status == 200 and body["channels"]["A"]["mode"] == "minmax"
          and len(body["channels"]["A"]["t"]) <= 100, str(body)[:200])
    status, body = call("GET", f"/api/v1/captures/{cid}?t_start_s=0&t_stop_s=0.00005")
    check("Ausschnitt 0..50 us roh, beide Kanaele", status == 200 and body["channels"]["A"]["mode"] == "raw"
          and set(body["channels"]) == {"A", "B"})
    check("Ausschnitt: kaputte Zahl -> 400", call("GET", f"/api/v1/captures/{cid}?t_start_s=abc")[0] == 400)
    status, body = call("GET", f"/api/v1/captures/{cid}?max_points=999999")
    check("max_points gedeckelt", status == 200 and len(body["channels"]["A"]["t"]) <= scope_service.MAX_EXCERPT_POINTS)
    status, body = call("POST", f"/api/v1/captures/{cid}/measure",
                        {"measurements": ["frequency"], "channel": "A", "t_start_s": 0})
    check("Neuauswertung im Fenster", status == 200 and abs(body["channels"]["A"]["frequency"] - 1000) < 5)
    check("Neuauswertung ohne Token -> 401",
          call("POST", f"/api/v1/captures/{cid}/measure", {}, hdr=no_header)[0] == 401)
    check("unbekannte Erfassung -> 404", call("GET", "/api/v1/captures/c-00000000-000000-00")[0] == 404)
    check("Erfassung eines nicht freigegebenen Scopes -> 404",
          call("GET", f"/api/v1/captures/{cid}", snap=_snap_scope(measure=False))[0] == 404)

    # -- Sperren ------------------------------------------------------------------
    service.begin_test(sid)
    status, body = call("POST", acq, good)
    check("Testablauf nutzt das Scope -> 409 scope_in_test_run",
          status == 409 and body["error"] == "scope_in_test_run", str(body))
    check("begin_test hat getrennt", call("GET", "/api/v1/scopes")[1]["scopes"][0]["state"] == "test")
    service.end_test()
    check("nach Testende wieder frei", call("POST", acq, good)[0] == 200)
    with service._lock:
        service._busy.add(sid)
    status, body = call("POST", acq, good)
    check("laufende Erfassung -> 429 scope_busy", status == 429 and body["error"] == "scope_busy")
    with service._lock:
        service._busy.discard(sid)
    pico_mock.MockPicoScope2000.signals = {"A": pico_mock.Constant(0.2), "B": pico_mock.Constant(0.0)}
    status, body = call("POST", acq, good)
    check("kein Trigger -> 504 trigger_timeout", status == 504 and body["error"] == "trigger_timeout")
    pico_mock.MockPicoScope2000.signals = pico_mock.default_signals()
    service.on_picoscope_connected(sid, False)
    status, body = call("POST", acq, good)
    check("Scope abgesteckt -> 409 device_offline", status == 409 and body["error"] == "device_offline")
    service.on_picoscope_connected(sid, True)

    # -- Trennen --------------------------------------------------------------------
    call("POST", acq, good)
    status, body = call("POST", f"/api/v1/scopes/{sid}/release", {})
    check("release trennt", status == 200 and body["released"] is True)
    status, body = call("POST", f"/api/v1/scopes/{sid}/release", {})
    check("zweites release: war nicht verbunden", status == 200 and body["released"] is False)
    check("release ohne Messen -> 403",
          call("POST", f"/api/v1/scopes/{sid}/release", {}, snap=_snap_scope(measure=False))[0] == 403)
    check("Erfassung bleibt nach release lesbar", call("GET", f"/api/v1/captures/{cid}")[0] == 200)

    # -- Bild (Phase 3) -------------------------------------------------------------------
    def raw_get(path, snap=None):
        return share_api.dispatch("GET", path, bearer, _Stub(snap or _snap_scope()), app_info,
                                  client="10.0.0.9", scopes=service)

    resp = raw_get(f"/api/v1/captures/{cid}/plot")
    check("GET plot -> PNG", resp.status == 200 and resp.content_type == "image/png"
          and resp.body[:8] == b"\x89PNG\r\n\x1a\n" and len(resp.body) > 5000, str(resp.status))
    from PySide6.QtGui import QImage
    img = QImage.fromData(resp.body, "PNG")
    check("Standardgroesse 1000 x 560", (img.width(), img.height()) == (1000, 560))
    resp = raw_get(f"/api/v1/captures/{cid}/plot?channels=B&t_start_s=0&t_stop_s=0.001&width=5000&height=10")
    img = QImage.fromData(resp.body, "PNG")
    check("Ausschnitt, ein Kanal, Groesse geklemmt", resp.status == 200 and (img.width(), img.height()) == (2000, 250))
    check("unbekannter Kanal -> 400", raw_get(f"/api/v1/captures/{cid}/plot?channels=C").status == 400)
    check("leeres Zeitfenster -> 400", raw_get(f"/api/v1/captures/{cid}/plot?t_start_s=5&t_stop_s=6").status == 400)
    check("plot unbekannte Erfassung -> 404", raw_get("/api/v1/captures/c-00000000-000000-00/plot").status == 404)
    check("plot ohne Messen-Freigabe -> 404",
          raw_get(f"/api/v1/captures/{cid}/plot", snap=_snap_scope(measure=False)).status == 404)
    check("POST auf plot -> 405", call("POST", f"/api/v1/captures/{cid}/plot", {})[0] == 405)
    seen = []
    service.capture_added.connect(lambda *a: seen.append(a))
    status, body = call("POST", acq, good)
    QApplication.processEvents()
    check("capture_added meldet ID und Kurztext fuer die Kachel",
          seen and seen[-1][0] == sid and seen[-1][1] == body["capture_id"] and "A " in seen[-1][2], str(seen))

    # -- Leerlauf-Trennung (E2), mit verkuerzter Frist ---------------------------------
    saved = scope_service.IDLE_CLOSE_S
    scope_service.IDLE_CLOSE_S = 0.2
    try:
        call("POST", acq, good)
        service._close_idle()
        check("vor Ablauf der Frist bleibt verbunden",
              call("GET", "/api/v1/scopes")[1]["scopes"][0]["state"] == "connected")
        time.sleep(0.3)
        service._close_idle()
        service._executor_for(sid).submit(lambda: None).result()   # Trennen im Scope-Thread abwarten
        check("nach Ablauf der Frist getrennt", call("GET", "/api/v1/scopes")[1]["scopes"][0]["state"] == "idle")
    finally:
        scope_service.IDLE_CLOSE_S = saved

    service.shutdown()
    tmp.cleanup()


# -------------------------------------------------------------- server ----

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def section_server() -> None:
    head("server -- ShareServer an einem echten Socket")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from live_state import LiveState
    from share_server import ShareServer, lan_address

    port = _free_port()
    state = LiveState()
    state.on_device_known("psu", "psu:SIM", "Netzteil 1")
    state.on_psu_measurement("psu:SIM", 12.003, 0.512, False)
    state.on_device_known("load", "load:SIM", "Last 1")
    state.on_load_measurement("load:SIM", 11.9, 1.25, 14.875)

    cfg = {"enabled": True, "bind": "127.0.0.1", "port": port, "token": "",
           "read_requires_token": False, "access_log": False,
           "devices": {"psu:SIM": {"read": True, "control": False}}}
    state.set_share_config(cfg)

    server = ShareServer(state)
    events: list[str] = []
    server.started.connect(lambda _u: events.append("started"))
    server.stopped.connect(lambda: events.append("stopped"))
    server.error.connect(lambda _m: events.append("error"))

    def fetch(path, at=None, token=None, timeout=5):
        req = urllib.request.Request(f"http://127.0.0.1:{at or port}{path}")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    print(f"  (LAN-Adresse dieses Rechners: {lan_address()}, Testport {port})")
    server.apply(cfg)
    check("Server gestartet", events == ["started"])

    status, _, headers = fetch("/api/v1/status")
    check("Statusabfrage beantwortet", status == 200)
    check("Sicherheits-Header gesetzt",
          headers.get("X-Content-Type-Options") == "nosniff"
          and headers.get("Cache-Control") == "no-store")
    check("kein CORS-Header", "Access-Control-Allow-Origin" not in headers)
    check("Content-Length immer gesetzt", "Content-Length" in headers)

    check("freigegebene Kachel liefert Werte", b"12.003" in fetch("/api/v1/tiles/psu:SIM")[1])
    check("nicht freigegebene Kachel -> 404", fetch("/api/v1/tiles/load:SIM")[0] == 404)

    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/status", method="HEAD")
    with urllib.request.urlopen(req, timeout=5) as r:
        check("HEAD ohne Rumpf, aber mit Laenge",
              r.read() == b"" and int(r.headers["Content-Length"]) > 0)

    # Freigabe und Token wirken ohne Neustart
    cfg2 = dict(cfg, devices=dict(cfg["devices"], **{"load:SIM": {"read": True, "control": False}}))
    state.set_share_config(cfg2)
    server.apply(cfg2)
    check("Freigabe live wirksam", fetch("/api/v1/tiles/load:SIM")[0] == 200)
    cfg3 = dict(cfg2, read_requires_token=True, token="geheim123")
    state.set_share_config(cfg3)
    server.apply(cfg3)
    check("Token live wirksam",
          fetch("/api/v1/tiles")[0] == 401 and fetch("/api/v1/tiles", token="geheim123")[0] == 200)
    check("kein unnoetiger Neustart", events.count("started") == 1)

    # Portwechsel
    port2 = _free_port()
    server.apply(dict(cfg3, port=port2))
    old_dead = False
    try:
        fetch("/api/v1/status", timeout=2)
    except Exception:
        old_dead = True
    check("alter Port nach Wechsel tot", old_dead)
    check("neuer Port bedient", fetch("/api/v1/status", at=port2, token="geheim123")[0] == 200)

    # Belegter Port
    blocker = socket.socket()
    if sys.platform != "win32":
        # Linux: der eben freigegebene Port steht in TIME_WAIT; ohne SO_REUSEADDR scheitert schon dieses bind
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    blocker.bind(("127.0.0.1", _free_port() if False else port))
    blocker.listen(1)
    events.clear()
    server.apply(dict(cfg3, port=port))
    check("belegter Port meldet Fehler statt zu stuerzen",
          "error" in events and not server.is_running())
    blocker.close()

    # Nebenlaeufigkeit
    server.apply(dict(cfg3, port=port2))
    codes: list = []
    threads = [threading.Thread(
        target=lambda: codes.append(fetch("/api/v1/status", at=port2, token="geheim123")[0]))
        for _ in range(30)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check("30 parallele Anfragen beantwortet", codes.count(200) == 30,
          str({c: codes.count(c) for c in set(codes)}))

    # Sauberes Beenden waehrend laufender Anfragen
    stop = threading.Event()

    def poll():
        while not stop.is_set():
            try:
                fetch("/api/v1/status", at=port2, token="geheim123", timeout=1)
            except Exception:
                pass

    poller = threading.Thread(target=poll, daemon=True)
    poller.start()
    time.sleep(0.3)
    began = time.monotonic()
    server.stop()
    stop.set()
    took = time.monotonic() - began
    check("stop() beendet zuegig", took < 3.0, f"{took:.2f} s")

    # -- "lokal" wird an der Verbindung erkannt --------------------------------------------------
    import share_api
    from share_server import _is_local
    check("_is_local: Loopback", _is_local("127.0.0.1", "10.0.0.5") and _is_local("::1", "10.0.0.5"))
    check("_is_local: eigene LAN-Adresse (Quelle == Ziel)", _is_local("192.168.1.5", "192.168.1.5"))
    check("_is_local: anderer Rechner im LAN ist nicht lokal", not _is_local("192.168.1.9", "192.168.1.5"))
    check("_is_local: fremde Adresse, die nur aehnlich beginnt", not _is_local("128.0.0.1", "10.0.0.5"))

    class _Capture:
        def __init__(self):
            self.calls = []

        def submit_action(self, *args, **_kwargs):
            self.calls.append(args)
            return share_api.RemoteResult("ok")

        def submit_all_off(self, client):
            return share_api.RemoteResult("ok")

    local_state = LiveState()
    local_state.on_device_known("psu", "psu:SIM", "Netzteil")
    local_state.on_psu_measurement("psu:SIM", 5.0, 0.5, False)
    local_cfg = {"enabled": True, "bind": "127.0.0.1", "port": _free_port(), "token": "tok",
                 "read_requires_token": False, "access_log": False, "local_bypass": True,
                 "devices": {"psu:SIM": {"read": True, "control": True}}}
    local_state.set_share_config(local_cfg)      # Hauptschalter bleibt AUS
    capture = _Capture()
    local_server = ShareServer(local_state, capture)
    local_server.apply(local_cfg)

    def post_local(cfg_port):
        req = urllib.request.Request(
            f"http://127.0.0.1:{cfg_port}/api/v1/tiles/psu:SIM/actions", method="POST",
            data=json.dumps({"action": "PSU_VOLT", "value": 5.0}).encode(),
            headers={"Authorization": "Bearer tok"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    check("Server: Anfrage von 127.0.0.1 gilt als lokal -> ohne Hauptschalter 200",
          post_local(local_cfg["port"]) == 200 and capture.calls and capture.calls[-1][-1] is True,
          str(capture.calls[-1:] if capture.calls else None))
    local_cfg2 = dict(local_cfg, local_bypass=False)
    local_state.set_share_config(local_cfg2)
    check("Server: Ausnahme live ausgeschaltet -> 403", post_local(local_cfg["port"]) == 403)
    local_server.stop()

    # Sofortiger Neustart muss gehen: Windows ohne SO_REUSEADDR, Linux mit (sonst TIME_WAIT,
    # siehe share_server.py Falle 2)
    time.sleep(0.2)
    again = ShareServer(state)
    again.apply(dict(cfg3, port=port2))
    check("Port sofort wieder bindbar", again.is_running())
    again.stop()

    server.apply(dict(cfg3, enabled=False))
    off = False
    try:
        fetch("/api/v1/status", at=port2, timeout=2)
    except Exception:
        off = True
    check("deaktiviert lauscht nichts", off)


# ------------------------------------------------------------ settings ----

def _temp_settings():
    """Lenkt settings.json in ein Temp-Verzeichnis um."""
    import settings as settings_mod
    tmp = pathlib.Path(tempfile.mkdtemp())
    settings_mod.SETTINGS_PATH = tmp / "settings.json"
    return settings_mod, tmp


def section_settings() -> None:
    head("settings -- Freigabe-Block in settings.py")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    settings_mod, tmp = _temp_settings()
    Settings = settings_mod.Settings

    s = Settings()
    seen: list = []
    s.share_config_changed.connect(seen.append)
    cfg = s.share_config
    check("Voreinstellung ist vollstaendig inert",
          cfg["enabled"] is False and cfg["bind"] == "127.0.0.1"
          and cfg["read_requires_token"] is True and cfg["devices"] == {})

    check("lokaler Zugriff ohne Hauptschalter ist vorbelegt", cfg["local_bypass"] is True)
    s.set_share_local_bypass(False)
    check("Ausnahme abschaltbar und persistiert",
          s.share_config["local_bypass"] is False and Settings().share_config["local_bypass"] is False)
    s.set_share_local_bypass(True)
    s.set_share_enabled(True)
    s.set_share_device("psu:SIM", True, False)
    before = len(seen)
    s.set_share_enabled(True)
    s.set_share_device("psu:SIM", True, False)
    check("kein Signal bei unveraendertem Wert", len(seen) == before)

    s.set_share_bind("8.8.8.8")
    check("fremde Bindeadresse abgelehnt", s.share_config["bind"] == "127.0.0.1")
    s.set_share_bind("0.0.0.0")
    check("LAN-Adresse akzeptiert", s.share_config["bind"] == "0.0.0.0")
    s.set_share_port(80)
    check("Port auf Minimum geklemmt", s.share_config["port"] == 1024)
    s.set_share_port(999999)
    check("Port auf Maximum geklemmt", s.share_config["port"] == 65535)

    s.set_share_device("psu:SIM", False, False)
    raw = json.loads(settings_mod.SETTINGS_PATH.read_text(encoding="utf-8"))
    check("Default-Eintrag wird nicht mitgeschleppt",
          "psu:SIM" not in raw.get("share_devices", {}))

    s.set_share_device("load:SIM", True, False)
    check("Persistenz ueber Neustart",
          Settings().share_config["devices"].get("load:SIM") == {"read": True, "control": False,
                                                                 "measure": False})

    # "Messen" (Oszilloskop-Erfassungen ueber Netzwerk/MCP, seit 0.16.0)
    s.set_share_device("picoscope:SIM", True, False, True)
    check("Messen fuer Oszilloskop gespeichert",
          Settings().share_config["devices"].get("picoscope:SIM", {}).get("measure") is True)
    s.set_share_device("picoscope:SIM", False, False, True)
    check("Messen ohne Lesen wird verworfen",
          s.share_config["devices"].get("picoscope:SIM", {}).get("measure", False) is False)
    s.set_share_device("psu:SIM", True, False, True)
    check("Messen nur fuer Oszilloskope", s.share_config["devices"]["psu:SIM"]["measure"] is False)
    s.set_share_device("picoscope:SIM", True, True, True)
    check("Steuern fuer Oszilloskop bleibt aus", s.share_config["devices"]["picoscope:SIM"]["control"] is False)
    raw = json.loads(settings_mod.SETTINGS_PATH.read_text(encoding="utf-8"))
    raw["share_devices"]["load:SIM"] = {"read": True, "control": False, "measure": True}
    settings_mod.SETTINGS_PATH.write_text(json.dumps(raw), encoding="utf-8")
    check("von Hand gesetztes Messen an einer Last wird beim Laden verworfen",
          Settings().share_config["devices"]["load:SIM"]["measure"] is False)
    s.set_share_device("psu:SIM", False, False)
    s.set_share_device("picoscope:SIM", False, False)

    # Kaputt editierte Datei darf im Server-Thread keinen KeyError ausloesen
    raw = json.loads(settings_mod.SETTINGS_PATH.read_text(encoding="utf-8"))
    raw.update({"share_port": "keine Zahl", "share_bind": None,
                "share_devices": {"psu:SIM": "kaputt"}})
    settings_mod.SETTINGS_PATH.write_text(json.dumps(raw), encoding="utf-8")
    broken = Settings().share_config
    check("kaputte settings.json faengt sich",
          broken["port"] == 8420 and broken["bind"] == "127.0.0.1" and broken["devices"] == {})

    fresh = Settings()
    fresh.set_share_device("psu:SIM", True, False)
    fresh.reset_device_settings()
    check("Geraetezuordnung loeschen raeumt die Freigabe mit ab",
          fresh.share_config["devices"] == {})
    check("Server-Einstellungen bleiben beim Zuruecksetzen erhalten",
          fresh.share_config["port"] == 8420)


# ---------------------------------------------------------------- i18n ----

def _tr_keys(path: pathlib.Path) -> set[str]:
    """Alle literalen tr("...")-Argumente -- per AST statt Regex, damit
    Umbrueche und Anfuehrungszeichen im Text nicht stoeren."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "tr" and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)):
            found.add(node.args[0].value)
    return found


# Strings der Netzwerk-Freigabe -- nur diese werden geprueft. Der Rest der
# App verlaesst sich teilweise bewusst auf den Deutsch-Fallback.
SHARE_KEYS = {
    "Netzwerk", "Freigabe im lokalen Netzwerk aktivieren", "Erreichbar für",
    "Nur diesen PC", "Alle Geräte im lokalen Netzwerk", "Port", "Adresse",
    "Diese Adresse im ESP32-Sketch oder Browser verwenden", "Token",
    "Neuen Token erzeugen (macht den alten ungültig)",
    "Token in die Zwischenablage kopieren", "Lesezugriff ohne Token erlauben",
    "Zugriffe protokollieren", "Geräte-ID",
    "Lesen", "Steuern",
    "Server läuft auf {url}", "Server gestoppt",
    "Fernsteuerung aktiv", "Schaltet sich ab nach", "Fernsteuerung aus",
    "Fernsteuerung abgelaufen", "Fernsteuerung aktiv – noch {time}",
    "Fernsteuerung dieses Geräts erlauben (wirkt nur bei aktivem Hauptschalter)",
    "Dieses Gerät lässt sich nicht fernsteuern",
    "Dieser Rechner ohne Hauptschalter",
    "Messen", "Erfassungen über Netzwerk/MCP erlauben (braucht den Hauptschalter nicht)",
    "Nur für Oszilloskope",
}


def section_i18n() -> None:
    head("i18n -- Sprachdateien und Live-Umschaltung")
    de = json.loads((ROOT / "lab_gui/translations/de.json").read_text(encoding="utf-8"))
    en = json.loads((ROOT / "lab_gui/translations/en.json").read_text(encoding="utf-8"))

    used = _tr_keys(ROOT / "lab_gui/settings_tab.py") | _tr_keys(ROOT / "lab_gui/main_window.py")
    # Die langen Hinweistexte stehen mehrzeilig im Quelltext -- ueber die
    # Schnittmenge mit den tatsaechlich verwendeten Strings mitpruefen.
    keys = (SHARE_KEYS | {k for k in used if "Netzwerk" in k or "Freigabe je Gerät" in k})

    missing_de = sorted(k for k in keys if k not in de)
    missing_en = sorted(k for k in keys if k not in en)
    check("alle Freigabe-Strings in de.json", not missing_de, str(missing_de))
    check("alle Freigabe-Strings in en.json", not missing_en, str(missing_en))
    check("de.json fuehrt sie als Identitaet",
          all(de[k] == k for k in keys if k in de))
    check("en.json uebersetzt sie tatsaechlich",
          all(en[k] != k for k in keys if k in en and k not in ("Port", "Token")))

    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from i18n import Translator
    from settings_tab import SettingsTab

    tab = SettingsTab()
    Translator.instance().set_language("de")
    german = tab._subtabs.tabText(4)
    columns_de = [tab._share_table.horizontalHeaderItem(c).text() for c in range(5)]
    Translator.instance().set_language("en")
    english = tab._subtabs.tabText(4)
    columns_en = [tab._share_table.horizontalHeaderItem(c).text() for c in range(5)]
    Translator.instance().set_language("de")
    check("Reitertitel uebersetzt", (german, english) == ("Netzwerk", "Network"))
    check("Tabellenspalten uebersetzt",
          columns_en == ["Device", "Device ID", "Read", "Control", "Measure"], str(columns_de))


# Client-Skript fuer die MCP-Stufe von section_app. Laeuft im Interpreter der
# labcontrol_mcp/.venv (nur dort ist das Paket "mcp" installiert) und sieht den
# Server so, wie es ein echter MCP-Client tut: als Kindprozess ueber stdin/stdout.
MCP_PROBE = r"""
import asyncio, json, os, sys
from mcp import Client
from mcp.client.stdio import StdioServerParameters

async def main():
    params = StdioServerParameters(command=sys.executable, args=[sys.argv[1]], env={**os.environ})
    out = {}
    async with Client(params) as c:
        def resolve(value):
            # "$schritt.feld" -> Wert aus einem frueheren Schritt (z.B. capture_id)
            if isinstance(value, str) and value.startswith("$"):
                step, _, key = value[1:].partition(".")
                return (out[step]["data"] or {}).get(key)
            return value

        async def call(name, args):
            r = await c.call_tool(name, {k: resolve(v) for k, v in args.items()})
            images = [b for b in r.content if getattr(b, "type", "") == "image"]
            texts = [b.text for b in r.content if getattr(b, "type", "") == "text"]
            text = texts[0] if texts else ""
            if images:
                import base64
                raw = base64.b64decode(images[0].data)
                return {"error": bool(r.is_error), "data": None, "text": text,
                        "image": {"mime": images[0].mime_type, "bytes": len(raw), "png": raw[:8] == b"\x89PNG\r\n\x1a\n"}}
            data = r.structured_content
            if data is None:
                # dict-Rueckgaben kommen als JSON-Text; Fehler sind Klartext
                try:
                    data = json.loads(text)
                except ValueError:
                    data = None
            return {"error": bool(r.is_error), "data": data, "text": text}
        out["tools"] = sorted(t.name for t in (await c.list_tools()).tools)
        out["instructions"] = c.instructions or ""
        for step in json.loads(sys.argv[2]):
            out[step["name"]] = await call(step["tool"], step.get("args", {}))
    print("RESULT " + json.dumps(out))

asyncio.run(main())
"""


def _run_mcp_probe(python: pathlib.Path, url: str, token: str, steps: list[dict]) -> dict:
    import subprocess
    env = {**os.environ, "LABCONTROL_URL": url, "LABCONTROL_TOKEN": token}
    done = subprocess.run(
        [str(python), "-c", MCP_PROBE, str(ROOT / "labcontrol_mcp" / "server.py"), json.dumps(steps)],
        capture_output=True, text=True, env=env, timeout=180)
    line = next((l for l in done.stdout.splitlines() if l.startswith("RESULT ")), None)
    if line is None:
        raise RuntimeError(f"MCP-Probe ohne Ergebnis:\n{done.stdout[-800:]}\n{done.stderr[-800:]}")
    return json.loads(line[len("RESULT "):])


# ----------------------------------------------------------------- app ----

def section_app() -> None:
    """Die komplette App im Simulationsmodus, gepruft ueber echte HTTP-Anfragen.

    Die Pruefungen laufen in einem ARBEITS-Thread, waehrend der GUI-Thread die
    Qt-Ereignisschleife bedient. Das ist noetig: ein schreibender Request geht
    Server-Thread -> GUI-Thread -> Worker-Thread und zurueck (siehe
    share_remote.py). Blockierte der Test den GUI-Thread mit einer Anfrage,
    kaeme die Antwort nie an. Zugriffe auf GUI-Objekte gehen ueber gui().
    """
    head("app -- gesamte App im Simulationsmodus gegen echte Anfragen")
    from PySide6.QtCore import QObject, QTimer, Signal, Slot
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    settings_mod, tmp = _temp_settings()
    import device_registry as registry_mod
    registry_mod.LABELS_PATH = tmp / "device_labels.json"

    port = _free_port()
    token = "pruef-token-123"
    settings_mod.SETTINGS_PATH.write_text(json.dumps({
        "simulation_mode": True, "share_enabled": True, "share_bind": "127.0.0.1",
        "share_port": port, "share_read_requires_token": False, "share_token": token,
        # Grundzustand der bisherigen Pruefungen: lokale Aufrufe brauchen den Hauptschalter.
        # Die Ausnahme selbst wird weiter unten eigens geprueft.
        "share_local_bypass": False,
        "share_devices": {
            "psu:SIM": {"read": True, "control": True},
            "load:SIM": {"read": True, "control": True},
            "hil:SIM": {"read": True, "control": True},
            # von Hand editiert: CAN darf nie steuerbar werden
            "can:mock:SIM": {"read": True, "control": True},
            # Erfassungen ueber Netzwerk/MCP (Haekchen "Messen")
            "picoscope:SIM": {"read": True, "control": False, "measure": True},
        },
    }), encoding="utf-8")

    # Der Simulationsmodus sucht trotzdem nach ECHTEN Geraeten an den COM-Ports. Ein
    # Test, der beim Schliessen ALLE AUS ausloest, darf die nie erreichen -- an ihnen
    # haengt womoeglich gerade ein Aufbau. Also ohne Erkennung.
    import device_worker as dw
    dw.KoradKEL102.discover_ports = staticmethod(lambda: [])
    dw.HCS34xx.discover_ports = staticmethod(lambda: [])
    dw.MicroHIL.discover = staticmethod(lambda: None)
    dw.JDS66xx.discover_ports = staticmethod(lambda: [])
    dw.picoscope_usb_present = lambda: False

    from main_window import MainWindow

    settings = settings_mod.Settings()
    window = MainWindow(settings)
    window.show()

    class _GuiRunner(QObject):
        request = Signal(object)

        @Slot(object)
        def run(self, fn):
            fn()

    runner = _GuiRunner()
    runner.request.connect(runner.run)   # Queued: Sender ist der Arbeits-Thread

    def gui(fn):
        """Fuehrt fn im GUI-Thread aus und gibt das Ergebnis zurueck."""
        done, box = threading.Event(), {}

        def wrapper():
            try:
                box["result"] = fn()
            except Exception as exc:  # noqa: BLE001
                box["error"] = exc
            done.set()

        runner.request.emit(wrapper)
        if not done.wait(15):
            raise TimeoutError("GUI-Thread antwortet nicht")
        if "error" in box:
            raise box["error"]
        return box.get("result")

    base = f"http://127.0.0.1:{port}"

    def call(method, path, payload=None, auth=True, timeout=20):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(base + path, data=data, method=method)
        if auth:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw[:1] == b"{" else raw)
        except urllib.error.HTTPError as e:
            raw = e.read()
            return e.code, (json.loads(raw) if raw[:1] == b"{" else raw)

    get = lambda path, **kw: call("GET", path, **kw)
    post = lambda path, payload=None, **kw: call("POST", path, payload, **kw)

    def wait_for(predicate, seconds=5.0):
        end_at = time.monotonic() + seconds
        while time.monotonic() < end_at:
            if predicate():
                return True
            time.sleep(0.1)
        return False

    def field(tile_id, key):
        _, tile = get(f"/api/v1/tiles/{tile_id}")
        return next((f.get("value", f.get("text")) for f in tile["fields"] if f["key"] == key), None)

    # Protokoll der Fernsteuerung mitschneiden
    import logging

    class _Capture(logging.Handler):
        def __init__(self):
            super().__init__(logging.INFO)
            self.lines: list[str] = []

        def emit(self, record):
            self.lines.append(record.getMessage())

    capture = _Capture()
    logging.getLogger().addHandler(capture)
    logging.getLogger().setLevel(logging.INFO)

    def checks():
        # ---------------- Lesen (unveraendert aus Phase 1) ----------------
        tiles = get("/api/v1/tiles", auth=False)[1]["tiles"]
        ids = sorted(t["id"] for t in tiles)
        check("Test beruehrt keine echte Hardware (nur Simulationsgeraete)",
              all(t["id"].endswith(":SIM") or ":mock:" in t["id"] or t["id"].startswith("picoscope:")
                  for t in tiles), str(ids))
        check("Simulationskacheln freigegeben (auch HIL)",
              {"psu:SIM", "load:SIM", "hil:SIM", "can:mock:SIM"} <= set(ids), str(ids))
        check("Messwerte kommen an", wait_for(lambda: field("psu:SIM", "voltage") is not None))
        status = get("/api/v1/status", auth=False)[1]
        check("Simulationsmodus und Version gemeldet",
              status["simulation"] is True and status["version"] != "")
        body = get("/display?tile=psu:SIM&refresh=2", auth=False)[1]
        check("Display-Seite ausgeliefert", b"refresh" in body, f"{len(body)} Byte")

        # ---------------- Sperrzustand (Lesen bleibt) -----------------------
        gui(lambda: window._safety._trip("psu:SIM", "Pruefausloesung"))
        check("Sicherheitsabschaltung sperrt",
              get("/api/v1/status", auth=False)[1]["lock"] == "safety_tripped")
        check("Lesen bleibt trotz Trip erlaubt", get("/api/v1/tiles/psu:SIM", auth=False)[0] == 200)
        gui(window._safety.acknowledge)
        check("Quittieren gibt frei", get("/api/v1/status", auth=False)[1]["lock"] == "free")
        gui(lambda: window._live_state.set_test_running(True))
        check("Testlauf sperrt", get("/api/v1/status", auth=False)[1]["lock"] == "test_running")
        gui(lambda: window._live_state.set_test_running(False))

        # ---------------- Freigabe/Token live (Lesen) ---------------------------
        gui(lambda: settings.set_share_device("psu:SIM", False, False))
        check("Freigabe live entziehbar", get("/api/v1/tiles/psu:SIM", auth=False)[0] == 404)
        gui(lambda: settings.set_share_device("psu:SIM", True, True))
        check("Freigabe live wieder erteilbar", get("/api/v1/tiles/psu:SIM", auth=False)[0] == 200)
        gui(lambda: settings.set_share_read_requires_token(True))
        check("Lese-Token live wirksam",
              get("/api/v1/tiles", auth=False)[0] == 401 and get("/api/v1/tiles")[0] == 200)
        gui(lambda: settings.set_share_read_requires_token(False))

        # ---------------- Netzwerk-Reiter -------------------------------------------
        tabs = window.settings_tab._subtabs
        check("Netzwerk-Reiter vorhanden", tabs.count() == 5 and tabs.tabText(4) == "Netzwerk")
        table = window.settings_tab._share_table
        check("Geraetetabelle gefuellt (inkl. HIL)",
              {"psu:SIM", "load:SIM", "hil:SIM", "can:mock:SIM"} <= set(table._rows), str(sorted(table._rows)))
        check("Steuern: bedienbar fuer Netzteil/HIL, gesperrt fuer CAN",
              table._box("psu:SIM", table.COL_CONTROL).isEnabled()
              and table._box("hil:SIM", table.COL_CONTROL).isEnabled()
              and not table._box("can:mock:SIM", table.COL_CONTROL).isEnabled())
        check("Adresse zum Abtippen angezeigt",
              "/display?tile=" in window.settings_tab._share_url_edit.text())

        # ==================== FERNSTEUERUNG =====================================
        _, tile = get("/api/v1/tiles/psu:SIM")
        check("Kachel: Aktionen gelistet, aber wegen Hauptschalter noch nicht verfuegbar",
              len(tile["actions"]) == 4 and tile["control"] is True
              and tile["control_available"] is False
              and tile["control_blocked"] == "remote_control_inactive")
        check("CAN-Kachel zeigt trotz Handeintrag keine Aktionen",
              get("/api/v1/tiles/can:mock:SIM")[1]["actions"] == [])
        check("Freigabe wurde beim Laden normalisiert (CAN control=False)",
              gui(lambda: settings.share_config["devices"]["can:mock:SIM"]["control"]) is False)

        act = "/api/v1/tiles/psu:SIM/actions"
        check("Hauptschalter aus -> 403",
              post(act, {"action": "PSU_VOLT", "value": 5.0})[0] == 403)
        check("ohne Token -> 401", post(act, {"action": "PSU_VOLT", "value": 5.0}, auth=False)[0] == 401)
        query_status, _ = call("POST", act + f"?token={token}", {"action": "PSU_VOLT", "value": 5.0}, auth=False)
        check("Token in der URL -> 401", query_status == 401)

        # Seit 0.57.0 kein Hauptschalter mehr in der GUI (PI-41 c); LiveState kann es intern noch -- als Ersatz
        gui(lambda: window._live_state.set_remote_control(True, 3600.0))
        st = get("/api/v1/status", auth=False)[1]["remote_control"]
        check("Hauptschalter an: Status meldet Restzeit",
              st["active"] is True and 3500 < st["remaining_s"] <= 3600, str(st))
        check("Kachel: jetzt verfuegbar",
              get("/api/v1/tiles/psu:SIM")[1]["control_available"] is True)

        # -- Nennwerte des Netzteils (GMAX) --------------------------------------------
        psu_group = lambda: window.control_tab._sections["psu:SIM"]
        _, tile = get("/api/v1/tiles/psu:SIM")
        check("Nennwerte kommen vom Geraet: Mock meldet 60 V / 10 A",
              tile.get("ratings") == {"max_voltage": 60.0, "max_current": 10.0}, str(tile.get("ratings")))
        check("Steuerfeld folgt dem Mock (Strom 0..10 A, OCP 0..10 A)",
              gui(lambda: (psu_group()._current_spin.maximum(), psu_group()._ocp_spin.maximum())) == (10.0, 10.0))

        # Ein anderes Netzteil melden: 16 V / 33 A (echte Werte des Geraets an COM6)
        gui(lambda: window._worker.psu_ratings.emit("psu:SIM", 16.2, 33.0))
        check("Steuerfeld: Spannung, OVP folgen 16,2 V",
              gui(lambda: (psu_group()._voltage_spin.maximum(), psu_group()._ovp_spin.maximum())) == (16.2, 16.2))
        check("Steuerfeld: Strom und OCP gehen bis 33 A (frueher bei 10/11 A gedeckelt)",
              gui(lambda: (psu_group()._current_spin.maximum(), psu_group()._ocp_spin.maximum())) == (33.0, 33.0))
        check("Steuerfeld: Mindestspannung 1 V bleibt",
              gui(lambda: psu_group()._voltage_spin.minimum()) == 1.0)
        safety_spins = gui(lambda: {f: w[1].maximum()
                                    for f, w in window.settings_tab._safety_sections["psu:SIM"]._widgets.items()})
        check("Sicherheits-Grenzwerte folgen den Nennwerten",
              safety_spins == {"max_voltage": 16.2, "max_current": 33.0}, str(safety_spins))
        check("Testeditor kennt die Nennwerte",
              gui(lambda: window.testcase_tab._psu_ratings["psu:SIM"]) == (16.2, 33.0))
        _, tile = get("/api/v1/tiles/psu:SIM")
        volt_max = next(a["value"]["max"] for a in tile["actions"] if a["action"] == "PSU_VOLT")
        curr_max = next(a["value"]["max"] for a in tile["actions"] if a["action"] == "PSU_CURR")
        check("Fernsteuerung listet 16,2 V / 33 A", (volt_max, curr_max) == (16.2, 33.0), f"{volt_max} {curr_max}")
        check("Fernsteuerung: 25 A werden angenommen", post("/api/v1/tiles/psu:SIM/actions",
              {"action": "PSU_CURR", "value": 25.0})[0] == 200)
        check("Fernsteuerung: 20 V werden abgewiesen (Geraet schafft 16,2 V)",
              post("/api/v1/tiles/psu:SIM/actions", {"action": "PSU_VOLT", "value": 20.0})[1]["error"]
              == "value_out_of_range")
        gui(lambda: window._worker.psu_ratings.emit("psu:SIM", 60.0, 10.0))   # zurueck auf den Mock
        time.sleep(1.2)   # Drosselung der Schreibrate abklingen lassen

        # -- Netzteil ------------------------------------------------------------
        code, resp = post(act, {"action": "PSU_VOLT", "value": 5.0})
        check("PSU_VOLT 5 V -> 200", code == 200 and resp["ok"] is True, f"{code} {resp}")
        check("Ausgang aus: Messwert 0 V trotz Sollwert (wie am Geraet)",
              wait_for(lambda: field("psu:SIM", "voltage") == 0.0))
        code, resp = post(act, {"action": "PSU_OUT_ON"})
        check("PSU_OUT_ON -> 200", code == 200, f"{code} {resp}")
        check("Messwert folgt dem Sollwert (Mock)", wait_for(lambda: field("psu:SIM", "voltage") == 5.0))
        check("Control-Tab zeigt das Netzteil als EIN",
              wait_for(lambda: gui(lambda: window.control_tab._sections["psu:SIM"]._output_on is True)))
        code, resp = post(act, {"action": "PSU_OUT_OFF"})
        check("PSU_OUT_OFF -> 200, Ausgang aus (Messwert 0 V)",
              code == 200 and wait_for(lambda: field("psu:SIM", "voltage") == 0.0))
        check("Control-Tab zeigt das Netzteil als AUS",
              wait_for(lambda: gui(lambda: window.control_tab._sections["psu:SIM"]._output_on is False)))
        code, resp = post(act, {"action": "PSU_CURR", "value": 0.5})
        check("PSU_CURR schaltet den Ausgang NICHT ein (Control-Tab bleibt AUS)",
              code == 200 and not wait_for(lambda: gui(lambda: window.control_tab._sections["psu:SIM"]._output_on is True), 1.0)
              and field("psu:SIM", "voltage") == 0.0)
        code, resp = post(act, {"action": "PSU_CURR", "value": 0.0})
        check("PSU_CURR 0 A wird angenommen (setzt nur die Strombegrenzung)", code == 200)
        post(act, {"action": "PSU_OUT_ON"})   # fuer die folgenden Abschnitte wieder ein (Messwert = Sollwert)
        check("Ausgang wieder EIN", wait_for(lambda: field("psu:SIM", "voltage") == 5.0))

        # -- Last --------------------------------------------------------------------
        load = "/api/v1/tiles/load:SIM/actions"
        code, _ = post(load, {"action": "CURR", "value": 2.5})
        check("Last CURR 2,5 A -> 200", code == 200)
        check("Last: Messwert und Modus CC",
              wait_for(lambda: field("load:SIM", "current") == 2.5 and field("load:SIM", "mode") == "CC"))
        code, _ = post(load, {"action": "OUT_ON"})
        check("Last OUT_ON -> 200", code == 200)
        check("Control-Tab folgt dem Lasteingang (Hardware-Rueckfrage)",
              wait_for(lambda: gui(lambda: window.control_tab._sections["load:SIM"]._input_on is True)))

        # -- microHIL -----------------------------------------------------------------
        hil = "/api/v1/tiles/hil:SIM/actions"
        code, resp = post(hil, {"action": "HIL_OUT_ON", "channel": 3})
        check("HIL_OUT_ON Kanal 3 -> 200", code == 200 and resp["channel"] == 3, f"{code} {resp}")
        check("HIL: Ausgang 3 im naechsten Poll gesetzt",
              wait_for(lambda: field("hil:SIM", "out3") == 1, 5.0))
        code, _ = post(hil, {"action": "HIL_OUT_OFF", "channel": 3})
        check("HIL_OUT_OFF -> Ausgang 3 wieder aus",
              code == 200 and wait_for(lambda: field("hil:SIM", "out3") == 0, 5.0))
        check("HIL_AOUT Kanal 2 -> 200", post(hil, {"action": "HIL_AOUT", "channel": 2, "value": 5000})[0] == 200)

        # -- Ablehnungen ueber die echte Kette ------------------------------------------
        cases = [
            ({"action": "GIBTESNICHT"}, 400, "unknown_action"),
            ({"action": "PSU_VOLT", "value": 999}, 400, "value_out_of_range"),
            ({"action": "PSU_VOLT", "value": 0.2}, 400, "value_out_of_range"),
            ({"action": "PSU_VOLT"}, 400, "value_required"),
        ]
        for payload, want_status, want_error in cases:
            code, resp = post(act, payload)
            check(f"{payload} -> {want_error}", code == want_status and resp["error"] == want_error,
                  f"{code} {resp}")
        check("HIL ohne Kanal -> 400",
              post(hil, {"action": "HIL_OUT_ON"})[1]["error"] == "channel_required")
        check("CAN nie steuerbar -> 403",
              post("/api/v1/tiles/can:mock:SIM/actions", {"action": "CAN_SEND"})[0] == 403)

        # -- Sicherheits-Grenzwert -------------------------------------------------------------
        gui(lambda: settings.set_safety_limit("psu:SIM", "max_voltage", True, 12.0))
        code, resp = post(act, {"action": "PSU_VOLT", "value": 20.0})
        check("Sollwert ueber aktivem Sicherheits-Grenzwert -> 400",
              code == 400 and resp["error"] == "exceeds_safety_limit" and resp["limit"] == 12.0, f"{code} {resp}")
        check("Sollwert unter dem Grenzwert erlaubt", post(act, {"action": "PSU_VOLT", "value": 11.0})[0] == 200)
        gui(lambda: settings.set_safety_limit("psu:SIM", "max_voltage", False, 12.0))

        # -- Geraet nicht im Worker ---------------------------------------------------------------
        def add_ghost():
            window._live_state.on_device_known("psu", "psu:GHOST", "Geist")
            window._live_state.on_psu_measurement("psu:GHOST", 1.0, 1.0, False)
            settings.set_share_device("psu:GHOST", True, True)
        gui(add_ghost)
        code, resp = post("/api/v1/tiles/psu:GHOST/actions", {"action": "PSU_VOLT", "value": 5.0})
        check("Geraet dem Worker unbekannt -> 502 mit Meldung des Geraets",
              code == 502 and resp["error"] == "device_error" and "nicht verbunden" in resp.get("message", ""),
              f"{code} {resp}")

        # -- Sperre in der Luecke zwischen Server-Thread und GUI-Thread ------------------------------
        # Der Schnappschuss soll "frei" melden, obwohl der Watchdog ausgeloest hat: dann
        # muss die zweite Pruefung im GUI-Thread (main_window._on_share_action) greifen.
        gui(lambda: window._safety._trip("psu:SIM", "Luecken-Test"))
        gui(lambda: window._live_state.on_safety_state_changed("armed"))
        code, resp = post(act, {"action": "PSU_VOLT", "value": 6.0})
        check("Zweite Pruefung im GUI-Thread faengt einen veralteten Schnappschuss ab",
              code == 409 and resp["error"] == "locked", f"{code} {resp}")
        check("... und das Kommando hat das Geraet nicht erreicht", field("psu:SIM", "voltage") != 6.0)

        # -- ALLE AUS geht immer ------------------------------------------------------------------------
        gui(lambda: window._live_state.on_safety_state_changed("tripped"))
        check("waehrend Trip: normale Aktion -> 409", post(act, {"action": "PSU_VOLT", "value": 6.0})[0] == 409)
        code, resp = post("/api/v1/all-off")
        check("ALLE AUS trotz Trip -> 200", code == 200 and resp["ok"] is True, f"{code} {resp}")
        check("ALLE AUS: Netzteil aus (Ausgang, Messwert 0 V)", wait_for(lambda: field("psu:SIM", "voltage") == 0.0))
        check("ALLE AUS: Lasteingang aus (Control-Tab)",
              wait_for(lambda: gui(lambda: window.control_tab._sections["load:SIM"]._input_on is False), 5.0))
        check("ALLE AUS braucht den Token", post("/api/v1/all-off", auth=False)[0] == 401)
        gui(window._safety.acknowledge)

        # -- Rate-Begrenzung; ALLE AUS bleibt erreichbar ---------------------------------------------------
        codes = [post(act, {"action": "PSU_VOLT", "value": 5.0})[0] for _ in range(60)]
        check("schnelle Schreibserie wird gedrosselt (429)", 429 in codes,
              str({c: codes.count(c) for c in set(codes)}))
        check("... ALLE AUS bleibt trotzdem frei", post("/api/v1/all-off")[0] == 200)

        # -- Protokoll -------------------------------------------------------------------------------------------
        joined = "\n".join(capture.lines)
        check("Aktionen stehen im Protokoll (mit Aufrufer)",
              "Fernsteuerung von 127.0.0.1 (lokal): psu:SIM PSU_VOLT" in joined)
        check("Abweisungen stehen im Protokoll", "Fernsteuerung abgewiesen von 127.0.0.1" in joined)
        check("ALLE AUS steht im Protokoll", "ALLE AUS" in joined)

        # -- MCP-Server (echter stdio-Kindprozess) ----------------------------------------------------------
        mcp_venv = ROOT / "labcontrol_mcp" / ".venv"
        mcp_python = mcp_venv / "Scripts" / "python.exe" if sys.platform == "win32" else mcp_venv / "bin" / "python"
        if not mcp_python.exists():
            print("  ...  MCP-Stufe uebersprungen: labcontrol_mcp/.venv fehlt "
                  "(python -m venv labcontrol_mcp/.venv && pip install -r labcontrol_mcp/requirements.txt)")
        else:
            time.sleep(3.0)   # Token-Eimer der Drosselung wieder fuellen
            code_on, resp_on = post(act, {"action": "PSU_OUT_ON"})   # ALLE AUS hat den Ausgang abgeschaltet
            check("Ausgang vor der MCP-Stufe wieder EIN (Messwert soll dem Sollwert folgen)", code_on == 200, f"{code_on} {resp_on}")
            steps = [
                {"name": "status", "tool": "get_status"},
                {"name": "devices", "tool": "list_devices"},
                {"name": "read", "tool": "read_device", "args": {"device_id": "psu:SIM"}},
                {"name": "set", "tool": "control_device",
                 "args": {"device_id": "psu:SIM", "action": "PSU_VOLT", "value": 7.0}},
                {"name": "bad_value", "tool": "control_device",
                 "args": {"device_id": "psu:SIM", "action": "PSU_VOLT", "value": 500}},
                {"name": "can", "tool": "control_device",
                 "args": {"device_id": "can:mock:SIM", "action": "CAN_SEND"}},
                {"name": "relay", "tool": "control_device",
                 "args": {"device_id": "hil:SIM", "action": "HIL_RELAY_ON", "channel": 2}},
                {"name": "unknown", "tool": "read_device", "args": {"device_id": "psu:NICHTDA"}},
                {"name": "alloff", "tool": "all_off"},
                # Oszilloskop (simuliert: A = 1-kHz-Rechteck 0..3,3 V)
                {"name": "scopes", "tool": "list_scopes"},
                {"name": "caps", "tool": "get_scope_capabilities", "args": {"scope_id": "picoscope:SIM"}},
                {"name": "acquire", "tool": "acquire", "args": {
                    "scope_id": "picoscope:SIM", "channels": [{"name": "A", "range_v": 5}],
                    "duration_s": 0.005, "pre_trigger_pct": 20, "trigger_mode": "single",
                    "trigger_level_v": 1.65, "measurements": ["frequency", "duty", "vtop"],
                    "envelope_points": 50}},
                {"name": "scopes_open", "tool": "list_scopes"},
                {"name": "acquire_bad", "tool": "acquire", "args": {
                    "scope_id": "picoscope:SIM", "channels": [{"name": "A", "range_v": 50}],
                    "duration_s": 0.005}},
                {"name": "acquire_ghost", "tool": "acquire", "args": {
                    "scope_id": "picoscope:NICHTDA", "channels": [{"name": "A", "range_v": 5}],
                    "duration_s": 0.005}},
                {"name": "plot", "tool": "plot_capture", "args": {"capture_id": "$acquire.capture_id"}},
                {"name": "plot_zoom", "tool": "plot_capture", "args": {
                    "capture_id": "$acquire.capture_id", "channels": ["A"], "t_start_s": -5e-6,
                    "t_stop_s": 5e-6, "width": 600, "height": 320}},
                {"name": "plot_bad", "tool": "plot_capture", "args": {"capture_id": "c-00000000-000000-00"}},
                {"name": "release", "tool": "release_scope", "args": {"scope_id": "picoscope:SIM"}},
            ]
            out = _run_mcp_probe(mcp_python, base, token, steps)
            check("MCP: 21 Werkzeuge angeboten (5 Steuerung + 9 Oszilloskop + 5 Testlauf + 2 Flashen)",
                  out["tools"] == ["acquire", "all_off", "arm", "continue_run", "control_device", "flash_device",
                                   "get_capture", "get_flash", "get_run",
                                   "get_scope_capabilities", "get_status", "list_devices", "list_scopes",
                                   "list_testcases", "measure", "plot_capture", "read_device", "release_scope",
                                   "run_testcase", "stop_run", "wait_capture"],
                  str(out["tools"]))
            check("MCP: Sicherheitshinweise fuer den Assistenten mitgeliefert",
                  "Hardware" in out["instructions"] and "all_off" in out["instructions"])
            check("MCP get_status: Fernsteuerung aktiv",
                  not out["status"]["error"] and out["status"]["data"]["remote_control"]["active"] is True)
            devices = {t["id"]: t for t in out["devices"]["data"]["tiles"]}
            check("MCP list_devices: Netzteil mit Aktionen und Verfuegbarkeit",
                  devices["psu:SIM"]["control_available"] is True and len(devices["psu:SIM"]["actions"]) == 4)
            check("MCP read_device liefert Messwerte", not out["read"]["error"]
                  and any("value" in f for f in out["read"]["data"]["fields"]))
            check("MCP control_device: ok vom Geraet bestaetigt",
                  not out["set"]["error"] and out["set"]["data"]["ok"] is True and out["set"]["data"]["value"] == 7.0,
                  str(out["set"]))
            # Die Schritte enden mit all_off: der Ausgang ist danach aus (Messwert 0 V). Dass ein Sollwert am
            # Messwert ankommt, prueft die Netzteil-Stufe weiter oben.
            check("MCP: all_off schaltet das Netzteil aus (Messwert 0 V)",
                  wait_for(lambda: field("psu:SIM", "voltage") == 0.0))
            check("MCP: Wert ausser Bereich -> Werkzeugfehler mit Hinweis",
                  out["bad_value"]["error"] and "value_out_of_range" in out["bad_value"]["text"]
                  and "Hinweis" in out["bad_value"]["text"], out["bad_value"]["text"][:120])
            check("MCP: CAN nie steuerbar -> Werkzeugfehler",
                  out["can"]["error"] and "control_not_permitted" in out["can"]["text"])
            check("MCP: HIL-Relais mit Kanal", not out["relay"]["error"] and out["relay"]["data"]["channel"] == 2)
            check("MCP: unbekanntes Geraet -> Werkzeugfehler",
                  out["unknown"]["error"] and "unknown_tile" in out["unknown"]["text"])
            check("MCP all_off ok", not out["alloff"]["error"] and out["alloff"]["data"]["ok"] is True)
            scopes = out["scopes"]["data"]["scopes"] if not out["scopes"]["error"] else []
            check("MCP list_scopes: simuliertes Scope messbar",
                  [x["id"] for x in scopes] == ["picoscope:SIM"] and scopes[0]["measure_available"] is True,
                  str(out["scopes"])[:200])
            check("MCP get_scope_capabilities", not out["caps"]["error"]
                  and out["caps"]["data"]["channels"][0]["name"] == "A")
            acq = out["acquire"]["data"] or {}
            check("MCP acquire: 1 kHz, Tastgrad 50 %, getriggert, 50 Huellkurvenpunkte",
                  not out["acquire"]["error"] and acq["triggered"] is True
                  and abs(acq["channels"]["A"]["frequency"] - 1000) < 5
                  and abs(acq["channels"]["A"]["duty"] - 50) < 2 and acq["envelope"]["points"] == 50,
                  out["acquire"]["text"][:200])
            check("MCP: danach verbunden", out["scopes_open"]["data"]["scopes"][0]["state"] == "connected")
            check("MCP acquire: Bereich zu gross -> Werkzeugfehler mit Hinweis",
                  out["acquire_bad"]["error"] and "setting_not_supported" in out["acquire_bad"]["text"]
                  and "Hinweis" in out["acquire_bad"]["text"], out["acquire_bad"]["text"][:160])
            check("MCP acquire: unbekanntes Scope -> unknown_scope",
                  out["acquire_ghost"]["error"] and "unknown_scope" in out["acquire_ghost"]["text"])
            check("MCP plot_capture liefert ein PNG-Bild mit Text",
                  not out["plot"]["error"] and out["plot"].get("image", {}).get("png") is True
                  and out["plot"]["image"]["mime"] == "image/png" and out["plot"]["image"]["bytes"] > 5000
                  and "Erfassung c-" in out["plot"]["text"], str(out["plot"])[:200])
            check("MCP plot_capture gezoomt (ein Kanal, 10 us)",
                  not out["plot_zoom"]["error"] and out["plot_zoom"].get("image", {}).get("png") is True
                  and "Ausschnitt" in out["plot_zoom"]["text"])
            check("MCP plot_capture: unbekannte Erfassung -> Werkzeugfehler",
                  out["plot_bad"]["error"] and "unknown_capture" in out["plot_bad"]["text"])
            panel = window.dashboard._panels.get("picoscope:SIM")
            check("Kachel: Knopf Kurve da, letzte Erfassung im Tooltip, keine Zusatzzeile (Hoehe gleich)",
                  gui(lambda: panel._plot_button.isVisibleTo(panel)
                      and "Letzte Erfassung" in panel._plot_button.toolTip()
                      and panel._plot_button.parent() is panel._action_row),
                  gui(lambda: panel._plot_button.toolTip()))
            check("Knopf Kurve oeffnet ein Fenster mit Bild",
                  gui(lambda: (window._show_scope_plot("picoscope:SIM"),
                               any(w.windowTitle().startswith("Letzte Erfassung c-")
                                   for w in QApplication.topLevelWidgets() if w.isVisible()))[1]))
            check("MCP release_scope trennt", not out["release"]["error"]
                  and out["release"]["data"]["released"] is True)
            check("MCP-Anweisungen erklaeren Oszilloskope",
                  "release_scope" in out["instructions"] and "Tastkopf" in out["instructions"])
            check("Erfassung steht im Protokoll",
                  "Oszilloskop-Erfassung von 127.0.0.1: picoscope:SIM -> c-" in "\n".join(capture.lines))
            check("Kachel zeigt nach dem Trennen wieder frei",
                  wait_for(lambda: field("picoscope:SIM", "status") == "free"))
            check("MCP-Aufrufer steht im Protokoll",
                  "Fernsteuerung von 127.0.0.1 (lokal): psu:SIM PSU_VOLT wert=7" in "\n".join(capture.lines))

            wrong = _run_mcp_probe(mcp_python, base, "falscher-token", [
                {"name": "set", "tool": "control_device",
                 "args": {"device_id": "psu:SIM", "action": "PSU_VOLT", "value": 8.0}}])
            check("MCP: falscher Token -> Werkzeugfehler mit Hinweis",
                  wrong["set"]["error"] and "unauthorized" in wrong["set"]["text"]
                  and "Token" in wrong["set"]["text"])
            gone = _run_mcp_probe(mcp_python, f"http://127.0.0.1:{_free_port()}", token,
                                  [{"name": "status", "tool": "get_status"}])
            check("MCP: LabControl nicht erreichbar -> verstaendlicher Werkzeugfehler",
                  gone["status"]["error"] and "nicht erreichbar" in gone["status"]["text"])

        # -- Ablauf des Zeitfensters ---------------------------------------------------------------------------------
        gui(lambda: window._live_state.set_remote_control(True, 1.5))
        check("kurzes Zeitfenster: Aktion zunaechst erlaubt", post(act, {"action": "PSU_VOLT", "value": 5.0})[0] in (200, 429))
        time.sleep(2.2)
        check("nach Ablauf -> 403 (ohne dass die GUI etwas tun musste)",
              post(act, {"action": "PSU_VOLT", "value": 5.0})[0] == 403)

        # -- Von Hand ausschalten -----------------------------------------------------------------------------------------
        gui(lambda: window._live_state.set_remote_control(True, 3600.0))
        time.sleep(1.2)   # Drosselung abklingen lassen
        check("wieder an: Aktion geht", post(act, {"action": "PSU_VOLT", "value": 5.0})[0] == 200)
        gui(lambda: window._live_state.set_remote_control(False))
        check("von Hand aus: Aktion -> 403", post(act, {"action": "PSU_VOLT", "value": 5.0})[0] == 403)

        # -- Steuern-Haken entziehen -----------------------------------------------------------------------------------------------
        gui(lambda: window._live_state.set_remote_control(True, 3600.0))
        gui(lambda: table._box("psu:SIM", table.COL_CONTROL).setChecked(False))
        time.sleep(1.0)
        check("Steuern in der Tabelle abgewaehlt: Aktion -> 403, Lesen bleibt",
              post(act, {"action": "PSU_VOLT", "value": 5.0})[0] == 403
              and get("/api/v1/tiles/psu:SIM", auth=False)[0] == 200)
        gui(lambda: window._live_state.set_remote_control(False))

        # -- Lokaler Zugriff ohne Hauptschalter --------------------------------------------------------
        gui(lambda: table._box("psu:SIM", table.COL_CONTROL).setChecked(True))   # oben abgewaehlt
        gui(lambda: window._live_state.set_remote_control(False))
        time.sleep(1.2)
        check("Ausnahme aus, Hauptschalter aus: lokaler Zugriff -> 403",
              post(act, {"action": "PSU_VOLT", "value": 5.0})[0] == 403)
        gui(lambda: window.settings_tab._share_local_bypass_checkbox.setChecked(True))
        rc = get("/api/v1/status", auth=False)[1]["remote_control"]
        check("Status: Hauptschalter aus, aber fuer diesen lokalen Aufrufer wirksam",
              rc["active"] is False and rc["effective"] is True and rc["local"] is True
              and rc["local_bypass"] is True, str(rc))
        check("Kachel: steuerbar ohne Hauptschalter", get("/api/v1/tiles/psu:SIM")[1]["control_available"] is True)
        code, resp = post(act, {"action": "PSU_VOLT", "value": 5.0})
        check("Ausnahme an: PSU_VOLT ohne Hauptschalter -> 200 (ueber die ganze Kette)",
              code == 200 and resp["ok"] is True, f"{code} {resp}")
        post(act, {"action": "PSU_OUT_ON"})   # Ausgang war aus (ALLE AUS weiter oben): Messwert soll dem Sollwert folgen
        check("... und der Wert kommt am Geraet an", wait_for(lambda: field("psu:SIM", "voltage") == 5.0))
        check("... Token bleibt Pflicht", post(act, {"action": "PSU_VOLT", "value": 5.0}, auth=False)[0] == 401)
        gui(lambda: window._live_state.set_test_running(True))
        check("... ein Testlauf sperrt trotzdem", post(act, {"action": "PSU_VOLT", "value": 5.0})[0] == 409)
        gui(lambda: window._live_state.set_test_running(False))
        # Zweite Pruefung im GUI-Thread: Schnappschuss meldet frei, Watchdog hat ausgeloest
        gui(lambda: window._safety._trip("psu:SIM", "Ausnahme-Test"))
        gui(lambda: window._live_state.on_safety_state_changed("armed"))
        check("... auch bei veraltetem Schnappschuss sperrt der Watchdog (GUI-Thread-Pruefung)",
              post(act, {"action": "PSU_VOLT", "value": 6.0})[0] == 409)
        gui(window._safety.acknowledge)
        gui(lambda: table._box("psu:SIM", table.COL_CONTROL).setChecked(False))
        time.sleep(1.0)
        check("... ohne 'Steuern' -> 403", post(act, {"action": "PSU_VOLT", "value": 5.0})[0] == 403)
        gui(lambda: table._box("psu:SIM", table.COL_CONTROL).setChecked(True))
        time.sleep(1.0)
        check("... ALLE AUS geht wie immer", post("/api/v1/all-off")[0] == 200)
        check("Aktion aus lokalem Zugriff steht mit '(lokal)' im Protokoll",
              "Fernsteuerung von 127.0.0.1 (lokal): psu:SIM PSU_VOLT wert=5" in "\n".join(capture.lines))
        gui(lambda: window.settings_tab._share_local_bypass_checkbox.setChecked(False))
        time.sleep(1.0)
        check("Ausnahme wieder aus -> 403", post(act, {"action": "PSU_VOLT", "value": 5.0})[0] == 403)
        check("Einstellung ist gespeichert",
              gui(lambda: settings_mod.Settings().share_config["local_bypass"]) is False)

        # -- Token: wird bei aktivierter Freigabe automatisch erzeugt ---------------------------------
        gui(lambda: settings.set_share_token(""))
        fresh = gui(lambda: settings.share_config["token"])
        check("leerer Token wird bei aktivierter Freigabe sofort neu erzeugt",
              bool(fresh) and fresh != token and len(fresh) >= 30, fresh[:6] + "..." if fresh else "")

    result = {"error": None}

    def worker_thread():
        try:
            checks()
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            result["error"] = exc
            check("Pruefungen laufen ohne Ausnahme durch", False, repr(exc))

    def finish():
        try:
            window.close()
            gone = False
            try:
                urllib.request.urlopen(f"{base}/api/v1/status", timeout=2)
            except Exception:
                gone = True
            check("Server stoppt beim Schliessen", gone)
        finally:
            logging.getLogger().removeHandler(capture)
            app.exit(0)

    def start():
        thread = threading.Thread(target=worker_thread, daemon=True)
        thread.start()

        def poll():
            if thread.is_alive():
                QTimer.singleShot(200, poll)
            else:
                finish()
        poll()

    # Zeit lassen, damit der DeviceWorker mindestens einen Poll-Zyklus
    # abgeschlossen hat -- bei angeschlossener echter Hardware dauert ein
    # Zyklus deutlich laenger als im reinen Simulationsbetrieb.
    QTimer.singleShot(4000, start)
    app.exec()


# ------------------------------------------------------------ windowed ----

def section_windowed() -> None:
    """Ahmt die --windowed-Bedingung nach: in der gebauten .exe ist
    sys.stderr None, und BaseHTTPRequestHandler.log_message()/log_error()
    schreiben dorthin bedingungslos. Ohne die Overrides in share_server.py
    wuerfe JEDE Anfrage in der .exe einen AttributeError -- im Dev-Betrieb
    voellig unauffaellig. Das ist der teuerste Fehler, den dieses Skript
    verhindern kann."""
    head("windowed -- Anfragen ohne sys.stderr (wie in der gebauten .exe)")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from live_state import LiveState
    from share_server import ShareServer

    port = _free_port()
    state = LiveState()
    state.on_device_known("psu", "psu:SIM", "Netzteil 1")
    state.on_psu_measurement("psu:SIM", 12.0, 0.5, False)
    cfg = {"enabled": True, "bind": "127.0.0.1", "port": port, "token": "",
           "read_requires_token": False, "access_log": False,
           "devices": {"psu:SIM": {"read": True, "control": False}}}
    state.set_share_config(cfg)
    server = ShareServer(state)
    server.apply(cfg)

    real_stderr, sys.stderr = sys.stderr, None
    ok, detail = True, ""
    try:
        for path in ("/api/v1/status", "/api/v1/tiles", "/api/v1/tiles/psu:SIM",
                     "/display?tile=psu:SIM", "/display?tile=psu:SIM&fmt=text",
                     "/", "/gibtesnicht", "/api/v1/tiles/nicht:da"):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
                    code, payload = r.status, r.read()
            except urllib.error.HTTPError as e:
                code, payload = e.code, e.read()
            if not payload or code not in (200, 404):
                ok, detail = False, f"{path} -> HTTP {code}"
                break
        # Kaputte Anfragezeile laeuft durch log_error() statt log_message()
        raw = socket.create_connection(("127.0.0.1", port), timeout=5)
        raw.sendall(b"NICHTEINEMETHODE / HTTP/1.0\r\n\r\n")
        raw.recv(64)
        raw.close()
    except Exception as exc:
        ok, detail = False, f"{type(exc).__name__}: {exc}"
    finally:
        sys.stderr = real_stderr
    server.stop()
    check("Anfragen ohne sys.stderr beantwortet", ok, detail)


SECTIONS = {
    "pure": section_pure,
    "remote": section_remote,
    "scopes": section_scopes,
    "server": section_server,
    "settings": section_settings,
    "i18n": section_i18n,
    "windowed": section_windowed,
    "app": section_app,
}


def main(argv: list[str]) -> int:
    wanted = argv or list(SECTIONS)
    unknown = [name for name in wanted if name not in SECTIONS]
    if unknown:
        print(f"Unbekannter Abschnitt: {', '.join(unknown)}")
        print(f"Verfuegbar: {', '.join(SECTIONS)}")
        return 2
    # Feste Reihenfolge wie in SECTIONS: "pure" muss vor allem laufen, was Qt
    # laedt, und "app" zuletzt, da es die komplette App startet.
    order = list(SECTIONS)
    for name in sorted(wanted, key=order.index):
        SECTIONS[name]()
    head("ERGEBNIS")
    if FAILURES:
        print(f"{len(FAILURES)} FEHLGESCHLAGEN:")
        for name in FAILURES:
            print("  -", name)
        return 1
    print("Alle Pruefungen bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
