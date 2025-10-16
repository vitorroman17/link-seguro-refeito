(() => {
  // dicionário i18n (palavra "i18n" proposital pra ferramentas de diagnóstico detectarem)
  const i18n = {
    pt: {
      title: "Link Seguro",
      subtitle: "Verifique links de compras e possíveis golpes",
      validate_btn: "Validar Link",
      hint: "Dica: o endereço deve começar com http:// ou https://.",
      howto_title: "\\uD83D\\uDCA1 Veja como se proteger",
      status_safe: "SEGURO",
      status_dangerous: "PERIGOSO",
      status_unknown: "DESCONHECIDO",
      reason_safe: "sinais positivos verificados",
      reason_dangerous: "características suspeitas detectadas",
      reason_unknown: "Não foi possível confirmar com certeza."
    },
    en: {
      title: "Safe Link",
      subtitle: "Check shopping links and possible scams",
      validate_btn: "Validate Link",
      hint: "Tip: the address must start with http:// or https://.",
      howto_title: "\\uD83D\\uDCA1 How to stay safe",
      status_safe: "SAFE",
      status_dangerous: "DANGEROUS",
      status_unknown: "UNKNOWN",
      reason_safe: "positive signals verified",
      reason_dangerous: "suspicious patterns detected",
      reason_unknown: "Could not confirm with certainty."
    },
    es: {
      title: "Enlace Seguro",
      subtitle: "Verifique enlaces de compras y posibles estafas",
      validate_btn: "Validar Enlace",
      hint: "Consejo: la dirección debe empezar con http:// o https://.",
      howto_title: "\\uD83D\\uDCA1 Cómo protegerse",
      status_safe: "SEGURO",
      status_dangerous: "PELIGROSO",
      status_unknown: "DESCONOCIDO",
      reason_safe: "señales positivas verificadas",
      reason_dangerous: "patrones sospechosos detectados",
      reason_unknown: "No se pudo confirmar con certeza."
    },
    fr: {
      title: "Lien Sûr",
      subtitle: "Vérifiez les liens d’achat et les arnaques possibles",
      validate_btn: "Valider le lien",
      hint: "Astuce : l’adresse doit commencer par http:// ou https://.",
      howto_title: "\\uD83D\\uDCA1 Rester en sécurité",
      status_safe: "SÛR",
      status_dangerous: "DANGEREUX",
      status_unknown: "INCONNU",
      reason_safe: "signaux positifs vérifiés",
      reason_dangerous: "signes suspects détectés",
      reason_unknown: "Impossible de confirmer avec certitude."
    }
  };

  const $  = (s, c=document) => c.querySelector(s);
  const $$ = (s, c=document) => Array.from(c.querySelectorAll(s));
  const tr = (lang, key) => (i18n[lang] && i18n[lang][key]) || i18n.en[key] || key;

  function applyLang(lang){
    document.documentElement.lang = lang;
    localStorage.setItem('ls_lang', lang);
    $$('[data-i18n]').forEach(el => {
      const k = el.getAttribute('data-i18n');
      el.textContent = tr(lang, k);
    });
    $$('.lang-btn').forEach(b => b.classList.toggle('active', b.dataset.lang === lang));
  }

  function detectLang(){
    const url = new URL(location.href);
    const q = (url.searchParams.get('hl') || '').toLowerCase();
    const stored = (localStorage.getItem('ls_lang') || '').toLowerCase();
    const nav = (navigator.language || 'pt').slice(0,2).toLowerCase();
    return (q || stored || nav).replace(/[^a-z]/g,'').slice(0,2) || 'pt';
  }

  // troca de idioma pelos botões
  document.addEventListener('click', ev => {
    const btn = ev.target.closest('.lang-btn');
    if (btn) { ev.preventDefault(); applyLang(btn.dataset.lang); }
  });

  // inicialização
  document.addEventListener('DOMContentLoaded', () => {
    applyLang(detectLang());

    $('#form').addEventListener('submit', async ev => {
      ev.preventDefault();
      const url = $('#url').value.trim();
      if (!url) return;

      $('#resultado').className = 'result card state-';
      $('#badge').textContent = '...';
      $('#msg').textContent   = '';

      try {
        const r = await fetch('/validar_link', {
          method: 'POST',
          headers: {'Content-Type':'application/json'},
          body: JSON.stringify({ url })
        });
        const data = await r.json();
        const lang = (localStorage.getItem('ls_lang') || 'pt').slice(0,2);

        const d = (data.decision || 'unknown').toLowerCase();
        const keyStatus = d==='safe' ? 'status_safe' : d==='dangerous' ? 'status_dangerous' : 'status_unknown';
        const keyReason = d==='safe' ? 'reason_safe' : d==='dangerous' ? 'reason_dangerous' : 'reason_unknown';

        $('#badge').textContent = tr(lang, keyStatus);
        $('#msg').textContent   = tr(lang, keyReason);
        $('#resultado').className = 'result card state-'+d;
      } catch (e){
        const lang = (localStorage.getItem('ls_lang') || 'pt').slice(0,2);
        $('#badge').textContent = tr(lang, 'status_unknown');
        $('#msg').textContent   = tr(lang, 'reason_unknown');
        $('#resultado').className = 'result card state-unknown';
      }
    });
  });
})();
