"""Skill bundling: scanning, encoding, and Markdown generation."""

import base64
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .resolver import SkillDirectory, DEFAULT_BINARY_SUFFIXES


# --- Configuration ---

FRONTMATTER_KEYS = (
    "version",
    "author",
    "license",
    "compatibility",
    "tools",
    "allowed-tools",
    "effort",
    "model",
    "max_turns",
    "kind",
    "disable-model-invocation",
)

DEFAULT_TEXT_SUFFIXES = {
    ".md", ".py", ".js", ".ts", ".json", ".yml", ".yaml",
    ".sh", ".bash", ".zsh", ".txt", ".toml", ".cfg", ".ini",
    ".xml", ".html", ".css", ".sql", ".csv", ".log", ".env",
    ".lock", ".rst", ".adoc", ".diff", ".patch", ".make", ".mk", ".gradle",
    ".properties", ".conf", ".config", ".xlsx",
}


class BundleConfig:
    """Encapsulates compiler configuration options."""

    def __init__(
        self,
        exclude_dirs: Optional[Set[str]] = None,
        exclude_files: Optional[Set[str]] = None,
        embed_binaries: bool = False,
        max_embed_bytes: int = 200_000,
        extra_binary_suffixes: Optional[Set[str]] = None,
        output_path: Optional[Path] = None,
    ):
        self.exclude_dirs = exclude_dirs or set()
        self.exclude_files = exclude_files or set()
        self.embed_binaries = embed_binaries
        self.max_embed_bytes = max_embed_bytes
        self.extra_binary_suffixes = extra_binary_suffixes or set()
        self.output_path = output_path

    @property
    def all_binary_suffixes(self) -> Set[str]:
        return DEFAULT_BINARY_SUFFIXES | self.extra_binary_suffixes

    @property
    def all_exclude_dirs(self) -> Set[str]:
        from .resolver import DEFAULT_EXCLUDE_DIRS
        return DEFAULT_EXCLUDE_DIRS | self.exclude_dirs

    @property
    def all_exclude_files(self) -> Set[str]:
        from .resolver import DEFAULT_EXCLUDE_FILES
        return DEFAULT_EXCLUDE_FILES | self.exclude_files


# --- Asset Payload ---

class AssetPayload:
    """Represents an inspected binary asset payload."""

    def __init__(
        self,
        relative_path: Path,
        mime_type: str,
        is_embedded: bool,
        data_uri: Optional[str],
        file_size_bytes: int,
    ):
        self.relative_path = relative_path
        self.mime_type = mime_type
        self.is_embedded = is_embedded
        self.data_uri = data_uri
        self.file_size_bytes = file_size_bytes


# --- Asset Encoder ---

class AssetEncoder:
    """Adapter responsible for inspecting and encoding binary assets."""

    MIME_TYPES: Dict[str, str] = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".pdf": "application/pdf",
        ".zip": "application/zip",
        ".mp3": "audio/mpeg",
        ".mp4": "video/mp4",
        ".wav": "audio/wav",
        ".woff": "font/woff",
        ".woff2": "font/woff2",
        ".ttf": "font/ttf",
        ".otf": "font/otf",
    }

    # Magic bytes for binary detection when extension is unreliable
    MAGIC_BYTES = {
        b"\x89PNG": "image/png",
        b"\xff\xd8\xff": "image/jpeg",
        b"GIF87a": "image/gif",
        b"GIF89a": "image/gif",
        b"RIFF": "image/webp",
        b"\x00\x00\x01\x00": "image/ico",
        b"%PDF": "application/pdf",
        b"PK\x03\x04": "application/zip",
        b"BM": "image/bmp",
    }

    @classmethod
    def detect_binary(cls, file_path: Path) -> bool:
        """Detect if a file is binary by checking magic bytes or unsafe suffixes."""
        suffix = file_path.suffix.lower()
        if suffix in DEFAULT_BINARY_SUFFIXES:
            return True

        # Fall back to magic bytes detection first (reads up to 8KB stream to avoid memory overload)
        try:
            with open(file_path, "rb") as f:
                raw = f.read(8192)
            for magic, _ in cls.MAGIC_BYTES.items():
                if raw.startswith(magic):
                    return True

            # Check for null bytes in first 8KB as a binary heuristic
            if b"\x00" in raw:
                return True
        except (OSError, IOError):
            pass

        # Only treat known text suffixes as text if no binary signals found
        if suffix in DEFAULT_TEXT_SUFFIXES:
            return False

        return False

    @classmethod
    def encode(cls, file_path: Path, skill_dir: Path, config: BundleConfig) -> AssetPayload:
        """Inspect and optionally encode a binary asset."""
        rel_path = file_path.relative_to(skill_dir)
        size = file_path.stat().st_size
        suffix = file_path.suffix.lower()

        # Try magic-byte MIME detection first, fall back to extension
        mime = cls._detect_mime(file_path) or cls.MIME_TYPES.get(suffix, "application/octet-stream")

        is_binary = cls.detect_binary(file_path)

        if config.embed_binaries and is_binary and size <= config.max_embed_bytes:
            raw_bytes = file_path.read_bytes()
            b64 = base64.b64encode(raw_bytes).decode("utf-8")
            data_uri = f"data:{mime};base64,{b64}"
            return AssetPayload(
                relative_path=rel_path,
                mime_type=mime,
                is_embedded=True,
                data_uri=data_uri,
                file_size_bytes=size,
            )

        return AssetPayload(
            relative_path=rel_path,
            mime_type=mime,
            is_embedded=False,
            data_uri=None,
            file_size_bytes=size,
        )

    @classmethod
    def _detect_mime(cls, file_path: Path) -> Optional[str]:
        """Detect MIME type from magic bytes if available."""
        try:
            with open(file_path, "rb") as f:
                raw = f.read(32)
            for magic, mime in cls.MAGIC_BYTES.items():
                if raw.startswith(magic):
                    return mime
        except (OSError, IOError):
            pass
        return None


# --- Skill Bundler ---

class SkillBundler:
    """Generates a single-page Markdown bundle from a resolved skill directory."""

    def __init__(self, skill_dir: SkillDirectory, config: Optional[BundleConfig] = None):
        self.skill_dir = skill_dir
        self.config = config or BundleConfig()

    def bundle(self) -> str:
        """Generate the complete bundled Markdown content."""
        skill_content = self.skill_dir.read_skill_md()
        text_files, binary_files = self._scan_files()
        frontmatter = self._parse_frontmatter(skill_content)

        parts: List[str] = []

        # 0. Frontmatter
        parts.append("---")
        emitted = set()
        if frontmatter.get("name"):
            parts.append(f"name: {frontmatter['name']}")
            emitted.add("name")
        if frontmatter.get("description"):
            parts.append(f'description: "{frontmatter["description"]}"')
            emitted.add("description")

        # Emit known FRONTMATTER_KEYS first
        for key in FRONTMATTER_KEYS:
            if frontmatter.get(key) and key not in emitted:
                val = frontmatter[key]
                if "\n" in val:
                    parts.append(f"{key}:\n{val}")
                else:
                    parts.append(f"{key}: {val}")
                emitted.add(key)

        # Preserve any additional custom top-level frontmatter keys
        for key, val in frontmatter.items():
            if key not in emitted and val:
                if "\n" in val:
                    parts.append(f"{key}:\n{val}")
                else:
                    parts.append(f"{key}: {val}")
                emitted.add(key)
        parts.append("---\n")

        parts.append(f"# Agent Skill Bundle: {self.skill_dir.name}\n")

        # 1. Table of Contents
        parts.append("## Table of Contents\n")
        parts.append(f"1. [Core SKILL.md Instructions](#{self._github_anchor('Core SKILL.md Instructions')})")
        toc_idx = 2

        if text_files:
            parts.append(f"{toc_idx}. [Bundled Files & Code](#{self._github_anchor('Bundled Files & Code')})")
            toc_idx += 1
            for f_path in text_files:
                rel = str(f_path.relative_to(self.skill_dir.path))
                parts.append(f"   - [{rel}](#{self._github_anchor(rel)})")

        processed_assets = [
            AssetEncoder.encode(f_path, self.skill_dir.path, self.config)
            for f_path in binary_files
        ]
        embedded = [a for a in processed_assets if a.is_embedded]
        skipped = [a for a in processed_assets if not a.is_embedded]

        if embedded:
            parts.append(f"{toc_idx}. [Embedded Binary Assets](#{self._github_anchor('Embedded Binary Assets')})")
            toc_idx += 1
            for asset in embedded:
                parts.append(f"   - [{asset.relative_path}](#{self._github_anchor(str(asset.relative_path))})")

        if skipped:
            parts.append(f"{toc_idx}. [Binary / Non-Text Assets](#{self._github_anchor('Binary / Non-Text Assets')})")
            for asset in skipped:
                parts.append(f"   - {asset.relative_path} (Binary/Excluded)")

        parts.append("")

        # 2. Core SKILL.md
        parts.append("## Core SKILL.md Instructions\n")
        body_content = self._strip_frontmatter(skill_content)
        fence = self._pick_fence(body_content)
        parts.append(f"{fence}markdown")
        parts.append(body_content)
        parts.append(f"{fence}\n")

        # 3. Text Files
        if text_files:
            parts.append("## Bundled Files & Code\n")
            for f_path in text_files:
                rel = str(f_path.relative_to(self.skill_dir.path))
                parts.append(f"### {rel}\n")
                content = self._read_text(f_path)
                lang = self._language_for(f_path.suffix.lower())
                fence = self._pick_fence(content)
                parts.append(f"{fence}{lang}")
                parts.append(content.strip())
                parts.append(f"{fence}\n")

        # 4. Embedded Binaries
        if embedded:
            parts.append("## Embedded Binary Assets\n")
            for asset in embedded:
                parts.append(f"### {asset.relative_path}\n")
                parts.append(f"![{asset.relative_path}]({asset.data_uri})\n")

        # 5. Skipped Binaries
        if skipped:
            parts.append("## Binary / Non-Text Assets\n")
            for asset in skipped:
                parts.append(f"- `{asset.relative_path}` (Binary format)")
            parts.append("")

        return "\n".join(parts)

    @staticmethod
    def _strip_frontmatter(content: str) -> str:
        return re.sub(r"^---\s*\n.*?\n---\s*\n", "", content, flags=re.DOTALL).strip()

    def _scan_files(self) -> Tuple[List[Path], List[Path]]:
        """Walk the skill directory, separating text and binary files."""
        text_files, binary_files = [], []
        output_resolved = self.config.output_path.resolve() if self.config.output_path else None

        for root, dirs, names in os.walk(self.skill_dir.path):
            dirs[:] = [d for d in dirs if d.strip() not in self.config.all_exclude_dirs]
            root_path = Path(root)
            exclude_file_lowers = {f.lower() for f in self.config.all_exclude_files}
            for name in sorted(names):
                if name.strip().lower() in exclude_file_lowers:
                    continue
                file_path = root_path / name
                if output_resolved and file_path.resolve() == output_resolved:
                    continue
                if file_path.resolve() == self.skill_dir.skill_md_path.resolve():
                    continue

                if AssetEncoder.detect_binary(file_path):
                    binary_files.append(file_path)
                else:
                    text_files.append(file_path)

        text_files.sort(key=lambda p: str(p))
        binary_files.sort(key=lambda p: str(p))
        return text_files, binary_files

    @staticmethod
    def _read_text(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            return f"Error reading file: {e}"

    @staticmethod
    def _parse_frontmatter(skill_content: str) -> Dict[str, str]:
        fields = {}
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n", skill_content, re.DOTALL)
        if not m:
            return fields
        current_key = None
        for line in m.group(1).splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if ":" in line and not line.startswith(" ") and not line.startswith("\t"):
                key, _, value = line.partition(":")
                key = key.strip()
                val = value.strip().strip("\"'")
                current_key = key
                if val:
                    fields[key] = val
                else:
                    fields[key] = ""
            elif current_key and (stripped.startswith("-") or line.startswith(" ") or line.startswith("\t")):
                if fields[current_key]:
                    fields[current_key] += "\n" + line
                else:
                    fields[current_key] = line
        return fields

    @staticmethod
    def _pick_fence(content: str) -> str:
        max_run = 0
        run = 0
        for ch in content:
            if ch == "`":
                run += 1
                max_run = max(max_run, run)
            else:
                run = 0
        return "`" * max(3, max_run + 1)

    @staticmethod
    def _github_anchor(heading: str) -> str:
        lower = heading.lower().replace(".", "-").replace("(", "").replace(")", "").replace(":", "").replace(" ", "-").strip()
        slug = re.sub(r"[^a-z0-9-]+", "", lower)
        slug = re.sub(r"-+", "-", slug).strip("-")
        return slug or "section"

    @staticmethod
    def _language_for(suffix: str) -> str:
        return {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".json": "json",
            ".sh": "bash",
            ".bash": "bash",
            ".zsh": "bash",
            ".yml": "yaml",
            ".yaml": "yaml",
            ".md": "markdown",
            ".toml": "toml",
            ".cfg": "ini",
            ".ini": "ini",
            ".conf": "conf",
            ".xml": "xml",
            ".html": "html",
            ".css": "css",
            ".sql": "sql",
            ".csv": "csv",
            ".diff": "diff",
            ".patch": "diff",
            ".make": "makefile",
            ".mk": "makefile",
            ".gradle": "groovy",
            ".properties": "properties",
            ".env": "bash",
            ".lock": "json",
        }.get(suffix, "")