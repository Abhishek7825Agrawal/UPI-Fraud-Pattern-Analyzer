const API = window.location.origin;
let allAlerts = [], graphInst = null, miniGraphInst = null, riskChart = null;

// Inject Auth headers into all API requests
const originalFetch = window.fetch;
window.fetch = async function() {
    let [resource, config] = arguments;
    if (typeof resource === 'string' && resource.startsWith(API)) {
        config = config || {};
        config.headers = { ...config.headers, ...Auth.getAuthHeaders() };
    }
    return originalFetch(resource, config);
};

// ── Mobile Sidebar: Close on nav click ────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.nav-item').forEach(el => {
    el.addEventListener('click', () => {
      if (window.innerWidth <= 1024) {
        const sidebar = document.getElementById('sidebar');
        const overlay = document.getElementById('sidebarOverlay');
        sidebar.classList.remove('open');
        overlay.classList.remove('active');
        document.body.classList.remove('sidebar-open');
      }
    });
  });
});

// ── Clock ─────────────────────────────────────────────────────────────────
function updateClock() {
  document.getElementById('clock').textContent = new Date().toLocaleTimeString('en-IN');
}
setInterval(updateClock, 1000); updateClock();

// ── Background Canvas ─────────────────────────────────────────────────────
(function initBg() {
  const c = document.getElementById('bgCanvas');
  const ctx = c.getContext('2d');
  function resize() { c.width = innerWidth; c.height = innerHeight; }
  resize(); window.addEventListener('resize', resize);
  const dots = Array.from({length: 60}, () => ({
    x: Math.random()*innerWidth, y: Math.random()*innerHeight,
    vx: (Math.random()-.5)*.3, vy: (Math.random()-.5)*.3, r: Math.random()*1.5+.5
  }));
  function draw() {
    ctx.clearRect(0,0,c.width,c.height);
    dots.forEach(d => {
      d.x += d.vx; d.y += d.vy;
      if(d.x<0||d.x>c.width) d.vx*=-1;
      if(d.y<0||d.y>c.height) d.vy*=-1;
      ctx.beginPath(); ctx.arc(d.x,d.y,d.r,0,Math.PI*2);
      ctx.fillStyle='rgba(59,130,246,0.4)'; ctx.fill();
    });
    dots.forEach((a,i) => dots.slice(i+1).forEach(b => {
      const dist = Math.hypot(a.x-b.x,a.y-b.y);
      if(dist<120){
        ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y);
        ctx.strokeStyle=`rgba(59,130,246,${.12*(1-dist/120)})`; ctx.lineWidth=.5; ctx.stroke();
      }
    }));
    requestAnimationFrame(draw);
  }
  draw();
})();

// ── Navigation ────────────────────────────────────────────────────────────
const pageTitles = {
  dashboard: ['Operations Dashboard','Real-time anomaly detection & forensic analysis'],
  alerts:    ['Fraud Alerts Register','All flagged transactions with detailed forensic flags'],
  graph:     ['Link Analysis Graph','Transaction network — mule accounts highlighted in red'],
  heatmap:   ['Fraud Activity Heatmap','Time-of-day × day-of-week fraud density matrix'],
  mules:     ['Mule Account Registry','Receivers with suspiciously high unique sender counts'],
  cases:     ['Investigation Case Files','Create and manage active fraud investigation cases'],
  suspects:  ['Suspect Profiles','Top flagged senders with forensic risk breakdown'],
  geomap:    ['Geo Crime Map','India fraud transaction heatmap by city'],
  fir:       ['FIR Generator','Auto-generate court-ready First Information Reports'],
  batch:     ['Batch Upload','Upload multiple bank/UPI statements at once'],
};

document.querySelectorAll('.nav-item').forEach(el => {
  el.addEventListener('click', e => {
    e.preventDefault();
    switchPage(el.dataset.page);
  });
});

function switchPage(id) {
  document.querySelectorAll('.nav-item').forEach(n => n.classList.toggle('active', n.dataset.page===id));
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  const pg = document.getElementById('page-'+id);
  if(pg) pg.classList.add('active');
  const [title, sub] = pageTitles[id] || ['Dashboard',''];
  document.getElementById('pageTitle').textContent = title;
  document.getElementById('pageSub').textContent = sub;
  if(id==='graph' && allAlerts.length) loadGraph();
  if(id==='heatmap' && allAlerts.length) loadHeatmap();
  if(id==='mules' && allAlerts.length) loadMules();
  if(id==='cases') loadCases();
  if(id==='suspects' && allAlerts.length) loadSuspects();
  if(id==='geomap') loadGeoMap();
  if(id==='fir') {} // manual refresh
}

// ── Toast ─────────────────────────────────────────────────────────────────
function toast(msg, type='info') {
  const t = document.getElementById('toast');
  t.textContent = msg; t.className = `toast show ${type}`;
  setTimeout(() => t.className='toast', 3200);
}

// ── Status ────────────────────────────────────────────────────────────────
function setStatus(state, msg) {
  const dot = document.getElementById('statusDot');
  const txt = document.getElementById('statusText');
  dot.className = 'status-dot '+state;
  txt.textContent = msg;
}

// ── Overlay ───────────────────────────────────────────────────────────────
const steps = ['os1','os2','os3','os4','os5'];
function showOverlay(title) {
  document.getElementById('overlayTitle').textContent = title;
  steps.forEach(s => { const e=document.getElementById(s); e.className='ostep'; });
  document.getElementById('overlay').classList.remove('hidden');
}
function tickStep(i) {
  if(i>0) { const prev=document.getElementById(steps[i-1]); prev.className='ostep done'; }
  if(i<steps.length) { const cur=document.getElementById(steps[i]); cur.className='ostep active'; }
}
function hideOverlay() {
  steps.forEach(s => { document.getElementById(s).className='ostep done'; });
  setTimeout(() => document.getElementById('overlay').classList.add('hidden'), 600);
}

// ── Simulate ──────────────────────────────────────────────────────────────
document.getElementById('btnSimulate').addEventListener('click', async () => {
  const n = document.getElementById('simCount').value || 5000;
  setStatus('running','Simulating…');
  showOverlay('Generating Synthetic Transactions…');
  tickStep(0);
  try {
    const r = await fetch(`${API}/simulate?num_records=${n}`, {
      method: 'POST',
      headers: Auth.getAuthHeaders()  // BUG FIX: simulate requires auth
    });
    const d = await r.json();
    hideOverlay();
    setStatus('done', d.message);
    toast(d.message,'success');
  } catch(e) {
    hideOverlay(); setStatus('error','Simulation failed');
    toast('Error: Is the backend running on port 8000?','error');
  }
});

// ── Analyze ───────────────────────────────────────────────────────────────
document.getElementById('btnAnalyze').addEventListener('click', async () => {
  setStatus('running','Analyzing…');
  showOverlay('Running Full Analysis Pipeline');
  const delays = [0,1200,2400,3600,4600];
  delays.forEach((d,i) => setTimeout(() => tickStep(i), d));
  try {
    const r = await fetch(`${API}/analyze`, { headers: Auth.getAuthHeaders() });
    const data = await r.json();
    if(data.status === 'success') {
      const s = data.stats;
      animateNum('kpiTotal', s.total_transactions);
      animateNum('kpiFlagged', s.flagged_transactions);
      animateNum('kpiHigh', s.high_alerts);
      animateNum('kpiCritical', s.critical_alerts);
      document.getElementById('alertPill').textContent = s.critical_alerts + s.high_alerts;
      hideOverlay();
      setStatus('done','Analysis complete');
      toast(`Analysis done — ${s.flagged_transactions} flagged transactions found`,'success');
      await loadAlerts();
      loadRiskChart();
      loadTopAlerts();
      loadTimeline();
      loadMiniGraph();
    }
  } catch(e) {
    hideOverlay(); setStatus('error','Analysis failed');
    toast('Analysis error: '+e.message,'error');
  }
});

// ── Animate Number ────────────────────────────────────────────────────────
function animateNum(id, target) {
  const el = document.getElementById(id);
  let cur = 0, step = Math.ceil(target/40);
  const iv = setInterval(() => {
    cur = Math.min(cur+step, target);
    el.textContent = cur.toLocaleString('en-IN');
    if(cur>=target) clearInterval(iv);
  }, 30);
}

// ── File Upload (CSV + PDF + Excel) ──────────────────────────────────────
// State kept so password modal can re-upload the same file
let _pendingPdfFile  = null;
let _pendingPdfName  = '';

document.getElementById('csvUpload').addEventListener('change', async e => {
  const file = e.target.files[0]; if(!file) return;
  e.target.value = '';  // reset early so same file can be re-selected
  await _doUpload(file);
});

async function _doUpload(file, pdfPassword) {
  const isPdf   = file.name.toLowerCase().endsWith('.pdf');
  const isExcel = file.name.toLowerCase().endsWith('.xlsx') || file.name.toLowerCase().endsWith('.xls');
  const fd = new FormData();
  fd.append('file', file);
  if (pdfPassword) fd.append('pdf_password', pdfPassword);

  if(isPdf || isExcel) {
    const fileType = isPdf ? 'PDF' : 'Excel';
    setStatus('running', `Parsing ${fileType} statement…`);
    showOverlay(`Reading Bank Statement ${fileType}`);
    document.getElementById('overlayTitle').textContent = `🏦 Parsing Bank Statement ${fileType}…`;
    document.getElementById('os1').textContent = '⧖ Detecting Bank Format';
    document.getElementById('os2').textContent = '⧖ Extracting Transaction Tables';
    document.getElementById('os3').textContent = '⧖ Parsing Dates & Amounts';
    document.getElementById('os4').textContent = '⧖ Mapping UPI Participants';
    document.getElementById('os5').textContent = '⧖ Saving to Analysis Engine';

    // Live elapsed-time counter — shows seconds ticking so user knows it's working
    let elapsed = 0;
    const timer = setInterval(() => {
      elapsed++;
      document.getElementById('overlayTitle').innerHTML =
        `🏦 Parsing Bank Statement ${fileType}… <span style="font-size:12px;opacity:0.6">${elapsed}s</span>`;
      setStatus('running', `Processing ${fileType}… ${elapsed}s elapsed`);
    }, 1000);

    tickStep(0);
    setTimeout(() => tickStep(1), 800);
    setTimeout(() => tickStep(2), 1600);
    setTimeout(() => tickStep(3), 2400);
    setTimeout(() => {
      tickStep(4);
      // After all steps, update last label to indicate backend is crunching
      document.getElementById('os5').textContent = '⟳ Backend is parsing tables… please wait';
    }, 3200);

    try {
      console.log(`📤 Starting ${fileType} upload to:`, `${API}/upload`);
      const r = await fetch(`${API}/upload`, {
        method: 'POST',
        body: fd,
        headers: Auth.getAuthHeaders()
      });
      
      clearInterval(timer);
      console.log("📥 Server responded with status:", r.status);
      
      let d;
      try { d = await r.json(); } catch(_) { d = {}; }
      
      hideOverlay(); // Ensure overlay is hidden immediately after response

      if (r.status === 423 && d.encrypted) {
        _pendingPdfFile = file;
        _pendingPdfName = file.name;
        _openPdfPasswordModal(d.reason === 'WRONG_PASSWORD');
        return;
      }

      if(r.ok) {
        if(d.summary) {
          const s = d.summary;
          setStatus('done', `✅ ${s.bank_detected} · ${s.total_rows} txns extracted`);
          toast(
            `🏦 ${s.bank_detected} Statement parsed! ` +
            `${s.total_rows} transactions · ` +
            `↑${s.debit_count} debits · ↓${s.credit_count} credits`,
            'success'
          );
          if(d.summary.warnings && d.summary.warnings.length) {
            d.summary.warnings.forEach(w => toast('⚠️ ' + w, 'info'));
          }
        } else {
          setStatus('done', d.message || 'Upload successful');
          toast(d.message || 'Upload successful', 'success');
        }
        setTimeout(() => toast('✅ File uploaded! Click "Analyze" to run fraud detection.', 'info'), 1500);
      } else {
        // Show detailed error from server (422 = parse error, 400 = bad format)
        const errMsg = d.detail || 'Upload failed — check your file format';
        console.error("❌ Upload error response:", d);
        setStatus('error', `Upload failed (${r.status})`);
        // Show full error detail — these are often helpful column-mismatch messages
        toast('❌ ' + errMsg, 'error');
        if (r.status === 422) {
          // Show a second toast after 2s with a helpful tip
          setTimeout(() => toast(
            '💡 Tip: Make sure your Excel/PDF has Date and Amount/Debit/Credit columns visible.',
            'info'
          ), 2200);
        }
      }
    } catch(err) {
      console.error("❌ Network or Fetch error:", err);
      clearInterval(timer);
      hideOverlay();
      setStatus('error', 'Cannot reach backend');
      toast('❌ Upload failed — check browser console for details', 'error');
    }
    _resetOverlayLabels();

  } else {
    // ── CSV path ──
    setStatus('running', 'Uploading CSV…');
    showOverlay('Uploading CSV File');
    tickStep(0);
    try {
      const r = await fetch(`${API}/upload`, {
        method: 'POST',
        body: fd,
        headers: Auth.getAuthHeaders()  // BUG FIX: pass auth token
      });
      let d;
      try { d = await r.json(); } catch(_) { d = {}; }
      hideOverlay();
      if(r.ok) {
        setStatus('done', d.message || 'CSV uploaded');
        toast(d.message || 'CSV uploaded successfully', 'success');
        setTimeout(() => toast('✅ File uploaded! Click "Analyze" to run fraud detection.', 'info'), 1500);
      } else {
        const errMsg = d.detail || 'Upload failed — check CSV columns';
        setStatus('error', errMsg);
        toast('❌ ' + errMsg, 'error');
      }
    } catch(err) {
      hideOverlay();
      setStatus('error', 'Cannot reach backend');
      toast('❌ Upload failed — make sure backend is running on port 8000', 'error');
    }
    // Reset overlay labels now that CSV upload is done
    _resetOverlayLabels();
  }
  // NOTE: overlay labels for PDF are reset INSIDE the PDF block after upload completes
  // (moving them here caused a race condition — labels flipped before PDF response arrived)
}

// Helper: restore default overlay labels after any upload
function _resetOverlayLabels() {
  document.getElementById('os1').textContent = '⧖ Feature Engineering';
  document.getElementById('os2').textContent = '⧖ 9-Rule Forensic Engine';
  document.getElementById('os3').textContent = '⧖ ML Anomaly Detection';
  document.getElementById('os4').textContent = '⧖ Graph Link Analysis';
  document.getElementById('os5').textContent = '⧖ Risk Score Fusion';
}

// ── PDF Password Modal ───────────────────────────────────────────────────
function _openPdfPasswordModal(isWrongPassword) {
  const overlay = document.getElementById('pdfPasswordOverlay');
  const modal   = document.getElementById('pdfPasswordModal');
  const sub     = document.getElementById('pdfPwSubText');
  const errEl   = document.getElementById('pdfPwError');
  const inp     = document.getElementById('pdfPasswordInput');

  document.getElementById('pdfPwFilename').textContent = '📄 ' + (_pendingPdfName || 'statement.pdf');
  inp.value = '';

  if (isWrongPassword) {
    sub.textContent = 'Incorrect password. Please try again with the correct PDF password.';
    errEl.classList.remove('hidden');
    // Shake animation for wrong password
    modal.classList.remove('shake');
    void modal.offsetWidth;  // trigger reflow
    modal.classList.add('shake');
  } else {
    sub.textContent = 'This PDF is password-protected. Enter the password to unlock and analyze it.';
    errEl.classList.add('hidden');
  }

  overlay.classList.remove('hidden');
  setTimeout(() => inp.focus(), 150);
}

function closePdfPasswordModal() {
  document.getElementById('pdfPasswordOverlay').classList.add('hidden');
  document.getElementById('pdfPasswordInput').value = '';
  document.getElementById('pdfPwError').classList.add('hidden');
  setStatus('idle', 'System Idle');
  _pendingPdfFile = null;
  _pendingPdfName = '';
}

function togglePdfPwVisibility() {
  const inp  = document.getElementById('pdfPasswordInput');
  const icon = document.getElementById('pdfEyeIcon');
  if (inp.type === 'password') {
    inp.type = 'text';
    icon.innerHTML = '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/>';
  } else {
    inp.type = 'password';
    icon.innerHTML = '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>';
  }
}

async function submitPdfPassword() {
  const pw  = document.getElementById('pdfPasswordInput').value;
  const btn = document.getElementById('pdfPwUnlockBtn');
  if (!pw) {
    document.getElementById('pdfPasswordInput').focus();
    return;
  }
  if (!_pendingPdfFile) { closePdfPasswordModal(); return; }

  btn.disabled = true;
  btn.innerHTML = '⏳ Unlocking…';

  // Close modal and re-trigger upload with password
  document.getElementById('pdfPasswordOverlay').classList.add('hidden');
  await _doUpload(_pendingPdfFile, pw);

  btn.disabled = false;
  btn.innerHTML = '🔓 Unlock & Analyze';
}


// ── Load Alerts ───────────────────────────────────────────────────────────
async function loadAlerts(level='ALL') {
  try {
    const url = level==='ALL' ? `${API}/alerts` : `${API}/alerts?risk_level=${level}`;
    const r = await fetch(url);
    const d = await r.json();
    allAlerts = d.alerts;
    document.getElementById('alertCount').textContent = `${d.count} alerts`;
    renderAlertsTable(allAlerts);
  } catch(e) { console.error('loadAlerts',e); }
}

function renderAlertsTable(data) {
  const tbody = document.getElementById('alertsBody');
  if(!data || !data.length) {
    tbody.innerHTML='<tr><td colspan="9" class="tbl-empty">No alerts found</td></tr>'; return;
  }
  tbody.innerHTML = data.map(a => {
    const flags = (a.explanation||[]).join(' | ');
    const icons = [
      a.is_night ? '🌙' : '',
      a.is_round ? '🔢' : '',
      a.is_impossible_travel ? '🌍' : '',
      (a.unique_devices_24h||0) >= 3 ? '📱' : '',
    ].filter(Boolean).join('');
    // BUG FIX: guard against null/string amounts & missing fields
    const amt   = parseFloat(a.amount) || 0;
    const score = parseFloat(a.risk_score) || 0;
    const level = a.risk_level || 'LOW';
    const txnId = (a.transaction_id || '').toString();
    const senderId   = (a.sender_id   || '').toString();
    const receiverId = (a.receiver_id || '').toString();
    const ts = (a.timestamp || '').toString();
    const barColor = level==='CRITICAL'?'var(--red)':level==='HIGH'?'var(--orange)':'var(--yellow)';
    return `<tr>
      <td class="mono">${txnId.substring(0,10)}…</td>
      <td class="mono" style="font-size:10px;color:var(--muted)">${ts}</td>
      <td>${senderId.split('@')[0]}</td>
      <td>${receiverId.split('@')[0]}</td>
      <td style="font-weight:700">₹${amt.toLocaleString('en-IN',{minimumFractionDigits:2})}</td>
      <td>
        <div style="display:flex;align-items:center;gap:6px">
          <div style="width:50px;background:rgba(255,255,255,.06);border-radius:3px;height:4px">
            <div style="width:${Math.min(score,100)}%;background:${barColor};height:4px;border-radius:3px"></div>
          </div>
          <span style="font-weight:700;font-size:12px">${score.toFixed(1)}</span>
        </div>
      </td>
      <td><span class="badge ${level}">${level}</span></td>
      <td><span class="flag-text" title="${flags}">${icons} ${flags||'—'}</span></td>
      <td><button class="action-btn" onclick="openCaseFromAlert('${txnId}','${senderId}','${level}')">+ Case</button></td>
    </tr>`;
  }).join('');
}

// ── Filter tabs ───────────────────────────────────────────────────────────
document.querySelectorAll('.ftab').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.ftab').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    loadAlerts(btn.dataset.level);
  });
});

function searchAlerts() {
  const q = document.getElementById('alertSearch').value.toLowerCase();
  if(!q) { renderAlertsTable(allAlerts); return; }
  renderAlertsTable(allAlerts.filter(a =>
    a.transaction_id.toLowerCase().includes(q) ||
    a.sender_id.toLowerCase().includes(q) ||
    a.receiver_id.toLowerCase().includes(q)
  ));
}

// ── Risk Chart ────────────────────────────────────────────────────────────
async function loadRiskChart() {
  try {
    const r = await fetch(`${API}/risk-distribution`);
    const d = await r.json();
    const dist = d.distribution;
    const labels = Object.keys(dist);
    const values = Object.values(dist);
    const colors = labels.map(l => l==='CRITICAL'?'rgba(239,68,68,.8)':l==='HIGH'?'rgba(249,115,22,.8)':l==='MEDIUM'?'rgba(245,158,11,.8)':'rgba(100,116,139,.5)');
    if(riskChart) riskChart.destroy();
    const ctx = document.getElementById('riskChart').getContext('2d');
    riskChart = new Chart(ctx, {
      type: 'doughnut',
      data: { labels, datasets: [{ data: values, backgroundColor: colors, borderWidth: 0, hoverOffset: 8 }] },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: '65%',
        plugins: {
          legend: { position:'right', labels:{ color:'#94a3b8', font:{size:11}, boxWidth:12 } },
          tooltip: { callbacks: { label: ctx => ` ${ctx.label}: ${ctx.raw} transactions` } }
        }
      }
    });
  } catch(e) { console.error('chart',e); }
}

// ── Top Alerts ────────────────────────────────────────────────────────────
function loadTopAlerts() {
  const top = allAlerts.filter(a=>a.risk_level==='CRITICAL').slice(0,5);
  const el = document.getElementById('topAlerts');
  if(!top.length) { el.innerHTML='<div class="empty-msg">No critical alerts</div>'; return; }
  el.innerHTML = top.map(a => {
    // BUG FIX: guard against null fields
    const txnId = (a.transaction_id||'').toString();
    const sender = (a.sender_id||'').toString();
    const receiver = (a.receiver_id||'').toString();
    const score = parseFloat(a.risk_score)||0;
    const level = a.risk_level||'CRITICAL';
    return `
    <div class="ta-item">
      <span class="ta-badge ${level}">${level}</span>
      <div class="ta-info">
        <div class="ta-id">${txnId.substring(0,12)}…</div>
        <div class="ta-desc">${sender.split('@')[0]} → ${receiver.split('@')[0]}</div>
      </div>
      <div class="ta-score">${score.toFixed(1)}</div>
    </div>`;
  }).join('');
}

// ── Timeline ──────────────────────────────────────────────────────────────
function loadTimeline() {
  const el = document.getElementById('timeline');
  const items = allAlerts.slice(0,20);
  if(!items.length) { el.innerHTML='<div class="empty-msg">No events</div>'; return; }
  el.innerHTML = items.map(a => {
    // BUG FIX: safe split/parse for timestamp and amount
    const ts = (a.timestamp||'').toString();
    const timePart = ts.includes(' ') ? ts.split(' ')[1] : ts;
    const amt = parseFloat(a.amount)||0;
    const sender = (a.sender_id||'').toString();
    const receiver = (a.receiver_id||'').toString();
    const level = a.risk_level||'LOW';
    return `
    <div class="tl-item">
      <div class="tl-dot ${level}"></div>
      <div class="tl-time">${timePart}</div>
      <div class="tl-text">${sender.split('@')[0]} → ${receiver.split('@')[0]} · ₹${amt.toLocaleString('en-IN')}</div>
    </div>`;
  }).join('');
}

// ── Mini Graph ────────────────────────────────────────────────────────────
async function loadMiniGraph() {
  try {
    const r = await fetch(`${API}/graph-data`);
    const d = await r.json();
    const el = document.getElementById('miniGraph');
    el.innerHTML='';
    miniGraphInst = ForceGraph()(el)
      .width(el.clientWidth).height(el.clientHeight)
      .backgroundColor('transparent')
      .nodeId('id').nodeLabel('label')
      .nodeColor(n => n.isMule?'#ef4444':'#3b82f6')
      .nodeVal(n => n.val)
      .linkColor(()=>'rgba(100,116,139,0.4)')
      .linkDirectionalArrowLength(3)
      .linkDirectionalArrowRelPos(1)
      .graphData(d);
  } catch(e) { console.error('miniGraph',e); }
}

// ── Full Graph (with date filter) ────────────────────────────────────────
async function loadGraph() {
  try {
    const from = document.getElementById('graphFrom')?.value || '';
    const to   = document.getElementById('graphTo')?.value   || '';
    let url = `${API}/graph-data`;
    const params = [];
    if(from) params.push(`from_date=${from}`);
    if(to)   params.push(`to_date=${to}`);
    if(params.length) url += '?' + params.join('&');
    const r = await fetch(url);
    const d = await r.json();
    document.getElementById('gNodes').textContent = d.nodes.length;
    document.getElementById('gEdges').textContent = d.links.length;
    document.getElementById('gMules').textContent = d.nodes.filter(n=>n.isMule).length;
    const el = document.getElementById('graphContainer');
    el.innerHTML='';
    graphInst = ForceGraph()(el)
      .width(el.clientWidth).height(el.clientHeight)
      .backgroundColor('#000000')
      .nodeId('id').nodeLabel(n => `${n.label}\nIn-degree: ${n.in_degree}`)
      .nodeColor(n => n.isMule?'#ef4444':'#3b82f6')
      .nodeVal(n => n.val)
      .linkColor(()=>'rgba(100,116,139,0.5)')
      .linkWidth(l => Math.min(l.amount/5000,3)+0.5)
      .linkDirectionalArrowLength(4)
      .linkDirectionalArrowRelPos(1)
      .onNodeClick(n => showNodeInfo(n, d))
      .graphData(d);
  } catch(e) { console.error('graph',e); }
}

function showNodeInfo(node, graphData) {
  const inLinks  = graphData.links.filter(l=>(l.target===node.id||l.target?.id===node.id));
  const outLinks = graphData.links.filter(l=>(l.source===node.id||l.source?.id===node.id));
  document.getElementById('nodeInfo').innerHTML = `
    <div class="node-field"><span class="node-key">UPI ID</span><span class="node-val mono" style="font-size:12px">${node.id}</span></div>
    <div class="node-field"><span class="node-key">Type</span><span class="node-val" style="color:${node.isMule?'var(--red)':'var(--blue)'}">${node.isMule?'⚠ Suspected Mule':'Normal Node'}</span></div>
    <div class="node-field"><span class="node-key">In-degree (senders)</span><span class="node-val">${node.in_degree}</span></div>
    <div class="node-field"><span class="node-key">Incoming Transactions</span><span class="node-val">${inLinks.length}</span></div>
    <div class="node-field"><span class="node-key">Outgoing Transactions</span><span class="node-val">${outLinks.length}</span></div>
  `;
}

// ── Heatmap ───────────────────────────────────────────────────────────────
window._heatmapCellAlerts = [];
window._heatmapDays = [];
window._heatmapPinnedCell = null;
window._activeInspSlot = null;

function parseTxTimestamp(ts) {
  if (!ts) return null;
  const s = ts.toString().trim();
  const parts = s.split(' ');
  const datePart = parts[0];
  const timePart = parts[1] || '00:00:00';
  
  if (datePart.includes('-')) {
    const subParts = datePart.split('-');
    if (subParts[0].length === 4) {
      // YYYY-MM-DD
      return new Date(s);
    } else if (subParts[2].length === 4) {
      // DD-MM-YYYY
      const day = parseInt(subParts[0], 10);
      const month = parseInt(subParts[1], 10) - 1;
      const year = parseInt(subParts[2], 10);
      const timeSub = timePart.split(':');
      const hour = parseInt(timeSub[0] || '0', 10);
      const min = parseInt(timeSub[1] || '0', 10);
      const sec = parseInt(timeSub[2] || '0', 10);
      return new Date(year, month, day, hour, min, sec);
    }
  } else if (datePart.includes('/')) {
    const subParts = datePart.split('/');
    if (subParts[2].length === 4) {
      // DD/MM/YYYY
      const day = parseInt(subParts[0], 10);
      const month = parseInt(subParts[1], 10) - 1;
      const year = parseInt(subParts[2], 10);
      const timeSub = timePart.split(':');
      const hour = parseInt(timeSub[0] || '0', 10);
      const min = parseInt(timeSub[1] || '0', 10);
      const sec = parseInt(timeSub[2] || '0', 10);
      return new Date(year, month, day, hour, min, sec);
    }
  }
  
  return new Date(s);
}

function formatTimeSlot(hour) {
  const next = (hour + 1) % 24;
  const ampm1 = hour >= 12 ? 'PM' : 'AM';
  const ampm2 = next >= 12 ? 'PM' : 'AM';
  const h1 = hour % 12 || 12;
  const h2 = next % 12 || 12;
  const h1Str = h1 < 10 ? '0' + h1 : h1;
  const h2Str = h2 < 10 ? '0' + h2 : h2;
  return `${h1Str}:00 ${ampm1} - ${h2Str}:00 ${ampm2}`;
}

function inspectHeatmapCell(di, hi, isHover) {
  if (isHover && window._heatmapPinnedCell) {
    return; // Don't overwrite pinned cell details on hover
  }

  const container = document.getElementById('slotInspectorContent');
  if (!container) return;

  const cellAlerts = window._heatmapCellAlerts[di] ? window._heatmapCellAlerts[di][hi] || [] : [];
  const totalAnomalies = cellAlerts.length;
  const totalAmount = cellAlerts.reduce((sum, a) => sum + parseFloat(a.amount || 0), 0);
  
  let maxRiskLevel = 'LOW';
  if (cellAlerts.some(a => a.risk_level === 'CRITICAL')) maxRiskLevel = 'CRITICAL';
  else if (cellAlerts.some(a => a.risk_level === 'HIGH')) maxRiskLevel = 'HIGH';
  else if (cellAlerts.some(a => a.risk_level === 'MEDIUM')) maxRiskLevel = 'MEDIUM';

  // Set visual color code based on danger level
  let badgeClass = 'Clean';
  let badgeColor = 'var(--green)';
  if (totalAnomalies > 0) {
    if (maxRiskLevel === 'CRITICAL') {
      badgeClass = 'CRITICAL';
      badgeColor = 'var(--red)';
    } else if (maxRiskLevel === 'HIGH') {
      badgeClass = 'HIGH';
      badgeColor = 'var(--orange)';
    } else {
      badgeClass = 'MEDIUM';
      badgeColor = 'var(--yellow)';
    }
  }

  // Update the sidebar slotBadge
  const slotBadge = document.getElementById('slotBadge');
  if (slotBadge) {
    slotBadge.textContent = totalAnomalies > 0 ? `${maxRiskLevel} Risk` : 'Clean';
    slotBadge.className = `tag ${badgeClass.toLowerCase()}`;
    slotBadge.style.background = `rgba(${badgeClass === 'CRITICAL' ? '239,68,68' : badgeClass === 'HIGH' ? '249,115,22' : badgeClass === 'MEDIUM' ? '245,158,11' : '16,185,129'}, 0.1)`;
    slotBadge.style.color = badgeColor;
  }

  // Extract distinct calendar dates
  const uniqueDates = [...new Set(cellAlerts.map(a => {
    const dObj = parseTxTimestamp(a.timestamp);
    return dObj ? dObj.toLocaleDateString('en-IN', {day: 'numeric', month: 'short', year: 'numeric'}) : '';
  }).filter(Boolean))];

  let html = `
    <div class="slot-details-wrap">
      <div style="margin-bottom: 4px;">
        <div class="slot-time-title">${formatTimeSlot(hi)}</div>
        <div class="slot-day-subtitle">${window._heatmapDays[di] || ''}</div>
      </div>
  `;

  if (totalAnomalies === 0) {
    html += `
      <div style="flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; padding: 40px 10px; border: 1px dashed rgba(255,255,255,0.05); border-radius: 8px; background: rgba(255,255,255,0.01);">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="var(--green)" stroke-width="2" style="margin-bottom: 8px; opacity: 0.8;"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
        <div style="font-weight: 700; color: var(--green); font-size: 0.9rem;">Clean Time Slot</div>
        <p style="font-size: 0.75rem; color: var(--text-tertiary); margin-top: 4px; max-width: 200px;">No suspicious transactions detected during this weekday hour.</p>
      </div>
      
      <button class="btn btn-ghost" onclick="viewSlotInInspector('${window._heatmapDays[di]}', ${hi})" style="width: 100%; margin-top: auto; padding: 10px; display: flex; align-items: center; justify-content: center; gap: 8px;">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
        Browse Transactions
      </button>
    </div>`;
    container.innerHTML = html;
    return;
  }

  html += `
      <div class="slot-stats-grid">
        <div class="slot-stat-box">
          <div class="slot-stat-num" style="color: ${badgeColor}">${totalAnomalies}</div>
          <div class="slot-stat-lbl">Anomalies</div>
        </div>
        <div class="slot-stat-box">
          <div class="slot-stat-num" style="color: var(--text-primary)">₹${totalAmount.toLocaleString('en-IN', {maximumFractionDigits: 0})}</div>
          <div class="slot-stat-lbl">Total Flagged</div>
        </div>
      </div>
      
      <div>
        <div class="slot-section-title">Calendar Dates (${uniqueDates.length})</div>
        <div style="display: flex; flex-wrap: wrap; gap: 6px; max-height: 80px; overflow-y: auto; padding-right: 4px;">
          ${uniqueDates.map(d => `<span style="font-size: 10px; font-weight: 600; padding: 4px 8px; background: rgba(59, 130, 246, 0.1); border: 1px solid rgba(59, 130, 246, 0.2); border-radius: 4px; color: var(--primary-color);">${d}</span>`).join('')}
        </div>
      </div>
      
      <div style="flex: 1; display: flex; flex-direction: column; min-height: 0; overflow: hidden; margin-bottom: 12px;">
        <div class="slot-section-title">Anomalous Transactions</div>
        <div class="slot-tx-list">
          ${cellAlerts.map(a => {
            const amt = parseFloat(a.amount) || 0;
            const score = parseFloat(a.risk_score) || 0;
            const aLevel = a.risk_level || 'MEDIUM';
            const txnId = a.transaction_id || '';
            const sender = a.sender_id || '';
            const receiver = a.receiver_id || '';
            const expl = (a.explanation || []).join(', ') || 'Rule Violation';
            const aColor = aLevel === 'CRITICAL' ? 'var(--red)' : aLevel === 'HIGH' ? 'var(--orange)' : 'var(--yellow)';
            
            return `
              <div class="slot-tx-item" style="border-left-color: ${aColor}" onclick="openCaseFromAlert('${txnId}', '${sender}', '${aLevel}')">
                <div class="slot-tx-header">
                  <span class="slot-tx-id">${txnId.substring(0, 10)}…</span>
                  <span class="slot-tx-amount">₹${amt.toLocaleString('en-IN', {maximumFractionDigits: 0})}</span>
                </div>
                <div class="slot-tx-desc" title="${expl}">${expl}</div>
                <div class="slot-tx-details">
                  <span>${sender.split('@')[0]} ➔ ${receiver.split('@')[0]}</span>
                  <span style="font-weight: 700; color: ${aColor}">Score: ${score.toFixed(1)}</span>
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </div>
      
      <button class="btn btn-primary" onclick="viewSlotInInspector('${window._heatmapDays[di]}', ${hi})" style="width: 100%; margin-top: auto; padding: 10px; display: flex; align-items: center; justify-content: center; gap: 8px;">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
        View Slot in Ledger
      </button>
    </div>
  `;
  container.innerHTML = html;
}

function inspectHeatmapCellClick(di, hi) {
  // Remove pinned class from all cells
  document.querySelectorAll('.hm-td').forEach(td => td.classList.remove('pinned'));
  
  if (window._heatmapPinnedCell && window._heatmapPinnedCell.di === di && window._heatmapPinnedCell.hi === hi) {
    // Unpin
    window._heatmapPinnedCell = null;
    inspectHeatmapCell(di, hi, false);
  } else {
    // Pin
    window._heatmapPinnedCell = { di, hi };
    const cellTd = document.querySelector(`.hm-td[data-di="${di}"][data-hi="${hi}"]`);
    if (cellTd) {
      cellTd.classList.add('pinned');
    }
    inspectHeatmapCell(di, hi, false);
  }
}

function viewSlotInInspector(dayName, hour) {
  const di = window._heatmapDays.indexOf(dayName);
  window._activeInspSlot = { di, hi: hour };
  openInspectorModal('SLOT');
}

async function loadHeatmap() {
  try {
    const r = await fetch(`${API}/heatmap-data`);
    const d = await r.json();
    const {matrix,days} = d;
    const maxVal = Math.max(...matrix.flatMap(r=>r), 1);
    const hours  = Array.from({length:24},(_,i)=>`${i}h`);
    
    // Group all alerts client-side
    const cellAlerts = Array.from({length: 7}, () => Array.from({length: 24}, () => []));
    allAlerts.forEach(alert => {
      const dateObj = parseTxTimestamp(alert.timestamp);
      if (dateObj) {
        const day = dateObj.getDay();
        const di = day === 0 ? 6 : day - 1;
        const hi = dateObj.getHours();
        cellAlerts[di][hi].push(alert);
      }
    });
    window._heatmapCellAlerts = cellAlerts;
    window._heatmapDays = days;

    let html = '<table class="hm-table"><thead><tr><th class="hm-th" style="width: 70px;">Day \\ Hour</th>';
    hours.forEach(h => html+=`<th class="hm-th">${h}</th>`);
    html+='</tr></thead><tbody>';
    
    let maxDi = 0, maxHi = 0, maxCount = -1;
    
    days.forEach((day,di)=>{
      html+=`<tr><td class="hm-day">${day}</td>`;
      matrix[di].forEach((v, hi)=>{
        const pct = v/maxVal;
        const red=Math.round(6+pct*233), g=Math.round(12+pct*30), b=Math.round(26+pct*18);
        const alpha = v===0?0.05:0.2+pct*0.8;
        
        // Find highest density cell
        if (v > maxCount) {
          maxCount = v;
          maxDi = di;
          maxHi = hi;
        }
        
        html+=`<td class="hm-td" 
                   data-di="${di}" 
                   data-hi="${hi}" 
                   title="${v} alerts" 
                   onclick="inspectHeatmapCellClick(${di}, ${hi})" 
                   onmouseenter="inspectHeatmapCell(${di}, ${hi}, true)" 
                   style="background:rgba(${red},${g},${b},${alpha});color:${v>0?'#fff':'transparent'}">${v||''}</td>`;
      });
      html+='</tr>';
    });
    html+='</tbody></table>';
    document.getElementById('heatmapWrap').innerHTML=html;
    
    // Automatically inspect the cell containing the highest alert density
    if (maxCount > 0) {
      inspectHeatmapCell(maxDi, maxHi, false);
      setTimeout(() => {
        const cellTd = document.querySelector(`.hm-td[data-di="${maxDi}"][data-hi="${maxHi}"]`);
        if (cellTd) {
          cellTd.classList.add('pinned');
          window._heatmapPinnedCell = { di: maxDi, hi: maxHi };
        }
      }, 50);
    } else {
      // Default to Monday 12:00 PM if no alerts
      inspectHeatmapCell(0, 12, false);
    }
  } catch(e) { console.error('heatmap',e); }
}

// ── Mule Accounts ─────────────────────────────────────────────────────────
async function loadMules() {
  try {
    const r = await fetch(`${API}/mule-accounts`);
    const d = await r.json();
    const tbody = document.getElementById('mulesBody');
    if(!d.mule_accounts.length){tbody.innerHTML='<tr><td colspan="6" class="tbl-empty">No mule accounts detected</td></tr>';return;}
    const maxSenders = Math.max(...d.mule_accounts.map(m=>m.unique_senders),1);
    tbody.innerHTML = d.mule_accounts.map((m,i)=>{
      const score = Math.round((m.unique_senders/maxSenders)*100);
      return `<tr>
        <td style="color:var(--muted);font-weight:700">#${i+1}</td>
        <td class="mono" style="color:var(--red)">${m.receiver_id}</td>
        <td style="font-weight:700;color:var(--orange)">${m.unique_senders}</td>
        <td>₹${m.total_received.toLocaleString('en-IN',{maximumFractionDigits:0})}</td>
        <td>${m.num_transactions}</td>
        <td>
          <div style="display:flex;align-items:center;gap:8px">
            <div class="threat-bar-wrap"><div class="threat-bar" style="width:${score}%"></div></div>
            <span style="font-weight:700;font-size:12px">${score}</span>
          </div>
        </td>
      </tr>`;
    }).join('');
  } catch(e) { console.error('mules',e); }
}

// ── Cases ─────────────────────────────────────────────────────────────────
async function loadCases() {
  try {
    const r = await fetch(`${API}/cases`);
    const d = await r.json();
    const el = document.getElementById('casesList');
    document.getElementById('caseCount').textContent = `${d.cases.length} cases`;
    document.getElementById('casePill').textContent = d.cases.filter(c=>c.status==='OPEN').length || '';
    if(!d.cases.length){el.innerHTML='<div class="empty-msg">No cases filed yet</div>';return;}
    el.innerHTML = d.cases.reverse().map(c=>`
      <div class="case-item">
        <div class="case-item-hd">
          <div>
            <div class="case-title">${c.title}</div>
            <div class="case-id">${c.case_id} · ${new Date(c.created_at).toLocaleDateString('en-IN')}</div>
          </div>
          <span class="badge ${c.severity}">${c.severity}</span>
        </div>
        <div class="case-desc">${c.description}</div>
        <div class="case-ft">
          <span class="case-status ${c.status}">${c.status}</span>
          <div class="case-actions">
            ${c.status==='OPEN'?`<button class="case-btn" onclick="updateCaseStatus('${c.case_id}','REVIEWING')">Review</button>`:''}
            ${c.status==='REVIEWING'?`<button class="case-btn" onclick="updateCaseStatus('${c.case_id}','CLOSED')">Close</button>`:''}
            <button class="case-btn del" onclick="deleteCase('${c.case_id}')">Delete</button>
          </div>
        </div>
        ${c.notes.length?`<div class="case-notes">${c.notes.map(n=>`<div class="case-note"><span class="case-note-time">${new Date(n.timestamp).toLocaleString('en-IN')}</span> ${n.text}</div>`).join('')}</div>`:''}
      </div>`).join('');
  } catch(e) { console.error('cases',e); }
}

async function submitCase() {
  const title    = document.getElementById('caseTitle').value.trim();
  const desc     = document.getElementById('caseDesc').value.trim();
  const severity = document.getElementById('caseSeverity').value;
  if(!title){toast('Please enter a case title','error');return;}
  try {
    // BUG FIX: backend /cases requires auth token
    const r = await fetch(`${API}/cases`,{
      method:'POST',
      headers:{'Content-Type':'application/json', ...Auth.getAuthHeaders()},
      body:JSON.stringify({title,description:desc,severity,linked_txns:[]})
    });
    if(!r.ok){const e=await r.json().catch(()=>({})); toast('Error: '+(e.detail||'Could not create case'),'error'); return;}
    document.getElementById('caseTitle').value='';
    document.getElementById('caseDesc').value='';
    toast('Case created successfully','success');
    loadCases();
  } catch(e){toast('Error creating case: '+e.message,'error');}
}

async function updateCaseStatus(id, status) {
  // BUG FIX: add auth headers
  await fetch(`${API}/cases/${id}`,{
    method:'PUT',
    headers:{'Content-Type':'application/json', ...Auth.getAuthHeaders()},
    body:JSON.stringify({status})
  });
  loadCases();
}

async function deleteCase(id) {
  if(!confirm('Delete this case? This cannot be undone.')) return;
  // BUG FIX: add auth headers
  await fetch(`${API}/cases/${id}`,{method:'DELETE', headers:Auth.getAuthHeaders()});
  toast('Case deleted','info'); loadCases();
}

function openCaseFromAlert(txnId, senderId, level) {
  switchPage('cases');
  document.getElementById('caseTitle').value = `Fraud Alert — ${senderId.split('@')[0]}`;
  document.getElementById('caseDesc').value  = `Auto-linked from alert ${txnId}. Severity: ${level}.`;
  document.getElementById('caseSeverity').value = level==='CRITICAL'?'CRITICAL':'HIGH';
  toast('Alert linked to new case form','info');
}

// ── Report Generator ──────────────────────────────────────────────────────
async function generateReport() {
  try {
    toast('Generating PDF report...', 'info');
    const r = await fetch(API + '/report-data');
    const d = await r.json();
    const s = d.stats;
    const now = new Date().toLocaleString('en-IN');
    const { jsPDF } = window.jspdf;
    const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });

    // Dark background
    doc.setFillColor(10, 15, 30);
    doc.rect(0, 0, 297, 210, 'F');

    // Title
    doc.setTextColor(99, 179, 237);
    doc.setFontSize(18);
    doc.setFont('helvetica', 'bold');
    doc.text('A.E.G.I.S - UPI Fraud Investigation Report', 14, 18);

    doc.setTextColor(148, 163, 184);
    doc.setFontSize(8);
    doc.setFont('helvetica', 'normal');
    doc.text('Generated: ' + now + '  |  Investigator Mode  |  Financial Forensics v2.0', 14, 25);

    // Summary stat boxes
    const statItems = [
      { label: 'Total Analyzed', val: s.total_transactions,  c: [59,130,246]  },
      { label: 'Flagged',        val: s.flagged_transactions, c: [245,158,11]  },
      { label: 'Critical',       val: s.critical_alerts,      c: [239,68,68]   },
      { label: 'High Risk',      val: s.high_alerts,          c: [249,115,22]  },
      { label: 'Medium',         val: s.medium_alerts,        c: [100,116,139] },
    ];
    statItems.forEach((st, i) => {
      const x = 14 + i * 54;
      doc.setFillColor(20, 30, 50);
      doc.roundedRect(x, 30, 50, 18, 2, 2, 'F');
      doc.setTextColor(st.c[0], st.c[1], st.c[2]);
      doc.setFontSize(14);
      doc.setFont('helvetica', 'bold');
      doc.text(String(st.val), x + 25, 41, { align: 'center' });
      doc.setTextColor(148, 163, 184);
      doc.setFontSize(7);
      doc.setFont('helvetica', 'normal');
      doc.text(st.label, x + 25, 46, { align: 'center' });
    });

    // Table data
    const rows = d.top_alerts.map((a, i) => [
      i + 1,
      a.transaction_id.substring(0, 14) + '...',
      a.timestamp,
      a.sender_id.split('@')[0],
      a.receiver_id.split('@')[0],
      'Rs.' + a.amount.toLocaleString('en-IN'),
      a.risk_score,
      a.risk_level,
      (a.explanation || []).join('; ').substring(0, 55),
    ]);

    doc.autoTable({
      startY: 54,
      head: [['#','TXN ID','Timestamp','Sender','Receiver','Amount','Score','Level','Flags']],
      body: rows,
      theme: 'grid',
      styles: { fontSize: 6.5, textColor: [203,213,225], fillColor: [15,23,42], lineColor: [30,41,59] },
      headStyles: { fillColor: [30,58,138], textColor: [147,197,253], fontStyle: 'bold' },
      alternateRowStyles: { fillColor: [20,30,50] },
      didParseCell: (data) => {
        if (data.column.index === 7 && data.section === 'body') {
          const v = data.cell.raw;
          if (v === 'CRITICAL')     data.cell.styles.textColor = [239, 68,  68];
          else if (v === 'HIGH')    data.cell.styles.textColor = [249, 115, 22];
          else if (v === 'MEDIUM')  data.cell.styles.textColor = [245, 158, 11];
        }
      },
    });

    // Footer
    const pageH = doc.internal.pageSize.getHeight();
    doc.setTextColor(71, 85, 105);
    doc.setFontSize(7);
    doc.text('CONFIDENTIAL - For internal investigation use only. A.E.G.I.S Financial Forensics v2.0', 14, pageH - 6);

    const fname = 'AEGIS_Fraud_Report_' + new Date().toISOString().slice(0, 10) + '.pdf';
    doc.save(fname);
    toast('PDF saved: ' + fname, 'success');
  } catch(e) {
    console.error(e);
    toast('PDF error: ' + e.message, 'error');
  }
}


// ══ WebSocket Real-time Alerts (with exponential backoff) ══
let _ws = null;
let _wsRetryDelay = 5000;  // Start at 5s, grows up to 30s max
const _WS_MAX_DELAY = 30000;

function initWebSocket() {
  const wsUrl = API.replace('http', 'ws') + '/ws/alerts';
  try {
    _ws = new WebSocket(wsUrl);
    _ws.onopen = () => {
      _wsRetryDelay = 5000;  // Reset backoff on successful connection
      const dot = document.getElementById('wsDot');
      const txt = document.getElementById('wsStatus');
      if(dot) dot.classList.add('connected');
      if(txt) txt.textContent = 'Live Feed Active';
    };
    _ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if(msg.type === 'NEW_ALERTS' && msg.alerts && msg.alerts.length) {
          const a = msg.alerts[0];
          const ticker = document.getElementById('alertTicker');
          const tickerMsg = document.getElementById('tickerMsg');
          if(ticker && tickerMsg) {
            const amt = (parseFloat(a.amount)||0).toLocaleString('en-IN');
            tickerMsg.textContent = 'CRITICAL: ' + (a.sender_id||'').split('@')[0] +
              ' to ' + (a.receiver_id||'').split('@')[0] + ' | Rs.' + amt + ' | Score: ' + a.risk_score;
            ticker.classList.remove('hidden');
            setTimeout(() => ticker.classList.add('hidden'), 7000);
          }
          const pill = document.getElementById('alertPill');
          if(pill) pill.textContent = msg.count;
        }
        if(msg.type === 'ANALYSIS_DONE') {
          toast('Analysis complete — WebSocket sync received', 'success');
        }
      } catch(_) {}
    };
    _ws.onerror = () => {
      const txt = document.getElementById('wsStatus');
      if(txt) txt.textContent = 'Feed Offline';
    };
    _ws.onclose = () => {
      const dot = document.getElementById('wsDot');
      const txt = document.getElementById('wsStatus');
      if(dot) dot.classList.remove('connected');
      if(txt) txt.textContent = 'Reconnecting...';
      // Exponential backoff: double the delay each time, cap at max
      setTimeout(initWebSocket, _wsRetryDelay);
      _wsRetryDelay = Math.min(_wsRetryDelay * 2, _WS_MAX_DELAY);
    };
  } catch(e) { /* WebSocket not available — server may be offline */ }
}
initWebSocket();

// ══ Suspect Profiles ══
async function loadSuspects() {
  try {
    const r = await fetch(`${API}/suspects`);
    const d = await r.json();
    const suspects = d.suspects || [];
    document.getElementById('suspectCount').textContent = suspects.length + ' suspects';
    const pill = document.getElementById('suspectPill');
    if(pill) pill.textContent = suspects.filter(s=>s.risk_level==='CRITICAL').length || '';
    const grid = document.getElementById('suspectGrid');
    if(!suspects.length) { grid.innerHTML='<div class="empty-msg">No suspects found — run analysis first</div>'; return; }
    grid.innerHTML = suspects.map((s,i) => {
      const lc = s.risk_level==='CRITICAL'?'var(--red)':s.risk_level==='HIGH'?'var(--orange)':'var(--yellow)';
      const amt = (s.total_amount||0).toLocaleString('en-IN',{maximumFractionDigits:0});
      return '<div class="suspect-card ' + s.risk_level + '">' +
        '<div class="suspect-hd"><div>' +
          '<div class="suspect-alias">#' + (i+1) + ' ' + s.alias + '</div>' +
          '<div class="suspect-upi">' + s.upi_id + '</div>' +
        '</div><div>' +
          '<div class="suspect-score" style="color:' + lc + '">' + s.max_score + '</div>' +
          '<div class="suspect-score-lbl">RISK SCORE</div>' +
          '<span class="badge ' + s.risk_level + '" style="margin-top:4px;display:block;text-align:center">' + s.risk_level + '</span>' +
        '</div></div>' +
        '<div class="suspect-stats">' +
          '<div class="suspect-stat"><div class="suspect-stat-val">' + s.txn_count + '</div><div class="suspect-stat-lbl">Transactions</div></div>' +
          '<div class="suspect-stat"><div class="suspect-stat-val" style="font-size:11px">Rs.' + amt + '</div><div class="suspect-stat-lbl">Total Sent</div></div>' +
          '<div class="suspect-stat"><div class="suspect-stat-val">' + s.unique_receivers + '</div><div class="suspect-stat-lbl">Receivers</div></div>' +
        '</div>' +
        '<div class="suspect-flags">' +
          (s.top_flags||[]).slice(0,3).map(f=>'<div class="suspect-flag" title="'+f+'">'+f+'</div>').join('') +
        '</div>' +
        '<div class="suspect-actions">' +
          '<button class="case-btn" onclick="openCaseFromAlert(\'SUSPECT\',\'' + s.upi_id + '\',\'' + s.risk_level + '\')">+ Open Case</button>' +
          '<button class="case-btn" style="flex:none;padding:4px 10px" title="Last seen: ' + s.last_seen + '">Last: ' + (s.last_seen||'').split(' ')[0] + '</button>' +
        '</div>' +
      '</div>';
    }).join('');
  } catch(e) { console.error('suspects', e); }
}

// ══ Geo Crime Map (Leaflet) ══
let _geoMap = null;
async function loadGeoMap() {
  try {
    const r = await fetch(`${API}/geo-data`);
    const d = await r.json();
    const points = d.points || [];
    const el = document.getElementById('geoMap');
    if(!el) return;
    if(!_geoMap) {
      _geoMap = L.map('geoMap', { center: [22.5, 80.5], zoom: 5 });
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: 'Map: OpenStreetMap', maxZoom: 12
      }).addTo(_geoMap);
    } else {
      _geoMap.eachLayer(layer => { if(layer instanceof L.CircleMarker) _geoMap.removeLayer(layer); });
    }
    if(!points.length) { toast('No geo data — run analysis first', 'info'); return; }
    const maxCount = Math.max(...points.map(p=>p.fraud_count), 1);
    points.forEach(p => {
      const radius = 10 + (p.fraud_count / maxCount) * 30;
      const pct = Math.min(p.avg_risk / 100, 1);
      const red = Math.round(100 + pct*155);
      const color = 'rgb(' + red + ',50,50)';
      L.circleMarker([p.lat, p.lng], {
        radius, fillColor: color, color: '#fff', weight: 1, opacity: 0.9, fillOpacity: 0.75
      }).bindPopup(
        '<b>' + p.city + '</b><br>Fraud Cases: <b>' + p.fraud_count + '</b><br>' +
        'Amount: <b>Rs.' + (p.total_amount||0).toLocaleString('en-IN',{maximumFractionDigits:0}) + '</b><br>' +
        'Avg Risk: <b>' + p.avg_risk + '</b>'
      ).addTo(_geoMap);
    });
    setTimeout(() => _geoMap.invalidateSize(), 100);
  } catch(e) { console.error('geomap', e); toast('Geo map error: '+e.message, 'error'); }
}

// ══ FIR Generator ══
let _firData = null;
async function loadFIR() {
  const el = document.getElementById('firContent');
  el.innerHTML = '<div class="empty-msg">Loading FIR data...</div>';
  try {
    const r = await fetch(`${API}/fir-data`);
    _firData = await r.json();
    if(_firData.error) { el.innerHTML = '<div class="empty-msg">' + _firData.error + '</div>'; return; }
    const cs = _firData.case_summary || {};
    const sections = _firData.applicable_sections || {};
    const ev = _firData.evidence_summary || {};
    const suspects = _firData.suspect_list || [];
    el.innerHTML = '<div class="fir-doc">' +
      '<div class="fir-header">' +
        '<div class="fir-badge">CONFIDENTIAL - CYBER CRIME CELL</div>' +
        '<h2 style="font-size:20px;font-weight:800;margin:8px 0">FIRST INFORMATION REPORT</h2>' +
        '<div class="fir-number">' + (cs.fir_number||'') + '</div>' +
        '<div style="font-size:11px;color:#94a3b8;margin-top:4px">Generated: ' + new Date(cs.generated_at||'').toLocaleString('en-IN') + '</div>' +
      '</div>' +
      '<div class="fir-section"><div class="fir-section-title">Case Summary</div>' +
        '<div class="fir-grid">' +
          '<div class="fir-field"><div class="fir-label">Station</div><div class="fir-value">' + (cs.station||'') + '</div></div>' +
          '<div class="fir-field"><div class="fir-label">Officer</div><div class="fir-value">' + (cs.reporting_officer||'') + '</div></div>' +
          '<div class="fir-field"><div class="fir-label">Period</div><div class="fir-value">' + (cs.incident_period||'') + '</div></div>' +
          '<div class="fir-field"><div class="fir-label">Flagged Txns</div><div class="fir-value red">' + (cs.total_flagged_txns||0) + '</div></div>' +
          '<div class="fir-field"><div class="fir-label">Critical Alerts</div><div class="fir-value red">' + (cs.critical_alerts||0) + '</div></div>' +
          '<div class="fir-field"><div class="fir-label">Fraud Amount</div><div class="fir-value orange">Rs.' + (cs.total_fraud_amount||0).toLocaleString('en-IN',{maximumFractionDigits:0}) + '</div></div>' +
        '</div>' +
      '</div>' +
      '<div class="fir-section"><div class="fir-section-title">Evidence Summary</div>' +
        '<div class="evidence-grid">' +
          '<div class="ev-box"><div class="ev-val red">' + (ev.total_flagged||0) + '</div><div class="ev-lbl">Flagged Transactions</div></div>' +
          '<div class="ev-box"><div class="ev-val orange">' + (ev.unique_suspects||0) + '</div><div class="ev-lbl">Unique Suspects</div></div>' +
          '<div class="ev-box"><div class="ev-val" style="color:var(--purple)">' + (ev.unique_mules||0) + '</div><div class="ev-lbl">Mule Accounts</div></div>' +
        '</div>' +
      '</div>' +
      '<div class="fir-section"><div class="fir-section-title">Applicable Legal Sections</div>' +
        Object.entries(sections).map(([sec,desc]) =>
          '<div class="section-row"><div class="section-ipc">' + sec + '</div><div class="section-desc">' + desc + '</div></div>'
        ).join('') +
      '</div>' +
      '<div class="fir-section"><div class="fir-section-title">Top Suspects (' + suspects.length + ')</div>' +
        suspects.slice(0,10).map((s,i) =>
          '<div class="section-row" style="margin-bottom:4px;">' +
            '<div class="section-ipc">#' + (i+1) + ' ' + (s.alias||'') + '</div>' +
            '<div class="section-desc">UPI: ' + (s.upi_id||'') + ' | Risk: ' + (s.risk_level||'') + ' (' + (s.max_risk_score||0) + ')' +
              ' | Txns: ' + (s.total_txns||0) + ' | Amount: Rs.' + (s.total_amount_sent||0).toLocaleString('en-IN',{maximumFractionDigits:0}) + '</div>' +
          '</div>'
        ).join('') +
      '</div>' +
    '</div>';
  } catch(e) { el.innerHTML = '<div class="empty-msg">Error: ' + e.message + '. Run analysis first.</div>'; }
}

async function downloadFIR() {
  if(!_firData) { toast('Click Refresh first to load FIR data', 'info'); return; }
  try {
    toast('Generating FIR PDF...', 'info');
    const { jsPDF } = window.jspdf;
    const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
    const cs = _firData.case_summary || {};
    const sections = _firData.applicable_sections || {};
    const suspects = _firData.suspect_list || [];
    doc.setFillColor(10,15,30); doc.rect(0,0,210,297,'F');
    doc.setFillColor(180,20,20); doc.rect(0,0,210,30,'F');
    doc.setTextColor(255,255,255);
    doc.setFontSize(9); doc.setFont('helvetica','bold');
    doc.text('CYBER CRIME CELL - CONFIDENTIAL', 105, 10, {align:'center'});
    doc.setFontSize(16); doc.text('FIRST INFORMATION REPORT', 105, 20, {align:'center'});
    doc.setFontSize(8); doc.setFont('helvetica','normal');
    doc.text(cs.fir_number||'', 105, 27, {align:'center'});
    doc.setTextColor(99,179,237); doc.setFontSize(10); doc.setFont('helvetica','bold');
    doc.text('CASE SUMMARY', 14, 40);
    doc.setTextColor(203,213,225); doc.setFont('helvetica','normal'); doc.setFontSize(8);
    [['Station:',cs.station||''],['Officer:',cs.reporting_officer||''],
     ['Period:',cs.incident_period||''],['Flagged Txns:',String(cs.total_flagged_txns||0)],
     ['Critical Alerts:',String(cs.critical_alerts||0)],
     ['Fraud Amount:','Rs.'+(cs.total_fraud_amount||0).toLocaleString('en-IN')],
     ['Suspects:',String(cs.total_suspects||0)],['Mule Accounts:',String(cs.total_mule_accounts||0)]
    ].forEach(([k,v],i) => {
      doc.setTextColor(100,116,139); doc.text(k,14,48+i*7);
      doc.setTextColor(203,213,225); doc.text(v,70,48+i*7);
    });
    doc.setTextColor(99,179,237); doc.setFontSize(10); doc.setFont('helvetica','bold');
    doc.text('APPLICABLE LEGAL SECTIONS', 14, 108);
    doc.autoTable({
      startY:113,
      head:[['Section','Description']],
      body:Object.entries(sections).map(([k,v])=>[k,v]),
      theme:'grid',
      styles:{fontSize:7.5,textColor:[203,213,225],fillColor:[15,23,42],lineColor:[30,41,59]},
      headStyles:{fillColor:[30,58,138],textColor:[147,197,253],fontStyle:'bold'},
    });
    const y2 = doc.lastAutoTable.finalY + 10;
    doc.setTextColor(99,179,237); doc.setFontSize(10); doc.setFont('helvetica','bold');
    doc.text('TOP SUSPECTS', 14, y2);
    doc.autoTable({
      startY:y2+5,
      head:[['#','UPI ID','Risk','Score','Txns','Amount']],
      body:suspects.slice(0,15).map((s,i)=>[i+1,s.upi_id||'',s.risk_level||'',s.max_risk_score||0,s.total_txns||0,'Rs.'+(s.total_amount_sent||0).toLocaleString('en-IN',{maximumFractionDigits:0})]),
      theme:'grid',
      styles:{fontSize:7,textColor:[203,213,225],fillColor:[15,23,42],lineColor:[30,41,59]},
      headStyles:{fillColor:[30,58,138],textColor:[147,197,253],fontStyle:'bold'},
    });
    const ph = doc.internal.pageSize.getHeight();
    doc.setTextColor(71,85,105); doc.setFontSize(6);
    doc.text('CONFIDENTIAL - For official use only - A.E.G.I.S Cyber Forensics v3.0', 105, ph-6, {align:'center'});
    const fname = 'FIR_' + (cs.fir_number||'AEGIS') + '_' + new Date().toISOString().slice(0,10) + '.pdf';
    doc.save(fname);
    toast('FIR PDF saved: ' + fname, 'success');
  } catch(e) { console.error(e); toast('FIR PDF error: '+e.message, 'error'); }
}

// ══ Batch Upload ══
let _batchFiles = [];
function handleBatchDrop(e) {
  e.preventDefault();
  document.getElementById('batchDropZone').classList.remove('drag-over');
  handleBatchSelect(e.dataTransfer.files);
}
function handleBatchSelect(fileList) {
  const allowed = Array.from(fileList).filter(f => f.name.match(/\.(csv|pdf|xlsx|xls)$/i));
  _batchFiles = [..._batchFiles, ...allowed].slice(0, 10);
  renderBatchFiles();
}
function removeBatchFile(idx) { _batchFiles.splice(idx,1); renderBatchFiles(); }
function renderBatchFiles() {
  const list = document.getElementById('batchFileList');
  const btn  = document.getElementById('btnBatch');
  if(!_batchFiles.length) { list.innerHTML=''; btn.disabled=true; return; }
  btn.disabled = false;
  list.innerHTML = _batchFiles.map((f,i) => {
    const icon = f.name.toLowerCase().endsWith('.pdf') ? 'PDF' : 'CSV';
    const size = f.size < 1024*1024 ? (f.size/1024).toFixed(1)+'KB' : (f.size/1024/1024).toFixed(1)+'MB';
    return '<div class="batch-file-row">' +
      '<span class="batch-file-icon">[' + icon + ']</span>' +
      '<span class="batch-file-name">' + f.name + '</span>' +
      '<span class="batch-file-size">' + size + '</span>' +
      '<button class="batch-file-remove" onclick="removeBatchFile(' + i + ')">x</button>' +
    '</div>';
  }).join('');
}
async function submitBatch() {
  if(!_batchFiles.length) { toast('No files selected', 'error'); return; }
  const btn = document.getElementById('btnBatch');
  btn.disabled = true; btn.textContent = 'Uploading...';
  setStatus('running', 'Uploading ' + _batchFiles.length + ' files...');
  try {
    const fd = new FormData();
    _batchFiles.forEach(f => fd.append('files', f));
    const r = await fetch(`${API}/upload-batch`, { method:'POST', body:fd, headers:Auth.getAuthHeaders() });
    const d = await r.json();
    const el = document.getElementById('batchResults');
    if(r.ok) {
      setStatus('done', d.message||'Batch upload complete');
      toast(d.message, 'success');
      el.innerHTML = '<div class="fir-section" style="margin-bottom:12px;"><div class="fir-section-title">Batch Summary</div>' +
        '<div class="fir-grid">' +
          '<div class="fir-field"><div class="fir-label">Files Processed</div><div class="fir-value">' + d.files_processed + '</div></div>' +
          '<div class="fir-field"><div class="fir-label">Total Rows Merged</div><div class="fir-value" style="color:var(--green)">' + (d.total_rows_merged||0).toLocaleString('en-IN') + '</div></div>' +
        '</div></div>' +
        '<div style="display:flex;flex-direction:column;gap:6px;">' +
        (d.results||[]).map(res =>
          '<div class="batch-result-row ' + res.status + '">' +
            '<span>' + (res.status==='ok'?'OK':'ERR') + '</span>' +
            '<span style="flex:1">' + res.file + '</span>' +
            '<span class="' + (res.status==='ok'?'batch-ok':'batch-err') + '">' + res.status.toUpperCase() + '</span>' +
            (res.rows ? '<span style="color:var(--muted);font-size:11px">' + res.rows + ' rows</span>' : '') +
            (res.bank ? '<span class="badge HIGH">' + res.bank + '</span>' : '') +
            (res.reason ? '<span style="color:var(--red);font-size:10px">' + res.reason + '</span>' : '') +
          '</div>'
        ).join('') + '</div>' +
        '<p class="heatmap-desc" style="margin-top:12px">Data merged. Click Run Analysis to detect fraud patterns.</p>';
      _batchFiles = [];
      document.getElementById('batchFileList').innerHTML = '';
      document.getElementById('batchFileInput').value = '';
      setTimeout(() => toast('Now click Run Analysis to detect fraud patterns', 'info'), 1500);
    } else {
      setStatus('error', d.detail||'Batch upload failed');
      toast('Batch error: ' + (d.detail||'Unknown error'), 'error');
    }
  } catch(err) {
    setStatus('error', 'Cannot reach backend');
    toast('Batch upload failed: ' + err.message, 'error');
  } finally { btn.disabled=false; btn.textContent='Upload and Merge All'; }
}
document.getElementById('batchDropZone')?.addEventListener('dragover', () =>
  document.getElementById('batchDropZone').classList.add('drag-over'));
document.getElementById('batchDropZone')?.addEventListener('dragleave', () =>
  document.getElementById('batchDropZone').classList.remove('drag-over'));

// ══ Transaction Inspector Modal ══
let _inspectorData = [];
let _filteredInspData = [];
let _inspPage = 1;
const _inspLimit = 50;
let _activeInspFilter = 'ALL';

async function openInspectorModal(mode) {
  // Reset search bar
  const searchInp = document.getElementById('inspectorSearch');
  if (searchInp) searchInp.value = '';

  // Show the modal overlay
  const overlay = document.getElementById('txnInspectorOverlay');
  if (overlay) overlay.classList.remove('hidden');

  // Set loading UI
  const tbody = document.getElementById('inspectorBody');
  if (tbody) tbody.innerHTML = '<tr><td colspan="8" class="tbl-empty">⏳ Loading transactions...</td></tr>';
  
  const statsEl = document.getElementById('inspectorStatsText');
  if (statsEl) statsEl.textContent = 'Loading...';

  try {
    const r = await fetch(`${API}/transactions`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    _inspectorData = d.transactions || [];
    _activeInspFilter = mode || 'ALL';

    // Highlight correct filter tab button
    document.querySelectorAll('#inspectorRiskFilters .inf-btn').forEach(btn => {
      btn.classList.remove('active');
      if (btn.dataset.filter === _activeInspFilter) {
        btn.classList.add('active');
      }
    });

    // Update modal subtitles
    let subtitle = "Viewing all parsed bank statement transactions";
    if (_activeInspFilter === 'FLAGGED') {
      subtitle = "Viewing all flagged (suspicious) transactions";
    } else if (_activeInspFilter === 'HIGH') {
      subtitle = "Viewing high-risk anomalies requiring investigation";
    } else if (_activeInspFilter === 'CRITICAL') {
      subtitle = "Viewing critical anomalies requiring immediate action";
    } else if (_activeInspFilter === 'SLOT') {
      const dayStr = window._heatmapDays[window._activeInspSlot.di] || '';
      const hourStr = formatTimeSlot(window._activeInspSlot.hi);
      subtitle = `Viewing transactions for ${dayStr}s during ${hourStr}`;
    }
    const subText = document.getElementById('inspectorSubText');
    if (subText) subText.textContent = subtitle;

    _inspPage = 1;
    filterInspectorData();
  } catch(e) {
    console.error('Inspector fetch error:', e);
    if (tbody) tbody.innerHTML = `<tr><td colspan="8" class="tbl-empty" style="color:var(--red)">❌ Failed to load: ${e.message}. Is a statement uploaded and analyzed?</td></tr>`;
    if (statsEl) statsEl.textContent = 'Error';
  }
}

function closeInspectorModal() {
  const overlay = document.getElementById('txnInspectorOverlay');
  if (overlay) overlay.classList.add('hidden');
}

function filterInspectorData() {
  const q = (document.getElementById('inspectorSearch')?.value || '').toLowerCase().trim();

  _filteredInspData = _inspectorData.filter(tx => {
    // 1. Search text match
    const matchesSearch = !q ||
      (tx.transaction_id || '').toLowerCase().includes(q) ||
      (tx.sender_id || '').toLowerCase().includes(q) ||
      (tx.receiver_id || '').toLowerCase().includes(q) ||
      (tx.narration || '').toLowerCase().includes(q) ||
      (tx.type || '').toLowerCase().includes(q);

    // 2. Risk level filter match
    let matchesRisk = true;
    if (_activeInspFilter === 'FLAGGED') {
      matchesRisk = (tx.risk_level || 'LOW').toUpperCase() !== 'LOW';
    } else if (_activeInspFilter === 'SLOT') {
      const dateObj = parseTxTimestamp(tx.timestamp);
      if (dateObj) {
        const day = dateObj.getDay();
        const di = day === 0 ? 6 : day - 1;
        const hi = dateObj.getHours();
        matchesRisk = (di === window._activeInspSlot.di && hi === window._activeInspSlot.hi);
      } else {
        matchesRisk = false;
      }
    } else if (_activeInspFilter !== 'ALL') {
      matchesRisk = (tx.risk_level || 'LOW').toUpperCase() === _activeInspFilter.toUpperCase();
    }

    return matchesSearch && matchesRisk;
  });

  const statsEl = document.getElementById('inspectorStatsText');
  if (statsEl) {
    statsEl.textContent = `${_filteredInspData.length.toLocaleString('en-IN')} transaction${_filteredInspData.length === 1 ? '' : 's'}`;
  }

  _inspPage = 1;
  renderInspectorTable();
}

function renderInspectorTable() {
  const tbody = document.getElementById('inspectorBody');
  const infoEl = document.getElementById('inspPaginationInfo');
  const prevBtn = document.getElementById('btnInspPrev');
  const nextBtn = document.getElementById('btnInspNext');

  if (!tbody) return;

  if (!_filteredInspData || !_filteredInspData.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="tbl-empty">No transactions found</td></tr>';
    if (infoEl) infoEl.textContent = 'Page 1 of 1';
    if (prevBtn) prevBtn.disabled = true;
    if (nextBtn) nextBtn.disabled = true;
    return;
  }

  const totalPages = Math.ceil(_filteredInspData.length / _inspLimit);
  if (_inspPage > totalPages) _inspPage = totalPages;
  if (_inspPage < 1) _inspPage = 1;

  if (infoEl) infoEl.textContent = `Page ${_inspPage} of ${totalPages}`;
  if (prevBtn) prevBtn.disabled = _inspPage === 1;
  if (nextBtn) nextBtn.disabled = _inspPage === totalPages;

  const start = (_inspPage - 1) * _inspLimit;
  const end   = Math.min(start + _inspLimit, _filteredInspData.length);
  const pageData = _filteredInspData.slice(start, end);

  // Detect light theme so we can use appropriate inline colors
  const isLight = document.documentElement.classList.contains('light-theme');

  // Text colors that are guaranteed visible on both themes
  const colorText      = isLight ? '#0f172a' : '#e2e8f0';
  const colorMuted     = isLight ? '#475569' : '#94a3b8';
  const colorCredit    = isLight ? '#059669' : '#34d399';
  const colorDebit     = isLight ? '#0f172a' : '#e2e8f0';
  const colorAmtDebit  = isLight ? '#dc2626' : '#f87171';
  const colorAmtCredit = isLight ? '#059669' : '#34d399';

  // Risk badge inline styles (always visible regardless of CSS variable issues)
  const riskStyles = {
    CRITICAL: 'background:rgba(239,68,68,0.15);color:#ef4444;border:1px solid rgba(239,68,68,0.4)',
    HIGH:     'background:rgba(245,158,11,0.15);color:#f59e0b;border:1px solid rgba(245,158,11,0.4)',
    MEDIUM:   'background:rgba(59,130,246,0.15);color:#60a5fa;border:1px solid rgba(59,130,246,0.4)',
    LOW:      'background:rgba(16,185,129,0.12);color:#34d399;border:1px solid rgba(16,185,129,0.3)',
  };
  const riskStylesLight = {
    CRITICAL: 'background:rgba(220,38,38,0.1);color:#dc2626;border:1px solid rgba(220,38,38,0.3)',
    HIGH:     'background:rgba(217,119,6,0.1);color:#d97706;border:1px solid rgba(217,119,6,0.3)',
    MEDIUM:   'background:rgba(37,99,235,0.1);color:#2563eb;border:1px solid rgba(37,99,235,0.3)',
    LOW:      'background:rgba(5,150,105,0.1);color:#059669;border:1px solid rgba(5,150,105,0.3)',
  };

  tbody.innerHTML = pageData.map((tx, i) => {
    const txnId    = (tx.transaction_id || '—').toString();
    const type     = (tx.type || 'DEBIT').toUpperCase();
    const amt      = parseFloat(tx.amount) || 0;
    const level    = (tx.risk_level || 'LOW').toUpperCase();
    const ts       = (tx.timestamp || '—').toString().replace('T', ' ').replace(/\.\d+$/, '');
    const sender   = (tx.sender_id   || '—').toString();
    const receiver = (tx.receiver_id || '—').toString();
    const narration = (tx.narration  || '—').toString();

    const typeBadge = type === 'CREDIT'
      ? `<span style="display:inline-block;padding:3px 10px;border-radius:5px;font-size:0.7rem;font-weight:700;letter-spacing:0.5px;background:rgba(16,185,129,0.12);color:${colorCredit};border:1px solid rgba(16,185,129,0.3)">CREDIT</span>`
      : `<span style="display:inline-block;padding:3px 10px;border-radius:5px;font-size:0.7rem;font-weight:700;letter-spacing:0.5px;background:rgba(148,163,184,0.1);color:${colorMuted};border:1px solid rgba(148,163,184,0.2)">DEBIT</span>`;

    const rs = isLight ? (riskStylesLight[level] || riskStylesLight.LOW) : (riskStyles[level] || riskStyles.LOW);
    const riskBadge = `<span style="display:inline-block;padding:3px 10px;border-radius:5px;font-size:0.7rem;font-weight:700;letter-spacing:0.5px;${rs}">${level}</span>`;

    const amtColor = type === 'CREDIT' ? colorAmtCredit : colorAmtDebit;
    const txnDisplay = txnId.length > 18 ? txnId.substring(0, 18) + '…' : txnId;
    const senderDisplay   = sender.length   > 20 ? sender.substring(0, 20)   + '…' : sender;
    const receiverDisplay = receiver.length > 20 ? receiver.substring(0, 20) + '…' : receiver;

    // Store full tx data on row for click handler
    const dataIdx = start + i;

    return `<tr style="cursor:pointer;transition:background 0.15s;" 
               onmouseover="this.style.background='${isLight ? 'rgba(37,99,235,0.05)' : 'rgba(255,255,255,0.04)'}'" 
               onmouseout="this.style.background=''"
               onclick="openTxnDetail(${dataIdx})">
      <td style="font-family:monospace;font-size:11px;color:${colorMuted};white-space:nowrap;padding:12px 16px;">${ts}</td>
      <td style="font-family:monospace;font-size:11px;color:${colorText};font-weight:600;padding:12px 16px;" title="${txnId}">${txnDisplay}</td>
      <td style="padding:12px 16px;">${typeBadge}</td>
      <td style="font-family:monospace;font-size:11px;color:${colorText};padding:12px 16px;" title="${sender}">${senderDisplay}</td>
      <td style="font-family:monospace;font-size:11px;color:${colorText};padding:12px 16px;" title="${receiver}">${receiverDisplay}</td>
      <td style="font-weight:700;text-align:right;color:${amtColor};padding:12px 16px;white-space:nowrap;">
        ₹${amt.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}
      </td>
      <td style="padding:12px 16px;">${riskBadge}</td>
      <td style="font-size:12px;color:${colorMuted};max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:12px 16px;" title="${narration}">${narration}</td>
    </tr>`;
  }).join('');
}

// ══ Transaction Detail Drawer ══════════════════════════════════════════════

function openTxnDetail(idx) {
  const tx = _filteredInspData[idx];
  if (!tx) return;

  const isLight = document.documentElement.classList.contains('light-theme');

  // Colors
  const bg        = isLight ? '#ffffff'  : '#0f1929';
  const bgCard    = isLight ? '#f8fafc'  : '#1a2540';
  const bgCard2   = isLight ? '#f1f5f9'  : '#151f33';
  const border    = isLight ? '#e2e8f0'  : 'rgba(255,255,255,0.08)';
  const textMain  = isLight ? '#0f172a'  : '#e2e8f0';
  const textSub   = isLight ? '#475569'  : '#94a3b8';
  const textMono  = isLight ? '#1e40af'  : '#60a5fa';
  const overlayBg = 'rgba(0,0,0,0.6)';

  const type  = (tx.type  || 'DEBIT').toUpperCase();
  const level = (tx.risk_level || 'LOW').toUpperCase();
  const amt   = parseFloat(tx.amount) || 0;
  const score = tx.risk_score != null ? parseFloat(tx.risk_score) : 0;
  const ts    = (tx.timestamp || '').toString().replace('T',' ').replace(/\.\d+$/,'');

  // Risk colors
  const riskColor = { CRITICAL:'#ef4444', HIGH:'#f59e0b', MEDIUM:'#3b82f6', LOW:'#10b981' }[level] || '#10b981';
  const riskColorLight = { CRITICAL:'#dc2626', HIGH:'#d97706', MEDIUM:'#2563eb', LOW:'#059669' }[level] || '#059669';
  const rc = isLight ? riskColorLight : riskColor;
  const amtColor = type === 'CREDIT' ? (isLight ? '#059669' : '#34d399') : (isLight ? '#dc2626' : '#f87171');

  // Score bar width
  const scoreWidth = Math.min(100, score);
  const scoreBarColor = score >= 75 ? '#ef4444' : score >= 50 ? '#f59e0b' : score >= 25 ? '#3b82f6' : '#10b981';

  // Explanation / flags
  let explanations = [];
  if (Array.isArray(tx.explanation)) {
    explanations = tx.explanation;
  } else if (typeof tx.explanation === 'string' && tx.explanation) {
    try { explanations = JSON.parse(tx.explanation); } catch { explanations = [tx.explanation]; }
  }

  // Risk analysis bullets — always provide smart context even if explanation is empty
  const riskReasons = _buildRiskReasons(tx, level, score, explanations);

  // Extract narration info
  const narration = (tx.narration || '—').toString();
  const upiMatch = narration.match(/[a-zA-Z0-9.\-_+]+@[a-zA-Z0-9]+/g) || [];

  // Remove existing drawer if any
  document.getElementById('txnDetailDrawer')?.remove();
  document.getElementById('txnDetailOverlay')?.remove();

  // Overlay backdrop
  const overlayEl = document.createElement('div');
  overlayEl.id = 'txnDetailOverlay';
  overlayEl.style.cssText = `position:fixed;inset:0;background:${overlayBg};z-index:10000;backdrop-filter:blur(3px);`;
  overlayEl.onclick = closeTxnDetail;
  document.body.appendChild(overlayEl);

  // Drawer
  const drawer = document.createElement('div');
  drawer.id = 'txnDetailDrawer';
  drawer.style.cssText = `
    position:fixed;top:0;right:0;width:420px;max-width:100vw;height:100dvh;
    background:${bg};border-left:1px solid ${border};
    z-index:10001;overflow-y:auto;
    transform:translateX(100%);transition:transform 0.3s cubic-bezier(0.16,1,0.3,1);
    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
    box-shadow:-8px 0 40px rgba(0,0,0,0.35);
  `;

  drawer.innerHTML = `
    <!-- Header -->
    <div style="padding:20px 24px 16px;border-bottom:1px solid ${border};display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;background:${bg};z-index:1;">
      <div>
        <div style="font-size:0.7rem;font-weight:700;letter-spacing:1px;color:${textSub};text-transform:uppercase;margin-bottom:4px;">Transaction Detail</div>
        <div style="font-family:monospace;font-size:0.85rem;font-weight:700;color:${textMono};">${(tx.transaction_id||'—').substring(0,28)}</div>
      </div>
      <button onclick="closeTxnDetail()" style="width:32px;height:32px;border-radius:50%;border:1px solid ${border};background:${bgCard};color:${textSub};font-size:1.1rem;cursor:pointer;display:flex;align-items:center;justify-content:center;line-height:1;">×</button>
    </div>

    <!-- Amount + Risk hero -->
    <div style="padding:20px 24px;border-bottom:1px solid ${border};display:flex;align-items:center;justify-content:space-between;">
      <div>
        <div style="font-size:0.7rem;color:${textSub};margin-bottom:4px;text-transform:uppercase;letter-spacing:0.5px;">${type === 'CREDIT' ? 'Amount Received' : 'Amount Sent'}</div>
        <div style="font-size:1.8rem;font-weight:800;color:${amtColor};letter-spacing:-0.5px;">₹${amt.toLocaleString('en-IN',{minimumFractionDigits:2})}</div>
        <div style="margin-top:6px;">
          <span style="display:inline-block;padding:3px 12px;border-radius:6px;font-size:0.72rem;font-weight:700;background:${type==='CREDIT'?'rgba(16,185,129,0.12)':'rgba(148,163,184,0.1)'};color:${type==='CREDIT'?(isLight?'#059669':'#34d399'):(isLight?'#475569':'#94a3b8')};border:1px solid ${type==='CREDIT'?'rgba(16,185,129,0.25)':'rgba(148,163,184,0.15)'};">${type}</span>
        </div>
      </div>
      <div style="text-align:center;">
        <div style="width:72px;height:72px;border-radius:50%;border:3px solid ${rc};display:flex;align-items:center;justify-content:center;flex-direction:column;background:${bgCard};">
          <div style="font-size:1.25rem;font-weight:800;color:${rc};line-height:1;">${score.toFixed(0)}</div>
          <div style="font-size:0.55rem;color:${textSub};text-transform:uppercase;letter-spacing:0.5px;">Risk</div>
        </div>
        <div style="margin-top:6px;font-size:0.7rem;font-weight:700;color:${rc};">${level}</div>
      </div>
    </div>

    <!-- Risk score bar -->
    <div style="padding:16px 24px;border-bottom:1px solid ${border};">
      <div style="display:flex;justify-content:space-between;margin-bottom:6px;">
        <span style="font-size:0.72rem;font-weight:600;color:${textSub};text-transform:uppercase;letter-spacing:0.5px;">Risk Score</span>
        <span style="font-size:0.72rem;font-weight:700;color:${rc};">${score.toFixed(1)} / 100</span>
      </div>
      <div style="height:6px;background:${bgCard2};border-radius:3px;overflow:hidden;">
        <div style="height:100%;width:${scoreWidth}%;background:${scoreBarColor};border-radius:3px;transition:width 0.8s ease;"></div>
      </div>
    </div>

    <!-- Transaction Details -->
    <div style="padding:16px 24px;border-bottom:1px solid ${border};">
      <div style="font-size:0.72rem;font-weight:700;color:${textSub};text-transform:uppercase;letter-spacing:0.8px;margin-bottom:12px;">📋 Transaction Details</div>
      ${_detailRow('Date & Time', ts, textMain, textSub, bgCard, border)}
      ${_detailRow('Transaction ID', tx.transaction_id || '—', textMain, textSub, bgCard, border, true)}
      ${_detailRow('Sender UPI', tx.sender_id || '—', textMono, textSub, bgCard, border, true)}
      ${_detailRow('Receiver UPI', tx.receiver_id || '—', textMono, textSub, bgCard, border, true)}
      ${_detailRow('Location', tx.location || 'India', textMain, textSub, bgCard, border)}
      ${_detailRow('Device ID', tx.device_id || 'stmt_import', textMain, textSub, bgCard, border, true)}
    </div>

    <!-- Narration -->
    <div style="padding:16px 24px;border-bottom:1px solid ${border};">
      <div style="font-size:0.72rem;font-weight:700;color:${textSub};text-transform:uppercase;letter-spacing:0.8px;margin-bottom:10px;">📝 Narration</div>
      <div style="background:${bgCard};border:1px solid ${border};border-radius:8px;padding:12px 14px;font-size:0.82rem;color:${textMain};line-height:1.6;word-break:break-all;">${narration}</div>
      ${upiMatch.length > 0 ? `<div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:6px;">${upiMatch.map(u=>`<span style="font-size:0.7rem;font-family:monospace;padding:2px 8px;border-radius:4px;background:rgba(59,130,246,0.1);color:${isLight?'#2563eb':'#60a5fa'};border:1px solid rgba(59,130,246,0.2);">🔗 ${u}</span>`).join('')}</div>` : ''}
    </div>

    <!-- Risk Analysis -->
    <div style="padding:16px 24px;border-bottom:1px solid ${border};">
      <div style="font-size:0.72rem;font-weight:700;color:${textSub};text-transform:uppercase;letter-spacing:0.8px;margin-bottom:12px;">🔍 Risk Analysis</div>
      ${riskReasons.map(r => `
        <div style="display:flex;gap:10px;align-items:flex-start;margin-bottom:10px;">
          <div style="width:22px;height:22px;border-radius:50%;background:${r.color}22;border:1px solid ${r.color}55;display:flex;align-items:center;justify-content:center;flex-shrink:0;font-size:0.75rem;">${r.icon}</div>
          <div style="flex:1;">
            <div style="font-size:0.78rem;font-weight:600;color:${r.flagged?(isLight?'#dc2626':'#f87171'):textMain};">${r.title}</div>
            <div style="font-size:0.72rem;color:${textSub};margin-top:2px;line-height:1.4;">${r.detail}</div>
          </div>
          <div style="font-size:0.65rem;font-weight:700;padding:2px 7px;border-radius:4px;background:${r.flagged?'rgba(239,68,68,0.1)':'rgba(16,185,129,0.1)'};color:${r.flagged?(isLight?'#dc2626':'#ef4444'):(isLight?'#059669':'#10b981')};flex-shrink:0;">${r.flagged?'⚠ FLAG':'✓ OK'}</div>
        </div>
      `).join('')}
    </div>

    <!-- Forensic Note -->
    <div style="padding:16px 24px 28px;">
      <div style="font-size:0.72rem;font-weight:700;color:${textSub};text-transform:uppercase;letter-spacing:0.8px;margin-bottom:10px;">🏛️ Forensic Note</div>
      <div style="background:${bgCard};border:1px solid ${border};border-left:3px solid ${rc};border-radius:8px;padding:12px 14px;font-size:0.78rem;color:${textSub};line-height:1.6;">
        ${_buildForensicNote(tx, level, score, type, amt)}
      </div>
    </div>
  `;

  document.body.appendChild(drawer);
  // Animate in
  requestAnimationFrame(() => {
    drawer.style.transform = 'translateX(0)';
  });
}

function _detailRow(label, value, colorVal, colorLabel, bgCard, border, mono=false) {
  return `
    <div style="display:flex;justify-content:space-between;align-items:flex-start;padding:8px 0;border-bottom:1px solid ${border};">
      <span style="font-size:0.72rem;color:${colorLabel};flex-shrink:0;padding-right:12px;padding-top:1px;">${label}</span>
      <span style="font-size:0.78rem;font-weight:600;color:${colorVal};text-align:right;word-break:break-all;${mono?'font-family:monospace;':''}">${value}</span>
    </div>`;
}

// ─── PATCH: Replace _buildRiskReasons() in frontend/js/app.js ────────────────
// Find the existing function _buildRiskReasons(tx, level, score, explanations)
// and replace it entirely with this version (lines ~1816-1887 in your file).
// This expands the Risk Analysis panel from 7 factors to 19 factors.

function _buildRiskReasons(tx, level, score, explanations) {
  const amt        = parseFloat(tx.amount) || 0;
  const type       = (tx.type || 'DEBIT').toUpperCase();
  const hour       = tx.hour_of_day != null ? parseInt(tx.hour_of_day) : (tx.timestamp ? new Date(tx.timestamp).getHours() : -1);
  const isNight    = tx.is_night != null ? !!tx.is_night : (hour >= 22 || hour <= 5);
  const isRound    = tx.is_round != null ? !!tx.is_round : (amt > 0 && amt % 1000 === 0);
  const geoSpeed   = parseFloat(tx.geo_speed_kmh) || 0;
  const devices    = parseInt(tx.unique_devices_24h) || 1;
  const narr       = (tx.narration || '').toLowerCase();
  const flagSet    = new Set(explanations.map(e => typeof e === 'string' ? e.toLowerCase() : ''));

  // New fields from updated /alerts endpoint
  const txCount1h        = parseInt(tx.tx_count_1h) || 1;
  const txCount24h       = parseInt(tx.tx_count_24h) || 1;
  const isNewReceiver    = !!tx.is_new_receiver;
  const daysSinceLast    = parseFloat(tx.days_since_last_txn) || 0;
  const recvUniqSenders  = parseInt(tx.recv_unique_senders) || 1;
  const isNearThreshold  = !!tx.is_near_threshold;
  const sameSecCount     = parseInt(tx.same_second_count) || 1;
  const uniqueRecv1h     = parseInt(tx.unique_recv_1h) || 1;
  const amountRatio      = parseFloat(tx.amount_ratio) || 1.0;
  const narrScamFlag     = !!tx.narration_scam_flag;
  const narrKwCount      = parseInt(tx.narration_kw_count) || 0;
  const isEscalating     = !!tx.is_escalating;

  const reasons = [];

  // ── 1. AMOUNT CHECK ────────────────────────────────────────────────────────
  if (amt >= 500000) {
    reasons.push({ icon:'💰', title:'Very High Amount',
      detail:`₹${amt.toLocaleString('en-IN')} — transactions above ₹5 lakh are flagged for scrutiny under PMLA guidelines.`,
      flagged:true, color:'#ef4444' });
  } else if (amt >= 100000) {
    reasons.push({ icon:'💵', title:'High Amount',
      detail:`₹${amt.toLocaleString('en-IN')} — above ₹1 lakh threshold, triggers enhanced monitoring.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'💵', title:'Amount',
      detail:`₹${amt.toLocaleString('en-IN')} — within normal transaction range.`,
      flagged:false, color:'#10b981' });
  }

  // ── 2. ROUND AMOUNT PATTERN ────────────────────────────────────────────────
  if (isRound && amt >= 10000) {
    reasons.push({ icon:'🎯', title:'Round Amount Pattern',
      detail:'Round amounts (multiples of ₹10,000) are a common structuring indicator in money laundering cases.',
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'🎯', title:'Amount Pattern',
      detail:'No suspicious rounding pattern detected.',
      flagged:false, color:'#10b981' });
  }

  // ── 3. NEAR-THRESHOLD STRUCTURING ─────────────────────────────────────────
  if (isNearThreshold) {
    const thresh = amt >= 490000 ? '₹5 lakh' : amt >= 99000 ? '₹1 lakh' : amt >= 49000 ? '₹50K' : '₹10K';
    reasons.push({ icon:'⚠️', title:'Threshold Structuring',
      detail:`Amount ₹${amt.toLocaleString('en-IN')} is just below ${thresh} reporting threshold — deliberate structuring pattern (PMLA §3).`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'📊', title:'Threshold Check',
      detail:'Amount does not appear designed to evade reporting thresholds.',
      flagged:false, color:'#10b981' });
  }

  // ── 4. TRANSACTION VELOCITY ───────────────────────────────────────────────
  if (txCount1h >= 8) {
    reasons.push({ icon:'⚡', title:'Transaction Velocity',
      detail:`${txCount1h} transactions from this sender in the last 1 hour — rapid account draining pattern. Possible takeover.`,
      flagged:true, color:'#ef4444' });
  } else if (txCount1h >= 5) {
    reasons.push({ icon:'⚡', title:'Transaction Velocity',
      detail:`${txCount1h} transactions in 1 hour — elevated velocity above normal UPI usage.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'⚡', title:'Transaction Velocity',
      detail:`${txCount1h} transaction(s) in last hour — normal activity level.`,
      flagged:false, color:'#10b981' });
  }

  // ── 5. NIGHT-TIME TRANSACTION ─────────────────────────────────────────────
  if (isNight) {
    reasons.push({ icon:'🌙', title:'Night-time Transaction',
      detail:`Executed at odd hours (${hour !== -1 ? hour+':00' : 'late night'}). Unusual timing is a fraud indicator per RBI advisories.`,
      flagged:true, color:'#8b5cf6' });
  } else {
    reasons.push({ icon:'☀️', title:'Transaction Time',
      detail:`Normal business hours. No timing anomaly detected.`,
      flagged:false, color:'#10b981' });
  }

  // ── 6. FIRST-TIME / NEW RELATIONSHIP ─────────────────────────────────────
  if (isNewReceiver && amt >= 5000) {
    reasons.push({ icon:'👤', title:'New Relationship',
      detail:`First transaction between this sender–receiver pair. High-value first contact is a common OTP/social-engineering fraud pattern.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'👤', title:'Receiver Relationship',
      detail:'Sender and receiver have a prior transaction history. Established relationship.',
      flagged:false, color:'#10b981' });
  }

  // ── 7. DORMANT ACCOUNT ACTIVITY ──────────────────────────────────────────
  if (daysSinceLast > 90 && amt >= 10000) {
    reasons.push({ icon:'💤', title:'Dormant Account',
      detail:`Account was inactive for ${Math.round(daysSinceLast)} days and suddenly made a ₹${amt.toLocaleString('en-IN')} transaction — possible account hijack or re-activated mule.`,
      flagged:true, color:'#ef4444' });
  } else if (daysSinceLast > 30 && amt >= 20000) {
    reasons.push({ icon:'💤', title:'Dormant Account',
      detail:`Account inactive for ${Math.round(daysSinceLast)} days before this high-value transaction — unusual reactivation pattern.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'💤', title:'Account Activity',
      detail:'Account shows regular transaction history. No dormancy pattern detected.',
      flagged:false, color:'#10b981' });
  }

  // ── 8. MULE ACCOUNT BEHAVIOR ─────────────────────────────────────────────
  if (recvUniqSenders >= 10) {
    reasons.push({ icon:'🕸️', title:'Mule Account Behavior',
      detail:`This receiver has received funds from ${recvUniqSenders} unique senders — classic mule account aggregation pattern. Funds likely being collected for onward transfer.`,
      flagged:true, color:'#ef4444' });
  } else if (recvUniqSenders >= 5) {
    reasons.push({ icon:'🕸️', title:'Mule Account Behavior',
      detail:`Receiver has ${recvUniqSenders} unique senders — elevated aggregation. Monitor for rapid forwarding activity.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'🕸️', title:'Receiver Network',
      detail:`Receiver has ${recvUniqSenders} known sender(s) — normal network size.`,
      flagged:false, color:'#10b981' });
  }

  // ── 9. RAPID RECEIVER ROTATION ───────────────────────────────────────────
  if (uniqueRecv1h >= 6) {
    reasons.push({ icon:'🔄', title:'Receiver Rotation',
      detail:`Sender contacted ${uniqueRecv1h} different receivers in 1 hour — rapid dispersal to multiple mule accounts. Classic layering pattern.`,
      flagged:true, color:'#ef4444' });
  } else if (uniqueRecv1h >= 4) {
    reasons.push({ icon:'🔄', title:'Receiver Rotation',
      detail:`${uniqueRecv1h} unique receivers in 1 hour — above normal UPI distribution pattern.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'🔄', title:'Receiver Pattern',
      detail:'No rapid receiver rotation detected.',
      flagged:false, color:'#10b981' });
  }

  // ── 10. BOT-LIKE / SAME-SECOND BURST ─────────────────────────────────────
  if (sameSecCount >= 3) {
    reasons.push({ icon:'🤖', title:'Bot-like Pattern',
      detail:`${sameSecCount} transactions in the exact same second — machine-generated / scripted fraud tool activity. No human can do this manually.`,
      flagged:true, color:'#ef4444' });
  } else {
    reasons.push({ icon:'🤖', title:'Bot Detection',
      detail:'Transaction timing appears human-generated. No bot-like burst detected.',
      flagged:false, color:'#10b981' });
  }

  // ── 11. AMOUNT DEVIATION (vs user's own history) ─────────────────────────
  if (amountRatio >= 10) {
    reasons.push({ icon:'📈', title:'Abnormal Amount Spike',
      detail:`This amount is ${amountRatio.toFixed(1)}× above this user's 30-day average — extreme deviation. Possible account compromise.`,
      flagged:true, color:'#ef4444' });
  } else if (amountRatio >= 5) {
    reasons.push({ icon:'📈', title:'Amount Deviation',
      detail:`Amount is ${amountRatio.toFixed(1)}× the user's typical transaction size — significant spike from baseline.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'📈', title:'Amount Baseline',
      detail:`Amount is ${amountRatio.toFixed(1)}× the user's average — within normal range.`,
      flagged:false, color:'#10b981' });
  }

  // ── 12. IMPOSSIBLE TRAVEL / GEO-VELOCITY ─────────────────────────────────
  if (geoSpeed > 500) {
    reasons.push({ icon:'📍', title:'Impossible Travel Detected',
      detail:`Transaction velocity ${geoSpeed.toFixed(0)} km/h between locations — physically impossible. Strong evidence of account sharing or SIM swap fraud.`,
      flagged:true, color:'#ef4444' });
  } else if (geoSpeed > 100) {
    reasons.push({ icon:'📍', title:'Suspicious Location Speed',
      detail:`Movement speed of ${geoSpeed.toFixed(0)} km/h between consecutive transactions — unusually fast travel.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'📍', title:'Location',
      detail:`${tx.location || 'India'} — no impossible travel detected.`,
      flagged:false, color:'#10b981' });
  }

  // ── 13. MULTIPLE DEVICES ─────────────────────────────────────────────────
  if (devices > 3) {
    reasons.push({ icon:'📱', title:'Multiple Devices',
      detail:`${devices} different devices used in 24 hours — possible account takeover, SIM swap, or shared fraud device ring.`,
      flagged:true, color:'#ef4444' });
  } else if (devices > 1) {
    reasons.push({ icon:'📱', title:'Device Change',
      detail:`${devices} devices used in 24h — monitor for device switching pattern.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'📱', title:'Device',
      detail:`${tx.device_id || 'stmt_import'} — single device, normal usage.`,
      flagged:false, color:'#10b981' });
  }

  // ── 14. NARRATION / SCAM KEYWORDS ────────────────────────────────────────
  const suspLegal = ['court order','freeze','seize','stay order','attachment'].some(k => narr.includes(k));
  const suspGamble = ['gambling','casino','betting','lottery','prize','lucky draw'].some(k => narr.includes(k));
  const suspInvest = ['crypto','bitcoin','forex','trading','invest','return','scheme'].filter(k => narr.includes(k));

  if (suspLegal) {
    reasons.push({ icon:'⚖️', title:'Legal Order Narration',
      detail:'Narration references court orders, freeze orders, or attachment — requires immediate legal review.',
      flagged:true, color:'#ef4444' });
  } else if (suspGamble) {
    reasons.push({ icon:'🎰', title:'Gambling Keywords',
      detail:'Narration contains gambling/lottery keywords — possible proceeds of gambling activity.',
      flagged:true, color:'#ef4444' });
  } else if (narrScamFlag && narrKwCount >= 2) {
    reasons.push({ icon:'📄', title:'Suspicious Narration',
      detail:`Narration contains ${narrKwCount} scam-related keywords — possible advance fee, investment, or phishing scam.`,
      flagged:true, color:'#f59e0b' });
  } else if (suspInvest.length >= 1) {
    reasons.push({ icon:'💹', title:'Investment Scheme Keywords',
      detail:`Narration references investment/crypto terms (${suspInvest.join(', ')}) — possible investment fraud.`,
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'📄', title:'Narration Pattern',
      detail:'No suspicious keywords detected in transaction narration.',
      flagged:false, color:'#10b981' });
  }

  // ── 15. ESCALATING AMOUNT PATTERN ────────────────────────────────────────
  if (isEscalating && amt >= 10000) {
    reasons.push({ icon:'📉', title:'Escalating Amounts',
      detail:'Transaction amounts from this sender are progressively increasing — grooming pattern used in advance-fee and investment scams.',
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'📉', title:'Amount Escalation',
      detail:'No escalating amount pattern detected from this sender.',
      flagged:false, color:'#10b981' });
  }

  // ── 16. UPI IDENTITY CHECK ────────────────────────────────────────────────
  const sender = (tx.sender_id || '').toLowerCase();
  const receiver = (tx.receiver_id || '').toLowerCase();
  const unknownIds = sender.includes('account_holder@self') || receiver.includes('payee@upi') || receiver.includes('payer@upi');
  const suspHandle = ['fraud','fake','test','hack','mule','temp','anon'].some(k => sender.includes(k) || receiver.includes(k));

  if (suspHandle) {
    reasons.push({ icon:'🔗', title:'Suspicious UPI Handle',
      detail:`UPI ID contains suspicious keyword — possible synthetic mule account. Manual KYC verification required.`,
      flagged:true, color:'#ef4444' });
  } else if (unknownIds) {
    reasons.push({ icon:'🔗', title:'UPI Identity',
      detail:'Sender or receiver UPI ID could not be resolved from narration — identity mapping incomplete. Manual verification needed.',
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'🔗', title:'UPI Identity',
      detail:`Sender: ${tx.sender_id} → Receiver: ${tx.receiver_id}. Both UPI IDs resolved.`,
      flagged:false, color:'#10b981' });
  }

  // ── 17. ML ANOMALY INDICATOR (from explanation flags) ────────────────────
  const hasMLFlag = explanations.some(e => typeof e === 'string' && e.includes('[G01'));
  const hasBehavFlag = explanations.some(e => typeof e === 'string' && (e.includes('[G02') || e.includes('[G03') || e.includes('[G04')));

  if (hasMLFlag) {
    reasons.push({ icon:'🧠', title:'ML Anomaly Detected',
      detail:'Isolation Forest model flagged this transaction as a statistical anomaly across multiple feature dimensions — not explainable by a single rule.',
      flagged:true, color:'#8b5cf6' });
  } else if (hasBehavFlag) {
    reasons.push({ icon:'🧠', title:'Behavioral Anomaly',
      detail:'Behavioral analytics detected a Z-score deviation or peer-group mismatch — transaction is statistically unusual for this account.',
      flagged:true, color:'#8b5cf6' });
  } else {
    reasons.push({ icon:'🧠', title:'ML / Behavioral Check',
      detail:'No machine learning or behavioral anomalies detected for this transaction.',
      flagged:false, color:'#10b981' });
  }

  // ── 18. GRAPH NETWORK RISK (from explanation flags) ──────────────────────
  const hasGraphFlag = explanations.some(e => typeof e === 'string' && e.includes('[F0'));
  const hasLayeringFlag = explanations.some(e => typeof e === 'string' && e.includes('LAYERING'));

  if (hasLayeringFlag) {
    reasons.push({ icon:'🕸️', title:'Money Layering (Graph)',
      detail:'Network graph analysis detected multi-hop fund transfers through intermediary accounts — PMLA Section 3 money laundering layering pattern.',
      flagged:true, color:'#ef4444' });
  } else if (hasGraphFlag) {
    reasons.push({ icon:'🕸️', title:'Network Risk',
      detail:'Graph link analysis flagged this node — connected to suspicious accounts in the transaction network.',
      flagged:true, color:'#f59e0b' });
  } else {
    reasons.push({ icon:'🕸️', title:'Network Analysis',
      detail:'No suspicious network connections detected for this transaction pair.',
      flagged:false, color:'#10b981' });
  }

  // ── 19. RISK SCORE BREAKDOWN ─────────────────────────────────────────────
  const sb = tx.score_breakdown || {};
  const hasBreakdown = sb.rules !== undefined;
  if (score >= 55 && hasBreakdown) {
    const dominant = Object.entries({ Rules: sb.rules||0, Graph: sb.graph||0, ML: sb.ml||0, Behavioral: sb.behavioral||0 })
      .sort((a,b) => b[1]-a[1])[0];
    reasons.push({ icon:'🔢', title:'Risk Score Breakdown',
      detail:`Final: ${score.toFixed(1)}/100 — Rules: ${(sb.rules||0).toFixed(1)} · Graph: ${(sb.graph||0).toFixed(1)} · ML: ${(sb.ml||0).toFixed(1)} · Behavioral: ${(sb.behavioral||0).toFixed(1)}. Primary driver: ${dominant[0]}.`,
      flagged:true, color:'#ef4444' });
  } else if (hasBreakdown) {
    reasons.push({ icon:'🔢', title:'Risk Score Breakdown',
      detail:`Score ${score.toFixed(1)}/100 — Rules: ${(sb.rules||0).toFixed(1)} · Graph: ${(sb.graph||0).toFixed(1)} · ML: ${(sb.ml||0).toFixed(1)} · Behavioral: ${(sb.behavioral||0).toFixed(1)}.`,
      flagged:false, color:'#10b981' });
  }

  return reasons;
}

function _buildForensicNote(tx, level, score, type, amt) {
  const narr = (tx.narration||'').toLowerCase();
  const hasCourtOrder = narr.includes('court order');
  
  if (level === 'CRITICAL') {
    return `This transaction has been flagged as <strong>CRITICAL</strong> with a risk score of ${score.toFixed(1)}/100. It requires immediate investigation by the assigned officer. ${hasCourtOrder ? 'This transaction appears to be related to a court order — verify with the originating court before taking action.' : 'Recommend freezing related accounts pending investigation.'} All linked UPI IDs should be traced through NPCI records.`;
  } else if (level === 'HIGH') {
    return `Flagged as <strong>HIGH RISK</strong> (score: ${score.toFixed(1)}/100). This transaction shows multiple fraud indicators and warrants follow-up. ${type === 'CREDIT' ? 'Inward credit of this size should be verified for source of funds.' : 'Outward transfer — verify beneficiary identity through bank KYC records.'} Case file documentation recommended.`;
  } else if (level === 'MEDIUM') {
    return `<strong>MEDIUM RISK</strong> transaction (score: ${score.toFixed(1)}/100). Some anomalies detected but not conclusive. Monitor for similar patterns from the same sender/receiver. Can be escalated if cluster analysis reveals a broader network.`;
  } else {
    return `Transaction appears <strong>LOW RISK</strong> (score: ${score.toFixed(1)}/100). No significant fraud indicators found. ${amt > 50000 ? 'However, amount exceeds ₹50,000 — standard due diligence applies.' : 'No further action required at this time.'}`;
  }
}

function closeTxnDetail() {
  const drawer = document.getElementById('txnDetailDrawer');
  const overlay = document.getElementById('txnDetailOverlay');
  if (drawer) {
    drawer.style.transform = 'translateX(100%)';
    setTimeout(() => drawer.remove(), 300);
  }
  if (overlay) {
    overlay.style.opacity = '0';
    setTimeout(() => overlay.remove(), 300);
  }
}

function changeInspPage(offset) {
  _inspPage += offset;
  renderInspectorTable();
}

function exportInspectorCSV() {
  if (!_filteredInspData || !_filteredInspData.length) {
    toast('No transactions to export', 'error');
    return;
  }

  const headers = ['Timestamp', 'Transaction ID', 'Type', 'Sender ID', 'Receiver ID', 'Amount', 'Risk Level', 'Risk Score', 'Location', 'Device ID', 'Narration'];
  const rows = _filteredInspData.map(tx => [
    tx.timestamp || '',
    tx.transaction_id || '',
    tx.type || 'DEBIT',
    tx.sender_id || '',
    tx.receiver_id || '',
    tx.amount || 0,
    tx.risk_level || 'LOW',
    tx.risk_score || 0.0,
    tx.location || 'India',
    tx.device_id || 'unknown',
    (tx.narration || '').replace(/"/g, '""')
  ]);

  const csvContent = [
    headers.join(','),
    ...rows.map(row => row.map(val => `"${val}"`).join(','))
  ].join('\n');

  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');

  const filterName = _activeInspFilter.toLowerCase();
  const timestamp = new Date().toISOString().slice(0, 10);
  link.setAttribute('href', url);
  link.setAttribute('download', `upi_transactions_${filterName}_${timestamp}.csv`);
  link.style.visibility = 'hidden';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  toast(`Exported ${_filteredInspData.length} transactions as CSV`, 'success');
}

// Bind KPI Card Click Event Listeners
document.getElementById('kc-total')?.addEventListener('click', () => openInspectorModal('ALL'));
document.getElementById('kc-flagged')?.addEventListener('click', () => openInspectorModal('FLAGGED'));
document.getElementById('kc-high')?.addEventListener('click', () => openInspectorModal('HIGH'));
document.getElementById('kc-critical')?.addEventListener('click', () => openInspectorModal('CRITICAL'));

// Bind risk filters inside modal
document.querySelectorAll('#inspectorRiskFilters .inf-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('#inspectorRiskFilters .inf-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    _activeInspFilter = btn.dataset.filter || 'ALL';
    filterInspectorData();
  });
});

// ── Theme Management ──────────────────────────────────────────────────────
(function initTheme() {
  const btn = document.getElementById('themeToggleBtn');
  if (!btn) return;

  const updateIcon = (isLight) => {
    btn.innerHTML = isLight 
      ? `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>` // Moon SVG
      : `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"></circle><line x1="12" y1="1" x2="12" y2="3"></line><line x1="12" y1="21" x2="12" y2="23"></line><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line><line x1="1" y1="12" x2="3" y2="12"></line><line x1="21" y1="12" x2="23" y2="12"></line><line x1="4.22" y1="19.07" x2="5.64" y2="17.66"></line><line x1="16.24" y1="5.76" x2="17.66" y2="4.22"></line></svg>`; // Sun SVG
  };

  const isLight = document.documentElement.classList.contains('light-theme');
  updateIcon(isLight);

  btn.addEventListener('click', () => {
    const wasLight = document.documentElement.classList.contains('light-theme');
    const makeLight = !wasLight;
    
    if (makeLight) {
      document.documentElement.classList.add('light-theme');
      localStorage.setItem('theme', 'light');
    } else {
      document.documentElement.classList.remove('light-theme');
      localStorage.setItem('theme', 'dark');
    }
    updateIcon(makeLight);
  });
})();
