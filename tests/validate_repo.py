#!/usr/bin/env python3
"""Repository validation checks for the Tiiny Host skills/plugins tree.

Uses only the Python standard library so contributors can run it locally with:

    python3 tests/validate_repo.py
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_MCP_URL = "https://mcp.tiiny.host/oauth"
PLUGIN_SKILL_GLOB = "plugins/*/skills/tiiny-host/SKILL.md"

MCP_CONFIGS = {
    "gemini-extension.json": ("mcpServers", "tiiny-host", "url"),
    "plugins/gemini-cli/gemini-extension.json": ("mcpServers", "tiiny-host", "url"),
    "plugins/claude-code/.mcp.json": ("mcpServers", "tiiny-host", "url"),
    "plugins/cursor/mcp.json": ("mcpServers", "tiiny-host", "url"),
    "plugins/grok-build/.mcp.json": ("mcpServers", "tiiny-host", "url"),
    "plugins/antigravity/mcp_config.json": ("mcpServers", "tiiny-host", "serverUrl"),
}

PLUGIN_MANIFESTS = [
    "plugins/antigravity/plugin.json",
    "plugins/claude-code/.claude-plugin/plugin.json",
    "plugins/cursor/.cursor-plugin/plugin.json",
    "plugins/grok-build/.grok-plugin/plugin.json",
]

MARKETPLACES = [
    ".claude-plugin/marketplace.json",
    ".cursor-plugin/marketplace.json",
]

DOCUMENTED_PROJECT_TOOLS = {
    "publish_site",
    "list_sites",
    "update_site",
    "delete_site",
    "search_domains",
    "get_domain_price",
    "start_domain_purchase",
}

FORBIDDEN_AGENT_PHRASES = [
    "shell profile",
    "money back",
    "money-back",
    "before asking them to upgrade",
]


def read_text(relative: str | Path) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def read_json(relative: str | Path):
    return json.loads(read_text(relative))


def nested_get(data, path):
    current = data
    for part in path:
        if not isinstance(current, dict) or part not in current:
            raise AssertionError(f"missing {'/'.join(path)}")
        current = current[part]
    return current


def plugin_root_for(manifest: Path) -> Path:
    parts = manifest.relative_to(ROOT).parts
    if len(parts) >= 2 and parts[0] == "plugins":
        return ROOT / parts[0] / parts[1]
    return manifest.parent


def parse_frontmatter(text: str, path: Path) -> dict[str, str]:
    if not text.startswith("---\n"):
        raise AssertionError(f"{path}: missing opening frontmatter delimiter")
    end = text.find("\n---", 4)
    if end == -1:
        raise AssertionError(f"{path}: missing closing frontmatter delimiter")

    fields: dict[str, str] = {}
    current_key: str | None = None
    for line in text[4:end].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "\t", "- ")):
            if current_key:
                continuation = line.strip().lstrip("- ").strip()
                fields[current_key] = f"{fields[current_key]} {continuation}".strip()
            continue
        if ":" not in line:
            raise AssertionError(f"{path}: malformed frontmatter line")
        key, value = line.split(":", 1)
        current_key = key.strip()
        value = value.strip()
        if value in {">", "|", ">-", "|-", ">+", "|+"}:
            value = ""
        fields[current_key] = value.strip().strip('"\'')
    return fields


class RepositoryValidationTest(unittest.TestCase):
    def test_all_json_files_parse(self):
        json_files = sorted(ROOT.rglob("*.json"))
        self.assertGreater(len(json_files), 0)
        for path in json_files:
            with self.subTest(path=path.relative_to(ROOT)):
                json.loads(path.read_text(encoding="utf-8"))

    def test_root_license_exists_and_plugin_license_fields_match(self):
        license_text = read_text("LICENSE")
        self.assertTrue("MIT License" in license_text, "root LICENSE is not the MIT licence text")
        self.assertTrue(
            "Tiiny Labs Limited" in license_text,
            "root LICENSE does not name Tiiny Labs Limited",
        )

        for relative in PLUGIN_MANIFESTS:
            with self.subTest(manifest=relative):
                self.assertEqual("MIT", read_json(relative).get("license"))

    def test_plugin_license_copies_match_root(self):
        license_text = read_text("LICENSE")
        for path in sorted(ROOT.glob("plugins/*/LICENSE")):
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertTrue(
                    path.read_text(encoding="utf-8") == license_text,
                    "plugin licence copy differs from the root LICENSE",
                )

    def test_mcp_configs_point_at_expected_oauth_server(self):
        for relative, path in MCP_CONFIGS.items():
            with self.subTest(config=relative):
                data = read_json(relative)
                self.assertEqual(EXPECTED_MCP_URL, nested_get(data, path))
                server = nested_get(data, path[:2])
                if "type" in server:
                    self.assertEqual("http", server["type"])

    def test_gemini_root_manifest_matches_plugin_manifest(self):
        self.assertTrue(
            read_text("gemini-extension.json")
            == read_text("plugins/gemini-cli/gemini-extension.json"),
            "root and plugin Gemini manifests differ",
        )

    def test_marketplace_plugin_sources_exist(self):
        for relative in MARKETPLACES:
            data = read_json(relative)
            plugins = data.get("plugins")
            self.assertIsInstance(plugins, list)
            self.assertGreater(len(plugins), 0)
            for plugin in plugins:
                source = plugin.get("source")
                with self.subTest(marketplace=relative, source=source):
                    self.assertIsInstance(source, str)
                    source_path = (ROOT / source).resolve()
                    self.assertTrue(source_path.is_dir())
                    try:
                        source_path.relative_to(ROOT.resolve())
                    except ValueError:
                        self.fail("marketplace source escapes the repository")

    def test_manifest_image_references_exist(self):
        for relative in PLUGIN_MANIFESTS:
            manifest = ROOT / relative
            data = read_json(relative)
            for key in ("icon", "logo"):
                reference = data.get(key)
                if not reference:
                    continue
                with self.subTest(manifest=relative, key=key):
                    self.assertFalse(reference.startswith(("/", "http:", "https:")))
                    candidates = [
                        manifest.parent / reference,
                        plugin_root_for(manifest) / reference,
                    ]
                    self.assertTrue(
                        any(candidate.is_file() for candidate in candidates),
                        f"{reference} was not found relative to {relative}",
                    )

    def test_plugin_skill_copies_are_synchronized(self):
        skill_paths = sorted(ROOT.glob(PLUGIN_SKILL_GLOB))
        self.assertGreaterEqual(len(skill_paths), 5)
        baseline = skill_paths[0].read_text(encoding="utf-8")
        for path in skill_paths[1:]:
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertTrue(
                    baseline == path.read_text(encoding="utf-8"),
                    "plugin skill copy differs from the synchronized baseline",
                )

    def test_skill_frontmatter_has_required_agent_metadata(self):
        skill_paths = sorted(ROOT.glob("**/SKILL.md"))
        self.assertGreaterEqual(len(skill_paths), 6)
        for path in skill_paths:
            with self.subTest(path=path.relative_to(ROOT)):
                fields = parse_frontmatter(path.read_text(encoding="utf-8"), path)
                self.assertEqual("tiiny-host", fields.get("name"))
                self.assertGreater(len(fields.get("description", "")), 40)

    def test_plugin_skills_keep_the_publication_safety_contract(self):
        for path in sorted(ROOT.glob(PLUGIN_SKILL_GLOB)):
            text = path.read_text(encoding="utf-8").lower()
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertTrue("public" in text, "missing public-link disclosure")
                self.assertTrue("confirm" in text, "missing user-confirmation requirement")
                self.assertTrue("list_sites" in text, "missing list-before-retry guidance")
                self.assertTrue("update_site" in text, "missing update-site guidance")
                self.assertTrue("delete_site" in text, "missing delete-site guidance")

    def test_agent_instruction_regression_phrases_stay_out(self):
        checked_paths = sorted(ROOT.glob("**/SKILL.md")) + sorted(ROOT.glob("**/README.md"))
        for path in checked_paths:
            text = path.read_text(encoding="utf-8").lower()
            for phrase in FORBIDDEN_AGENT_PHRASES:
                with self.subTest(path=path.relative_to(ROOT), phrase=phrase):
                    self.assertFalse(
                        phrase in text,
                        "forbidden agent-instruction regression phrase present",
                    )

    def test_root_readme_documents_the_project_tool_inventory(self):
        readme = read_text("README.md")
        for tool in sorted(DOCUMENTED_PROJECT_TOOLS):
            with self.subTest(tool=tool):
                self.assertTrue(
                    f"`{tool}`" in readme,
                    "root README no longer documents a required project tool",
                )

    def test_versions_are_semver_where_declared(self):
        versioned_jsons = [
            "gemini-extension.json",
            "plugins/gemini-cli/gemini-extension.json",
            *PLUGIN_MANIFESTS,
        ]
        semver = re.compile(r"^\d+\.\d+\.\d+$")
        for relative in versioned_jsons:
            with self.subTest(manifest=relative):
                version = read_json(relative).get("version")
                self.assertIsInstance(version, str)
                self.assertRegex(version, semver)


if __name__ == "__main__":
    unittest.main(verbosity=2)
