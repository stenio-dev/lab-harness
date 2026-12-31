from __future__ import annotations

import http.client
import importlib.util
import json
import os
import socket
import stat
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pytest

SERVER_MODULE_PATH = Path(__file__).resolve().parents[1] / "server.py"
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
FAKE_AGY_PATH = Path(__file__).resolve().parent / "fake_agy.py"


def _load_server_module():
    spec = importlib.util.spec_from_file_location("harness_panel_server", SERVER_MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


panel_server = _load_server_module()


def _write_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _create_fake_repo(base: Path, verify_script_body: str | None = None) -> Path:
    repo = base / "repo"
    repo.mkdir()

    (repo / "AGENTS.md").write_text("# AGENTS\nRegras do repo.\n", encoding="utf-8")
    (repo / "README.md").write_text("# Repo\nDescricao inicial.\n", encoding="utf-8")
    (repo / "panel").mkdir()
    (repo / "panel" / "README.md").write_text("# Panel\nComo rodar.\n", encoding="utf-8")

    (repo / "docs" / "adr").mkdir(parents=True)
    (repo / "docs" / "agy-settings.template.json").write_text(
        json.dumps({"enableTerminalSandbox": True}, indent=2),
        encoding="utf-8",
    )
    (repo / "docs" / "adr" / "0001-arch.md").write_text("# ADR 0001\nDecisao.\n", encoding="utf-8")

    # Sensitive / disallowed files that must never be listed or read
    (repo / ".env").write_text("SECRET_KEY=super-secret\n", encoding="utf-8")
    (repo / ".env.local").write_text("TOKEN=abc\n", encoding="utf-8")
    (repo / "settings.json").write_text('{"token": "nope"}\n', encoding="utf-8")
    (repo / "docs" / "settings.json").write_text('{"token": "nope"}\n', encoding="utf-8")
    (repo / "docs" / "agy-settings.backup.json").write_text('{"old": true}\n', encoding="utf-8")
    (repo / "docs" / "cert.pem").write_text("PRIVATE KEY\n", encoding="utf-8")
    (repo / "docs" / "id_rsa").write_text("SSH KEY\n", encoding="utf-8")
    (repo / "docs" / "notes.txt").write_text("plain text not allowed\n", encoding="utf-8")

    # Apps
    (repo / "apps" / "demo-app").mkdir(parents=True)
    (repo / "apps" / "second-app").mkdir(parents=True)

    # Skills
    s1 = repo / ".agents" / "skills" / "frontend-ui" / "SKILL.md"
    s1.parent.mkdir(parents=True)
    s1.write_text(
        "---\n"
        "name: frontend-ui\n"
        "description: >-\n"
        "  Build accessible mobile-first interfaces.\n"
        "  Second line of folded description.\n"
        "---\n\n# Frontend UI\n",
        encoding="utf-8",
    )

    s2 = repo / ".agents" / "skills" / "ask-matt" / "SKILL.md"
    s2.parent.mkdir(parents=True)
    s2.write_text(
        "---\n"
        'name: ask-matt\n'
        'description: "Route to the right engineering skill."\n'
        "disable-model-invocation: true\n"
        "---\n\n# Ask Matt\n",
        encoding="utf-8",
    )

    script_body = verify_script_body or (
        "#!/usr/bin/env bash\n"
        "echo 'stdout ok'\n"
        "echo 'stderr info' >&2\n"
        "echo 'VERIFICACAO CONCLUIDA: OK'\n"
    )
    _write_executable(repo / "scripts" / "verify.sh", script_body)

    # Initialize a minimal isolated git repository
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test User",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test User",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    subprocess.run(["git", "init", "-b", "feat/harness-ui"], cwd=repo, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["git", "add", "AGENTS.md", "README.md"], cwd=repo, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["git", "commit", "-m", "chore: initial fixture"], cwd=repo, env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    return repo


@contextmanager
def _running_server(
    repo_root: Path,
    *,
    verify_timeout: float = 10.0,
    max_output_chars: int = 65_536,
    agy_cmd: list[str] | None = None,
    heartbeat_interval: float = 15.0,
    preview_port: int | None = 0,
) -> Iterator[tuple[str, int]]:
    server = panel_server.create_server(
        host="127.0.0.1",
        port=0,
        repo_root=repo_root,
        static_dir=STATIC_DIR,
        verify_timeout=verify_timeout,
        max_output_chars=max_output_chars,
        quiet=True,
        agy_cmd=agy_cmd,
        heartbeat_interval=heartbeat_interval,
        preview_port=preview_port,
    )
    host, port = server.server_address[:2]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def _request(
    host: str,
    port: int,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    body: bytes | str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, data
    finally:
        conn.close()


def _fake_agy_cmd() -> list[str]:
    return [sys.executable, "-B", str(FAKE_AGY_PATH)]


def _read_sse_until(
    host: str,
    port: int,
    path: str,
    stop_predicate,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 8.0,
) -> tuple[dict[str, str], list[dict], list[str]]:
    """Open an SSE connection and collect parsed events and comments until stop_predicate."""
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    events: list[dict] = []
    comments: list[str] = []
    try:
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        assert resp.status == 200
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}

        cur_id: str | None = None
        cur_event: str | None = None
        cur_data: list[str] = []
        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:
            raw_line = resp.fp.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if line.startswith(":"):
                comments.append(line)
                if stop_predicate(events, comments):
                    break
                continue
            if line == "":
                if cur_event is not None or cur_data:
                    raw_payload = "\n".join(cur_data)
                    parsed_data = json.loads(raw_payload) if raw_payload else {}
                    events.append(
                        {
                            "id": cur_id,
                            "event": cur_event or "message",
                            "data": parsed_data,
                        }
                    )
                    cur_id = None
                    cur_event = None
                    cur_data = []
                    if stop_predicate(events, comments):
                        break
                continue
            if line.startswith("id:"):
                cur_id = line[3:].strip()
            elif line.startswith("event:"):
                cur_event = line[6:].strip()
            elif line.startswith("data:"):
                cur_data.append(line[5:].strip())

        return resp_headers, events, comments
    finally:
        conn.close()


def test_docs_listing_and_reading_allowlist(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    with _running_server(repo) as (host, port):
        status, _, body = _request(host, port, "GET", "/api/docs")
        assert status == 200
        payload = json.loads(body)
        doc_paths = [item["path"] for item in payload["docs"]]

        assert doc_paths == [
            "AGENTS.md",
            "README.md",
            "docs/adr/0001-arch.md",
            "docs/agy-settings.template.json",
            "panel/README.md",
        ]

        # Read allowed markdown and template json
        status_md, _, body_md = _request(host, port, "GET", "/api/doc?path=AGENTS.md")
        assert status_md == 200
        assert "Regras do repo." in json.loads(body_md)["content"]

        status_tpl, _, body_tpl = _request(
            host, port, "GET", "/api/doc?path=docs/agy-settings.template.json"
        )
        assert status_tpl == 200
        assert json.loads(json.loads(body_tpl)["content"])["enableTerminalSandbox"] is True

        # Allowed path that does not exist yet -> 404
        status_missing, _, _ = _request(host, port, "GET", "/api/doc?path=GLOSSARY.md")
        assert status_missing == 404

        # Missing path query param -> 400
        status_empty, _, _ = _request(host, port, "GET", "/api/doc")
        assert status_empty == 400


@pytest.mark.parametrize(
    "bad_path",
    [
        "../AGENTS.md",
        "../../etc/passwd",
        "docs/../../etc/passwd",
        "docs%2F..%2F..%2Fetc%2Fpasswd",
        "..%2F.env",
        "/etc/passwd",
        "docs\\..\\AGENTS.md",
    ],
)
def test_doc_blocks_path_traversal(tmp_path: Path, bad_path: str) -> None:
    repo = _create_fake_repo(tmp_path)
    (tmp_path / "outside.md").write_text("outside secret\n", encoding="utf-8")

    with _running_server(repo) as (host, port):
        status, _, _ = _request(host, port, "GET", f"/api/doc?path={bad_path}")
        assert status in (400, 403)


def test_doc_blocks_symlink_escape(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    outside = tmp_path / "secret.md"
    outside.write_text("do not leak\n", encoding="utf-8")
    symlink_doc = repo / "docs" / "escaped.md"
    symlink_doc.symlink_to(outside)

    with _running_server(repo) as (host, port):
        status_list, _, body_list = _request(host, port, "GET", "/api/docs")
        assert status_list == 200
        listed = [d["path"] for d in json.loads(body_list)["docs"]]
        assert "docs/escaped.md" not in listed

        status_read, _, _ = _request(host, port, "GET", "/api/doc?path=docs/escaped.md")
        assert status_read in (400, 403)


@pytest.mark.parametrize(
    "sensitive_path",
    [
        ".env",
        ".env.local",
        ".git/HEAD",
        ".git/config",
        "settings.json",
        "docs/settings.json",
        "docs/agy-settings.backup.json",
        "docs/cert.pem",
        "docs/id_rsa",
        "docs/notes.txt",
        "panel/server.py",
    ],
)
def test_doc_blocks_sensitive_and_disallowed_files(
    tmp_path: Path, sensitive_path: str
) -> None:
    repo = _create_fake_repo(tmp_path)
    with _running_server(repo) as (host, port):
        status, _, _ = _request(host, port, "GET", f"/api/doc?path={sensitive_path}")
        assert status in (400, 403)


def test_verify_csrf_headers_and_origin_validation(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    with _running_server(repo) as (host, port):
        # Missing X-Harness-UI -> 403
        st_no_hdr, _, _ = _request(host, port, "POST", "/api/verify")
        assert st_no_hdr == 403

        # Wrong X-Harness-UI -> 403
        st_bad_hdr, _, _ = _request(
            host, port, "POST", "/api/verify", headers={"X-Harness-UI": "0"}
        )
        assert st_bad_hdr == 403

        # Cross-site Origin even with X-Harness-UI: 1 -> 403
        st_bad_origin, _, _ = _request(
            host,
            port,
            "POST",
            "/api/verify",
            headers={
                "X-Harness-UI": "1",
                "Origin": "https://evil.example",
            },
        )
        assert st_bad_origin == 403

        # Null Origin -> 403
        st_null_origin, _, _ = _request(
            host,
            port,
            "POST",
            "/api/verify",
            headers={"X-Harness-UI": "1", "Origin": "null"},
        )
        assert st_null_origin == 403

        # Matching local Origin + X-Harness-UI: 1 -> 200
        st_ok_origin, _, body_ok = _request(
            host,
            port,
            "POST",
            "/api/verify",
            headers={
                "X-Harness-UI": "1",
                "Origin": f"http://{host}:{port}",
            },
        )
        assert st_ok_origin == 200
        data = json.loads(body_ok)
        assert data["ok"] is True
        assert data["exit_code"] == 0
        assert isinstance(data["duration_s"], (int, float))
        assert "stdout ok" in data["output"]
        assert "stderr info" in data["output"]
        assert data["truncated"] is False

        # Matching forwarded Codespaces host + Origin -> 200
        st_fwd, _, _ = _request(
            host,
            port,
            "POST",
            "/api/verify",
            headers={
                "X-Harness-UI": "1",
                "X-Forwarded-Host": "demo-space-8000.app.github.dev",
                "Origin": "https://demo-space-8000.app.github.dev",
            },
        )
        assert st_fwd == 200

        # Without Origin header + valid X-Harness-UI: 1 -> 200
        st_no_origin, _, _ = _request(
            host, port, "POST", "/api/verify", headers={"X-Harness-UI": "1"}
        )
        assert st_no_origin == 200


def test_verify_conflict_on_concurrent_execution(tmp_path: Path) -> None:
    slow_script = "#!/usr/bin/env bash\nsleep 0.6\necho 'VERIFICACAO CONCLUIDA: OK'\n"
    repo = _create_fake_repo(tmp_path, verify_script_body=slow_script)

    with _running_server(repo) as (host, port):
        first_result: dict[str, int] = {}

        def _call_first() -> None:
            st, _, _ = _request(
                host, port, "POST", "/api/verify", headers={"X-Harness-UI": "1"}
            )
            first_result["status"] = st

        t = threading.Thread(target=_call_first)
        t.start()
        time.sleep(0.12)

        st_second, _, body_second = _request(
            host, port, "POST", "/api/verify", headers={"X-Harness-UI": "1"}
        )
        t.join(timeout=5)

        assert st_second == 409
        assert "andamento" in json.loads(body_second)["error"]
        assert first_result["status"] == 200


def test_verify_truncates_large_output(tmp_path: Path) -> None:
    noisy_script = "#!/usr/bin/env bash\npython3 -c \"print('A' * 5000)\"\n"
    repo = _create_fake_repo(tmp_path, verify_script_body=noisy_script)

    with _running_server(repo, max_output_chars=400) as (host, port):
        status, _, body = _request(
            host, port, "POST", "/api/verify", headers={"X-Harness-UI": "1"}
        )
        assert status == 200
        data = json.loads(body)
        assert data["truncated"] is True
        assert len(data["output"]) <= 400
        assert "truncada" in data["output"]


def test_status_lists_git_apps_and_skills(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    with _running_server(repo) as (host, port):
        status, _, body = _request(host, port, "GET", "/api/status")
        assert status == 200
        data = json.loads(body)

        assert data["branch"] == "feat/harness-ui"
        assert "feat/harness-ui" in data["git_status"]
        assert len(data["commits"]) == 1
        assert data["commits"][0]["message"] == "chore: initial fixture"
        assert data["apps"] == ["demo-app", "second-app"]

        skills = {item["name"]: item for item in data["skills"]}
        assert set(skills) == {"ask-matt", "frontend-ui"}
        assert skills["frontend-ui"]["description"] == "Build accessible mobile-first interfaces."
        assert skills["frontend-ui"]["manual_only"] is False
        assert skills["ask-matt"]["description"] == "Route to the right engineering skill."
        assert skills["ask-matt"]["manual_only"] is True


def test_static_assets_and_manifest(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    with _running_server(repo) as (host, port):
        st_html, hdr_html, body_html = _request(host, port, "GET", "/")
        assert st_html == 200
        assert "text/html" in hdr_html["content-type"]
        assert b"lab-harness" in body_html

        st_manifest, _, body_manifest = _request(host, port, "GET", "/manifest.json")
        assert st_manifest == 200
        manifest = json.loads(body_manifest)
        assert manifest["display"] == "standalone"
        assert manifest["start_url"] == "/"


def test_security_headers_mime_types_and_no_innerhtml(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    with _running_server(repo, agy_cmd=_fake_agy_cmd()) as (host, port):
        st_html, hdr_html, body_html = _request(host, port, "GET", "/")
        assert st_html == 200
        assert hdr_html["x-content-type-options"] == "nosniff"
        assert hdr_html["referrer-policy"] == "no-referrer"
        csp = hdr_html["content-security-policy"]
        assert "default-src 'self'" in csp
        assert "script-src 'self'" in csp
        assert "style-src 'self'" in csp
        assert "connect-src 'self'" in csp
        assert "manifest-src 'self'" in csp
        assert "object-src 'none'" in csp
        assert "base-uri 'none'" in csp
        assert "frame-ancestors 'none'" not in csp
        assert "x-frame-options" not in hdr_html
        assert b'rel="manifest" href="/manifest.json" crossorigin="use-credentials"' in body_html
        assert b'rel="icon" href="/icon.svg" type="image/svg+xml"' in body_html

        st_svg, hdr_svg, body_svg = _request(host, port, "GET", "/icon.svg")
        assert st_svg == 200
        assert hdr_svg["content-type"] == "image/svg+xml"
        assert b"<svg" in body_svg

        st_manifest, hdr_manifest, body_manifest = _request(
            host, port, "GET", "/manifest.json"
        )
        assert st_manifest == 200
        assert "application/manifest+json" in hdr_manifest["content-type"]
        manifest = json.loads(body_manifest)
        assert manifest["icons"][0]["src"] == "/icon.svg"

    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in app_js

    styles_css = (STATIC_DIR / "styles.css").read_text(encoding="utf-8")
    assert "[hidden] {\n  display: none !important;\n}" in styles_css
    assert "color-scheme: light;" in styles_css
    assert "color-scheme: dark;" in styles_css


def test_chat_state_initial_contract(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    with _running_server(repo, agy_cmd=_fake_agy_cmd()) as (host, port):
        status, _, body = _request(host, port, "GET", "/api/chat/state")
        assert status == 200
        data = json.loads(body)

        assert data["status"] == "idle"
        assert data["agy_available"] is True
        assert data["conversation_id"] is None
        assert data["orbit_nodes"] == []
        assert data["history"] == []

        skills = {s["name"]: s for s in data["skills"]}
        assert set(skills) == {"ask-matt", "frontend-ui"}
        assert skills["frontend-ui"]["kind"] == "skill"
        assert skills["frontend-ui"]["manual_only"] is False
        assert skills["ask-matt"]["kind"] == "skill"
        assert skills["ask-matt"]["manual_only"] is True


def test_chat_csrf_and_origin_validation_on_send_and_stop(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    payload = json.dumps({"message": "Ola"}).encode("utf-8")

    with _running_server(repo, agy_cmd=_fake_agy_cmd()) as (host, port):
        for route in ("/api/chat/send", "/api/chat/stop"):
            # Missing X-Harness-UI
            st_no_hdr, _, _ = _request(host, port, "POST", route, body=payload)
            assert st_no_hdr == 403

            # Bad X-Harness-UI
            st_bad_hdr, _, _ = _request(
                host, port, "POST", route, headers={"X-Harness-UI": "nope"}, body=payload
            )
            assert st_bad_hdr == 403

            # Cross-origin
            st_bad_origin, _, _ = _request(
                host,
                port,
                "POST",
                route,
                headers={"X-Harness-UI": "1", "Origin": "https://attacker.example"},
                body=payload,
            )
            assert st_bad_origin == 403

            # Null origin
            st_null_origin, _, _ = _request(
                host,
                port,
                "POST",
                route,
                headers={"X-Harness-UI": "1", "Origin": "null"},
                body=payload,
            )
            assert st_null_origin == 403

        # Valid forwarded Codespaces host on /api/chat/stop
        st_stop_ok, _, body_stop = _request(
            host,
            port,
            "POST",
            "/api/chat/stop",
            headers={
                "X-Harness-UI": "1",
                "X-Forwarded-Host": "demo-8000.app.github.dev",
                "Origin": "https://demo-8000.app.github.dev",
            },
        )
        assert st_stop_ok == 200
        assert json.loads(body_stop)["stopped"] is False


def test_chat_send_validation_and_conflict(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    headers = {"X-Harness-UI": "1", "Content-Type": "application/json"}

    with _running_server(repo, agy_cmd=_fake_agy_cmd()) as (host, port):
        # Empty body -> 400
        st, _, _ = _request(host, port, "POST", "/api/chat/send", headers=headers, body=b"")
        assert st == 400

        # Invalid JSON -> 400
        st, _, _ = _request(
            host, port, "POST", "/api/chat/send", headers=headers, body=b"{bad json"
        )
        assert st == 400

        # Empty / whitespace message -> 400
        st, _, _ = _request(
            host,
            port,
            "POST",
            "/api/chat/send",
            headers=headers,
            body=json.dumps({"message": "   "}).encode("utf-8"),
        )
        assert st == 400

        # Oversized payload (> 16 KB) -> 400
        big_payload = json.dumps({"message": "X" * 17_000}).encode("utf-8")
        st, _, _ = _request(
            host, port, "POST", "/api/chat/send", headers=headers, body=big_payload
        )
        assert st == 400

        # Invalid conversation_id (flag injection attempt) -> 400
        bad_conv = json.dumps(
            {"message": "Ola", "conversation_id": "--dangerously-skip-permissions"}
        ).encode("utf-8")
        st, _, _ = _request(
            host, port, "POST", "/api/chat/send", headers=headers, body=bad_conv
        )
        assert st == 400

        # Concurrent turn -> 409 Conflict
        st1, _, body1 = _request(
            host,
            port,
            "POST",
            "/api/chat/send",
            headers=headers,
            body=json.dumps({"message": "[SLOW] rodar tarefa"}).encode("utf-8"),
        )
        assert st1 == 202
        assert json.loads(body1)["run_id"]

        st2, _, body2 = _request(
            host,
            port,
            "POST",
            "/api/chat/send",
            headers=headers,
            body=json.dumps({"message": "segunda mensagem"}).encode("utf-8"),
        )
        assert st2 == 409
        assert "execucao" in json.loads(body2)["error"]

        # Cleanup active slow turn
        st_stop, _, _ = _request(
            host, port, "POST", "/api/chat/stop", headers={"X-Harness-UI": "1"}
        )
        assert st_stop == 200


def test_chat_sse_full_flow_orbit_and_resume(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    headers = {"X-Harness-UI": "1", "Content-Type": "application/json"}

    with _running_server(repo, agy_cmd=_fake_agy_cmd(), heartbeat_interval=0.2) as (
        host,
        port,
    ):
        collected: dict = {}

        def _consume_sse() -> None:
            sse_headers, events, comments = _read_sse_until(
                host,
                port,
                "/api/chat/stream",
                lambda evs, _: any(e["event"] == "result" for e in evs),
                timeout=8.0,
            )
            collected["headers"] = sse_headers
            collected["events"] = events
            collected["comments"] = comments

        sse_thread = threading.Thread(target=_consume_sse, daemon=True)
        sse_thread.start()
        time.sleep(0.1)

        st_send, _, body_send = _request(
            host,
            port,
            "POST",
            "/api/chat/send",
            headers=headers,
            body=json.dumps({"message": "Analise o painel"}).encode("utf-8"),
        )
        assert st_send == 202
        send_data = json.loads(body_send)
        assert send_data["status"] == "running"

        sse_thread.join(timeout=8.0)
        assert not sse_thread.is_alive()

        sse_hdrs = collected["headers"]
        assert "text/event-stream" in sse_hdrs["content-type"]
        assert sse_hdrs["cache-control"] == "no-cache"
        assert sse_hdrs["x-accel-buffering"] == "no"

        events = collected["events"]
        ev_names = [e["event"] for e in events]
        assert "session" in ev_names
        assert "text_delta" in ev_names
        assert "orbit" in ev_names
        assert "result" in ev_names

        full_text = "".join(
            e["data"]["text"] for e in events if e["event"] == "text_delta"
        )
        assert full_text == "Ola fabrica operacional!\n"

        orbit_events = [e["data"] for e in events if e["event"] == "orbit"]
        assert any(
            o["kind"] == "skill"
            and o["name"] == "frontend-ui"
            and o["summary"] == "Consultando skill frontend-ui"
            for o in orbit_events
        )
        assert any(
            o["kind"] == "tool"
            and o["name"] == "read"
            and "panel/server.py" in o["summary"]
            for o in orbit_events
        )
        assert any(
            o["kind"] == "tool"
            and o["name"] == "bash"
            and "verify.sh" in o["summary"]
            for o in orbit_events
        )
        assert any(
            o["kind"] == "subagent" and "Codebase Researcher" in o["name"]
            for o in orbit_events
        )

        result_ev = next(e["data"] for e in events if e["event"] == "result")
        assert result_ev["status"] == "ok"
        assert result_ev["conversation_id"] == "conv-fake-0001"
        assert result_ev["duration_ms"] == 420
        assert result_ev["usage"]["total_tokens"] == 144

        # Verify Last-Event-ID replay + heartbeat ping
        first_id = events[0]["id"]
        _, replay_evs, replay_comments = _read_sse_until(
            host,
            port,
            "/api/chat/stream",
            lambda _, comms: any(": ping" in c for c in comms),
            headers={"Last-Event-ID": str(first_id)},
            timeout=3.0,
        )
        assert any(e["event"] == "result" for e in replay_evs)
        assert any(": ping" in c for c in replay_comments)

        # Second turn resumes conversation_id automatically
        st_state, _, body_state = _request(host, port, "GET", "/api/chat/state")
        assert st_state == 200
        state_data = json.loads(body_state)
        assert state_data["conversation_id"] == "conv-fake-0001"
        assert len(state_data["history"]) == 2
        assert state_data["history"][1]["text"] == "Ola fabrica operacional!\n"

        # Send a second turn and verify --resume was passed
        collected2: dict = {}

        def _consume_turn2() -> None:
            _, evs2, _ = _read_sse_until(
                host,
                port,
                "/api/chat/stream",
                lambda evs, _: any(e["event"] == "result" for e in evs),
                timeout=8.0,
            )
            collected2["events"] = evs2

        t2 = threading.Thread(target=_consume_turn2, daemon=True)
        t2.start()
        time.sleep(0.1)

        st_send2, _, _ = _request(
            host,
            port,
            "POST",
            "/api/chat/send",
            headers=headers,
            body=json.dumps({"message": "Continuar"}).encode("utf-8"),
        )
        assert st_send2 == 202
        t2.join(timeout=8.0)
        turn2_text = "".join(
            e["data"]["text"]
            for e in collected2["events"]
            if e["event"] == "text_delta"
        )
        assert "[resumed:conv-fake-0001]" in turn2_text


def test_chat_stop_kills_process_and_releases_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _create_fake_repo(tmp_path)
    pid_file = tmp_path / "fake_agy.pid"
    monkeypatch.setenv("FAKE_AGY_PID_FILE", str(pid_file))
    headers = {"X-Harness-UI": "1", "Content-Type": "application/json"}

    with _running_server(repo, agy_cmd=_fake_agy_cmd()) as (host, port):
        st_send, _, _ = _request(
            host,
            port,
            "POST",
            "/api/chat/send",
            headers=headers,
            body=json.dumps({"message": "[SLOW] aguardar cancelamento"}).encode("utf-8"),
        )
        assert st_send == 202

        # Wait until child process writes its PID
        deadline = time.monotonic() + 3.0
        while not pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert pid_file.exists()
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())

        st_stop, _, body_stop = _request(
            host, port, "POST", "/api/chat/stop", headers={"X-Harness-UI": "1"}
        )
        assert st_stop == 200
        stop_data = json.loads(body_stop)
        assert stop_data["stopped"] is True
        assert stop_data["status"] == "idle"

        # Process must no longer be alive
        with pytest.raises(ProcessLookupError):
            os.kill(child_pid, 0)

        # Lock is released: a new turn can start immediately
        st_next, _, _ = _request(
            host,
            port,
            "POST",
            "/api/chat/send",
            headers=headers,
            body=json.dumps({"message": "Novo turno apos parada"}).encode("utf-8"),
        )
        assert st_next == 202


def test_chat_crash_non_json_and_sensitive_redaction(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    headers = {"X-Harness-UI": "1", "Content-Type": "application/json"}

    with _running_server(repo, agy_cmd=_fake_agy_cmd()) as (host, port):
        # 1. Crash with non-JSON stdout and secret in stderr
        crash_bucket: dict = {}

        def _watch_crash() -> None:
            _, evs, _ = _read_sse_until(
                host,
                port,
                "/api/chat/stream",
                lambda evs, _: any(e["event"] == "result" for e in evs),
                timeout=8.0,
            )
            crash_bucket["events"] = evs

        t_crash = threading.Thread(target=_watch_crash, daemon=True)
        t_crash.start()
        time.sleep(0.1)

        st_crash, _, _ = _request(
            host,
            port,
            "POST",
            "/api/chat/send",
            headers=headers,
            body=json.dumps({"message": "[CRASH] simular erro"}).encode("utf-8"),
        )
        assert st_crash == 202
        t_crash.join(timeout=8.0)

        err_events = [
            e["data"] for e in crash_bucket["events"] if e["event"] == "error"
        ]
        res_events = [
            e["data"] for e in crash_bucket["events"] if e["event"] == "result"
        ]
        assert err_events
        assert "secret_abc_999999" not in err_events[0]["message"]
        assert "Traceback" not in err_events[0]["message"]
        assert res_events[0]["status"] == "error"

        # 2. Sensitive path & Bearer token redaction in orbit summaries
        sens_bucket: dict = {}

        def _watch_sensitive() -> None:
            _, evs, _ = _read_sse_until(
                host,
                port,
                "/api/chat/stream",
                lambda evs, _: any(e["event"] == "result" for e in evs),
                timeout=8.0,
            )
            sens_bucket["events"] = evs

        t_sens = threading.Thread(target=_watch_sensitive, daemon=True)
        t_sens.start()
        time.sleep(0.1)

        st_sens, _, _ = _request(
            host,
            port,
            "POST",
            "/api/chat/send",
            headers=headers,
            body=json.dumps({"message": "[SENSITIVE] testar redacao"}).encode("utf-8"),
        )
        assert st_sens == 202
        t_sens.join(timeout=8.0)

        orbit_summaries = [
            e["data"]["summary"]
            for e in sens_bucket["events"]
            if e["event"] == "orbit"
        ]
        assert orbit_summaries
        for summary in orbit_summaries:
            assert ".env" not in summary
            assert "secret_token_xyz" not in summary
        assert any("[arquivo sensivel]" in s for s in orbit_summaries)
        assert any("[redigido]" in s for s in orbit_summaries)


def test_preview_server_serves_static_redirect_and_blocks_unsafe(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    app_dir = repo / "apps" / "demo-app"
    (app_dir / "index.html").write_text(
        "<!doctype html><h1>Demo App</h1><script src='./app.js'></script>",
        encoding="utf-8",
    )
    (app_dir / "app.js").write_text("console.log('ok');\n", encoding="utf-8")
    (app_dir / "styles.css").write_text("body { color: #111; }\n", encoding="utf-8")
    (app_dir / "sub").mkdir()
    (app_dir / "sub" / "nested.txt").write_text("nested ok\n", encoding="utf-8")

    # Sensitive & hidden files that must never be served
    (app_dir / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (app_dir / ".env.local").write_text("SECRET=2\n", encoding="utf-8")
    (app_dir / ".hidden").write_text("hidden\n", encoding="utf-8")
    (app_dir / "cert.pem").write_text("CERT\n", encoding="utf-8")
    (app_dir / "private.key").write_text("KEY\n", encoding="utf-8")
    (app_dir / "my-secret.txt").write_text("SECRET\n", encoding="utf-8")
    (app_dir / "credentials.json").write_text("{}\n", encoding="utf-8")
    (app_dir / "local.db").write_bytes(b"sqlite")
    (app_dir / "app.sqlite3").write_bytes(b"sqlite3")

    # External symlinks
    outside_dir = tmp_path / "outside-app"
    outside_dir.mkdir()
    (outside_dir / "index.html").write_text("<h1>Outside</h1>", encoding="utf-8")
    (repo / "apps" / "escaped-app").symlink_to(outside_dir)

    outside_file = tmp_path / "outside-secret.txt"
    outside_file.write_text("top-secret\n", encoding="utf-8")
    (app_dir / "leak.txt").symlink_to(outside_file)

    with _running_server(repo, agy_cmd=_fake_agy_cmd(), preview_port=0) as (host, port):
        st_apps, _, body_apps = _request(host, port, "GET", "/api/apps")
        assert st_apps == 200
        apps_payload = json.loads(body_apps)
        assert apps_payload["preview_enabled"] is True
        preview_port = apps_payload["preview_port"]
        assert isinstance(preview_port, int) and preview_port > 0

        # Redirect /<slug> -> /<slug>/
        st_redir, hdr_redir, body_redir = _request(host, preview_port, "GET", "/demo-app")
        assert st_redir == 301
        assert hdr_redir["location"] == "/demo-app/"
        assert hdr_redir["x-content-type-options"] == "nosniff"
        assert hdr_redir["referrer-policy"] == "no-referrer"
        assert hdr_redir["cache-control"] == "no-store"
        assert body_redir == b""

        # Serve index.html, app.js, styles.css and nested asset
        st_idx, hdr_idx, body_idx = _request(host, preview_port, "GET", "/demo-app/")
        assert st_idx == 200
        assert "text/html" in hdr_idx["content-type"]
        assert hdr_idx["x-content-type-options"] == "nosniff"
        assert hdr_idx["referrer-policy"] == "no-referrer"
        assert hdr_idx["cache-control"] == "no-store"
        assert b"Demo App" in body_idx

        st_head, hdr_head, body_head = _request(host, preview_port, "HEAD", "/demo-app/")
        assert st_head == 200
        assert "text/html" in hdr_head["content-type"]
        assert body_head == b""

        st_js, hdr_js, body_js = _request(host, preview_port, "GET", "/demo-app/app.js")
        assert st_js == 200
        assert "javascript" in hdr_js["content-type"]
        assert b"console.log" in body_js

        st_css, hdr_css, _ = _request(host, preview_port, "GET", "/demo-app/styles.css")
        assert st_css == 200
        assert "text/css" in hdr_css["content-type"]

        st_nested, _, body_nested = _request(
            host, preview_port, "GET", "/demo-app/sub/nested.txt"
        )
        assert st_nested == 200
        assert b"nested ok" in body_nested

        # Directory listing blocked
        st_root, _, _ = _request(host, preview_port, "GET", "/")
        assert st_root in (403, 404)
        st_subdir, _, _ = _request(host, preview_port, "GET", "/demo-app/sub/")
        assert st_subdir in (403, 404)

        # Traversal, external symlinks, dotfiles, and sensitive files blocked
        blocked_paths = [
            "/../AGENTS.md",
            "/demo-app/../../AGENTS.md",
            "/demo-app/%2e%2e/AGENTS.md",
            "/escaped-app/",
            "/demo-app/leak.txt",
            "/demo-app/.env",
            "/demo-app/.env.local",
            "/demo-app/.hidden",
            "/demo-app/cert.pem",
            "/demo-app/private.key",
            "/demo-app/my-secret.txt",
            "/demo-app/credentials.json",
            "/demo-app/local.db",
            "/demo-app/app.sqlite3",
        ]
        for bad_path in blocked_paths:
            st_bad, _, _ = _request(host, preview_port, "GET", bad_path)
            assert st_bad in (403, 404), f"Expected 403/404 for {bad_path}, got {st_bad}"

        # POST denied with 405 Method Not Allowed
        st_post, hdr_post, _ = _request(host, preview_port, "POST", "/demo-app/")
        assert st_post == 405
        assert "GET" in hdr_post.get("allow", "")


def test_api_apps_listing_and_safe_url_derivation(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    (repo / "apps" / "demo-app" / "index.html").write_text(
        "<!doctype html><h1>Demo</h1>", encoding="utf-8"
    )
    # second-app has NO index.html, so it should not appear in /api/apps
    outside_dir = tmp_path / "ext-app"
    outside_dir.mkdir()
    (outside_dir / "index.html").write_text("<h1>Ext</h1>", encoding="utf-8")
    (repo / "apps" / "ext-link").symlink_to(outside_dir)

    with _running_server(repo, agy_cmd=_fake_agy_cmd(), preview_port=0) as (host, port):
        # 1. Default local 127.0.0.1:<panel_port>
        st_local, _, body_local = _request(host, port, "GET", "/api/apps")
        assert st_local == 200
        data_local = json.loads(body_local)
        preview_port = data_local["preview_port"]
        assert data_local["preview_enabled"] is True
        assert [a["slug"] for a in data_local["apps"]] == ["demo-app"]
        app_entry = data_local["apps"][0]
        assert app_entry["url"] == f"http://127.0.0.1:{preview_port}/demo-app/"
        assert app_entry["updated_at"].endswith("Z")

        # 2. localhost:<panel_port>
        st_lh, _, body_lh = _request(
            host, port, "GET", "/api/apps", headers={"Host": f"localhost:{port}"}
        )
        assert st_lh == 200
        assert (
            json.loads(body_lh)["apps"][0]["url"]
            == f"http://localhost:{preview_port}/demo-app/"
        )

        # 3. GitHub Codespaces forwarded host
        st_cs, _, body_cs = _request(
            host,
            port,
            "GET",
            "/api/apps",
            headers={"X-Forwarded-Host": f"my-space-{port}.app.github.dev"},
        )
        assert st_cs == 200
        assert (
            json.loads(body_cs)["apps"][0]["url"]
            == f"https://my-space-{preview_port}.app.github.dev/demo-app/"
        )

        # 4. Untrusted Host -> url: None (no open redirect)
        st_evil, _, body_evil = _request(
            host, port, "GET", "/api/apps", headers={"Host": "evil.example"}
        )
        assert st_evil == 200
        evil_app = json.loads(body_evil)["apps"][0]
        assert evil_app["url"] is None
        assert evil_app["url_reason"]

        # 5. Spoofed X-Forwarded-Host -> url: None
        st_spoof, _, body_spoof = _request(
            host,
            port,
            "GET",
            "/api/apps",
            headers={"X-Forwarded-Host": "evil.example"},
        )
        assert st_spoof == 200
        assert json.loads(body_spoof)["apps"][0]["url"] is None

        # 6. Mismatched Codespaces port -> url: None
        st_bad_port, _, body_bad_port = _request(
            host,
            port,
            "GET",
            "/api/apps",
            headers={"X-Forwarded-Host": "my-space-9999.app.github.dev"},
        )
        assert st_bad_port == 200
        assert json.loads(body_bad_port)["apps"][0]["url"] is None


def test_preview_disabled_and_occupied_port_degrade_gracefully(tmp_path: Path) -> None:
    repo = _create_fake_repo(tmp_path)
    (repo / "apps" / "demo-app" / "index.html").write_text(
        "<!doctype html><h1>Demo</h1>", encoding="utf-8"
    )

    # 1. Explicitly disabled via preview_port=None
    with _running_server(repo, agy_cmd=_fake_agy_cmd(), preview_port=None) as (
        host,
        port,
    ):
        st, _, body = _request(host, port, "GET", "/api/apps")
        assert st == 200
        data = json.loads(body)
        assert data["preview_enabled"] is False
        assert data["preview_port"] is None
        assert data["apps"][0]["slug"] == "demo-app"
        assert data["apps"][0]["url"] is None

    # 2. Occupied port must not crash main panel; preview_enabled becomes False
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    occupied_port = blocker.getsockname()[1]
    try:
        with _running_server(
            repo, agy_cmd=_fake_agy_cmd(), preview_port=occupied_port
        ) as (host, port):
            st, _, body = _request(host, port, "GET", "/api/apps")
            assert st == 200
            data = json.loads(body)
            assert data["preview_enabled"] is False
            assert data["preview_port"] is None
            assert data["preview_note"]
    finally:
        blocker.close()
