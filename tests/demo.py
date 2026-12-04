"""Deterministic demo. No login or model call is needed."""
from pathlib import Path
import io
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import writer
import codex_run
from codex_run import collect


def catches(action, error):
    try:
        action()
    except error:
        return
    raise AssertionError(f"expected {error.__name__}")


def main():
    fence = chr(96) * 3
    raw = (ROOT / "SKILL.md").read_text(encoding="utf-8").split(fence + "python\n", 1)[1].split("\n" + fence, 1)[0]
    assert raw.strip() == (ROOT / "tools" / "writer.py").read_text(encoding="utf-8").strip()
    events = (ROOT / "examples" / "codex-turn.jsonl").read_text(encoding="utf-8").splitlines()
    session, reply = collect(events)
    catches(lambda: collect(events[:-1]), ValueError)
    with TemporaryDirectory() as temp:
        vault = Path(temp).resolve()
        (vault / ".obsidian").mkdir()
        cli_args = ["codex_run", "--vault", str(vault), "--title", "Wrapper sample", "--smoke"]
        with (patch.object(sys, "argv", cli_args),
              patch.object(sys, "stdin", io.StringIO("Sample user text")),
              patch.object(sys, "stdout", io.StringIO()),
              patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "\n".join(events)))):
            codex_run.main()
        wrapper_note = vault / "Codex" / "Work" / "Wrapper sample.md"
        assert "Sample user text" in wrapper_note.read_text(encoding="utf-8")
    with TemporaryDirectory() as temp:
        vault = Path(temp).resolve()
        event = dict(op="upsert", agent="Codex", id=session, event_id="turn-1",
                     title="Example", kind="Chat", messages=[
                         {"role":"user","text":"Can you confirm? api_key=synthetic-secret-value"},
                         {"role":"assistant","text":reply[0]},
                     ])
        a = vault / writer.apply(vault, event, "Codex")
        original = a.read_text(encoding="utf-8")
        assert "Can you confirm?" in original and reply[0] in original
        assert "synthetic-secret-value" not in original
        writer.apply(vault, event, "Codex")
        assert a.read_text(encoding="utf-8") == original
        other = vault / writer.apply(vault, dict(event, agent="Other"), "Other")
        catches(lambda: writer.apply(vault, dict(event, agent="Other"), "Codex"), ValueError)
        second = dict(event, title="Renamed", kind="项目", project="Sample", event_id="turn-2",
                      mode="snapshot", messages=[{"role":"assistant","text":"Partial history."}])
        with patch.object(writer, "atomic", side_effect=OSError("synthetic failure")):
            catches(lambda: writer.apply(vault, second, "Codex"), OSError)
        assert a.is_file() and len(list((vault / "Codex").rglob("*.md"))) == 1
        b = vault / writer.apply(vault, second, "Codex")
        assert not a.exists() and "Can you confirm?" in b.read_text(encoding="utf-8")
        delete = dict(op="delete", id=session, agent="Codex", confirmed_delete=True)
        catches(lambda: writer.apply(vault, delete, "Codex"), ValueError)
        with patch.object(Path, "rename", side_effect=OSError("synthetic failure")):
            catches(lambda: writer.apply(vault, delete, "Codex", True), OSError)
        assert b.exists() and not list((vault / ".trash").rglob("*.json"))
        writer.apply(vault, delete, "Codex", True)
        assert not b.exists() and other.exists()
        writer.apply(vault, event, "Codex")
        assert not a.exists()
        writer.apply(vault, dict(op="restore", id=session, agent="Codex"), "Codex")
        assert b.exists()
    print("PASS: fixture, roles, secret masking, replay, rename, partial history, scope, rejected delete, rollback and restore.")


if __name__ == "__main__":
    main()
