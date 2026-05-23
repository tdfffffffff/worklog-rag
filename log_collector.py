"""Collect raw activity logs from terminal history, VS Code, and Claude Code."""
import datetime
import json
import pathlib

_TODAY = datetime.date.today().isoformat()
_TODAY_TS = datetime.datetime.combine(datetime.date.today(), datetime.time.min).timestamp()


def _collect_terminal() -> str:
    """Bash history filtered to today's commands when timestamps are available."""
    hist = pathlib.Path.home() / ".bash_history"
    if not hist.exists():
        return ""

    lines = hist.read_text(errors="replace").splitlines()

    # Check if history has any timestamps at all
    has_timestamps = any(
        line.startswith("#") and line[1:].isdigit()
        for line in lines
    )

    if not has_timestamps:
        return "\n".join(lines[-100:])

    # Only capture commands that follow a today's timestamp
    # Commands with no preceding timestamp (old history) are skipped
    today_cmds, current_ts = [], None
    for line in lines:
        if line.startswith("#") and line[1:].isdigit():
            current_ts = int(line[1:])
        elif not line.startswith("#"):
            if current_ts is not None and current_ts >= _TODAY_TS:
                today_cmds.append(line)

    return "\n".join(today_cmds)


def _collect_vscode() -> str:
    """Files edited today in the user's project directories."""
    exclude = {"node_modules", ".git", "__pycache__", "venv", ".venv", "dist", "build"}
    extensions = {".py", ".js", ".ts", ".json", ".yaml", ".yml", ".sh", ".sql", ".md"}

    search_roots = [
        pathlib.Path.home() / "intern-rag",
        pathlib.Path.home() / "projects",
    ]

    modified: list[pathlib.Path] = []
    for root in search_roots:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if any(ex in p.parts for ex in exclude):
                continue
            if p.suffix not in extensions or not p.is_file():
                continue
            try:
                if p.stat().st_mtime >= _TODAY_TS:
                    modified.append(p)
            except OSError:
                continue

    if not modified:
        return ""

    parts = []
    for p in sorted(modified, key=lambda x: x.stat().st_mtime, reverse=True)[:20]:
        snippet = p.read_text(errors="replace")[:2000]
        parts.append(f"=== {p} ===\n{snippet}")
    return "\n\n".join(parts)


def _collect_claude() -> str:
    """Parse Claude Code JSONL conversations from today, extracting all messages."""
    claude_dir = pathlib.Path.home() / ".claude" / "projects"
    if not claude_dir.exists():
        return ""

    entries: list[str] = []
    for p in claude_dir.rglob("*.jsonl"):
        try:
            if p.stat().st_mtime < _TODAY_TS:
                continue
        except OSError:
            continue

        messages: list[str] = []
        for line in p.read_text(errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                role = obj.get("role") or obj.get("type", "")
                content = obj.get("content", "")
                if isinstance(obj.get("message"), dict):
                    content = obj["message"].get("content", "")
                if isinstance(content, list):
                    content = " ".join(
                        c.get("text", "") for c in content
                        if isinstance(c, dict) and c.get("type") == "text"
                    )
                if content and role in ("user", "human", "assistant"):
                    messages.append(f"[{role}]: {str(content)[:600]}")
            except (json.JSONDecodeError, AttributeError):
                continue

        if messages:
            entries.append("\n".join(messages[-80:]))  # most recent 80 messages only

    return "\n---\n".join(entries)


def collect_today() -> dict[str, str]:
    # Claude content first — highest signal, gets priority in the char limit
    return {
        "claude":   _collect_claude(),
        "vscode":   _collect_vscode(),
        "terminal": _collect_terminal(),
    }


if __name__ == "__main__":
    logs = collect_today()
    for src, content in logs.items():
        preview = content[:300].replace("\n", " ") if content else "(empty)"
        print(f"[{src}] {len(content)} chars — preview: {preview}\n")
