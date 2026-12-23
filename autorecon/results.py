"""Read what recon.sh wrote to a scan folder."""

import json
import re
from pathlib import Path
from xml.etree import ElementTree  # noqa: S405  (only parses nmap's own output)

STEPS = ["subdomains", "live", "takeover", "technologies", "wayback", "ports", "screenshots"]
DOMAIN = re.compile(r"(?=.{4,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
                    r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])")
# WhatWeb plugins that describe the response rather than the software behind it.
NOISE = {"Country", "IP", "Title", "HTML5", "Script", "Cookies", "HttpOnly", "Email",
         "UncommonHeaders", "RedirectLocation", "Meta-Refresh-Redirect", "Open-Graph-Protocol"}


def normalise_domain(text: object) -> str | None:
    """Return a clean domain name, or None if ``text`` is not one."""
    if not isinstance(text, str):
        return None
    domain = text.strip().lower().rstrip(".")
    return domain if DOMAIN.fullmatch(domain) else None


def _lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [s for s in path.read_text("utf-8", "replace").splitlines() if s.strip()]


def progress(folder: Path) -> dict:
    """State of the whole scan and of each step, from progress.tsv."""
    steps = {name: {"name": name, "state": "waiting", "note": ""} for name in STEPS}
    scan = {"state": "waiting", "started": None, "updated": None}
    for line in _lines(folder / "progress.tsv"):
        parts = line.split("\t")
        if len(parts) != 4 or not parts[0].isdigit():
            continue  # a line that is still being written
        time, name, state, note = int(parts[0]), *parts[1:]
        scan["started"] = scan["started"] or time
        scan["updated"] = time
        if name == "scan":
            scan["state"] = state
        elif name in steps:
            steps[name].update(state=state, note=note)
    return {**scan, "steps": list(steps.values())}


def open_ports(path: Path) -> dict[str, list[dict]]:
    """Open ports per host name from an nmap XML file."""
    try:
        root = ElementTree.parse(path).getroot()  # noqa: S314
    except (OSError, ElementTree.ParseError):
        return {}
    found = {}
    for host in root.iter("host"):
        names = [n.get("name") for n in host.iter("hostname") if n.get("type") == "user"]
        names = names or [a.get("addr") for a in host.iter("address")][:1]
        ports = []
        for port in host.iter("port"):
            state, service = port.find("state"), port.find("service")
            if state is not None and state.get("state") == "open":
                ports.append({"port": int(port.get("portid")),
                              "service": service.get("name", "") if service is not None else ""})
        for name in names:
            found[name] = ports
    return found


def technologies(path: Path) -> dict[str, list[str]]:
    """Detected software per host name from WhatWeb's JSON log."""
    try:
        entries = json.loads(path.read_text("utf-8", "replace"))
    except (OSError, ValueError):
        return {}
    found: dict[str, list[str]] = {}
    for entry in entries:
        host = re.sub(r"^https?://|[:/].*$", "", entry.get("target", ""))
        names = found.setdefault(host, [])
        for plugin, details in entry.get("plugins", {}).items():
            if plugin in NOISE:
                continue
            extra = (details.get("version") or details.get("string") or [""])[0]
            label = f"{plugin} {extra}".strip()
            if label not in names:
                names.append(label)
    return {host: names for host, names in found.items() if host}


def load(folder: Path) -> dict:
    live = _lines(folder / "subdomains/live.txt")
    ports = open_ports(folder / "ports/nmap.xml")
    software = technologies(folder / "technologies/whatweb.json")
    report = folder / "screenshots/report.html"
    return {
        "subdomains": _lines(folder / "subdomains/all.txt"),
        "live": [{"host": host, "ports": ports.get(host, []),
                  "technologies": software.get(host, [])} for host in live],
        "takeovers": _lines(folder / "takeover/candidates.txt"),
        "archived_urls": len(_lines(folder / "wayback/urls.txt")),
        "screenshots": report.is_file(),
    }
