"""Local web interface for constpreskit.

    constpreskit gui            # opens http://localhost:8765 in the browser

Standard library only: an HTTP server on the local machine serves one page
(static/index.html) and a small JSON API. Nothing leaves the computer.

API
---
GET  /                          the page
GET  /api/examples              {module: [example names]}
GET  /api/example/<module>/<n>  the example's configuration as JSON
POST /api/<module>              configuration JSON → {summary, warnings, report}
                                or 400 {error}
"""

from __future__ import annotations

import json
import re
import threading
import tomllib
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path

from constpreskit import __version__, project

EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "examples"
EXAMPLE_FOLDERS = {"building": "."}


# ---- calculations: configuration dict → result dict ------------------------------


def _card(label: str, value: str, status: str = "") -> dict:
    return {"label": label, "value": value, "status": status}


def calc_building(cfg: dict) -> dict:
    res = project.from_dict(cfg).solve()
    net = res.project.net
    b = res.booster
    c = res.critical
    cards = [
        _card("Peak flow", f"{net.peak_lpm:.0f} L/min ({net.total.wsfu:.0f} wsfu)"),
        _card("Set point", f"{res.set_point_bar:.2f} bar ({res.set_point_bar * 14.5038:.0f} psi)"),
        _card("Critical fixtures", f"{c.segment.name}, {c.elevation_m:.1f} m up"),
        _card("Pump", (f"{b.duty_pumps} × " if b.duty_pumps > 1 else "") + f"{b.chosen.name}"
              + (f", {b.chosen.hp:g} HP" if b.chosen.hp else "")
              + f" — {b.chosen.speed_at_peak:.0%} speed at peak", "ok") if b.chosen
        else _card("Pump", "none fits", "bad"),
        _card("Drive", (b.chosen.drive.code + (f" × {b.duty_pumps + (1 if res.project.booster_input.standby else 0)}"
                                               if b.duty_pumps > 1 or res.project.booster_input.standby else ""))
              if b.chosen and b.chosen.drive else "–"),
        _card("Pressure tank", (f"{b.tank.count} × {b.tank.tank.code}, precharge {b.tank.precharge_bar:.1f} bar"
                                if b.tank and b.tank.tank else "–")),
        _card("Cistern", f"≥ {res.cistern_l:,.0f} L"),
    ]
    p = res.protection
    if p is not None:
        lsi = p.lsi_hot_treated if p.lsi_hot_treated is not None else p.lsi_hot
        cards.append(_card("Treatment", " → ".join(st.name for st in p.steps)))
        cards.append(_card(f"LSI at {p.settings.heater_temp_c:g} °C", f"{p.lsi_hot:+.2f} → {lsi:+.2f}",
                           "ok" if lsi <= 0.5 else "warn"))
    return {"summary": cards, "warnings": res.warnings, "report": project.render(res)}


CALCULATORS = {"building": calc_building}


def calculate(module: str, cfg: dict) -> tuple[int, dict]:
    """(HTTP status, body). Input mistakes come back as 400 with a readable message."""
    if module not in CALCULATORS:
        return HTTPStatus.NOT_FOUND, {"error": f"Unknown module {module!r}"}
    try:
        return HTTPStatus.OK, CALCULATORS[module](cfg)
    except KeyError as exc:
        return HTTPStatus.BAD_REQUEST, {"error": f"Missing value: {exc.args[0]}"}
    except TypeError as exc:
        missing = re.findall(r"'(\w+)'", str(exc)) if "missing" in str(exc) else []
        unexpected = re.search(r"unexpected keyword argument '(\w+)'", str(exc))
        if missing:
            return HTTPStatus.BAD_REQUEST, {"error": "Missing values: " + ", ".join(missing)}
        if unexpected:
            return HTTPStatus.BAD_REQUEST, {"error": f"Unknown input: {unexpected.group(1)}"}
        return HTTPStatus.BAD_REQUEST, {"error": str(exc)}
    except (ValueError, ZeroDivisionError) as exc:
        return HTTPStatus.BAD_REQUEST, {"error": str(exc) or exc.__class__.__name__}


def list_examples() -> dict[str, list[str]]:
    out = {}
    for module, folder in EXAMPLE_FOLDERS.items():
        d = EXAMPLES_DIR / folder
        out[module] = sorted(p.stem for p in d.glob("*.toml")) if d.is_dir() else []
    return out


def load_example(module: str, name: str) -> dict | None:
    folder = EXAMPLE_FOLDERS.get(module)
    if folder is None or not name.replace("_", "").isalnum():
        return None
    path = EXAMPLES_DIR / folder / f"{name}.toml"
    if not path.is_file():
        return None
    with open(path, "rb") as fh:
        return tomllib.load(fh)


# ---- HTTP ---------------------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    server_version = "constpreskit"

    def log_message(self, fmt: str, *args) -> None:  # keep the terminal quiet
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            page = resources.files("constpreskit.gui").joinpath("static/index.html").read_bytes()
            page = page.replace(b"__VERSION__", __version__.encode())
            self._send(HTTPStatus.OK, page, "text/html; charset=utf-8")
        elif path == "/api/examples":
            self._json(HTTPStatus.OK, list_examples())
        elif path.startswith("/api/example/"):
            parts = path.split("/")
            cfg = load_example(parts[3], parts[4]) if len(parts) == 5 else None
            if cfg is None:
                self._json(HTTPStatus.NOT_FOUND, {"error": "No such example"})
            else:
                self._json(HTTPStatus.OK, cfg)
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if not path.startswith("/api/"):
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length > 1_000_000:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Input too large"})
            return
        try:
            cfg = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Body is not valid JSON"})
            return
        status, body = calculate(path[len("/api/"):], cfg)
        self._json(status, body)


def make_server(port: int = 8765) -> ThreadingHTTPServer:
    # Bind to localhost only: the tool is for the person at this computer.
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def run(port: int = 8765, open_browser: bool = True) -> None:
    httpd = make_server(port)
    url = f"http://localhost:{httpd.server_address[1]}"
    print(f"constpreskit is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()
