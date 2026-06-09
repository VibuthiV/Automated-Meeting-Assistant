/**
 * AI Meeting Automator — Frontend JavaScript
 * =============================================
 * Handles:
 *   • Socket.IO real-time status updates
 *   • Form submission (URL + platform → POST /run)
 *   • Dynamic UI updates (status timeline, results, downloads)
 *   • Transcript toggle (collapsible)
 *   • State sync on page refresh
 *
 * Fixes applied:
 *   • renderList: null-check listEl and countEl before use
 *   • All addEventListener calls guarded against null elements
 *   • DOMContentLoaded wrapper ensures DOM is ready before JS runs
 */

document.addEventListener('DOMContentLoaded', () => {

// ══════════════════════════════════════════════════════════════
// INITIALIZATION
// ══════════════════════════════════════════════════════════════

// Connect to Socket.IO server
const socket = io();

// Selected platform (default: Google Meet)
let selectedPlatform = 'meet';
let currentMode = 'url'; // 'url' or 'local'

// DOM Elements (cached for performance)
const DOM = {
    // Mode toggles
    modeUrl: document.getElementById('mode-url'),
    modeLocal: document.getElementById('mode-local'),
    urlInputs: document.getElementById('url-inputs'),
    localInputs: document.getElementById('local-inputs'),

    // Section 1: Input
    form: document.getElementById('bot-form'),
    urlInput: document.getElementById('meeting-url'),
    localFile: document.getElementById('local-file'),
    btnRun: document.getElementById('btn-run'),
    inputSection: document.getElementById('input-section'),

    // Section 2: Status
    statusSection: document.getElementById('status-section'),
    overallBadge: document.getElementById('overall-badge'),

    // Section 3: Results
    resultsSection: document.getElementById('results-section'),
    groupSummary: document.getElementById('group-summary'),
    summaryText: document.getElementById('summary-text'),
    groupParticipants: document.getElementById('group-participants'),
    listParticipants: document.getElementById('list-participants'),
    countParticipants: document.getElementById('count-participants'),
    groupRisks: document.getElementById('group-risks'),
    listRisks: document.getElementById('list-risks'),
    countRisks: document.getElementById('count-risks'),
    transcriptToggle: document.getElementById('transcript-toggle'),
    transcriptBody: document.getElementById('transcript-body'),
    transcriptText: document.getElementById('transcript-text'),
    toggleIcon: document.getElementById('toggle-icon'),

    // Section 4: Downloads
    downloadsSection: document.getElementById('downloads-section'),
    calendarMessage: document.getElementById('calendar-message'),
    calendarDeadlinesAdded: document.getElementById('calendar-deadlines-added'),
    listCalendarDeadlines: document.getElementById('list-calendar-deadlines'),
    calendarActionsAdded: document.getElementById('calendar-actions-added'),
    listCalendarActions: document.getElementById('list-calendar-actions'),
    calendarSkipped: document.getElementById('calendar-skipped'),
    listCalendarSkipped: document.getElementById('list-calendar-skipped'),

    // Error
    errorSection: document.getElementById('error-section'),
    errorMessage: document.getElementById('error-message'),
    btnRetry: document.getElementById('btn-retry'),
};


// ══════════════════════════════════════════════════════════════
// MODE SELECTOR
// ══════════════════════════════════════════════════════════════

if (DOM.modeUrl) {
    DOM.modeUrl.addEventListener('click', () => {
        currentMode = 'url';
        DOM.modeUrl.classList.add('active');
        if (DOM.modeLocal) DOM.modeLocal.classList.remove('active');
        if (DOM.urlInputs) DOM.urlInputs.style.display = 'block';
        if (DOM.localInputs) DOM.localInputs.style.display = 'none';
        if (DOM.urlInput) DOM.urlInput.required = true;
    });
}

if (DOM.modeLocal) {
    DOM.modeLocal.addEventListener('click', () => {
        currentMode = 'local';
        DOM.modeLocal.classList.add('active');
        if (DOM.modeUrl) DOM.modeUrl.classList.remove('active');
        if (DOM.urlInputs) DOM.urlInputs.style.display = 'none';
        if (DOM.localInputs) DOM.localInputs.style.display = 'block';
        if (DOM.urlInput) DOM.urlInput.required = false;
    });
}


// ══════════════════════════════════════════════════════════════
// PLATFORM SELECTOR
// ══════════════════════════════════════════════════════════════

document.querySelectorAll('#platform-selector .platform-btn').forEach(btn => {
    btn.addEventListener('click', () => {
        // Remove active class from all platform buttons
        document.querySelectorAll('#platform-selector .platform-btn').forEach(b => b.classList.remove('active'));
        // Add active class to clicked button
        btn.classList.add('active');
        // Update selected platform
        selectedPlatform = btn.dataset.platform;
    });
});


// ══════════════════════════════════════════════════════════════
// FORM SUBMISSION
// ══════════════════════════════════════════════════════════════

if (DOM.form) {
    DOM.form.addEventListener('submit', async (e) => {
        e.preventDefault();

        if (currentMode === 'url' && DOM.urlInput && !DOM.urlInput.value.trim()) return;
        if (currentMode === 'local' && DOM.localFile && !DOM.localFile.files[0]) {
            showError('Please select a file to upload.');
            return;
        }

        // Disable button and show loading state
        if (DOM.btnRun) {
            DOM.btnRun.disabled = true;
            DOM.btnRun.classList.add('loading');
            const runText = DOM.btnRun.querySelector('.btn-run-text');
            if (runText) runText.textContent = currentMode === 'local' ? 'Uploading...' : 'Starting Bot...';
        }

        // Hide error section if visible
        if (DOM.errorSection) DOM.errorSection.classList.add('hidden');

        try {
            let response;
            if (currentMode === 'url') {
                response = await fetch('/run', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        url: DOM.urlInput ? DOM.urlInput.value.trim() : '',
                        platform: selectedPlatform,
                    }),
                });
            } else {
                const formData = new FormData();
                if (DOM.localFile) formData.append('file', DOM.localFile.files[0]);
                response = await fetch('/upload', {
                    method: 'POST',
                    body: formData, // fetch will set the correct Content-Type for FormData
                });
            }

            const data = await response.json();

            if (!response.ok) {
                showError(data.error || 'Failed to start bot');
                resetRunButton();
                return;
            }

            // Show status section
            showStatusSection();

        } catch (err) {
            showError('Connection error: ' + err.message);
            resetRunButton();
        }
    });
}


// ══════════════════════════════════════════════════════════════
// SOCKET.IO EVENT HANDLERS
// ══════════════════════════════════════════════════════════════

/**
 * Real-time status update from the pipeline
 * { step: 'joining', message: '...', status: 'running'|'done'|'error', title: 'optional new title' }
 */
socket.on('status_update', (data) => {
    // Make sure status section is visible
    showStatusSection();

    const { step, message, status, title } = data;

    // Update the specific step in the timeline
    updateStep(step, message, status, title);
});

/**
 * Bot completed successfully — results are ready
 */
socket.on('bot_complete', (results) => {
    // Update overall badge
    if (DOM.overallBadge) {
        DOM.overallBadge.textContent = 'Complete';
        DOM.overallBadge.className = 'status-badge complete';
    }

    // Display results
    displayResults(results);

    // Show downloads section
    if (DOM.downloadsSection) DOM.downloadsSection.classList.remove('hidden');

    // Reset the run button
    resetRunButton();
});

/**
 * Bot encountered an error
 */
socket.on('bot_error', (data) => {
    if (DOM.overallBadge) {
        DOM.overallBadge.textContent = 'Error';
        DOM.overallBadge.className = 'status-badge error';
    }

    showError(data.error);
    resetRunButton();
});

/**
 * State sync on connect (recovery after page refresh)
 */
socket.on('state_sync', (state) => {
    if (state.running) {
        // Bot is currently running — show status section
        showStatusSection();
        if (DOM.btnRun) {
            DOM.btnRun.disabled = true;
            DOM.btnRun.classList.add('loading');
            const runText = DOM.btnRun.querySelector('.btn-run-text');
            if (runText) runText.textContent = 'Bot Running...';
        }
    }

    if (state.results) {
        // Results available — show them
        displayResults(state.results);

        if (DOM.overallBadge) {
            DOM.overallBadge.textContent = 'Complete';
            DOM.overallBadge.className = 'status-badge complete';
        }
    }

    if (state.has_pdf || state.has_docx) {
        if (DOM.downloadsSection) DOM.downloadsSection.classList.remove('hidden');
    }

    if (state.error) {
        showError(state.error);
    }
});


// ══════════════════════════════════════════════════════════════
// UI UPDATE FUNCTIONS
// ══════════════════════════════════════════════════════════════

/**
 * Show the status section and reset all steps to pending
 */
function showStatusSection() {
    if (DOM.statusSection) {
        DOM.statusSection.classList.remove('hidden');
        // Scroll to status section smoothly
        DOM.statusSection.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
}

/**
 * Update a step in the status timeline
 */
function updateStep(stepName, message, status, title) {
    const stepEl = document.getElementById(`step-${stepName}`);
    if (!stepEl) return;

    // Remove existing state classes
    stepEl.classList.remove('active', 'done', 'error');

    // Add new state class
    if (status === 'running') {
        stepEl.classList.add('active');
    } else if (status === 'done') {
        stepEl.classList.add('done');
    } else if (status === 'error') {
        stepEl.classList.add('error');
    }

    // Update message text
    const msgEl = stepEl.querySelector('.step-message');
    if (msgEl) {
        msgEl.textContent = message;
    }
    
    // Update title if provided
    if (title) {
        const titleEl = stepEl.querySelector('.step-title');
        if (titleEl) {
            titleEl.textContent = title;
        }
    }

    // If this is the calendar step and done, update the calendar status
    if (stepName === 'calendar' && status === 'done') {
        if (message && typeof message === 'object') {
            if (DOM.calendarMessage) DOM.calendarMessage.textContent = message.message || 'Calendar sync complete ✓';
            
            // Render deadlines added
            if (DOM.calendarDeadlinesAdded && DOM.listCalendarDeadlines) {
                if (message.deadlines_added && message.deadlines_added.length > 0) {
                    DOM.calendarDeadlinesAdded.classList.remove('hidden');
                    DOM.listCalendarDeadlines.innerHTML = message.deadlines_added
                        .map(t => `<li>${escapeHtml(t)}</li>`).join('');
                } else {
                    DOM.calendarDeadlinesAdded.classList.add('hidden');
                }
            }
            
            // Render actions added
            if (DOM.calendarActionsAdded && DOM.listCalendarActions) {
                if (message.actions_added && message.actions_added.length > 0) {
                    DOM.calendarActionsAdded.classList.remove('hidden');
                    DOM.listCalendarActions.innerHTML = message.actions_added
                        .map(t => `<li>${escapeHtml(t)}</li>`).join('');
                } else {
                    DOM.calendarActionsAdded.classList.add('hidden');
                }
            }
            
            // Render skipped
            if (DOM.calendarSkipped && DOM.listCalendarSkipped) {
                if (message.skipped && message.skipped.length > 0) {
                    DOM.calendarSkipped.classList.remove('hidden');
                    DOM.listCalendarSkipped.innerHTML = message.skipped
                        .map(t => `<li>${escapeHtml(t)}</li>`).join('');
                } else {
                    DOM.calendarSkipped.classList.add('hidden');
                }
            }
        } else {
            if (DOM.calendarMessage) DOM.calendarMessage.textContent = message;
            if (DOM.calendarDeadlinesAdded) DOM.calendarDeadlinesAdded.classList.add('hidden');
            if (DOM.calendarActionsAdded) DOM.calendarActionsAdded.classList.add('hidden');
            if (DOM.calendarSkipped) DOM.calendarSkipped.classList.add('hidden');
        }
    }

    // Scroll the step into view
    stepEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

/**
 * Display extracted meeting results
 */
function displayResults(results) {
    if (DOM.resultsSection) DOM.resultsSection.classList.remove('hidden');

    // ── Meeting Summary ─────────────────────────────────────
    if (DOM.summaryText && DOM.groupSummary) {
        const summary = results.meeting_summary || '';
        if (summary && summary !== 'Summary not available') {
            DOM.summaryText.innerHTML = `<p>${escapeHtml(summary)}</p>`;
            DOM.groupSummary.classList.remove('hidden');
        } else {
            DOM.groupSummary.classList.add('hidden');
        }
    }

    // ── Participants ────────────────────────────────────────
    if (DOM.listParticipants && DOM.countParticipants && DOM.groupParticipants) {
        const participants = results.participants || [];
        DOM.countParticipants.textContent = participants.length;
        if (participants.length > 0) {
            DOM.listParticipants.innerHTML = participants
                .map(p => `<span class="participant-chip">${escapeHtml(p)}</span>`)
                .join('');
            DOM.groupParticipants.classList.remove('hidden');
        } else {
            DOM.listParticipants.innerHTML = '<p class="empty-state">No participants found</p>';
            DOM.groupParticipants.classList.add('hidden');
        }
    }

    // ── Deadlines ───────────────────────────────────────────
    renderList('deadlines', results.deadlines, (item) => {
        const task = item.task || 'N/A';
        const date = item.date || 'TBD';
        const person = item.assigned_to || 'Unknown';
        const priority = (item.priority || 'medium').toLowerCase();
        const priorityClass = `priority-${priority}`;
        return `
            <div class="result-item deadline">
                <div>
                    <div class="item-task">
                        ${escapeHtml(task)}
                        <span class="priority-badge ${priorityClass}">${priority}</span>
                    </div>
                    <div class="item-meta">📅 ${escapeHtml(date)} · 👤 ${escapeHtml(person)}</div>
                </div>
            </div>
        `;
    });

    // ── Action Items ────────────────────────────────────────
    renderList('action-items', results.action_items, (item) => {
        const task = item.task || 'N/A';
        const person = item.assigned_to || 'Unknown';
        const due = item.due_date || 'Not specified';
        const priority = (item.priority || 'medium').toLowerCase();
        const priorityClass = `priority-${priority}`;
        const status = item.status || 'pending';
        return `
            <div class="result-item action">
                <div>
                    <div class="item-task">
                        ${escapeHtml(task)}
                        <span class="priority-badge ${priorityClass}">${priority}</span>
                    </div>
                    <div class="item-meta">👤 ${escapeHtml(person)} · 📅 Due: ${escapeHtml(due)} · ⚙️ Status: ${escapeHtml(status)}</div>
                </div>
            </div>
        `;
    });

    // ── Decisions ───────────────────────────────────────────
    renderList('decisions', results.decisions, (item) => {
        if (typeof item === 'string') {
            return `
                <div class="result-item decision">
                    <div class="item-task">${escapeHtml(item)}</div>
                </div>
            `;
        }
        const decision = item.decision || 'N/A';
        const made_by = item.made_by || 'Unknown';
        const impact = item.impact || '';
        return `
            <div class="result-item decision">
                <div>
                    <div class="item-task">${escapeHtml(decision)}</div>
                    <div class="item-meta">👤 By: ${escapeHtml(made_by)}${impact ? ` · 🎯 Impact: ${escapeHtml(impact)}` : ''}</div>
                </div>
            </div>
        `;
    });

    // ── Key Topics ──────────────────────────────────────────
    renderList('key-topics', results.key_topics, (item) => {
        if (typeof item === 'string') {
            return `
                <div class="result-item topic">
                    <div class="item-task">${escapeHtml(item)}</div>
                </div>
            `;
        }
        const topic = item.topic || 'N/A';
        const summary = item.summary || '';
        return `
            <div class="result-item topic">
                <div>
                    <div class="item-task">${escapeHtml(topic)}</div>
                    ${summary ? `<div class="result-item-sub">${escapeHtml(summary)}</div>` : ''}
                </div>
            </div>
        `;
    });

    // ── Follow-ups ──────────────────────────────────────────
    renderList('follow-ups', results.follow_ups, (item) => {
        if (typeof item === 'string') {
            return `
                <div class="result-item followup">
                    <div class="item-task">${escapeHtml(item)}</div>
                </div>
            `;
        }
        const topic = item.topic || item.item || 'N/A';
        const owner = item.owner || item.responsible || 'Unknown';
        const date = item.suggested_date || 'Not specified';
        return `
            <div class="result-item followup">
                <div>
                    <div class="item-task">${escapeHtml(topic)}</div>
                    <div class="item-meta">👤 Owner: ${escapeHtml(owner)} · 📅 Date: ${escapeHtml(date)}</div>
                </div>
            </div>
        `;
    });

    // ── Risks Mentioned ─────────────────────────────────────
    renderList('risks', results.risks_mentioned, (item) => {
        if (typeof item === 'string') {
            return `
                <div class="result-item risk result-item-risk">
                    <div class="item-task">${escapeHtml(item)}</div>
                </div>
            `;
        }
        const risk = item.risk || 'N/A';
        const raised_by = item.raised_by || 'Unknown';
        return `
            <div class="result-item risk result-item-risk">
                <div>
                    <div class="item-task">${escapeHtml(risk)}</div>
                    <div class="item-meta">👤 Raised by: ${escapeHtml(raised_by)}</div>
                </div>
            </div>
        `;
    });

    // ── Transcript ──────────────────────────────────────────
    if (results.transcript && DOM.transcriptText) {
        DOM.transcriptText.textContent = results.transcript;
    }

    // Scroll results into view
    if (DOM.resultsSection) DOM.resultsSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

/**
 * Render a list of items into a result group
 */
function renderList(groupId, items, renderFn) {
    const listEl = document.getElementById(`list-${groupId}`);
    const countEl = document.getElementById(`count-${groupId}`);

    if (!listEl || !countEl) return;

    if (!items || items.length === 0) {
        listEl.innerHTML = '<p class="empty-state">None found</p>';
        countEl.textContent = '0';
        return;
    }

    countEl.textContent = items.length;
    listEl.innerHTML = items.map(renderFn).join('');
}


// ══════════════════════════════════════════════════════════════
// TRANSCRIPT TOGGLE
// ══════════════════════════════════════════════════════════════

if (DOM.transcriptToggle && DOM.transcriptBody && DOM.toggleIcon) {
    DOM.transcriptToggle.addEventListener('click', () => {
        const isOpen = DOM.transcriptBody.classList.contains('visible');

        if (isOpen) {
            DOM.transcriptBody.classList.remove('visible');
            DOM.toggleIcon.classList.remove('open');
            // After animation, hide
            setTimeout(() => {
                if (!DOM.transcriptBody.classList.contains('visible')) {
                    DOM.transcriptBody.classList.add('hidden');
                }
            }, 500);
        } else {
            DOM.transcriptBody.classList.remove('hidden');
            // Force reflow before adding visible class
            DOM.transcriptBody.offsetHeight;
            DOM.transcriptBody.classList.add('visible');
            DOM.toggleIcon.classList.add('open');
        }
    });
}


// ══════════════════════════════════════════════════════════════
// ERROR HANDLING
// ══════════════════════════════════════════════════════════════

function showError(message) {
    if (!DOM.errorSection || !DOM.errorMessage) return;
    DOM.errorSection.classList.remove('hidden');
    DOM.errorMessage.textContent = message;
    DOM.errorSection.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

// Retry button — reload the page
if (DOM.btnRetry) {
    DOM.btnRetry.addEventListener('click', () => {
        window.location.reload();
    });
}


// ══════════════════════════════════════════════════════════════
// UTILITY FUNCTIONS
// ══════════════════════════════════════════════════════════════

/**
 * Reset the Run Bot button to its default state
 */
function resetRunButton() {
    if (!DOM.btnRun) return;
    DOM.btnRun.disabled = false;
    DOM.btnRun.classList.remove('loading');
    const btnText = DOM.btnRun.querySelector('.btn-run-text');
    if (btnText) btnText.textContent = 'Run Bot';
}

/**
 * Escape HTML to prevent XSS in dynamic content
 */
function escapeHtml(text) {
    if (typeof text !== 'string') text = String(text);
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Auto-detect platform from pasted URL
 */
if (DOM.urlInput) {
    DOM.urlInput.addEventListener('input', () => {
        const url = DOM.urlInput.value.toLowerCase();

        let detectedPlatform = null;
        if (url.includes('meet.google.com')) {
            detectedPlatform = 'meet';
        } else if (url.includes('zoom.us') || url.includes('zoom.com')) {
            detectedPlatform = 'zoom';
        } else if (url.includes('teams.microsoft.com') || url.includes('teams.live.com')) {
            detectedPlatform = 'teams';
        }

        if (detectedPlatform && detectedPlatform !== selectedPlatform) {
            selectedPlatform = detectedPlatform;
            document.querySelectorAll('.platform-btn').forEach(b => b.classList.remove('active'));
            const targetBtn = document.querySelector(`[data-platform="${detectedPlatform}"]`);
            if (targetBtn) targetBtn.classList.add('active');
        }
    });
}


// ══════════════════════════════════════════════════════════════
// CONNECTION STATUS
// ══════════════════════════════════════════════════════════════

socket.on('connect', () => {
    console.log('[Socket.IO] Connected to server');
});

socket.on('disconnect', () => {
    console.log('[Socket.IO] Disconnected from server');
});

socket.on('connect_error', (err) => {
    console.error('[Socket.IO] Connection error:', err.message);
});

}); // end DOMContentLoaded
