#!/usr/bin/env python3
import os
import sys
import time
from urllib.parse import urlparse

import requests
from requests.auth import HTTPBasicAuth


def parse_pr_url(pr_url: str):
    pr_url = pr_url.strip()
    u = urlparse(pr_url)
    base_url = f"{u.scheme}://{u.netloc}"
    parts = [p for p in u.path.split("/") if p]

    # /projects/{PROJECT}/repos/{REPO}/pull-requests/{ID}/overview|commits|diff...
    if len(parts) < 6 or parts[0] != "projects" or parts[2] != "repos" or parts[4] != "pull-requests":
        raise ValueError(f"Unrecognized PR URL format: {pr_url}")

    project_key = parts[1]
    repo_slug = parts[3]
    pr_id = int(parts[5])
    return base_url, project_key, repo_slug, pr_id


def load_links_from_file(path: str):
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            out.append(s)
    return out


def build_session(user: str, pw: str, base_url: str) -> requests.Session:
    s = requests.Session()
    s.auth = HTTPBasicAuth(user, pw)

    # Key fix for your error:
    # Bypass Atlassian XSRF check for REST calls (common requirement in some setups)
    s.headers.update({
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Atlassian-Token": "no-check",
        "Origin": base_url,  # helps with CSRF/origin checks in some deployments/proxies
    })
    return s


def get_pr_details(session: requests.Session, base_url: str, project: str, repo: str, pr_id: int):
    url = f"{base_url}/rest/api/1.0/projects/{project}/repos/{repo}/pull-requests/{pr_id}"
    r = session.get(url, timeout=30, allow_redirects=False)
    if r.status_code in (301, 302, 303, 307, 308):
        raise RuntimeError(f"Redirected when fetching PR details (HTTP {r.status_code}). Likely SSO/login redirect.")
    if r.status_code != 200:
        raise RuntimeError(f"Failed to fetch PR details: HTTP {r.status_code} {r.text}")
    return r.json()


def merge_pr(session: requests.Session, base_url: str, project: str, repo: str, pr_id: int, version: int):
    url = f"{base_url}/rest/api/1.0/projects/{project}/repos/{repo}/pull-requests/{pr_id}/merge"
    r = session.post(url, params={"version": version}, timeout=60, allow_redirects=False)
    if r.status_code in (301, 302, 303, 307, 308):
        raise RuntimeError(f"Redirected on merge (HTTP {r.status_code}). Likely SSO/login redirect.")
    return r


def main(argv):
    if len(argv) < 2:
        print("Usage: merge_prs.py prs.txt  OR  merge_prs.py <url1> <url2> ...")
        return 2

    # user = os.getenv("BITBUCKET_USER")
    # pw = os.getenv("BITBUCKET_PASS")
    user = "marahmed"
    pw = "u22alo9hl4L5sl5b6Ch1"
    if not user or not pw:
        print("Set BITBUCKET_USER and BITBUCKET_PASS in env.")
        return 2

    if len(argv) == 2 and os.path.isfile(argv[1]):
        links = load_links_from_file(argv[1])
    else:
        links = argv[1:]

    if not links:
        print("No PR links provided.")
        return 2

    results = []
    session_by_base = {}

    for idx, link in enumerate(links, start=1):
        print(f"\n[{idx}/{len(links)}] Processing: {link}")
        try:
            base_url, project, repo, pr_id = parse_pr_url(link)

            if base_url not in session_by_base:
                session_by_base[base_url] = build_session(user, pw, base_url)
            session = session_by_base[base_url]

            pr = get_pr_details(session, base_url, project, repo, pr_id)
            state = pr.get("state")
            version = pr.get("version")
            title = pr.get("title", "")

            if state != "OPEN":
                msg = f"SKIP: PR #{pr_id} not OPEN (state={state})"
                print(msg)
                results.append(("SKIP", link, msg))
                continue

            if version is None:
                raise RuntimeError("PR version missing (cannot safely merge).")

            resp = merge_pr(session, base_url, project, repo, pr_id, version)
            if resp.status_code == 200:
                msg = f"OK: merged PR #{pr_id} | {title}"
                print(msg)
                results.append(("OK", link, msg))
            else:
                msg = f"FAIL: HTTP {resp.status_code} {resp.text}"
                print(msg)
                results.append(("FAIL", link, msg))

        except Exception as e:
            msg = f"ERROR: {e}"
            print(msg)
            results.append(("ERROR", link, msg))

        time.sleep(0.25)

    ok = sum(1 for s, _, _ in results if s == "OK")
    skip = sum(1 for s, _, _ in results if s == "SKIP")
    bad = sum(1 for s, _, _ in results if s in ("FAIL", "ERROR"))

    print("\n=== Summary ===")
    print(f"OK={ok} SKIP={skip} FAIL/ERROR={bad}")

    if bad:
        print("\nFailures:")
        for s, link, msg in results:
            if s in ("FAIL", "ERROR"):
                print(f"- {link}\n  {msg}")

    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
