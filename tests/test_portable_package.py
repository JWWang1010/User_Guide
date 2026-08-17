from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]


class PortablePackageTests(unittest.TestCase):
    def test_manifest_declares_repository_as_portable_unit(self) -> None:
        manifest = json.loads((ROOT / "portable-package.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["portable_unit"], "git-repository")
        self.assertEqual(manifest["canonical_skill"], "skills/gaussdb-ui-test/SKILL.md")
        for relative_path in manifest["required_tracked_paths"]:
            self.assertTrue((ROOT / relative_path).exists(), relative_path)

    def test_claude_entrypoint_points_to_canonical_skill(self) -> None:
        entrypoint = (ROOT / ".claude/skills/gaussdb-ui-test/SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("skills/gaussdb-ui-test/SKILL.md", entrypoint)
        self.assertTrue((ROOT / "skills/gaussdb-ui-test/SKILL.md").exists())


if __name__ == "__main__":
    unittest.main()
