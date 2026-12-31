#!/usr/bin/env python3
"""Operational web panel backend for lab-harness (Python stdlib only)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import mimetypes
import os
import queue
import re
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse


def _import_sibling(module_basename: str, fallback_module_name: str):
    """Import a sibling panel module reliably under CLI, package, or importlib loading."""
    try:
        return __import__(f"panel.{module_basename}", fromlist=[module_basename])
    except ImportError:
        pass
    try:
        return __import__(module_basename)
    except ImportError:
        pass

    existing = sys.modules.get(fallback_module_name)
    if existing is not None:
        return existing
    mod_path = Path(__file__).resolve().parent / f"{module_basename}.py"
    spec = importlib.util.spec_from_file_location(fallback_module_name, mod_path)
    if spec is None or spec.loader is None:  # pragma: no cover
        raise ImportError(f"Cannot load {mod_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[fallback_module_name] = mod
    spec.loader.exec_module(mod)
    return mod


_bridge_mod = _import_sibling("agent_bridge", "harness_panel_agent_bridge")
AgentBridge = _bridge_mod.AgentBridge
AgentBridgeError = _bridge_mod.AgentBridgeError
DEFAULT_HEARTBEAT_SECONDS = _bridge_mod.DEFAULT_HEARTBEAT_SECONDS
MAX_CHAT_BODY_BYTES = _bridge_mod.MAX_CHAT_BODY_BYTES

_preview_mod = _import_sibling("preview_server", "harness_panel_preview_server")
DEFAULT_PREVIEW_PORT = _preview_mod.DEFAULT_PREVIEW_PORT
PreviewServerController = _preview_mod.PreviewServerController
list_previewable_apps = _preview_mod.list_previewable_apps

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "manifest-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'"
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_VERIFY_TIMEOUT = 60
DEFAULT_MAX_OUTPUT_CHARS = 65_536
DEFAULT_MAX_DOC_BYTES = 512 * 1024

ALLOWED_DOC_EXTENSIONS = frozenset({".md", ".json"})
ALLOWED_EXACT_DOCS = frozenset(
    {
        "AGENTS.md",
        "README.md",
        "GLOSSARY.md",
        "panel/README.md",
    }
)

SENSITIVE_PATH_PATTERNS = (
    re.compile(r"(^|/)\.git(/|$)", re.IGNORECASE),
    re.compile(r"(^|/)\.env($|\.)", re.IGNORECASE),
    re.compile(r"(^|/)\.git-credentials$", re.IGNORECASE),
    re.compile(r"oauth-token", re.IGNORECASE),
    re.compile(r"(^|/)id_rsa(\.|$)", re.IGNORECASE),
    re.compile(r"(^|/)id_ed25519(\.|$)", re.IGNORECASE),
    re.compile(r"\.(pem|key|p12|pfx|jks)$", re.IGNORECASE),
    re.compile(r"(^|/)settings\.json($|\.)", re.IGNORECASE),
    re.compile(r"(^|/)[^/]*settings[^/]*\.backup\.json$", re.IGNORECASE),
)

STATIC_MIME_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/manifest+json; charset=utf-8",
    ".svg": "image/svg+xml",
}


class PanelRequestError(Exception):
    """HTTP error raised when a request violates validation or security policy."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _unquote_yaml_scalar(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1].strip()
    return text


def parse_skill_markdown(skill_file: Path) -> dict[str, Any]:
    """Parse name, first description line, and manual-only flag from SKILL.md."""
    raw = skill_file.read_text(encoding="utf-8", errors="replace")
    fallback_name = skill_file.parent.name
    name = fallback_name
    description = ""
    manual_only = False

    fm_match = re.match(r"^---\r?\n(.*?)\r?\n---(?:\r?\n|$)", raw, re.DOTALL)
    if fm_match:
        fm_lines = fm_match.group(1).splitlines()
        idx = 0
        while idx < len(fm_lines):
            line = fm_lines[idx]
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                idx += 1
                continue

            if stripped.startswith("name:"):
                parsed_name = _unquote_yaml_scalar(stripped[len("name:") :])
                if parsed_name:
                    name = parsed_name
                idx += 1
                continue

            if stripped.startswith("disable-model-invocation:"):
                flag_val = _unquote_yaml_scalar(
                    stripped[len("disable-model-invocation:") :]
                ).lower()
                manual_only = flag_val == "true"
                idx += 1
                continue

            if stripped.startswith("description:"):
                rest = stripped[len("description:") :].strip()
                if rest in (">", ">-", ">+", "|", "|-", "|+"):
                    block_lines: list[str] = []
                    idx += 1
                    while idx < len(fm_lines):
                        next_line = fm_lines[idx]
                        if next_line.startswith((" ", "\t")):
                            content_line = next_line.strip()
                            if content_line:
                                block_lines.append(content_line)
                            idx += 1
                        elif next_line.strip() == "":
                            idx += 1
                        else:
                            break
                    if block_lines:
                        description = block_lines[0]
                    continue
                description = _unquote_yaml_scalar(rest)
                idx += 1
                continue

            idx += 1

    if not description:
        body = raw[fm_match.end() :] if fm_match else raw
        for line in body.splitlines():
            clean = line.strip().lstrip("#").strip()
            if clean:
                description = clean
                break

    first_line = description.splitlines()[0].strip() if description else ""
    return {
        "name": name,
        "description": first_line,
        "manual_only": manual_only,
    }


def is_sensitive_relative_path(rel_posix: str) -> bool:
    """Return True if a relative POSIX path matches blocked sensitive patterns."""
    normalized = rel_posix.lstrip("/")
    return any(pattern.search(normalized) for pattern in SENSITIVE_PATH_PATTERNS)


def is_allowed_doc_relative_path(rel_posix: str) -> bool:
    """Return True if a normalized relative POSIX path is in the doc allowlist."""
    if is_sensitive_relative_path(rel_posix):
        return False
    suffix = Path(rel_posix).suffix.lower()
    if suffix not in ALLOWED_DOC_EXTENSIONS:
        return False
    if rel_posix in ALLOWED_EXACT_DOCS:
        return True
    if rel_posix.startswith("docs/") and len(rel_posix) > len("docs/"):
        return True
    return False


def validate_origin_header(
    origin: str | None,
    host: str | None,
    forwarded_host: str | None = None,
) -> bool:
    """Validate Origin header when present against request Host / X-Forwarded-Host."""
    if origin is None or origin.strip() == "":
        return True

    parsed = urlparse(origin.strip())
    if parsed.scheme not in ("http", "https"):
        return False
    if not parsed.netloc:
        return False
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        return False

    allowed_hosts: set[str] = set()
    if host:
        allowed_hosts.add(host.strip().lower())
    if forwarded_host:
        first_forwarded = forwarded_host.split(",")[0].strip().lower()
        if first_forwarded:
            allowed_hosts.add(first_forwarded)

    if not allowed_hosts:
        return False

    return parsed.netloc.lower() in allowed_hosts


class HarnessPanelService:
    """Core read/verify operations scoped to a single repository root."""

    def __init__(
        self,
        repo_root: Path,
        static_dir: Path | None = None,
        verify_timeout: float = DEFAULT_VERIFY_TIMEOUT,
        max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS,
        max_doc_bytes: int = DEFAULT_MAX_DOC_BYTES,
        agy_cmd: list[str] | tuple[str, ...] | None = None,
        heartbeat_interval: float = DEFAULT_HEARTBEAT_SECONDS,
        preview_port: int | None = None,
        quiet: bool = False,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self.static_dir = (
            static_dir.resolve()
            if static_dir is not None
            else (Path(__file__).resolve().parent / "static").resolve()
        )
        self.verify_timeout = verify_timeout
        self.max_output_chars = max_output_chars
        self.max_doc_bytes = max_doc_bytes
        self.panel_port: int = DEFAULT_PORT
        self._verify_lock = threading.Lock()
        self.bridge = AgentBridge(
            repo_root=self.repo_root,
            list_skills_fn=self.list_skills,
            agy_cmd=agy_cmd,
            heartbeat_interval=heartbeat_interval,
        )
        self.preview = PreviewServerController(
            repo_root=self.repo_root,
            preview_port=preview_port,
            quiet=quiet,
        )

    def close(self) -> None:
        self.bridge.close()
        self.preview.close()

    def _run_git(self, args: list[str], timeout: float = 5.0) -> tuple[int, str]:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(self.repo_root),
                shell=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                timeout=timeout,
                check=False,
            )
            return proc.returncode, proc.stdout
        except (OSError, subprocess.SubprocessError) as exc:
            return 1, f"git unavailable: {exc}"

    def list_apps(self) -> list[str]:
        apps_dir = self.repo_root / "apps"
        if not apps_dir.is_dir():
            return []
        apps: list[str] = []
        for entry in sorted(apps_dir.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir():
                continue
            if entry.name.startswith(".") or entry.name == "__pycache__":
                continue
            apps.append(entry.name)
        return apps

    def list_skills(self) -> list[dict[str, Any]]:
        skills_dir = self.repo_root / ".agents" / "skills"
        if not skills_dir.is_dir():
            return []
        skills: list[dict[str, Any]] = []
        for entry in sorted(skills_dir.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            skill_file = entry / "SKILL.md"
            if not skill_file.is_file():
                continue
            resolved = skill_file.resolve()
            if not resolved.is_relative_to(self.repo_root):
                continue
            parsed = parse_skill_markdown(resolved)
            parsed["path"] = resolved.relative_to(self.repo_root).as_posix()
            skills.append(parsed)
        return skills

    def get_apps(
        self,
        host_header: str | None = None,
        forwarded_host_header: str | None = None,
    ) -> dict[str, Any]:
        apps = list_previewable_apps(
            self.repo_root,
            preview_enabled=bool(self.preview.enabled),
            preview_port=self.preview.port,
            panel_port=self.panel_port,
            host_header=host_header,
            forwarded_host_header=forwarded_host_header,
        )
        return {
            "preview_enabled": bool(self.preview.enabled),
            "preview_port": self.preview.port,
            "preview_note": self.preview.error,
            "apps": apps,
        }

    def get_status(
        self,
        host_header: str | None = None,
        forwarded_host_header: str | None = None,
    ) -> dict[str, Any]:
        rc_branch, out_branch = self._run_git(["branch", "--show-current"])
        branch = out_branch.strip() if rc_branch == 0 else ""
        if not branch:
            rc_rev, out_rev = self._run_git(["rev-parse", "--abbrev-ref", "HEAD"])
            branch = out_rev.strip() if rc_rev == 0 else "unknown"

        rc_status, out_status = self._run_git(["status", "-sb"])
        git_status_text = out_status.rstrip("\r\n")
        git_status_lines = git_status_text.splitlines() if git_status_text else []

        rc_log, out_log = self._run_git(["log", "-n", "5", "--oneline"])
        commits: list[dict[str, str]] = []
        if rc_log == 0:
            for line in out_log.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                parts = stripped.split(" ", 1)
                commits.append(
                    {
                        "hash": parts[0],
                        "message": parts[1] if len(parts) > 1 else "",
                        "line": stripped,
                    }
                )

        apps_payload = self.get_apps(
            host_header=host_header,
            forwarded_host_header=forwarded_host_header,
        )
        return {
            "repo": self.repo_root.name,
            "branch": branch,
            "git_status": git_status_text,
            "git_status_ok": rc_status == 0,
            "git_status_lines": git_status_lines,
            "commits": commits,
            "apps": self.list_apps(),
            "preview_enabled": apps_payload["preview_enabled"],
            "preview_port": apps_payload["preview_port"],
            "preview_note": apps_payload["preview_note"],
            "preview_apps": apps_payload["apps"],
            "skills": self.list_skills(),
        }

    def list_docs(self) -> list[dict[str, Any]]:
        found: dict[str, Path] = {}

        for rel in sorted(ALLOWED_EXACT_DOCS):
            candidate = (self.repo_root / rel).resolve()
            if not candidate.is_file() or not candidate.is_relative_to(self.repo_root):
                continue
            resolved_rel = candidate.relative_to(self.repo_root).as_posix()
            if is_allowed_doc_relative_path(resolved_rel):
                found[resolved_rel] = candidate

        docs_dir = self.repo_root / "docs"
        if docs_dir.is_dir():
            for path in sorted(docs_dir.rglob("*")):
                if not path.is_file():
                    continue
                resolved = path.resolve()
                if not resolved.is_relative_to(self.repo_root):
                    continue
                resolved_rel = resolved.relative_to(self.repo_root).as_posix()
                if is_allowed_doc_relative_path(resolved_rel):
                    found[resolved_rel] = resolved

        items: list[dict[str, Any]] = []
        for rel_path in sorted(found):
            target = found[rel_path]
            items.append(
                {
                    "path": rel_path,
                    "kind": target.suffix.lstrip(".").lower(),
                    "size": target.stat().st_size,
                }
            )
        return items

    def resolve_allowed_doc(self, raw_path: str) -> tuple[str, Path]:
        if not raw_path or not raw_path.strip():
            raise PanelRequestError(HTTPStatus.BAD_REQUEST, "Parametro 'path' obrigatorio.")

        cleaned = raw_path.strip()
        if "\x00" in cleaned or "\\" in cleaned:
            raise PanelRequestError(HTTPStatus.BAD_REQUEST, "Caminho invalido.")

        if cleaned.startswith("/"):
            raise PanelRequestError(HTTPStatus.FORBIDDEN, "Caminho absoluto nao permitido.")

        raw_parts = [part for part in cleaned.split("/") if part not in ("", ".")]
        if not raw_parts or any(part == ".." for part in raw_parts):
            raise PanelRequestError(HTTPStatus.FORBIDDEN, "Path traversal bloqueado.")

        requested_rel = "/".join(raw_parts)
        if is_sensitive_relative_path(requested_rel):
            raise PanelRequestError(HTTPStatus.FORBIDDEN, "Arquivo sensivel bloqueado.")

        if not is_allowed_doc_relative_path(requested_rel):
            raise PanelRequestError(
                HTTPStatus.FORBIDDEN,
                "Acesso permitido apenas a arquivos .md/.json na allowlist do repositorio.",
            )

        candidate = (self.repo_root / requested_rel).resolve()
        if not candidate.is_relative_to(self.repo_root):
            raise PanelRequestError(HTTPStatus.FORBIDDEN, "Caminho fora da raiz do repositorio.")

        resolved_rel = candidate.relative_to(self.repo_root).as_posix()
        if not is_allowed_doc_relative_path(resolved_rel):
            raise PanelRequestError(HTTPStatus.FORBIDDEN, "Destino resolvido fora da allowlist.")

        if not candidate.is_file():
            raise PanelRequestError(HTTPStatus.NOT_FOUND, "Documento nao encontrado.")

        return resolved_rel, candidate

    def read_doc(self, raw_path: str) -> dict[str, Any]:
        rel_path, target = self.resolve_allowed_doc(raw_path)
        size = target.stat().st_size
        if size > self.max_doc_bytes:
            raise PanelRequestError(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                f"Arquivo excede o limite de {self.max_doc_bytes} bytes.",
            )
        content = target.read_text(encoding="utf-8", errors="replace")
        return {
            "path": rel_path,
            "kind": target.suffix.lstrip(".").lower(),
            "size": size,
            "content": content,
        }

    def run_verify(self) -> dict[str, Any]:
        if not self._verify_lock.acquire(blocking=False):
            raise PanelRequestError(
                HTTPStatus.CONFLICT,
                "Ja existe uma execucao de ./scripts/verify.sh em andamento.",
            )

        started = time.monotonic()
        try:
            verify_script = (self.repo_root / "scripts" / "verify.sh").resolve()
            if not verify_script.is_relative_to(self.repo_root) or not verify_script.is_file():
                raise PanelRequestError(
                    HTTPStatus.NOT_FOUND,
                    "Script ./scripts/verify.sh nao encontrado.",
                )

            timed_out = False
            try:
                proc = subprocess.run(
                    ["./scripts/verify.sh"],
                    cwd=str(self.repo_root),
                    shell=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    errors="replace",
                    timeout=self.verify_timeout,
                    check=False,
                )
                exit_code = proc.returncode
                raw_output = proc.stdout or ""
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                exit_code = 124
                partial = exc.output or ""
                if isinstance(partial, bytes):
                    partial = partial.decode("utf-8", errors="replace")
                raw_output = (
                    f"{partial}\n[TIMEOUT] ./scripts/verify.sh excedeu "
                    f"{self.verify_timeout}s e foi encerrado."
                ).lstrip("\n")

            duration_s = round(time.monotonic() - started, 3)
            truncated = False
            output = raw_output
            if len(output) > self.max_output_chars:
                truncated = True
                notice = (
                    f"\n\n... [saida truncada em {self.max_output_chars} caracteres; "
                    f"total original: {len(raw_output)}] ..."
                )
                keep = max(0, self.max_output_chars - len(notice))
                output = output[:keep] + notice

            return {
                "ok": exit_code == 0 and not timed_out,
                "exit_code": exit_code,
                "duration_s": duration_s,
                "output": output,
                "truncated": truncated,
                "timed_out": timed_out,
            }
        finally:
            self._verify_lock.release()


def create_handler_class(service: HarnessPanelService, quiet: bool = False):
    """Build a request handler class bound to a specific HarnessPanelService."""

    class HarnessPanelHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            if not quiet:
                super().log_message(format, *args)

        def _send_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)

        def _send_common_headers(self, content_type: str, length: int) -> None:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self.send_response(status)
            self._send_common_headers("application/json; charset=utf-8", len(body))
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, status: int, content_type: str, data: bytes) -> None:
            self.send_response(status)
            self._send_common_headers(content_type, len(data))
            self.end_headers()
            self.wfile.write(data)

        def _check_csrf_and_origin(self) -> bool:
            if self.headers.get("X-Harness-UI") != "1":
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": "Header obrigatorio 'X-Harness-UI: 1' ausente ou invalido."},
                )
                return False

            origin = self.headers.get("Origin")
            host = self.headers.get("Host")
            forwarded_host = self.headers.get("X-Forwarded-Host")
            if not validate_origin_header(origin, host, forwarded_host):
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": "Header 'Origin' nao permitido para este servidor."},
                )
                return False
            return True

        def _read_bounded_body(self, max_bytes: int) -> bytes:
            raw_len = self.headers.get("Content-Length")
            if raw_len is None or raw_len.strip() == "":
                return b""
            try:
                content_len = int(raw_len.strip())
            except ValueError as exc:
                raise PanelRequestError(
                    HTTPStatus.BAD_REQUEST, "Header Content-Length invalido."
                ) from exc
            if content_len < 0:
                raise PanelRequestError(
                    HTTPStatus.BAD_REQUEST, "Header Content-Length negativo."
                )
            if content_len > max_bytes:
                raise PanelRequestError(
                    HTTPStatus.BAD_REQUEST,
                    f"Payload excede o limite de {max_bytes} bytes.",
                )
            if content_len == 0:
                return b""
            return self.rfile.read(content_len)

        def _handle_chat_stream(self, query: dict[str, list[str]]) -> None:
            last_event_id: int | None = None
            raw_last_id = self.headers.get("Last-Event-ID")
            if not raw_last_id and query.get("last_event_id"):
                raw_last_id = query["last_event_id"][0]
            if raw_last_id:
                try:
                    last_event_id = int(raw_last_id.strip())
                except ValueError:
                    last_event_id = None

            sub_queue, replay = service.bridge.subscribe(last_event_id=last_event_id)
            self.close_connection = True
            try:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self._send_security_headers()
                self.end_headers()

                def _write_sse_item(seq: int, ev_name: str, payload: dict[str, Any]) -> None:
                    encoded = json.dumps(payload, ensure_ascii=False)
                    frame = f"id: {seq}\nevent: {ev_name}\ndata: {encoded}\n\n"
                    self.wfile.write(frame.encode("utf-8"))
                    self.wfile.flush()

                for seq, ev_name, payload in replay:
                    _write_sse_item(seq, ev_name, payload)

                while True:
                    try:
                        item = sub_queue.get(timeout=service.bridge.heartbeat_interval)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        continue

                    if item is None:
                        break
                    seq, ev_name, payload = item
                    _write_sse_item(seq, ev_name, payload)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                service.bridge.unsubscribe(sub_queue)

        def _serve_static(self, raw_rel_path: str) -> None:
            rel = raw_rel_path.lstrip("/")
            if rel == "":
                rel = "index.html"
            elif rel.startswith("static/"):
                rel = rel[len("static/") :]

            if "\x00" in rel or "\\" in rel or ".." in rel.split("/"):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Caminho estatico invalido."})
                return

            candidate = (service.static_dir / rel).resolve()
            if not candidate.is_relative_to(service.static_dir) or not candidate.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Recurso nao encontrado."})
                return

            suffix = candidate.suffix.lower()
            if candidate.name == "manifest.json":
                mime = "application/manifest+json; charset=utf-8"
            else:
                mime = STATIC_MIME_OVERRIDES.get(suffix)
            if mime is None:
                guessed, _ = mimetypes.guess_type(str(candidate))
                mime = guessed or "application/octet-stream"

            self._send_bytes(HTTPStatus.OK, mime, candidate.read_bytes())

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            route = parsed.path

            try:
                if route == "/api/status":
                    self._send_json(
                        HTTPStatus.OK,
                        service.get_status(
                            host_header=self.headers.get("Host"),
                            forwarded_host_header=self.headers.get("X-Forwarded-Host"),
                        ),
                    )
                    return

                if route == "/api/apps":
                    self._send_json(
                        HTTPStatus.OK,
                        service.get_apps(
                            host_header=self.headers.get("Host"),
                            forwarded_host_header=self.headers.get("X-Forwarded-Host"),
                        ),
                    )
                    return

                if route == "/api/docs":
                    self._send_json(HTTPStatus.OK, {"docs": service.list_docs()})
                    return

                if route == "/api/doc":
                    query = parse_qs(parsed.query, keep_blank_values=True)
                    raw_values = query.get("path", [])
                    raw_doc_path = unquote(raw_values[0]) if raw_values else ""
                    self._send_json(HTTPStatus.OK, service.read_doc(raw_doc_path))
                    return

                if route == "/api/chat/state":
                    self._send_json(HTTPStatus.OK, service.bridge.get_state())
                    return

                if route == "/api/chat/stream":
                    query = parse_qs(parsed.query, keep_blank_values=True)
                    self._handle_chat_stream(query)
                    return

                if route.startswith("/api/"):
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint nao encontrado."})
                    return

                self._serve_static(route)
            except PanelRequestError as exc:
                self._send_json(exc.status, {"error": exc.message})
            except AgentBridgeError as exc:
                self._send_json(exc.status, {"error": exc.message})
            except Exception as exc:  # pragma: no cover - defensive fallback
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": f"Erro interno: {exc}"},
                )

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            route = parsed.path

            if route not in ("/api/verify", "/api/chat/send", "/api/chat/stop"):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint nao encontrado."})
                return

            if not self._check_csrf_and_origin():
                return

            try:
                if route == "/api/verify":
                    self._drain_optional_body(64 * 1024)
                    result = service.run_verify()
                    self._send_json(HTTPStatus.OK, result)
                    return

                if route == "/api/chat/send":
                    raw_body = self._read_bounded_body(MAX_CHAT_BODY_BYTES)
                    if not raw_body:
                        raise PanelRequestError(
                            HTTPStatus.BAD_REQUEST, "Corpo JSON obrigatorio."
                        )
                    try:
                        payload = json.loads(raw_body.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise PanelRequestError(
                            HTTPStatus.BAD_REQUEST, "JSON invalido no corpo da requisicao."
                        ) from exc
                    if not isinstance(payload, dict):
                        raise PanelRequestError(
                            HTTPStatus.BAD_REQUEST, "Payload deve ser um objeto JSON."
                        )
                    message = payload.get("message")
                    conv_id = payload.get("conversation_id")
                    started = service.bridge.start_turn(message, conv_id)
                    self._send_json(HTTPStatus.ACCEPTED, started)
                    return

                if route == "/api/chat/stop":
                    self._drain_optional_body(4 * 1024)
                    stopped = service.bridge.stop_turn()
                    self._send_json(HTTPStatus.OK, stopped)
                    return
            except PanelRequestError as exc:
                self._send_json(exc.status, {"error": exc.message})
            except AgentBridgeError as exc:
                self._send_json(exc.status, {"error": exc.message})
            except Exception as exc:  # pragma: no cover - defensive fallback
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": f"Erro interno ao processar requisicao: {exc}"},
                )

        def _drain_optional_body(self, max_bytes: int) -> None:
            content_len = self.headers.get("Content-Length")
            if content_len:
                try:
                    to_read = int(content_len)
                    if to_read > 0:
                        self.rfile.read(min(to_read, max_bytes))
                except ValueError:
                    pass

    return HarnessPanelHandler


class HarnessHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that cleans up SSE subscribers and child processes on close."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        panel_service: HarnessPanelService,
    ) -> None:
        self.panel_service = panel_service
        super().__init__(server_address, handler_class)

    def shutdown(self) -> None:
        self.panel_service.close()
        super().shutdown()

    def server_close(self) -> None:
        self.panel_service.close()
        super().server_close()


def create_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    repo_root: Path | None = None,
    static_dir: Path | None = None,
    verify_timeout: float = DEFAULT_VERIFY_TIMEOUT,
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS,
    quiet: bool = False,
    agy_cmd: list[str] | tuple[str, ...] | None = None,
    heartbeat_interval: float = DEFAULT_HEARTBEAT_SECONDS,
    preview_port: int | None = DEFAULT_PREVIEW_PORT,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance."""
    resolved_root = (
        repo_root.resolve()
        if repo_root is not None
        else Path(__file__).resolve().parent.parent
    )
    service = HarnessPanelService(
        repo_root=resolved_root,
        static_dir=static_dir,
        verify_timeout=verify_timeout,
        max_output_chars=max_output_chars,
        agy_cmd=agy_cmd,
        heartbeat_interval=heartbeat_interval,
        preview_port=preview_port,
        quiet=quiet,
    )
    handler_cls = create_handler_class(service, quiet=quiet)
    server = HarnessHTTPServer((host, port), handler_cls, panel_service=service)
    service.panel_port = int(server.server_address[1])
    return server


def _default_preview_port_from_env() -> int | None:
    raw = os.environ.get("HARNESS_PREVIEW_PORT", "").strip().lower()
    if not raw:
        return DEFAULT_PREVIEW_PORT
    if raw in ("none", "off", "false", "disabled", "-1"):
        return None
    try:
        parsed = int(raw)
        return parsed if parsed >= 0 else None
    except ValueError:
        return DEFAULT_PREVIEW_PORT


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Painel operacional local (mobile-first) do lab-harness."
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"Endereco de bind (padrao: {DEFAULT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Porta HTTP (padrao: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--preview-port",
        type=int,
        default=_default_preview_port_from_env(),
        help=(
            "Porta HTTP isolada (127.0.0.1) para preview read-only de apps/ "
            f"(padrao: {DEFAULT_PREVIEW_PORT} ou HARNESS_PREVIEW_PORT; use -1 para desativar)"
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    preview_port = (
        None
        if args.preview_port is not None and args.preview_port < 0
        else args.preview_port
    )
    server = create_server(
        host=args.host,
        port=args.port,
        preview_port=preview_port,
    )
    bound_host, bound_port = server.server_address[:2]
    print(f"lab-harness panel em http://{bound_host}:{bound_port}")
    preview = getattr(server, "panel_service").preview
    if preview.enabled and preview.port:
        print(f"lab-harness apps preview em http://127.0.0.1:{preview.port}/<slug>/")
    else:
        print("lab-harness apps preview desativado.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando painel...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
