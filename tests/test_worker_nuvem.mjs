// Testes do nuvem/cloudflare/_worker.js com o Node (sem npm): endereço oficial x endereço de teste (staging).
// Rodar: node --test tests/test_worker_nuvem.mjs
// Opcional: GEDIV_WORKER_ANTERIOR=<caminho do _worker.js anterior> compara as respostas do endereço oficial,
// byte a byte, com as do programa anterior (o teste em Python faz isso a partir do histórico do Git).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const AQUI = path.dirname(fileURLToPath(import.meta.url));
const WORKER = path.join(AQUI, "..", "nuvem", "cloudflare", "_worker.js");

async function carregar(arquivo) {
  const codigo = readFileSync(arquivo, "utf-8");
  return (await import("data:text/javascript;base64," + Buffer.from(codigo).toString("base64"))).default;
}

// Mesmo vetor do tests/test_nuvem_cloudflare.py (hash calculado pelo Python): pimenta-fixa / senha-correta-123.
const USUARIO = {
  nome: "Ylena <Teste>",
  sal: Buffer.from(new Uint8Array(16).fill(7)).toString("base64"),
  iteracoes: 20000,
  hash: "lD3wEQ92XgUQIqplW/83PKYK2/3jjqLz+dCqFW2n4zs=",
  ativo: true,
};
const OFICIAL = "https://observatorio-gediv-pb.pages.dev";
const TESTE = "https://staging.observatorio-gediv-pb.pages.dev";
const PAINEL = '<html><body>PAINEL OFICIAL <script>var n="__GEDIV_USUARIO_NOME__"</script></body></html>';
const PAINEL_TESTE = '<html><body>VERSAO DE TESTE <script>var n="__GEDIV_USUARIO_NOME__"</script></body></html>';

function env(chaves) {
  const kv = new Map(Object.entries({ "usuario:ylena": JSON.stringify(USUARIO), ...chaves }));
  return {
    PIMENTA_SENHA: "pimenta-fixa",
    SEGREDO_SESSAO: "segredo-de-teste",
    GEDIV: {
      async get(k, tipo) {
        const v = kv.has(k) ? kv.get(k) : null;
        return v !== null && tipo === "json" ? JSON.parse(v) : v;
      },
    },
  };
}

const TODAS = {
  "painel:index.html": PAINEL,
  "painel:estado.json": '{"estado":"PUBLICO"}',
  "staging:index.html": PAINEL_TESTE,
  "staging:estado.json": '{"estado":"TESTE"}',
};

async function entrar(worker, origem, e) {
  const form = new FormData();
  form.set("usuario", "ylena");
  form.set("senha", "senha-correta-123");
  const r = await worker.fetch(new Request(origem + "/login", { method: "POST", body: form }), e);
  assert.equal(r.status, 303);
  return r.headers.get("Set-Cookie").split(";")[0];
}

function pedir(worker, origem, rota, e, cookie) {
  return worker.fetch(new Request(origem + rota, { headers: cookie ? { Cookie: cookie } : {} }), e);
}

test("endereço oficial: entrega painel:*, nunca staging:*", async () => {
  const w = await carregar(WORKER);
  const e = env(TODAS);
  const c = await entrar(w, OFICIAL, e);
  const r = await pedir(w, OFICIAL, "/", e, c);
  assert.equal(r.status, 200);
  const corpo = await r.text();
  assert.match(corpo, /PAINEL OFICIAL/);
  assert.doesNotMatch(corpo, /VERSAO DE TESTE/);
  assert.match(corpo, /"Ylena \\u003cTeste>"/);
  const est = await pedir(w, OFICIAL, "/estado-publicacao.json", e, c);
  assert.equal(await est.text(), '{"estado":"PUBLICO"}');
});

test("endereço oficial sem painel: não cai na versão de teste", async () => {
  const w = await carregar(WORKER);
  const e = env({ "staging:index.html": PAINEL_TESTE, "staging:estado.json": "{}" });
  const c = await entrar(w, OFICIAL, e);
  const r = await pedir(w, OFICIAL, "/", e, c);
  assert.equal(r.status, 503);
  assert.match(await r.text(), /Painel ainda não enviado pelo computador da GEDIV/);
  assert.equal((await pedir(w, OFICIAL, "/estado-publicacao.json", e, c)).status, 404);
});

test("endereço de teste: mesmo login, entrega staging:* e nunca painel:*", async () => {
  const w = await carregar(WORKER);
  const e = env(TODAS);
  const c = await entrar(w, TESTE, e);
  const r = await pedir(w, TESTE, "/", e, c);
  assert.equal(r.status, 200);
  const corpo = await r.text();
  assert.match(corpo, /VERSAO DE TESTE/);
  assert.doesNotMatch(corpo, /PAINEL OFICIAL/);
  assert.equal(r.headers.get("X-Robots-Tag"), "noindex, nofollow");
  const est = await pedir(w, TESTE, "/estado-publicacao.json", e, c);
  assert.equal(await est.text(), '{"estado":"TESTE"}');
});

test("endereço de teste sem envio: 'Versão de teste ainda não enviada'", async () => {
  const w = await carregar(WORKER);
  const e = env({ "painel:index.html": PAINEL, "painel:estado.json": "{}" });
  const c = await entrar(w, TESTE, e);
  const r = await pedir(w, TESTE, "/", e, c);
  assert.equal(r.status, 503);
  const corpo = await r.text();
  assert.match(corpo, /Versão de teste ainda não enviada/);
  assert.doesNotMatch(corpo, /PAINEL OFICIAL/);
  assert.equal((await pedir(w, TESTE, "/estado-publicacao.json", e, c)).status, 404);
});

test("endereço de teste: noindex em toda resposta, inclusive redirecionamentos e login", async () => {
  const w = await carregar(WORKER);
  const e = env(TODAS);
  for (const rota of ["/", "/login", "/entrar", "/sair", "/favicon.ico", "/qualquer"]) {
    const r = await pedir(w, TESTE, rota, e);
    assert.equal(r.headers.get("X-Robots-Tag"), "noindex, nofollow", rota);
  }
  const semSessao = await pedir(w, TESTE, "/", e);
  assert.equal(semSessao.status, 303);
  assert.equal(semSessao.headers.get("Location"), TESTE + "/login");
});

test("sem segredos (preview não configurado): 'Observatório em configuração.'", async () => {
  const w = await carregar(WORKER);
  const e = env(TODAS);
  delete e.PIMENTA_SENHA;
  const r = await pedir(w, TESTE, "/", e);
  assert.equal(r.status, 503);
  assert.equal(r.headers.get("X-Robots-Tag"), "noindex, nofollow");
});

const ANTERIOR = process.env.GEDIV_WORKER_ANTERIOR;
test("endereço oficial: respostas byte a byte iguais às do programa anterior", { skip: !ANTERIOR && "sem o _worker.js anterior" }, async () => {
  const novo = await carregar(WORKER);
  const velho = await carregar(ANTERIOR);
  const agora = Date.now;
  Date.now = () => 1767225600000;               // mesma hora nos dois (o cookie leva o prazo)
  try {
    const casos = [
      ["GET", "/", false], ["GET", "/login", false], ["GET", "/entrar", false], ["GET", "/sair", false],
      ["GET", "/favicon.ico", false], ["GET", "/x", false], ["POST", "/login", false],
      ["GET", "/", true], ["GET", "/index.html", true], ["GET", "/login", true],
      ["GET", "/estado-publicacao.json", true], ["GET", "/x", true],
    ];
    for (const chaves of [TODAS, { "staging:index.html": PAINEL_TESTE }]) {
      for (const [metodo, rota, logado] of casos) {
        const respostas = [];
        for (const w of [velho, novo]) {
          const e = env(chaves);
          const c = logado ? await entrar(w, OFICIAL, e) : undefined;
          let pedido;
          if (metodo === "POST") {
            const f = new FormData();
            f.set("usuario", "ylena");
            f.set("senha", "senha-correta-123");
            pedido = new Request(OFICIAL + rota, { method: "POST", body: f });
          } else {
            pedido = new Request(OFICIAL + rota, { headers: c ? { Cookie: c } : {} });
          }
          const r = await w.fetch(pedido, e);
          respostas.push({ status: r.status, headers: [...r.headers.entries()], corpo: await r.text() });
        }
        assert.deepEqual(respostas[1], respostas[0], `${metodo} ${rota} logado=${logado}`);
      }
    }
  } finally {
    Date.now = agora;
  }
});

// 03/12/2026: no Chrome, a tela de login tem "Referrer-Policy: no-referrer", e por isso o formulário chega com
// "Origin: null". O login no endereço próprio respondia "origem recusada". Continua recusando pedidos de outro site.
async function postarLogin(worker, endereco, cabecalhos) {
  const f = new FormData();
  f.set("usuario", "ylena");
  f.set("senha", "senha-correta-123");
  return worker.fetch(new Request(endereco + "/login", { method: "POST", body: f, headers: cabecalhos }), env(TODAS));
}

test("login: Chrome manda Origin null do próprio site e entra (endereço próprio e provisório)", async () => {
  const w = await carregar(WORKER);
  for (const endereco of ["https://paineldoepb.centralgestaopublica.com.br", OFICIAL, TESTE]) {
    for (const cab of [
      { Origin: "null", "Sec-Fetch-Site": "same-origin" },
      { Origin: endereco, "Sec-Fetch-Site": "same-origin" },
      { Origin: endereco },
      { Origin: "null" },
      {},
    ]) {
      const r = await postarLogin(w, endereco, cab);
      assert.equal(r.status, 303, `${endereco} ${JSON.stringify(cab)}`);
    }
  }
});

test("login: pedido vindo de outro site continua recusado", async () => {
  const w = await carregar(WORKER);
  const endereco = "https://paineldoepb.centralgestaopublica.com.br";
  for (const cab of [
    { Origin: "https://outro-site.example", "Sec-Fetch-Site": "cross-site" },
    { Origin: "https://outro-site.example" },
    { Origin: "null", "Sec-Fetch-Site": "cross-site" },
    { Origin: "null", "Sec-Fetch-Site": "same-site" },
    { Origin: OFICIAL, "Sec-Fetch-Site": "cross-site" },
    { "Sec-Fetch-Site": "cross-site" },
  ]) {
    const r = await postarLogin(w, endereco, cab);
    assert.equal(r.status, 403, JSON.stringify(cab));
    assert.equal(r.headers.get("Set-Cookie"), null);
  }
});
