'use strict';
/**
 * Testes de usabilidade do Painel Unificado (camada de 02/12/2026, scripts/camada_usabilidade.py).
 * Carrega o painel em jsdom com dados 100% FICTÍCIOS (nomes terminados em "Teste", matrículas mascaradas)
 * e confere o comportamento dos filtros, cartões, lista e navegação. Não precisa de navegador.
 */
const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const { JSDOM, VirtualConsole } = require('jsdom');
const HTML = path.join(__dirname, '..', 'observatorio', 'web', 'unificado', 'index.html');

function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }
const NOMES = ['Ana', 'Bruno', 'Carla', 'Diego', 'Elisa', 'Fábio', 'Gisele', 'Hugo', 'Iara', 'João', 'Karla', 'Luís', 'Marta', 'Nuno', 'Olga', 'Paulo'];
const SOBRE = ['Silva', 'Souza', 'Lima', 'Costa', 'Rocha', 'Alves', 'Pereira', 'Gomes'];
function fixture(n = 240, seed = 7) {
  const R = rng(seed), pick = (a) => a[Math.floor(R() * a.length)];
  const grupos = ['AST', 'MAG', 'SSA', 'GAJ', 'FAP'], cats = ['TS-01', 'TS-03', 'TS-05', 'TS-07'];
  const datas = [];
  for (let m = 1; m <= 11; m++) for (const d of [5, 12, 19, 26]) datas.push(`2026-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`);
  const rows = [];
  for (let i = 0; i < n; i++) {
    const date = pick(datas), resN = 100 + Math.floor(datas.indexOf(date) * 1.5) + Math.floor(R() * 2);
    const ax = R() < 0.62 ? 'progressao' : 'tempo', mod = ax === 'progressao' ? (R() < 0.6 ? 'Vertical' : 'Horizontal') : '';
    const merit = R() < 0.7 ? 'deferido' : 'indeferido';
    const lv = ['B', 'C', 'D', 'E', 'F'][Math.floor(R() * 5)];
    const r = {
      id: 'f' + i, validation: 'conferido', axis: ax, modality: mod, group: ax === 'progressao' ? pick(grupos) : '',
      category: ax === 'tempo' ? pick(cats) : '', merit, date, resenha: `Resenha nº ${resN}/2026`, resenha_id: 'res-' + resN,
      process: `SEAD-PRC-2026/${String(10000 + i * 37).padStart(6, '0')}`, server: `${pick(NOMES)} ${pick(SOBRE)} ${pick(SOBRE)} Teste`,
      registration: '*****' + String(10 + Math.floor(R() * 89)), act: 'act-' + resN + '-' + (i % 3), actType: 'Portaria', lotacao: 'SEAD', page: 2,
      url: 'https://exemplo.invalid/doe.pdf',
    };
    if (mod === 'Vertical' && merit === 'deferido') { const f = String.fromCharCode(lv.charCodeAt(0) - 1); r.detalhe = { classe_anterior: f, classe_posterior: lv }; }
    rows.push(r);
  }
  return rows;
}
function bootstrapFor(rows) {
  return {
    rows, events: [], otherPublications: [], otherPublicationsSummary: { total: 0, abonoPermanencia: 0, porTipo: {} },
    categories: [['TS-01', 'Anotação de Tempo de Serviço/Contribuição'], ['TS-02', 'Desaverbação de Tempo de Serviço'], ['TS-03', 'Licença para Tratar de Interesses Particulares'], ['TS-04', 'Desistência de Licença de Interesse Particular'], ['TS-05', 'Licença Especial'], ['TS-06', 'Conversão de Licença Especial em Tempo de Serviço'], ['TS-07', 'Conversão de Férias'], ['ABONO_PERMANENCIA', 'Abono de Permanência']],
    groups: [], urls: {},
    meta: { version: 'Teste', verifiedAt: '2026-11-30T21:55:00', coverage: 'Dados de teste', edicoes: 10, conferidos: rows.length, pendentes: 0, rejeitados: 0, connection: { batches: 1, source: 'teste', overlaps: 0, partialCoverage: false, fullPeriodComplete: true } },
    backend: { autenticado: true, usuario: 'teste', ehAdmin: false },
    dashboard: { schemaVersion: 1, revision: '0'.repeat(64), defaultScope: 'conferido', counts: { received: rows.length, pending: 0, confirmed: rows.length, rejected: 0, otherPublications: 0, unlinkedEvents: 0 }, views: {} },
  };
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function load(htmlPath, opts = {}) {
  let html = fs.readFileSync(htmlPath, 'utf8');
  const rows = opts.rows || fixture();
  const boot = opts.boot || bootstrapFor(rows);
  const a = html.indexOf('window.GEDIV_BOOTSTRAP=');
  const m = html.indexOf('window.GEDIV_MODEL=', a);
  html = html.slice(0, a) + 'window.GEDIV_BOOTSTRAP=' + JSON.stringify(boot) + ';\n' + html.slice(m);
  const errors = [];
  const vc = new VirtualConsole();
  vc.on('jsdomError', (e) => errors.push(String((e && (e.stack || e.message)) || e).slice(0, 600)));
  vc.on('error', (e) => errors.push('console.error ' + String(e)));
  const dom = new JSDOM(html, {
    url: 'file:///painel/index.html', runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
      w.HTMLDialogElement.prototype.close = function () { this.open = false; this.dispatchEvent(new w.Event('close')); };
      w.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} });
      w.scrollTo = () => {}; w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
      w.Element.prototype.scrollIntoView = function () { w.__scrolledTo = this.id || this.className; };
      w.fetch = async () => ({ ok: false, status: 404, json: async () => ({}), text: async () => '' });
      Object.defineProperty(w, 'innerWidth', { value: opts.width || 1440, configurable: true });
    },
  });
  const w = dom.window;
  for (let i = 0; i < 80 && !w.document.querySelector('#kpis .kpi'); i++) await sleep(25);
  await sleep(80);
  const $ = (s) => w.document.querySelector(s), $$ = (s) => [...w.document.querySelectorAll(s)];
  const click = async (el) => {
    if (typeof el === 'string') el = $(el);
    if (!el) throw new Error('elemento não encontrado');
    el.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
    await sleep(15);
  };
  const tab = (v) => click($$('.tabs button').find((b) => b.dataset.view === v));
  const chips = () => $$('#activeFilters [data-remove]').filter((b) => b.dataset.remove !== 'all' && !b.classList.contains('clear-inline')).map((b) => b.textContent.replace('×', '').trim());
  const kpi = (id) => { const k = $(`#kpis [data-card="${id}"]`); return k ? { val: k.querySelector('.val')?.textContent, sub: k.querySelector('.sub')?.textContent, label: k.querySelector('.label')?.textContent, hidden: k.hidden } : null; };
  return { dom, w, $, $$, click, tab, chips, kpi, errors, rows, sleep };
}

const semErros = (h) => assert.deepEqual(h.errors, [], 'erros de script na tela');
const linhas = (h, sel) => h.$$(sel).filter((r) => !r.classList.contains('ux-off'));

test('Aba Vertical: sem chips repetidos e trocar de grupo não esvazia o gráfico', async () => {
  const h = await load(HTML);
  try {
    await h.tab('vertical');
    assert.deepEqual(h.chips(), [], 'a aba já diz que é Progressão Vertical');
    await h.click('#groupChart [data-group="AST"]');
    assert.deepEqual(h.chips(), ['AST · Técnicos Administrativos']);
    assert.equal(h.$$('#groupChart .group-row').length, 5, 'os outros grupos continuam à vista');
    await h.click('#groupChart [data-group="MAG"]');
    assert.deepEqual(h.chips(), ['MAG · Magistério'], 'clicar outro grupo troca, não soma');
    await h.click('#groupChart [data-group="MAG"]');
    assert.deepEqual(h.chips(), [], 'clicar de novo tira o filtro');
    semErros(h);
  } finally { h.w.close(); }
});

test('Filtro de nível recalcula processos e a lista de grupos', async () => {
  const h = await load(HTML);
  try {
    await h.tab('vertical');
    await h.click('#levelChart [data-level="E"]');
    const dec = Number(h.kpi('decisions').val), proc = h.kpi('processes');
    const m = proc.sub.match(/(\d+) deferidos · (\d+) indeferidos/);
    assert.ok(m, 'texto do cartão em palavras inteiras: ' + proc.sub);
    assert.ok(Number(m[1]) + Number(m[2]) <= Number(proc.val), 'deferidos + indeferidos cabem no total de processos');
    assert.ok(Number(proc.val) <= dec, 'processos recalculados com o nível');
    assert.ok(h.chips().includes('Nível E'), 'chip do nível sem palavra repetida: ' + h.chips());
    semErros(h);
  } finally { h.w.close(); }
});

test('Trocar de aba pausa filtros à vista e eles voltam na aba certa', async () => {
  const h = await load(HTML);
  try {
    await h.tab('vertical');
    await h.click('#groupChart [data-group="MAG"]');
    await h.tab('tempo');
    assert.equal(h.$$('#activeFilters .ux-paused').length, 1, 'grupo aparece como pausado');
    assert.deepEqual(h.chips(), ['MAG · Magistério pausado']);
    await h.tab('vertical');
    assert.deepEqual(h.chips(), ['MAG · Magistério'], 'filtro volta a valer na aba Vertical');
    await h.tab('tempo');
    await h.click('#activeFilters .ux-paused');
    assert.deepEqual(h.chips(), [], 'o × descarta o pausado');
    await h.tab('vertical');
    assert.deepEqual(h.chips(), [], 'descartado não volta');
    semErros(h);
  } finally { h.w.close(); }
});

test('Serviço: um por vez e Limpar tudo zera tudo', async () => {
  const h = await load(HTML);
  try {
    await h.tab('tempo');
    await h.click('#serviceBars [data-cat="TS-05"]');
    await h.click('#serviceBars [data-cat="TS-01"]');
    assert.equal(h.chips().length, 1, 'escolher outro serviço troca');
    assert.ok(h.$$('#serviceBars .service-row').length >= 4, 'serviços não somem ao filtrar');
    await h.click('#activeFilters [data-remove="all"]');
    assert.deepEqual(h.chips(), []);
    assert.match(h.$('#activeFilters').textContent, /Nenhum filtro ativo/);
    semErros(h);
  } finally { h.w.close(); }
});

test('Controles repetidos e aba Outros benefícios ficam ocultos; Desfazer no lugar de Voltar', async () => {
  const h = await load(HTML);
  try {
    for (const s of ['#clear', '#collapseBottom', '#dateActions', '.tabs [data-view="outras"]']) assert.ok(h.$(s).hidden, s + ' oculto');
    assert.match(h.$('#backView').textContent, /Desfazer/);
    semErros(h);
  } finally { h.w.close(); }
});

test('Cartões: zerados ocultos, servidores só com contagem e vocabulário único', async () => {
  const h = await load(HTML);
  try {
    await h.sleep(60);
    assert.equal(h.kpi('refeitos').hidden, true, 'Refeitos zerado fica oculto');
    assert.equal(h.kpi('semEfeito').hidden, true, 'Sem efeito zerado fica oculto');
    assert.doesNotMatch(h.kpi('decisions').sub, /serv\.|0 servidores/);
    const textos = h.$$('#kpis .sub').map((s) => s.textContent).join(' | ');
    assert.doesNotMatch(textos, /conferidas|a conferir| \d+ D · /);
    semErros(h);
  } finally { h.w.close(); }
});

test('Lista: 10 por página, ordenação e rolagem até os detalhes', async () => {
  const h = await load(HTML);
  try {
    assert.equal(h.$$('#records [data-select]').length, 10);
    assert.match(h.$('#pagination').textContent, /1–10 de/);
    const sel = h.$('#uxSort');
    sel.value = 'numero'; sel.dispatchEvent(new h.w.Event('change', { bubbles: true })); await h.sleep(15);
    const nums = h.$$('#records [data-select]').map((b) => Number((b.textContent.match(/(\d+)\/2026/) || [])[1]));
    assert.deepEqual([...nums].sort((a, b) => b - a), nums, 'ordem decrescente do número da resenha');
    await h.click(h.$$('#records [data-select]')[3]);
    assert.ok(h.$('#details').textContent.trim().length > 0, 'detalhes preenchidos');
    semErros(h);
  } finally { h.w.close(); }
});

test('Data legível e período aplicado ao escolher a data', async () => {
  const h = await load(HTML);
  try {
    assert.equal(h.$('#lastUpdated').textContent, '30/11/2026 às 21h55');
    const antes = Number(h.kpi('decisions').val);
    const f = h.$('#from'); f.value = '2026-10-01'; f.dispatchEvent(new h.w.Event('change', { bubbles: true })); await h.sleep(30);
    assert.ok(Number(h.kpi('decisions').val) < antes, 'período aplicado sem botão Aplicar');
    semErros(h);
  } finally { h.w.close(); }
});

test('Níveis zerados recolhidos e sem botão de abrir em linha zerada', async () => {
  const h = await load(HTML);
  try {
    await h.tab('vertical');
    const btn = h.$('[data-ux-zero="level"]');
    assert.ok(btn && !btn.hidden, 'há níveis zerados nos dados de teste');
    const visiveis = linhas(h, '#levelChart .group-row').length;
    await h.click(btn);
    assert.ok(linhas(h, '#levelChart .group-row').length > visiveis, 'mostra os zerados ao clicar');
    assert.match(h.$('[data-ux-zero="level"]').textContent, /Ocultar zerados/);
    assert.equal(h.$$('#levelChart .group-row').filter((r) => /—/.test(r.textContent) && r.querySelector('.lvl-open')).length, 0);
    semErros(h);
  } finally { h.w.close(); }
});
