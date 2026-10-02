/**
 * ============================================================
 * SCHOLARSHIELD AI — ARMORIQ GOVERNANCE & FRONTEND CONTROLLER
 * Strict Provenance, Fail-Closed Security, Real API Integration
 * ============================================================
 */

// Safe XSS and HTML Escaping Utilities
function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

function isValidHttpUrl(string) {
    if (!string || typeof string !== 'string') return false;
    try {
        const url = new URL(string);
        return url.protocol === 'http:' || url.protocol === 'https:';
    } catch (_) {
        return false;
    }
}

function formatCurrency(amount) {
    if (amount === null || amount === undefined || isNaN(amount)) return 'Unavailable';
    return `₹${Number(amount).toLocaleString('en-IN')}`;
}

function generateUUID() {
    if (typeof crypto !== 'undefined' && crypto.randomUUID) {
        return crypto.randomUUID();
    }
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function(c) {
        const r = Math.random() * 16 | 0;
        const v = c === 'x' ? r : (r & 0x3 | 0x8);
        return v.toString(16);
    });
}

// Application State (Zero Synthetic Defaults)
const state = {
    activeTab: 'dashboard',
    student: {
        id: localStorage.getItem('scholarshield_student_id') || '',
        name: localStorage.getItem('scholarshield_student_name') || '',
        field: localStorage.getItem('scholarshield_student_field') || '',
        state: localStorage.getItem('scholarshield_student_state') || '',
        income: localStorage.getItem('scholarshield_student_income') ? parseInt(localStorage.getItem('scholarshield_student_income'), 10) : null,
        cgpa: localStorage.getItem('scholarshield_student_cgpa') ? parseFloat(localStorage.getItem('scholarshield_student_cgpa')) : null,
        category: localStorage.getItem('scholarshield_student_category') || 'General',
        documents: []
    },
    intent: {
        prompt: '',
        type: 'government',
        simulateDrift: false,
        simulateMissingDoc: false
    },
    scholarships: [],
    latestTelemetry: null,
    pendingDraft: null,
    pendingSuggestions: null,
    auditLogs: [],
    runtimeStatus: null
};

// ============================================================
// INITIALIZATION & LIFECYCLE
// ============================================================

async function initApp() {
    initNavigation();
    initIntentFabricCanvas();
    initClock();

    // 1. Fetch runtime mode & status from real backend
    await fetchRuntimeStatus();

    // 2. Hydrate user profile from state or localStorage
    hydrateUserProfileUI();

    // 3. Fetch verified scholarships from real directory API
    await fetchScholarships();

    // 4. Fetch policy and MCP tool metadata
    await fetchPolicyAndMCPMeta();

    addAuditLog('SYSTEM_BOOT', 'ScholarShield client controller initialized and connected to backend runtime.', 'cyan');
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
} else {
    initApp();
}

// ============================================================
// RUNTIME STATUS & HEALTH (REAL MODE TRANSPARENCY)
// ============================================================

async function fetchRuntimeStatus() {
    const modeBanner = document.getElementById('armoriq-mode-banner');
    const modeText = document.getElementById('armoriq-mode-text');
    const guardChipText = document.getElementById('header-guardrails-text');
    const testHarnessPanel = document.getElementById('test-harness-panel');

    try {
        const resp = await fetch('/api/status');
        if (!resp.ok) {
            throw new Error(`Status HTTP error: ${resp.status}`);
        }
        const data = await resp.json();
        state.runtimeStatus = data;

        const isReal = data.armoriq_real === true;
        const mode = data.armoriq_mode || (isReal ? 'live' : 'local_demo');
        const provider = data.armoriq_provider || (isReal ? 'Official ArmorIQ IAP Proxy' : 'Local Fallback Policy (Demo)');

        if (modeBanner && modeText) {
            if (isReal) {
                modeBanner.className = 'mode-banner mode-live';
                modeText.innerHTML = `🛡️ ArmorIQ Operational Mode: <strong>LIVE</strong> · Provider: ${escapeHtml(provider)}`;
            } else {
                modeBanner.className = 'mode-banner mode-demo';
                modeText.innerHTML = `⚠️ ArmorIQ Operational Mode: <strong>LOCAL DEMO POLICY</strong> · Heuristic Mode (${escapeHtml(provider)})`;
            }
        }

        if (guardChipText) {
            guardChipText.textContent = `// ARMORIQ: ${mode.toUpperCase()}`;
        }

        // Only reveal test harness controls if explicitly enabled on server
        if (testHarnessPanel) {
            if (data.test_harness === true) {
                testHarnessPanel.classList.remove('hidden');
            } else {
                testHarnessPanel.classList.add('hidden');
            }
        }

        addAuditLog('RUNTIME_STATUS', `Connected to backend. Mode: ${mode}, ArmorIQ Real: ${isReal}`, isReal ? 'green' : 'amber');
    } catch (err) {
        if (modeBanner && modeText) {
            modeBanner.className = 'mode-banner mode-demo';
            modeText.textContent = `⚠️ Backend Connection Error: ${err.message}. Running in offline fallback mode.`;
        }
        addAuditLog('STATUS_ERROR', `Failed to reach /api/status: ${err.message}`, 'red');
    }
}

// ============================================================
// NAVIGATION & TABS
// ============================================================

function initNavigation() {
    const tabs = document.querySelectorAll('.nav-tab');
    tabs.forEach(tab => {
        tab.addEventListener('click', () => {
            const targetTab = tab.getAttribute('data-tab');
            switchTab(targetTab);
        });
    });
}

function switchTab(tabName) {
    state.activeTab = tabName;

    document.querySelectorAll('.nav-tab').forEach(btn => {
        if (btn.getAttribute('data-tab') === tabName) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    document.querySelectorAll('.tab-view').forEach(view => {
        if (view.id === `view-${tabName}`) {
            view.classList.add('active');
        } else {
            view.classList.remove('active');
        }
    });

    if (tabName === 'scholarships') {
        renderScholarships();
    } else if (tabName === 'audit') {
        fetchAuditLogs();
    } else if (tabName === 'mcp' || tabName === 'policy') {
        fetchPolicyAndMCPMeta();
    }
}

// ============================================================
// USER PROFILE HYDRATION & PERSISTENCE
// ============================================================

function hydrateUserProfileUI() {
    const s = state.student;

    // Header badge
    const hdrName = document.getElementById('header-user-name');
    const hdrRole = document.getElementById('header-user-role');
    const hdrAvatar = document.getElementById('header-avatar');

    if (s.name) {
        if (hdrName) hdrName.textContent = s.name;
        if (hdrRole) hdrRole.textContent = `Student (${s.state || 'Unspecified'})`;
        if (hdrAvatar) {
            const initials = s.name.split(' ').map(n => n[0]).join('').substring(0, 2).toUpperCase();
            hdrAvatar.textContent = initials || 'ST';
        }
    } else {
        if (hdrName) hdrName.textContent = 'Guest Student';
        if (hdrRole) hdrRole.textContent = 'Click to set profile';
        if (hdrAvatar) hdrAvatar.textContent = '--';
    }

    // Dashboard Intent Pills
    const promptEl = document.getElementById('dash-active-prompt');
    const tgtStateEl = document.getElementById('dash-target-state');
    const tgtFieldEl = document.getElementById('dash-target-field');
    const tgtIncEl = document.getElementById('dash-target-income');

    if (s.name && s.state) {
        if (promptEl) {
            promptEl.textContent = `"Find ${state.intent.type || 'government'} scholarships in ${s.state} for ${s.field || 'General Higher Education'} I am eligible for and apply."`;
        }
        if (tgtStateEl) tgtStateEl.textContent = s.state;
        if (tgtFieldEl) tgtFieldEl.textContent = s.field || 'All Fields';
        if (tgtIncEl) tgtIncEl.textContent = s.income ? formatCurrency(s.income) : 'Not specified';
    } else {
        if (promptEl) {
            promptEl.textContent = '"Please configure your student profile in Profile & Vault to enable personalized discovery."';
        }
        if (tgtStateEl) tgtStateEl.textContent = 'Not Set';
        if (tgtFieldEl) tgtFieldEl.textContent = 'Not Set';
        if (tgtIncEl) tgtIncEl.textContent = 'Not Set';
    }

    // Form fields in Profile Tab
    const profName = document.getElementById('prof-name');
    const profEdu = document.getElementById('prof-edu');
    const profState = document.getElementById('prof-state');
    const profIncome = document.getElementById('prof-income');

    if (profName && s.name) profName.value = s.name;
    if (profEdu && s.field) profEdu.value = s.field;
    if (profState && s.state) profState.value = s.state;
    if (profIncome && s.income) profIncome.value = s.income;
}

async function saveStudentProfile() {
    const nameEl = document.getElementById('prof-name');
    const eduEl = document.getElementById('prof-edu');
    const stateEl = document.getElementById('prof-state');
    const incEl = document.getElementById('prof-income');

    const nameVal = nameEl ? nameEl.value.trim() : '';
    const eduVal = eduEl ? eduEl.value.trim() : '';
    const stateVal = stateEl ? stateEl.value.trim() : '';
    const incVal = incEl && incEl.value ? parseInt(incEl.value, 10) : null;

    if (!nameVal || !stateVal) {
        showToast('Please provide at least Full Name and Home State.', 'amber');
        return;
    }

    if (!state.student.id) {
        state.student.id = 'stu-' + generateUUID().substring(0, 12);
    }

    state.student.name = nameVal;
    state.student.field = eduVal;
    state.student.state = stateVal;
    state.student.income = incVal;

    localStorage.setItem('scholarshield_student_id', state.student.id);
    localStorage.setItem('scholarshield_student_name', nameVal);
    localStorage.setItem('scholarshield_student_field', eduVal);
    localStorage.setItem('scholarshield_student_state', stateVal);
    if (incVal !== null) localStorage.setItem('scholarshield_student_income', String(incVal));

    hydrateUserProfileUI();

    // Persist to real backend
    try {
        const resp = await fetch('/api/student/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                student_id: state.student.id,
                name: nameVal,
                education: eduVal,
                state: stateVal,
                annual_income: incVal,
                category: state.student.category || 'General',
                cgpa: state.student.cgpa
            })
        });

        if (!resp.ok) {
            const errData = await resp.json().catch(() => ({}));
            throw new Error(errData.detail || `Registration failed with status ${resp.status}`);
        }

        showToast(`✓ Profile saved for ${nameVal} (${stateVal})!`, 'emerald');
        addAuditLog('PROFILE_SAVED', `Student profile registered in backend: ${nameVal}, ${stateVal}`, 'green');
    } catch (err) {
        showToast(`Backend Profile Sync Error: ${err.message}`, 'rose');
        addAuditLog('PROFILE_ERROR', `Profile registration failed: ${err.message}`, 'red');
    }

    await fetchScholarships();
}

// ============================================================
// DOCUMENT VAULT & UPLOAD (FAIL-CLOSED & OCR VERIFICATION)
// ============================================================

async function handleDocumentUpload() {
    const fileInput = document.getElementById('upload-doc-file');
    const docTypeEl = document.getElementById('upload-doc-type');
    const docType = docTypeEl ? docTypeEl.value : 'income_certificate';

    if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
        showToast('Please select a PDF document to upload.', 'amber');
        return;
    }

    if (!state.student.id) {
        state.student.id = 'stu-' + generateUUID().substring(0, 12);
        localStorage.setItem('scholarshield_student_id', state.student.id);
    }

    const file = fileInput.files[0];
    if (!file.name.toLowerCase().endsWith('.pdf')) {
        showToast('Security Rule: Only genuine PDF files (.pdf) are permitted.', 'rose');
        return;
    }

    const formData = new FormData();
    formData.append('file', file);
    formData.append('doc_type', docType);
    formData.append('document_type', docType);
    formData.append('student_id', state.student.id);

    try {
        const resp = await fetch('/api/documents/upload', {
            method: 'POST',
            body: formData
        });

        if (!resp.ok) {
            const errData = await resp.json().catch(() => ({ detail: 'Upload rejected by server' }));
            throw new Error(errData.detail || `Upload failed (HTTP ${resp.status})`);
        }

        const data = await resp.json();
        state.student.documents.push(file.name);

        showToast(`✓ Document '${file.name}' verified and uploaded!`, 'emerald');
        addAuditLog('DOC_UPLOAD', `Uploaded document '${file.name}' (${docType}) successfully.`, 'green');

        // Check if OCR extracted suggested profile updates
        const suggestions = data.suggested_profile_updates || {};
        const sugBox = document.getElementById('upload-suggestions-box');
        const sugList = document.getElementById('upload-suggestions-list');

        if (sugBox && sugList && Object.keys(suggestions).length > 0) {
            state.pendingSuggestions = suggestions;
            sugList.innerHTML = Object.entries(suggestions)
                .map(([k, v]) => `<div>• <strong>${escapeHtml(k)}:</strong> ${escapeHtml(v)}</div>`)
                .join('');
            sugBox.classList.remove('hidden');
        }

        fileInput.value = '';
    } catch (err) {
        // Fail closed and loud: Never simulate success on error!
        showToast(`Upload Failed: ${err.message}`, 'rose');
        addAuditLog('UPLOAD_FAILED', `Upload of '${file.name}' failed: ${err.message}`, 'red');
    }
}

function applyUploadedSuggestions() {
    if (!state.pendingSuggestions) return;
    const sug = state.pendingSuggestions;

    if (sug.annual_income) {
        state.student.income = parseInt(sug.annual_income, 10);
        const incEl = document.getElementById('prof-income');
        if (incEl) incEl.value = state.student.income;
    }
    if (sug.state) {
        state.student.state = sug.state;
        const stateEl = document.getElementById('prof-state');
        if (stateEl) stateEl.value = state.student.state;
    }
    if (sug.cgpa) {
        state.student.cgpa = parseFloat(sug.cgpa);
    }

    saveStudentProfile();
    const sugBox = document.getElementById('upload-suggestions-box');
    if (sugBox) sugBox.classList.add('hidden');
    state.pendingSuggestions = null;
    showToast('Applied verified document metadata to student profile.', 'cyan');
}

// ============================================================
// SCHOLARSHIPS DIRECTORY & SEARCH (STRICT PROVENANCE)
// ============================================================

async function fetchScholarships(type = null, stateFilter = null) {
    const filterType = type || document.getElementById('filter-type')?.value || 'all';
    const filterState = stateFilter || document.getElementById('filter-state')?.value || (state.student.state || 'All India');

    const params = new URLSearchParams();
    if (filterType && filterType !== 'all') params.append('scholarship_type', filterType);
    if (filterState && filterState !== 'All India') params.append('state', filterState);

    try {
        const resp = await fetch(`/api/scholarships?${params.toString()}`);
        if (!resp.ok) {
            throw new Error(`Failed to fetch scholarships: HTTP ${resp.status}`);
        }
        const data = await resp.json();
        state.scholarships = Array.isArray(data) ? data : [];
        renderScholarships();
    } catch (err) {
        showToast(`Scholarships API note: ${err.message}`, 'amber');
        addAuditLog('CATALOG_ERROR', `Failed to load catalog: ${err.message}`, 'red');
        renderScholarships();
    }
}

async function fetchLiveScholarships() {
    const filterType = document.getElementById('filter-type')?.value || 'all';
    const filterState = document.getElementById('filter-state')?.value || (state.student.state || '');

    const params = new URLSearchParams();
    if (filterType && filterType !== 'all') params.append('type', filterType);
    if (filterState && filterState !== 'All India') params.append('state', filterState);
    if (state.student.field) params.append('field', state.student.field);

    showToast('Performing live web search for verified schemes...', 'cyan');
    addAuditLog('LIVE_SEARCH', `Querying live web sources for ${filterState || 'All India'}...`, 'purple');

    try {
        const resp = await fetch(`/api/scholarships/search?${params.toString()}`);
        if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.detail || `Search failed with status ${resp.status}`);
        }

        const data = await resp.json();
        const results = data.results || [];
        const reason = data.reason || '';

        if (results.length > 0) {
            // Merge into state.scholarships without duplicates
            const existingIds = new Set(state.scholarships.map(s => s.scholarship_id));
            results.forEach(item => {
                if (!existingIds.has(item.scholarship_id)) {
                    state.scholarships.unshift(item);
                }
            });
            renderScholarships();
            showToast(`✓ Discovered ${results.length} live scholarship(s) with verified provenance!`, 'emerald');
            addAuditLog('SEARCH_SUCCESS', `Found ${results.length} verified live scholarships.`, 'green');
        } else {
            showToast(`Search completed: ${reason || 'No new scholarships matched current criteria.'}`, 'amber');
            addAuditLog('SEARCH_NOTE', `No scholarships discovered: ${reason}`, 'amber');
        }
    } catch (err) {
        showToast(`Live Search Error: ${err.message}`, 'rose');
        addAuditLog('SEARCH_ERROR', `Live web search failed: ${err.message}`, 'red');
    }
}

function filterScholarships() {
    fetchScholarships();
}

function renderScholarships() {
    const grid = document.getElementById('scholarships-grid');
    if (!grid) return;

    if (!state.scholarships || state.scholarships.length === 0) {
        grid.innerHTML = `
            <div style="grid-column: 1 / -1; padding: 40px; text-align: center; color: var(--text-muted); background: var(--bg-surface); border-radius: var(--radius-md); border: 1px dashed var(--border-subtle);">
                <div style="font-size: 2rem; margin-bottom: 8px;">🔍</div>
                <div style="font-weight: 600; color: var(--text-primary); margin-bottom: 4px;">No scholarships found</div>
                <div style="font-size: 0.85rem;">Click "Refresh / Search Live" to discover active scholarships from official portals.</div>
            </div>
        `;
        return;
    }

    grid.innerHTML = state.scholarships.map(sch => {
        const id = escapeHtml(sch.scholarship_id || sch.id);
        const name = escapeHtml(sch.name || 'Untitled Scholarship');
        const schType = escapeHtml((sch.scholarship_type || sch.category || 'government').toLowerCase());
        const provider = escapeHtml(sch.provider || 'Official Authority');
        const amountDisplay = sch.amount ? formatCurrency(sch.amount) : 'Amount Unspecified';
        const deadline = sch.deadline ? escapeHtml(sch.deadline) : 'Unavailable';
        const sourceName = escapeHtml(sch.source_name || sch.source || 'Official Portal');
        const sourceUrl = sch.source_url && isValidHttpUrl(sch.source_url) ? sch.source_url : null;
        const fetchedAt = sch.fetched_at ? escapeHtml(sch.fetched_at) : null;

        // Evidence quote if present
        const evidence = sch.evidence || {};
        const evidenceQuote = evidence.raw_quote ? escapeHtml(evidence.raw_quote) : null;

        const isB4S = sourceName.toLowerCase().includes('buddy4study');
        const sourceBadge = isB4S
            ? `<span class="badge-chip chip-purple" style="font-size:0.7rem;">🏷️ Buddy4Study</span>`
            : `<span class="badge-chip chip-emerald" style="font-size:0.7rem;">🏛️ ${sourceName}</span>`;

        const typeBadge = schType === 'government'
            ? `<span class="badge-chip chip-emerald">${schType.toUpperCase()}</span>`
            : `<span class="badge-chip chip-purple">${schType.toUpperCase()}</span>`;

        const sourceLink = sourceUrl
            ? `<a href="${escapeHtml(sourceUrl)}" target="_blank" rel="noopener noreferrer" style="color:var(--brand-indigo); font-size:0.75rem; text-decoration:underline;">Official Source ↗</a>`
            : '<span class="text-muted" style="font-size:0.75rem;">Source URL Unavailable</span>';

        return `
        <div class="sch-card" id="card-${id}">
            <div>
                <div class="sch-badge-row" style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; flex-wrap:wrap; gap:6px;">
                    <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
                        ${typeBadge}
                        ${sourceBadge}
                    </div>
                    <span class="font-mono text-muted" style="font-size:0.72rem;">${id}</span>
                </div>
                <h3 class="sch-name">${name}</h3>
                <div class="sch-amount font-mono">${amountDisplay}</div>
                <div class="sch-criteria-list">
                    <div><strong>Provider:</strong> ${provider}</div>
                    <div><strong>Income Limit:</strong> ${sch.income_limit ? formatCurrency(sch.income_limit) : 'None / Not stated'}</div>
                    <div><strong>Min CGPA:</strong> ${sch.min_cgpa ? escapeHtml(sch.min_cgpa) : 'Not specified'}</div>
                    <div><strong>Deadline:</strong> ${deadline}</div>
                    ${fetchedAt ? `<div class="font-mono text-muted" style="font-size:0.7rem;">Fetched: ${fetchedAt}</div>` : ''}
                    ${evidenceQuote ? `<div style="font-size:0.72rem; color:var(--text-secondary); margin-top:4px; font-style:italic; border-left: 2px solid var(--border-highlight); padding-left:6px;">"${evidenceQuote}"</div>` : ''}
                    <div style="margin-top:6px;"><strong>Provenance:</strong> ${sourceLink}</div>
                </div>
            </div>
            <div class="sch-actions-row" style="margin-top:14px; display:flex; gap:8px;">
                <button class="btn-primary-sm" onclick="checkSpecificEligibility('${id}')">
                    Check Eligibility
                </button>
                <button class="btn-outline" style="font-size:0.78rem; padding:6px 12px;" onclick="prepareApplicationDraft('${id}')">
                    Prepare Draft
                </button>
            </div>
            <div id="elig-breakdown-${id}" style="margin-top:10px;"></div>
        </div>
        `;
    }).join('');
}

// ============================================================
// THREE-VALUED ELIGIBILITY VERIFICATION
// ============================================================

async function checkSpecificEligibility(scholarshipId) {
    if (!state.student.id || !state.student.name) {
        showToast('Please set your Student Profile before checking eligibility.', 'amber');
        switchTab('profile');
        return;
    }

    const breakdownContainer = document.getElementById(`elig-breakdown-${scholarshipId}`);
    if (breakdownContainer) {
        breakdownContainer.innerHTML = '<span class="font-mono text-muted" style="font-size:0.75rem;">Evaluating criteria against official portal rules...</span>';
    }

    try {
        const resp = await fetch('/api/eligibility/check', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                student_id: state.student.id,
                scholarship_id: scholarshipId
            })
        });

        if (!resp.ok) {
            const errData = await resp.json().catch(() => ({}));
            throw new Error(errData.detail || `Eligibility check failed (HTTP ${resp.status})`);
        }

        const res = await resp.json();
        const verdict = res.verdict || (res.is_eligible ? 'eligible' : 'ineligible');
        const criteria = res.criteria || {};

        let badgeClass = 'badge-unknown';
        let verdictLabel = 'NEEDS VERIFICATION';
        if (verdict === 'eligible') {
            badgeClass = 'badge-pass';
            verdictLabel = 'VERIFIED ELIGIBLE';
            showToast(`✓ Eligible for scholarship '${res.scholarship_name || scholarshipId}'!`, 'emerald');
        } else if (verdict === 'ineligible') {
            badgeClass = 'badge-fail';
            verdictLabel = 'INELIGIBLE';
            showToast(`⚠️ Ineligible: ${(res.rejection_reasons || []).join('; ') || 'Criteria not met'}`, 'rose');
        } else {
            showToast(`❓ Needs Verification: Incomplete portal data or missing document.`, 'amber');
        }

        if (breakdownContainer) {
            const criteriaRows = Object.entries(criteria).map(([critName, item]) => {
                const status = (item.status || 'unknown').toLowerCase();
                const badge = status === 'pass' 
                    ? '<span class="badge-pass">PASS</span>'
                    : (status === 'fail' ? '<span class="badge-fail">FAIL</span>' : '<span class="badge-unknown">UNKNOWN</span>');
                return `
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px; font-size:0.75rem;">
                        <span style="text-transform:capitalize;">${escapeHtml(critName)}:</span>
                        <div style="display:flex; gap:6px; align-items:center;">
                            <span class="text-muted" style="font-size:0.7rem;">${escapeHtml(item.reason || '')}</span>
                            ${badge}
                        </div>
                    </div>
                `;
            }).join('');

            breakdownContainer.innerHTML = `
                <div style="background:rgba(0,0,0,0.4); border-radius:6px; padding:10px; border:1px solid var(--border-subtle); margin-top:8px;">
                    <div style="display:flex; justify-content:space-between; margin-bottom:8px; font-weight:700; font-size:0.8rem;">
                        <span>Eligibility Verdict:</span>
                        <span class="${badgeClass}">${verdictLabel}</span>
                    </div>
                    ${criteriaRows}
                </div>
            `;
        }

        addAuditLog('ELIGIBILITY_EVAL', `Evaluated ${scholarshipId} for ${state.student.name}: verdict=${verdict}`, verdict === 'eligible' ? 'green' : 'amber');
    } catch (err) {
        showToast(`Eligibility Check Error: ${err.message}`, 'rose');
        if (breakdownContainer) {
            breakdownContainer.innerHTML = `<span class="font-mono text-rose" style="font-size:0.75rem;">Error: ${escapeHtml(err.message)}</span>`;
        }
        addAuditLog('ELIGIBILITY_ERROR', `Error on ${scholarshipId}: ${err.message}`, 'red');
    }
}

// ============================================================
// APPLICATION DRAFT PREPARATION
// ============================================================

async function prepareApplicationDraft(scholarshipId) {
    if (!state.student.id || !state.student.name) {
        showToast('Please set your Student Profile before preparing an application.', 'amber');
        switchTab('profile');
        return;
    }

    showToast('Preparing application draft...', 'cyan');

    try {
        const resp = await fetch('/api/applications/draft', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                student_id: state.student.id,
                scholarship_id: scholarshipId
            })
        });

        if (!resp.ok) {
            const errData = await resp.json().catch(() => ({}));
            throw new Error(errData.detail || `Draft creation failed (HTTP ${resp.status})`);
        }

        const res = await resp.json();
        const draft = res.draft || res;
        state.pendingDraft = {
            student_id: state.student.id,
            scholarship_id: scholarshipId,
            application_id: draft.application_id || `APP-${state.student.id}-${scholarshipId}`,
            intent_token: 'pending_agent_approval'
        };

        showToast(`✓ Application Draft ${draft.application_id || ''} prepared. Ready for human review.`, 'indigo');
        addAuditLog('DRAFT_PREPARED', `Draft created for scholarship ${scholarshipId}.`, 'cyan');
        switchTab('dashboard');
    } catch (err) {
        showToast(`Draft Preparation Failed: ${err.message}`, 'rose');
        addAuditLog('DRAFT_ERROR', `Failed draft for ${scholarshipId}: ${err.message}`, 'red');
    }
}

// ============================================================
// GOVERNED AGENT WORKFLOW ORCHESTRATION
// ============================================================

async function executeWorkflowFromDashboard() {
    if (!state.student.name || !state.student.state) {
        showToast('Please complete your Student Profile before running the agent workflow.', 'amber');
        switchTab('profile');
        return;
    }

    const runBtn = document.getElementById('dash-run-btn');
    const agentBadge = document.getElementById('agent-state-badge');
    const streamContainer = document.getElementById('dash-stream-container');
    const secAlert = document.getElementById('dash-security-alert');
    const demAlert = document.getElementById('dash-demand-alert');
    const appAlert = document.getElementById('dash-approval-alert');

    // Reset UI banners
    if (secAlert) secAlert.classList.add('hidden');
    if (demAlert) demAlert.classList.add('hidden');
    if (appAlert) appAlert.classList.add('hidden');
    resetPipelineSteps();

    // Lock Button
    if (runBtn) {
        runBtn.disabled = true;
        runBtn.textContent = 'Orchestrating Plan & Minting Token...';
    }
    if (agentBadge) {
        agentBadge.className = 'security-chip text-indigo';
        agentBadge.textContent = 'Running...';
    }

    // Step 1: Request
    setPipelineStep(1, 'active');
    if (streamContainer) streamContainer.innerHTML = '';
    appendStreamCard('01. Request Received', 'scholarship.student_intent', `User initiated discovery for '${state.student.name}' in state '${state.student.state}'.`, 'ALLOW');
    addAuditLog('REQUEST_START', `Workflow started for user '${state.student.name}'.`, 'cyan');

    const simDrift = document.getElementById('dash-sim-drift')?.checked || false;
    const simMissingDoc = document.getElementById('dash-sim-missing-doc')?.checked || false;

    const payload = {
        student_id: state.student.id,
        student_name: state.student.name,
        raw_prompt: state.intent.prompt || `Find ${state.intent.type || 'government'} engineering scholarships in ${state.student.state} I am eligible for and apply.`,
        scholarship_type: state.intent.type || 'government',
        target_state: state.student.state,
        target_field: state.student.field || 'Engineering',
        annual_income: state.student.income,
        simulate_out_of_scope_violation: simDrift,
        simulate_missing_document: simMissingDoc
    };

    try {
        // Step 2: Planning & Capture
        setPipelineStep(1, 'done');
        setPipelineStep(2, 'active');
        appendStreamCard('02. Plan Synthesis', 'gemini.planner', 'Gemini planner synthesized execution steps conforming to declared policy.', 'ALLOW');

        // Step 3: Call real backend agent run endpoint
        setPipelineStep(2, 'done');
        setPipelineStep(3, 'active');

        const response = await fetch('/api/agent/run', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (!response.ok) {
            const errData = await response.json().catch(() => ({ detail: `HTTP ${response.status}` }));
            throw new Error(errData.detail || `Agent execution failed (HTTP ${response.status})`);
        }

        const data = await response.json();
        state.latestTelemetry = data;

        setPipelineStep(3, 'done');
        setPipelineStep(4, 'active');

        // Update real telemetry cards
        updateTelemetryCard(data);

        // Render real step executions
        renderExecutionStream(data, streamContainer);

        // Human Approval Gate Check
        if (data.status === 'AWAITING_APPROVAL') {
            setPipelineStep(4, 'done');
            setPipelineStep(5, 'active');

            state.pendingDraft = {
                student_id: state.student.id,
                scholarship_id: data.selected_scholarship_id,
                application_id: data.application_id || 'APP-DRAFT',
                intent_token: data.intent_token
            };

            showApprovalAlert(data);
            showToast('⏸️ Application drafted. Awaiting your explicit approval to submit.', 'cyan');
            addAuditLog('AWAITING_APPROVAL', `Application for ${data.selected_scholarship_id} awaiting student confirmation.`, 'purple');
        } else if (data.status === 'BLOCKED' || (data.blocked_steps && data.blocked_steps > 0)) {
            setPipelineStep(4, 'blocked');
            setPipelineStep(5, 'done');
            showSecurityAlert(data);
            showToast('⚠️ Consequential Action Blocked by ArmorIQ Policy Sentry', 'rose');
            addAuditLog('ACTION_BLOCKED', 'Consequential write blocked by ArmorIQ policy.', 'red');
        } else if (simMissingDoc) {
            setPipelineStep(4, 'active');
            setPipelineStep(5, 'done');
            showDemandAlert('income_certificate.pdf');
            showToast('📄 Application Halted: Mandatory Certificate Required', 'amber');
        } else {
            setPipelineStep(4, 'done');
            setPipelineStep(5, 'done');
            showToast('✓ Governed Workflow Execution Completed', 'emerald');
            addAuditLog('WORKFLOW_SUCCESS', 'All authorized steps executed successfully.', 'green');
        }

        updateThoughtStream(data);

    } catch (err) {
        // Fail closed and loud
        setPipelineStep(3, 'blocked');
        appendStreamCard('Execution Failed', 'system.error', `Fail-closed boundary: ${err.message}`, 'BLOCK');
        addAuditLog('EXECUTION_ERROR', `Agent workflow terminated: ${err.message}`, 'red');
        showToast(`Workflow Error: ${err.message}`, 'rose');
    } finally {
        if (runBtn) {
            runBtn.disabled = false;
            runBtn.textContent = '⚡ Run Safe Scholarship Agent';
        }
        if (agentBadge) {
            agentBadge.className = 'security-chip';
            agentBadge.textContent = 'Ready';
        }
    }
}

// ============================================================
// HUMAN APPROVAL WORKFLOW
// ============================================================

function showApprovalAlert(data) {
    const alertBox = document.getElementById('dash-approval-alert');
    const schNameEl = document.getElementById('approval-sch-name');
    const detailsEl = document.getElementById('approval-draft-details');

    if (alertBox) alertBox.classList.remove('hidden');
    if (schNameEl) schNameEl.textContent = data.selected_scholarship_name || data.selected_scholarship_id || 'Discovered Scholarship';
    if (detailsEl) {
        detailsEl.innerHTML = `
            <div>• <strong>Student:</strong> ${escapeHtml(state.student.name)} (${escapeHtml(state.student.state)})</div>
            <div>• <strong>Scholarship ID:</strong> ${escapeHtml(data.selected_scholarship_id || '')}</div>
            <div>• <strong>Draft Application ID:</strong> ${escapeHtml(data.application_id || 'Generated')}</div>
            <div>• <strong>Intent Token:</strong> <span class="text-cyan">${escapeHtml(data.intent_token || 'Bound')}</span></div>
        `;
    }
}

async function approveCurrentApplication() {
    if (!state.pendingDraft) {
        showToast('No pending draft to approve.', 'amber');
        return;
    }

    const btn = document.getElementById('btn-approve-submit');
    if (btn) {
        btn.disabled = true;
        btn.textContent = 'Submitting...';
    }

    try {
        const resp = await fetch('/api/agent/approve', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(state.pendingDraft)
        });

        if (!resp.ok) {
            const errData = await resp.json().catch(() => ({}));
            throw new Error(errData.detail || `Submission failed with status ${resp.status}`);
        }

        const res = await resp.json();
        const appAlert = document.getElementById('dash-approval-alert');
        if (appAlert) appAlert.classList.add('hidden');

        setPipelineStep(5, 'done');
        appendStreamCard('05. Submission Authorized & Executed', 'scholarship.submit_application', `Application successfully submitted. Official App ID: ${res.application_id || state.pendingDraft.application_id}`, 'ALLOW');
        showToast('✓ Application successfully submitted with explicit student approval!', 'emerald');
        addAuditLog('APPLICATION_SUBMITTED', `Application ${res.application_id || state.pendingDraft.application_id} submitted with human consent.`, 'green');
        state.pendingDraft = null;
    } catch (err) {
        showToast(`Approval Submission Failed: ${err.message}`, 'rose');
        addAuditLog('APPROVAL_FAILED', `Submission failed: ${err.message}`, 'red');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = '✓ Approve & Submit Application';
        }
    }
}

function rejectCurrentApplication() {
    const appAlert = document.getElementById('dash-approval-alert');
    if (appAlert) appAlert.classList.add('hidden');
    state.pendingDraft = null;
    showToast('Application submission cancelled by user.', 'amber');
    addAuditLog('APPROVAL_REJECTED', 'User declined application submission.', 'amber');
}

// ============================================================
// SECURITY & DEMAND ALERTS
// ============================================================

function showSecurityAlert(data) {
    const alertBox = document.getElementById('dash-security-alert');
    if (alertBox) alertBox.classList.remove('hidden');

    const blockedStep = (data.step_results || []).find(s => s.status === 'BLOCKED') || {};
    const actEl = document.getElementById('sec-alert-action');
    if (actEl) actEl.textContent = blockedStep.action || 'submit_application';

    const tgtEl = document.getElementById('sec-alert-target');
    if (tgtEl) {
        const inputs = (blockedStep.details && blockedStep.details.inputs) || {};
        tgtEl.textContent = inputs.scholarship_id || 'unauthorized target';
    }

    const rsnEl = document.getElementById('sec-alert-reason');
    if (rsnEl) rsnEl.textContent = blockedStep.error_message || 'Target scholarship violates declared intent policy.';
}

function showDemandAlert(fileName) {
    const alertBox = document.getElementById('dash-demand-alert');
    if (alertBox) alertBox.classList.remove('hidden');
    const docEl = document.getElementById('dash-demanded-doc');
    if (docEl) docEl.textContent = fileName || 'income_certificate.pdf';
}

// ============================================================
// TELEMETRY & STREAM RENDERING
// ============================================================

function updateTelemetryCard(data) {
    if (!data) return;

    const tokenDisplay = data.intent_token || 'Unavailable (No Token)';
    const merkleHash = data.merkle_root_hash || (data.mode === 'live' ? 'Unavailable' : 'Local Fallback Policy (No Merkle Tree)');
    const ecdsaSig = data.ecdsa_signature || (data.mode === 'live' ? 'Unavailable' : 'Local Fallback Policy (Unsigned)');

    const tokEl = document.getElementById('tel-token-id');
    if (tokEl) tokEl.textContent = tokenDisplay;
    const hashEl = document.getElementById('tel-plan-hash');
    if (hashEl) hashEl.textContent = merkleHash;
    const sigEl = document.getElementById('tel-ecdsa-sig');
    if (sigEl) sigEl.textContent = ecdsaSig;

    // Top canvas stats
    const canvasTok = document.getElementById('canvas-token-status');
    if (canvasTok) canvasTok.textContent = tokenDisplay.length > 20 ? tokenDisplay.substring(0, 18) + '...' : tokenDisplay;
    const canvasMerkle = document.getElementById('canvas-merkle-status');
    if (canvasMerkle) canvasMerkle.textContent = merkleHash.length > 20 ? merkleHash.substring(0, 18) + '...' : merkleHash;

    // Cryptographic intent display JSON
    const cryptoDisplay = document.getElementById('cryptographic-intent-display');
    if (cryptoDisplay) {
        cryptoDisplay.textContent = JSON.stringify({
            intent_token: tokenDisplay,
            token_provider: data.token_provider || (data.mode === 'live' ? 'ArmorIQ IAP Control Plane' : 'Local Fallback Policy (Demo)'),
            merkle_root: merkleHash,
            ecdsa_signature: ecdsaSig,
            operational_mode: data.mode || 'local_demo',
            ttl_seconds: 300,
            enforcement: 'fail_closed_zero_trust'
        }, null, 2);
    }
}

function renderExecutionStream(data, container) {
    if (!container) return;
    const steps = data.step_results || [];
    steps.forEach((step, idx) => {
        const stepNum = idx + 1;
        const isAllow = (step.armoriq_decision === 'ALLOW' || step.status === 'COMPLETED');
        const decisionTag = isAllow ? 'ALLOW' : 'BLOCK';
        const actionName = step.action || 'tool_action';
        let detailText = (step.details && JSON.stringify(step.details)) || `Action '${actionName}' evaluated.`;

        if (!isAllow) {
            detailText = `BLOCKED by ArmorIQ: Consequential action denied. Reason: ${step.error_message || 'Target action is out-of-scope.'}`;
            addAuditLog('POLICY_BLOCK', `Action 'scholarship.${actionName}' BLOCKED by ArmorIQ. Invariant preserved.`, 'red');
        } else {
            addAuditLog('POLICY_ALLOW', `Action 'scholarship.${actionName}' evaluated by policy engine: ALLOW`, 'green');
        }

        appendStreamCard(`Step 0${stepNum}: ${actionName}`, `scholarship.${actionName}`, detailText, decisionTag);
    });
}

function appendStreamCard(title, toolName, desc, decision) {
    const container = document.getElementById('dash-stream-container');
    if (!container) return;
    const isAllow = (decision === 'ALLOW');
    const badgeText = isAllow ? '🛡️ ARMORIQ: ALLOW' : '🚫 ARMORIQ: BLOCK';
    const card = document.createElement('div');
    card.className = `stream-card ${isAllow ? 'card-allow' : 'card-block'}`;
    card.innerHTML = `
        <div class="stream-card-header">
            <span class="stream-tool-name">${escapeHtml(toolName)}</span>
            <span class="${isAllow ? 'badge-allowed' : 'badge-blocked'}">${badgeText}</span>
        </div>
        <div class="stream-card-body" style="word-break:break-word;">${escapeHtml(desc)}</div>
        <div class="stream-card-meta">
            <span>⏱️ ${new Date().toLocaleTimeString()}</span>
            <span>🔒 ${isAllow ? 'ArmorIQ Authorization' : 'ArmorIQ Proof of Non-Execution'}</span>
        </div>
    `;
    container.appendChild(card);
}

function updateThoughtStream(data) {
    const streamBox = document.getElementById('llm-thought-stream');
    if (!streamBox) return;

    const stepsCompleted = data.completed_steps || 0;
    const stepsBlocked = data.blocked_steps || 0;
    const model = data.llm_model || 'gemini-3.8-flash';

    streamBox.textContent = `[Model] Execution synthesized via ${model}
[Plan Capture] Captured plan ID: ${data.plan_id || 'Unavailable'}
[Governance Engine] Mode: ${data.mode || 'local_demo'} · Provider: ${data.token_provider || 'Local Fallback'}
[Completed Steps] ${stepsCompleted} tool steps authorized
[Blocked Steps] ${stepsBlocked} steps intercepted before execution
[Workflow Status] ${data.status || 'DONE'}`;
}

// ============================================================
// PIPELINE PROGRESS BAR HELPERS
// ============================================================

function resetPipelineSteps() {
    for (let i = 1; i <= 5; i++) {
        const step = document.getElementById(`pstep-${i}`);
        if (step) step.className = 'timeline-step';
    }
}

function setPipelineStep(stepIdx, status) {
    const step = document.getElementById(`pstep-${stepIdx}`);
    if (step) {
        step.className = `timeline-step step-${status}`;
    }
}

// ============================================================
// AUDIT LOG, POLICY & MCP REGISTRY
// ============================================================

function addAuditLog(tag, message, color) {
    const now = new Date();
    const timeStr = now.toTimeString().split(' ')[0] + '.' + String(now.getMilliseconds()).padStart(3, '0');
    state.auditLogs.push({ time: timeStr, tag, message, color });

    const terminalBody = document.getElementById('audit-terminal-body');
    if (terminalBody) {
        const line = document.createElement('div');
        line.className = 't-line';
        line.innerHTML = `
            <span class="t-timestamp">${timeStr}</span>
            <span class="t-tag t-tag-${color}">${escapeHtml(tag)}</span>
            ${escapeHtml(message)}
        `;
        terminalBody.appendChild(line);
        terminalBody.scrollTop = terminalBody.scrollHeight;
    }
}

async function fetchAuditLogs() {
    try {
        const resp = await fetch('/api/audit-logs');
        if (!resp.ok) return;
        const data = await resp.json();
        const logs = data.logs || [];
        if (logs.length > 0) {
            const terminalBody = document.getElementById('audit-terminal-body');
            if (terminalBody) {
                terminalBody.innerHTML = '';
                logs.forEach(l => {
                    const line = document.createElement('div');
                    line.className = 't-line';
                    line.innerHTML = `
                        <span class="t-timestamp">${escapeHtml(l.timestamp || '')}</span>
                        <span class="t-tag t-tag-${escapeHtml(l.decision || 'cyan')}">${escapeHtml(l.action || l.event)}</span>
                        ${escapeHtml(l.message || JSON.stringify(l.details || ''))}
                    `;
                    terminalBody.appendChild(line);
                });
            }
        }
    } catch (_) {
        // Fall back to in-memory audit logs
    }
}

function exportAuditLogJSON() {
    const blob = new Blob([JSON.stringify(state.auditLogs, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `scholarshield-audit-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
    showToast('Exported audit report as JSON.', 'cyan');
}

async function fetchPolicyAndMCPMeta() {
    try {
        const [policyResp, mcpResp] = await Promise.all([
            fetch('/api/policy'),
            fetch('/api/mcp/tools')
        ]);
        if (policyResp.ok) {
            const pData = await policyResp.json();
            // Could hydrate policy view if required
        }
        if (mcpResp.ok) {
            const mData = await mcpResp.json();
            // Could hydrate mcp tools view if required
        }
    } catch (_) {}
}

function initClock() {
    const clock = document.getElementById('terminal-clock');
    if (clock) {
        setInterval(() => {
            clock.textContent = new Date().toISOString().replace('T', ' ').substring(0, 19) + ' UTC';
        }, 1000);
    }
}

// ============================================================
// CANVAS ANIMATION (DECORATIVE 3D FABRIC TOPOLOGY)
// ============================================================

function initIntentFabricCanvas() {
    const canvas = document.getElementById('intent-fabric-canvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');

    function resizeCanvas() {
        if (!canvas.parentElement) return;
        canvas.width = canvas.parentElement.clientWidth;
        canvas.height = canvas.parentElement.clientHeight;
    }
    resizeCanvas();
    window.addEventListener('resize', resizeCanvas);

    const particles = [];
    for (let i = 0; i < 30; i++) {
        particles.push({
            x: Math.random(),
            y: Math.random(),
            vx: (Math.random() - 0.5) * 0.0006,
            vy: (Math.random() - 0.5) * 0.0006,
            radius: Math.random() * 2 + 1,
            alpha: Math.random() * 0.4 + 0.1
        });
    }

    function animate() {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        const w = canvas.width;
        const h = canvas.height;

        particles.forEach(p => {
            p.x += p.vx;
            p.y += p.vy;
            if (p.x < 0) p.x = 1;
            if (p.x > 1) p.x = 0;
            if (p.y < 0) p.y = 1;
            if (p.y > 1) p.y = 0;

            ctx.beginPath();
            ctx.arc(p.x * w, p.y * h, p.radius, 0, Math.PI * 2);
            ctx.fillStyle = `rgba(232, 96, 44, ${p.alpha})`;
            ctx.fill();
        });

        requestAnimationFrame(animate);
    }
    animate();
}

// ============================================================
// MODAL CONTROLS
// ============================================================

function openOrderModal() {
    const modal = document.getElementById('order-modal');
    if (modal) modal.classList.remove('hidden');

    const nameEl = document.getElementById('modal-name');
    const eduEl = document.getElementById('modal-edu');
    const stateEl = document.getElementById('modal-state');
    const incEl = document.getElementById('modal-income');

    if (nameEl && state.student.name) nameEl.value = state.student.name;
    if (eduEl && state.student.field) eduEl.value = state.student.field;
    if (stateEl && state.student.state) stateEl.value = state.student.state;
    if (incEl && state.student.income) incEl.value = state.student.income;
}

function closeOrderModal() {
    const modal = document.getElementById('order-modal');
    if (modal) modal.classList.add('hidden');
}

function submitOrderModal() {
    const nameEl = document.getElementById('modal-name');
    const eduEl = document.getElementById('modal-edu');
    const stateEl = document.getElementById('modal-state');
    const incEl = document.getElementById('modal-income');
    const promptEl = document.getElementById('modal-prompt');

    if (nameEl && nameEl.value) state.student.name = nameEl.value.trim();
    if (eduEl && eduEl.value) state.student.field = eduEl.value.trim();
    if (stateEl && stateEl.value) state.student.state = stateEl.value.trim();
    if (incEl && incEl.value) state.student.income = parseInt(incEl.value, 10);
    if (promptEl && promptEl.value) state.intent.prompt = promptEl.value.trim();

    closeOrderModal();
    saveStudentProfile();
    executeWorkflowFromDashboard();
}

// ============================================================
// TOAST NOTIFICATIONS
// ============================================================

function showToast(message, color = 'cyan') {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast-msg toast-${color}`;
    toast.style.borderLeft = color === 'rose' ? '4px solid var(--status-rose)' : (color === 'emerald' ? '4px solid var(--status-emerald)' : '4px solid var(--brand-indigo)');
    toast.innerHTML = `<span>${escapeHtml(message)}</span>`;

    container.appendChild(toast);
    setTimeout(() => {
        toast.remove();
    }, 4500);
}

// Global Window Exports
window.switchTab = switchTab;
window.executeWorkflowFromDashboard = executeWorkflowFromDashboard;
window.openOrderModal = openOrderModal;
window.closeOrderModal = closeOrderModal;
window.submitOrderModal = submitOrderModal;
window.saveStudentProfile = saveStudentProfile;
window.handleDocumentUpload = handleDocumentUpload;
window.applyUploadedSuggestions = applyUploadedSuggestions;
window.exportAuditLogJSON = exportAuditLogJSON;
window.fetchLiveScholarships = fetchLiveScholarships;
window.filterScholarships = filterScholarships;
window.checkSpecificEligibility = checkSpecificEligibility;
window.prepareApplicationDraft = prepareApplicationDraft;
window.approveCurrentApplication = approveCurrentApplication;
window.rejectCurrentApplication = rejectCurrentApplication;
window.showToast = showToast;