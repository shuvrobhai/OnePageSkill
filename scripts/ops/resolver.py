"""Skill resolution: local discovery and remote Git fetching."""

import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
from pathlib import Path
from typing import List, Optional, Set, Tuple


# --- Domain Exceptions ---

class SkillResolverError(Exception):
    """Base domain exception for errors during skill resolution."""
    pass


class MultipleSkillsFoundError(SkillResolverError):
    """Raised when multiple candidate SKILL.md files are found without an explicit skill_dir override."""
    def __init__(self, matches: List[str]):
        self.matches = matches
        listing = "\n".join(f"  - {m}" for m in matches[:20])
        super().__init__(
            "Multiple skills found. Pass --skill-dir with one of these:\n" + listing
        )


# --- Constants ---

DEFAULT_EXCLUDE_DIRS = {
    ".git", "__pycache__", "node_modules", "venv", ".venv",
    "tests", "test", "specs", ".pytest_cache", ".openclaude", ".idea", ".vscode"
}
DEFAULT_EXCLUDE_FILES = {
    "openai.yaml", "readme.md", "readme.txt", "readme", "context.md",
    "contributing.md", "changelog.md", "license", "license.md", "notice",
    ".gitignore", ".gitattributes", ".ds_store", ".editorconfig", ".prettierrc",
    ".eslintrc", ".npmignore", ".dockerignore", ".env.example"
}
DEFAULT_BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf",
    ".zip", ".webp", ".svg", ".mp3", ".mp4", ".wav",
    ".avi", ".mov", ".woff", ".woff2", ".ttf", ".eot",
    ".otf", ".cur", ".raw", ".exr", ".tga", ".bmp",
}

# Recognised Git hosting patterns for URL parsing
GITHUB_HOSTS = {"github.com", "www.github.com", "raw.githubusercontent.com"}

# Suffixes that indicate a file is binary and should not be scanned as text
TEXT_UNSAFE_SUFFIXES = {".pyc", ".pyo", ".so", ".dll", ".exe", ".bin", ".dat", ".db", ".sqlite", ".pkl", ".npz", ".npy"}


# --- Git URL Parsing ---

def _is_git_host(host: str, host_set: set) -> bool:
    """Check if a hostname matches a known Git hosting domain."""
    host_lower = host.lower()
    return any(
        host_lower == suffix or host_lower.endswith("." + suffix)
        for suffix in host_set
    )


def _parse_git_url(url: str) -> Tuple[str, Optional[str], Optional[str], str]:
    """Parse a Git URL into (clone_url, ref, subdir_hint, repo_id).

    Supports:
      - GitHub: https://github.com/owner/repo, https://github.com/owner/repo/tree/ref/path
      - GitHub SSH: git@github.com:owner/repo.git
      - file:// URIs for local repos
    """
    url = url.strip()
    subdir_hint = None
    ref = None

    # --- SSH URLs (git@host:path) ---
    if url.startswith("git@") or url.startswith("ssh://git@"):
        cleaned = url.replace("ssh://", "").replace("git@", "")
        host, _, path = cleaned.partition(":")
        if not _is_git_host(host, GITHUB_HOSTS):
            raise SkillResolverError(f"Unsupported git host '{host}'. Only GitHub is supported.")
        path = path.rstrip("/").rstrip(".git")
        clone_url = f"git@{host}:{path}"
        repo_id = path
        return clone_url, ref, subdir_hint, repo_id

    # --- file:// URLs for local repos ---
    if url.startswith("file://"):
        local_path = url[7:]
        if not local_path:
            raise SkillResolverError(f"Empty file:// URL: {url}")
        return local_path, ref, subdir_hint, Path(local_path).name

    # --- HTTPS URLs with path fragments (/tree/, /blob/) ---
    # GitHub uses /tree/<ref>/path  or  /blob/<ref>/path

    fragment = None
    for fragment_key in ("/tree/", "/blob/"):
        if fragment_key in url:
            head, _, tail = url.partition(fragment_key)
            url = head
            tail_parts = [p for p in tail.split("/") if p]
            if tail_parts:
                ref = tail_parts[0]
                subdir_hint = "/".join(tail_parts[1:]) if len(tail_parts) > 1 else None
            break

    # Clean up trailing /skill.md hints from subdir_hint
    if subdir_hint:
        subdir_hint = subdir_hint.rstrip("/")
        if subdir_hint.lower().endswith("/skill.md"):
            subdir_hint = subdir_hint[:-9]
        elif subdir_hint.lower() == "skill.md":
            subdir_hint = None

    url = url.rstrip("/")
    if "://" not in url:
        url = "https://" + url

    parsed = urllib.parse.urlsplit(url)
    host = parsed.netloc
    path = parsed.path.strip("/").rstrip(".git")

    if not _is_git_host(host, GITHUB_HOSTS):
        raise SkillResolverError(f"Unsupported git host '{host}'. Only GitHub is supported.")

    clone_url = f"https://github.com/{path}.git"

    parts = [p for p in path.split("/") if p]
    if len(parts) < 2:
        raise SkillResolverError(f"Could not determine repo owner/name from: {url}")

    repo_id = f"{parts[0]}/{parts[1]}"
    return clone_url, ref, subdir_hint, repo_id


# --- SkillDirectory Context Manager ---

class SkillDirectory:
    """Context-managed object representing a resolved local skill workspace."""

    def __init__(
        self,
        path: Path,
        name: str,
        skill_md_path: Path,
        tmp_root: Optional[Path] = None,
        keep_dir: bool = False,
    ):
        self.path = path.resolve()
        self.name = name
        self.skill_md_path = skill_md_path.resolve()
        self._tmp_root = tmp_root
        self._keep_dir = keep_dir

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._tmp_root and not self._keep_dir:
            shutil.rmtree(self._tmp_root, ignore_errors=True)

    def read_skill_md(self) -> str:
        try:
            return self.skill_md_path.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            raise SkillResolverError(
                f"Error reading SKILL.md at '{self.skill_md_path}': {e}"
            ) from e


# --- SkillResolver ---

class SkillResolver:
    """Resolves a skill directory from a local path or remote Git URL."""

    @classmethod
    def resolve(
        cls,
        input_dir: Optional[str] = None,
        git_url: Optional[str] = None,
        skill_dir_override: Optional[str] = None,
        keep_dir: bool = False,
        exclude_dirs: Optional[Set[str]] = None,
    ) -> SkillDirectory:
        exclude_dirs = exclude_dirs or DEFAULT_EXCLUDE_DIRS

        if bool(input_dir) == bool(git_url):
            raise SkillResolverError("Pass exactly one of input_dir or git_url.")

        if git_url:
            return cls._fetch_from_remote(git_url, skill_dir_override, keep_dir, exclude_dirs)

        return cls._resolve_local(Path(input_dir), skill_dir_override, exclude_dirs)

    @classmethod
    def _resolve_local(
        cls,
        local_dir: Path,
        skill_dir_override: Optional[str],
        exclude_dirs: Set[str],
    ) -> SkillDirectory:
        if not local_dir.exists() or not local_dir.is_dir():
            raise SkillResolverError(
                f"Input directory '{local_dir}' does not exist or is not a directory."
            )

        if skill_dir_override:
            target = (local_dir / skill_dir_override).resolve()
            if not target.is_dir():
                raise SkillResolverError(f"Skill subdirectory '{skill_dir_override}' not found.")
            skill_md = cls._find_skill_md(target)
            return SkillDirectory(target, target.name, skill_md)

        # Walk to find SKILL.md (case-insensitive)
        matches = []
        for root, dirs, files in os.walk(local_dir):
            dirs[:] = [d for d in dirs if d not in exclude_dirs]
            for f in files:
                if f.lower() == "skill.md":
                    matches.append(str(Path(root)))
                    break  # one SKILL.md per directory is enough
        matches.sort()

        if not matches:
            raise SkillResolverError(f"No SKILL.md found anywhere under '{local_dir}'.")
        if len(matches) > 1:
            raise MultipleSkillsFoundError(matches)

        matched_dir = Path(matches[0])
        skill_md = cls._find_skill_md(matched_dir)
        return SkillDirectory(matched_dir, matched_dir.name, skill_md)

    @classmethod
    def _fetch_from_remote(
        cls,
        git_url: str,
        skill_dir_override: Optional[str],
        keep_dir: bool,
        exclude_dirs: Set[str],
    ) -> SkillDirectory:
        clone_url, ref, subdir_hint, _ = _parse_git_url(git_url)
        subdir_hint = skill_dir_override or subdir_hint

        tmp_root = Path(tempfile.mkdtemp(prefix="1page-skill-"))
        repo_dir = tmp_root / "repo"

        try:
            base = ["clone", "--depth", "1", "--single-branch", "--filter=blob:none"]
            if ref:
                base += ["--branch", ref]
            cls._run_git([*base, clone_url, str(repo_dir)])

            if subdir_hint:
                cls._run_git(
                    ["sparse-checkout", "set", "--cone", subdir_hint],
                    cwd=repo_dir,
                )

            resolved_skill = cls._resolve_local(repo_dir, subdir_hint, exclude_dirs)
            return SkillDirectory(
                path=resolved_skill.path,
                name=resolved_skill.name,
                skill_md_path=resolved_skill.skill_md_path,
                tmp_root=tmp_root,
                keep_dir=keep_dir,
            )
        except Exception:
            shutil.rmtree(tmp_root, ignore_errors=True)
            raise

    @staticmethod
    def _find_skill_md(directory: Path) -> Path:
        skill_md = directory / "SKILL.md"
        if skill_md.exists() and skill_md.is_file():
            return skill_md
        for f in directory.iterdir():
            if f.name.lower() == "skill.md" and f.is_file():
                return f
        raise SkillResolverError(f"No SKILL.md found in directory '{directory}'.")

    @staticmethod
    def _run_git(args_list: List[str], cwd: Optional[Path] = None) -> str:
        try:
            proc = subprocess.run(
                ["git", *args_list],
                cwd=cwd,
                capture_output=True,
                text=True,
                check=False,
            )
        except FileNotFoundError as e:
            raise SkillResolverError("'git' CLI is required for remote URLs but was not found.") from e
        if proc.returncode != 0:
            raise SkillResolverError(f"git {' '.join(args_list)} failed: {proc.stderr.strip()}")
        return proc.stdout.strip()