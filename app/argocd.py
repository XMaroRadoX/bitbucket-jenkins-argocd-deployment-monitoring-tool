import requests
import urllib3

# Suppress InsecureRequestWarning if using verify=False
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def get_application_status(argocd_server: str, app_name: str, token: str = "") -> dict:
    """
    Fetches the status of an ArgoCD application.
    Endpoint: /api/v1/applications/{app_name}
    """
    if not argocd_server or not app_name:
        return {}

    argocd_server = argocd_server.rstrip("/")
    url = f"{argocd_server}/api/v1/applications/{app_name}"
    # distinct from API url
    web_url = f"{argocd_server}/applications/{app_name}"

    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        # We assume no auth token is needed as per user request, 
        # but we might need to handle self-signed certs (verify=False)
        resp = requests.get(url, headers=headers, verify=False, timeout=10)
        
        if resp.status_code == 404:
            return {"name": app_name, "url": web_url, "error": "App not found"}
        
        if resp.status_code == 403:
             return {"name": app_name, "url": web_url, "error": "Auth Required (403)"}

        if resp.status_code != 200:
            print(f"DEBUG: ArgoCD API failed for {app_name}: {resp.status_code} {resp.text}")
            return {"name": app_name, "url": web_url, "error": f"HTTP {resp.status_code}"}

        data = resp.json()
        
        # Extract relevant fields
        status = data.get("status", {})
        health = status.get("health", {}).get("status", "Unknown")
        sync = status.get("sync", {}).get("status", "Unknown")
        
        # Revision (current git commit)
        # Try multiple locations
        revision = status.get("sync", {}).get("revision", "")
        if not revision:
             # Try operationState
             revision = status.get("operationState", {}).get("syncResult", {}).get("revision", "")
        if not revision:
             # Try history (last item)
             history = status.get("history", [])
             if history:
                 revision = history[-1].get("revision", "")

        # Extract images (often contains the tag/commit)
        images = status.get("summary", {}).get("images", [])
        image_tag = ""
        if images:
            # simple logic: take the first one or try to parse
            # images often look like "docker.io/repo/image:tag"
            for img in images:
                if ":" in img:
                    image_tag = img.split(":")[-1]
                    break
        
        if not revision and image_tag:
            revision = image_tag
            
        # Refined Revision Logic: Prefer SHA over Branch Name
        # If revision looks like a branch (e.g. "release", "master"), look deeper for a SHA
        import re
        is_sha = lambda s: s and re.match(r'^[0-9a-f]{7,40}$', s)
        
        if not is_sha(revision):
            # Try history for a SHA
            history = status.get("history", [])
            for h in reversed(history):
                rev = h.get("revision", "")
                if is_sha(rev):
                    revision = rev
                    print(f"DEBUG: Found SHA in history: {revision}")
                    break
            
            # If still no SHA, try operationState
            if not is_sha(revision):
                op_rev = status.get("operationState", {}).get("syncResult", {}).get("revision", "")
                if is_sha(op_rev):
                    revision = op_rev
                    print(f"DEBUG: Found SHA in operationState: {revision}")

        # Check Resources for Pod health
        # status.resources is a list of objects {kind, name, health: {status: ...}}
        resources = status.get("resources", [])
        
        # DEBUG: Print all kinds to see what we have
        kinds = [r.get("kind") for r in resources]
        print(f"DEBUG: {app_name} | Rev found: {revision} | Resources: {len(resources)} -> {kinds}")
        unhealthy_pods = []
        pod_details = []

        # 1. Parse status.resources (Fallback / Initial)
        for res in resources:
            r_kind = res.get("kind", "")
            r_health = res.get("health", {}).get("status", "")
            r_msg = res.get("health", {}).get("message", "")
            
            # List Pods, but if missing, list controllers (Deployment, etc)
            allowed_kinds = ["Pod", "Deployment", "StatefulSet", "DaemonSet", "Rollout"]
            
            if r_kind in allowed_kinds:
                display_name = res.get("name")
                if r_kind != "Pod":
                    display_name = f"[{r_kind}] {display_name}"
                    
                pod_details.append({
                    "name": display_name,
                    "status": r_health,
                    "message": r_msg
                })
                
                if r_health and r_health != "Healthy" and r_health != "Succeeded":
                    unhealthy_pods.append(f"{res.get('name')}({r_health})")

        # 2. Try to get the full resource tree to find ALL Pods (including children)
        # This overrides the above if successful and pods are found.
        tree_url = f"{argocd_server}/api/v1/applications/{app_name}/resource-tree"
        try:
            tree_resp = requests.get(tree_url, headers=headers, verify=False, timeout=5)
            if tree_resp.status_code == 200:
                tree_data = tree_resp.json()
                nodes = tree_data.get("nodes", [])
                
                # Filter for actual Pods in the tree
                tree_pods = [n for n in nodes if n.get("kind") == "Pod"]
                
                # Get global images as fallback
                global_images = status.get("summary", {}).get("images", [])
                
                if tree_pods:
                    print(f"DEBUG: Found {len(tree_pods)} pods via resource-tree")
                    # Clear previous list to prioritize accurate component status
                    pod_details = [] 
                    unhealthy_pods = []
                    
                    for p in tree_pods:
                        p_name = p.get("name")
                        p_health = p.get("health", {}).get("status", "Unknown")
                        p_msg = p.get("health", {}).get("message", "")
                        
                        # Extract version/tag
                        # 1. Try 'images' list on the node
                        p_images = p.get("images", [])
                        
                        # 2. Try 'info' list (common in ArgoCD tree)
                        # Structure: [{'name': 'Status', 'value': 'Running'}, {'name': 'Images', 'value': '...'}]
                        if not p_images:
                            info = p.get("info", [])
                            for i in info:
                                if i.get("name") in ["Images", "Image", "Container", "Containers"]:
                                    val = i.get("value", "")
                                    if val:
                                        # Might be comma separated if multiple containers
                                        p_images.extend([x.strip() for x in val.split(',') if x.strip()])
                        
                        p_version = ""
                        # Try to find a version in p_images
                        for img in p_images:
                             if ":" in img:
                                 p_version = img.split(":")[-1]
                                 break
                        
                        # 3. Fallback: If pod has no image info, but the App Global Summary has exactly 1 image
                        if not p_version and len(global_images) == 1:
                            g_img = global_images[0]
                            if ":" in g_img:
                                p_version = g_img.split(":")[-1]

                        # REFINEMENT: Filter out sidecars if we have multiple candidates?
                        # Actually, let's look at p_images again before picking p_version.
                        # We want to avoid 'istio-proxy', 'vault-agent', etc.
                        valid_images = []
                        sidecar_keywords = ["istio", "proxy", "agent", "vault", "fluentd", "logging", "sidecar"]
                        
                        for img in p_images:
                            is_sidecar = any(k in img for k in sidecar_keywords)
                            if not is_sidecar:
                                valid_images.append(img)
                        
                        # Use the first valid image for versioning
                        if valid_images:
                             for img in valid_images:
                                 if ":" in img:
                                     p_version = img.split(":")[-1]
                                     break
                        
                        pod_details.append({
                            "name": p_name,
                            "status": p_health,
                            "message": p_msg,
                            "version": p_version or ""
                        })
                        
                        if p_health and p_health != "Healthy" and p_health != "Succeeded":
                             unhealthy_pods.append(f"{p_name}({p_health})")
            else:
                print(f"DEBUG: resource-tree failed {tree_resp.status_code}")
                
        except Exception as tree_ex:
            print(f"DEBUG: Failed to fetch resource-tree: {tree_ex}")

        resource_summary = ""
        if unhealthy_pods:
            resource_summary = f"Unhealthy: {', '.join(unhealthy_pods[:2])}..."
        
        return {
            "name": app_name,
            "url": web_url,
            "health": health,
            "sync": sync,
            "revision": revision,
            "resource_summary": resource_summary,
            "pods": pod_details
        }

    except Exception as e:
        return {"name": app_name, "url": web_url, "error": str(e)}
