---
name: OnePageSkill
description: Bundles an Agent Skill directory or GitHub repository into a single, token-optimized, re-loadable Markdown file. Automatically excludes non-essential runtime files (openai.yaml, README.md, tests). Use when bundling skills, creating single-page skill exports, sharing skills, or when requested to run /OnePageSkill.
metadata:
  version: 2.1.0
  author: shuvrobhai
---

# OnePageSkill

Bundles an Agent Skill directory (or remote GitHub repository) into a single, token-optimized, re-loadable Markdown file.

## Quick start

```bash
# Bundle a local folder (defaults output to <skill_dir>/<dir_name>_ops.md)
python3 scripts/ops/__main__.py -i ./my-skill

# Bundle from GitHub (HTTPS or SSH)
python3 scripts/ops/__main__.py -u https://github.com/owner/repo
```

## Bundling Workflow

Follow this step-by-step checklist when executing a bundling task:

```
Bundling Checklist:
- [ ] 1. Identify target skill (local directory path or GitHub URL)
- [ ] 2. Verify target directory contains a valid SKILL.md
- [ ] 3. Run bundler script with required options
- [ ] 4. Confirm default exclusions (tests, openai.yaml, README.md)
- [ ] 5. Verify generated bundle output path and frontmatter identity
```

### 1. Local Folder Bundling

```bash
python3 scripts/ops/__main__.py -i /path/to/my-skill
```
*Output*: Generates `/path/to/my-skill/my-skill_ops.md` by default.

### 2. GitHub Repository Bundling

```bash
# Public or HTTPS URL
python3 scripts/ops/__main__.py -u https://github.com/owner/repo

# Subdirectory inside a repository
python3 scripts/ops/__main__.py -u https://github.com/owner/repo/tree/main/skills/brainstorming

# SSH URL
python3 scripts/ops/__main__.py -u git@github.com:owner/repo.git
```

## Options Matrix

| Flag | Default | Description |
| :--- | :--- | :--- |
| `-i`, `--input-dir` | — | Path to local Agent Skill folder |
| `-u`, `--git-url` | — | GitHub URL (HTTPS or SSH) |
| `--skill-dir` | `auto` | Subdirectory path when repository has multiple skills |
| `-o`, `--output-file` | `auto` | Output path (default: `<skill_dir>/<dir_name>_ops.md`) |
| `--exclude-dirs` | `.git,__pycache__,node_modules,venv,tests,...` | Comma-separated directories to skip |
| `--exclude-files` | `openai.yaml,readme.md,readme.txt,.ds_store` | Comma-separated filenames to skip |
| `--embed-binaries` | `false` | Embed small binary assets as base64 data URIs |
| `--max-embed-bytes` | `200000` | Max byte threshold per embedded binary asset |
| `--keep-dir` | `false` | Retain temporary git clone directory (debug mode) |

## Default Exclusions

To maximize LLM token efficiency, the bundler automatically skips non-runtime files:
- **Excluded Directories**: `.git`, `__pycache__`, `node_modules`, `venv`, `.venv`, `tests`, `test`, `specs`, `.pytest_cache`
- **Excluded Files**: `openai.yaml`, `README.md`, `README.txt`, `README`, `.DS_Store`

## Binary Asset Detection

Magic-byte detection inspects raw byte streams (up to 8KB) to classify binaries (PDFs, images, archives) regardless of file extensions. Small binaries under `--max-embed-bytes` are embedded as base64 data URIs when `--embed-binaries` is enabled.

## Re-loading Skill Bundles

The output `.md` file retains the original skill's top-level YAML frontmatter identity, making it a fully re-loadable Agent Skill in any environment supporting the Agent Skill protocol.