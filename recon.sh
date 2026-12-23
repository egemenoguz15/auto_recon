#!/usr/bin/env bash
# Subdomain discovery, live checks, takeover, technology, archive, port and screenshot scans.
# Only run this against domains you own or have written permission to test.
set -uo pipefail

usage() {
    echo "Usage: $0 <domain> [output-dir]"
    echo "Results go to <output-dir>/<domain>/ (default: results/<domain>/)."
}

if [[ $# -lt 1 || "$1" == "-h" || "$1" == "--help" ]]; then
    usage
    [[ $# -ge 1 ]]
    exit
fi

domain="${1,,}"
if [[ ! "$domain" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])$ ]]; then
    echo "Not a valid domain name: $1" >&2
    exit 2
fi

out="${2:-results}/$domain"
mkdir -p "$out"/{subdomains,takeover,technologies,wayback,ports}
progress="$out/progress.tsv"
: > "$progress"
exec > >(tee "$out/scan.log") 2>&1

all="$out/subdomains/all.txt"
live="$out/subdomains/live.txt"

# ---------- Helpers ----------
have() { command -v "$1" >/dev/null 2>&1; }

# Append one line that the dashboard reads: time, step, state, note.
report() {
    printf '%s\t%s\t%s\t%s\n' "$(date +%s)" "$1" "$2" "${3:-}" >> "$progress"
    printf '[%s] %-13s %-8s %s\n' "$(date +%H:%M:%S)" "$1" "$2" "${3:-}"
}

count() { [[ -f "$1" ]] && grep -c . "$1" || true; }

join() { local list; printf -v list '%s, ' "$@"; echo "${list%, }"; }

# Read any tool output and keep only host names that belong to the target.
in_scope() {
    grep -Eio '([a-z0-9_-]+\.)+[a-z0-9-]+' | tr '[:upper:]' '[:lower:]' \
        | awk -v d="$domain" '$0 == d || substr($0, length($0) - length(d)) == "." d' | sort -u
}

add_subdomains() { { cat "$all"; in_scope; } | sort -u > "$all.tmp" && mv "$all.tmp" "$all"; }

trap 'report scan stopped "Interrupted"; exit 130' INT TERM

report scan running "$domain"

# ---------- Subdomains ----------
report subdomains running
echo "$domain" > "$all"
used=()
if have assetfinder; then used+=(assetfinder); assetfinder --subs-only "$domain" | add_subdomains; fi
if have amass; then
    used+=(amass)
    timeout "${AMASS_TIMEOUT:-15m}" amass enum -d "$domain" | add_subdomains
fi
if have certspotter; then used+=(certspotter); timeout 2m certspotter "$domain" | add_subdomains; fi
if have sublist3r; then
    used+=(sublist3r)
    # Search one level deeper: every direct child of the target is a new starting point.
    awk -v d="$domain" '$0 != d { sub("\\." d "$", ""); n = split($0, p, "."); print p[n] "." d }' \
        "$all" | sort -u > "$out/subdomains/level3.txt"
    while read -r child; do
        sublist3r -d "$child" -o "$out/subdomains/sublist3r.tmp" < /dev/null > /dev/null
        [[ -f "$out/subdomains/sublist3r.tmp" ]] && add_subdomains < "$out/subdomains/sublist3r.tmp"
        rm -f "$out/subdomains/sublist3r.tmp"
    done < "$out/subdomains/level3.txt"
fi
if (( ${#used[@]} )); then
    report subdomains "done" "$(count "$all") found with $(join "${used[@]}")"
else
    report subdomains skipped "No subdomain tool installed, using only $domain"
fi

# ---------- Live hosts ----------
report live running
if have httprobe; then
    httprobe -s -p https:443 -p http:80 < "$all" | in_scope > "$live"
    report live "done" "$(count "$live") of $(count "$all") answer on port 80 or 443"
else
    cp "$all" "$live"
    report live skipped "httprobe is not installed, hosts are unverified"
fi

# ---------- Subdomain takeover ----------
if have subjack; then
    report takeover running
    fingerprints="${SUBJACK_FINGERPRINTS:-$HOME/go/src/github.com/haccer/subjack/fingerprints.json}"
    options=(-w "$all" -t 100 -timeout 30 -ssl)
    [[ -f "$fingerprints" ]] && options+=(-c "$fingerprints")
    subjack "${options[@]}" > "$out/takeover/candidates.txt"
    report takeover "done" "Candidates to check by hand: $(count "$out/takeover/candidates.txt")"
else
    report takeover skipped "subjack is not installed"
fi

# ---------- Technologies ----------
if ! have whatweb; then
    report technologies skipped "whatweb is not installed"
elif [[ ! -s "$live" ]]; then
    report technologies skipped "No live hosts"
else
    report technologies running
    rm -f "$out/technologies/whatweb.json"
    whatweb --input-file="$live" --color=never --no-errors \
        --log-json="$out/technologies/whatweb.json" > "$out/technologies/whatweb.txt"
    report technologies "done"
fi

# ---------- Archived URLs ----------
if have waybackurls; then
    report wayback running
    urls="$out/wayback/urls.txt"
    waybackurls < "$all" | sort -u > "$urls"
    grep -E '\?.*=' "$urls" | cut -d= -f1 | sort -u > "$out/wayback/parameters.txt"
    for ext in js json php aspx jsp html; do
        grep -Ei "^[^?#]*\.$ext([?#]|$)" "$urls" > "$out/wayback/$ext.txt" \
            || rm -f "$out/wayback/$ext.txt"
    done
    report wayback "done" "$(count "$urls") found"
else
    report wayback skipped "waybackurls is not installed"
fi

# ---------- Ports ----------
if ! have nmap; then
    report ports skipped "nmap is not installed"
elif [[ ! -s "$live" ]]; then
    report ports skipped "No live hosts"
else
    report ports running
    nmap -iL "$live" -T4 --top-ports 100 -oA "$out/ports/nmap"
    report ports "done"
fi

# ---------- Screenshots ----------
eyewitness="${EYEWITNESS:-}"
for path in /usr/share/eyewitness /opt/EyeWitness/Python "$HOME/EyeWitness/Python"; do
    [[ -z "$eyewitness" && -f "$path/EyeWitness.py" ]] && eyewitness="$path/EyeWitness.py"
done
if [[ ! -f "$eyewitness" ]]; then
    report screenshots skipped "EyeWitness is not installed"
elif [[ ! -s "$live" ]]; then
    report screenshots skipped "No live hosts"
else
    report screenshots running
    rm -rf "${out:?}/screenshots"
    python3 "$eyewitness" --web -f "$live" -d "$out/screenshots" --no-prompt
    report screenshots "done"
fi

report scan "done"
