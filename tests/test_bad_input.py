"""Wrong input is refused in words, never with a traceback."""
import os
import socket
import subprocess
import sys
import tempfile
import time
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

    def test_garbage_request_leaves_no_traceback(self):
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        with tempfile.TemporaryFile("w+") as log:
            server = subprocess.Popen([sys.executable, "-m", "composer", "serve", "--port", str(port)],
                                      cwd=ROOT, stdout=log, stderr=log)
            try:
                for _ in range(100):
                    try:
                        conn = socket.create_connection(("127.0.0.1", port), timeout=5)
                        break
                    except OSError:
                        time.sleep(0.1)
                conn.sendall(b"\x00\x01\x02\r\n\r\n")
                conn.recv(500)
                conn.close()
                time.sleep(0.5)
            finally:
                server.terminate()
                server.wait(timeout=10)
            log.seek(0)
            self.assertNotIn("Traceback", log.read())


if __name__ == "__main__":
    unittest.main()
