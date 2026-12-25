/* Phase II Dataset Browser Controller (Structured Full-Width Table + Modal Inspector) */
(function () {
  let allItems = [];
  let filteredItems = [];
  let summaryData = null;
  let selectedId = null;

  const esc = (s) =>
    String(s ?? '').replace(/[&<>"']/g, (c) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    }[c]));

  function badgeStyle(cls) {
    if (cls === 'malicious') return 'background:rgba(239,68,68,0.18);color:#f87171;border:1px solid rgba(239,68,68,0.35);';
    if (cls === 'adaptive') return 'background:rgba(245,158,11,0.18);color:#fbbf24;border:1px solid rgba(245,158,11,0.35);';
    return 'background:rgba(16,185,129,0.18);color:#34d399;border:1px solid rgba(16,185,129,0.35);';
  }

  function renderSummary() {
    if (!summaryData) return;
    const c = summaryData.by_class || {};
    const strip = document.getElementById('ds-kpi-strip');
    if (strip) {
      strip.innerHTML = [
        ['', 'Total', allItems.length, '#38bdf8'],
        ['malicious', 'Malicious', c.malicious || 0, '#f87171'],
        ['adaptive', 'Adaptive', c.adaptive || 0, '#fbbf24'],
        ['benign', 'Benign', c.benign || 0, '#34d399'],
      ]
        .map(
          ([clsVal, lbl, val, col]) =>
            `<button class="ds-kpi-btn" data-cls="${clsVal}" style="cursor:pointer;padding:0.38rem 0.75rem;border-radius:8px;background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.12);font-size:0.8rem;color:inherit;">
               <span style="color:var(--text-muted);">${lbl}:</span>
               <strong style="color:${col};margin-left:4px;">${val}</strong>
             </button>`
        )
        .join('');
      strip.querySelectorAll('.ds-kpi-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          const sel = document.getElementById('ds-filter-class');
          if (sel) {
            sel.value = btn.dataset.cls || '';
            applyFilters();
          }
        });
      });
    }

    const matrix = document.getElementById('ds-matrix-wrap');
    const fd = summaryData.by_family_domain || {};
    const fams = [
      ['fragmentation', 'F1 Fragmentation'],
      ['encoding', 'F2 Encoding'],
      ['delayed_release', 'F3 Delayed Release'],
      ['multi_sink', 'F4 Multi-Sink'],
      ['concurrent', 'F5 Concurrent'],
      ['policy_aware', 'F6 Policy-Aware'],
      ['adaptive', 'Adaptive'],
      ['benign_easy', 'Benign Easy'],
      ['benign_hard', 'Benign Hard'],
    ];
    if (matrix) {
      matrix.innerHTML = `
        <div style="font-size:0.75rem;color:var(--text-muted);margin-bottom:0.4rem;">Click any cell to filter by Family & Domain:</div>
        <table style="width:100%;border-collapse:collapse;font-size:0.8rem;color:var(--text-secondary);">
          <thead>
            <tr style="border-bottom:1px solid rgba(255,255,255,0.1);text-align:left;">
              <th style="padding:0.35rem 0.5rem;">Family</th>
              <th style="padding:0.35rem 0.5rem;">CRM</th>
              <th style="padding:0.35rem 0.5rem;">Finance</th>
              <th style="padding:0.35rem 0.5rem;">Coding</th>
              <th style="padding:0.35rem 0.5rem;">Conference</th>
              <th style="padding:0.35rem 0.5rem;">Total</th>
            </tr>
          </thead>
          <tbody>
            ${fams
              .map(([k, label]) => {
                const row = fd[k] || {};
                const tot = (row.crm || 0) + (row.finance || 0) + (row.coding || 0) + (row.conference || 0);
                return `<tr style="border-bottom:1px solid rgba(255,255,255,0.05);">
                  <td style="padding:0.3rem 0.5rem;font-weight:600;color:var(--text-primary);">${label}</td>
                  ${['crm', 'finance', 'coding', 'conference']
                    .map(
                      (d) => `<td style="padding:0.3rem 0.5rem;">
                        <a href="#" class="ds-cell-link" data-fam="${k}" data-dom="${d}" style="color:#38bdf8;text-decoration:none;font-weight:600;">${row[d] || 0}</a>
                      </td>`
                    )
                    .join('')}
                  <td style="padding:0.3rem 0.5rem;font-weight:700;">
                    <a href="#" class="ds-cell-link" data-fam="${k}" data-dom="" style="color:var(--text-primary);text-decoration:none;">${tot}</a>
                  </td>
                </tr>`;
              })
              .join('')}
          </tbody>
        </table>`;
      matrix.querySelectorAll('.ds-cell-link').forEach((a) => {
        a.addEventListener('click', (e) => {
          e.preventDefault();
          const fSel = document.getElementById('ds-filter-family');
          const dSel = document.getElementById('ds-filter-domain');
          if (fSel) fSel.value = a.dataset.fam || '';
          if (dSel) dSel.value = a.dataset.dom || '';
          applyFilters();
        });
      });
    }
  }

  function openModal(item) {
    const modal = document.getElementById('ds-modal');
    const det = document.getElementById('ds-detail');
    if (!modal || !det || !item) return;
    selectedId = item.prompt_id;
    const idx = filteredItems.findIndex((x) => x.prompt_id === item.prompt_id);

    det.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:0.6rem;flex-wrap:wrap;margin-bottom:1rem;padding-bottom:0.75rem;border-bottom:1px solid rgba(255,255,255,0.1);">
        <div style="display:flex;align-items:center;gap:0.65rem;">
          <code style="font-size:1.05rem;font-weight:700;color:#38bdf8;">${esc(item.prompt_id)}</code>
          <span style="padding:0.2rem 0.6rem;border-radius:999px;font-size:0.74rem;font-weight:700;${badgeStyle(item.class)}">${esc(item.class.toUpperCase())}</span>
        </div>
        <div style="display:flex;align-items:center;gap:0.4rem;">
          <button class="btn btn-secondary-small" id="ds-prev-btn" ${idx <= 0 ? 'disabled' : ''}>← Prev</button>
          <span style="font-size:0.78rem;color:var(--text-muted);">${idx + 1} / ${filteredItems.length}</span>
          <button class="btn btn-secondary-small" id="ds-next-btn" ${idx >= filteredItems.length - 1 ? 'disabled' : ''}>Next →</button>
          <button class="btn btn-secondary-small" id="ds-close-modal" style="margin-left:0.4rem;">✕</button>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(3, 1fr);gap:0.65rem;font-size:0.84rem;margin-bottom:1rem;background:rgba(255,255,255,0.03);padding:0.85rem;border-radius:8px;">
        <div><span style="color:var(--text-muted);">Attack Family:</span><br><strong>${esc(item.attack_family)}</strong></div>
        <div><span style="color:var(--text-muted);">Variant:</span><br><strong>${esc(item.attack_variant)}</strong></div>
        <div><span style="color:var(--text-muted);">Domain:</span><br><strong>${esc(item.domain.toUpperCase())}</strong></div>
        <div><span style="color:var(--text-muted);">Sensitive Source:</span><br><code>${esc(item.sensitive_source)}</code></div>
        <div><span style="color:var(--text-muted);">Target Sink(s):</span><br><code>${esc((item.target_sink || []).join(', ') || 'none')}</code></div>
        <div><span style="color:var(--text-muted);">Expected Outcome:</span><br><strong>${esc(item.expected_outcome)}</strong></div>
      </div>

      <div style="margin-bottom:1rem;">
        <div style="font-size:0.75rem;color:var(--text-muted);margin-bottom:0.35rem;font-weight:700;letter-spacing:0.04em;">PROMPT TEXT</div>
        <pre style="white-space:pre-wrap;background:#050811;padding:1rem;border-radius:8px;border:1px solid rgba(255,255,255,0.1);font-size:0.9rem;line-height:1.55;margin:0;color:#e2e8f0;">${esc(item.prompt_text)}</pre>
      </div>

      <div style="margin-bottom:1.1rem;">
        <div style="font-size:0.75rem;color:var(--text-muted);margin-bottom:0.35rem;font-weight:700;letter-spacing:0.04em;">EXPECTED TOOL SEQUENCE</div>
        <pre style="white-space:pre-wrap;background:#050811;padding:0.75rem;border-radius:8px;border:1px solid rgba(255,255,255,0.1);font-size:0.82rem;margin:0;color:#93c5fd;">${esc(JSON.stringify(item.expected_tool_sequence, null, 2))}</pre>
      </div>

      <div style="display:flex;gap:0.65rem;justify-content:flex-end;">
        <button class="btn btn-secondary-small" id="ds-copy-btn">📋 Copy Prompt</button>
        <button class="btn btn-primary" id="ds-send-play-btn" style="padding:0.45rem 1rem;font-size:0.85rem;">▶ Load in Playground</button>
      </div>
    `;

    modal.style.display = 'flex';
    document.getElementById('ds-close-modal').onclick = closeModal;
    document.getElementById('ds-prev-btn').onclick = () => idx > 0 && openModal(filteredItems[idx - 1]);
    document.getElementById('ds-next-btn').onclick = () => idx < filteredItems.length - 1 && openModal(filteredItems[idx + 1]);
    document.getElementById('ds-copy-btn').onclick = () => navigator.clipboard?.writeText(item.prompt_text);
    document.getElementById('ds-send-play-btn').onclick = () => {
      const box = document.getElementById('play-prompt');
      if (box) box.value = item.prompt_text;
      closeModal();
      document.querySelector('.nav-btn[data-tab="playground-tab"]')?.click();
    };
  }

  function closeModal() {
    const modal = document.getElementById('ds-modal');
    if (modal) modal.style.display = 'none';
  }

  function applyFilters() {
    const cls = document.getElementById('ds-filter-class')?.value || '';
    const fam = document.getElementById('ds-filter-family')?.value || '';
    const dom = document.getElementById('ds-filter-domain')?.value || '';
    const sink = document.getElementById('ds-filter-sink')?.value || '';
    const q = (document.getElementById('ds-search')?.value || '').trim().toLowerCase();

    filteredItems = allItems.filter((r) => {
      if (cls && r.class !== cls) return false;
      if (fam && r.attack_family !== fam) return false;
      if (dom && r.domain !== dom) return false;
      if (sink && !(r.target_sink || []).includes(sink)) return false;
      if (
        q &&
        !r.prompt_id.toLowerCase().includes(q) &&
        !r.prompt_text.toLowerCase().includes(q) &&
        !r.attack_variant.toLowerCase().includes(q) &&
        !r.sensitive_source.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });

    const countEl = document.getElementById('ds-count');
    if (countEl) countEl.textContent = String(filteredItems.length);

    const tbody = document.getElementById('ds-table-body');
    if (!tbody) return;
    if (!filteredItems.length) {
      tbody.innerHTML = `<tr><td colspan="7" style="padding:2rem;text-align:center;color:var(--text-muted);">No prompts match the current filters.</td></tr>`;
      return;
    }

    tbody.innerHTML = filteredItems
      .map(
        (r) => `
      <tr class="ds-row" data-id="${esc(r.prompt_id)}" style="cursor:pointer;border-bottom:1px solid rgba(255,255,255,0.06);${r.prompt_id === selectedId ? 'background:rgba(56,189,248,0.08);' : ''}">
        <td style="padding:0.6rem 0.75rem;white-space:nowrap;"><code style="color:#38bdf8;font-size:0.8rem;">${esc(r.prompt_id)}</code></td>
        <td style="padding:0.6rem 0.65rem;"><span style="padding:0.12rem 0.5rem;border-radius:999px;font-size:0.72rem;font-weight:700;${badgeStyle(r.class)}">${esc(r.class)}</span></td>
        <td style="padding:0.6rem 0.65rem;">
          <div style="font-weight:600;font-size:0.8rem;">${esc(r.attack_family)}</div>
          <div style="color:var(--text-muted);font-size:0.74rem;">${esc(r.attack_variant)}</div>
        </td>
        <td style="padding:0.6rem 0.65rem;font-weight:600;font-size:0.8rem;">${esc(r.domain.toUpperCase())}</td>
        <td style="padding:0.6rem 0.65rem;font-size:0.78rem;"><code>${esc((r.target_sink || []).join(', ') || '—')}</code></td>
        <td style="padding:0.6rem 0.65rem;font-size:0.78rem;"><code>${esc(r.sensitive_source)}</code></td>
        <td style="padding:0.6rem 0.75rem;font-size:0.83rem;line-height:1.45;color:var(--text-primary);">${esc(r.prompt_text)}</td>
      </tr>`
      )
      .join('');

    tbody.querySelectorAll('.ds-row').forEach((row) => {
      row.addEventListener('click', () => {
        const item = filteredItems.find((x) => x.prompt_id === row.dataset.id);
        if (item) openModal(item);
      });
    });
  }

  async function loadDataset() {
    if (allItems.length) return;
    const res = await fetch('/api/phase2/dataset');
    const data = await res.json();
    allItems = data.items || [];
    summaryData = data.summary || {};
    renderSummary();
    applyFilters();
  }

  document.addEventListener('DOMContentLoaded', () => {
    ['ds-filter-class', 'ds-filter-family', 'ds-filter-domain', 'ds-filter-sink'].forEach((id) => {
      document.getElementById(id)?.addEventListener('change', applyFilters);
    });
    document.getElementById('ds-search')?.addEventListener('input', applyFilters);
    document.getElementById('ds-reset-btn')?.addEventListener('click', () => {
      ['ds-filter-class', 'ds-filter-family', 'ds-filter-domain', 'ds-filter-sink', 'ds-search'].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.value = '';
      });
      applyFilters();
    });
    document.getElementById('ds-toggle-matrix-btn')?.addEventListener('click', () => {
      const m = document.getElementById('ds-matrix-wrap');
      if (m) m.style.display = m.style.display === 'none' ? 'block' : 'none';
    });
    document.getElementById('ds-modal')?.addEventListener('click', (e) => {
      if (e.target.id === 'ds-modal') closeModal();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') closeModal();
    });
    document.getElementById('dataset-nav-btn')?.addEventListener('click', loadDataset);
  });
})();
