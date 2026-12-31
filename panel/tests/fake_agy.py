#!/usr/bin/env python3
"""Lightweight mock `agy` CLI emitting the real `--output-format stream-json` NDJSON contract."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from pathlib import Path


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-p", "--print", dest="prompt", default="")
    parser.add_argument("--output-format", dest="output_format", default="stream-json")
    parser.add_argument("-r", "--resume", "--conversation", dest="resume", default="")
    args, _ = parser.parse_known_args(argv)

    prompt = args.prompt or ""
    conv_id = args.resume or "conv-fake-0001"
    cwd = os.getcwd()

    pid_file = os.environ.get("FAKE_AGY_PID_FILE")
    if pid_file:
        Path(pid_file).write_text(str(os.getpid()), encoding="utf-8")

    # Never accept --dangerously-skip-permissions silently in tests
    if "--dangerously-skip-permissions" in (argv or sys.argv[1:]):
        sys.stderr.write("ERROR: --dangerously-skip-permissions must not be passed!\n")
        return 99

    expanded = []
    if prompt.startswith("/grill-with-docs"):
        expanded.append({"name": "grill-with-docs", "type": "skill"})

    emit(
        {
            "event": "init",
            "conversation_id": conv_id,
            "init": {
                "cwd": cwd,
                "tools": [
                    "read_file",
                    "edit_file",
                    "write_file",
                    "run_command",
                    "grep_search",
                    "invoke_subagent",
                ],
                "permission_mode": "proceed-in-sandbox",
                "expanded_commands": expanded,
            },
        }
    )

    emit(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": conv_id,
                "step_index": 0,
                "state": "DONE",
                "step_type": "user_input",
            },
        }
    )

    if "[STUBBORN]" in prompt:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)

    if "[SLOW]" in prompt or "[STUBBORN]" in prompt:
        emit(
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": conv_id,
                    "step_index": 1,
                    "state": "ACTIVE",
                    "step_type": "tool",
                    "tool_name": "run_command",
                    "tool_info": {
                        "name": "run_command",
                        "parameters": {"CommandLine": "./scripts/verify.sh"},
                    },
                },
            }
        )
        emit(
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": conv_id,
                    "step_index": 2,
                    "state": "ACTIVE",
                    "step_type": "agent_response",
                    "text_delta": "Iniciando tarefa longa...",
                },
            }
        )
        for _ in range(100):
            time.sleep(0.1)
        emit(
            {
                "event": "result",
                "result": {
                    "conversation_id": conv_id,
                    "status": "SUCCESS",
                    "response": "Iniciando tarefa longa... concluido.",
                    "duration_seconds": 10.0,
                },
            }
        )
        return 0

    if "[CRASH]" in prompt:
        sys.stdout.write("WARN: linha nao-JSON antes da falha\n")
        sys.stdout.flush()
        sys.stderr.write(
            "Traceback (most recent call last):\n"
            "RuntimeError: falha simulada Authorization: Bearer secret_abc_999999\n"
        )
        sys.stderr.flush()
        return 2

    if "[ERROR]" in prompt:
        sys.stdout.write("diagnostico solto nao-JSON\n")
        sys.stdout.flush()
        emit(
            {
                "event": "result",
                "result": {
                    "conversation_id": conv_id,
                    "status": "ERROR",
                    "finished_reason": "tool_error",
                    "error": "Falha ao ler token=super_secret_123",
                    "duration_seconds": 0.25,
                },
            }
        )
        return 1

    if "[SENSITIVE]" in prompt:
        emit(
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": conv_id,
                    "step_index": 1,
                    "state": "ACTIVE",
                    "step_type": "tool",
                    "tool_name": "read_file",
                    "tool_info": {
                        "name": "read_file",
                        "parameters": {"Path": f"{cwd}/.env"},
                    },
                },
            }
        )
        emit(
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": conv_id,
                    "step_index": 2,
                    "state": "ACTIVE",
                    "step_type": "tool",
                    "tool_name": "run_command",
                    "tool_info": {
                        "name": "run_command",
                        "parameters": {
                            "CommandLine": "curl -H 'Authorization: Bearer secret_token_xyz' https://api.local"
                        },
                    },
                },
            }
        )
        emit(
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": conv_id,
                    "step_index": 3,
                    "state": "DONE",
                    "step_type": "agent_response",
                    "text_delta": "Verificacao concluida.",
                },
            }
        )
        emit(
            {
                "event": "result",
                "result": {
                    "conversation_id": conv_id,
                    "status": "SUCCESS",
                    "response": "Verificacao concluida.",
                    "duration_seconds": 0.12,
                },
            }
        )
        return 0

    # Standard full flow: skill consultation + tool calls + subagent + non-JSON line + chunked text + result
    emit(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": conv_id,
                "step_index": 1,
                "state": "ACTIVE",
                "step_type": "tool",
                "tool_name": "read_file",
                "tool_info": {
                    "name": "read_file",
                    "parameters": {
                        "Path": f"{cwd}/.agents/skills/frontend-ui/SKILL.md"
                    },
                },
            },
        }
    )
    emit(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": conv_id,
                "step_index": 1,
                "state": "DONE",
                "step_type": "tool",
                "tool_name": "read_file",
                "duration_seconds": 0.05,
                "tool_info": {
                    "name": "read_file",
                    "parameters": {
                        "Path": f"{cwd}/.agents/skills/frontend-ui/SKILL.md"
                    },
                    "output": "112 lines",
                },
            },
        }
    )

    emit(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": conv_id,
                "step_index": 2,
                "state": "ACTIVE",
                "step_type": "tool",
                "tool_name": "read_file",
                "tool_info": {
                    "name": "read_file",
                    "parameters": {"Path": f"{cwd}/panel/server.py"},
                },
            },
        }
    )
    emit(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": conv_id,
                "step_index": 2,
                "state": "DONE",
                "step_type": "tool",
                "tool_name": "read_file",
                "tool_info": {
                    "name": "read_file",
                    "parameters": {"Path": f"{cwd}/panel/server.py"},
                },
            },
        }
    )

    emit(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": conv_id,
                "step_index": 3,
                "state": "ACTIVE",
                "step_type": "tool",
                "tool_name": "run_command",
                "tool_info": {
                    "name": "run_command",
                    "parameters": {"CommandLine": "./scripts/verify.sh"},
                },
            },
        }
    )
    emit(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": conv_id,
                "step_index": 3,
                "state": "DONE",
                "step_type": "tool",
                "tool_name": "run_command",
                "tool_info": {
                    "name": "run_command",
                    "parameters": {"CommandLine": "./scripts/verify.sh"},
                },
            },
        }
    )

    emit(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": conv_id,
                "step_index": 4,
                "state": "ACTIVE",
                "step_type": "tool",
                "tool_name": "invoke_subagent",
                "tool_info": {
                    "name": "invoke_subagent",
                    "parameters": {
                        "TypeName": "research",
                        "Role": "Codebase Researcher",
                        "Prompt": "Mapear endpoints do painel",
                    },
                },
            },
        }
    )
    emit(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": conv_id,
                "step_index": 4,
                "state": "DONE",
                "step_type": "tool",
                "tool_name": "invoke_subagent",
                "tool_info": {
                    "name": "invoke_subagent",
                    "parameters": {
                        "TypeName": "research",
                        "Role": "Codebase Researcher",
                        "Prompt": "Mapear endpoints do painel",
                    },
                },
            },
        }
    )

    # Emit non-JSON noise line to ensure parser tolerates it gracefully
    sys.stdout.write("INFO: linha diagnostica fora do formato JSON\n")
    sys.stdout.flush()

    resumed_suffix = f" [resumed:{args.resume}]" if args.resume else ""
    chunks = ["Ola ", "fabrica ", f"operacional!{resumed_suffix}\n"]
    for idx, chunk in enumerate(chunks):
        is_last = idx == len(chunks) - 1
        step_payload = {
            "conversation_id": conv_id,
            "step_index": 5,
            "state": "DONE" if is_last else "ACTIVE",
            "step_type": "agent_response",
            "text_delta": chunk,
        }
        if is_last:
            step_payload["usage"] = {
                "input_tokens": 120,
                "output_tokens": 24,
                "total_tokens": 144,
            }
        emit({"event": "step_update", "step_update": step_payload})
        time.sleep(0.01)

    emit(
        {
            "event": "result",
            "result": {
                "conversation_id": conv_id,
                "status": "SUCCESS",
                "response": "".join(chunks),
                "duration_seconds": 0.42,
                "num_turns": 2 if args.resume else 1,
                "usage": {
                    "input_tokens": 120,
                    "output_tokens": 24,
                    "total_tokens": 144,
                },
            },
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
