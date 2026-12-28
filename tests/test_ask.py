"""The question-answering assistant is JavaScript: run its tests with node."""

import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
NODE = shutil.which("node")


class Assistant(unittest.TestCase):
    @unittest.skipUnless(NODE, "needs node")
    def test_javascript(self):
        result = subprocess.run(
            [NODE, "--test", str(ROOT / "tests" / "ask" / "assistant.test.mjs")],
            capture_output=True,
            encoding="utf-8",
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_the_page_may_reach_the_configured_address(self):
        config = (ROOT / "site" / "js" / "ask" / "config.js").read_text(encoding="utf-8")
        endpoint = re.search(r'ENDPOINT = "([^"]*)"', config).group(1)
        if endpoint:
            page = (ROOT / "site" / "predictions.html").read_text(encoding="utf-8")
            self.assertRegex(endpoint, r"^https://[a-z0-9.-]+$")
            self.assertIn(f"connect-src 'self' {endpoint};", page)


if __name__ == "__main__":
    unittest.main()
