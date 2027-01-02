#!/usr/bin/env python3
"""Start this repository on your own computer:  python3 start.py

Needs Python 3.10 or newer and nothing else. It serves only 127.0.0.1, takes a free port,
prints the address and opens your browser. Ctrl+C stops it.
"""
# ---- settings for this repository (the rest of the file is the same in every Lensmith repository) ----
FOLDER = "docs/demo"  # the folder that is served
PAGE = "index.html"  # the page that opens, inside that folder
DEMO = []  # commands run first: [expected exit code, arguments to python]
SERVER = []  # the repository's own server, if it has one
NOT_ON_WINDOWS = ""  # why it stops on Windows, if it does
# ---- end of settings ----

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parent


def say(text):
    print(text, flush=True)


def open_browser(url):
    say("\nOpen: %s\nIf no browser opened, copy that address into one. Press Ctrl+C to stop." % url)
    threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()


def run_demo(tmp):
    """Run the demo commands and show what they print. A command may be expected to fail.
    A command can read what was printed so far in {tmp}/output.txt and write the page to open as {tmp}/page.html."""
    shown = []
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    for expected, *args in DEMO:
        args = [a.replace("{tmp}", tmp) for a in args]
        line = "$ python3 " + " ".join(args).replace(tmp, "TMP")
        done = subprocess.run([sys.executable, *args], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
        block = line + "\n" + done.stdout.replace(tmp, "TMP")
        say(block)
        shown.append(block)
        if done.returncode != expected:
            sys.exit("The demo stopped: that command ended with code %d, not %d." % (done.returncode, expected))
        Path(tmp, "output.txt").write_text("\n".join(shown), encoding="utf-8")


# What the static server gives out, and nothing else: a regular file under this repository, reached without a single
# symbolic link from the repository's root (the served folder included), under its exact name, with no part of it starting
# with a dot. The file that is checked is the file that is sent. Windows has no O_NOFOLLOW and no opening relative to a
# folder: there each part is looked at first (links and junctions refused) and the opened file is compared with what was
# looked at, which leaves a short moment in which another program on this computer could swap a folder. Not tried there.
AT_FOLDER = os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW")
OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)  # never wait on a pipe
TYPES = {".html": "text/html", ".htm": "text/html", ".js": "text/javascript", ".mjs": "text/javascript",
         ".json": "application/json", ".css": "text/css", ".md": "text/plain; charset=utf-8", ".txt": "text/plain",
         ".svg": "image/svg+xml", ".webp": "image/webp"}


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)  # 0x400: a junction


def look(root, parts):
    """The parts walked one by one, for a system without the flags. Returns what the last one is."""
    path, info = root, os.lstat(root)
    for part in parts:
        with os.scandir(path) as entries:
            if part not in (e.name for e in entries):  # another spelling of a name (case, short name) is refused
                raise FileNotFoundError(part)
        path = os.path.join(path, part)
        info = os.lstat(path)
        if is_link(info):
            raise PermissionError(part)
    return path, info


def open_part(root, parts):
    """(an open descriptor, its stat) for root/parts, or OSError. Only a folder or a regular file comes back."""
    if AT_FOLDER:
        fd = os.open(root, os.O_RDONLY)
        try:
            for part in parts:
                if part not in os.listdir(fd):
                    raise FileNotFoundError(part)
                inner = os.open(part, OPEN_FLAGS | os.O_NOFOLLOW, dir_fd=fd)  # a link is an error
                os.close(fd)
                fd = inner
            info = os.fstat(fd)
        except BaseException:
            os.close(fd)
            raise
    else:
        path, seen = look(root, parts)
        if stat.S_ISDIR(seen.st_mode):
            return None, seen
        if not stat.S_ISREG(seen.st_mode):
            raise PermissionError("not a regular file")
        fd = os.open(path, OPEN_FLAGS)
        info = os.fstat(fd)
        if not os.path.samestat(seen, info):
            os.close(fd)
            raise PermissionError(path)
    if stat.S_ISREG(info.st_mode):
        return fd, info
    os.close(fd)
    if not stat.S_ISDIR(info.st_mode):
        raise PermissionError("not a regular file")
    return None, info


def make_server(folder, made_page=None):
    base = [p for p in folder.split("/") if p not in ("", ".")]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.answer()

        def do_HEAD(self):
            self.answer()

        def head(self, kind, length):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def answer(self):
            port = self.server.server_address[1]
            if self.headers.get("Host") not in ("127.0.0.1:%d" % port, "localhost:%d" % port):
                return self.send_error(403, "Wrong host")
            path = unquote(urlsplit(self.path).path)
            if made_page is not None and path == "/":
                self.head("text/html; charset=utf-8", len(made_page))
                if self.command != "HEAD":
                    self.wfile.write(made_page)
                return
            parts = [p for p in path.split("/") if p not in ("", ".")]
            if "\\" in path or "\0" in path or any(p.startswith(".") or (os.name == "nt" and ":" in p) for p in parts):
                return self.send_error(404)
            try:
                fd, info = open_part(ROOT, base + parts)
                name = parts[-1] if parts else ""
                if fd is None:  # a folder: its index, by the same rules
                    if not path.endswith("/"):
                        self.send_response(301)
                        self.send_header("Location", "/" + "".join(quote(p) + "/" for p in parts))
                        self.send_header("Content-Length", "0")
                        return self.end_headers()
                    for name in ("index.html", "index.htm"):
                        try:
                            fd, info = open_part(ROOT, base + parts + [name])
                            break
                        except FileNotFoundError:
                            pass
                    if fd is None:
                        return self.send_error(404)
                elif path.endswith("/"):
                    os.close(fd)
                    return self.send_error(404)
            except (OSError, ValueError):
                return self.send_error(404)
            with os.fdopen(fd, "rb") as found:
                self.head(TYPES.get(os.path.splitext(name)[1].lower(), "application/octet-stream"), info.st_size)
                if self.command != "HEAD":
                    shutil.copyfileobj(found, self.wfile)

    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)  # port 0: the system picks a free one


def run_own_server():
    """This repository has its own server: start it on a free port and open the address it prints."""
    args = [os.path.expanduser(a) for a in SERVER]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    child = subprocess.Popen([sys.executable, *args, "--port", "0"], cwd=ROOT, env=env,
                             stdout=subprocess.PIPE, encoding="utf-8", errors="replace")
    opened = False
    try:
        for line in child.stdout:
            say(line.rstrip("\n"))
            found = re.search(r"http://127\.0\.0\.1:\d+", line)
            if found and not opened:
                opened = True
                open_browser(found.group(0) + PAGE)
        return child.wait()
    except KeyboardInterrupt:
        child.terminate()
        child.wait()
        return 0


def main():
    if sys.version_info < (3, 10):
        sys.exit("This needs Python 3.10 or newer.")
    if os.name == "nt" and NOT_ON_WINDOWS:
        sys.exit(NOT_ON_WINDOWS)
    if SERVER:
        return run_own_server()
    try:
        made = None
        if DEMO:
            with tempfile.TemporaryDirectory() as tmp:
                run_demo(tmp)
                made = Path(tmp, "page.html").read_bytes()
        with make_server(FOLDER, made) as server:
            open_browser("http://127.0.0.1:%d/%s" % (server.server_address[1], "" if made else PAGE))
            server.serve_forever()
    except KeyboardInterrupt:
        say("\nStopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
