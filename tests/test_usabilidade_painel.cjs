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
    assert.equal(h.$$('#groupChart .group-row').length, 17, 'os 17 grupos do PCCR continuam à vista');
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
    assert.ok(h.chips().includes('Nível: Classe E'), 'chip do nível sem palavra repetida: ' + h.chips());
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

test('Decisão tornada sem efeito sai dos totais e aparece só no cartão, sem levar a resenha junto', async () => {
  const base = { validation: 'conferido', axis: 'progressao', modality: 'Vertical', group: 'MAG', category: '', merit: 'deferido', date: '2026-02-10', resenha: 'Resenha nº 403/2026', resenha_id: 'res-403', act: 'ato-403', actType: 'Portaria', lotacao: 'SEAD', page: 2, url: '' };
  const linha = (id, extra) => ({ ...base, id, process: `SEAD-PRC-2026/0${10000 + Number(id.slice(1))}`, server: `Pessoa ${id} Teste`, registration: '*****' + (10 + Number(id.slice(1))), detalhe: { classe_anterior: 'B', classe_posterior: 'C' }, ...extra });
  const rows = [linha('d1'), linha('d2'), linha('d3', { semEfeito: true }),
    linha('d4', { act: 'ato-500', resenha: 'Resenha nº 500/2026', resenha_id: 'res-500', refeito: true })];
  const boot = bootstrapFor(rows);
  boot.events = [
    { id: 'e1', act: 'ato-403', suggestedAct: '', date: '2026-03-05', type: 'Tornado sem efeito', validation: 'conferido', decisoesVinculadas: ['d3'] },
    { id: 'e2', act: 'ato-500', suggestedAct: '', date: '2026-03-08', type: 'Republicação', validation: 'conferido', decisoesVinculadas: [] }];
  const h = await load(HTML, { rows, boot });
  try {
    assert.equal(h.kpi('decisions').val, '3', 'a cancelada não conta');
    assert.equal(h.kpi('deferidos').val, '3');
    assert.equal(h.kpi('semEfeito').val, '1');
    assert.equal(h.kpi('refeitos').val, '1');
    assert.doesNotMatch(h.$('#records').textContent, /Sem efeito/i);
    await h.click('#kpis [data-card="semEfeito"]');
    assert.match(h.$('#resultCount').textContent, /^1 decisão tornada sem efeito /, 'só a cancelada, não a resenha inteira');
    assert.match(h.$('#records').textContent, /1 sem efeito/);
    assert.doesNotMatch(h.$('#records').textContent, /def\./, 'a cancelada não aparece como deferida');
    await h.click('#byProcess');
    assert.match(h.$('#records').textContent, /Sem efeito · 05\/03\/2026/);
    semErros(h);
  } finally { h.w.close(); }
});

test('Classe na Vertical: qualquer uma para qualquer outra; só classe igual fica para conferência', async () => {
  const h = await load(HTML);
  try {
    const cls = (a, b, extra) => h.w.GEDIV_LEVELS.parseVerticalLevel({ axis: 'progressao', modality: 'Vertical', merit: 'deferido', validation: 'conferido', detalhe: { classe_anterior: a, classe_posterior: b, ...extra } });
    for (const [a, b] of [['A', 'B'], ['A', 'C'], ['C', 'B'], ['D', 'B']]) assert.equal(cls(a, b).status, b, `${a} para ${b}`);
    assert.equal(cls('C', 'C').status, 'INCONSISTENTE');
    assert.equal(cls('', 'D', { classe_anterior_nao_lida: true }).status, 'D');
    assert.equal(cls('', 'D').status, 'INCONSISTENTE');
    semErros(h);
  } finally { h.w.close(); }
});

test('Grupos: STF e TEC. ADM não existem como grupo; contam em SFT e AST e as somas fecham', async () => {
  const mk = (id, group, groupExpression) => ({ id, validation: 'conferido', axis: 'progressao', modality: 'Horizontal', group, groupExpression, category: '', merit: 'deferido', date: '2026-02-10', resenha: 'Resenha nº 10/2026', resenha_id: 'r10', process: 'SEAD-PRC-2026/0000' + id.slice(1), server: 'Pessoa Teste', registration: '*****1' + id.slice(1), act: 'a1', actType: 'Portaria', lotacao: 'SEAD', page: 2, url: '' });
  const rows = [mk('g1', 'SFT', 'SFT'), mk('g2', 'PENDENTE:STF', 'STF'), mk('g3', 'AST', 'AST'), mk('g4', 'PENDENTE:TEC. ADM', 'TEC. ADM'), mk('g5', 'PENDENTE:STF', 'STF | MAG')];
  const h = await load(HTML, { rows });
  try {
    const op = h.$$('#group option').map((o) => o.textContent);
    assert.ok(op.includes('SFT · Servidores Fiscais Tributários (2)'), op.join(' / '));
    assert.ok(op.includes('AST · Técnicos Administrativos (2)'), op.join(' / '));
    assert.equal(op.filter((t) => /STF|TEC\. ADM/.test(t)).length, 0);
    assert.equal(op.reduce((n, t) => n + Number((t.match(/\((\d+)\)$/) || [0, 0])[1]), 0), 5, 'nenhuma decisão some da soma');
    semErros(h);
  } finally { h.w.close(); }
});

test('Nomes: nenhum código TS nem aviso antigo aparece na tela', async () => {
  const h = await load(HTML);
  try {
    const visivel = () => { const c = h.w.document.body.cloneNode(true); c.querySelectorAll('script,style').forEach((e) => e.remove()); return c.textContent; };
    let tudo = visivel();
    assert.equal(h.$$('#group option').filter((o) => /não informado/i.test(o.textContent)).length, 0, 'opção vazia não aparece');
    for (const v of ['vertical', 'horizontal', 'tempo', 'hoje', 'historico', 'geral']) { await h.tab(v); tudo += visivel(); }
    await h.click('#coverageOpen'); tudo += visivel();
    assert.doesNotMatch(tudo, /\bTS-0\d/);
    assert.doesNotMatch(tudo, /ABONO_PERMANENCIA|Catálogo em complementação|dependem de confirmação documental|cobertura pendente/);
    assert.match(tudo, /Anotação de Tempo de Serviço/);
    semErros(h);
  } finally { h.w.close(); }
});

// ERR-04 (22/12/2026): "se a pessoa fizer um filtro, ela vai ter que ter os dados corretos". O arquivo é comparado com
// uma conta feita aqui, direto nas linhas, sem passar pelo cálculo da tela.
async function exportar(h, tipo = 'xlsx') {
  let saida = null;
  h.w.GEDIV_EXPORT.planilha = (abas) => { saida = abas; return 'x'; };
  h.w.GEDIV_EXPORT.csv = (l) => { saida = l; return 'x'; };
  h.w.GEDIV_EXPORT.download = (c, t, nome) => { saida.nome = nome; };
  await h.click('#downloadXlsx');
  await h.click(`[data-xp="${tipo}"]`);
  return saida;
}
test('Exportar: o arquivo traz exatamente as decisões filtradas e os totais fecham', async () => {
  const h = await load(HTML);
  try {
    const casos = [
      [{}, () => true],
      [{ grupo: ['MAG', 'AST'] }, (r) => ['MAG', 'AST'].includes(r.group)],
      [{ grupo: ['MAG', 'AST'], resultado: ['indeferido'] }, (r) => ['MAG', 'AST'].includes(r.group) && r.merit === 'indeferido'],
      [{ modalidade: ['Horizontal'], resultado: ['deferido'] }, (r) => r.modality === 'Horizontal' && r.merit === 'deferido'],
      [{ subcategoria: ['TS-01', 'TS-07'] }, (r) => ['TS-01', 'TS-07'].includes(r.category)],
      [{ processo: [h.rows[3].process, h.rows[9].process] }, (r) => [h.rows[3].process, h.rows[9].process].includes(r.process)],
    ];
    for (const [filtro, ok] of casos) {
      h.w.GEDIV_FX.abrir(); await h.click('[data-fx-clear]');
      for (const [k, v] of Object.entries(filtro)) h.w.GEDIV_FX.set(k, v);
      const abas = await exportar(h), certo = h.rows.filter(ok).map((r) => r.process).sort();
      const iProc = abas[0].colunas.findIndex((c) => c.titulo === 'Processo');
      assert.deepEqual(Array.from(abas[0].linhas, (l) => l[iProc]).sort(), certo, JSON.stringify(filtro));
      const geral = abas[2].linhas[0];
      assert.equal(geral[2], certo.length);
      assert.equal(geral[3], h.rows.filter((r) => ok(r) && r.merit === 'deferido').length);
      assert.equal(abas[2].linhas.filter((l) => l[0] === 'Assunto').reduce((n, l) => n + l[2], 0), certo.length);
      assert.equal(abas[3].linhas.find((l) => l[0] === 'Decisões neste arquivo')[1], certo.length);
    }
    semErros(h);
  } finally { h.w.close(); }
});

test('Exportar: a pessoa escolhe os campos; títulos em português; sem dado não baixa', async () => {
  const h = await load(HTML);
  try {
    await h.click('#downloadXlsx'); await h.click('[data-xp="nenhum"]');
    assert.equal(h.$('[data-xp="xlsx"]').disabled, true);
    for (const c of ['servidor', 'resultado']) { const i = h.$(`[data-xp-campo="${c}"]`); i.checked = true; i.dispatchEvent(new h.w.Event('change', { bubbles: true })); }
    await h.click('#closeDialog');
    const csv = await exportar(h, 'csv');
    assert.deepEqual([...csv[0]], ['Servidor', 'Resultado'], 'a escolha vale também na próxima vez');
    assert.ok(csv.slice(1).every((l) => ['Deferido', 'Indeferido'].includes(l[1])));
    h.w.GEDIV_FX.set('processo', ['NÃO EXISTE']);
    await h.click('#downloadXlsx');
    assert.equal(h.$('[data-xp="xlsx"]').disabled, true);
    semErros(h);
  } finally { h.w.close(); }
});

test('Exportar: imagem recebe os números na ordem dos rótulos (ERR-17)', async () => {
  const h = await load(HTML);
  try {
    let c = null; h.w.GEDIV_EXPORT.png = (x) => { c = x; };
    await h.click('#downloadPng');
    assert.deepEqual(Object.keys(c.metrics), ['processes', 'resenhas', 'decisions', 'deferidos', 'indeferidos', 'refeitos', 'semEfeito']);
    assert.equal(c.metrics.deferidos, h.rows.filter((r) => r.merit === 'deferido').length);
    semErros(h);
  } finally { h.w.close(); }
});

test('Exportar: um resultado por linha e em branco o que não se aplica', async () => {
  const h = await load(HTML);
  try {
    h.rows.filter((r) => r.modality === 'Horizontal' && r.merit === 'deferido').forEach((r) => { r.detalhe = { nivel_anterior: 'III', nivel_atual: 'IV' }; });
  } finally { h.w.close(); }
  const g = await load(HTML, { rows: h.rows });
  try {
    const [d] = await exportar(g), t = Array.from(d.colunas, (c) => c.titulo);
    let v = 0, hz = 0, ts = 0;
    for (const l of d.linhas) {
      const x = Object.fromEntries(t.map((n, i) => [n, l[i]])), vazio = (...ns) => ns.forEach((n) => assert.equal(x[n], '', `${n} em ${x.Eixo} ${x.Modalidade}`));
      assert.match(x.Resultado, /^(Deferido|Indeferido)$/);
      if (x.Eixo === 'Tempo de Serviço') { ts++; vazio('Modalidade', 'Grupo ocupacional', 'Classe anterior', 'Classe nova', 'Nível anterior', 'Nível novo'); assert.ok(x['Serviço']); }
      else {
        vazio('Serviço');
        if (x.Modalidade === 'Vertical') { v++; vazio('Nível anterior', 'Nível novo'); if (x.Resultado === 'Deferido') assert.match(x['Classe nova'], /^[A-F]$/); }
        else { hz++; vazio('Classe anterior', 'Classe nova'); if (x.Resultado === 'Deferido') assert.equal(x['Nível novo'], 'IV'); }
      }
    }
    assert.ok(v && hz && ts);
    semErros(g);
  } finally { g.w.close(); }
});

test('Exportar: espelha a lista por resenha, na ordem do Diário, e o link abre na página da decisão', async () => {
  const pdf = 'https://auniao.pb.gov.br/servicos/doe/2026/outubro/diario-oficial-02-10-2026-portal.pdf';
  const mk = (id, n, page, url = pdf) => ({ id, validation: 'conferido', axis: 'progressao', modality: 'Vertical', group: 'MAG', category: '', merit: 'deferido', date: '2026-10-02', resenha: `Resenha nº ${n}/2026`, resenha_id: 'r' + n, process: 'SEAD-PRC-2026/0000' + id.slice(1), server: 'Pessoa Teste', registration: '*****11', act: 'a' + n, actType: 'RESENHA', page, url, detalhe: { classe_anterior: 'A', classe_posterior: 'B' } });
  const rows = [mk('x1', 480, 7), mk('x3', 473, 6), mk('x2', 473, 5), mk('x4', 473, 5), mk('x5', 490, 9, 'https://exemplo.invalid/a.pdf')];
  const h = await load(HTML, { rows });
  try {
    const abas = await exportar(h), nomes = Array.from(abas, (a) => a.nome), t = Array.from(abas[0].colunas, (c) => c.titulo);
    assert.deepEqual(nomes, ['Decisões', 'Por resenha', 'Totais', 'Sobre este arquivo']);
    const c = (n) => Array.from(abas[0].linhas, (l) => l[t.indexOf(n)]);
    assert.deepEqual(c('Processo').map((p) => p.slice(-1)), ['2', '4', '3', '1', '5'], 'página, depois a ordem da tabela');
    assert.deepEqual(c('Diário Oficial (abre na página)'), [`${pdf}#page=5`, `${pdf}#page=5`, `${pdf}#page=6`, `${pdf}#page=7`, 'Sem link'], 'só endereço oficial');
    const p = Array.from(abas[1].linhas, (l) => [l[1], l[4], l[5], l[9], l[10]]);
    assert.deepEqual(p, [['Resenha nº 473/2026', 3, 3, 5, `${pdf}#page=5`], ['Resenha nº 480/2026', 1, 1, 7, `${pdf}#page=7`], ['Resenha nº 490/2026', 1, 1, 9, 'Sem link']]);
    semErros(h);
  } finally { h.w.close(); }
});

test('Imagem, PDF e janela dos atos: deferidos e indeferidos separados e link na página do Diário', async () => {
  const pdf = 'https://auniao.pb.gov.br/servicos/doe/2026/outubro/diario-oficial-02-10-2026-portal.pdf';
  const mk = (id, merit, extra) => ({ id, validation: 'conferido', axis: 'progressao', modality: 'Vertical', group: 'MAG', category: '', merit, date: '2026-10-02', resenha: 'Resenha nº 473/2026', resenha_id: 'r1', process: 'SEAD-PRC-2026/0000' + id.slice(1), server: 'Pessoa ' + id, registration: '*****11', act: 'a1', actType: 'RESENHA', page: 5, url: pdf, detalhe: { classe_anterior: 'A', classe_posterior: 'B' }, ...extra });
  const rows = [mk('z1', 'deferido'), mk('z2', 'indeferido'), mk('z3', 'deferido', { semEfeito: true })], boot = bootstrapFor(rows);
  boot.events = [{ id: 'e', act: 'a1', suggestedAct: '', date: '2026-10-21', type: 'Tornado sem efeito', validation: 'conferido', decisoesVinculadas: ['z3'], ref: 'Portaria nº 210/2026', page: 3, url: pdf }];
  const h = await load(HTML, { rows, boot });
  try {
    let c = null; h.w.GEDIV_EXPORT.png = (x) => { c = x; };
    await h.click('#downloadPng');
    assert.deepEqual(Array.from(c.records[0]), ['Resenha nº 473/2026', 'Progressão Vertical', '02/10/2026', 5, 1, 1, 0, 2]);
    h.w.dispatchEvent(new h.w.Event('beforeprint'));
    assert.deepEqual(h.$$('#printReport h3').map((e) => e.textContent), ['Registros da visão selecionada (2)', 'Deferidos (1)', 'Indeferidos (1)']);
    assert.equal(h.$('#printReport a').getAttribute('href'), pdf + '#page=5');
    await h.click('#kpis [data-card="semEfeito"]'); await h.sleep(30);
    assert.match(h.$('#dialogBody').textContent, /Portaria nº 210\/2026.*Pessoa z3/);
    assert.deepEqual(h.$$('#dialogBody a').map((a) => a.getAttribute('href')), [pdf + '#page=3', pdf + '#page=5']);
    semErros(h);
  } finally { h.w.close(); }
});

test('Blocos Deferidas e Indeferidas fecham com o total, e a setinha abre cargos e o link do Diário', async () => {
  const pdf = 'https://auniao.pb.gov.br/servicos/doe/2026/outubro/diario-oficial-02-10-2026-portal.pdf';
  const rows = fixture(); rows.forEach((r, i) => { r.url = pdf; r.page = 3; r.cargo = i % 2 ? 'PROFESSOR' : 'MÉDICO'; });
  const h = await load(HTML, { rows });
  try {
    for (const [sel, mod] of [['#levelChart', 'Vertical'], ['#levelChartH', 'Horizontal']]) {
      const v = h.$$(`${sel} .dt-blocos b`).map((b) => Number(b.textContent.replace(/\D/g, ''))), rs = rows.filter((r) => r.modality === mod);
      assert.deepEqual(v, [rs.filter((r) => r.merit === 'deferido').length, rs.filter((r) => r.merit === 'indeferido').length], mod);
      assert.equal(v[0] + v[1], rs.length);
    }
    await h.click('#levelChart [data-open-level="C"]');
    const certo = rows.filter((r) => r.modality === 'Vertical' && r.merit === 'deferido' && r.detalhe.classe_posterior === 'C');
    assert.equal(h.$$('#dialogBody .dt-cargos tbody tr').reduce((n, l) => n + Number(l.lastElementChild.textContent), 0), certo.length);
    const links = h.$$('#dialogBody a');
    assert.equal(links.length, certo.length);
    assert.ok(links.every((a) => a.getAttribute('href') === pdf + '#page=3' && a.textContent === 'Página 3'));
    semErros(h);
  } finally { h.w.close(); }
});
