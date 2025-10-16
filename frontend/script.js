// === Link Seguro — script principal (com checklist dos 5 atributos) ===

// util básico
const $ = (sel) => document.querySelector(sel);

// pega elementos
const input = $('#url');
const btn   = $('#btn-validar');
const out   = $('#resultado');
const year  = $('#year');

// ano no rodapé
if (year) year.textContent = String(new Date().getFullYear());

// menu mobile
document.getElementById('navBurger')?.addEventListener('click', () => {
  document.getElementById('mainNav')?.classList.toggle('open');
});

// tecla Enter também valida
if (input) {
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      btn?.click();
    }
  });
}

// clique do botão
btn?.addEventListener('click', async () => {
  const url = (input?.value || '').trim();
  if (!url) {
    renderMessage('Por favor, informe um endereço válido.', 'unkn');
    return;
  }

  try {
    const resp = await fetch('/validar_link', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ url })
    });

    let data = null;
    try { data = await resp.json(); } catch { /* mantém null */ }

    // veredito principal
    renderDecision(data, url);

    // checklist dos 5 atributos
    renderChecklist(data, url);

  } catch (err) {
    renderMessage('Erro ao contatar o validador. Tente novamente.', 'unkn');
  }
});

// ===== Render do veredito =====
function renderDecision(apiResp, inputUrl) {
  if (!out) return;

  const decision = String(apiResp?.decision || 'unknown').toLowerCase();
  const body = document.body;

  let sevClass = 'sev-unknown';
  let badgeCls = 'unkn';
  let label = 'Desconhecido';

  if (decision === 'safe')  { sevClass = 'sev-safe';       badgeCls = 'safe'; label = 'Seguro'; }
  if (decision === 'risky' || decision === 'malicious' || decision === 'dangerous') {
    sevClass = 'sev-risky'; badgeCls = 'risk'; label = 'Perigoso';
  }
  if (decision === 'suspicious' || decision === 'attention' || decision === 'warning') {
    sevClass = 'sev-attention'; badgeCls = 'attn'; label = 'Atenção';
  }

  body.classList.remove('sev-safe', 'sev-risky', 'sev-attention', 'sev-unknown');
  body.classList.add(sevClass);

  const reasonsPos = apiResp?.extra?.positive_signals?.reasons || [];
  const reasonsNeg = apiResp?.extra?.negative_signals?.reasons || [];
  const hint = pickReasonText(decision, reasonsPos, reasonsNeg);

  out.innerHTML = `
    <p class="veredito ${badgeCls}">Veredito: ${label}</p>
    ${hint ? `<p class="explain">${hint}</p>` : ''}
  `;
}

// escolhe um texto curto de motivo (opcional)
function pickReasonText(decision, pos, neg) {
  const firstNeg = Array.isArray(neg) && neg.length ? String(neg[0]) : '';
  const firstPos = Array.isArray(pos) && pos.length ? String(pos[0]) : '';

  if (decision === 'safe') {
    return firstPos || 'TLS válido e domínio estabelecido; sem sinais de abuso.';
  }
  if (decision === 'risky' || decision === 'malicious' || decision === 'dangerous') {
    return firstNeg || 'Sinais críticos (certificado inválido, reputação negativa ou URL suspeita).';
  }
  if (decision === 'suspicious' || decision === 'attention' || decision === 'warning') {
    return firstNeg || 'Sinais mistos (domínio recente ou práticas de segurança incompletas).';
  }
  return '';
}

// render simples
function renderMessage(text, kind = 'unkn') {
  if (!out) return;
  out.innerHTML = `<p class="veredito ${kind}">${escapeHtml(text)}</p>`;
}

// ===== CHECKLIST (5 atributos) =====
function analyzeUrlPattern(inputUrl) {
  try {
    const u = new URL(inputUrl);
    const host = u.hostname || '';
    const hasIP  = /^(?:\d{1,3}\.){3}\d{1,3}$/.test(host);
    const hasAt  = inputUrl.includes('@');
    const isPuny = host.startsWith('xn--');
    const tld = host.split('.').pop() || '';
    const riskyTLDs = new Set(['top','xyz','gq','cf','tk','link','biz','work','click']);
    const tldRisk = riskyTLDs.has(tld.toLowerCase());
    const isHttps = u.protocol.toLowerCase() === 'https:';
    return { hasIP, hasAt, isPuny, tldRisk, isHttps };
  } catch {
    return { hasIP:false, hasAt:false, isPuny:false, tldRisk:false, isHttps:false };
  }
}

function pickIcon(state) {
  if (state === 'ok')  return '✓';
  if (state === 'bad') return '✗';
  return '–';
}

function buildChecklistItems(apiResp, inputUrl) {
  const items = [];
  const tls   = apiResp?.extra?.tls || {};
  const rdap  = apiResp?.extra?.rdap || {};
  const net   = apiResp?.extra?.net_error || null;
  const otx   = apiResp?.extra?.otx || {};
  const http  = apiResp?.http || {};
  const urlp  = analyzeUrlPattern(inputUrl);

  // 1) Conexão segura
  let c1_state = 'na';
  let c1_desc  = 'Não foi possível verificar.';
  if (urlp.isHttps) {
    if (typeof tls.valid === 'boolean') {
      c1_state = tls.valid ? 'ok' : 'bad';
      c1_desc  = tls.valid ? 'Tem HTTPS e certificado válido.' : 'Certificado inválido/expirado ou não corresponde.';
    } else {
      c1_state = 'ok';
      c1_desc  = 'Conexão HTTPS detectada.';
    }
  } else {
    c1_state = 'bad';
    c1_desc  = 'Sem HTTPS — navegação não é criptografada.';
  }
  items.push({ key: 'Conexão segura (HTTPS + certificado)', state: c1_state, desc: c1_desc });

  // 2) Idade do domínio (RDAP)
  let c2_state = 'na';
  let c2_desc  = 'Não foi possível obter a idade do domínio.';
  const days = typeof rdap.created_days === 'number' ? rdap.created_days : null;
  if (days !== null) {
    if (days >= 365)      { c2_state = 'ok';  c2_desc = 'Domínio estabelecido (≥ 1 ano).'; }
    else if (days <= 90)  { c2_state = 'bad'; c2_desc = 'Domínio muito novo (≤ 90 dias).'; }
    else                  { c2_state = 'na';  c2_desc = 'Domínio com poucos meses — use com cautela.'; }
  }
  items.push({ key: 'Idade do domínio', state: c2_state, desc: c2_desc });

  // 3) Reputação em listas de abuso (OTX)
  let c3_state = 'na';
  let c3_desc  = 'Não verificado em listas externas.';
  if (otx && otx.used === true) {
    const hits = Number(otx.hits || 0);
    if (hits > 0) { c3_state = 'bad'; c3_desc = 'Relatos em listas de abuso (phishing/malware).'; }
    else          { c3_state = 'ok';  c3_desc = 'Sem ocorrências em fontes consultadas.'; }
  }
  items.push({ key: 'Reputação em listas de abuso', state: c3_state, desc: c3_desc });

  // 4) Site responde (sem erro de rede)
  let c4_state = 'na';
  let c4_desc  = 'Não foi possível confirmar a resposta.';
  const status = Number(http.status || apiResp?.status || 0);
  if (net) {
    c4_state = 'bad'; c4_desc = 'Erro de rede (timeout/DNS/TLS).';
  } else if (status >= 200 && status < 400) {
    c4_state = 'ok';  c4_desc = 'Site respondeu normalmente.';
  } else if (status >= 500) {
    c4_state = 'bad'; c4_desc = 'Erro do servidor (5xx).';
  } else if (status >= 400 && status < 500) {
    c4_state = 'na';  c4_desc = 'Página específica não encontrada (4xx).';
  }
  items.push({ key: 'Site responde (sem erro de rede)', state: c4_state, desc: c4_desc });

  // 5) URL limpa (sem IP/@/homógrafo)
  let c5_state = 'ok';
  let c5_desc  = 'Sem padrões suspeitos na URL.';
  if (urlp.hasIP || urlp.hasAt || urlp.isPuny || urlp.tldRisk) {
    c5_state = 'bad';
    const flags = [];
    if (urlp.hasIP)  flags.push('IP no host');
    if (urlp.hasAt)  flags.push("'@' na URL");
    if (urlp.isPuny) flags.push('homógrafo (xn--)');
    if (urlp.tldRisk)flags.push('TLD atípico');
    c5_desc = 'Padrões suspeitos: ' + flags.join(', ') + '.';
  }
  items.push({ key: 'URL limpa (sem IP/@/homógrafo)', state: c5_state, desc: c5_desc });

  return items;
}

function renderChecklist(apiResp, inputUrl) {
  const resultado = document.getElementById('resultado');
  if (!resultado) return;

  let host = document.getElementById('checklist');
  if (!host) {
    host = document.createElement('div');
    host.id = 'checklist';
    host.className = 'checklist';
    resultado.appendChild(host);
  }

  const items = buildChecklistItems(apiResp, inputUrl);

  host.innerHTML = `
    <h3>Checklist de segurança</h3>
    <ul>
      ${items.map(it => `
        <li class="check-item ${it.state}">
          <span class="ico">${pickIcon(it.state)}</span>
          <span>
            <span class="title">${escapeHtml(it.key)}</span>
            <span class="desc">${escapeHtml(it.desc)}</span>
          </span>
        </li>
      `).join('')}
    </ul>
  `.trim();

  host.hidden = false;
}

// util para escapar HTML nas descrições
function escapeHtml(s) {
  return String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}