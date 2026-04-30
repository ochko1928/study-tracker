// ── STATE ────────────────────────────────────────────────
let timerInterval = null;
let sessionStart = null;
let shownReminders = new Set();

// ── INIT ─────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
    initChart();
    loadLeaderboard();
    initReminders();

    if (activeSessionStart) {
        sessionStart = new Date(activeSessionStart + 'Z');
        showActiveTimer(activeSessionSubject || 'General Study');
        timerInterval = setInterval(updateTimerDisplay, 1000);
        updateTimerDisplay();
    }
});

// ── TIMER ─────────────────────────────────────────────────
async function startSession() {
    const subject = document.getElementById('subject-input').value.trim();

    const res = await fetch('/api/session/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ subject })
    });
    const data = await res.json();

    sessionStart = new Date(data.start_time + 'Z');
    showActiveTimer(subject || 'General Study');
    timerInterval = setInterval(updateTimerDisplay, 1000);
    updateTimerDisplay();
}

async function stopSession() {
    const notes = document.getElementById('notes-input').value.trim();

    const res = await fetch('/api/session/stop', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ notes })
    });

    if (!res.ok) return;
    const data = await res.json();

    clearInterval(timerInterval);
    timerInterval = null;
    sessionStart = null;

    document.getElementById('timer-display').textContent = '00:00:00';
    document.getElementById('timer-subject-display').textContent = '';
    document.getElementById('timer-idle').classList.remove('hidden');
    document.getElementById('timer-active').classList.add('hidden');
    document.getElementById('subject-input').value = '';
    document.getElementById('notes-input').value = '';

    const mins = data.duration_minutes;
    showToast(`Session saved! ${mins} minute${mins !== 1 ? 's' : ''} studied.`);

    updateStats(data.today_total, data.daily_goal);
    loadLeaderboard();
    setTimeout(() => location.reload(), 2500);
}

function showActiveTimer(subject) {
    document.getElementById('timer-idle').classList.add('hidden');
    document.getElementById('timer-active').classList.remove('hidden');
    document.getElementById('timer-subject-display').textContent = `📖 ${subject}`;
}

function updateTimerDisplay() {
    if (!sessionStart) return;
    const elapsed = Math.floor((Date.now() - sessionStart.getTime()) / 1000);
    const h = Math.floor(elapsed / 3600);
    const m = Math.floor((elapsed % 3600) / 60);
    const s = elapsed % 60;
    document.getElementById('timer-display').textContent =
        `${pad(h)}:${pad(m)}:${pad(s)}`;
}

function pad(n) { return String(n).padStart(2, '0'); }

function showToast(message) {
    const toast = document.getElementById('session-toast');
    toast.textContent = message;
    toast.classList.remove('hidden');
    setTimeout(() => toast.classList.add('hidden'), 4000);
}

// ── STATS UPDATE ──────────────────────────────────────────
function updateStats(todayMins, goal) {
    const pct = Math.min(100, Math.round((todayMins / goal) * 100));
    const el = document.getElementById('today-minutes');
    if (el) el.textContent = todayMins;

    const pctEl = document.getElementById('goal-percent');
    if (pctEl) pctEl.textContent = pct + '%';

    const fill = document.getElementById('goal-fill');
    if (fill) fill.style.width = pct + '%';
}

// ── CHART ─────────────────────────────────────────────────
function initChart() {
    const ctx = document.getElementById('weeklyChart').getContext('2d');
    new Chart(ctx, {
        type: 'bar',
        data: {
            labels: weeklyData.map(d => d.date),
            datasets: [{
                label: 'Minutes studied',
                data: weeklyData.map(d => d.minutes),
                backgroundColor: weeklyData.map((d, i) =>
                    i === weeklyData.length - 1
                        ? 'rgba(99,102,241,0.9)'
                        : 'rgba(99,102,241,0.4)'
                ),
                borderRadius: 6,
                borderSkipped: false,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: ctx => `${ctx.parsed.y} min`
                    }
                }
            },
            scales: {
                x: {
                    grid: { color: 'rgba(255,255,255,0.05)' },
                    ticks: { color: '#94a3b8' }
                },
                y: {
                    grid: { color: 'rgba(255,255,255,0.05)' },
                    ticks: { color: '#94a3b8' },
                    beginAtZero: true
                }
            }
        }
    });
}

// ── LEADERBOARD ───────────────────────────────────────────
async function loadLeaderboard() {
    const res = await fetch('/api/leaderboard');
    const board = await res.json();
    const container = document.getElementById('leaderboard-list');

    if (!board.length) {
        container.innerHTML = '<div class="empty-state"><p>Invite friends to see the leaderboard!</p></div>';
        return;
    }

    const medals = ['🥇', '🥈', '🥉'];
    container.innerHTML = board.map((user, i) => `
        <div class="leaderboard-item ${user.is_me ? 'is-me' : ''}">
            <div class="lb-rank">${medals[i] || i + 1}</div>
            ${user.picture
                ? `<img src="${user.picture}" class="avatar-sm" alt="">`
                : `<div class="avatar-placeholder-sm">${user.name[0]}</div>`}
            <div class="lb-name">${user.name}${user.is_me ? ' (you)' : ''}</div>
            <div class="lb-stats">
                <div class="lb-week">${formatMins(user.week_minutes)}</div>
                <div>${user.today_minutes}m today</div>
                ${user.streak > 0 ? `<div class="lb-streak">🔥 ${user.streak}d</div>` : ''}
            </div>
        </div>
    `).join('');
}

function formatMins(mins) {
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    return h > 0 ? `${h}h ${m}m` : `${m}m`;
}

// ── SETTINGS ──────────────────────────────────────────────
async function saveGoal() {
    const mins = parseInt(document.getElementById('goal-input').value);
    if (!mins || mins < 1) return alert('Please enter a valid number of minutes.');

    await fetch('/api/goals', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ daily_goal_minutes: mins })
    });
    showToast('Daily goal updated!');
}

async function saveReminders() {
    const times = document.getElementById('reminders-input').value.trim();
    await fetch('/api/goals', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reminder_times: times })
    });
    showToast('Reminders updated!');
    initReminders();
}

// ── REMINDERS ─────────────────────────────────────────────
function initReminders() {
    const btn = document.getElementById('notif-btn');

    if (Notification.permission === 'granted') {
        if (btn) btn.textContent = '🔔 Notifications enabled';
        startReminderCheck();
    } else if (Notification.permission === 'denied') {
        if (btn) btn.textContent = '🔕 Notifications blocked by browser';
    }
}

function requestNotifications() {
    Notification.requestPermission().then(perm => {
        const btn = document.getElementById('notif-btn');
        if (perm === 'granted') {
            if (btn) btn.textContent = '🔔 Notifications enabled';
            startReminderCheck();
            new Notification('StudyTrack', { body: 'Reminders are now enabled! 📚' });
        } else {
            if (btn) btn.textContent = '🔕 Permission denied';
        }
    });
}

function startReminderCheck() {
    setInterval(() => {
        const reminderTimes = document.getElementById('reminders-input')
            ? document.getElementById('reminders-input').value
            : reminderTimesInit;

        const times = reminderTimes.split(',').map(t => t.trim()).filter(Boolean);
        const now = new Date();
        const current = `${pad(now.getHours())}:${pad(now.getMinutes())}`;
        const key = `${current}|${now.toDateString()}`;

        if (times.includes(current) && !shownReminders.has(key)) {
            shownReminders.add(key);
            if (Notification.permission === 'granted') {
                new Notification('📚 Time to Study!', {
                    body: 'Your study reminder is here. Start a session and keep your streak!',
                });
            }
        }
    }, 30000);
}

// ── INVITE ────────────────────────────────────────────────
async function sendInvite() {
    const email = document.getElementById('invite-email').value.trim();
    if (!email) return;

    const res = await fetch('/api/invite', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email })
    });
    const data = await res.json();

    if (data.error) {
        alert(data.error);
        return;
    }

    document.getElementById('invite-link').value = data.invite_link;
    document.getElementById('invite-result').classList.remove('hidden');
}

function copyInviteLink() {
    const input = document.getElementById('invite-link');
    input.select();
    navigator.clipboard.writeText(input.value).then(() => {
        showToast('Invite link copied to clipboard!');
    }).catch(() => {
        document.execCommand('copy');
        showToast('Invite link copied!');
    });
}
