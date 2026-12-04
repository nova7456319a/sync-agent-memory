"""Run one ordinary Codex CLI turn and archive its visible messages."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import uuid

from writer import apply


def collect(lines):
    session = None
    replies = []
    completed = False
    for line in lines:
        event = json.loads(line)
        kind = event.get("type")
        if kind == "thread.started":
            session = event.get("thread_id")
        elif kind == "item.completed":
            item = event.get("item", {})
            if item.get("type") == "agent_message" and item.get("text", "").strip():
                replies.append(item["text"])
        elif kind in {"turn.failed", "error"}:
            completed = False
        elif kind == "turn.completed":
            completed = True
    if not (session and replies and completed):
        raise ValueError("没有取得可归档的已完成回合。")
    return session, replies


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--vault", type=Path, required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--codex", default="codex")
    p.add_argument("--workspace", type=Path, default=Path.cwd())
    p.add_argument("--smoke", action="store_true", help="仅用于合成数据验证，使用只读、临时会话")
    args = p.parse_args()
    vault = args.vault.resolve(strict=True)
    if not (vault / ".obsidian").is_dir():
        p.error("请选择已经初始化的 Obsidian 仓库")
    prompt = sys.stdin.read()
    if not prompt.strip():
        p.error("请通过 stdin 提供用户消息")
    cmd = [args.codex, "exec", "--json"]
    if args.smoke:
        cmd.extend(("--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only"))
    result = subprocess.run(cmd + ["-"], input=prompt, stdout=subprocess.PIPE,
                            text=True, encoding="utf-8", cwd=args.workspace, check=True)
    session, replies = collect(result.stdout.splitlines())
    event = dict(op="upsert", agent="Codex", id=session, event_id=str(uuid.uuid4()),
                 title=args.title, kind="Work",
                 messages=[dict(role="user", text=prompt)] +
                 [dict(role="assistant", text=reply) for reply in replies])
    print(replies[-1])
    print("归档位置：" + apply(vault, event, "Codex"))


if __name__ == "__main__":
    main()
