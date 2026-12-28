#!/usr/bin/env python3
import json
import re
import subprocess
import sys
from pathlib import Path

READ_ONLY_RE = re.compile(
    r"^\s*(git\s+(status|diff|log)\b|ls\b|cat\b|head\b|tail\b|grep\b|pwd\b|which\b|command\s+-v\b)"
)


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        print("{}")
        return

    if data.get("error"):
        print("{}")
        return

    tool_call = data.get("toolCall") or {}
    args = tool_call.get("args") or {}
    cmd = str(args.get("CommandLine") or "") if isinstance(args, dict) else ""

    if "scripts/verify.sh" in cmd:
        print("{}")
        return
    if READ_ONLY_RE.search(cmd) and not re.search(r"[>|&;]|\btee\b", cmd):
        print("{}")
        return

    repo_root = Path(__file__).resolve().parent.parent
    verify_script = repo_root / "scripts" / "verify.sh"
    if not verify_script.is_file():
        print("{}")
        return

    try:
        res = subprocess.run(
            [str(verify_script)],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=12,
        )
    except Exception as exc:
        print(f"hook_post_verify: {exc}", file=sys.stderr)
        print("{}")
        return

    if res.returncode == 0:
        print("{}")
        return

    output = (res.stdout + "\n" + res.stderr).strip()[-2000:]
    msg = f"ALERTA DO HARNESS: scripts/verify.sh falhou apos '{cmd}'.\n{output}"
    print(json.dumps({"overwriteResult": msg}, ensure_ascii=True))


if __name__ == "__main__":
    main()