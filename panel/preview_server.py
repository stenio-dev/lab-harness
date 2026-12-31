#!/usr/bin/env python3
"""Isolated read-only static preview HTTP server for generated apps in `apps/` (stdlib only)."""

from __future__ import annotations

import mimetypes
import re
import sys
import threading
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

DEFAULT_PREVIEW_PORT = 8080
PREVIEW_BIND_HOST = "127.0.0.1"

APP_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
CODESPACES_HOST_RE = re.compile(
    r"^([a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?)-(\d{1,5})\.app\.github\.dev$"
)
LOCAL_HOST_RE = re.compile(r"^(127\.0\.0\.1|localhost)(?::(\d{1,5}))?$")

SENSITIVE_PREVIEW_PATTERNS = (
    re.compile(r"^\.", re.IGNORECASE),
    re.compile(r"\.(pem|key|p12|pfx|jks|db|sqlite|sqlite3)$", re.IGNORECASE),
    re.compile(r"\.sqlite3?-(?:wal|shm|journal)$", re.IGNORECASE),
    re.compile(r"secret", re.IGNORECASE),
    re.compile(r"credentials", re.IGNORECASE),
)

PREVIEW_MIME_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".wasm": "application/wasm",
    ".webmanifest": "application/manifest+json; charset=utf-8",
}


def is_valid_app_slug(slug: str) -> bool:
    if not slug or slug in (".", "..", "__pycache__"):
        return False
    return bool(APP_SLUG_RE.match(slug))


def is_blocked_preview_segment(segment: str) -> bool:
    if not segment or segment in (".", ".."):
        return True
    if "\x00" in segment or "\\" in segment:
        return True
    return any(pattern.search(segment) for pattern in SENSITIVE_PREVIEW_PATTERNS)


def is_blocked_preview_path(segments: list[str]) -> bool:
    return any(is_blocked_preview_segment(seg) for seg in segments)


def derive_preview_url(
    slug: str,
    *,
    preview_enabled: bool,
    preview_port: int | None,
    panel_port: int,
    host_header: str | None,
    forwarded_host_header: str | None = None,
) -> tuple[str | None, str | None]:
    """Derive a safe same-user preview URL without allowing arbitrary host open redirects."""
    if not is_valid_app_slug(slug):
        return None, "Slug de app invalido."
    if not preview_enabled or not preview_port:
        return None, "Servidor de preview desativado."

    effective_host = ""
    if forwarded_host_header:
        effective_host = forwarded_host_header.split(",")[0].strip().lower()
    elif host_header:
        effective_host = host_header.strip().lower()

    if not effective_host:
        return None, "Host da requisicao ausente para gerar URL de preview."

    cs_match = CODESPACES_HOST_RE.match(effective_host)
    if cs_match:
        prefix, req_port_str = cs_match.group(1), cs_match.group(2)
        if int(req_port_str) == int(panel_port):
            return f"https://{prefix}-{preview_port}.app.github.dev/{slug}/", None
        return (
            None,
            "Porta do host encaminhado nao corresponde a porta do painel.",
        )

    local_match = LOCAL_HOST_RE.match(effective_host)
    if local_match:
        local_name = local_match.group(1)
        req_port_str = local_match.group(2)
        if req_port_str is None:
            if int(panel_port) == 80:
                return f"http://{local_name}:{preview_port}/{slug}/", None
            return (
                None,
                "Porta do host local nao corresponde a porta do painel.",
            )
        if int(req_port_str) == int(panel_port):
            return f"http://{local_name}:{preview_port}/{slug}/", None
        return (
            None,
            "Porta do host local nao corresponde a porta do painel.",
        )

    return None, "Host da requisicao nao confiavel para gerar URL de preview."


def list_previewable_apps(
    repo_root: Path,
    *,
    preview_enabled: bool,
    preview_port: int | None,
    panel_port: int,
    host_header: str | None,
    forwarded_host_header: str | None = None,
) -> list[dict[str, Any]]:
    """Return apps/<slug>/ entries that have a valid slug and index.html inside apps/."""
    apps_root = (repo_root / "apps").resolve()
    if not apps_root.is_dir() or not apps_root.is_relative_to(repo_root.resolve()):
        return []

    items: list[dict[str, Any]] = []
    for entry in sorted(apps_root.iterdir(), key=lambda p: p.name.lower()):
        slug = entry.name
        if not is_valid_app_slug(slug):
            continue
        try:
            resolved_dir = entry.resolve()
        except OSError:
            continue
        if not resolved_dir.is_dir() or not resolved_dir.is_relative_to(apps_root):
            continue

        index_file = resolved_dir / "index.html"
        try:
            resolved_index = index_file.resolve()
        except OSError:
            continue
        if (
            not resolved_index.is_file()
            or not resolved_index.is_relative_to(resolved_dir)
            or not resolved_index.is_relative_to(apps_root)
        ):
            continue

        try:
            mtime = max(resolved_dir.stat().st_mtime, resolved_index.stat().st_mtime)
        except OSError:
            mtime = 0.0
        updated_at = (
            datetime.fromtimestamp(mtime, tz=timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )

        url, url_reason = derive_preview_url(
            slug,
            preview_enabled=preview_enabled,
            preview_port=preview_port,
            panel_port=panel_port,
            host_header=host_header,
            forwarded_host_header=forwarded_host_header,
        )
        items.append(
            {
                "slug": slug,
                "url": url,
                "url_reason": url_reason,
                "updated_at": updated_at,
            }
        )

    return items


class PreviewHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _create_preview_handler(apps_root: Path, quiet: bool = False):
    resolved_apps_root = apps_root.resolve()

    class PreviewHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            if not quiet:
                super().log_message(format, *args)

        def _send_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")

        def _send_plain(
            self,
            status: int,
            text: str,
            *,
            head_only: bool = False,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            body = (text + "\n").encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._send_security_headers()
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _send_redirect(self, location: str, *, head_only: bool = False) -> None:
            self.send_response(HTTPStatus.MOVED_PERMANENTLY)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self._send_security_headers()
            self.end_headers()

        def _handle_read(self, *, head_only: bool) -> None:
            parsed = urlparse(self.path)
            raw_path = unquote(parsed.path)

            if "\x00" in raw_path or "\\" in raw_path:
                self._send_plain(
                    HTTPStatus.FORBIDDEN, "Caminho invalido.", head_only=head_only
                )
                return

            if raw_path in ("", "/"):
                self._send_plain(
                    HTTPStatus.NOT_FOUND,
                    "Informe um app em /<slug>/.",
                    head_only=head_only,
                )
                return

            stripped = raw_path.lstrip("/")
            raw_segments = stripped.split("/")
            has_trailing_slash = raw_path.endswith("/")
            if has_trailing_slash and raw_segments and raw_segments[-1] == "":
                raw_segments = raw_segments[:-1]

            if not raw_segments or any(seg == "" for seg in raw_segments):
                self._send_plain(
                    HTTPStatus.FORBIDDEN, "Caminho invalido.", head_only=head_only
                )
                return

            if any(seg in (".", "..") for seg in raw_segments):
                self._send_plain(
                    HTTPStatus.FORBIDDEN,
                    "Path traversal bloqueado.",
                    head_only=head_only,
                )
                return

            slug = raw_segments[0]
            if not is_valid_app_slug(slug):
                self._send_plain(
                    HTTPStatus.FORBIDDEN,
                    "Slug de app invalido.",
                    head_only=head_only,
                )
                return

            if not resolved_apps_root.is_dir():
                self._send_plain(
                    HTTPStatus.NOT_FOUND,
                    "Diretorio apps/ nao encontrado.",
                    head_only=head_only,
                )
                return

            app_dir_candidate = resolved_apps_root / slug
            try:
                resolved_app_dir = app_dir_candidate.resolve()
            except OSError:
                self._send_plain(
                    HTTPStatus.NOT_FOUND, "App nao encontrado.", head_only=head_only
                )
                return

            if not resolved_app_dir.is_relative_to(resolved_apps_root):
                self._send_plain(
                    HTTPStatus.FORBIDDEN,
                    "Acesso fora de apps/ bloqueado.",
                    head_only=head_only,
                )
                return

            if not resolved_app_dir.is_dir():
                self._send_plain(
                    HTTPStatus.NOT_FOUND, "App nao encontrado.", head_only=head_only
                )
                return

            # Redirect /<slug> -> /<slug>/ so relative ./assets paths work
            if len(raw_segments) == 1 and not has_trailing_slash:
                self._send_redirect(f"/{slug}/", head_only=head_only)
                return

            sub_segments = raw_segments[1:]
            if not sub_segments:
                sub_segments = ["index.html"]
            elif has_trailing_slash:
                # Never allow directory listing on nested folders
                self._send_plain(
                    HTTPStatus.FORBIDDEN,
                    "Listagem de diretorio bloqueada.",
                    head_only=head_only,
                )
                return

            if is_blocked_preview_path(sub_segments):
                self._send_plain(
                    HTTPStatus.FORBIDDEN,
                    "Arquivo sensivel ou oculto bloqueado.",
                    head_only=head_only,
                )
                return

            target_candidate = resolved_app_dir.joinpath(*sub_segments)
            try:
                resolved_target = target_candidate.resolve()
            except OSError:
                self._send_plain(
                    HTTPStatus.NOT_FOUND, "Arquivo nao encontrado.", head_only=head_only
                )
                return

            if (
                not resolved_target.is_relative_to(resolved_app_dir)
                or not resolved_target.is_relative_to(resolved_apps_root)
            ):
                self._send_plain(
                    HTTPStatus.FORBIDDEN,
                    "Symlink ou caminho fora do app bloqueado.",
                    head_only=head_only,
                )
                return

            rel_resolved_parts = list(resolved_target.relative_to(resolved_app_dir).parts)
            if is_blocked_preview_path(rel_resolved_parts):
                self._send_plain(
                    HTTPStatus.FORBIDDEN,
                    "Destino sensivel bloqueado.",
                    head_only=head_only,
                )
                return

            if resolved_target.is_dir():
                self._send_plain(
                    HTTPStatus.FORBIDDEN,
                    "Listagem de diretorio bloqueada.",
                    head_only=head_only,
                )
                return

            if not resolved_target.is_file():
                self._send_plain(
                    HTTPStatus.NOT_FOUND, "Arquivo nao encontrado.", head_only=head_only
                )
                return

            suffix = resolved_target.suffix.lower()
            mime = PREVIEW_MIME_OVERRIDES.get(suffix)
            if mime is None:
                guessed, _ = mimetypes.guess_type(str(resolved_target))
                mime = guessed or "application/octet-stream"

            data = resolved_target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self._send_security_headers()
            self.end_headers()
            if not head_only:
                self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            self._handle_read(head_only=False)

        def do_HEAD(self) -> None:  # noqa: N802
            self._handle_read(head_only=True)

        def _method_not_allowed(self) -> None:
            self._send_plain(
                HTTPStatus.METHOD_NOT_ALLOWED,
                "Metodo nao permitido no servidor de preview (somente GET/HEAD).",
                extra_headers={"Allow": "GET, HEAD"},
            )

        do_POST = _method_not_allowed  # noqa: N815
        do_PUT = _method_not_allowed  # noqa: N815
        do_DELETE = _method_not_allowed  # noqa: N815
        do_PATCH = _method_not_allowed  # noqa: N815
        do_OPTIONS = _method_not_allowed  # noqa: N815

    return PreviewHandler


class PreviewServerController:
    """Manages lifecycle of the isolated read-only preview server on a daemon thread."""

    def __init__(
        self,
        repo_root: Path,
        preview_port: int | None = DEFAULT_PREVIEW_PORT,
        quiet: bool = False,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self.apps_root = (self.repo_root / "apps").resolve()
        self.requested_port = preview_port
        self.quiet = quiet
        self.enabled = False
        self.port: int | None = None
        self.error: str | None = None

        self._lock = threading.Lock()
        self._server: PreviewHTTPServer | None = None
        self._thread: threading.Thread | None = None

        if preview_port is not None:
            self._start(preview_port)

    def _start(self, port: int) -> None:
        handler_cls = _create_preview_handler(self.apps_root, quiet=self.quiet)
        try:
            srv = PreviewHTTPServer((PREVIEW_BIND_HOST, int(port)), handler_cls)
        except OSError as exc:
            self.enabled = False
            self.port = None
            self.error = f"Nao foi possivel iniciar preview em {PREVIEW_BIND_HOST}:{port}: {exc}"
            if not self.quiet:
                print(f"[aviso] {self.error}", file=sys.stderr)
            return

        bound_port = int(srv.server_address[1])
        thread = threading.Thread(
            target=srv.serve_forever,
            name=f"apps-preview-{bound_port}",
            daemon=True,
        )
        thread.start()
        self._server = srv
        self._thread = thread
        self.enabled = True
        self.port = bound_port
        self.error = None

    def close(self) -> None:
        with self._lock:
            srv = self._server
            thread = self._thread
            self._server = None
            self._thread = None
            self.enabled = False

        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
