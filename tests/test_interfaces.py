import http.client
import json
import shutil
import subprocess
import threading

import pytest

from tincture.cli import main
from tincture.export import export_palette
from tincture.palette import generate
from tincture.server import create_server
from tincture.workbench import build


@pytest.fixture(scope="module")
def server():
    httpd = create_server(0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    thread.join()
    httpd.server_close()


@pytest.fixture
def request_api(server):
    def request(method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        data = None
        req_headers = dict(headers or {})
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            req_headers.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=req_headers)
        response = conn.getresponse()
        raw = response.read()
        conn.close()
        if response.getheader("Content-Type", "").startswith("application/json"):
            raw = json.loads(raw)
        return response.status, raw
    return request


def test_matrix_contains_every_directed_pair():
    data = build({"seed": "#b85c43", "neutrals": True})
    colors = data["colors"]
    assert len(data["matrix"]) == len(colors) == 16
    for i in range(len(colors)):
        assert len(data["matrix"][i]) == len(colors)
        for j in range(len(colors)):
            a, b = data["matrix"][i][j], data["matrix"][j][i]
            assert a["wcag"] == pytest.approx(b["wcag"])
    white, black = 0, len(colors) - 4
    assert colors[black]["key"] == "black"
    assert data["matrix"][black][white]["apca"] > 100
    assert data["matrix"][white][black]["apca"] < -100


def test_simulation_does_not_change_exports():
    normal = build({"seed": "#b85c43", "overrides": {"500": "#123456"}})
    simulated = build({"seed": "#b85c43", "overrides": {"500": "#123456"}, "vision": "deutan"})
    assert normal["exports"] == simulated["exports"]
    assert "--brand-500: #123456;" in normal["exports"]["css"]["content"]
    assert any(c["view"] != c["hex"] for c in simulated["colors"])


def test_design_tokens():
    colors = generate("#386b8e")
    tokens = json.loads(export_palette(colors, "accent", "json"))["accent"]
    assert list(tokens) == [c["key"] for c in colors]
    for color in colors:
        token = tokens[color["key"]]
        assert token["$type"] == "color"
        value = token["$value"]
        assert value["colorSpace"] == "srgb"
        assert value["hex"] == color["hex"]
        assert [round(c * 255) for c in value["components"]] == [
            int(color["hex"][i:i + 2], 16) for i in (1, 3, 5)
        ]


def test_tailwind_exports(tmp_path):
    colors = generate("#386b8e")
    v4 = export_palette(colors, "accent", "tailwind4")
    assert v4.startswith("@theme {\n")
    assert "--color-accent-600: #386b8e;" in v4

    v3 = export_palette(colors, "accent", "tailwind")
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is needed to evaluate the Tailwind configuration")
    path = tmp_path / "tailwind.config.cjs"
    path.write_text(v3)
    output = subprocess.check_output([
        node, "-e",
        "console.log(JSON.stringify(require(process.argv[1]).theme.extend.colors))",
        str(path),
    ], text=True)
    assert json.loads(output)["accent"] == {c["key"]: c["hex"] for c in colors}


@pytest.mark.parametrize("name", ["", "../bad", "Brand", "a; color:red", "__proto__", 3])
def test_invalid_export_names(name):
    with pytest.raises(ValueError):
        build({"name": name})


def test_cli_check(capsys):
    assert main(["check", "#777", "#fff"]) == 0
    output = capsys.readouterr().out
    assert "4.48:1" in output
    assert "#767676" in output
    assert main(["check", "#777", "#fff", "--require", "aa"]) == 1
    assert main(["check", "#767676", "#fff", "--require", "aa"]) == 0


def test_cli_palette_output(tmp_path):
    path = tmp_path / "tokens.json"
    assert main([
        "palette", "#123456", "-f", "json", "-n", "ink",
        "--set", "50=#ffffff", "-o", str(path),
    ]) == 0
    assert json.loads(path.read_text())["ink"]["50"]["$value"]["hex"] == "#ffffff"


def test_cli_matrix_and_simulation(capsys):
    assert main(["matrix", "#000", "#fff", "#777", "--apca", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["metric"] == "apca"
    assert len(data["rows"]) == 3
    assert data["rows"][0][1] == pytest.approx(106.04, abs=0.01)

    assert main(["matrix", "#386b8e"]) == 0
    assert "Rows: foreground" in capsys.readouterr().out

    assert main(["simulate", "red", "--severity", "0", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["protan"] == "#ff0000"


@pytest.mark.parametrize("args", [
    ["check", "not-a-color", "#fff"],
    ["palette", "#fff", "--set", "broken"],
    ["simulate", "#fff", "--severity", "2"],
    ["matrix", "#fff", "--severity", "-1"],
    ["serve", "--port", "70000"],
])
def test_cli_errors(args, capsys):
    assert main(args) == 2
    assert "tincture:" in capsys.readouterr().err


@pytest.mark.parametrize("path", ["/", "/app.js", "/style.css", "/favicon.svg"])
def test_server_assets(request_api, path):
    status, body = request_api("GET", path)
    assert status == 200
    assert body


def test_server_api(request_api):
    status, data = request_api("POST", "/api/palette", {"seed": "#b85c43"})
    assert status == 200
    assert data["seed"] == "#b85c43"
    status, pair = request_api("POST", "/api/check", {"foreground": "#777", "background": "#fff"})
    assert status == 200
    assert pair["display"] == "4.48"


@pytest.mark.parametrize("path,body", [
    ("/api/palette", []),
    ("/api/palette", b"{broken"),
    ("/api/palette", {"seed": "unknown"}),
    ("/api/palette", {"unexpected": 1}),
    ("/api/palette", {"vision": []}),
    ("/api/palette", {"overrides": []}),
    ("/api/check", {"foreground": "#fff"}),
])
def test_server_rejects_bad_requests(request_api, path, body):
    status, data = request_api("POST", path, body)
    assert status == 400
    assert "error" in data


def test_server_limits_and_local_access(request_api):
    assert request_api("GET", "/../pyproject.toml")[0] == 404
    assert request_api("GET", "/static/../../../etc/passwd")[0] == 404
    assert request_api("POST", "/api/palette", {}, {"Host": "example.com"})[0] == 403
    assert request_api("POST", "/api/palette", {}, {"Origin": "https://example.com"})[0] == 403
    assert request_api("POST", "/api/palette", b"{}", {"Content-Type": "text/plain"})[0] == 415
    assert request_api("POST", "/api/palette", b"x" * 65537)[0] == 413
