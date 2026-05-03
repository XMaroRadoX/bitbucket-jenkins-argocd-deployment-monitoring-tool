from urllib.parse import urlparse
import requests
from requests.auth import HTTPBasicAuth


def parse_pr_url(pr_url: str):
    """
    Bitbucket UI PR URL example:
    https://bitbucket.nrapp.cloud/projects/ALPHA/repos/alpha-sama-blacklist-service/pull-requests/54/overview
    Or .../commits
    """
    pr_url = pr_url.strip()
    if not pr_url:
        raise ValueError("Empty PR URL")

    u = urlparse(pr_url)
    base_url = f"{u.scheme}://{u.netloc}"
    parts = [p for p in u.path.split("/") if p]

    # /projects/{PROJECT}/repos/{REPO}/pull-requests/{ID}/...
    if len(parts) < 6 or parts[0] != "projects" or parts[2] != "repos" or parts[4] != "pull-requests":
        raise ValueError(f"Unrecognized Bitbucket PR URL format: {pr_url}")

    project_key = parts[1]
    repo_slug = parts[3]
    pr_id = int(parts[5])
    return base_url, project_key, repo_slug, pr_id


def build_session(user: str, pw: str, base_url: str = "") -> requests.Session:
    s = requests.Session()
    s.auth = HTTPBasicAuth(user, pw)
    
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        # harmless for GET, useful if later you add merge actions:
        "X-Atlassian-Token": "no-check",
    }
    if base_url:
        headers["Origin"] = base_url

    s.headers.update(headers)
    return s


def get_pr_details(session: requests.Session, bitbucket_base: str, project: str, repo: str, pr_id: int) -> dict:
    url = f"{bitbucket_base}/rest/api/1.0/projects/{project}/repos/{repo}/pull-requests/{pr_id}"
    r = session.get(url, timeout=30, allow_redirects=False)
    if r.status_code in (301, 302, 303, 307, 308):
        raise RuntimeError(f"Bitbucket redirected (HTTP {r.status_code}). Likely SSO/login redirect.")
    if r.status_code != 200:
        raise RuntimeError(f"Bitbucket PR details failed: HTTP {r.status_code} {r.text}")
    
    data = r.json()
    # Debug: Print keys to see where mergeCommit is
    # print(f"DEBUG: PR Keys: {list(data.keys())}") 
    # print(f"DEBUG: PR Properties: {data.get('properties')}")
    return data


def get_pr_activities(session: requests.Session, bitbucket_base: str, project: str, repo: str, pr_id: int) -> dict:
    url = f"{bitbucket_base}/rest/api/1.0/projects/{project}/repos/{repo}/pull-requests/{pr_id}/activities"
    r = session.get(url, timeout=30, allow_redirects=False)
    if r.status_code != 200:
        return {}
    return r.json()


def merge_pr(session: requests.Session, bitbucket_base: str, project: str, repo: str, pr_id: int, version: int):
    url = f"{bitbucket_base}/rest/api/1.0/projects/{project}/repos/{repo}/pull-requests/{pr_id}/merge"
    r = session.post(url, params={"version": version}, timeout=60, allow_redirects=False)
    if r.status_code in (301, 302, 303, 307, 308):
        raise RuntimeError(f"Redirected on merge (HTTP {r.status_code}). Likely SSO/login redirect.")
    return r
