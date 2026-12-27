"""Wrong input is refused in words, never with a traceback."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def composer(*args, **env):
    return subprocess.run([sys.executable, "-m", "composer", *args], cwd=ROOT, capture_output=True,
                          text=True, timeout=60, env=dict(os.environ, **env))


class BadInput(unittest.TestCase):
    def refused(self, run):
        self.assertNotIn("Traceback", run.stderr)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn("composer:", run.stderr)

    def test_out_folder_that_cannot_be_made(self):
        with tempfile.NamedTemporaryFile() as plain_file:
            self.refused(composer("compose", "--sources", "google-ai", "--lens", "x", "--out",
                                  plain_file.name + "/brief", ANTHROPIC_API_KEY="not-a-key"))

    def test_port_out_of_range(self):
        self.refused(composer("serve", "--port", "99999"))


if __name__ == "__main__":
    unittest.main()
