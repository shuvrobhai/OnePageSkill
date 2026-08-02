"""
OnePageSkill — bundle an Agent Skill folder into a single .md file.

Public API:
    bundle(input_dir=..., git_url=...) -> str   # returns bundled markdown
"""

from .resolver import SkillResolver, SkillResolverError, MultipleSkillsFoundError
from .packager import SkillBundler, BundleConfig, AssetPayload, FRONTMATTER_KEYS
from .cli import parse_args, main

__all__ = [
    "bundle",
    "SkillResolver",
    "SkillResolverError",
    "MultipleSkillsFoundError",
    "SkillBundler",
    "BundleConfig",
    "AssetPayload",
    "FRONTMATTER_KEYS",
    "parse_args",
    "main",
]


def bundle(
    input_dir: str = None,
    git_url: str = None,
    skill_dir_override: str = None,
    keep_dir: bool = False,
    exclude_dirs: set = None,
    embed_binaries: bool = False,
    max_embed_bytes: int = 200_000,
    output_path: str = None,
) -> str:
    """Bundle a skill directory or Git repo into a single Markdown string.

    Args:
        input_dir: Local path to an Agent Skill directory.
        git_url: GitHub URL (HTTPS or SSH) of a repo or skill path.
        skill_dir_override: Repo-relative path to the skill subdirectory.
        keep_dir: Keep temp clone directory (debug only).
        exclude_dirs: Directories to skip during scanning.
        embed_binaries: Embed binary assets as base64 data URIs.
        max_embed_bytes: Max file size for binary embedding.
        output_path: Where to write the result (also used to exclude from scan).

    Returns:
        The complete bundled Markdown content.
    """
    from pathlib import Path

    effective_output = Path(output_path).resolve() if output_path else None
    config = BundleConfig(
        exclude_dirs=exclude_dirs or set(),
        embed_binaries=embed_binaries,
        max_embed_bytes=max_embed_bytes,
        output_path=effective_output,
    )

    with SkillResolver.resolve(
        input_dir=input_dir,
        git_url=git_url,
        skill_dir_override=skill_dir_override,
        keep_dir=keep_dir,
        exclude_dirs=config.exclude_dirs,
    ) as skill_dir:
        effective_config = BundleConfig(
            exclude_dirs=config.exclude_dirs,
            embed_binaries=config.embed_binaries,
            max_embed_bytes=config.max_embed_bytes,
            output_path=effective_output or Path.cwd() / f"{skill_dir.name}_ops.md",
        )
        bundler = SkillBundler(skill_dir, effective_config)
        return bundler.bundle()