# OnePageSkill

Convert an Agent Skill folder into a single, re-loadable Markdown document — supports local directories and GitHub URLs (HTTPS or SSH).

## Quick start

```bash
# Bundle a local skill directory
python3 scripts/ops/__main__.py -i ./my-skill -o my-skill-ops.md

# Bundle from GitHub
python3 scripts/ops/__main__.py -u https://github.com/owner/repo -o out.md
```

## What it does

1. **Resolves** the skill directory — local path or remote Git clone (blobless, shallow).
2. **Scans** all files, classifying them as text or binary using magic-byte detection.
3. **Bundles** everything into a single Markdown file with:
   - YAML frontmatter (name, description, version, license, compatibility, allowed-tools)
   - Table of Contents with GitHub-style anchors
   - The original `SKILL.md` in a fenced codeblock
   - All text files (scripts, templates, references) under their paths
   - Binary assets either embedded as base64 data URIs or listed with recovery paths

## Options

| Flag | Default | Description |
|------|---------|-------------|
| `-i`, `--input-dir` | — | Local skill directory |
| `-u`, `--git-url`     | —          | GitHub URL (HTTPS or SSH) |
| `--skill-dir` | auto | Repo-relative skill subdirectory |
| `--keep-dir` | false | Keep temp clone (debug) |
| `-o`, `--output-file` | auto | Output file path (default: `<skill_dir>/<input_dir_name>_ops.md`) |
| `--exclude-dirs` | `.git,__pycache__,node_modules,venv,.venv` | Skip these directories |
| `--embed-binaries` | false | Embed binaries as base64 |
| `--max-embed-bytes` | `200000` | Max size for embedded binary |

## Re-loadable bundles

The output `.md` file can be re-loaded as an Agent Skill — the frontmatter preserves the original skill identity so it works in any context that supports the skill format.
