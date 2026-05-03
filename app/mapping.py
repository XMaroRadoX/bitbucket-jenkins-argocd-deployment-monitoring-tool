from urllib.parse import quote


def double_encode_branch(branch: str) -> str:
    """
    Jenkins nested job URLs often show double-encoding for "/" in branch name.
    Example:
      release/1_1_00 -> release%2F1_1_00 -> release%252F1_1_00
    """
    once = quote(branch, safe="")   # "/" -> %2F
    twice = quote(once, safe="")    # "%" -> %25
    return twice


def derive_jenkins_job_url(
    jenkins_base: str,
    jenkins_prefix_template: str,
    env: str,
    repo_slug: str,
    branch_name: str,
) -> str:
    """
    Template mapping:
      {jenkins_base}{prefix}/{repo_slug}/job/{branch_double_encoded}/

    For your example:
      env=alpha
      repo=alpha-sama-blacklist-service
      branch=release/1_1_00

    Produces:
      https://jenkins.oke-shared.nrapp.cloud/job/alpha/job/validate-release/job/alpha-sama-blacklist-service/job/release%252F1_1_00/
    """
    if not jenkins_base:
        raise ValueError("Missing jenkins_base")

    jenkins_base = jenkins_base.rstrip("/")

    if not jenkins_prefix_template.startswith("/"):
        jenkins_prefix_template = "/" + jenkins_prefix_template
    jenkins_prefix_template = jenkins_prefix_template.rstrip("/")

    prefix = jenkins_prefix_template.format(env=env)

    branch_enc = double_encode_branch(branch_name)
    return f"{jenkins_base}{prefix}/{repo_slug}/job/{branch_enc}/"


def get_blue_ocean_url(jenkins_base: str, env: str, repo_slug: str, branch_name: str, build_number: int = None) -> str:
    """
    Constructs a Blue Ocean URL.
    Format:
      {base}/blue/organizations/jenkins/{env}%2Fvalidate-release%2F{repo_slug}/detail/{branch}/{build_num}/pipeline
    
    If build_number is None, returns the branch activity page:
      {base}/blue/organizations/jenkins/{env}%2Fvalidate-release%2F{repo_slug}/detail/{branch}/activity
    """
    jenkins_base = jenkins_base.rstrip("/")
    if not jenkins_base:
        return ""
    
    # Hardcoded structure based on user request:
    # alpha/validate-release/alpha-customer-limits-service
    # encoded: alpha%2Fvalidate-release%2Falpha-customer-limits-service
    
    pipeline_path = f"{env}/validate-release/{repo_slug}"
    # The user example shows: alpha%2Fvalidate-release%2Falpha-customer-limits-service
    # python quote(..., safe="") produces exactly this.
    pipeline_path_enc = quote(pipeline_path, safe="") 
    
    # branch is also encoded
    branch_enc = quote(branch_name, safe="")
    
    if build_number:
        return f"{jenkins_base}/blue/organizations/jenkins/{pipeline_path_enc}/detail/{branch_enc}/{build_number}/pipeline"
    else:
        # Fallback to pipeline activity view for the specific branch
        # Exact format requested: https://jenkins.../activity?branch=release%2F1_1_00
        return f"{jenkins_base}/blue/organizations/jenkins/{pipeline_path_enc}/activity?branch={branch_enc}"
