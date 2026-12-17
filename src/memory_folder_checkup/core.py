"""Core checks. Everything here only reads files; nothing is written,
sent over a network, or rewritten. Findings are data, not fixes."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

INDEX_NAMES = {"MEMORY.md"}
DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
BACKTICK_PATH_RE = re.compile(r"`([\w./-]+\.md)`")
FRONTMATTER_NAME_RE = re.compile(r"^name:\s*(.+?)\s*$", re.MULTILINE)
# Hiragana, katakana, CJK ideographs, full-width forms.
CJK_RE = re.compile(r"[぀-ヿ㐀-鿿豈-﫿＀-￯]")


@dataclass
class Finding:
    check: str
    severity: str  # "error" | "warn" | "info"
    file: str
    message: str
    detail: str = ""


@dataclass
class FileStat:
    file: str
    lines: int
    chars: int
    est_tokens: int
    cjk_chars: int


@dataclass
class Report:
    root: str
    format_hint: str
    files: list[FileStat] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    @property
    def total_est_tokens(self) -> int:
        return sum(f.est_tokens for f in self.files)

    def to_dict(self) -> dict:
        return {
            "root": self.root,
            "format_hint": self.format_hint,
            "total_est_tokens": self.total_est_tokens,
            "files": [asdict(f) for f in self.files],
            "findings": [asdict(f) for f in self.findings],
        }


def estimate_tokens(text: str) -> tuple[int, int]:
    """Rough token estimate that does not under-count Japanese.

    Heuristic, documented as an estimate: each CJK character counts as
    about one token (Japanese text tokenizes close to one token per
    character in many BPE vocabularies, so chars/4 badly under-counts
    it), and the remaining characters count as chars/4.
    Returns (estimated_tokens, cjk_char_count).
    """
    cjk = len(CJK_RE.findall(text))
    rest = len(text) - cjk
    return cjk + rest // 4, cjk


def detect_format(root: Path, md_files: list[Path]) -> str:
    rels = {str(p.relative_to(root)) for p in md_files}
    has_index = any(p.name in INDEX_NAMES for p in md_files)
    daily = any(re.search(r"(^|/)memory/20\d{2}-\d{2}-\d{2}\.md$", r) for r in rels)
    frontmatter = False
    for p in md_files:
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:512]
        except OSError:
            continue
        if head.startswith("---") and FRONTMATTER_NAME_RE.search(head):
            frontmatter = True
            break
    if has_index and daily:
        return "openclaw-like (MEMORY.md + memory/YYYY-MM-DD.md daily logs)"
    if has_index and frontmatter:
        return "claude-code-auto-memory-like (MEMORY.md index + frontmatter topic files)"
    if has_index:
        return "memory-index (MEMORY.md present)"
    return "generic markdown set"


def collect_markdown(root: Path) -> list[Path]:
    if root.is_file():
        return [root] if root.suffix == ".md" else []
    return sorted(
        p for p in root.rglob("*.md")
        if ".git" not in p.parts and "__pycache__" not in p.parts
    )


def check(
    root: Path,
    index_line_limit: int = 200,
    stale_days: int = 180,
    today: date | None = None,
    dup_min_chars: int = 30,
) -> Report:
    today = today or date.today()
    base = root if root.is_dir() else root.parent
    md_files = collect_markdown(root)
    report = Report(root=str(root), format_hint=detect_format(base, md_files))
    texts: dict[Path, str] = {}

    for p in md_files:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            report.findings.append(Finding(
                "read", "error", str(p.relative_to(base)), f"cannot read: {exc}"))
            continue
        texts[p] = text
        tokens, cjk = estimate_tokens(text)
        report.files.append(FileStat(
            file=str(p.relative_to(base)),
            lines=text.count("\n") + (1 if text and not text.endswith("\n") else 0),
            chars=len(text), est_tokens=tokens, cjk_chars=cjk))

    rel = {p: str(p.relative_to(base)) for p in texts}

    # 1. Index over-limit: the index is loaded every session, so its
    #    size is a standing cost and long indexes get truncated.
    for p, text in texts.items():
        if p.name in INDEX_NAMES:
            lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
            tokens, _ = estimate_tokens(text)
            if lines > index_line_limit:
                report.findings.append(Finding(
                    "index-over-limit", "warn", rel[p],
                    f"index has {lines} lines (limit {index_line_limit}), "
                    f"~{tokens} est. tokens loaded every session",
                    "move detail into topic files and keep one line per entry"))
            else:
                report.findings.append(Finding(
                    "index-size", "info", rel[p],
                    f"index has {lines} lines, ~{tokens} est. tokens"))

    # 2. Broken references: markdown links and backticked .md paths
    #    that do not resolve relative to the referencing file or root.
    for p, text in texts.items():
        targets = set(MD_LINK_RE.findall(text)) | set(BACKTICK_PATH_RE.findall(text))
        for target in sorted(targets):
            if "://" in target or target.startswith(("#", "mailto:")):
                continue
            clean = target.split("#")[0]
            if not clean:
                continue
            if not ((p.parent / clean).exists() or (base / clean).exists()):
                report.findings.append(Finding(
                    "broken-reference", "warn", rel[p],
                    f"reference does not resolve: {target}"))

    # 3. Cross-file duplication: identical substantive lines, and
    #    duplicate frontmatter names.
    line_owners: dict[str, set[str]] = defaultdict(set)
    name_owners: dict[str, list[str]] = defaultdict(list)
    for p, text in texts.items():
        for line in text.splitlines():
            norm = line.strip().lstrip("-*#> ").strip()
            if len(norm) >= dup_min_chars:
                line_owners[norm].add(rel[p])
        m = FRONTMATTER_NAME_RE.search(text[:1024]) if text.startswith("---") else None
        if m:
            name_owners[m.group(1)].append(rel[p])
    for line, owners in sorted(line_owners.items()):
        if len(owners) > 1:
            report.findings.append(Finding(
                "duplicate-line", "warn", ", ".join(sorted(owners)),
                "same line kept in multiple files (they can drift apart)",
                line[:120]))
    for name, owners in sorted(name_owners.items()):
        if len(owners) > 1:
            report.findings.append(Finding(
                "duplicate-name", "warn", ", ".join(sorted(owners)),
                f"frontmatter name used more than once: {name}"))

    # 4. Stale dates: dated claims older than the threshold. A memory
    #    full of old dates is not wrong by itself; it is where outdated
    #    facts hide, so it is reported per file with the oldest date.
    for p, text in texts.items():
        dates = []
        for y, mo, d in DATE_RE.findall(text):
            try:
                dates.append(date(int(y), int(mo), int(d)))
            except ValueError:
                continue
        old = [d for d in dates if (today - d).days > stale_days]
        if old:
            report.findings.append(Finding(
                "stale-dates", "info", rel[p],
                f"{len(old)} date(s) older than {stale_days} days; "
                f"oldest {min(old).isoformat()}"))

    # 5. Token estimate is in FileStat / total; flag a heavy index
    #    separately because it is paid on every session start.
    return report


def render_markdown(report: Report) -> str:
    out = [
        "# memory-folder-checkup report",
        "",
        f"- root: `{report.root}`",
        f"- format: {report.format_hint}",
        f"- files: {len(report.files)}",
        f"- total estimated tokens: ~{report.total_est_tokens} "
        "(heuristic: CJK char ≈ 1 token, other chars ÷ 4)",
        "",
        "## Files",
        "",
        "| file | lines | chars | est. tokens | CJK chars |",
        "|---|---:|---:|---:|---:|",
    ]
    for f in report.files:
        out.append(f"| {f.file} | {f.lines} | {f.chars} | {f.est_tokens} | {f.cjk_chars} |")
    out += ["", "## Findings", ""]
    if not report.findings:
        out.append("No findings.")
    for sev in ("error", "warn", "info"):
        for f in report.findings:
            if f.severity == sev:
                line = f"- **{sev}** [{f.check}] `{f.file}` — {f.message}"
                if f.detail:
                    line += f" ({f.detail})"
                out.append(line)
    out.append("")
    return "\n".join(out)
