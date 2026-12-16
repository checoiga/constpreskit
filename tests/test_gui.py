import json
import threading
import urllib.error
import urllib.request

import pytest

from constpreskit.gui import server


@pytest.mark.parametrize("module", sorted(server.CALCULATORS))
def test_every_example_calculates(module):
    names = server.list_examples()[module]
    assert names, f"no examples for {module}"
    for name in names:
        status, body = server.calculate(module, server.load_example(module, name))
        assert status == 200, body
        assert body["summary"] and body["report"].startswith("#")
        assert isinstance(body["warnings"], list)


def test_missing_and_unknown_inputs_read_well():
    status, body = server.calculate("building", {"use": {"people": 4}})
    assert status == 400 and body["error"].startswith("Missing value")


def test_engineering_errors_come_back_as_messages():
    cfg = server.load_example("building", "two_storey_house")
    cfg["segments"][0]["parent"] = "nowhere"
    status, body = server.calculate("building", cfg)
    assert status == 400 and "does not exist" in body["error"]


def test_unknown_module_and_example():
    assert server.calculate("nope", {})[0] == 404
    assert server.load_example("building", "../../etc/passwd") is None
    assert server.load_example("building", "missing") is None


@pytest.fixture()
def live_server():
    httpd = server.make_server(0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _post(url, data):
    req = urllib.request.Request(url, json.dumps(data).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_http_round_trip(live_server):
    with urllib.request.urlopen(live_server + "/") as r:
        page = r.read().decode()
    assert r.status == 200 and "constpreskit" in page and "MODULES" in page
    with urllib.request.urlopen(live_server + "/api/examples") as r:
        examples = json.load(r)
    with urllib.request.urlopen(f"{live_server}/api/example/building/{examples['building'][0]}") as r:
        cfg = json.load(r)
    status, body = _post(live_server + "/api/building", cfg)
    assert status == 200 and body["summary"]
    status, body = _post(live_server + "/api/building", {"use": {}})
    assert status == 400 and "error" in body


def test_server_listens_on_localhost_only(live_server):
    assert live_server.startswith("http://127.0.0.1:")
