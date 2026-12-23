import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from autorecon import results
from autorecon.app import create_app

ROOT = Path(__file__).parent.parent
STUBS = Path(__file__).parent / "stubs"


def find_bash() -> str:
    """On Windows a plain "bash" can be WSL, which cannot see these paths. Prefer Git Bash."""
    git = shutil.which("git")
    if os.name == "nt" and git:
        for parent in Path(git).parents:
            for candidate in (parent / "bin/bash.exe", parent / "usr/bin/bash.exe"):
                if candidate.exists():
                    return str(candidate)
    return shutil.which("bash") or pytest.skip("bash is not installed")


@pytest.fixture
def stub_tools(tmp_path, monkeypatch):
    """Put fake scanners first on PATH, so no test touches the network."""
    monkeypatch.setenv("PATH", f"{STUBS}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", tmp_path.as_posix())
    monkeypatch.delenv("EYEWITNESS", raising=False)


def run_script(*args):
    return subprocess.run([find_bash(), (ROOT / "recon.sh").as_posix(), *args],
                          capture_output=True, text=True, timeout=60)


@pytest.fixture
def client(tmp_path):
    return create_app(tmp_path / "out", bash=find_bash()).test_client()


@pytest.mark.parametrize("bad", ["", "localhost", "a b.com", "../etc", "-x.com", "x.com;id",
                                 "example.com/a", "http://example.com", None, 5])
def test_bad_domains_are_refused(bad, client, stub_tools):
    assert results.normalise_domain(bad) is None
    assert client.post("/api/scans", json={"domain": bad, "authorised": True}).status_code == 400
    if isinstance(bad, str) and bad:
        assert run_script(bad).returncode == 2


def test_domains_are_normalised():
    assert results.normalise_domain(" WWW.Example.co.uk.\n") == "www.example.co.uk"


def test_script_end_to_end(tmp_path, stub_tools):
    done = run_script("example.com", tmp_path.as_posix())
    assert done.returncode == 0, done.stderr
    folder = tmp_path / "example.com"

    steps = {s["name"]: s["state"] for s in results.progress(folder)["steps"]}
    assert steps.pop("screenshots") == "skipped"
    assert set(steps.values()) == {"done"}
    assert results.progress(folder)["state"] == "done"

    data = results.load(folder)
    # notexample.com, cdn.elsewhere.net and host.cloud.test are out of scope and must be dropped.
    assert data["subdomains"] == [
        "api.example.com", "db.dev.example.com", "deep.api.example.com", "deep.dev.example.com",
        "deep.old.example.com", "deep.www.example.com", "dev.example.com", "example.com",
        "old.example.com", "www.example.com"]
    live = {host["host"]: host for host in data["live"]}
    assert "old.example.com" not in live and len(live) == 9
    assert live["www.example.com"]["ports"] == [{"port": 443, "service": "https"}]
    assert live["www.example.com"]["technologies"] == ["nginx 1.27"]
    assert data["takeovers"] == ["[GITHUB] old.example.com"]
    assert data["archived_urls"] == 4
    assert (folder / "wayback/js.txt").read_text().strip().endswith("a.js?v=1")
    assert not (folder / "wayback/php.txt").exists()


def test_dashboard_runs_a_scan(client, stub_tools):
    body = {"domain": "Example.com", "authorised": True}
    assert client.post("/api/scans", json=body).status_code == 202
    assert client.post("/api/scans", json=body).status_code == 409
    for _ in range(100):
        scan = client.get("/api/scans/example.com").get_json()
        if scan["state"] == "done":
            break
        time.sleep(0.3)
    assert scan["state"] == "done"
    assert len(scan["results"]["live"]) == 9
    assert [s["domain"] for s in client.get("/api/scans").get_json()] == ["example.com"]


def test_permission_is_required(client):
    reply = client.post("/api/scans", json={"domain": "example.com"})
    assert reply.status_code == 400 and "allowed" in reply.get_json()["error"]


def test_requests_from_other_sites_are_refused(client):
    assert client.post("/api/scans", data={"domain": "example.com"}).status_code == 415
    assert client.get("/", headers={"Host": "evil.test"}).status_code == 400
    assert client.get("/").headers["Content-Security-Policy"].startswith("default-src 'self'")


def test_files_stay_inside_the_scan_folder(client, tmp_path):
    folder = tmp_path / "out/example.com"
    folder.mkdir(parents=True)
    (folder / "report.html").write_text("ok")
    (tmp_path / "secret.txt").write_text("no")
    reply = client.get("/files/example.com/report.html")
    assert reply.status_code == 200
    assert reply.headers["Content-Security-Policy"].startswith("sandbox")
    for path in ("/files/example.com/../../secret.txt", "/files/../secret.txt",
                 "/files/example.com/%2e%2e/%2e%2e/secret.txt", "/api/scans/other.com"):
        assert client.get(path).status_code == 404


def test_killed_scan_is_shown_as_stopped(client, tmp_path):
    folder = tmp_path / "out/example.com"
    folder.mkdir(parents=True)
    (folder / "progress.tsv").write_text("100\tscan\trunning\t\n101\tports\trunning\t\n102\tpo")
    scan = client.get("/api/scans/example.com").get_json()
    assert scan["state"] == "stopped" and scan["started"] == 100
