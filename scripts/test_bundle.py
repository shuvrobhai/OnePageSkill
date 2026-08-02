#!/usr/bin/env python3
"""Tests for the OnePageSkill bundler."""

import os
import sys
import tempfile
import textwrap
from pathlib import Path

# Ensure scripts/ is on the path
THIS_SCRIPT = Path(__file__).resolve()
SCRIPTS_DIR = THIS_SCRIPT.parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from ops.resolver import SkillResolver, SkillResolverError, MultipleSkillsFoundError, SkillDirectory
from ops.packager import AssetEncoder, BundleConfig, SkillBundler


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_skill_dir(path: Path):
    """Create a minimal skill directory for testing."""
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text(
        textwrap.dedent("""\
        ---
        name: test-skill
        description: A test skill for bundling
        version: 1.0.0
        ---
        # Test Skill

        This is a test skill.
        """),
        encoding="utf-8",
    )
    (path / "helper.sh").write_text("#!/bin/bash\necho hello\n", encoding="utf-8")
    return path


def run_test(name: str, condition: bool, msg: str = ""):
    status = "PASS" if condition else "FAIL"
    prefix = f"[{status}] {name}"
    if msg:
        prefix += f" — {msg}"
    print(prefix)
    return condition


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_frontmatter_preservation():
    """The bundle frontmatter carries name, description, and version."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = make_skill_dir(Path(td) / "test-skill")
        config = BundleConfig()
        bundler = SkillBundler(
            SkillDirectory(skill_dir, skill_dir.resolve().name, skill_dir / "SKILL.md"),
            config,
        )
        output = bundler.bundle()

    assert "name: test-skill" in output, "Missing skill name in frontmatter"
    assert 'description: "A test skill for bundling"' in output, "Missing description in frontmatter"
    assert "version: 1.0.0" in output, "Missing version in frontmatter"
    assert "# Test Skill" in output, "Missing SKILL.md title in bundle"
    assert "echo hello" in output, "Missing script content in bundle"
    print("[PASS] test_frontmatter_preservation")


def test_local_bundle():
    """Bundle a local directory and verify the output."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = make_skill_dir(Path(td) / "my-skill")
        config = BundleConfig()
        bundler = SkillBundler(
            SkillDirectory(skill_dir, skill_dir.resolve().name, skill_dir / "SKILL.md"),
            config,
        )
        output = bundler.bundle()

    assert "## Table of Contents" in output, "Missing table of contents"
    assert "## Core SKILL.md Instructions" in output, "Missing core instructions section"
    assert "## Bundled Files & Code" in output, "Missing bundled files section"
    assert "helper.sh" in output, "Missing script file in bundle"
    assert "## Bundled Files & Code" in output
    print("[PASS] test_local_bundle")


def test_binary_magic_byte_detection():
    """Magic bytes detect binary files even without standard extensions."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = Path(td) / "binary-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("---\nname: binary-test\n---\n# Binary Test\n", encoding="utf-8")

        # Write a valid PNG magic header (first 8 bytes) but with .txt extension
        png_magic = b'\x89PNG\r\n\x1a\n'
        fake_png = skill_dir / "asset.txt"
        fake_png.write_bytes(png_magic + b"\x00" * 100)

        assert AssetEncoder.detect_binary(fake_png), "PNG magic bytes not detected for .txt file"
        print("[PASS] test_binary_magic_byte_detection")


def test_exclude_dirs():
    """Excluded directories are skipped during scanning."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = Path(td) / "excl-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("---\nname: excl-test\n---\n# Excl Test\n", encoding="utf-8")
        (skill_dir / "code.py").write_text("print('hi')\n", encoding="utf-8")
        (skill_dir / "__pycache__").mkdir()
        (skill_dir / "__pycache__" / "code.pyc").write_text("compiled", encoding="utf-8")
        (skill_dir / ".git").mkdir()
        (skill_dir / ".git" / "config").write_text("git config", encoding="utf-8")

        config = BundleConfig(exclude_dirs={"__pycache__", ".git"})
        bundler = SkillBundler(
            SkillDirectory(skill_dir, skill_dir.resolve().name, skill_dir / "SKILL.md"),
            config,
        )
        output = bundler.bundle()

        assert "__pycache__" not in output, "__pycache__ should be excluded"
        assert ".git" not in output, ".git should be excluded"
        assert "code.py" in output, "code.py should be included"
        print("[PASS] test_exclude_dirs")


def test_embed_binaries():
    """With embed-binaries, small binary files are inline base64."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = Path(td) / "embed-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("---\nname: embed-test\n---\n# Embed Test\n", encoding="utf-8")

        # Write a tiny valid PNG (magic bytes + minimal data)
        png = skill_dir / "icon.png"
        png.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 50)

        config = BundleConfig(embed_binaries=True, max_embed_bytes=200_000)
        bundler = SkillBundler(
            SkillDirectory(skill_dir, skill_dir.resolve().name, skill_dir / "SKILL.md"),
            config,
        )
        output = bundler.bundle()

        assert "data:image/png;base64," in output, "Embedded PNG not found as base64 data URI"
        assert "icon.png" in output, "icon.png path not in output"
        print("[PASS] test_embed_binaries")


def test_github_url_parsing():
    """GitHub URLs are parsed correctly."""
    from ops.resolver import _parse_git_url

    clone_url, ref, subdir, repo_id = _parse_git_url(
        "https://github.com/owner/repo/tree/main/skills/brainstorming"
    )
    assert "github.com" in clone_url, f"Bad clone URL: {clone_url}"
    assert ref == "main", f"Bad ref: {ref}"
    assert subdir == "skills/brainstorming", f"Bad subdir: {subdir}"
    assert repo_id == "owner/repo", f"Bad repo_id: {repo_id}"
    print("[PASS] test_github_url_parsing")


def test_non_github_url_rejected():
    """Non-GitHub hosts (e.g. GitLab) are rejected."""
    from ops.resolver import SkillResolverError, _parse_git_url

    for url in (
        "https://gitlab.com/owner/repo/-/tree/v1/skills/brainstorming",
        "https://bitbucket.org/owner/repo/src/main/skills/brainstorming",
        "git@gitlab.com:owner/repo.git",
    ):
        try:
            _parse_git_url(url)
        except SkillResolverError as e:
            assert "Only GitHub is supported" in str(e), f"Bad error: {e}"
        else:
            raise AssertionError(f"Expected rejection for: {url}")
    print("[PASS] test_non_github_url_rejected")


def test_ssh_url_parsing():
    """SSH URLs are parsed correctly."""
    from ops.resolver import _parse_git_url

    clone_url, ref, subdir, repo_id = _parse_git_url(
        "git@github.com:owner/repo.git"
    )
    assert clone_url == "git@github.com:owner/repo", f"Bad clone URL: {clone_url}"
    assert repo_id == "owner/repo", f"Bad repo_id: {repo_id}"
    print("[PASS] test_ssh_url_parsing")


def test_multiple_skills_error():
    """Multiple SKILL.md files without an override raise MultipleSkillsFoundError."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = Path(td) / "multi-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("---\nname: skill1\n---\n# Skill 1\n", encoding="utf-8")
        (skill_dir / "subdir").mkdir()
        (skill_dir / "subdir" / "SKILL.md").write_text("---\nname: skill2\n---\n# Skill 2\n", encoding="utf-8")

        try:
            resolver = SkillResolver()
            resolver.resolve(input_dir=str(skill_dir))
            assert False, "Should have raised MultipleSkillsFoundError"
        except MultipleSkillsFoundError:
            pass  # expected
        print("[PASS] test_multiple_skills_error")


def test_no_skill_md_error():
    """A directory with no SKILL.md raises SkillResolverError."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = Path(td) / "no-skill"
        skill_dir.mkdir()
        (skill_dir / "README.md").write_text("no skill here\n", encoding="utf-8")

        try:
            resolver = SkillResolver()
            resolver.resolve(input_dir=str(skill_dir))
            assert False, "Should have raised SkillResolverError"
        except SkillResolverError:
            pass  # expected
        print("[PASS] test_no_skill_md_error")


def test_output_file_generation():
    """The bundle script writes a valid output file."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = make_skill_dir(Path(td) / "gen-skill")
        output_file = Path(td) / "gen-bundle.md"

        config = BundleConfig(output_path=output_file)
        bundler = SkillBundler(
            SkillDirectory(skill_dir, skill_dir.resolve().name, skill_dir / "SKILL.md"),
            config,
        )
        markdown = bundler.bundle()
        output_file.write_text(markdown, encoding="utf-8")

        assert output_file.exists(), "Output file was not created"
        content = output_file.read_text(encoding="utf-8")
        assert "test-skill" in content, "Bundle name not in output file"
        assert "## Table of Contents" in content, "Missing TOC in output file"
        print("[PASS] test_output_file_generation")


def test_pick_fence_avoids_content_backticks():
    """The fence selector picks longer fences when content contains backticks."""
    content = "```\nsome code with backticks\n```"
    fence = SkillBundler._pick_fence(content)
    assert len(fence) >= 4, f"Fence should be >= 4 backticks for content with triple backticks, got {len(fence)}"
    print("[PASS] test_pick_fence_avoids_content_backticks")


def test_github_anchor_slugification():
    """Anchor slugs are properly lowercased and hyphenated."""
    anchor = SkillBundler._github_anchor("Core SKILL.md Instructions")
    assert anchor == "core-skill-md-instructions", f"Bad anchor: {anchor}"
    # Verify spaces are also converted to hyphens
    anchor2 = SkillBundler._github_anchor("Hello World!")
    assert anchor2 == "hello-world", f"Bad anchor with space: {anchor2}"

    anchor = SkillBundler._github_anchor("Hello World!")
    assert anchor == "hello-world", f"Bad anchor: {anchor}"
    print("[PASS] test_github_anchor_slugification")


def test_expanded_frontmatter_preservation():
    """Verify that tools, author, effort, and model keys are preserved in bundle frontmatter."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = Path(td) / "ext-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(
            textwrap.dedent("""\
            ---
            name: ext-skill
            description: Extended frontmatter test
            author: testauthor
            version: 2.0.0
            tools:
              - view_file
              - run_command
            effort: high
            custom_key: custom_val
            ---
            # Extended Frontmatter
            """),
            encoding="utf-8",
        )
        config = BundleConfig()
        bundler = SkillBundler(
            SkillDirectory(skill_dir, skill_dir.name, skill_dir / "SKILL.md"),
            config,
        )
        output = bundler.bundle()

    assert "name: ext-skill" in output, "Missing name"
    assert "author: testauthor" in output, "Missing author"
    assert "version: 2.0.0" in output, "Missing version"
    assert "effort: high" in output, "Missing effort"
    assert "custom_key: custom_val" in output, "Missing custom frontmatter key"
    assert "tools:" in output, "Missing tools"
    assert "view_file" in output, "Missing tool item view_file"
    print("[PASS] test_expanded_frontmatter_preservation")


def test_cli_main_local_bundle():
    """Verify cli.main() executes without NameError or import errors."""
    import subprocess
    with tempfile.TemporaryDirectory() as td:
        skill_dir = make_skill_dir(Path(td) / "cli-skill")
        out_file = Path(td) / "cli-out.md"

        old_argv = sys.argv
        try:
            sys.argv = [
                "ops",
                "-i", str(skill_dir),
                "-o", str(out_file),
            ]
            from ops.cli import main as cli_main
            cli_main()
        finally:
            sys.argv = old_argv

        assert out_file.exists(), "CLI did not write output file"
        assert "test-skill" in out_file.read_text(encoding="utf-8"), "CLI bundle output missing content"
    print("[PASS] test_cli_main_local_bundle")


def test_cli_direct_script_execution():
    """Verify python3 scripts/bundle_skill/__main__.py executes cleanly directly."""
    import subprocess
    with tempfile.TemporaryDirectory() as td:
        skill_dir = make_skill_dir(Path(td) / "direct-skill")
        out_file = Path(td) / "direct-out.md"
        script_path = SCRIPTS_DIR / "ops" / "__main__.py"

        proc = subprocess.run(
            [sys.executable, str(script_path), "-i", str(skill_dir), "-o", str(out_file)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"__main__.py failed with code {proc.returncode}: {proc.stderr}"
        assert out_file.exists(), "Direct execution output file not created"
        assert "test-skill" in out_file.read_text(encoding="utf-8"), "Direct execution content missing"
    print("[PASS] test_cli_direct_script_execution")


def test_cli_default_output_location():
    """Verify that when -o is omitted, output bundle is created inside skill's directory."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = make_skill_dir(Path(td) / "default-loc-skill")
        expected_out = skill_dir / "default-loc-skill_ops.md"

        old_argv = sys.argv
        try:
            sys.argv = ["ops", "-i", str(skill_dir)]
            from ops.cli import main as cli_main
            cli_main()
        finally:
            sys.argv = old_argv

        assert expected_out.exists(), f"Default output file not created at {expected_out}"
        assert "default-loc-skill" in expected_out.read_text(encoding="utf-8")
    print("[PASS] test_cli_default_output_location")


def test_default_file_exclusions():
    """Verify that openai.yaml and README.md are excluded by default."""
    with tempfile.TemporaryDirectory() as td:
        skill_dir = make_skill_dir(Path(td) / "exclusion-skill")
        (skill_dir / "openai.yaml").write_text("agent_spec: true\n", encoding="utf-8")
        (skill_dir / "README.md").write_text("# Project Readme\n", encoding="utf-8")

        config = BundleConfig()
        bundler = SkillBundler(
            SkillDirectory(skill_dir, skill_dir.name, skill_dir / "SKILL.md"),
            config,
        )
        output = bundler.bundle()

        assert "openai.yaml" not in output, "openai.yaml should be excluded by default"
        assert "README.md" not in output, "README.md should be excluded by default"
    print("[PASS] test_default_file_exclusions")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("OnePageSkill — Test Suite")
    print("=" * 60)

    tests = [
        test_frontmatter_preservation,
        test_expanded_frontmatter_preservation,
        test_local_bundle,
        test_binary_magic_byte_detection,
        test_exclude_dirs,
        test_embed_binaries,
        test_github_url_parsing,
        test_non_github_url_rejected,
        test_ssh_url_parsing,
        test_multiple_skills_error,
        test_no_skill_md_error,
        test_output_file_generation,
        test_pick_fence_avoids_content_backticks,
        test_github_anchor_slugification,
        test_cli_main_local_bundle,
        test_cli_direct_script_execution,
        test_cli_default_output_location,
        test_default_file_exclusions,
    ]

    passed = 0
    failed = 0
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            print(f"[FAIL] {test.__name__} — {e}")
            failed += 1

    print("=" * 60)
    print(f"Results: {passed} passed, {failed} failed")
    print("=" * 60)
    sys.exit(1 if failed > 0 else 0)


if __name__ == "__main__":
    main()