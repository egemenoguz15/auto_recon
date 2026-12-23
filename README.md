# AutoRecon

Runs the usual reconnaissance tools against one domain, in order, and shows the results in a local web dashboard. The scan itself is a plain Bash script, so it also works on its own.

> **Only scan domains you own or have written permission to test.** Port scans and mass requests against other people's systems can be illegal.

![Dashboard after a finished scan: seven steps, totals, a takeover warning and a table of live hosts](docs/dashboard.jpg)

*The screenshots show made-up results for `example.com`.*

<details>
<summary>On a phone-sized screen, dark theme</summary>

<img src="docs/phone.jpg" width="300" alt="The same dashboard in a narrow window with the dark theme">

</details>

## What it does

| Step | Tool | Result |
|---|---|---|
| Subdomains | assetfinder, amass, certspotter, sublist3r | One merged list, limited to the target domain |
| Live hosts | httprobe | Hosts that answer on port 80 or 443 |
| Takeover | subjack | Subdomains that may point to abandoned services |
| Technologies | whatweb | Servers, frameworks and versions |
| Archived URLs | waybackurls | Old URLs, query parameters, and lists per file type |
| Open ports | nmap | The 100 most common ports |
| Screenshots | EyeWitness | An HTML report with one image per site |

A missing tool is not an error: its step is marked as skipped and the scan goes on.

## Setup

Made for Linux (Kali, Debian, Ubuntu) or WSL. Needs Bash and Python 3.11 or newer.

```bash
git clone https://github.com/egemenoguz15/auto_recon.git
cd auto_recon
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
```

Install the scanners you want to use:

```bash
sudo apt install nmap whatweb amass sublist3r eyewitness   # package names on Kali
go install github.com/tomnomnom/assetfinder@latest
go install github.com/tomnomnom/httprobe@latest
go install github.com/tomnomnom/waybackurls@latest
go install github.com/haccer/subjack@latest
```

## Usage

Dashboard, at http://localhost:5000:

```bash
autorecon                        # options: --port 8080 --output ~/scans
```

Script only:

```bash
./recon.sh example.com           # writes to results/example.com/
```

Optional environment variables: `EYEWITNESS` (path to `EyeWitness.py`), `SUBJACK_FINGERPRINTS` (path to `fingerprints.json`), `AMASS_TIMEOUT` (default `15m`).

## Safety of the dashboard

Anyone who can open the dashboard can start scans from your computer, so it:

- listens on `127.0.0.1` only and refuses requests for other host names,
- accepts only valid domain names and never passes user input through a shell,
- shows scanned content as plain text, and opens EyeWitness reports in a sandbox.

There is no login. Do not put it on a public server.

## Development

```bash
pip install pytest ruff
pytest
ruff check .
```

The tests run the real script with fake scanners from `tests/stubs`, so they never touch the network.

## Türkçe özet

Tek bir alan adı için alt alan adı keşfi, canlılık, teknoloji, arşiv ve port taramalarını sırayla çalıştırır, sonuçları yerel bir web panelinde gösterir. Yalnızca size ait olan veya test izniniz bulunan alan adlarında kullanın.
