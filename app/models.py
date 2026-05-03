from pydantic import BaseModel
from typing import Optional


class PRInput(BaseModel):
    url: str


class PRResolved(BaseModel):
    pr_url: str
    bitbucket_base: str
    project_key: str
    repo_slug: str
    pr_id: int
    pr_title: str = ""
    pr_state: str = ""
    pr_version: int = 0
    latest_commit: str = ""
    merge_commit: str = "" # Commit hash of the merge (if merged)
    from_branch: str = ""
    to_branch: str = ""

    jenkins_job_url: str = ""
    jenkins_state: str = ""
    jenkins_build_url: str = ""
    jenkins_build_number: Optional[int] = None
    jenkins_building: Optional[bool] = None
    jenkins_result: Optional[str] = None
    jenkins_in_queue: Optional[bool] = None
    jenkins_failed_stage: str = ""
    jenkins_current_stage: str = "" # Current running stage
    jenkins_build_commit: str = "" # Commit hash built by Jenkins
    
    argocd_app_url: str = ""
    argocd_app_name: str = ""
    argocd_health_status: str = ""
    argocd_sync_status: str = ""
    argocd_revision: str = ""
    argocd_short_revision: str = ""
    argocd_resource_summary: str = ""
    argocd_error: str = ""
    argocd_pods: list = [] # List of dicts: {name, status, message}
    argocd_commit_match: bool = False

    error: str = ""
