/* =====================================================================
   Rumo Financeiro · código comum (rumo-financeiro.html e projecao.html)
   Os dados vêm de dados/mercado.json, gerado por scripts/coleta.py
   (GitHub Actions). Nada aqui inventa valores: campo ausente = "Não confirmado".
   ===================================================================== */
const ST = { C: ['Confirmado', 'ok'], R: ['Confirmado com ressalva', 'rs'], N: ['Não confirmado', 'nn'] };
const $ = id => document.getElementById(id);
const n = (x, c = 2) => x == null || isNaN(x) ? null : Number(x).toLocaleString('pt-BR', { minimumFractionDigits: c, maximumFractionDigits: c });
const brl = x => x == null ? null : 'R$ ' + n(x, 2);
const pct = v => v == null ? null : (v > 0 ? '+' : '') + n(v) + '%';
const cls = v => v == null ? 'nc' : v > 0 ? 'up' : v < 0 ? 'down' : 'neu';
const seta = v => v == null ? '' : v > 0 ? '▲' : v < 0 ? '▼' : '■';
const dBR = s => { if (!s) return null; const [y, m, d] = s.slice(0, 10).split('-'); return `${d}/${m}/${y}`; };
const dCurto = s => s ? dBR(s).slice(0, 5) : '';
const real = (nom, inf) => ((1 + nom / 100) / (1 + inf / 100) - 1) * 100;
const nd = '<span class="nc">Não confirmado</span>';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const mesAno = s => { if (!s) return '—'; return new Date(s + 'T12:00').toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' }); };
const mesAnoCurto = s => { if (!s) return '—'; return new Date(s + 'T12:00').toLocaleDateString('pt-BR', { month: 'short', year: 'numeric' }).replace('.', '').replace(' de ', '/'); };
const REDUZ = matchMedia('(prefers-reduced-motion: reduce)');
const cssv = k => getComputedStyle(document.documentElement).getPropertyValue(k).trim();
const dot = (s, extra = '') => `<span class="dot ${ST[s || 'N'][1]}" title="${ST[s || 'N'][0]}" ${extra}></span>`;

/* link externo com ícone "abrir" e nome da fonte */
const ICO_ABRIR = '<svg class="ico-ab" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>';
function linkFonte(link, fonte) {
  if (!link || !/^https:\/\//.test(link)) return `<span class="fonte nconf">fonte não confirmada</span>`;
  return `<a class="fonte" href="${esc(link)}" target="_blank" rel="noopener">${ICO_ABRIR}${esc(fonte || 'fonte')}</a>`;
}

/* ---------- tema Light | Dark ---------- */
function aplicarTema(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem('tema', t); } catch (e) { }
  document.querySelectorAll('.tema button').forEach(b => b.setAttribute('aria-pressed', b.dataset.t === t));
  document.dispatchEvent(new CustomEvent('tema'));
}
function iniciarTema() {
  document.querySelectorAll('.tema button').forEach(b => b.onclick = () => aplicarTema(b.dataset.t));
  aplicarTema(document.documentElement.dataset.theme || 'dark');
}

/* ---------- carga e processamento ---------- */
let D = null;
const M = {};
async function carregar(depois) {
  try {
    const r = await fetch('dados/mercado.json?v=' + Date.now(), { cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    D = await r.json();
    processar();
    depois();
  } catch (e) {
    const el = $('atualiz');
    if (el) el.textContent = 'Dados em atualização · tente recarregar em instantes';
    console.error(e);
  }
}
function processar() {
  const f = D.focus?.medianas || {};
  M.anoBase = +((D.focus?.data_ref || '').slice(0, 4) || new Date().getFullYear());
  M.ipcaFocus = Object.entries(f.IPCA || {}).map(([a, v]) => [+a, v]).sort((a, b) => a[0] - b[0]);
  M.ipcaProx = M.ipcaFocus.find(([a]) => a === M.anoBase + 1) || M.ipcaFocus.find(([a]) => a > M.anoBase);
  M.ipcaAno = M.ipcaFocus.find(([a]) => a === M.anoBase);
  M.cdi = D.macro?.cdi?.valor; M.selic = D.macro?.selic?.valor; M.ipca12 = D.macro?.ipca_12m?.valor;
  M.juroReal = (M.cdi != null && M.ipcaProx) ? real(M.cdi, M.ipcaProx[1]) : null;
  M.juroReal12 = (M.cdi != null && M.ipca12 != null) ? real(M.cdi, M.ipca12) : null;
  const T = (D.tesouro?.titulos || []).filter(t => t.taxa_compra > 0);
  const porVenc = (re, desc) => T.filter(t => re.test(t.tipo)).sort((a, b) => desc ? b.vencimento.localeCompare(a.vencimento) : a.vencimento.localeCompare(b.vencimento))[0];
  M.tSelic = porVenc(/^Tesouro Selic$/i); M.tPre = porVenc(/^Tesouro Prefixado$/i); M.tIpca = porVenc(/^Tesouro IPCA\+$/i);
  M.tPreLongo = porVenc(/^Tesouro Prefixado$/i, true); M.tIpcaLongo = porVenc(/^Tesouro IPCA\+$/i, true);
  M.ativos = D.ativos || [];
  M.byId = Object.fromEntries(M.ativos.map(a => [a.id, a]));
}
function fmtPreco(a, p = a.preco) {
  if (p == null) return null;
  if (a.id === 'ibov') return n(p, 2);
  if (a.id === 'usd') return 'R$ ' + n(p, 4);
  return brl(p);
}
/* data/hora da coleta e situação do pregão */
function textoAtualizacao() {
  const m = D.mercado || {}, ib = M.byId.ibov;
  const dRef = ib?.data_ref || m.ultima_sessao_valida;
  const dia = dRef ? new Date(dRef + 'T12:00').toLocaleDateString('pt-BR', { weekday: 'long' }) : '';
  const g = new Date(D.gerado_em).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  const parcial = m.situacao === 'aberto' && ib?.intradiario;
  return {
    fech: parcial ? `Pregão de ${dia}, ${dCurto(dRef)} · valores parciais` : `Fechamento de ${dia}, ${dCurto(dRef)}`,
    atual: `Atualizado em ${g.replace(',', ' às')}`,
    parcial
  };
}
const AVISO = 'Este painel tem finalidade exclusivamente educacional e informativa. Os dados são provenientes das fontes identificadas e podem apresentar atrasos ou limitações. As análises e alocações são referências gerais, não recomendações individualizadas de investimento. Este conteúdo não substitui a avaliação do perfil de risco, dos objetivos e da situação financeira de cada investidor.';
