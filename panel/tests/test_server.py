from __future__ import annotations

import http.client
import importlib.util
import json
import os
import stat
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pytest

SERVER_MODULE_PATH = Path(__file__).resolve().parents[1] / "server.py"
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"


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
) -> Iterator[tuple[str, int]]:
    server = panel_server.create_server(
        host="127.0.0.1",
        port=0,
        repo_root=repo_root,
        static_dir=STATIC_DIR,
        verify_timeout=verify_timeout,
        max_output_chars=max_output_chars,
        quiet=True,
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
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request(method, path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, body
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
