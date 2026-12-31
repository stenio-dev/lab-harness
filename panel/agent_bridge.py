#!/usr/bin/env python3
"""Subprocess bridge and NDJSON event normalizer for the official `agy` CLI (stdlib only)."""

from __future__ import annotations

import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

MAX_CHAT_BODY_BYTES = 16 * 1024
MAX_HISTORY_ITEMS = 40
MAX_MESSAGE_CHARS = 16_000
MAX_RECENT_ACTIVITIES = 8
MAX_ORBIT_NODES = 48
MAX_EVENT_BUFFER = 256
MAX_DIAGNOSTIC_LINES = 16
MAX_SUMMARY_CHARS = 96
DEFAULT_HEARTBEAT_SECONDS = 15.0
DEFAULT_STOP_TIMEOUT_SECONDS = 1.5

CONVERSATION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
SKILL_PATH_RE = re.compile(
    r"(?:^|[\\/])\.agents[\\/]skills[\\/]([A-Za-z0-9._-]+)[\\/]SKILL\.md(?:\b|$)",
    re.IGNORECASE,
)

SENSITIVE_FILE_PATTERNS = (
    re.compile(r"(^|[\\/])\.git([\\/]|$)", re.IGNORECASE),
    re.compile(r"(^|[\\/])\.env($|\.)", re.IGNORECASE),
    re.compile(r"(^|[\\/])\.git-credentials$", re.IGNORECASE),
    re.compile(r"oauth-token", re.IGNORECASE),
    re.compile(r"(^|[\\/])id_rsa(\.|$)", re.IGNORECASE),
    re.compile(r"(^|[\\/])id_ed25519(\.|$)", re.IGNORECASE),
    re.compile(r"\.(pem|key|p12|pfx|jks)\b", re.IGNORECASE),
    re.compile(r"(^|[\\/])settings\.json($|\.)", re.IGNORECASE),
    re.compile(r"(^|[\\/])[^\\/]*settings[^\\/]*\.backup\.json$", re.IGNORECASE),
)

SECRET_VALUE_PATTERNS = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{10,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{12,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{16,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}"),
    re.compile(
        r"\b(token|secret|password|passwd|api[_-]?key|access[_-]?key)\s*([=:])\s*([^\s\"'`,;]{3,})",
        re.IGNORECASE,
    ),
)

SUBAGENT_TOOLS = frozenset(
    {
        "invoke_subagent",
        "define_subagent",
        "browser_subagent",
        "manage_subagents",
    }
)

TOOL_KIND_MAP = {
    "read_file": ("read", "Lendo"),
    "view_file": ("read", "Lendo"),
    "read_resource": ("read", "Lendo"),
    "read_url_content": ("read", "Lendo URL"),
    "read_browser_page": ("read", "Lendo pagina"),
    "edit_file": ("edit", "Editando"),
    "replace_file_content": ("edit", "Editando"),
    "multi_replace_file_content": ("edit", "Editando"),
    "sed_file": ("edit", "Editando"),
    "notebook_edit": ("edit", "Editando"),
    "write_file": ("write", "Escrevendo"),
    "write_to_file": ("write", "Escrevendo"),
    "run_command": ("bash", "Executando"),
    "bash": ("bash", "Executando"),
    "send_command_input": ("bash", "Enviando entrada"),
    "command_status": ("bash", "Verificando comando"),
    "notebook_execution": ("bash", "Executando notebook"),
    "grep_search": ("grep", "Buscando"),
    "grep": ("grep", "Buscando"),
    "find_by_name": ("search", "Localizando"),
    "list_dir": ("search", "Listando"),
    "search_web": ("search", "Pesquisando"),
    "search": ("search", "Pesquisando"),
    "run_workflow": ("workflow", "Executando workflow"),
    "call_mcp_tool": ("mcp", "Chamando MCP"),
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def truncate_text(text: str, limit: int = MAX_SUMMARY_CHARS) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(clean) <= limit:
        return clean
    return clean[: max(1, limit - 1)].rstrip() + "…"


def redact_secrets(text: str) -> str:
    result = str(text or "")
    for pattern in SECRET_VALUE_PATTERNS:
        if pattern.groups >= 3:
            result = pattern.sub(r"\1\2[redigido]", result)
        else:
            result = pattern.sub("[redigido]", result)
    return result


def is_sensitive_reference(value: str) -> bool:
    return any(pattern.search(value) for pattern in SENSITIVE_FILE_PATTERNS)


def sanitize_path_label(raw_path: str, repo_root: Path) -> str:
    text = str(raw_path or "").strip()
    if not text:
        return ""
    if is_sensitive_reference(text):
        return "[arquivo sensivel]"

    repo_str = str(repo_root)
    if text.startswith(repo_str):
        rel = text[len(repo_str) :].lstrip("/\\")
        text = rel or repo_root.name

    text = text.replace("\\", "/")
    if is_sensitive_reference(text):
        return "[arquivo sensivel]"

    return truncate_text(redact_secrets(text), 56)


def sanitize_command_label(raw_cmd: str, repo_root: Path) -> str:
    text = redact_secrets(str(raw_cmd or "").strip())
    if not text:
        return ""
    repo_str = str(repo_root)
    text = text.replace(repo_str + "/", "").replace(repo_str, ".")
    tokens = text.split()
    safe_tokens: list[str] = []
    for tok in tokens:
        if is_sensitive_reference(tok):
            safe_tokens.append("[redigido]")
        else:
            safe_tokens.append(tok)
    return truncate_text(" ".join(safe_tokens), 54)


def sanitize_error_message(raw_message: str) -> str:
    text = str(raw_message or "").strip()
    if not text:
        return "Falha inesperada na execucao do agente."
    first_lines = [line.strip() for line in text.splitlines() if line.strip()]
    filtered = [
        line
        for line in first_lines
        if not line.startswith(("Traceback", "File \"", "| ", "Wraps:", "-- stack trace"))
    ]
    chosen = filtered[0] if filtered else first_lines[0]
    chosen = redact_secrets(chosen)
    if is_sensitive_reference(chosen):
        chosen = re.sub(
            r"[^\s\"']*(\.env(?:\.[^\s\"']*)?|\.pem|\.key|id_rsa|id_ed25519|settings\.json|oauth-token)[^\s\"']*",
            "[redigido]",
            chosen,
            flags=re.IGNORECASE,
        )
    return truncate_text(chosen, 220)


def map_step_state(raw_state: Any) -> str:
    state = str(raw_state or "").strip().upper()
    if state in ("DONE", "COMPLETED", "SUCCESS", "OK", "FINISHED"):
        return "done"
    if state in ("ERROR", "FAILED", "CANCELLED", "CANCELED", "TIMEOUT"):
        return "error"
    return "active"


def _extract_skill_slug_from_params(params: dict[str, Any]) -> str | None:
    for val in params.values():
        if isinstance(val, str):
            match = SKILL_PATH_RE.search(val)
            if match:
                return match.group(1)
    return None


def _pick_first_param(params: dict[str, Any], keys: tuple[str, ...]) -> str:
    lower_map = {str(k).lower(): v for k, v in params.items()}
    for key in keys:
        val = lower_map.get(key.lower())
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9._-]+", "-", value.lower()).strip("-")
    return slug[:48] or "node"


def normalize_agy_event(
    payload: dict[str, Any],
    *,
    repo_root: Path,
    known_skills: set[str],
    run_id: str,
) -> list[tuple[str, dict[str, Any]]]:
    """Normalize a single real `agy --output-format stream-json` NDJSON object."""
    events: list[tuple[str, dict[str, Any]]] = []
    ev_type = str(payload.get("event") or payload.get("type") or "").strip().lower()
    ts = utc_now_iso()

    if ev_type == "init":
        init_obj = payload.get("init") if isinstance(payload.get("init"), dict) else {}
        conv_id = payload.get("conversation_id") or init_obj.get("conversation_id")
        if conv_id:
            events.append(
                (
                    "_meta",
                    {"conversation_id": str(conv_id)},
                )
            )
        expanded = init_obj.get("expanded_commands")
        if isinstance(expanded, list):
            for cmd in expanded:
                if not isinstance(cmd, dict):
                    continue
                cmd_name = str(cmd.get("name") or "").strip()
                cmd_type = str(cmd.get("type") or "").strip().lower()
                if not cmd_name:
                    continue
                if cmd_type == "skill" or cmd_name in known_skills:
                    events.append(
                        (
                            "orbit",
                            {
                                "id": f"skill:{cmd_name}",
                                "kind": "skill",
                                "name": cmd_name,
                                "status": "active",
                                "summary": truncate_text(f"Consultando skill {cmd_name}"),
                                "ts": ts,
                                "run_id": run_id,
                            },
                        )
                    )
        return events

    if ev_type == "step_update":
        step = payload.get("step_update")
        if not isinstance(step, dict):
            return events

        conv_id = step.get("conversation_id") or payload.get("conversation_id")
        if conv_id:
            events.append(("_meta", {"conversation_id": str(conv_id)}))

        step_type = str(step.get("step_type") or "").strip().lower()
        step_state = map_step_state(step.get("state"))

        if isinstance(step.get("usage"), dict):
            events.append(("_meta", {"usage": step["usage"]}))

        if step_type == "agent_response":
            delta = step.get("text_delta")
            if isinstance(delta, str) and delta:
                events.append(
                    (
                        "text_delta",
                        {
                            "run_id": run_id,
                            "text": delta,
                        },
                    )
                )
            return events

        if step_type == "subagent":
            raw_name = (
                step.get("role")
                or step.get("subagent_name")
                or step.get("name")
                or "subagent"
            )
            name = truncate_text(redact_secrets(str(raw_name)), 40)
            detail = step.get("summary") or step.get("prompt") or ""
            summary = (
                truncate_text(f"{name}: {redact_secrets(str(detail))}")
                if detail
                else f"Subagente {name}"
            )
            events.append(
                (
                    "orbit",
                    {
                        "id": f"subagent:{_slugify(name)}",
                        "kind": "subagent",
                        "name": name,
                        "status": step_state,
                        "summary": summary,
                        "ts": ts,
                        "run_id": run_id,
                    },
                )
            )
            return events

        if step_type == "tool" or step.get("tool_name") or isinstance(step.get("tool_info"), dict):
            tool_info = step.get("tool_info") if isinstance(step.get("tool_info"), dict) else {}
            raw_tool_name = str(step.get("tool_name") or tool_info.get("name") or "tool").strip()
            params = tool_info.get("parameters")
            if not isinstance(params, dict):
                params = {}

            if tool_info.get("error"):
                step_state = "error"

            # 1. Detect skill SKILL.md consultation
            skill_slug = _extract_skill_slug_from_params(params)
            if skill_slug:
                events.append(
                    (
                        "orbit",
                        {
                            "id": f"skill:{skill_slug}",
                            "kind": "skill",
                            "name": skill_slug,
                            "status": step_state,
                            "summary": truncate_text(f"Consultando skill {skill_slug}"),
                            "ts": ts,
                            "run_id": run_id,
                        },
                    )
                )
                return events

            # 2. Detect subagent tool invocation
            if raw_tool_name in SUBAGENT_TOOLS:
                sub_name = _pick_first_param(params, ("Role", "Name", "TypeName")) or raw_tool_name
                sub_name = truncate_text(redact_secrets(sub_name), 40)
                sub_prompt = _pick_first_param(params, ("Prompt", "Task", "Description"))
                if sub_prompt:
                    summary = truncate_text(f"{sub_name}: {redact_secrets(sub_prompt)}")
                else:
                    summary = truncate_text(f"Acionando subagente {sub_name}")
                events.append(
                    (
                        "orbit",
                        {
                            "id": f"subagent:{_slugify(sub_name)}",
                            "kind": "subagent",
                            "name": sub_name,
                            "status": step_state,
                            "summary": summary,
                            "ts": ts,
                            "run_id": run_id,
                        },
                    )
                )
                return events

            # 3. Regular tool
            friendly_name, verb = TOOL_KIND_MAP.get(
                raw_tool_name,
                (_slugify(raw_tool_name), f"Usando {raw_tool_name}"),
            )

            summary = verb
            if friendly_name in ("read", "edit", "write"):
                target = _pick_first_param(
                    params,
                    ("Path", "TargetFile", "AbsolutePath", "file_path", "path", "Url", "Uri"),
                )
                safe_target = sanitize_path_label(target, repo_root)
                if safe_target:
                    summary = f"{verb} {safe_target}"
            elif friendly_name == "bash":
                cmd_val = _pick_first_param(params, ("CommandLine", "command", "cmd", "toolSummary"))
                safe_cmd = sanitize_command_label(cmd_val, repo_root)
                if safe_cmd:
                    summary = f"{verb} {safe_cmd}"
            elif friendly_name in ("grep", "search"):
                query_val = _pick_first_param(
                    params,
                    ("Query", "Pattern", "query", "SearchPath", "DirectoryPath", "Path"),
                )
                if query_val:
                    if "/" in query_val or "\\" in query_val:
                        safe_q = sanitize_path_label(query_val, repo_root)
                    else:
                        safe_q = truncate_text(redact_secrets(query_val), 48)
                    if safe_q:
                        summary = f"{verb} {safe_q}"
            elif friendly_name == "mcp":
                mcp_tool = _pick_first_param(params, ("ToolName", "ServerName", "name"))
                if mcp_tool:
                    summary = f"{verb} {truncate_text(redact_secrets(mcp_tool), 40)}"

            events.append(
                (
                    "orbit",
                    {
                        "id": f"tool:{friendly_name}",
                        "kind": "tool",
                        "name": friendly_name,
                        "status": step_state,
                        "summary": truncate_text(summary),
                        "ts": ts,
                        "run_id": run_id,
                    },
                )
            )
            return events

        return events

    if ev_type == "result":
        res = payload.get("result") if isinstance(payload.get("result"), dict) else payload
        conv_id = res.get("conversation_id") or payload.get("conversation_id")
        raw_status = str(res.get("status") or "SUCCESS").strip().upper()
        if raw_status in ("SUCCESS", "OK", "DONE"):
            norm_status = "ok"
        elif raw_status in ("CANCELLED", "CANCELED", "INTERRUPTED"):
            norm_status = "cancelled"
        else:
            norm_status = "error"

        duration_ms: int | None = None
        if isinstance(res.get("duration_seconds"), (int, float)):
            duration_ms = max(0, int(round(float(res["duration_seconds"]) * 1000)))
        elif isinstance(res.get("duration_ms"), (int, float)):
            duration_ms = max(0, int(round(float(res["duration_ms"]))))

        usage = _extract_usage(res.get("usage"))
        result_meta: dict[str, Any] = {
            "run_id": run_id,
            "conversation_id": str(conv_id) if conv_id else None,
            "status": norm_status,
            "duration_ms": duration_ms,
            "usage": usage,
            "response": res.get("response") if isinstance(res.get("response"), str) else None,
            "error": res.get("error") or res.get("finished_reason"),
        }
        events.append(("_result_raw", result_meta))
        return events

    if ev_type == "error":
        err_obj = payload.get("error")
        if isinstance(err_obj, dict):
            msg = err_obj.get("message") or str(err_obj)
        else:
            msg = payload.get("message") or err_obj or "Erro reportado pelo agy."
        events.append(
            (
                "error",
                {
                    "run_id": run_id,
                    "message": sanitize_error_message(str(msg)),
                },
            )
        )
        return events

    return events


def _extract_usage(raw_usage: Any) -> dict[str, int] | None:
    if not isinstance(raw_usage, dict):
        return None
    cleaned: dict[str, int] = {}
    for key in (
        "input_tokens",
        "output_tokens",
        "thinking_tokens",
        "cache_read_tokens",
        "total_tokens",
    ):
        val = raw_usage.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            cleaned[key] = int(val)
    return cleaned or None


def resolve_default_agy_cmd(explicit_cmd: list[str] | tuple[str, ...] | None = None) -> list[str]:
    if explicit_cmd is not None:
        return [str(part) for part in explicit_cmd]
    env_override = os.environ.get("HARNESS_AGY_CMD", "").strip()
    if env_override:
        parts = shlex.split(env_override)
        # Never allow --dangerously-skip-permissions via default bridge command
        filtered = [p for p in parts if p != "--dangerously-skip-permissions"]
        if filtered:
            return filtered
    return ["agy"]


def is_command_available(cmd: list[str]) -> bool:
    if not cmd:
        return False
    exe = cmd[0]
    if "/" in exe or "\\" in exe:
        return Path(exe).is_file()
    return shutil.which(exe) is not None


class AgentBridgeError(Exception):
    """Error raised by AgentBridge with an HTTP status code."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class AgentBridge:
    """Thread-safe bridge managing one-turn-at-a-time `agy` subprocesses and SSE fan-out."""

    def __init__(
        self,
        repo_root: Path,
        list_skills_fn: Callable[[], list[dict[str, Any]]],
        agy_cmd: list[str] | tuple[str, ...] | None = None,
        heartbeat_interval: float = DEFAULT_HEARTBEAT_SECONDS,
        stop_timeout: float = DEFAULT_STOP_TIMEOUT_SECONDS,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self._list_skills_fn = list_skills_fn
        self.agy_cmd = resolve_default_agy_cmd(agy_cmd)
        self.heartbeat_interval = max(0.05, float(heartbeat_interval))
        self.stop_timeout = max(0.2, float(stop_timeout))

        self._lock = threading.Lock()
        self._closed = False
        self._status = "idle"  # idle | running | stopping | error
        self._conversation_id: str | None = None
        self._active_run_id: str | None = None
        self._active_proc: subprocess.Popen[str] | None = None
        self._stop_requested_run_id: str | None = None
        self._last_error: str | None = None
        self._runner_thread: threading.Thread | None = None

        self._event_seq = 0
        self._event_buffer: deque[tuple[int, str, dict[str, Any]]] = deque(
            maxlen=MAX_EVENT_BUFFER
        )
        self._subscribers: set[queue.Queue[tuple[int, str, dict[str, Any]] | None]] = set()

        self._orbit_nodes: dict[str, dict[str, Any]] = {}
        self._history: list[dict[str, Any]] = []
        self._active_assistant_msg: dict[str, Any] | None = None

    def _get_workspace_skills(self) -> list[dict[str, Any]]:
        raw = self._list_skills_fn() or []
        skills: list[dict[str, Any]] = []
        for item in raw:
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            skills.append(
                {
                    "name": name,
                    "kind": "skill",
                    "manual_only": bool(item.get("manual_only", False)),
                    "description": str(item.get("description") or ""),
                    "path": str(item.get("path") or ""),
                }
            )
        return skills

    def get_state(self) -> dict[str, Any]:
        skills = self._get_workspace_skills()
        agy_avail = is_command_available(self.agy_cmd)
        with self._lock:
            history = [dict(msg) for msg in self._history]
            if self._active_assistant_msg is not None:
                history.append(dict(self._active_assistant_msg))
            orbit_nodes = [
                {
                    **node,
                    "recent": list(node.get("recent", [])),
                }
                for node in self._orbit_nodes.values()
            ]
            orbit_nodes.sort(key=lambda n: n.get("ts") or "", reverse=True)
            return {
                "status": self._status,
                "agy_available": agy_avail,
                "conversation_id": self._conversation_id,
                "run_id": self._active_run_id,
                "last_error": self._last_error,
                "skills": skills,
                "orbit_nodes": orbit_nodes,
                "history": history[-MAX_HISTORY_ITEMS:],
                "last_event_id": self._event_seq,
            }

    def _broadcast_locked(self, event_name: str, data: dict[str, Any]) -> int:
        self._event_seq += 1
        seq = self._event_seq
        item = (seq, event_name, data)
        self._event_buffer.append(item)
        stale: list[queue.Queue[tuple[int, str, dict[str, Any]] | None]] = []
        for sub in self._subscribers:
            try:
                sub.put_nowait(item)
            except queue.Full:
                stale.append(sub)
        for sub in stale:
            self._subscribers.discard(sub)
        return seq

    def _record_orbit_locked(self, orbit_event: dict[str, Any]) -> None:
        node_id = str(orbit_event["id"])
        existing = self._orbit_nodes.get(node_id)
        ts = str(orbit_event.get("ts") or utc_now_iso())
        summary = str(orbit_event.get("summary") or "")
        status = str(orbit_event.get("status") or "active")

        if existing is None:
            if len(self._orbit_nodes) >= MAX_ORBIT_NODES:
                oldest_key = min(
                    self._orbit_nodes,
                    key=lambda k: self._orbit_nodes[k].get("ts") or "",
                )
                self._orbit_nodes.pop(oldest_key, None)
            existing = {
                "id": node_id,
                "kind": orbit_event["kind"],
                "name": orbit_event["name"],
                "status": status,
                "summary": summary,
                "ts": ts,
                "count": 1,
                "recent": [],
            }
            self._orbit_nodes[node_id] = existing
        else:
            prev_status = existing.get("status")
            if status == "active" or (prev_status != "active" and status == "done"):
                existing["count"] = int(existing.get("count", 0)) + 1
            existing["status"] = status
            existing["summary"] = summary
            existing["ts"] = ts

        recent = existing.setdefault("recent", [])
        if summary:
            entry = {"summary": summary, "status": status, "ts": ts}
            if not recent or recent[0].get("summary") != summary or recent[0].get("status") != status:
                recent.insert(0, entry)
                del recent[MAX_RECENT_ACTIVITIES:]

    def _append_history_locked(self, message: dict[str, Any]) -> None:
        self._history.append(message)
        if len(self._history) > MAX_HISTORY_ITEMS:
            del self._history[: len(self._history) - MAX_HISTORY_ITEMS]

    def _session_payload_locked(self) -> dict[str, Any]:
        return {
            "status": self._status,
            "run_id": self._active_run_id,
            "conversation_id": self._conversation_id,
            "agy_available": is_command_available(self.agy_cmd),
        }

    def subscribe(
        self,
        last_event_id: int | None = None,
    ) -> tuple[
        queue.Queue[tuple[int, str, dict[str, Any]] | None],
        list[tuple[int, str, dict[str, Any]]],
    ]:
        sub_queue: queue.Queue[tuple[int, str, dict[str, Any]] | None] = queue.Queue(
            maxsize=512
        )
        replay: list[tuple[int, str, dict[str, Any]]] = []
        with self._lock:
            if self._closed:
                sub_queue.put_nowait(None)
                return sub_queue, replay

            self._subscribers.add(sub_queue)
            replayed_from_buffer = False
            if last_event_id is not None and self._event_buffer:
                oldest_seq = self._event_buffer[0][0]
                if last_event_id >= oldest_seq - 1:
                    replay = [item for item in self._event_buffer if item[0] > last_event_id]
                    replayed_from_buffer = True

            if not replayed_from_buffer:
                replay.append((self._event_seq, "session", self._session_payload_locked()))

        return sub_queue, replay

    def unsubscribe(
        self,
        sub_queue: queue.Queue[tuple[int, str, dict[str, Any]] | None],
    ) -> None:
        with self._lock:
            self._subscribers.discard(sub_queue)

    def start_turn(
        self,
        message: str,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        cleaned_msg = message.strip() if isinstance(message, str) else ""
        if not cleaned_msg:
            raise AgentBridgeError(400, "Campo 'message' e obrigatorio e nao pode ser vazio.")
        if len(cleaned_msg.encode("utf-8")) > MAX_CHAT_BODY_BYTES:
            raise AgentBridgeError(400, "Mensagem excede o limite de 16 KB.")

        target_conv_id: str | None = None
        if conversation_id is not None:
            if not isinstance(conversation_id, str):
                raise AgentBridgeError(400, "Campo 'conversation_id' deve ser string.")
            stripped_conv = conversation_id.strip()
            if stripped_conv:
                if not CONVERSATION_ID_RE.match(stripped_conv):
                    raise AgentBridgeError(400, "Campo 'conversation_id' possui formato invalido.")
                target_conv_id = stripped_conv

        if not is_command_available(self.agy_cmd):
            raise AgentBridgeError(
                503,
                "CLI 'agy' nao encontrado no ambiente. Verifique o bootstrap antes de enviar mensagens.",
            )

        skills = self._get_workspace_skills()
        known_skills = {s["name"] for s in skills}

        with self._lock:
            if self._closed:
                raise AgentBridgeError(503, "Servidor em encerramento.")
            if self._status in ("running", "stopping"):
                raise AgentBridgeError(
                    409,
                    "Ja existe um turno do agente em execucao. Aguarde ou clique em Parar.",
                )

            run_id = uuid.uuid4().hex[:12]
            if target_conv_id is None:
                # Fresh conversation requested only if explicitly "" was passed;
                # if omitted (None), continue current session conversation_id when available.
                effective_conv_id = self._conversation_id if conversation_id is None else None
                if conversation_id == "":
                    self._conversation_id = None
            else:
                effective_conv_id = target_conv_id
                self._conversation_id = target_conv_id

            self._status = "running"
            self._active_run_id = run_id
            self._stop_requested_run_id = None
            self._last_error = None
            ts = utc_now_iso()

            self._append_history_locked(
                {
                    "id": f"u-{run_id}",
                    "role": "user",
                    "text": cleaned_msg[:MAX_MESSAGE_CHARS],
                    "ts": ts,
                    "run_id": run_id,
                }
            )
            self._active_assistant_msg = {
                "id": f"a-{run_id}",
                "role": "assistant",
                "text": "",
                "ts": ts,
                "run_id": run_id,
                "status": "running",
            }
            self._broadcast_locked("session", self._session_payload_locked())

            thread = threading.Thread(
                target=self._run_turn_worker,
                args=(run_id, cleaned_msg, effective_conv_id, known_skills),
                name=f"agy-turn-{run_id}",
                daemon=True,
            )
            self._runner_thread = thread
            thread.start()

            return {
                "run_id": run_id,
                "conversation_id": effective_conv_id,
                "status": "running",
            }

    def _build_turn_cmd(self, message: str, conversation_id: str | None) -> list[str]:
        cmd = list(self.agy_cmd)
        # Never pass --dangerously-skip-permissions
        if message.startswith("-"):
            cmd.append(f"--print={message}")
        else:
            cmd.extend(["-p", message])
        cmd.extend(["--output-format", "stream-json"])
        if conversation_id:
            cmd.extend(["--resume", conversation_id])
        return cmd

    def _run_turn_worker(
        self,
        run_id: str,
        message: str,
        conversation_id: str | None,
        known_skills: set[str],
    ) -> None:
        started = time.monotonic()
        cmd = self._build_turn_cmd(message, conversation_id)
        emitted_text = False
        result_emitted = False
        active_orbit_ids_this_run: set[str] = set()
        last_usage: dict[str, int] | None = None
        diag_lines: deque[str] = deque(maxlen=MAX_DIAGNOSTIC_LINES)

        proc: subprocess.Popen[str] | None = None
        stderr_thread: threading.Thread | None = None

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.repo_root),
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            with self._lock:
                self._active_proc = proc
                stop_already_requested = self._stop_requested_run_id == run_id or self._closed

            if stop_already_requested:
                self._terminate_process(proc)

            def _drain_stderr(pipe: Any) -> None:
                try:
                    for raw_line in pipe:
                        cleaned = sanitize_error_message(raw_line)
                        if cleaned:
                            diag_lines.append(cleaned)
                except Exception:
                    pass

            if proc.stderr is not None:
                stderr_thread = threading.Thread(
                    target=_drain_stderr,
                    args=(proc.stderr,),
                    daemon=True,
                )
                stderr_thread.start()

            if proc.stdout is not None:
                for raw_line in proc.stdout:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        parsed = json.loads(line)
                    except json.JSONDecodeError:
                        cleaned = sanitize_error_message(line)
                        if cleaned:
                            diag_lines.append(cleaned)
                        continue

                    if not isinstance(parsed, dict):
                        continue

                    normalized = normalize_agy_event(
                        parsed,
                        repo_root=self.repo_root,
                        known_skills=known_skills,
                        run_id=run_id,
                    )

                    for ev_name, ev_data in normalized:
                        if ev_name == "_meta":
                            with self._lock:
                                if ev_data.get("conversation_id"):
                                    new_cid = str(ev_data["conversation_id"])
                                    if new_cid != self._conversation_id:
                                        self._conversation_id = new_cid
                                        self._broadcast_locked(
                                            "session", self._session_payload_locked()
                                        )
                                if isinstance(ev_data.get("usage"), dict):
                                    extracted = _extract_usage(ev_data["usage"])
                                    if extracted:
                                        last_usage = extracted
                            continue

                        if ev_name == "text_delta":
                            delta = str(ev_data.get("text") or "")
                            if delta:
                                emitted_text = True
                                with self._lock:
                                    if self._active_assistant_msg is not None:
                                        cur = self._active_assistant_msg["text"]
                                        if len(cur) < MAX_MESSAGE_CHARS:
                                            self._active_assistant_msg["text"] = (
                                                cur + delta
                                            )[:MAX_MESSAGE_CHARS]
                                    self._broadcast_locked("text_delta", ev_data)
                            continue

                        if ev_name == "orbit":
                            with self._lock:
                                self._record_orbit_locked(ev_data)
                                if ev_data.get("status") == "active":
                                    active_orbit_ids_this_run.add(str(ev_data["id"]))
                                else:
                                    active_orbit_ids_this_run.discard(str(ev_data["id"]))
                                self._broadcast_locked("orbit", ev_data)
                            continue

                        if ev_name == "error":
                            with self._lock:
                                self._last_error = str(ev_data.get("message") or "")
                                self._broadcast_locked("error", ev_data)
                            continue

                        if ev_name == "_result_raw":
                            result_emitted = True
                            fallback_resp = ev_data.get("response")
                            if not emitted_text and isinstance(fallback_resp, str) and fallback_resp:
                                emitted_text = True
                                with self._lock:
                                    if self._active_assistant_msg is not None:
                                        self._active_assistant_msg["text"] = fallback_resp[
                                            :MAX_MESSAGE_CHARS
                                        ]
                                    self._broadcast_locked(
                                        "text_delta",
                                        {"run_id": run_id, "text": fallback_resp},
                                    )

                            final_status = str(ev_data.get("status") or "ok")
                            duration_ms = ev_data.get("duration_ms")
                            if duration_ms is None:
                                duration_ms = int(round((time.monotonic() - started) * 1000))
                            usage = ev_data.get("usage") or last_usage

                            with self._lock:
                                if ev_data.get("conversation_id"):
                                    self._conversation_id = str(ev_data["conversation_id"])
                                if final_status == "error":
                                    err_msg = sanitize_error_message(
                                        str(ev_data.get("error") or "Erro retornado pelo agy.")
                                    )
                                    self._last_error = err_msg
                                    self._broadcast_locked(
                                        "error", {"run_id": run_id, "message": err_msg}
                                    )
                                self._finish_active_orbit_nodes_locked(
                                    active_orbit_ids_this_run,
                                    "error" if final_status == "error" else "done",
                                    run_id,
                                )
                                self._finalize_turn_locked(
                                    run_id=run_id,
                                    final_status=final_status,
                                    duration_ms=duration_ms,
                                    usage=usage,
                                )

            exit_code = proc.wait()
            if stderr_thread is not None:
                stderr_thread.join(timeout=1.0)

            if not result_emitted:
                duration_ms = int(round((time.monotonic() - started) * 1000))
                with self._lock:
                    was_stopped = self._stop_requested_run_id == run_id or self._closed
                    if was_stopped:
                        self._finish_active_orbit_nodes_locked(
                            active_orbit_ids_this_run, "done", run_id
                        )
                        self._finalize_turn_locked(
                            run_id=run_id,
                            final_status="cancelled",
                            duration_ms=duration_ms,
                            usage=last_usage,
                        )
                    elif exit_code == 0:
                        self._finish_active_orbit_nodes_locked(
                            active_orbit_ids_this_run, "done", run_id
                        )
                        self._finalize_turn_locked(
                            run_id=run_id,
                            final_status="ok",
                            duration_ms=duration_ms,
                            usage=last_usage,
                        )
                    else:
                        detail = diag_lines[-1] if diag_lines else ""
                        if detail:
                            err_msg = sanitize_error_message(
                                f"agy encerrou com codigo {exit_code}: {detail}"
                            )
                        else:
                            err_msg = f"agy encerrou inesperadamente (codigo {exit_code})."
                        self._last_error = err_msg
                        self._broadcast_locked(
                            "error", {"run_id": run_id, "message": err_msg}
                        )
                        self._finish_active_orbit_nodes_locked(
                            active_orbit_ids_this_run, "error", run_id
                        )
                        self._finalize_turn_locked(
                            run_id=run_id,
                            final_status="error",
                            duration_ms=duration_ms,
                            usage=last_usage,
                        )
        except Exception as exc:
            duration_ms = int(round((time.monotonic() - started) * 1000))
            err_msg = sanitize_error_message(f"Falha ao executar agy: {exc}")
            with self._lock:
                self._last_error = err_msg
                self._broadcast_locked("error", {"run_id": run_id, "message": err_msg})
                self._finish_active_orbit_nodes_locked(
                    active_orbit_ids_this_run, "error", run_id
                )
                self._finalize_turn_locked(
                    run_id=run_id,
                    final_status="error",
                    duration_ms=duration_ms,
                    usage=last_usage,
                )
        finally:
            if proc is not None:
                for pipe in (proc.stdout, proc.stderr):
                    if pipe is not None:
                        try:
                            pipe.close()
                        except Exception:
                            pass
            with self._lock:
                if self._active_proc is proc:
                    self._active_proc = None
                if self._active_run_id == run_id:
                    self._active_run_id = None
                    if self._status in ("running", "stopping"):
                        self._status = "idle"
                        self._broadcast_locked("session", self._session_payload_locked())

    def _finish_active_orbit_nodes_locked(
        self,
        orbit_ids: set[str],
        final_orbit_status: str,
        run_id: str,
    ) -> None:
        ts = utc_now_iso()
        for node_id in list(orbit_ids):
            node = self._orbit_nodes.get(node_id)
            if node and node.get("status") == "active":
                node["status"] = final_orbit_status
                node["ts"] = ts
                self._broadcast_locked(
                    "orbit",
                    {
                        "id": node["id"],
                        "kind": node["kind"],
                        "name": node["name"],
                        "status": final_orbit_status,
                        "summary": node.get("summary") or "",
                        "ts": ts,
                        "run_id": run_id,
                    },
                )
        orbit_ids.clear()

    def _finalize_turn_locked(
        self,
        *,
        run_id: str,
        final_status: str,
        duration_ms: int,
        usage: dict[str, int] | None,
    ) -> None:
        if self._active_assistant_msg is not None and self._active_assistant_msg.get("run_id") == run_id:
            msg = self._active_assistant_msg
            msg["status"] = final_status
            msg["duration_ms"] = duration_ms
            if usage:
                msg["usage"] = usage
            if msg["text"] or final_status != "ok":
                self._append_history_locked(msg)
            self._active_assistant_msg = None

        self._broadcast_locked(
            "result",
            {
                "run_id": run_id,
                "conversation_id": self._conversation_id,
                "status": final_status,
                "duration_ms": duration_ms,
                "usage": usage,
            },
        )
        self._active_run_id = None
        self._stop_requested_run_id = None
        self._status = "error" if final_status == "error" else "idle"
        self._broadcast_locked("session", self._session_payload_locked())

    def _terminate_process(self, proc: subprocess.Popen[str]) -> None:
        if proc.poll() is not None:
            return
        try:
            proc.terminate()
        except OSError:
            return
        try:
            proc.wait(timeout=self.stop_timeout)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            proc.kill()
        except OSError:
            return
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            pass

    def stop_turn(self) -> dict[str, Any]:
        with self._lock:
            run_id = self._active_run_id
            proc = self._active_proc
            worker = self._runner_thread
            if self._status not in ("running", "stopping") or run_id is None:
                return {
                    "stopped": False,
                    "status": self._status,
                    "run_id": None,
                }
            self._status = "stopping"
            self._stop_requested_run_id = run_id
            self._broadcast_locked("session", self._session_payload_locked())

        if proc is not None:
            self._terminate_process(proc)
        if worker is not None and worker.is_alive():
            worker.join(timeout=self.stop_timeout + 1.0)

        with self._lock:
            return {
                "stopped": True,
                "status": self._status,
                "run_id": run_id,
            }

    def close(self) -> None:
        with self._lock:
            self._closed = True
            proc = self._active_proc
            worker = self._runner_thread
            if self._active_run_id:
                self._stop_requested_run_id = self._active_run_id
            subscribers = list(self._subscribers)
            self._subscribers.clear()

        for sub in subscribers:
            try:
                sub.put_nowait(None)
            except queue.Full:
                pass

        if proc is not None:
            self._terminate_process(proc)
        if worker is not None and worker.is_alive():
            worker.join(timeout=self.stop_timeout + 1.0)
