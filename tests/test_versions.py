"""La version du plugin est écrite à deux endroits : elles doivent rester identiques."""
import json
import os
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude-plugin")


class VersionsTest(unittest.TestCase):
    def test_plugin_and_marketplace_versions_match(self):
        with open(os.path.join(ROOT, "plugin.json"), encoding="utf-8") as f:
            plugin = json.load(f)
        with open(os.path.join(ROOT, "marketplace.json"), encoding="utf-8") as f:
            market = json.load(f)
        entry = [p for p in market["plugins"] if p["name"] == "shared-memory"]
        self.assertEqual(len(entry), 1)
        self.assertEqual(entry[0]["version"], plugin["version"])


if __name__ == "__main__":
    unittest.main()
