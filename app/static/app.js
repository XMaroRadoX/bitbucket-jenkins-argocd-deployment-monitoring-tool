const $ = (id) => document.getElementById(id);
let currentAbortController = null;

function badge(state) {
    const s = (state || "").toUpperCase();
    let cls = "bg-slate-800 text-slate-300 border-slate-700";

    // Jenkins States
    if (s === "SUCCESS") cls = "bg-green-900 text-green-200 font-bold border-green-800";
    if (s === "FAILURE") cls = "bg-red-900 text-red-200 font-bold border-red-800";
    if (s === "ABORTED") cls = "bg-amber-900 text-amber-200 font-medium border-amber-800";
    if (s === "UNSTABLE") cls = "bg-yellow-900 text-yellow-200 font-bold border-yellow-800";
    if (s === "BUILDING") cls = "bg-orange-900 text-orange-200 font-bold border-orange-800";
    if (s === "QUEUED") cls = "bg-blue-900 text-blue-200 font-medium border-blue-800";
    if (s === "NO_BUILDS") cls = "bg-slate-800 text-slate-500 border-slate-700";
    if (s === "WAITING") cls = "bg-slate-700 text-slate-300 font-medium border-slate-600 animate-pulse";

    // PR States
    if (s === "MERGED") cls = "bg-purple-900 text-purple-200 font-bold border-purple-800";
    if (s === "OPEN") cls = "bg-blue-900 text-blue-200 font-bold border-blue-800";
    if (s === "DECLINED") cls = "bg-red-900/50 text-red-300 font-medium border-red-800 line-through decoration-red-500";

    return `<span class="inline-flex items-center px-3 py-1 rounded-full text-xs border ${cls}">${s || "-"}</span>`;
}

function linesToLinks(text) {
    return text
        .split("\n")
        .map(x => x.trim())
        .filter(Boolean);
}

function createRowHTML(it) {
    const isMerged = it.pr_state === "MERGED";
    const targetCommitFull = isMerged && it.merge_commit ? it.merge_commit : it.latest_commit;

    const prLink = `<a class="link font-medium text-blue-400 hover:text-blue-300" target="_blank" href="${it.pr_url}">#${it.pr_id || ""}</a> ${it.pr_title ? `<div class="text-slate-400 text-xs mt-1" title="${escapeHtml(it.pr_title)}">${escapeHtml(it.pr_title)}</div>` : ""}`;

    const repo = `<div class="font-mono text-slate-300 font-medium">${escapeHtml(it.repo_slug || "-")}</div>
              <div class="text-slate-500 text-xs">${escapeHtml(it.project_key || "")} ${it.pr_state ? `| <span class="font-medium text-slate-400">${escapeHtml(it.pr_state)}</span>` : ""}</div>`;

    const branch = `<div class="font-mono text-slate-400 font-medium" title="${escapeHtml(it.from_branch)}">${escapeHtml(it.from_branch || "-")}</div>
                ${it.to_branch ? `<div class="text-slate-500 text-xs flex items-center gap-1"><span>→</span> ${escapeHtml(it.to_branch)}</div>` : ""}`;

    const isDevops = (it.project_key || "").toLowerCase() !== "alpha";

    const jenkinsBranchText = isMerged && it.to_branch ? it.to_branch : "job";
    const jenkins = it.jenkins_job_url
        ? `<a class="link font-mono text-blue-400 hover:text-blue-300" target="_blank" href="${it.jenkins_job_url}">${escapeHtml(jenkinsBranchText)}</a>`
        : (isDevops && isMerged ? `<span class="text-slate-500 font-medium italic">-</span>` : "-");

    const build = (() => {
        // Special case for DevOps Merged PRs
        if (isDevops && isMerged) {
            return `<div class="flex flex-col gap-1 items-start">
                <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-bold border bg-slate-800 text-slate-500 border-slate-700">NO DEV BUILD</span>
             </div>`;
        }
        // Special case for our custom WAITING state (Merged but waiting for build)
        if (it.jenkins_state === "WAITING") {
            return `<div class="flex flex-col gap-1 items-start">
                ${badge("WAITING")}
                <span class="text-[10px] text-slate-500 font-medium mt-1">Waiting for Merge Build...</span>
             </div>`;
        }

        // Special case: valid PR but strictly no build shown (Pending Merge)
        // If the backend suppressed it (NO_BUILDS) and PR is OPEN
        if (it.pr_state === "OPEN" && (it.jenkins_state === "NO_BUILDS" || !it.jenkins_state)) {
            return `<div class="flex flex-col gap-1 items-start">
                <span class="inline-flex items-center px-3 py-1 rounded-full text-xs border bg-slate-800 text-slate-500 border-slate-700">PENDING MERGE</span>
                <span class="text-[10px] text-slate-600 font-medium mt-1">Build starts after merge</span>
             </div>`;
        }

        if (!it.jenkins_build_url) return badge(it.jenkins_state);

        const prCommit = (it.latest_commit || "").substring(0, 7);
        const mergeCommit = (it.merge_commit || "").substring(0, 7);
        const buildCommit = (it.jenkins_build_commit || "").substring(0, 7);

        // Target Commit: If merged, we look for mergeCommit. If open, latest_commit.
        const targetCommit = isMerged ? mergeCommit : prCommit;

        let matchIcon = "";

        if (targetCommit && buildCommit) {
            if (targetCommit === buildCommit) {
                matchIcon = `<span class="text-green-400 font-bold ml-1" title="Build matches Target commit (${targetCommit})">✓</span>`;
            } else {
                // Strict Visibility: If mismatch, DON'T show the build. Show waiting.
                return `<div class="flex flex-col gap-1 items-start">
                    ${badge("WAITING")}
                    <span class="text-[10px] text-slate-500 font-medium mt-1">Pending Build for ${targetCommit}...</span>
                    <span class="text-[9px] text-slate-600">Last built: ${buildCommit}</span>
                 </div>`;
            }
        }

        return `<div class="flex flex-col gap-1 items-start">
       ${badge(it.jenkins_state)}
       <a class="link font-mono text-xs text-blue-400 hover:text-blue-300 mt-1 flex items-center" target="_blank" href="${it.jenkins_build_url}">
         build #${it.jenkins_build_number ?? "?"} ${matchIcon}
       </a>
       ${it.jenkins_current_stage ? `<div class="text-[10px] text-blue-300 font-bold mt-0.5 flex items-center gap-1"><span class="animate-pulse">▶</span> ${escapeHtml(it.jenkins_current_stage)}</div>` : ""}
       ${it.jenkins_failed_stage ? `<div class="text-[10px] text-red-400 font-bold mt-0.5" title="${escapeHtml(it.jenkins_failed_stage)}">Failed at: ${escapeHtml(it.jenkins_failed_stage)}</div>` : ""}
     </div>`;
    })();

    const argo = (() => {
        if (isDevops && isMerged) {
            return `<div class="flex flex-col gap-1 items-start">
                <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-bold border bg-slate-800 text-slate-500 border-slate-700">NO DEV APP</span>
             </div>`;
        }

        if (!it.argocd_app_url && !it.argocd_error) return "-";

        if (it.argocd_error) {
            return `<div class="text-xs text-red-400 font-mono break-all max-w-[150px]">${escapeHtml(it.argocd_error)}</div>`;
        }

        // Pod Details
        // Show as a mini-table or distinct list
        const pods = (it.argocd_pods || []).map(p => {
            const isGood = ["Running", "Succeeded", "Healthy", "Synced"].includes(p.status);

            // Match logic from backend
            // If p.match is explicitly false, it's a mismatch. 
            // If undefined (e.g. backend error), treat neutral or warning? 
            // Backend sends 'match' boolean.
            const isMatch = p.match !== false;

            let statusColor = isGood ? "text-green-400" : "text-red-400 font-bold";
            let icon = isGood ? "●" : "✖";

            // Highlight mismatch even if healthy
            if (!isMatch) {
                statusColor = "text-amber-400 font-bold";
                icon = "⚠";
            }

            const verDisplay = p.short_version ? `[${p.short_version}]` : "";

            return `<div class="flex justify-between items-center text-xs font-mono border-b border-slate-800 last:border-0 py-1.5">
                <div class="flex flex-col">
                    <span class="text-slate-300 flex items-center gap-2" title="${escapeHtml(p.name)}">
                        <span class="${statusColor} text-[10px]">${icon}</span> 
                        <span class="font-medium">${escapeHtml(p.name)}</span>
                    </span>
                    ${verDisplay ? `<span class="text-[10px] text-slate-500 pl-4 mt-0.5 font-mono">${verDisplay} ${!isMatch ? "<span class='text-amber-400 font-bold mx-1'>!= PR</span>" : ""}</span>` : ""}
                </div>
                <span class="${statusColor} whitespace-nowrap ml-2 text-[10px] font-bold uppercase tracking-wider">${escapeHtml(p.status)}</span>
            </div>`;
        }).join("");

        // Revision / Sync Status
        // Revision / Sync Status
        const shortCommit = (it.latest_commit || "").substring(0, 7);
        const shortMerge = (it.merge_commit || "").substring(0, 7);
        const shortRev = it.argocd_short_revision || (it.argocd_revision || "").substring(0, 7);
        const match = it.argocd_commit_match;

        const syncLabel = match ? "Synced" : "Out of Sync";
        const syncColor = match ? "text-green-400 border-green-800 bg-green-900/20" : "text-amber-400 border-amber-800 bg-amber-900/20";
        const syncIcon = match ? "✓" : "⚠";

        // If merged, show Merge Commit as the target
        const targetLabel = isMerged ? "Merge Cmt:" : "PR:";
        const targetCommit = isMerged ? (shortMerge || "Waiting...") : (shortCommit || "?");

        return `<div class="flex flex-col gap-3 w-full min-w-[200px]">
             <!-- App Name Link -->
             <a class="link font-outfit text-base text-blue-400 hover:text-blue-300 font-semibold truncate block pb-1 border-b border-slate-800/50" title="${escapeHtml(it.argocd_app_name)}" target="_blank" href="${it.argocd_app_url}">
                ${escapeHtml(it.argocd_app_name)}
             </a>
           
           <!-- Meta: Health / Sync -->
           <div class="flex gap-2">
             <span class="text-xs px-2.5 py-1 rounded-md bg-slate-800 border border-slate-700 text-slate-300 font-medium">Health: <span class="${it.argocd_health_status === 'Healthy' ? 'text-green-400' : 'text-amber-400'}">${escapeHtml(it.argocd_health_status)}</span></span>
             <span class="text-xs px-2.5 py-1 rounded-md bg-slate-800 border border-slate-700 text-slate-300 font-medium">Argo: <span class="${it.argocd_sync_status === 'Synced' ? 'text-green-400' : 'text-amber-400'}">${escapeHtml(it.argocd_sync_status)}</span></span>
           </div>

           <!-- Code Sync Status (Commit vs Rev) -->
           <div class="flex flex-col gap-1.5 text-xs font-mono bg-slate-950/50 p-2 rounded-md border border-slate-800 shadow-sm">
                <div class="flex justify-between items-center mb-1">
                    <span class="text-slate-500 font-medium">Code Status:</span>
                    <span class="px-2 py-0.5 rounded border ${syncColor} font-bold flex items-center gap-1.5 text-[10px] uppercase tracking-wide">
                        ${syncIcon} ${syncLabel}
                    </span>
                </div>
                <div class="flex justify-between border-t border-slate-800/50 pt-1">
                    <span class="text-slate-500">${targetLabel}</span>
                    <span class="text-slate-300 font-bold">${targetCommit}</span>
                </div>
                <div class="flex justify-between">
                    <span class="text-slate-500">Live:</span>
                    <span class="text-slate-300 font-bold">${shortRev || "?"}</span>
                </div>
           </div>
           
           <!-- Pod List -->
           ${pods ? `<div class="mt-1 flex flex-col gap-0.5 bg-slate-950 p-2 rounded-md border border-slate-800 shadow-inner max-h-[180px] overflow-y-auto custom-scrollbar">
                <div class="text-[10px] text-slate-500 uppercase font-bold mb-1 flex justify-between border-b border-slate-800 padding-b-1">
                    <span>Pods</span>
                    <span class="text-slate-600">${it.argocd_pods.length} total</span>
                </div>
                ${pods}
           </div>` : ""}

           ${it.argocd_resource_summary ? `<div class="text-xs text-red-300 font-bold mt-2 bg-red-900/30 px-2 py-1 rounded inline-block border border-red-800">${escapeHtml(it.argocd_resource_summary)}</div>` : ""}
         </div>`;
    })();

    // Global Status Column
    const globalStatus = (() => {
        const isDevops = (it.project_key || "").toLowerCase() !== "alpha";
        const isMerged = it.pr_state === "MERGED";

        if (isDevops && isMerged) {
            return `<div class="flex flex-col items-center justify-center h-full p-2">
                 <div class="w-10 h-10 rounded-full bg-green-500/20 flex items-center justify-center border-2 border-green-500 text-green-400 mb-1 shadow-[0_0_10px_rgba(34,197,94,0.3)]">
                    <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M5 13l4 4L19 7"></path></svg>
                 </div>
                 <span class="text-green-400 font-bold text-xs tracking-wide">GOOD</span>
                 <span class="text-green-200/50 font-medium text-[9px] text-center leading-tight mt-1">DevOps Merge</span>
            </div>`;
        }

        if (!it.argocd_app_url) return "-";

        const isHealthy = it.argocd_health_status === "Healthy";
        const match = it.argocd_commit_match;
        const isGlobalGood = isHealthy && match;

        if (isGlobalGood) {
            return `<div class="flex flex-col items-center justify-center h-full p-2">
                 <div class="w-10 h-10 rounded-full bg-green-500/20 flex items-center justify-center border-2 border-green-500 text-green-400 mb-1 shadow-[0_0_10px_rgba(34,197,94,0.3)]">
                    <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M5 13l4 4L19 7"></path></svg>
                 </div>
                 <span class="text-green-400 font-bold text-xs tracking-wide">GOOD</span>
            </div>`;
        } else {
            // User requested "Pending" and Orange for anything not Good
            let reasons = [];
            if (!isHealthy) reasons.push(it.argocd_health_status || "Unknown");
            if (!match) reasons.push("Commit Mismatch");
            if (reasons.length === 0) reasons.push("Waiting...");

            return `<div class="flex flex-col items-center justify-center h-full p-2">
                 <div class="w-10 h-10 rounded-full bg-amber-500/20 flex items-center justify-center border-2 border-amber-500 text-amber-400 mb-1 shadow-[0_0_10px_rgba(245,158,11,0.3)]">
                    <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>
                 </div>
                 <span class="text-amber-400 font-bold text-xs tracking-wide">PENDING</span>
                 <span class="text-amber-200/50 font-medium text-[9px] text-center leading-tight mt-1">${reasons.join("<br>")}</span>
            </div>`;
        }
    })();

    const err = it.error ? `<div class="text-red-300 text-xs whitespace-pre-wrap bg-red-900/20 p-2 rounded border border-red-900/50">${escapeHtml(it.error)}</div>` : "";

    const mergeBtn = it.pr_state === "OPEN"
        ? `<button class="px-3 py-1.5 w-full text-xs font-medium rounded-md bg-purple-700 text-purple-100 hover:bg-purple-600 shadow-sm transition-colors border border-purple-600"
             onclick="mergePR('${it.pr_url}', this)">
             Merge
           </button>`
        : `<div class="w-full"></div>`;
    const replaceBtn = `<button class="px-3 py-1.5 w-full mt-2 text-xs font-medium rounded-md bg-blue-900/50 text-blue-200 hover:bg-blue-800 shadow-sm transition-colors border border-blue-800" onclick="openReplaceModal('${it.pr_url}')" title="Replace PR">Replace</button>`;
    const removeBtn = `<button class="px-3 py-1.5 w-full mt-2 text-xs font-medium rounded-md bg-red-900/50 text-red-200 hover:bg-red-800 shadow-sm transition-colors border border-red-800" onclick="removePR('${it.pr_url}')" title="Remove PR">Remove</button>`;

    const actions = `<div class="flex flex-col items-center w-full min-w-[80px]">${mergeBtn}${replaceBtn}${removeBtn}</div>`;

    // Use PR URL as ID for row to find it later
    return `<tr id="row-${btoa(it.pr_url)}" class="bg-slate-900 hover:bg-slate-800 border-b border-slate-700 transition-colors">
  <td class="px-6 py-4 align-top">${prLink}</td>
  <td class="px-6 py-4 align-top">${repo}</td>
  <td class="px-6 py-4 align-top">${badge(it.pr_state)}</td>
  <td class="px-6 py-4 align-top"><span class="font-mono text-xs text-slate-300 bg-slate-800 px-1.5 py-0.5 rounded select-all border border-slate-600">${(targetCommitFull || "").substring(0, 8) || "-"}</span></td>
  <td class="px-6 py-4 align-top">${branch}</td>
  <td class="px-6 py-4 align-top">${jenkins}</td>
  <td class="px-6 py-4 align-top">${build}</td>
  <td class="px-6 py-4 align-top">${argo}</td>
  <td class="px-6 py-4 align-top text-center align-middle">${actions}</td>
  <td class="px-6 py-4 align-top text-center align-middle bg-slate-950/30 border-l border-slate-800">${globalStatus}</td>
  <td class="px-6 py-4 align-top min-w-[200px]">${err}</td>
</tr>`;
}

function showLoading(btn, msg) {
    btn.disabled = true;
    btn.dataset.originalText = btn.textContent;
    btn.innerHTML = `<svg class="animate-spin -ml-1 mr-2 h-4 w-4 text-white inline-block" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
        <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
        <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
    </svg> ${msg}`;
}

function stopLoading(btn) {
    if (!btn) return;
    btn.disabled = false;
    // Restore original text or just use new text?
    // For force-refresh, we want to go back to "Force Refresh"
    if (btn.id === "force-refresh") btn.textContent = "Force Refresh";
    else if (btn.dataset.originalText) btn.textContent = btn.dataset.originalText;
}

// Initial Load: Create placeholders AND fetch
async function load() {
    const links = linesToLinks($("links").value);
    if (!links.length) {
        alert("Please enter at least one link.");
        return;
    }

    const btn = $("load");
    showLoading(btn, "Loading...");

    // Small delay to let UI render the spinner before hiding (optional, but feels better)
    await new Promise(r => setTimeout(r, 300));

    // Show results area
    $("results-area").style.display = "block";

    // Hide original links input area
    $("links").style.display = "none";

    $("load").style.display = "none";
    $("change-list").style.display = "inline-flex";
    $("force-refresh").style.display = "inline-flex";
    $("stop-connections").style.display = "inline-flex";
    $("clear").style.display = "inline-flex";

    // Show Merge All, Vera Sync
    $("merge-all").style.display = "inline-flex";
    $("sync-button").style.display = "inline-flex";

    // Reset button state (it's hidden now anyway)
    stopLoading(btn);

    const tbody = $("rows");
    tbody.innerHTML = "";

    links.forEach(link => {
        // Create a skeleton item
        const item = {
            pr_url: link,
            pr_id: "...",
            repo_slug: "Loading...",
            pr_state: "PENDING",
            jenkins_state: "NO_BUILDS",
            argocd_app_name: "Loading...",
            latest_commit: "..."
        };
        tbody.insertAdjacentHTML('beforeend', createRowHTML(item));
    });

    $("status").textContent = `Loaded ${links.length} rows. Fetching details...`;

    // Auto-fetch immediately
    await updateStatus();

    // Always start 30s refresh
    if (!timer) {
        timer = setInterval(() => updateStatus(true).catch(() => { }), 30000);
    }
}

window.removePR = function (url) {
    const linksEl = $("links");
    const lines = linksEl.value.split("\n");
    const newLines = lines.filter(l => l.trim() !== url.trim());
    linksEl.value = newLines.join("\n");

    const rowId = `row-${btoa(url)}`;
    const row = document.getElementById(rowId);
    if (row) row.remove();

    // Automatically fetch state after removal to force dashboard numbers to sync
    updateStatus();
};

async function updateStatus(silent = false) {
    const links = linesToLinks($("links").value);
    if (!links.length) {
        $("rows").innerHTML = "";
        return;
    }

    const btn = $("force-refresh");
    if (!silent && btn) showLoading(btn, "Refreshing...");

    // Only show "Updating..." text if not already showing a result summary or if it's the first load
    if (!silent && $("status").textContent.includes("Loaded")) {
        $("status").textContent = "Fetching details...";
    }

    if (currentAbortController) currentAbortController.abort();
    currentAbortController = new AbortController();

    try {
        // If force refresh (!silent), we refresh all at once. If auto refresh (silent), we chunk by 5.
        const chunkSize = silent ? 5 : links.length || 1;
        const linkChunks = [];
        for (let i = 0; i < links.length; i += chunkSize) {
            linkChunks.push(links.slice(i, i + chunkSize));
        }

        // Render skeleton rows for any link that doesn't have a row yet
        links.forEach(link => {
            const rowId = `row-${btoa(link)}`;
            if (!document.getElementById(rowId)) {
                const item = {
                    pr_url: link,
                    pr_id: "...",
                    repo_slug: "Loading...",
                    pr_state: "PENDING",
                    jenkins_state: "WAITING",
                    argocd_app_name: "Loading...",
                    latest_commit: "..."
                };
                $("rows").insertAdjacentHTML('beforeend', createRowHTML(item));
            }
        });

        // Track global state across chunks
        if (!window.currentItems) window.currentItems = [];
        const activeLinks = new Set(links);
        let completedChunks = 0;

        const handleChunkItems = (items) => {
            // Merge into global state
            items.forEach(it => {
                const existingIdx = window.currentItems.findIndex(x => x.pr_url === it.pr_url);
                if (existingIdx >= 0) window.currentItems[existingIdx] = it;
                else window.currentItems.push(it);
            });

            // Update UI for these specific items immediately
            items.forEach(it => {
                const rowId = `row-${btoa(it.pr_url)}`;
                const row = document.getElementById(rowId);
                if (row) {
                    const temp = document.createElement('tbody');
                    temp.innerHTML = createRowHTML(it);
                    const newRow = temp.firstElementChild;
                    row.replaceWith(newRow);
                } else {
                    $("rows").insertAdjacentHTML('beforeend', createRowHTML(it));
                }
            });

            // Recompute Dashboard
            let mergedCount = 0;
            let builtCount = 0;
            let globalGoodCount = 0;

            window.currentItems.forEach(it => {
                if (activeLinks.has(it.pr_url)) {
                    if (it.pr_state === "MERGED") {
                        mergedCount++;
                        const isDevops = (it.project_key || "").toLowerCase() !== "alpha";
                        if (isDevops) {
                            builtCount++;
                            globalGoodCount++;
                        } else {
                            if (it.jenkins_state === "SUCCESS") builtCount++;
                            if (it.argocd_health_status === "Healthy" && it.argocd_commit_match) globalGoodCount++;
                        }
                    }
                }
            });

            const total = links.length;
            $("dash-total").textContent = total;
            $("dash-merged").textContent = `${mergedCount}/${total}`;
            $("dash-built").textContent = `${builtCount}/${total}`;
            $("dash-global").textContent = `${globalGoodCount}/${total}`;

            $("dash-merged-bg").className = total > 0 && mergedCount === total ? "absolute inset-0 bg-purple-900/40 transition-colors duration-500" : "absolute inset-0 bg-purple-900/0 transition-colors duration-500";
            $("dash-built-bg").className = total > 0 && builtCount === total ? "absolute inset-0 bg-green-900/40 transition-colors duration-500" : "absolute inset-0 bg-green-900/0 transition-colors duration-500";
            $("dash-global-bg").className = total > 0 && globalGoodCount === total ? "absolute inset-0 bg-blue-900/40 transition-colors duration-500" : "absolute inset-0 bg-blue-900/0 transition-colors duration-500";
        };

        const fetchPromises = linkChunks.map(chunk =>
            fetch("/api/resolve", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ links: chunk }),
                signal: currentAbortController.signal
            }).then(resp => {
                if (!resp.ok) throw new Error("Update failed for a batch");
                return resp.json();
            }).then(data => {
                if (data.items) handleChunkItems(data.items);
                completedChunks++;
                $("status").textContent = `Fetching details (${completedChunks}/${linkChunks.length})...`;
            })
        );

        await Promise.all(fetchPromises);

        const timeStr = new Date().toLocaleTimeString();
        $("status").innerHTML = silent
            ? `Auto-refreshed ${window.currentItems.length} item(s) <span class="text-slate-400 text-xs ml-2">Last updated: ${timeStr}</span>`
            : `Updated ${window.currentItems.length} item(s) <span class="text-slate-400 text-xs ml-2">Last updated: ${timeStr}</span>`;

        Array.from($("rows").children).forEach(row => {
            const rowIdBase64 = row.id.replace("row-", "");
            try {
                const rowUrl = atob(rowIdBase64);
                if (!links.includes(rowUrl)) {
                    row.remove();
                }
            } catch (e) { }
        });

    } catch (e) {
        if (e.name === 'AbortError') return;
        $("status").textContent = "Error: " + e.message;
    } finally {
        if (!silent) stopLoading(btn);
    }
}

function clearTable() {
    if (currentAbortController) {
        currentAbortController.abort();
        currentAbortController = null;
    }
    if (timer) {
        clearInterval(timer);
        timer = null;
    }

    // Hide results area
    $("results-area").style.display = "none";

    // Restore Input Area
    $("links").style.display = "block";

    const loadBtn = $("load");
    loadBtn.style.display = "inline-block";
    loadBtn.textContent = "Load"; // Reset text
    loadBtn.disabled = false;

    // Hide dashboard controls (optional, or keep them visible but disabled?)
    // User logic implies "Clear" resets to initial state
    $("change-list").style.display = "none";
    $("force-refresh").style.display = "none";
    
    const stopBtn = $("stop-connections");
    if (stopBtn) {
        stopBtn.style.display = "none";
        stopBtn.textContent = "Stop Connections";
        stopBtn.className = "px-6 py-2.5 rounded-full bg-orange-900/30 text-orange-200 hover:bg-orange-900/50 ring-1 ring-orange-900 font-medium shadow-sm transition-all";
    }
    
    $("clear").style.display = "none";

    // Hide Merge All and Auto-refresh
    $("merge-all").style.display = "none";
    $("sync-button").style.display = "none";

    // Reset contents
    $("links").value = "";
    $("rows").innerHTML = "";
    $("status").textContent = "";
    window.currentItems = [];

    // Reset Dashboard Summary
    $("dash-total").textContent = "0";
    $("dash-merged").textContent = "0/0";
    $("dash-built").textContent = "0/0";
    $("dash-global").textContent = "0/0";
    $("dash-merged-bg").className = "absolute inset-0 bg-purple-900/0 transition-colors duration-500";
    $("dash-built-bg").className = "absolute inset-0 bg-green-900/0 transition-colors duration-500";
    $("dash-global-bg").className = "absolute inset-0 bg-blue-900/0 transition-colors duration-500";
}

async function mergePR(link, btn, skipConfirm = false) {
    if (!skipConfirm && !confirm("Are you sure you want to merge this PR?")) return;

    btn.disabled = true;
    btn.textContent = "Merging...";
    btn.className = "px-2 py-1 text-xs rounded bg-slate-700 text-slate-400 border border-slate-700 cursor-not-allowed";

    const showError = (msg) => {
        const row = btn.closest("tr");
        if (row) {
            const errCell = row.cells[9];
            if (errCell) {
                errCell.innerHTML = `<div class="text-red-300 text-xs whitespace-pre-wrap bg-red-900/20 p-2 rounded border border-red-900/50">Merge Failed: ${escapeHtml(msg)}</div>`;
            }
        } else {
            alert("Merge Failed: " + msg); // Fallback if row not found
        }
        btn.textContent = "Retry";
        btn.className = "px-3 py-1.5 text-xs font-medium rounded-md bg-purple-700 text-purple-100 hover:bg-purple-600 shadow-sm transition-colors border border-purple-600";
        btn.disabled = false;
    };

    try {
        const resp = await fetch("/api/merge", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ link })
        });

        let data;
        try {
            data = await resp.json();
        } catch (jsonErr) {
            // response was not JSON (e.g. 500 HTML)
            throw new Error(`Server returned status ${resp.status} (invalid JSON)`);
        }

        if (resp.ok) {
            btn.textContent = "Merged!";
            btn.className = "px-3 py-1.5 text-xs font-medium rounded-md bg-green-700 text-green-100 border border-green-600 shadow-sm";
            // Refresh details after a short delay
            setTimeout(updateStatus, 1500);
        } else {
            showError(data.error || "Unknown error");
        }
    } catch (e) {
        showError(e.message || String(e));
    }
}

$("merge-all").addEventListener("click", async () => {
    // 1. Gather all enabled Merge buttons
    const buttons = Array.from(document.querySelectorAll("button")).filter(b => b.textContent.trim() === "Merge" && !b.disabled);

    if (buttons.length === 0) {
        alert("No OPEN PRs found to merge.");
        return;
    }

    if (!confirm(`Are you sure you want to merge ALL ${buttons.length} visible OPEN PRs? This cannot be undone.`)) {
        return;
    }

    // 2. Execute all merge requests simultaneously
    const mergePromises = buttons.map(async btn => {
        const match = btn.getAttribute("onclick").match(/mergePR\('([^']+)'/);
        if (match && match[1]) {
            await mergePR(match[1], btn, true); // Pass true to skip confirmation
        }
    });
    await Promise.all(mergePromises);

    alert("Merge All completed.");
});

$("sync-button").addEventListener("click", () => {
    if (!window.currentItems || window.currentItems.length === 0) return alert("No items to sync.");
    const builtServices = window.currentItems
        .filter(it => it.jenkins_state === "SUCCESS" && it.argocd_app_name)
        .map(it => it.argocd_app_name);

    if (!builtServices.length) return alert("No services have successfully built yet.");

    const text = builtServices.join("\n");
    const blob = new Blob([text], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "vera_sync.txt";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
});

window.openReplaceModal = function (oldUrl) {
    $("replace-old-url").value = oldUrl;
    $("replace-input").value = "";

    const modal = $("replace-modal");
    const content = $("replace-modal-content");

    modal.classList.remove("hidden");
    modal.classList.add("flex");

    // trigger animation
    setTimeout(() => {
        modal.classList.remove("opacity-0");
        content.classList.remove("translate-y-4", "opacity-0");
    }, 10);
};

window.closeReplaceModal = function () {
    const modal = $("replace-modal");
    const content = $("replace-modal-content");

    modal.classList.add("opacity-0");
    content.classList.add("translate-y-4", "opacity-0");

    setTimeout(() => {
        modal.classList.add("hidden");
        modal.classList.remove("flex");
    }, 300);
};

$("replace-cancel").addEventListener("click", closeReplaceModal);

$("replace-confirm").addEventListener("click", () => {
    const oldUrl = $("replace-old-url").value;
    const newUrl = $("replace-input").value.trim();
    if (!newUrl) return alert("Please enter a new PR URL.");

    const linksEl = $("links");
    const lines = linksEl.value.split("\n");
    const newLines = lines.map(l => l.trim() === oldUrl.trim() ? newUrl : l);
    linksEl.value = newLines.join("\n");

    closeReplaceModal();
    updateStatus(); // Fetch for the new PR unconditionally
});

function escapeHtml(s) {
    return String(s)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

let timer = null;

$("load").addEventListener("click", load);

$("change-list").addEventListener("click", () => {
    $("links").style.display = "block";
    $("load").style.display = "inline-flex";
    $("change-list").style.display = "none";
});

$("force-refresh").addEventListener("click", () => updateStatus(false));

$("stop-connections").addEventListener("click", (e) => {
    const btn = e.currentTarget;
    const isStopping = btn.textContent.trim() === "Stop Connections";

    if (isStopping) {
        if (currentAbortController) {
            currentAbortController.abort();
            currentAbortController = null;
        }
        if (timer) {
            clearInterval(timer);
            timer = null;
        }
        $("status").textContent = "Auto-refresh and active connections stopped.";

        const fbtn = $("force-refresh");
        if (fbtn && fbtn.disabled) {
            stopLoading(fbtn);
        }

        btn.textContent = "Resume Connections";
        btn.classList.replace("bg-orange-900/30", "bg-emerald-900/30");
        btn.classList.replace("text-orange-200", "text-emerald-200");
        btn.classList.replace("ring-orange-900", "ring-emerald-900");
        btn.classList.replace("hover:bg-orange-900/50", "hover:bg-emerald-900/50");
    } else {
        btn.textContent = "Stop Connections";
        btn.classList.replace("bg-emerald-900/30", "bg-orange-900/30");
        btn.classList.replace("text-emerald-200", "text-orange-200");
        btn.classList.replace("ring-emerald-900", "ring-orange-900");
        btn.classList.replace("hover:bg-emerald-900/50", "hover:bg-orange-900/50");

        $("status").textContent = "Resuming auto-refresh...";
        if (!timer) {
            timer = setInterval(() => updateStatus(true).catch(() => { }), 30000);
        }
        updateStatus();
    }
});

$("clear").addEventListener("click", clearTable);
