import requests
from urllib.parse import urljoin


def normalize_job_url(url: str) -> str:
    url = url.strip()
    if not url.endswith("/"):
        url += "/"
    return url


import os

# Grab env vars locally for fetch_json if needed
JENKINS_USER = os.getenv("JENKINS_USER")
JENKINS_PASS = os.getenv("JENKINS_PASS")

def fetch_json(url: str, timeout: int = 20) -> dict:
    kwargs = {
        "timeout": timeout,
        "headers": {"Accept": "application/json"},
        "allow_redirects": True,
        "verify": False # Bypass strict SSL for internal jenkins
    }
    if JENKINS_USER and JENKINS_PASS:
        kwargs["auth"] = (JENKINS_USER, JENKINS_PASS)
        
    r = requests.get(url, **kwargs)
    r.raise_for_status()
    return r.json()


def get_job_state(job_url: str, min_timestamp: int = 0, target_commit: str = None) -> dict:
    """
    Returns a normalized status dict for the job:
    - inQueue
    - lastBuild state/result/building + build url
    
    min_timestamp: if > 0, we search for the *first* build (newest to oldest) 
                   that started AFTER this timestamp (ms).
    """
    job_url = normalize_job_url(job_url)
    
    # If filtering by commit, we need to inspect builds
    if target_commit:
        tc = target_commit.strip().lower()
        try:
            # Fetch last 50 builds to find the commit
            # We need to fetch the actions to find the revision
            job = fetch_json(job_url + "api/json?tree=builds[number,url,timestamp,result,building,actions[lastBuiltRevision[SHA1,branch[SHA1]],revision[SHA1,branch[SHA1]]],changeSet[items[commitId]]]{0,50},inQueue")
        except Exception as e:
            print(f"DEBUG: fetch_json failed for targeting commit on url {job_url} with error {e}")
            return _empty_state(job_url)
            
        builds = job.get("builds", [])
        target_build = None
        
        for b in builds:
            b_commits = []
            actions = b.get("actions", [])
            for a in actions:
                if not a: continue
                # Check lastBuiltRevision
                rev = a.get("lastBuiltRevision", {})
                if "SHA1" in rev:
                    b_commits.append(rev["SHA1"])
                for br in rev.get("branch", []):
                    if "SHA1" in br:
                        b_commits.append(br["SHA1"])
                        
                # Check revision
                rev2 = a.get("revision", {})
                if "SHA1" in rev2:
                    b_commits.append(rev2["SHA1"])
                for br in rev2.get("branch", []):
                    if "SHA1" in br:
                        b_commits.append(br["SHA1"])

            if not b_commits:
                cs = b.get("changeSet", {}).get("items", [])
                if cs:
                    b_commits.append(cs[0].get("commitId", ""))
                    
            # Check if target_commit matches ANY of the commits built in this run
            matched = False
            for bc in b_commits:
                if not bc: continue
                bc = bc.strip().lower()
                if bc.startswith(tc) or tc.startswith(bc):
                    matched = True
                    break
                    
            if matched:
                target_build = b
                break

        # FALLBACK: If explicit commit matching failed or wasn't provided, 
        # fall back to timestamp matching if min_timestamp relies on it
        if not target_build and min_timestamp > 0:
            adjusted_min_ts = min_timestamp - 300000 
            for b in builds:
                ts = b.get("timestamp", 0)
                if ts >= adjusted_min_ts:
                    target_build = b
                    break
                    
        in_queue = bool(job.get("inQueue", False))
        
        if not target_build:
            # Maybe it hasn't started yet but is in queue
            return _empty_state(job_url, in_queue, state="WAITING")

        return _resolve_build_details(job_url, target_build, in_queue)

        # Reuse common logic for build details
        return _resolve_build_details(job_url, target_build, in_queue)

    else:
        # Classic behavior: get lastBuild
        job = fetch_json(job_url + "api/json")
        in_queue = bool(job.get("inQueue", False))
        last_build = job.get("lastBuild") or job.get("lastCompletedBuild")
        
        if not last_build or not last_build.get("url"):
            return _empty_state(job_url, in_queue, state="NO_BUILDS")
            
        return _resolve_build_details(job_url, last_build, in_queue)


def _empty_state(job_url, in_queue=False, state="NO_BUILDS"):
    return {
        "job_url": job_url,
        "inQueue": in_queue,
        "state": state,
        "build_url": "",
        "build_number": None,
        "building": None,
        "result": None,
        "failed_stage": "",
        "timestamp": 0
    }


def _resolve_build_details(job_url, build_summary, in_queue):
    build_url = build_summary["url"].rstrip("/") + "/"
    try:
        b = fetch_json(build_url + "api/json")
    except:
        # If specific build fetch fails
        return _empty_state(job_url, in_queue, state="FETCH_ERR")

    building = bool(b.get("building"))
    result = b.get("result")
    
    if in_queue and not building and not result:
        state = "QUEUED"
    elif building:
        state = "BUILDING"
    else:
        state = result or "UNKNOWN"

    failed_stage = ""
    if result == "FAILURE":
        failed_stage = _get_failed_stage(b.get("url", build_url))

    return {
        "job_url": job_url,
        "inQueue": in_queue,
        "state": state,
        "build_url": b.get("url", build_url),
        "build_number": b.get("number"),
        "building": building,
        "result": result,
        "failed_stage": failed_stage,
        "timestamp": b.get("timestamp", 0)
    }


def _get_failed_stage(build_url):
    try:
        # Try to use Workflow API to get stages
        # build_url usually ends with / so we append wfapi/describe
        wf_url = build_url.rstrip("/") + "/wfapi/describe"
        data = fetch_json(wf_url, timeout=5)
        stages = data.get("stages", [])
        for stage in stages:
            if stage.get("status") == "FAILED":
                return stage.get("name", "Unknown Stage")
        return "" 
    except Exception:
        return ""
