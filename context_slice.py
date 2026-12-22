"""Selective task-context slicer and freshness verifier for Obsidian-RAM (Tedd pattern).

Usage:
    python3 context_slice.py "project requirements" --max-chars 6000 --stale-days 14
"""
from __future__ import annotations

import argparse
import re
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_RAM = HERE.parent / "Obsidian-RAM"
ALWAYS_INCLUDE = ("00_INDEX.md", "01_Active_Sessions/LATEST.md")


def parse_frontmatter(text: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    if not text.startswith("---\n"):
        return meta
    end = text.find("\n---", 4)
    if end == -1:
        return meta
    for line in text[4:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    return meta


def tokenize(query: str) -> list[str]:
    return [tok for tok in re.findall(r"[\wа-яёіїєґ]+", query.lower()) if len(tok) >= 2]


def score_note(rel: str, text: str, tokens: list[str]) -> float:
    if not tokens:
        return 1.0 if rel in ALWAYS_INCLUDE else 0.2
    lower_rel = rel.lower()
    lower_text = text.lower()
    score = 0.0
    for tok in tokens:
        if tok in lower_rel:
            score += 4.0
        hits = lower_text.count(tok)
        if hits:
            score += min(hits, 8) * 1.0
    if rel in ALWAYS_INCLUDE:
        score += 3.0
    return score


def note_freshness(path: Path, meta: dict[str, str], stale_days: int) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    # LATEST is an append-preserved hot context; its mtime reflects the most recent verified write.
    updated_str = None if path.name == "LATEST.md" else meta.get("updated")
    dt = None
    if updated_str:
        try:
            dt = datetime.fromisoformat(updated_str.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except ValueError:
            dt = None
    if dt is None:
        dt = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    age = max(0, (now - dt).days)
    status = "STALE" if age > stale_days else "FRESH"
    return status, age


def build_slice(ram_dir: Path, query: str, max_chars: int = 8000, stale_days: int = 14) -> str:
    tokens = tokenize(query)
    items = []
    for path in sorted(ram_dir.rglob("*.md")):
        rel = path.relative_to(ram_dir).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        meta = parse_frontmatter(text)
        score = score_note(rel, text, tokens)
        if score <= 0 and rel not in ALWAYS_INCLUDE:
            continue
        status, age = note_freshness(path, meta, stale_days)
        items.append((score, rel, status, age, meta, text))

    items.sort(key=lambda row: (-row[0], row[3], row[1]))
    out = [f"# Context Slice: {query or 'General'}", f"RAM root: `{ram_dir}` · TTL: {stale_days}d", ""]
    used = sum(len(x) for x in out)
    stale_notes = []

    for score, rel, status, age, meta, text in items:
        if status == "STALE":
            stale_notes.append(f"{rel} ({age}d)")
        header = f"## [{status} · {age}d · score {score:.1f}] `{rel}`\n"
        body = text.strip()
        remaining = max_chars - used - len(header) - 4
        if remaining < 200:
            break
        if len(body) > remaining:
            body = body[:remaining].rsplit("\n", 1)[0] + "\n…[truncated]"
        out.append(header + body + "\n")
        used += len(header) + len(body) + 2

    if stale_notes:
        out.append("## Freshness Warning (verify against SSD before external actions)")
        for note in stale_notes:
            out.append(f"- `{note}`")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?", default="", help="Task keywords")
    parser.add_argument("--ram", type=Path, default=DEFAULT_RAM)
    parser.add_argument("--max-chars", type=int, default=8000)
    parser.add_argument("--stale-days", type=int, default=14)
    args = parser.parse_args()
    if not args.ram.is_dir():
        print(f"Obsidian-RAM directory not found: {args.ram}")
        return 1
    print(build_slice(args.ram, args.query, args.max_chars, args.stale_days))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
