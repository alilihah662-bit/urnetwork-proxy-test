#!/usr/bin/env python3
# Test URnetwork HTTPS proxies listed in the user's gist subscription.
# Runs on GitHub Actions (ubuntu-latest), which can reach the proxy gateways.
# The gist raw URL comes from the GIST_RAW_URL environment variable (a
# repository secret) so the subscription URL never appears in the repo.
# Usage: GIST_RAW_URL=<raw gist url> python3 test-proxies.py
# Output: JSON {"time": "...", "results": [{"name": ..., "ok": true/false,
# "exit_ip": "...", "error": "..."}]} written to results/latest.json
# and printed to stdout.
# NOTE: error strings are sanitized -- the proxy hostname embeds an auth
# token, so it must never appear in the output (results/latest.json is
# committed to a public repo).
import json, os, re, subprocess, sys, time, urllib.request

GIST_RAW = os.environ.get("GIST_RAW_URL", "")
if not GIST_RAW:
    print("GIST_RAW_URL is not set", file=sys.stderr)
    sys.exit(1)

def fetch_yaml():
    req = urllib.request.Request(GIST_RAW, headers={"User-Agent": "curl/8.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8")

def parse_proxies(yaml_text):
    proxies = []
    blocks = re.split(r"(?m)^\s*-\s+name:\s*", yaml_text)
    for b in blocks[1:]:
        m_name = re.match(r"(.+)", b)
        m_server = re.search(r"(?m)^\s*server:\s*(\S+)", b)
        m_port = re.search(r"(?m)^\s*port:\s*(\d+)", b)
        if m_name and m_server and m_port and m_name.group(1).strip().strip("\"").startswith("URnetwork-US-"):
            # Strip surrounding quotes: YAML names are written as name: "URnetwork-US-..."
            proxies.append({"name": m_name.group(1).strip().strip('"'),
                            "server": m_server.group(1).strip(),
                            "port": int(m_port.group(1))})
    return proxies

def test_proxy(p):
    url = f"https://{p['server']}:{p['port']}"
    cmd = ["curl", "-s", "--max-time", "15", "--proxy", url, "--proxy-insecure",
           "http://ip-api.com/json/?fields=status,query"]
    # Retry three times after short delays: a single failure may be a transient glitch.
    # With only 1 node (Free plan limit), a dead node must be replaced immediately,
    # so the retries happen inside one check instead of waiting for the next hour.
    for attempt in (1, 2, 3, 4):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            if out.returncode == 0 and out.stdout:
                try:
                    d = json.loads(out.stdout)
                    if d.get("status") == "success" and d.get("query"):
                        return {"name": p["name"], "ok": True, "exit_ip": d["query"]}
                except json.JSONDecodeError:
                    pass
                last_err = "bad response"
            else:
                last_err = f"curl rc={out.returncode}"
        except subprocess.TimeoutExpired:
            last_err = "timeout"
        if attempt == 1:
            time.sleep(5)
    return {"name": p["name"], "ok": False, "error": last_err}

def main():
    yaml_text = fetch_yaml()
    proxies = parse_proxies(yaml_text)
    results = [test_proxy(p) for p in proxies]
    payload = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "results": results}
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    os.makedirs("results", exist_ok=True)
    with open("results/latest.json", "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(text)

if __name__ == "__main__":
    main()
