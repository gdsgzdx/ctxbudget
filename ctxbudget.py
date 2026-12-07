#!/usr/bin/env python3
"""Zero-dependency CLI that checks token budgets of AI agent context files."""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

EXACT_CONTEXT_NAMES = {
    "agents.md",
    "claude.md",
    "gemini.md",
    "skill.md",
    "context.md",
    "_index.md",
    ".cursorrules",
    ".windsurfrules",
    "copilot-instructions.md",
}
SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", ".next",
    ".nuxt", "coverage", "__pycache__", ".venv", "venv",
}
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)")
CJK_RE = re.compile(
    r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]"
)


@dataclass(frozen=True)
class FileReport:
    file: str
    tokens: int
    chars: int
    lines: int
    status: str
    over_by: int
    source: str


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    cjk_count = len(CJK_RE.findall(text))
    other_count = len(text) - cjk_count
    return max(1, math.ceil(cjk_count / 1.5 + other_count / 4.0))


def is_context_filename(name: str) -> bool:
    low = name.lower()
    if low in EXACT_CONTEXT_NAMES:
        return True
    return low.startswith("_index-") and low.endswith(".md")


def load_gitignore_patterns(root: Path) -> list[str]:
    gi = root / ".gitignore"
    if not gi.is_file():
        return []
    patterns: list[str] = []
    for raw in gi.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        patterns.append(line)
    return patterns


def is_ignored(rel_posix: str, parts: tuple[str, ...], patterns: list[str]) -> bool:
    for pat in patterns:
        dir_only = pat.endswith("/")
        clean = pat.strip("/")
        if not clean:
            continue
        if dir_only:
            if any(fnmatch.fnmatch(part, clean) for part in parts[:-1]):
                return True
            if rel_posix.startswith(clean + "/"):
                return True
        elif "/" in clean:
            if fnmatch.fnmatch(rel_posix, clean):
                return True
        else:
            if any(fnmatch.fnmatch(part, clean) for part in parts):
                return True
    return False


def discover_context_files(
    targets: Iterable[Path],
    use_gitignore: bool,
) -> list[tuple[Path, str]]:
    found: dict[Path, str] = {}
    for target in targets:
        if target.is_file():
            found.setdefault(target.resolve(), "explicit")
            continue
        patterns = load_gitignore_patterns(target) if use_gitignore else []
        for path in sorted(target.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(target)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            if patterns and is_ignored(rel.as_posix(), rel.parts, patterns):
                continue
            if is_context_filename(path.name):
                found.setdefault(path.resolve(), "context")
    return sorted(found.items(), key=lambda item: str(item[0]))


def collect_linked_markdown(entries: list[tuple[Path, str]]) -> list[tuple[Path, str]]:
    seen = {p for p, _ in entries}
    result = list(entries)
    for path, _ in entries:
        text = path.read_text(encoding="utf-8", errors="ignore")
        for raw_target in MD_LINK_RE.findall(text):
            clean = raw_target.split("#", 1)[0].split("?", 1)[0].strip()
            if not clean or re.match(r"^[a-zA-Z]+://", clean) or clean.startswith("mailto:"):
                continue
            candidate = (path.parent / clean).resolve()
            if candidate.is_file() and candidate.suffix.lower() == ".md" and candidate not in seen:
                seen.add(candidate)
                result.append((candidate, "linked"))
    return result


def enable_windows_vt() -> bool:
    if os.name != "nt":
        return True
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        handle = k32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not k32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(k32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def should_use_color(mode: str) -> bool:
    if mode == "always":
        return True
    if mode == "never" or "NO_COLOR" in os.environ or not sys.stdout.isatty():
        return False
    return enable_windows_vt()


def bar_chars() -> tuple[str, str]:
    enc = sys.stdout.encoding or "utf-8"
    try:
        "\u2588\u2591".encode(enc)
        return "\u2588", "\u2591"
    except UnicodeEncodeError:
        return "#", "-"


def render_bar(value: int, limit: int, width: int = 20) -> str:
    full, empty = bar_chars()
    ratio = min(1.0, value / limit) if limit > 0 else 1.0
    filled = int(round(ratio * width))
    return f"[{full * filled}{empty * (width - filled)}]"


def paint(text: str, code: str, use_color: bool) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if use_color else text


def relative_label(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def build_reports(
    entries: list[tuple[Path, str]],
    max_file: int,
    base: Path,
) -> list[FileReport]:
    reports: list[FileReport] = []
    for path, source in entries:
        text = path.read_text(encoding="utf-8", errors="ignore")
        tokens = estimate_tokens(text)
        over_by = max(0, tokens - max_file)
        reports.append(
            FileReport(
                file=relative_label(path, base),
                tokens=tokens,
                chars=len(text),
                lines=len(text.splitlines()),
                status="OVER" if over_by > 0 else "OK",
                over_by=over_by,
                source=source,
            )
        )
    reports.sort(key=lambda r: (-r.tokens, r.file))
    return reports


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctxbudget",
        description="Check estimated token budgets of AI agent context files in a repo.",
    )
    parser.add_argument("targets", nargs="*", type=Path, default=[Path(".")], help="Repo directory or files (default: .)")
    parser.add_argument("--max-file", type=int, default=4000, help="Max estimated tokens per file (default: 4000)")
    parser.add_argument("--max-total", type=int, default=8000, help="Max total estimated tokens (default: 8000)")
    parser.add_argument("--follow-links", action="store_true", help="Include 1-hop linked local .md files")
    parser.add_argument("--no-gitignore", action="store_true", help="Ignore .gitignore rules")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto", help="ANSI color mode (default: auto)")
    args = parser.parse_args(argv)

    if args.max_file <= 0 or args.max_total <= 0:
        print("error: --max-file and --max-total must be positive integers", file=sys.stderr)
        return 2

    missing = [str(t) for t in args.targets if not t.exists()]
    if missing:
        print(f"error: target path not found: {', '.join(missing)}", file=sys.stderr)
        return 2

    entries = discover_context_files(args.targets, use_gitignore=not args.no_gitignore)
    if args.follow_links:
        entries = collect_linked_markdown(entries)

    base = args.targets[0] if len(args.targets) == 1 and args.targets[0].is_dir() else Path.cwd()
    reports = build_reports(entries, args.max_file, base)
    total_tokens = sum(r.tokens for r in reports)
    total_over = max(0, total_tokens - args.max_total)
    any_over = total_over > 0 or any(r.status == "OVER" for r in reports)

    if args.json:
        print(json.dumps({
            "targets": [t.as_posix() for t in args.targets],
            "max_file": args.max_file,
            "max_total": args.max_total,
            "files_scanned": len(reports),
            "total_tokens": total_tokens,
            "total_status": "OVER" if total_over > 0 else "OK",
            "total_over_by": total_over,
            "ok": not any_over,
            "files": [asdict(r) for r in reports],
        }, indent=2))
        return 1 if any_over else 0

    use_color = should_use_color(args.color)
    target_title = ", ".join(t.as_posix() for t in args.targets)
    print(f"ctxbudget -- {target_title}  (limit: {args.max_file:,}/file, {args.max_total:,} total)")

    if not reports:
        print("No agent context files found.")
        return 0

    print()
    for r in reports:
        ratio = r.tokens / args.max_file
        color = "31" if r.status == "OVER" else ("33" if ratio >= 0.75 else "32")
        bar = paint(render_bar(r.tokens, args.max_file), color, use_color)
        tag = paint(f"{r.status:<4}", color, use_color)
        suffix = f"  (+{r.over_by:,} over {args.max_file:,})" if r.over_by > 0 else ""
        linked_note = " [linked]" if r.source == "linked" else ""
        print(f"  {bar} {r.tokens:>7,} tok  {tag}  {r.file}{linked_note}{suffix}")

    total_color = "31" if total_over > 0 else ("33" if total_tokens / args.max_total >= 0.75 else "32")
    total_bar = paint(render_bar(total_tokens, args.max_total), total_color, use_color)
    total_tag = paint("OVER" if total_over > 0 else "OK", total_color, use_color)
    total_extra = f" (+{total_over:,})" if total_over > 0 else ""
    print()
    print(f"TOTAL  {total_bar}  {total_tokens:,} / {args.max_total:,} tok  {total_tag}{total_extra}")
    return 1 if any_over else 0


if __name__ == "__main__":
    raise SystemExit(main())
