"""Regression tests for repository security configuration (.gitignore, CSP, CI permissions)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_gitignore_blocks_sensitive_files_and_keeps_examples() -> None:
    if not (REPO_ROOT / ".git").exists() or shutil.which("git") is None:
        pytest.skip("git repository metadata not available")

    should_ignore = [
        "my_list_ids.json",
        "list_ids_prod.json",
        "sync_config_personal.json",
        "Saved Places.json",
        "personal.geojson",
        "out_tr/index.html",
        "out-en/index.html",
        "places.json.tmp",
    ]
    for path in should_ignore:
        res = subprocess.run(
            ["git", "check-ignore", "-q", path],
            cwd=REPO_ROOT,
            check=False,
        )
        assert res.returncode == 0, f"Expected .gitignore to ignore {path!r}"

    should_not_ignore = [
        "examples/sample_takeout.geojson",
        "examples/sample_takeout.csv",
    ]
    for path in should_not_ignore:
        res = subprocess.run(
            ["git", "check-ignore", "-q", path],
            cwd=REPO_ROOT,
            check=False,
        )
        assert res.returncode != 0, f"Expected .gitignore NOT to ignore {path!r}"


def test_site_pages_have_strict_csp_meta() -> None:
    index_html = (REPO_ROOT / "site" / "index.html").read_text(encoding="utf-8")
    demo_html = (REPO_ROOT / "site" / "demo.html").read_text(encoding="utf-8")

    assert 'http-equiv="Content-Security-Policy"' in index_html
    assert "default-src 'none'" in index_html
    assert 'http-equiv="Content-Security-Policy"' in demo_html
    assert "default-src 'none'" in demo_html
    assert "Object.prototype.hasOwnProperty.call" in demo_html


def test_pages_workflow_scopes_write_permissions_to_deploy_job() -> None:
    pages_yml = (REPO_ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    top_section, jobs_section = pages_yml.split("jobs:", 1)
    build_section, deploy_section = jobs_section.split("  deploy:", 1)

    assert "contents: read" in top_section
    assert "pages: write" not in top_section
    assert "id-token: write" not in top_section
    assert "pages: write" not in build_section
    assert "id-token: write" not in build_section
    assert "pages: write" in deploy_section
    assert "id-token: write" in deploy_section
