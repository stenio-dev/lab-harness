#!/usr/bin/env python3
import json
import re
import sys

DENY_PATTERNS = [
    (r"(^|[\s;&|(])rm\s+-[a-zA-Z]*(r[a-zA-Z]*f|f[a-zA-Z]*r)\b", "Comando rm destrutivo bloqueado pelo harness."),
    (r"\bgit\b.*\breset\s+--hard\b", "git reset --hard bloqueado pelo harness."),
    (r"\bgit\b.*\bpush\b.*(\s--force\b|\s--force-with-lease\b|\s-f\b)", "git push forcado bloqueado pelo harness."),
    (r"(^|[\s;&|(])sudo(\s|$)", "Uso de sudo bloqueado pelo harness."),
    (r"\b(curl|wget)\b.*\|\s*(ba)?sh\b", "Execucao direta de script remoto via pipe bloqueada pelo harness."),
    (r"(\.ssh|\.aws|\.git-credentials|\.config/antigravity|antigravity-oauth-token-unified)", "Acesso via shell a caminho de credenciais bloqueado pelo harness."),
]

FORCE_ASK_PATTERNS = [
    (r"(\.devcontainer|settings\.json|mcp_config\.json|\.agents/hooks\.json|hook_pre_tool\.py|hook_post_verify\.py)", "Comando envolve arquivo protegido do harness; requer aprovacao explicita."),
    (r"(^|[\s/'\"=>])\.env($|[\s'\"./])", "Comando referencia arquivo .env; requer aprovacao explicita."),
    (r"\bgit\b.*\b(commit|push)\b", "Operacao git commit/push requer aprovacao explicita."),
]


def emit(decision: str, reason: str = "") -> None:
    payload = {"decision": decision}
    if reason:
        payload["reason"] = reason
    print(json.dumps(payload, ensure_ascii=True))


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        emit("force_ask", "Payload invalido recebido pelo hook PreToolUse.")
        return

    tool_call = data.get("toolCall") or {}
    name = tool_call.get("name", "")
    args = tool_call.get("args") or {}
    if name != "run_command" or not isinstance(args, dict):
        emit("allow")
        return

    cmd = str(args.get("CommandLine") or "")
    for pattern, reason in DENY_PATTERNS:
        if re.search(pattern, cmd):
            emit("deny", reason)
            return

    for pattern, reason in FORCE_ASK_PATTERNS:
        if re.search(pattern, cmd):
            emit("force_ask", reason)
            return

    emit("allow")


if __name__ == "__main__":
    main()
