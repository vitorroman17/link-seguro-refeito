// script.js — sem mexer no design; exige http/https; alterna seções verificar/proteger/quem
document.addEventListener('DOMContentLoaded', () => {
  const $     = (sel) => document.querySelector(sel);
  const input = $('#url') || $('#urlInput');
  const btn   = $('#btnValidar') || $('#btn-validar');
  const res   = $('#resultado');
  const out   = $('#veredito');

  // --- referências das seções (mantendo hidden no HTML) ---
  // "verificar" é o <main> que contém o formulário
  let secVerificar = document.querySelector('main.card') || document.querySelector('main');
  const secProteger = document.getElementById('proteger');
  const secQuem     = document.getElementById('quem-somos');

  // --- base de API: use <script>window.LINKSEGURO_API="https://vitorroman.com.br"</script> se precisar ---
  function apiUrl(path){
    const base = (typeof window.LINKSEGURO_API === 'string' && window.LINKSEGURO_API.trim())
      ? window.LINKSEGURO_API.trim().replace(/\/$/,'')
      : '';
    return base + path;
  }

  // ==================== UI helpers ====================
  function renderMessage(msg, sev='warn'){
    if (!res || !out) return;
    res.hidden = false;
    document.body.classList.remove('sev-safe','sev-risky','sev-attention','sev-unknown');
    document.body.classList.add(sev==='risk'?'sev-risky':sev==='safe'?'sev-safe':sev==='warn'?'sev-attention':'sev-unknown');
    out.innerHTML = `<p class="veredito ${sev==='risk'?'risk':sev==='safe'?'safe':sev==='warn'?'warn':'unkn'}">${msg}</p>`;
  }
  const esc = (s)=> String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
  const stripHtml = (html)=>{ const t=document.createElement('div'); t.innerHTML=html; return (t.textContent||'').trim(); };
  const icon = (state)=> state==='ok'?'✅':state==='bad'?'❌':'ℹ️';

  function analyzeLocal(url){
    try{
      const u = new URL(url), h=u.hostname||'';
      return { isHttps:u.protocol.toLowerCase()==='https:', host:h,
        hasIP:/^(?:\d{1,3}\.){3}\d{1,3}$/.test(h), hasAt:url.includes('@'), isPuny:h.startsWith('xn--'),
        tld:h.split('.').pop()||'' };
    }catch{ return {isHttps:false,host:'',hasIP:false,hasAt:false,isPuny:false,tld:''}; }
  }

  // ==================== Veredito ====================
  function renderDecision(data){
    if(!out) return;
    const d = String(data?.decision||'unknown').toLowerCase();
    let sev='sev-unknown', badge='unkn', label='Desconhecido', hint='';
    if(d==='safe'){ sev='sev-safe'; badge='safe'; label='Seguro'; hint='HTTPS e certificado válidos; sem sinais críticos.'; }
    else if(d==='risky'){ sev='sev-risky'; badge='risk'; label='Perigoso'; hint='Sinais críticos (certificado inválido, site não responde ou domínio muito novo).'; }
    else if(d==='suspicious'){ sev='sev-attention'; badge='warn'; label='Suspeito'; hint='Algumas evidências ausentes ou inconsistentes.'; }
    document.body.className = document.body.className.replace(/\bsev-\w+\b/g,'').trim() + ' ' + sev;
    out.innerHTML = `<p class="veredito ${badge}">Veredito: ${label}</p>${hint?`<p class="explain">${hint}</p>`:''}`;
  }

  // ==================== Checklist ====================
  function buildChecklistItems(data){
    const ex   = data?.extra || {};
    const urlI = ex.url_info || {};
    const tls  = ex.tls || {};
    const rdap = ex.rdap || {};
    const hsts = ex.hsts || {};
    const hdrs = ex.headers || {};
    const dns  = ex.dnssec || {};
    const mix  = ex.mixed || {};
    const http = data?.http || {};

    const target = urlI.final || urlI.input || '';
    const local  = analyzeLocal(target);
    const items  = [];

    items.push({ key:'URL analisada', state:'na',
      desc:`<a href="${esc(target)}" target="_blank" rel="noopener">${esc(target)}</a>`,
      src:urlI.source || 'Entrada do usuário' });

    let s2='na', d2='Não foi possível obter a idade do domínio.';
    try{
      if(local.hasIP || /^(localhost|127\.0\.0\.1)$/i.test(local.host)) d2='Não se aplica a IP/localhost.';
      else if (typeof rdap.created_days==='number'){
        const d=rdap.created_days;
        if(d>=365){ s2='ok'; d2='Domínio estabelecido (≥ 1 ano).'; }
        else if(d<=90){ s2='bad'; d2='Domínio muito novo (≤ 90 dias).'; }
        else { s2='na'; d2='Domínio com poucos meses — use com cautela.'; }
      }
    }catch{}
    items.push({ key:'Idade do domínio', state:s2, desc:d2, src: rdap.source || 'RDAP/WHOIS' });

    let s3='na', d3='Não foi possível verificar.';
    if(local.isHttps){
      if(typeof tls.valid==='boolean'){
        s3 = tls.valid ? 'ok' : 'bad';
        if(tls.valid){
          let exp = (typeof tls.days_left==='number')?` — expira em ${tls.days_left} dia(s)`:'';
          let ver = tls.tls_version?`, ${tls.tls_version}`:'';
          let iss = tls.issuer?`, emissor: ${esc(tls.issuer)}`:'';
          d3 = `HTTPS com certificado válido${ver}${iss}${exp}.`;
          if(typeof tls.days_left==='number' && tls.days_left<=30){ s3='bad'; d3=`Certificado válido mas expira em ${tls.days_left} dia(s).`; }
        } else d3='Certificado inválido/expirado ou não corresponde.';
      } else { s3='ok'; d3='Conexão HTTPS detectada.'; }
    } else { s3='bad'; d3='Sem HTTPS — navegação não é criptografada.'; }
    items.push({ key:'Conexão segura (HTTPS + certificado)', state:s3, desc:d3, src: tls.source || 'TLS handshake' });

    let s4='na', d4='Sem informações.';
    if(typeof hsts.active==='boolean'){ s4=hsts.active?'ok':'bad'; d4=hsts.active?('HSTS ativo'+(hsts.preload?' (preload)':'')+'.'):'Sem HSTS.'; }
    items.push({ key:'HSTS (força HTTPS)', state:s4, desc:d4, src: hsts.source || 'HTTP headers' });

    const pres = ['csp','xcto','refpol','xfo','permspol'].filter(k=>!!hdrs[k]).length;
    items.push({ key:'Cabeçalhos de segurança', state: pres>=3?'ok':'na',
      desc: `${pres}/5 presentes: CSP, X-Content-Type-Options, Referrer-Policy, X-Frame-Options, Permissions-Policy.`,
      src: hdrs.source || 'HTTP headers' });

    let s6='na', d6='Indisponível.'; if(typeof dns.ok==='boolean'){ s6=dns.ok?'ok':'na'; d6=dns.ok?'Domínio com DNSSEC (DS presente).':'Domínio sem DNSSEC.'; }
    items.push({ key:'DNSSEC', state:s6, desc:d6, src:dns.source || 'Cloudflare DoH' });

    let s7='ok', d7='Não detectado.'; if((mix.count|0)>0){ s7='bad'; d7=`Detectado: ${mix.count} recurso(s) http://.`; }
    items.push({ key:'Conteúdo misto', state:s7, desc:d7, src: mix.source || 'HTML scan' });

    const st = Number(http.status||0);
    let s8='na', d8='Não foi possível confirmar a resposta.'; if(st>0){ s8=(st>=200&&st<400)?'ok':'bad'; d8=`Status HTTP: ${st}.`; }
    items.push({ key:'Resposta do site (status HTTP)', state:s8, desc:d8, src:'HTTP request' });

    const risky = new Set(['top','xyz','gq','cf','tk','link','biz','work','click']);
    const fl=[]; if(local.hasIP)fl.push('IP no host'); if(local.hasAt)fl.push("'@' na URL"); if(local.isPuny)fl.push('homógrafo (xn--)'); if(risky.has(String(local.tld).toLowerCase())) fl.push('TLD atípico');
    items.push({ key:'URL limpa (sem IP/@/homógrafo)', state: fl.length?'bad':'ok', desc: fl.length?`Padrões suspeitos: ${fl.join(', ')}.`:'Sem padrões suspeitos na URL.', src:'Análise local' });

    return items;
  }

  function renderChecklist(data){
    if(!res) return; res.hidden=false;
    const host = document.getElementById('checklist'); if(!host) return;
    const items = buildChecklistItems(data);
    host.innerHTML = `
      <ul class="list-unstyled m-0">
        ${items.map(it => `
          <li>
            <span class="icon">${icon(it.state)}</span>
            <span class="text"><strong>${esc(it.key)}:</strong> ${it.desc}</span>
            <span class="fonte">Fonte: ${esc(it.src || '—')}</span>
          </li>
        `).join('')}
      </ul>
    `.trim();
  }

  function renderReportButton(data){
    const btnR = document.getElementById('btnReport'); if(!btnR) return;
    btnR.onclick = () => {
      const items = buildChecklistItems(data);
      const lines = items.map(it => `- ${it.key}: ${stripHtml(it.desc)} (Fonte: ${it.src||'—'})`);
      navigator.clipboard.writeText(`Relatório de verificação\n` + lines.join('\n'))
        .then(()=>{ btnR.textContent='Copiado!'; setTimeout(()=> btnR.textContent='Copiar relatório', 1200); });
    };
  }

  // ==================== Ação principal (validar) ====================
  function triggerValidate(){
    const url = (input?.value || '').trim();
    if (!url){ renderMessage('Por favor, informe um endereço válido.', 'warn'); return; }
    if (!/^https?:\/\//i.test(url)){ renderMessage('Inclua http:// ou https:// no início do endereço.', 'warn'); return; }

    const prev = btn ? btn.innerHTML : '';
    if (btn){ btn.disabled = true; btn.innerHTML = 'Verificando…'; }

    fetch(apiUrl('/validar_link'), {
      method:'POST', headers:{'content-type':'application/json'},
      body: JSON.stringify({ url })
    })
    .then(r => { if(!r.ok) throw new Error('HTTP '+r.status); return r.json(); })
    .then(d => { renderDecision(d); renderChecklist(d); renderReportButton(d); })
    .catch(e => { console.error('[LinkSeguro] validar_link falhou:', e); renderMessage('Erro ao contatar o validador. Tente novamente.', 'risk'); })
    .finally(()=> { if (btn){ btn.disabled=false; btn.innerHTML = prev || 'Validar Link'; } });
  }

  if (btn) btn.addEventListener('click', triggerValidate);
  if (input) input.addEventListener('keydown', e => { if(e.key==='Enter'){ e.preventDefault(); triggerValidate(); } });

  // ==================== Alternância das seções ====================
  function showSection(which){
    const all = [secVerificar, secProteger, secQuem];
    // esconde todas
    all.forEach(el => el && el.setAttribute('hidden',''));
    // mostra a escolhida
    if (which === 'proteger' && secProteger) secProteger.removeAttribute('hidden');
    else if (which === 'quem' && secQuem)    secQuem.removeAttribute('hidden');
    else if (secVerificar)                    secVerificar.removeAttribute('hidden');
  }

  // navbar
  const linkVer  = document.querySelector('a[href="#verificar"]');
  const linkProt = document.querySelector('a[href="#proteger"]');
  const linkQuem = document.querySelector('a[href="#quem-somos"]');

  if (linkVer)  linkVer.addEventListener('click',  (e)=>{ e.preventDefault(); showSection('verificar'); location.hash='#verificar'; });
  if (linkProt) linkProt.addEventListener('click', (e)=>{ e.preventDefault(); showSection('proteger'); location.hash='#proteger'; });
  if (linkQuem) linkQuem.addEventListener('click', (e)=>{ e.preventDefault(); showSection('quem');      location.hash='#quem-somos'; });

  // abrir direto por hash
  const hashOpen = () => {
    const h = location.hash.replace('#','');
    if (h === 'proteger') showSection('proteger');
    else if (h === 'quem-somos') showSection('quem');
    else showSection('verificar');
  };
  window.addEventListener('hashchange', hashOpen);
  hashOpen(); // aplica no carregamento

  // ==================== Diagnóstico rápido ====================
  window._lsDiag = async function(){
    const diag = { time:new Date().toISOString(), html_ids:{
      input:!!input, button:!!btn, resultado:!!res, veredito:!!out,
      sections:{ verificar:!!secVerificar, proteger:!!secProteger, quem:!!secQuem }
    }};
    try{
      const r = await fetch(apiUrl('/healthz'));
      diag.healthz = { ok:r.ok, status:r.status };
    }catch(e){ diag.healthz = { ok:false, err:String(e) }; }
    console.log('[LinkSeguro][diag]', diag);
    return diag;
  };

  console.log('%cLinkSeguro pronto. Rode  _lsDiag()  no console para diagnosticar.', 'color:#2f7d57;font-weight:700');
});
