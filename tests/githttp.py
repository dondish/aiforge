"""A smart-HTTP git server (git http-backend behind http.server), standing in for GitLab in tests."""

from __future__ import annotations

import http.server
import os
import subprocess
import threading
from pathlib import Path

_EXEC = subprocess.run(["git", "--exec-path"], capture_output=True, text=True, check=True).stdout.strip()
BACKEND = os.path.join(_EXEC, "git-http-backend")


class GitServer:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        handler = _handler(str(root))
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}/{path}.git"

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def _handler(root: str):
    class H(http.server.BaseHTTPRequestHandler):
        def _run(self) -> None:
            path, _, query = self.path.partition("?")
            body = b""
            if self.command == "POST":
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            env = dict(os.environ, GIT_PROJECT_ROOT=root, GIT_HTTP_EXPORT_ALL="1", PATH_INFO=path,
                       QUERY_STRING=query, REQUEST_METHOD=self.command,
                       CONTENT_TYPE=self.headers.get("Content-Type", ""), CONTENT_LENGTH=str(len(body)),
                       REMOTE_ADDR="127.0.0.1", HTTP_GIT_PROTOCOL=self.headers.get("Git-Protocol", ""))
            out = subprocess.run([BACKEND], input=body, capture_output=True, env=env).stdout
            head, _, rest = out.partition(b"\r\n\r\n")
            status, headers = 200, []
            for line in head.decode(errors="replace").split("\r\n"):
                k, _, v = line.partition(":")
                if k.lower() == "status":
                    status = int(v.strip().split()[0])
                elif k:
                    headers.append((k, v.strip()))
            self.send_response(status)
            for k, v in headers:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(rest)))
            self.end_headers()
            self.wfile.write(rest)

        do_GET = _run
        do_POST = _run

        def log_message(self, *args) -> None:
            pass

    return H
