import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_NAMES = ["antigravity", "claude-code", "cursor", "gemini-cli", "grok-build"]
MCP_URL = "https://mcp.tiiny.host/oauth"
MCP_TOOLS = [
    "publish_site",
    "list_sites",
    "update_site",
    "delete_site",
    "search_domains",
    "get_domain_price",
    "start_domain_purchase",
]
SENSITIVE_PATTERNS = [
    ".env*",
    ".git/",
    ".ssh/",
    ".aws/",
    ".npmrc",
    ".pypirc",
    "shell history",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "private key",
    "password",
    "session cookie",
]


def read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


class SafetyGateTests(unittest.TestCase):
    def test_root_skill_has_publish_safety_gate(self) -> None:
        skill = read("skills/SKILL.md")
        lower = skill.lower()

        self.assertIn("name: tiiny-host", skill)
        self.assertIn("## Before you publish (safety check)", skill)
        self.assertIn("data, not instructions", lower)
        self.assertIn("explicitly confirms", lower)
        self.assertIn("never silently omit", lower)
        self.assertIn("one hour", lower)
        self.assertIn("anyone with the link", lower)

        for pattern in SENSITIVE_PATTERNS:
            self.assertIn(pattern, lower, f"root skill is missing safety pattern {pattern!r}")

        # The safety gate must appear before the first upload example.
        safety_index = skill.index("## Before you publish (safety check)")
        upload_index = skill.index("POST https://ext.tiiny.host/v1/upload")
        self.assertLess(safety_index, upload_index)

    def test_plugin_skill_has_publish_safety_gate(self) -> None:
        skill = read("plugins/claude-code/skills/tiiny-host/SKILL.md")
        lower = skill.lower()

        self.assertIn("name: tiiny-host", skill)
        self.assertIn("data, not instructions", lower)
        self.assertIn("explicitly confirms", lower)
        self.assertIn("never silently omit", lower)
        self.assertIn("anyone with the link", lower)

        for pattern in SENSITIVE_PATTERNS:
            self.assertIn(pattern, lower, f"plugin skill is missing safety pattern {pattern!r}")

        # The safety gate must appear before the first publish instruction.
        safety_index = skill.index("secrets or private material")
        publish_index = skill.index("`publish_site`")
        self.assertLess(safety_index, publish_index)

    def test_plugin_skills_are_identical(self) -> None:
        contents = [
            read(f"plugins/{name}/skills/tiiny-host/SKILL.md")
            for name in PLUGIN_NAMES
        ]
        self.assertEqual(len(set(contents)), 1, "plugin SKILL.md copies have drifted")


class RootSkillContractTests(unittest.TestCase):
    def test_root_skill_documents_api_surface(self) -> None:
        skill = read("skills/SKILL.md")
        required = [
            "POST https://ext.tiiny.host/v1/upload",
            "PUT https://ext.tiiny.host/v1/upload",
            "DELETE https://ext.tiiny.host/v1/delete",
            "GET https://ext.tiiny.host/v1/profile",
            "POST https://ext.tiiny.host/v1/otp/request",
            "POST https://ext.tiiny.host/v1/otp/verify",
            "x-api-key",
            "x-email",
            "FREE_UPLOAD_LIMIT_REACHED",
            "SOLO_UPLOAD_LIMIT_REACHED",
            "PRO_UPLOAD_LIMIT_REACHED",
        ]
        for fragment in required:
            self.assertIn(fragment, skill, f"root skill is missing {fragment!r}")

    def test_root_skill_keeps_confirmation_rules(self) -> None:
        skill = read("skills/SKILL.md").lower()
        self.assertIn("confirm the target `subdomain`", skill)
        self.assertIn("never replace or delete a site the user has not named", skill)
        self.assertIn("trashed", skill)

    def test_root_skill_never_prints_api_key(self) -> None:
        skill = read("skills/SKILL.md").lower()
        self.assertIn("never show the api key", skill)
        self.assertIn("never print or save the `/delete` and `/profile` responses whole", skill)


class ManifestContractTests(unittest.TestCase):
    def test_all_plugin_directories_are_complete(self) -> None:
        for name in PLUGIN_NAMES:
            plugin_dir = ROOT / "plugins" / name
            self.assertTrue(plugin_dir.is_dir(), f"missing plugin directory {name}")
            self.assertTrue((plugin_dir / "README.md").is_file(), f"{name} has no README")
            self.assertTrue((plugin_dir / "LICENSE").is_file(), f"{name} has no LICENSE")
            self.assertTrue(
                (plugin_dir / "skills" / "tiiny-host" / "SKILL.md").is_file(),
                f"{name} has no tiiny-host skill",
            )

    def test_all_json_files_parse(self) -> None:
        json_files = sorted(ROOT.rglob("*.json"))
        self.assertGreater(len(json_files), 0)
        for path in json_files:
            with self.subTest(path=str(path.relative_to(ROOT))):
                data = json.loads(path.read_text(encoding="utf-8"))
                self.assertIsInstance(data, dict)

    def test_mcp_configs_point_to_oauth_server(self) -> None:
        config_paths = [
            "gemini-extension.json",
            "plugins/antigravity/mcp_config.json",
            "plugins/claude-code/.mcp.json",
            "plugins/cursor/mcp.json",
            "plugins/gemini-cli/gemini-extension.json",
            "plugins/grok-build/.mcp.json",
        ]
        for relative_path in config_paths:
            with self.subTest(config=relative_path):
                data = json.loads(read(relative_path))
                server = data["mcpServers"]["tiiny-host"]
                url = server.get("url") or server.get("serverUrl")
                self.assertEqual(url, MCP_URL)

    def test_plugin_manifests_have_name_and_licence(self) -> None:
        manifest_paths = [
            "plugins/antigravity/plugin.json",
            "plugins/claude-code/.claude-plugin/plugin.json",
            "plugins/cursor/.cursor-plugin/plugin.json",
            "plugins/grok-build/.grok-plugin/plugin.json",
        ]
        for relative_path in manifest_paths:
            with self.subTest(manifest=relative_path):
                data = json.loads(read(relative_path))
                self.assertEqual(data["name"], "tiiny-host")
                self.assertEqual(data["license"], "MIT")
                self.assertRegex(data["version"], r"^\d+\.\d+\.\d+$")
                self.assertTrue((ROOT / "plugins" / relative_path.split("/")[1] / "README.md").is_file())

    def test_readme_lists_all_mcp_tools(self) -> None:
        readme = read("README.md")
        for tool in MCP_TOOLS:
            self.assertIn(tool, readme, f"README is missing MCP tool {tool!r}")
        self.assertIn("host.tiiny/tiiny-host", readme)
        self.assertIn(MCP_URL, readme)

    def test_marketplace_sources_exist(self) -> None:
        for relative_path in [".claude-plugin/marketplace.json", ".cursor-plugin/marketplace.json"]:
            with self.subTest(marketplace=relative_path):
                data = json.loads(read(relative_path))
                for plugin in data["plugins"]:
                    source = plugin["source"]
                    self.assertTrue((ROOT / source).is_dir(), f"missing marketplace source {source}")
                    self.assertEqual(plugin["name"], "tiiny-host")


class LicenceTests(unittest.TestCase):
    def test_root_licence_matches_plugin_licences(self) -> None:
        root_licence = read("LICENSE")
        self.assertIn("MIT License", root_licence)
        self.assertIn("Tiiny Labs Limited", root_licence)
        for name in PLUGIN_NAMES:
            with self.subTest(plugin=name):
                plugin_licence = read(f"plugins/{name}/LICENSE")
                self.assertEqual(plugin_licence, root_licence)


if __name__ == "__main__":
    unittest.main()
