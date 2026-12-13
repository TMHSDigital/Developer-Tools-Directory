"""Content of the non-workflow files the scaffold generates: reporting
channels (#310), license texts (#311, #344), licensing wording (#345), DCO
privacy note (#343), and slug derivation (#333)."""
from __future__ import annotations

import re
import sys

import pytest

from tests.conftest import REPO_ROOT

pytest.importorskip("jinja2")
sys.path.insert(0, str(REPO_ROOT / "scaffold"))
import generator  # noqa: E402

ADVISORY_URL = "https://github.com/TMHSDigital/{slug}/security/advisories/new"


def _render(tmp_path, license_key="cc-by-nc-nd-4.0", repo_type="cursor-plugin"):
    slug = f"files-{license_key}-{repo_type}".replace(".", "-")
    return generator.generate_repo(
        name="Files Probe", slug=slug, description="probe", repo_type=repo_type,
        license_key=license_key, output=str(tmp_path), register=False, verbose=False,
    ), slug


@pytest.fixture(scope="module", params=["cc-by-nc-nd-4.0", "mit", "apache-2.0"])
def rendered(request, tmp_path_factory):
    return _render(tmp_path_factory.mktemp("files"), license_key=request.param) + (request.param,)


def _read(repo, rel):
    return (repo / rel).read_text(encoding="utf-8")


def test_security_policy_links_the_advisory_form(rendered):
    repo, slug, _ = rendered
    assert ADVISORY_URL.format(slug=slug) in _read(repo, "SECURITY.md")


def test_no_generated_file_asks_to_email_a_noreply_address(rendered):
    repo, _, _ = rendered
    for rel in ("SECURITY.md", "CODE_OF_CONDUCT.md", "CONTRIBUTING.md", "README.md"):
        text = _read(repo, rel)
        assert "noreply" not in text.lower(), rel
        assert generator.DEFAULT_AUTHOR_EMAIL not in text, rel


def test_code_of_conduct_has_a_working_report_channel(rendered):
    repo, slug, _ = rendered
    assert ADVISORY_URL.format(slug=slug) in _read(repo, "CODE_OF_CONDUCT.md")


def test_license_text_matches_the_choice(rendered):
    repo, _, key = rendered
    text = _read(repo, "LICENSE")
    if key == "apache-2.0":
        assert "TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION" in text
        assert "END OF TERMS AND CONDITIONS" in text
        assert "4. Redistribution." in text
        assert re.search(r"Copyright \d{4} TMHSDigital", text)
        assert "[yyyy]" not in text
    elif key == "mit":
        assert text.lstrip().startswith("MIT License")
    else:
        assert "full text below" not in text.lower()
        assert "summary" in text.lower()
        assert "https://creativecommons.org/licenses/by-nc-nd/4.0/legalcode" in text


def test_licensing_wording_matches_the_license(rendered):
    repo, _, key = rendered
    contributing = _read(repo, "CONTRIBUTING.md")
    agents = _read(repo, "AGENTS.md")
    if key == "cc-by-nc-nd-4.0":
        assert "NoDerivatives" in contributing
    else:
        assert "NoDerivatives" not in contributing
        assert "cannot cleanly accept" not in contributing
    assert "All contributions fall under this license" not in agents
    assert re.search(r"Outbound: \S+\. Inbound: DCO \+ broader grant", agents)


def test_dco_section_says_signoff_is_public(rendered):
    repo, _, _ = rendered
    text = _read(repo, "CONTRIBUTING.md")
    assert "public Git history" in text and "no-reply address" in text


def test_meta_repo_license_and_contributing_wording():
    license_text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "full text below" not in license_text.lower()
    assert "summary below; full legal code at" in license_text
    contributing = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "public Git history" in contributing and "no-reply address" in contributing


@pytest.mark.parametrize("name,slug", [
    ("Caf\u00e9 Tools", "cafe-tools"),
    ("Na\u00efve R\u00e9sum\u00e9 MCP", "naive-resume-mcp"),
    ("Plain Name", "plain-name"),
])
def test_slugify_folds_accents(name, slug):
    assert generator.slugify(name) == slug


def test_slugify_without_latin_letters_asks_for_slug():
    with pytest.raises(generator.ScaffoldError, match="--slug"):
        generator.slugify("\u30c4\u30fc\u30eb")
