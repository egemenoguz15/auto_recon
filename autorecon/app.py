"""Local web dashboard that starts recon.sh and shows its results."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory

from . import results

PACKAGE = Path(__file__).resolve().parent
SCRIPT = next(p for p in (PACKAGE / "recon.sh", PACKAGE.parent / "recon.sh") if p.exists())


def create_app(output: Path = Path("results"), script: Path = SCRIPT,
               bash: str | None = None) -> Flask:
    app = Flask(__name__)
    # Refuse other Host headers, so a website cannot reach the dashboard via DNS rebinding.
    app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1"]
    app.json.sort_keys = False
    output = Path(output).resolve()
    bash = bash or os.environ.get("AUTORECON_BASH") or shutil.which("bash")
    running: dict[str, subprocess.Popen] = {}

    def folder_for(text: str) -> tuple[str, Path]:
        domain = results.normalise_domain(text)
        if not domain or not (output / domain).is_dir():
            abort(404)
        return domain, output / domain

    def is_running(domain: str) -> bool:
        return domain in running and running[domain].poll() is None

    def summary(domain: str) -> dict:
        state = results.progress(output / domain)
        if is_running(domain):
            state["state"] = "running"
        elif state["state"] != "done":
            state["state"] = "stopped"  # the script ended, or was killed, before finishing
        return {"domain": domain, **state}

    @app.after_request
    def add_headers(response):
        response.headers.setdefault("Content-Security-Policy",
                                    "default-src 'self'; frame-ancestors 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/scans")
    def list_scans():
        found = [summary(p.name) for p in output.iterdir()
                 if results.normalise_domain(p.name)] if output.is_dir() else []
        return jsonify(sorted(found, key=lambda s: -(s["started"] or 0)))

    @app.post("/api/scans")
    def start_scan():
        body = request.get_json()  # rejects anything but JSON, which blocks cross-site forms
        body = body if isinstance(body, dict) else {}
        domain = results.normalise_domain(body.get("domain"))
        if not domain:
            return jsonify(error="Enter a domain name such as example.com."), 400
        if body.get("authorised") is not True:
            return jsonify(error="Confirm that you are allowed to test this domain."), 400
        if is_running(domain):
            return jsonify(error=f"A scan of {domain} is already running."), 409
        if not bash:
            return jsonify(error="bash was not found on this computer."), 500

        output.mkdir(parents=True, exist_ok=True)
        # Forward slashes keep the paths valid for Git Bash on Windows too.
        running[domain] = subprocess.Popen(  # noqa: S603  (fixed script, validated domain)
            [bash, script.as_posix(), domain, output.as_posix()],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return jsonify(domain=domain), 202

    @app.get("/api/scans/<domain>")
    def show_scan(domain):
        name = results.normalise_domain(domain)
        if name and is_running(name) and not (output / name).is_dir():
            return jsonify(domain=name, results=None, **results.progress(output / name))
        name, folder = folder_for(domain)
        return jsonify(**summary(name), results=results.load(folder))

    @app.get("/files/<domain>/<path:filename>")
    def files(domain, filename):
        _, folder = folder_for(domain)
        response = send_from_directory(folder, filename)
        # Reports contain content taken from the scanned sites: never run it as our own page.
        response.headers["Content-Security-Policy"] = "sandbox allow-popups"
        return response

    @app.errorhandler(404)
    @app.errorhandler(415)
    def plain_error(error):
        return jsonify(error=error.description), error.code

    return app


def main() -> None:
    parser = argparse.ArgumentParser(prog="autorecon", description=__doc__)
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--output", type=Path, default=Path("results"))
    args = parser.parse_args()
    # Localhost only: anyone who can open the dashboard can start scans from this computer.
    create_app(args.output).run(host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
