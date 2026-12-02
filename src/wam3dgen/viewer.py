"""Local GUI to browse and inspect generated assets:  uv run wam3dgen-view"""

from __future__ import annotations

import argparse
import json
import subprocess
import threading
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse

from .cli import find_blender

HTML = Path(__file__).with_name("viewer.html")


def list_assets(out_root: Path) -> list[dict]:
    assets = []
    for d in sorted(out_root.iterdir() if out_root.is_dir() else [], key=lambda p: p.stat().st_mtime, reverse=True):
        if not d.is_dir():
            continue
        name = d.name
        glb = d / f"{name}.glb"
        if not glb.is_file():
            continue

        def url(p: Path) -> str | None:
            return "/files/" + quote(p.relative_to(out_root).as_posix()) if p.is_file() else None

        files = {ext: url(d / f"{name}.{ext}") for ext in ("glb", "fbx", "obj", "blend")}
        files["texture"] = url(d / f"{name}_albedo.png")
        assets.append(
            {
                "name": name,
                "modified": glb.stat().st_mtime,
                "size_mb": round(glb.stat().st_size / 1e6, 2),
                "glb": files["glb"],
                "files": {k: v for k, v in files.items() if v},
                "input": url(d / "work" / f"{name}_input.png"),
                "thumb": url(d / f"{name}_preview_threequarter.png") or url(d / "work" / f"{name}_input.png"),
            }
        )
    return assets


class Handler(SimpleHTTPRequestHandler):
    out_root: Path
    blender: str | None

    def log_message(self, *args):  # keep the console quiet
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            body = HTML.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/assets":
            self._json(list_assets(self.out_root))
        elif path.startswith("/files/"):
            self.path = path[len("/files") :]
            super().do_GET()  # served from out_root, traversal-safe
        else:
            self.send_error(404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path.startswith("/api/open-blender/"):
            name = path.rsplit("/", 1)[-1]
            blend = (self.out_root / name / f"{name}.blend").resolve()
            if self.out_root.resolve() not in blend.parents or not blend.is_file():
                return self._json({"ok": False, "error": "not found"}, 404)
            if not self.blender:
                return self._json({"ok": False, "error": "Blender not found"}, 500)
            subprocess.Popen([self.blender, str(blend)])
            return self._json({"ok": True})
        self.send_error(404)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="wam3dgen-view", description=__doc__)
    ap.add_argument("-o", "--output", default="output", help="assets folder (default: output)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)

    out_root = Path(args.output).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    try:
        blender = find_blender(None)
    except SystemExit:
        blender = None

    Handler.out_root = out_root
    Handler.blender = blender
    handler = partial(Handler, directory=str(out_root))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"wam3dgen viewer: {url}  (assets: {out_root})  Ctrl+C to stop", flush=True)
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
