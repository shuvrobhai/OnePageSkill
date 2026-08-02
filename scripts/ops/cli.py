"""CLI entry point for the bundle_skill package."""

import argparse
import sys
from pathlib import Path

from .resolver import SkillResolver, DEFAULT_EXCLUDE_DIRS
from .packager import BundleConfig, SkillBundler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Bundle an Agent Skill directory (SKILL.md, scripts, references, "
            "assets) into a single, re-loadable Markdown file."
        ),
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="""
Examples:
  python3 scripts/ops/__main__.py -i ./my-skill -o ./my-skill-bundled.md
  python3 scripts/ops/__main__.py -u https://github.com/owner/repo -o ./bundle.md
  python3 scripts/ops/__main__.py -u https://github.com/owner/repo/tree/main/skills/foo -o ./bundle.md
  python3 scripts/ops/__main__.py -u git@github.com:owner/repo.git -o ./bundle.md
""",
    )
    parser.add_argument(
        "-i", "--input-dir", type=str, default=None,
        help="Path to a local Agent Skill directory to bundle.",
    )
    parser.add_argument(
        "-u", "--git-url", type=str, default=None,
        help="Git URL (GitHub or SSH) of a repo or skill subdirectory.",
    )
    parser.add_argument(
        "--skill-dir", type=str, default=None,
        help="Repo-relative path to the target skill's subdirectory.",
    )
    parser.add_argument(
        "--keep-dir", action="store_true",
        help="Keep the temporary clone directory after bundling from GitHub (debug).",
    )
    parser.add_argument(
        "-o", "--output-file", type=str,
        help="Path to the output Markdown file (default: <input_dir_name>_ops.md).",
    )
    parser.add_argument(
        "--exclude-dirs", type=str,
        default=",".join(sorted(DEFAULT_EXCLUDE_DIRS)),
        help="Comma-separated list of directories to exclude.",
    )
    parser.add_argument(
        "--exclude-files", type=str, default="",
        help="Comma-separated list of file names to exclude.",
    )
    parser.add_argument(
        "--embed-binaries", action="store_true",
        help="Embed binary assets as inline base64 data URIs.",
    )
    parser.add_argument(
        "--max-embed-bytes", type=int, default=200_000,
        help="Max size in bytes for a binary file to be embedded (default: 200000).",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    exclude_dirs = set(d.strip() for d in args.exclude_dirs.split(",") if d.strip())
    exclude_files = set(f.strip() for f in args.exclude_files.split(",") if f.strip())
    output_path = args.output_file

    config = BundleConfig(
        exclude_dirs=exclude_dirs,
        exclude_files=exclude_files,
        embed_binaries=args.embed_binaries,
        max_embed_bytes=args.max_embed_bytes,
        output_path=Path(output_path).resolve() if output_path else None,
    )

    try:
        with SkillResolver.resolve(
            input_dir=args.input_dir,
            git_url=args.git_url,
            skill_dir_override=args.skill_dir,
            keep_dir=args.keep_dir,
            exclude_dirs=exclude_dirs,
        ) as skill_dir:
            effective_output = (
                Path(output_path).resolve()
                if output_path
                else skill_dir.path / f"{skill_dir.name}_ops.md"
            )
            effective_config = BundleConfig(
                exclude_dirs=config.exclude_dirs,
                exclude_files=config.exclude_files,
                embed_binaries=config.embed_binaries,
                max_embed_bytes=config.max_embed_bytes,
                output_path=effective_output,
            )

            bundler = SkillBundler(skill_dir, effective_config)
            markdown_bundle = bundler.bundle()

            effective_output.parent.mkdir(parents=True, exist_ok=True)
            effective_output.write_text(markdown_bundle, encoding="utf-8")
            print(f"Successfully bundled skill '{skill_dir.name}' into '{effective_output}'", file=sys.stderr)
            print(effective_output)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()