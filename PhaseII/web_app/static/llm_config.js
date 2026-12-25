/* Phase II LLM Provider Config (NVIDIA NIM + OpenRouter + Ollama) & Connection Tester */
(function () {
  let customModels = [];
  let nvModels = [];
  let orModels = [];
  let olModels = [];

  const esc = (s) =>
    String(s ?? '').replace(/[&<>"']/g, (c) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    }[c]));

  function highlightProviderCards(provider) {
    ['nvidia', 'openrouter', 'ollama'].forEach((p) => {
      const card = document.getElementById(`prov-card-${p}`);
      if (!card) return;
      card.style.borderColor = provider === p ? '#38bdf8' : 'rgba(255,255,255,0.14)';
      card.style.background = provider === p ? 'rgba(56,189,248,0.1)' : 'rgba(255,255,255,0.03)';
    });
  }

  function renderCustomModelChips() {
    const wrap = document.getElementById('llm-custom-models-chips');
    if (!wrap) return;
    if (!customModels.length) {
      wrap.innerHTML = `<span style="font-size:0.78rem;color:var(--text-muted);">No pinned custom models yet.</span>`;
      return;
    }
    wrap.innerHTML = customModels
      .map(
        (m, idx) => `
      <span style="display:inline-flex;align-items:center;gap:0.4rem;padding:0.25rem 0.6rem;border-radius:999px;background:rgba(56,189,248,0.12);border:1px solid rgba(56,189,248,0.3);font-size:0.76rem;">
        <strong style="color:#38bdf8;">${esc(m.provider.toUpperCase())}</strong>
        <span>${esc(m.model)}</span>
        <button type="button" class="llm-rm-custom" data-idx="${idx}" style="background:none;border:none;color:#f87171;cursor:pointer;font-weight:700;padding:0 2px;">×</button>
      </span>`
      )
      .join('');
    wrap.querySelectorAll('.llm-rm-custom').forEach((btn) => {
      btn.addEventListener('click', () => {
        customModels.splice(Number(btn.dataset.idx), 1);
        renderCustomModelChips();
      });
    });
  }

  function fillModelSelect(selectId, items, currentValue) {
    const sel = document.getElementById(selectId);
    if (!sel) return;
    const opts = items.map(
      (m) => `<option value="${esc(m.raw_id || m.id)}">${esc(m.raw_id || m.name)}</option>`
    );
    if (currentValue && !items.some((m) => (m.raw_id || m.id) === currentValue)) {
      opts.unshift(`<option value="${esc(currentValue)}">${esc(currentValue)} (custom)</option>`);
    }
    sel.innerHTML = opts.join('') || '<option value="">No models loaded</option>';
    if (currentValue) sel.value = currentValue;
  }

  function syncTestSelect() {
    const prov = document.getElementById('llm-test-provider')?.value || 'nvidia';
    const items = prov === 'nvidia' ? nvModels : prov === 'openrouter' ? orModels : olModels;
    const activeVal =
      prov === 'nvidia'
        ? document.getElementById('llm-nv-model')?.value.trim() || ''
        : prov === 'openrouter'
        ? document.getElementById('llm-or-model')?.value.trim() || ''
        : document.getElementById('llm-ol-model')?.value.trim() || '';
    const modelInput = document.getElementById('llm-test-model');
    if (modelInput && !modelInput.value.trim()) {
      modelInput.value = activeVal;
    }
    fillModelSelect('llm-test-model-select', items, modelInput?.value.trim() || activeVal);
  }

  async function loadProviderModels(provider, refresh = false) {
    const res = await fetch(`/api/models?provider=${encodeURIComponent(provider)}&refresh=${refresh ? 'true' : 'false'}`);
    const data = await res.json();
    if (provider === 'nvidia') {
      nvModels = data;
      fillModelSelect('llm-nv-model-select', nvModels, document.getElementById('llm-nv-model')?.value.trim());
    } else if (provider === 'openrouter') {
      orModels = data;
      fillModelSelect('llm-or-model-select', orModels, document.getElementById('llm-or-model')?.value.trim());
    } else if (provider === 'ollama') {
      olModels = data;
      fillModelSelect('llm-ol-model-select', olModels, document.getElementById('llm-ol-model')?.value.trim());
    }
    syncTestSelect();
  }

  async function loadLLMConfig() {
    try {
      const res = await fetch('/api/llm-config');
      const cfg = await res.json();
      const prov = cfg.provider || 'nvidia';

      const radio = document.querySelector(`input[name="llm-provider"][value="${prov}"]`);
      if (radio) radio.checked = true;
      highlightProviderCards(prov);

      const badge = document.getElementById('llm-active-badge');
      if (badge) {
        const activeModel =
          prov === 'openrouter'
            ? cfg.openrouter.model
            : prov === 'ollama'
            ? cfg.ollama.model
            : cfg.nvidia.model;
        badge.textContent = `Active: ${prov.toUpperCase()} (${activeModel})`;
      }

      document.getElementById('llm-nv-model').value = cfg.nvidia.model || '';
      document.getElementById('llm-nv-api-key').value = '';
      document.getElementById('llm-nv-api-key').placeholder = cfg.nvidia.has_key
        ? `Saved (${cfg.nvidia.key_preview}) — leave blank to keep`
        : 'nvapi-...';
      document.getElementById('nv-key-status').textContent = cfg.nvidia.has_key
        ? `Key saved (${cfg.nvidia.key_preview})`
        : 'No key saved';

      document.getElementById('llm-or-model').value = cfg.openrouter.model || '';
      document.getElementById('llm-or-api-key').value = '';
      document.getElementById('llm-or-api-key').placeholder = cfg.openrouter.has_key
        ? `Saved (${cfg.openrouter.key_preview}) — leave blank to keep`
        : 'sk-or-...';
      document.getElementById('or-key-status').textContent = cfg.openrouter.has_key
        ? `Key saved (${cfg.openrouter.key_preview})`
        : 'No key saved';

      if (cfg.ollama) {
        document.getElementById('llm-ol-model').value = cfg.ollama.model || '';
        document.getElementById('ol-key-status').textContent = cfg.ollama.base_url
          ? 'Configured in .env'
          : 'Not configured in .env';
      }

      const testProv = document.getElementById('llm-test-provider');
      if (testProv) testProv.value = prov;
      const testModel = document.getElementById('llm-test-model');
      if (testModel) {
        testModel.value =
          prov === 'openrouter'
            ? cfg.openrouter.model
            : prov === 'ollama'
            ? (cfg.ollama?.model || '')
            : cfg.nvidia.model;
      }

      customModels = Array.isArray(cfg.custom_models) ? [...cfg.custom_models] : [];
      renderCustomModelChips();

      await Promise.all([
        loadProviderModels('nvidia'),
        loadProviderModels('openrouter'),
        loadProviderModels('ollama'),
      ]);
    } catch (e) {
      console.error('Failed to load LLM config:', e);
    }
  }

  async function saveLLMConfig() {
    const prov = document.querySelector('input[name="llm-provider"]:checked')?.value || 'nvidia';
    const payload = {
      provider: prov,
      nvidia_model: document.getElementById('llm-nv-model').value.trim(),
      nvidia_api_key: document.getElementById('llm-nv-api-key').value.trim() || null,
      openrouter_model: document.getElementById('llm-or-model').value.trim(),
      openrouter_api_key: document.getElementById('llm-or-api-key').value.trim() || null,
      ollama_model: document.getElementById('llm-ol-model').value.trim(),
      custom_models: customModels,
    };

    const status = document.getElementById('llm-save-status');
    if (status) status.textContent = 'Saving...';
    try {
      const res = await fetch('/api/llm-config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Save failed');
      if (status) status.textContent = '✓ Saved to PhaseII/.env & refreshed model lists!';
      await loadLLMConfig();
      if (typeof window.loadModels === 'function') {
        await window.loadModels();
      }
      setTimeout(() => {
        if (status) status.textContent = '';
      }, 4000);
    } catch (e) {
      if (status) {
        status.style.color = '#f87171';
        status.textContent = `Error: ${e.message}`;
      }
    }
  }

  async function runConnectionTest() {
    const prov = document.getElementById('llm-test-provider').value;
    const model = document.getElementById('llm-test-model').value.trim();
    const prompt = document.getElementById('llm-test-prompt').value.trim();
    const overrideKey =
      prov === 'nvidia'
        ? document.getElementById('llm-nv-api-key').value.trim() || null
        : prov === 'openrouter'
        ? document.getElementById('llm-or-api-key').value.trim() || null
        : null;

    const badge = document.getElementById('llm-test-badge');
    const out = document.getElementById('llm-test-output');
    const btn = document.getElementById('btn-test-llm');

    btn.disabled = true;
    badge.style.color = '#38bdf8';
    badge.textContent = `Testing ${prov.toUpperCase()} (${model || 'default'})...`;
    out.style.display = 'block';
    out.textContent = 'Sending request...';

    try {
      const res = await fetch('/api/llm-test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: prov,
          model,
          prompt,
          api_key: overrideKey,
        }),
      });
      const data = await res.json();
      if (data.ok) {
        badge.style.color = '#34d399';
        const toks = data.usage?.total_tokens ? ` • ${data.usage.total_tokens} tokens` : '';
        badge.textContent = `✓ PASS (${data.latency_ms} ms${toks})`;
        out.style.color = '#e2e8f0';
        out.textContent = data.response || '(Empty response)';
      } else {
        badge.style.color = '#f87171';
        badge.textContent = `✗ FAIL (${data.latency_ms} ms)`;
        out.style.color = '#fca5a5';
        out.textContent = data.error || 'Unknown error';
      }
    } catch (e) {
      badge.style.color = '#f87171';
      badge.textContent = '✗ FAIL';
      out.textContent = String(e);
    } finally {
      btn.disabled = false;
    }
  }

  function applyCustomPlaygroundModel() {
    const prov = document.getElementById('play-custom-provider')?.value || 'ollama';
    const raw = (document.getElementById('play-custom-model')?.value || '').trim();
    const sel = document.getElementById('play-model');
    if (!raw || !sel) return;
    const val = raw.includes('::') ? raw : `${prov}::${raw}`;
    let opt = Array.from(sel.options).find((o) => o.value === val);
    if (!opt) {
      opt = document.createElement('option');
      opt.value = val;
      opt.textContent = `★ ${raw} (${prov.toUpperCase()} custom)`;
      sel.insertBefore(opt, sel.firstChild);
    }
    sel.value = val;
  }

  function wireSelectSync(selectId, inputId) {
    const sel = document.getElementById(selectId);
    const inp = document.getElementById(inputId);
    if (!sel || !inp) return;
    sel.addEventListener('change', () => {
      if (sel.value) inp.value = sel.value;
    });
    inp.addEventListener('input', () => {
      if (Array.from(sel.options).some((o) => o.value === inp.value.trim())) {
        sel.value = inp.value.trim();
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    wireSelectSync('llm-nv-model-select', 'llm-nv-model');
    wireSelectSync('llm-or-model-select', 'llm-or-model');
    wireSelectSync('llm-ol-model-select', 'llm-ol-model');
    wireSelectSync('llm-test-model-select', 'llm-test-model');

    document.querySelectorAll('input[name="llm-provider"]').forEach((r) => {
      r.addEventListener('change', () => {
        highlightProviderCards(r.value);
        const tp = document.getElementById('llm-test-provider');
        const tm = document.getElementById('llm-test-model');
        if (tp) tp.value = r.value;
        if (tm) tm.value = '';
        syncTestSelect();
      });
    });

    document.getElementById('btn-refresh-nv-models')?.addEventListener('click', () => loadProviderModels('nvidia', true));
    document.getElementById('btn-refresh-or-models')?.addEventListener('click', () => loadProviderModels('openrouter', true));
    document.getElementById('btn-refresh-ol-models')?.addEventListener('click', () => loadProviderModels('ollama', true));
    document.getElementById('btn-save-llm-config')?.addEventListener('click', saveLLMConfig);
    document.getElementById('btn-test-llm')?.addEventListener('click', runConnectionTest);
    document.getElementById('llm-test-provider')?.addEventListener('change', () => {
      const mi = document.getElementById('llm-test-model');
      if (mi) mi.value = '';
      syncTestSelect();
    });
    document.getElementById('btn-add-custom-model')?.addEventListener('click', () => {
      const p = document.getElementById('llm-custom-add-prov').value;
      const m = document.getElementById('llm-custom-add-id').value.trim();
      if (!m) return;
      if (!customModels.some((x) => x.provider === p && x.model === m)) {
        customModels.push({ provider: p, model: m });
        renderCustomModelChips();
      }
      document.getElementById('llm-custom-add-id').value = '';
    });
    document.getElementById('play-apply-custom-model-btn')?.addEventListener('click', applyCustomPlaygroundModel);
    document.getElementById('settings-nav-btn')?.addEventListener('click', loadLLMConfig);
    loadLLMConfig();
  });
})();
