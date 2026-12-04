import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def hash_id(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("缺少稳定 ID")
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def component(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("缺少可读的目录或标题")
    name = re.sub(r'[<>:"/\\|?*#\[\]\x00-\x1f]', " ", value).strip(" .")[:95].rstrip(" .")
    if not name or re.match(r"(?i)^(con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$)", name):
        name = "对话 " + hash_id(value)[:8]
    return name


def within(root, path):
    path = path.resolve()
    if not path.is_relative_to(root):
        raise ValueError("目标超出仓库")
    return path


def local_path(root, path):
    resolved = within(root, path)
    if resolved != path:
        raise ValueError("拒绝使用重定向路径")
    return resolved


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".agent-memory-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            file.write(data)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:sk-(?:proj-|ant-|or-v1-)?[A-Za-z0-9_-]{16,}|github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16})\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)(?:\bBearer\s+)[A-Za-z0-9._~+/-]{12,}={0,2}"),
    re.compile(r"""(?im)(\b(?:api[_ -]?key|app[_ -]?secret|access[_ -]?token|refresh[_ -]?token|password|cookie|client[_ -]?secret)\b["']?\s*[:=]\s*["']?)[^\r\n "';,]+"""),
    re.compile(r"(?i)https?://[^\s/@]+:[^\s/@]+@[^\s)>]+"),
)


def redact(text):
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("［疑似凭证已遮盖］", text)
    return text


def quote(text):
    text = redact(text)
    escaped = re.sub(r'([\\<>&\[\]!`*_~|])', r'\\\1', text.replace("%%", r"\%\%"))
    return "\n".join("> " + line for line in escaped.splitlines())


def hidden(label):
    return "%% " + label + " %%"


def modernize(text):
    """Convert only structural legacy markers. Keep quoted source text intact."""
    lines = text.splitlines(keepends=True)
    if not lines or not re.fullmatch(r"<!-- agent-memory:[0-9a-f]{64} -->", lines[0].strip()):
        return text
    for i, line in enumerate(lines):
        label = re.fullmatch(
            r"<!-- (agent-memory:[0-9a-f]{64}|agent-body:(?:start|end)|event:[0-9a-f]{64}) -->",
            line.rstrip("\r\n"),
        )
        if label:
            lines[i] = hidden(label[1]) + ("\n" if line.endswith("\n") else "")
    if len(lines) > 1 and lines[1].startswith("# "):
        del lines[1]
    boundary = next((i for i, line in enumerate(lines) if line.strip() == hidden("agent-body:start")), None)
    if boundary is not None:
        lines.insert(boundary + 1, "\n### 旧版记录 · 正文角色未核验\n\n")
    return "".join(lines)


def render(event):
    messages = event.get("messages")
    if messages is None:
        if not isinstance(event.get("text"), str) or not event["text"].strip():
            raise ValueError("缺少可见对话内容")
        return "### 既有摘要或未分角色记录\n\n" + quote(event["text"])
    if not isinstance(messages, list) or not messages:
        raise ValueError("消息列表不能为空")
    headings = {"user": "用户原文", "assistant": "Agent 原文"}
    body = []
    roles = set()
    scope = event.get("source_range")
    if scope:
        body.extend(("### 来源范围", quote(scope)))
    for message in messages:
        role = message["role"]
        text = message["text"]
        if role not in headings or not isinstance(text, str) or not text.strip():
            raise ValueError("只接受可见的用户或 Agent 文本")
        body.extend(("### " + headings[role], quote(text)))
        roles.add(role)
    for role, title in headings.items():
        if role not in roles:
            body.extend(("### " + title, "本次来源未提供。"))
    return "\n\n".join(body)


def known_notes(root, folder, identity):
    notes = []
    for kind in ("Chat", "Work", "项目"):
        directory = local_path(root, folder / kind)
        files = directory.glob("*/*.md") if kind == "项目" else directory.glob("*.md")
        for file in files:
            if file.is_symlink() or file.resolve() != file:
                continue
            with file.open(encoding="utf-8") as inp:
                if inp.readline().strip() in {identity, hidden(identity[5:-4])}:
                    notes.append(file)
    if len(notes) > 1:
        raise ValueError("同一会话已有多个副本，请先核对")
    return notes[0] if notes else None


def apply(root, event, allowed_agent, allow_confirmed_delete=False):
    if event.get("agent") != allowed_agent:
        raise ValueError("事件不属于当前已配置的 Agent")
    agent = component(allowed_agent)
    if agent != allowed_agent:
        raise ValueError("请使用已确认的合法 Agent 目录名")
    folder = local_path(root, root / agent)
    key = hash_id(event["id"])
    identity = f"<!-- agent-memory:{key} -->"
    trash = local_path(root, root / ".trash" / "Agent记忆" / agent / key)
    tombstone = trash / "移出标记.json"
    old = known_notes(root, folder, identity)
    op = event["op"]
    if op == "delete":
        if not allow_confirmed_delete or event.get("confirmed_delete") is not True:
            raise ValueError("缺少已验证的删除状态")
        if old:
            target = trash / "对话.md"
            if target.exists():
                raise ValueError("已有恢复副本，请先核对")
            prior_marker = tombstone.exists()
            atomic(tombstone, json.dumps({"path": old.relative_to(root).as_posix()}))
            try:
                old.rename(target)
            except OSError:
                if not prior_marker:
                    tombstone.unlink(missing_ok=True)
                raise
        elif not tombstone.exists():
            atomic(tombstone, "{}")
        return "已记录移出"
    if op == "restore":
        if not tombstone.is_file() or old:
            raise ValueError("恢复标记缺失，或原笔记已存在")
        saved = trash / "对话.md"
        record = json.loads(tombstone.read_text(encoding="utf-8"))
        if saved.exists():
            target = local_path(root, root / record["path"])
            if target.exists() or not target.is_relative_to(folder):
                raise ValueError("恢复位置冲突")
            target.parent.mkdir(parents=True, exist_ok=True)
            saved.rename(target)
            try:
                tombstone.unlink()
            except OSError:
                target.rename(saved)
                raise
        else:
            tombstone.unlink()
        return "已撤销移出"
    if op != "upsert":
        raise ValueError("未知事件")
    if tombstone.exists():
        return "已移出的会话，跳过旧事件"
    title = " ".join(redact(event["title"]).splitlines()).strip()
    kind = event["kind"]
    if kind not in {"Chat", "Work", "项目"}:
        raise ValueError("未知的会话类别")
    for category in ("项目", "Chat", "Work"):
        directory = folder / category
        local_path(root, directory)
        directory.mkdir(parents=True, exist_ok=True)
    parent = folder / kind
    if kind == "项目":
        parent /= component(redact(event["project"]))
    parent = local_path(root, parent)
    target = local_path(root, parent / (component(title) + ".md"))
    if target.exists() and target != old:
        target = local_path(root, parent / f"{component(title)} ({key[:10]}).md")
        if target.exists() and target != old:
            raise ValueError("同名笔记冲突")
    begin, end = hidden("agent-body:start"), hidden("agent-body:end")
    marker = hidden(f"event:{hash_id(event['event_id'])}")
    previous = ""
    manual = ""
    if old:
        original = modernize(old.read_text(encoding="utf-8"))
        if marker in original.splitlines():
            return "该事件已写入"
        header, found, remainder = original.partition(begin)
        previous, closed, manual = remainder.partition(end)
        if not found or not closed:
            raise ValueError("已有笔记缺少完整同步区块")
        # Treat custom material around the generated section as user content.
        header_lines = header.splitlines()
        manual = "\n".join(header_lines[1:]).strip() + "\n" + manual.strip()
    payload = marker + "\n\n" + render(event)
    mode = event.get("mode", "append")
    if mode not in {"append", "snapshot"}:
        raise ValueError("未知的写入模式")
    previous = previous.strip()
    if (mode == "snapshot" and event.get("complete_history") is True
            and {msg.get("role") for msg in event.get("messages") or []} == {"user", "assistant"}):
        seen = "\n".join(re.findall(r"(?m)^%% event:[0-9a-f]{64} %%$", previous))
        body = "\n".join(filter(None, (seen, payload)))
    else:
        body = "\n\n".join(filter(None, (previous, payload)))
    content = f"{hidden(identity[5:-4])}\n\n{begin}\n{body}\n{end}\n"
    if manual.strip():
        content += "\n" + manual.strip() + "\n"
    if old and old != target:
        target.parent.mkdir(parents=True, exist_ok=True)
        old.rename(target)
        try:
            atomic(target, content)
        except OSError:
            target.rename(old)
            raise
    else:
        atomic(target, content)
    return target.relative_to(root).as_posix()


def plan(caps):
    if caps.get("agent_scope_verified") is not True:
        return {"mode": "off", "reason": "source_scope_unverified", "delete": False}
    if caps.get("vault_write_verified") is not True:
        return {"mode": "off", "reason": "vault_write_unverified", "delete": False}
    if caps.get("no_model_runtime_verified") is not True:
        return {"mode": "off", "reason": "no_model_runtime_unavailable", "delete": False}
    if caps.get("turn_event_verified") is True:
        mode = "event"
    elif caps.get("incremental_source_verified") is True:
        mode = "incremental"
    else:
        return {"mode": "off", "reason": "no_live_source", "delete": False}
    return {"mode": mode, "delete": caps.get("delete_signal_verified") is True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--vault", type=Path)
    parser.add_argument("--agent")
    parser.add_argument("--allow-confirmed-delete", action="store_true")
    args = parser.parse_args()
    data = json.load(sys.stdin)
    if args.plan:
        print(json.dumps(plan(data)))
        return
    if args.vault is None or not args.agent:
        parser.error("写入需要 --vault 与 --agent")
    if not args.vault.is_absolute():
        parser.error("--vault 需要当前用户已授权的绝对路径")
    root = args.vault.resolve(strict=True)
    if not root.is_dir() or not (root / ".obsidian").is_dir():
        raise ValueError("目标未确认为 Obsidian 仓库")
    print(apply(root, data, args.agent, args.allow_confirmed_delete))


if __name__ == "__main__":
    main()
