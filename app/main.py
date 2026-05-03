import os
import requests
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from dotenv import load_dotenv

from app.models import PRResolved, PRInput
from app.bitbucket import parse_pr_url, build_session, get_pr_details, merge_pr, get_pr_activities
from app.mapping import derive_jenkins_job_url, get_blue_ocean_url
from app.jenkins import get_job_state
from app.argocd import get_application_status

load_dotenv()

BITBUCKET_USER = os.getenv("BITBUCKET_USER", "")
BITBUCKET_PASS = os.getenv("BITBUCKET_PASS", "")
BITBUCKET_BASE_DEFAULT = os.getenv("BITBUCKET_BASE", "").rstrip("/")

JENKINS_BASE = os.getenv("JENKINS_BASE", "").rstrip("/")
JENKINS_PREFIX_TEMPLATE = os.getenv("JENKINS_PREFIX_TEMPLATE", "/job/{env}/job/validate-release/job")
JENKINS_USER = os.getenv("JENKINS_USER", "")
JENKINS_PASS = os.getenv("JENKINS_PASS", "")

ARGOCD_SERVER = os.getenv("ARGOCD_SERVER", "")
ARGOCD_APP_TEMPLATE = os.getenv("ARGOCD_APP_TEMPLATE", "{env}-{repo_slug}")

app = FastAPI()
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse("index.html", {
        "request": request,
        "bitbucket_base": BITBUCKET_BASE_DEFAULT,
        "jenkins_base": JENKINS_BASE,
        "jenkins_prefix_template": JENKINS_PREFIX_TEMPLATE,
    })


def process_pr(pr_url, session):
    pr_url = (pr_url or "").strip()
    if not pr_url:
        return None

    resolved = PRResolved(
        pr_url=pr_url,
        bitbucket_base="",
        project_key="",
        repo_slug="",
        pr_id=0,
    )

    try:
        bb_base, project_key, repo_slug, pr_id = parse_pr_url(pr_url)
        resolved.bitbucket_base = bb_base
        resolved.project_key = project_key
        resolved.repo_slug = repo_slug
        resolved.pr_id = pr_id

        print(f"DEBUG process_pr: Fetching PR {pr_id} from Bitbucket")
        pr = get_pr_details(session, bb_base, project_key, repo_slug, pr_id)

        resolved.pr_title = pr.get("title") or ""
        resolved.pr_state = pr.get("state") or ""
        resolved.pr_version = pr.get("version", 0)

        from_ref = pr.get("fromRef") or {}
        to_ref = pr.get("toRef") or {}

        # If merged, try to get the actual merge commit. 
        # Otherwise use the latest source commit.
        merge_commit = pr.get("properties", {}).get("mergeCommit", {}).get("id")
        
        if resolved.pr_state == "MERGED" and not merge_commit:
            # Fallback: check activities
            try:
                acts = get_pr_activities(session, bb_base, project_key, repo_slug, pr_id)
                # Look for action=MERGED
                for item in acts.get("values", []):
                    if item.get("action") == "MERGED":
                        c = item.get("commit")
                        if c:
                            merge_commit = c.get("id")
                            break
            except Exception as ex:
                print(f"Failed to get activities for {pr_id}: {ex}")

        source_commit = from_ref.get("latestCommit")
        
        resolved.latest_commit = source_commit or ""
        resolved.merge_commit = merge_commit or ""
        resolved.from_branch = (from_ref.get("displayId") or from_ref.get("id") or "")
        resolved.to_branch = (to_ref.get("displayId") or to_ref.get("id") or "")

        if not resolved.from_branch:
            raise RuntimeError("Could not resolve source branch name from PR details.")

        env = (project_key or "").lower()  # ALPHA -> alpha

        # For Merged PRs, look at the target branch for the build.
        # For Open PRs, look at the source branch.
        jenkins_branch = resolved.to_branch if resolved.pr_state == "MERGED" else resolved.from_branch

        # Store the API URL before overwriting it with the Blue Ocean URL
        api_job_url = derive_jenkins_job_url(
            jenkins_base=JENKINS_BASE,
            jenkins_prefix_template=JENKINS_PREFIX_TEMPLATE,
            env=env,
            repo_slug=repo_slug,
            branch_name=jenkins_branch,
        )
        # resolved.jenkins_job_url was used for state fetching, but then overwritten for display.
        
        # Determine target commit for build filtering
        target_commit_for_jenkins = resolved.merge_commit if resolved.pr_state == "MERGED" else resolved.latest_commit
        
        # Determine min timestamp for build filtering (only for merged PRs) fallback
        min_ts = 0
        if resolved.pr_state == "MERGED":
            min_ts = pr.get("closedDate", 0)

        print(f"DEBUG process_pr: Calling get_job_state for {api_job_url} with target {target_commit_for_jenkins}")
        j = get_job_state(api_job_url, min_timestamp=min_ts, target_commit=target_commit_for_jenkins)
        print(f"DEBUG process_pr: get_job_state returned state: {j.get('state')}")
        print(f"DEBUG process_pr j result dict: {j}")
        
        resolved.jenkins_state = j.get("state", "")
        
        # If we found a build, convert URL to Blue Ocean format
        # Always use the Pipeline Activity URL for the "Jenkins" column link
        resolved.jenkins_job_url = get_blue_ocean_url(
            JENKINS_BASE,
            env, 
            repo_slug, 
            jenkins_branch,
            build_number=None
        )

        # Initialize b_commits outside of the build verification loop to avoid UnboundLocalError
        b_commits = []

        # If we found a build, convert URL to Blue Ocean format for the build link
        b_num = j.get("build_number")
        print(f"DEBUG process_pr b_num value to evaluate: {b_num}")
        if b_num:
            resolved.jenkins_build_number = b_num
            resolved.jenkins_build_url = get_blue_ocean_url(
                JENKINS_BASE,
                env, 
                repo_slug, 
                jenkins_branch, 
                b_num
            )
            
            # Fetch full build details to get commit hash
            # The 'lastBuild' object from multi-branch pipeline API is often shallow.
            # We need to hit the build URL's api/json endpoint.
            # Constructed URL: .../job/{branch}/job/{build}/api/json
            
            # Reconstruct the API URL for the specific build
            # We use api_job_url which is .../job/{branch} (may or may not end in slash)
            base_api_url = api_job_url.rstrip('/')
            build_api_url = f"{base_api_url}/{b_num}/api/json"
            
            try:
                kwargs = {"timeout": 5, "verify": False}
                if JENKINS_USER and JENKINS_PASS:
                    kwargs["auth"] = (JENKINS_USER, JENKINS_PASS)
                    
                b_resp = requests.get(build_api_url, **kwargs)
                if b_resp.status_code == 200:
                    b_data = b_resp.json()
                    
                    # Extract commit from actions -> lastBuiltRevision -> SHA1
                    # Or changeSets -> items -> commitId
                    print(f"DEBUG process_pr extracting commits for {build_api_url}")
                    actions = b_data.get("actions", [])
                    print(f"DEBUG process_pr found {len(actions)} actions")
                    for a in actions:
                        if not a: continue
                        rev = a.get("lastBuiltRevision", {})
                        if "SHA1" in rev:
                            b_commits.append(rev["SHA1"])
                        for br in rev.get("branch", []):
                            if "SHA1" in br:
                                b_commits.append(br["SHA1"])
                                
                        rev2 = a.get("revision", {})
                        if "SHA1" in rev2:
                            b_commits.append(rev2["SHA1"])
                        for br in rev2.get("branch", []):
                            if "SHA1" in br:
                                b_commits.append(br["SHA1"])

                    if not b_commits:
                         cs = b_data.get("changeSet", {}).get("items", [])
                         if cs:
                             b_commits.append(cs[0].get("commitId", ""))
                    
                    tc = target_commit_for_jenkins.strip().lower()
                    matched_commit = ""
                    for bc in b_commits:
                        if not bc: continue
                        bc_low = bc.strip().lower()
                        print(f"DEBUG: Comparing build commit {bc_low} against target {tc}")
                        if bc_low.startswith(tc) or tc.startswith(bc_low):
                            matched_commit = bc
                            print(f"DEBUG: MATCH FOUND! {bc}")
                            break
                            
                    if not matched_commit and b_commits:
                        # Fallback to the first one found if no match 
                        matched_commit = b_commits[0]
                        print(f"DEBUG: No match found, falling back to {matched_commit}")
                        
                    resolved.jenkins_build_commit = matched_commit
                else:
                    print(f"DEBUG process_pr FETCH BUILD DETAILS FAILED: {b_resp.status_code} {b_resp.text}")
                    
            except Exception as bx:
                print(f"DEBUG: Failed to fetch build details: {bx}")
            
            # If building, try to get current stage via wfapi
            if j.get("building"):
                 base_api_url = api_job_url.rstrip('/')
                 wfapi_url = f"{base_api_url}/{b_num}/wfapi/describe"
                 try:
                     kwargs = {"timeout": 5, "verify": False}
                     if JENKINS_USER and JENKINS_PASS:
                         kwargs["auth"] = (JENKINS_USER, JENKINS_PASS)
                         
                     w_resp = requests.get(wfapi_url, **kwargs)
                     if w_resp.status_code == 200:
                         w_data = w_resp.json()
                         stages = w_data.get("stages", [])
                         current_stage_name = ""
                         
                         # Find the running stage or the last completed one
                         for s in stages:
                             status = s.get("status")
                             name = s.get("name")
                             if status == "IN_PROGRESS":
                                 current_stage_name = name
                                 # Keep checking in case of parallel branches, but usually last IN_PROGRESS is good
                             elif status == "SUCCESS":
                                 # Track last success if we don't find IN_PROGRESS (e.g. just finished one, starting next)
                                 if not current_stage_name:
                                     current_stage_name = f"Done: {name}" 
                                 
                         if current_stage_name:
                             resolved.jenkins_current_stage = current_stage_name
                             
                 except Exception as wx:
                     print(f"DEBUG: Failed to fetch wfapi: {wx}")

        else:
            resolved.jenkins_build_url = ""

        # Enforce "Don't show build unless for the merged commit"
        # If PR is MERGED, and we have a merge_commit, check if the found build matches it.
        # If not, set state to "WAITING" and hide build details.
        
        print(f"DEBUG Jenkins State BEFORE ENFORCEMENT: {resolved.jenkins_state}, Build commit: {resolved.jenkins_build_commit}, Merge Commit: {resolved.merge_commit}")
        
        if resolved.pr_state == "MERGED":
            if resolved.merge_commit:
                # Check if we have a build commit and if it matches
                # normalize both to be safe
                bc = (resolved.jenkins_build_commit or "").strip().lower()
                mc = (resolved.merge_commit or "").strip().lower()
                
                # If we don't have a build yet, or the build commit doesn't match the merge commit
                # Note: We use startswith to handle potential short hashes, though usually they are full.
                match = False
                if bc and mc:
                    if bc.startswith(mc) or mc.startswith(bc):
                        match = True
                
                print(f"DEBUG ENFORCEMENT MATCH RESULT: {match} (bc='{bc}', mc='{mc}')")
                
                # If we don't have a match, but j has a "state" from the timestamp fallback, 
                # we should allow the build to be shown rather than gating it.
                if not match and not b_commits:
                    resolved.jenkins_state = "WAITING"
                    resolved.jenkins_build_number = None
                    resolved.jenkins_build_url = "" # Hide details
                    resolved.jenkins_result = None
                    resolved.jenkins_building = False # Waiting to start
                    resolved.jenkins_failed_stage = ""
                    resolved.jenkins_current_stage = ""
        else:
            # STRICT REQUIREMENT: "it shouldn't show the build pipeline if the commit is not yet merged"
            # If PR is NOT merged (e.g. OPEN, DECLINED), suppress ALL build info.
            resolved.jenkins_state = "NO_BUILDS" # Or a custom state if we want to be explicit like "PENDING_MERGE"
            resolved.jenkins_build_number = None
            resolved.jenkins_build_url = ""
            resolved.jenkins_result = None
            resolved.jenkins_building = False
            resolved.jenkins_build_commit = ""
            resolved.jenkins_failed_stage = ""
            resolved.jenkins_current_stage = ""

        resolved.jenkins_building = j.get("building")
        resolved.jenkins_result = j.get("result")
        resolved.jenkins_in_queue = j.get("inQueue")
        resolved.jenkins_failed_stage = j.get("failed_stage", "")

        # ArgoCD check
        # Construct app name
        app_name = ARGOCD_APP_TEMPLATE.format(
            env=env, 
            repo_slug=repo_slug, 
            project_key=project_key,
            branch=jenkins_branch
        )
        
        # Fix for double-env issue
        if env:
            double_env = f"{env}-{env}"
            if double_env in app_name:
                app_name = app_name.replace(double_env, env)
        
        ARGOCD_TOKEN = os.getenv("ARGOCD_TOKEN", "")
        argo = get_application_status(ARGOCD_SERVER, app_name, ARGOCD_TOKEN)
        
        resolved.argocd_app_name = argo.get("name", "")
        resolved.argocd_app_url = argo.get("url", "")
        resolved.argocd_health_status = argo.get("health", "")
        resolved.argocd_sync_status = argo.get("sync", "")
        resolved.argocd_revision = argo.get("revision", "")
        resolved.argocd_resource_summary = argo.get("resource_summary", "")
        resolved.argocd_pods = argo.get("pods", [])
        resolved.argocd_error = argo.get("error", "")
        
        # Commit Matching Logic
        # If MERGED, we expect the environment to run the MERGE COMMIT.
        # If OPEN, we expect the environment to run the LATEST (SOURCE) COMMIT.
        target_commit = resolved.merge_commit if resolved.pr_state == "MERGED" else resolved.latest_commit
        tc = (target_commit or "").strip().lower()

        lc = (resolved.latest_commit or "").strip().lower() # Keep for reference if needed
        ar = (resolved.argocd_revision or "").strip().lower()
        
        resolved.argocd_commit_match = False
        resolved.argocd_short_revision = ar[:7] # default fallback

        if tc and ar:
            # Direct match (short or long)
            if tc.startswith(ar) or ar.startswith(tc):
                resolved.argocd_commit_match = True
                resolved.argocd_short_revision = ar[:7]
            else:
                # Handle composite revision like "release-1-0-abc1234"
                parts = ar.split('-')
                last_part = parts[-1] if parts else ""
                if len(last_part) >= 7:
                     if tc.startswith(last_part) or last_part.startswith(tc):
                        resolved.argocd_commit_match = True
                     # If it looks like a hash, use it as short revision
                     import re
                     if re.match(r'^[0-9a-f]{7,40}$', last_part):
                         resolved.argocd_short_revision = last_part[:7]
        
        # Per-Pod Commit Check
        all_pods_match = True if resolved.argocd_pods else False
        
        for pod in resolved.argocd_pods:
            pv = (pod.get("version") or "").strip().lower()
            pod_match = False
            pod_short = pv[:7] if pv else "?"

            if tc and pv:
                 if tc.startswith(pv) or pv.startswith(tc):
                     pod_match = True
                     pod_short = pv[:7]
                 else:
                     parts = pv.split('-')
                     last_part = parts[-1] if parts else ""
                     if len(last_part) >= 7:
                         if tc.startswith(last_part) or last_part.startswith(tc):
                             pod_match = True
                         import re
                         if re.match(r'^[0-9a-f]{7,40}$', last_part):
                             pod_short = last_part[:7]
            
            pod["match"] = pod_match
            pod["short_version"] = pod_short
            
            if not pod_match:
                all_pods_match = False
        
        # Enhance global match: If we have pods, they ALL must match
        if resolved.argocd_pods:
             resolved.argocd_commit_match = resolved.argocd_commit_match and all_pods_match

        if not ARGOCD_SERVER:
                resolved.argocd_error = "Missing ARGOCD_SERVER"
        elif not resolved.argocd_app_url and not resolved.argocd_error:
                resolved.argocd_error = f"not found"

    except Exception as e:
        print(f"DEBUG process_pr EXCEPTION: {e}")
        resolved.error = str(e)

    return resolved.model_dump()


import concurrent.futures

@app.post("/api/resolve")
async def resolve(request: Request):
    payload = await request.json()
    links = payload.get("links", [])
    items = []

    if not BITBUCKET_USER or not BITBUCKET_PASS:
        return JSONResponse(status_code=400, content={"error": "Missing BITBUCKET_USER / BITBUCKET_PASS in .env"})

    if not JENKINS_BASE:
        return JSONResponse(status_code=400, content={"error": "Missing JENKINS_BASE in .env"})

    session = build_session(BITBUCKET_USER, BITBUCKET_PASS)

    # Parallel Execution
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        # Submit all tasks
        futures = [executor.submit(process_pr, link, session) for link in links]
        
        # Retrieve results as they complete (or in order if we used map, sticking to list comprehension preserves order roughly if we just collect futures)
        # Actually standard practice to preserve order matching input:
        results = [f.result() for f in futures]
        
        # Filter out None results (empty lines)
        items = [r for r in results if r is not None]

    return {"items": items}


@app.post("/api/merge")
async def merge_endpoint(request: Request):
    payload = await request.json()
    link = payload.get("link", "")
    
    if not link:
        return JSONResponse(status_code=400, content={"error": "Missing 'link'"})

    if not BITBUCKET_USER or not BITBUCKET_PASS:
        return JSONResponse(status_code=400, content={"error": "Missing auth in .env"})

    session = build_session(BITBUCKET_USER, BITBUCKET_PASS)

    try:
        bb_base, project_key, repo_slug, pr_id = parse_pr_url(link)
        
        # Fresh fetch to get latest version
        pr = get_pr_details(session, bb_base, project_key, repo_slug, pr_id)
        version = pr.get("version")
        state = pr.get("state")

        if state != "OPEN":
            return JSONResponse(status_code=400, content={"error": f"PR is not OPEN (state={state})"})

        if version is None:
            return JSONResponse(status_code=400, content={"error": "PR version missing"})

        resp = merge_pr(session, bb_base, project_key, repo_slug, pr_id, version)
        
        if resp.status_code == 200:
            return {"status": "merged", "pr_id": pr_id}
        elif resp.status_code == 409:
            err = resp.json().get("errors", [{}])[0].get("message", "Conflict or merge check failed")
            return JSONResponse(status_code=409, content={"error": err})
        else:
            return JSONResponse(status_code=resp.status_code, content={"error": f"HTTP {resp.status_code} {resp.text}"})

    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
