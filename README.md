# memory-folder-checkup

**ローカルで読むだけ。外へ送らない・書き換えない。**
**Reads locally only. Sends nothing, rewrites nothing.**

A read-only health check for the markdown memory files that AI agents
accumulate over months of use: a `MEMORY.md` index plus topic files
(Claude Code auto-memory style), or `MEMORY.md` plus daily logs under
`memory/YYYY-MM-DD.md` (OpenClaw style). Long-lived memory quietly
degrades — the index outgrows what gets loaded, links rot, the same
fact is kept in two files and drifts, dated claims go stale. This tool
measures those things and prints a report. It never edits your files,
never calls an LLM, and never touches the network.

長期運用したAIエージェントの記憶ファイル（`MEMORY.md` の索引＋話題別
ファイル、日次ログなど）を、読むだけで診断するCLIです。索引の肥大、
壊れた参照、ファイル横断の重複、古い日付、日本語を過小評価しない
トークン推定を測って報告します。書き換え・自動修正・LLM呼び出し・
通信は一切しません。

## Usage / 使い方

```bash
pip install memory-folder-checkup   # or run from a checkout, see below
memory-folder-checkup ~/.claude/projects/<project>/memory
memory-folder-checkup ./memory --format json
memory-folder-checkup . --index-line-limit 200 --stale-days 180
```

From a checkout without installing:

```bash
PYTHONPATH=src python3 -m memory_folder_checkup examples/claude-code-memory
```

## What it checks / 検査項目

| Check | What it means |
|---|---|
| `index-over-limit` | `MEMORY.md` exceeds the line limit (default 200). The index is loaded every session, so its size is a standing cost and over-long indexes risk truncation. |
| `broken-reference` | A markdown link or backticked `` `path.md` `` reference that does not resolve to a file. |
| `duplicate-line` | The same substantive line kept in multiple files — copies that can drift apart. |
| `duplicate-name` | Two topic files declaring the same frontmatter `name`. |
| `stale-dates` | Dates older than `--stale-days` (default 180), reported per file with the oldest date. Old dates are where outdated facts hide. |
| token estimate | Per-file and total estimated tokens. Heuristic: each CJK character ≈ 1 token, other characters ÷ 4 — so Japanese memory is not under-counted the way chars/4 alone would. It is an estimate, labeled as one. |

Output is Markdown by default, `--format json` for tooling/CI.
Exit code is 0 unless a file could not be read (1) or the path does
not exist (2). Warnings do not fail the run; read the report.

## Examples / 例

`examples/` contains two fictional memory sets (all data invented):

- `examples/claude-code-memory/` — index + frontmatter topic files,
  with a deliberately broken link, a duplicated line, and a stale date.
- `examples/openclaw-memory/` — `MEMORY.md` + `memory/` daily log,
  including Japanese text for the token estimate.

## Roadmap

- Codex memory format support, once that format settles.
- Index entry count vs. topic-file coverage (orphan topic files).
- Optional CI mode that fails on warnings.

## License

MIT. See [LICENSE](LICENSE).
