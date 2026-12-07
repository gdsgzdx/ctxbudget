# ctxbudget

Check how many tokens your repo's AI agent instruction files (`AGENTS.md`, `CLAUDE.md`, `SKILL.md`, `_index.md`) burn before the agent even starts working—and fail fast when they blow past your budget.

![ctxbudget terminal demo](assets/demo.svg)

## What Problem Does This Solve?

Modern coding agents (Claude Code, Codex, Cursor, Copilot, and ICM workspaces like [RinDig/icm-architect](https://github.com/RinDig/icm-architect)) automatically load markdown instruction and catalog files at startup.

Over time, those files silently grow until every single turn wastes thousands of tokens before the model reads one line of your code:

| What happens in your repo | Why it hurts | What `ctxbudget` tells you |
| :--- | :--- | :--- |
| `_index.md` grows to 300+ notes | Burns ~5,000–28,000 tokens every step | Flags `_index.md` as `OVER` (+tokens over `--max-file`) |
| `AGENTS.md` + `CLAUDE.md` + `SKILL.md` pile up | Combined startup context exceeds 8,000 tokens | Flags `TOTAL` as `OVER` and exits with code `1` |
| A trimmed workspace stays lean | Fast turns, less context distraction | Prints `OK` and exits with code `0` |

`ctxbudget` scans your repo's agent context files (respecting `.gitignore`), estimates each file's token weight, prints a clear budget bar, and exits with code `1` when any file or the total exceeds your limit.

## Quick Start

Requires Python 3.9+. Zero third-party dependencies.

```bash
git clone https://github.com/gdsgzdx/ctxbudget.git
cd ctxbudget
python ctxbudget.py examples/bloated-repo
```

> `examples/bloated-repo` intentionally contains an oversized `_index.md` (over 4,000 tokens) so you can see how `ctxbudget` flags over-budget files and exits with code `1`.
> Run `python ctxbudget.py examples/lean-repo` to see a passing check (`OK`, exit code `0`).

Scan your own repository (or emit JSON for CI / pre-commit / agent hooks):

```bash
python ctxbudget.py .
python ctxbudget.py . --max-file 3000 --max-total 8000 --follow-links --json
```

## Using It With a Coding Agent

Add one line to your `AGENTS.md`, `CLAUDE.md`, or CI workflow:

```markdown
After editing AGENTS.md, SKILL.md, or _index.md files, run `python ctxbudget.py .` and split or trim any file flagged `OVER` until it exits 0.
```

## Scanned Files

By default, `ctxbudget` scans these files recursively (skipping `.git`, `node_modules`, build/venv folders, and patterns in `.gitignore`):

- `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `SKILL.md`, `CONTEXT.md`
- `_index.md` and `_index-*.md` (ICM catalogs)
- `.cursorrules`, `.windsurfrules`, `copilot-instructions.md`

You can also pass specific file paths directly, or enable `--follow-links` to include local `.md` files linked from those context files.

## Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--max-file <int>` | `4000` | Maximum allowed estimated tokens per file |
| `--max-total <int>` | `8000` | Maximum allowed estimated tokens across all scanned files |
| `--follow-links` | off | Also include relative `.md` files linked inside scanned context files (1 hop) |
| `--json` | off | Print machine-readable JSON report for CI and coding agents |
| `--color <mode>` | `auto` | ANSI terminal colors: `auto` (TTY only, respects `NO_COLOR`), `always`, or `never` |
| `--no-gitignore` | off | Do not filter paths using `.gitignore` |

## Exit Codes

- `0` — Every file and total token count are within budget.
- `1` — One or more files or the total exceeded the configured token budget.
- `2` — Missing target path or invalid CLI arguments.

## Known Limitations

- **Heuristic token count, not exact BPE**: Estimates tokens as `cjk_chars / 1.5 + non_cjk_chars / 4.0` so the tool stays 100% zero-dependency. Expect roughly ±10–15% variance compared to `tiktoken` or Anthropic/Gemini model tokenizers.
- **Static file scan only**: Checks files on disk; does not know which specific files your IDE/agent harness actually injects on a given turn (for example, subdirectory `SKILL.md` files may be lazy-loaded by some agents).
- **1-hop relative link following**: `--follow-links` follows direct relative Markdown links (`[text](file.md)`) one level deep and skips URLs, anchors, and missing files.
- **Simple `.gitignore` matching**: Supports standard comment, negation-free glob, and directory patterns from the root `.gitignore`, not full nested `.gitignore` negation semantics.
