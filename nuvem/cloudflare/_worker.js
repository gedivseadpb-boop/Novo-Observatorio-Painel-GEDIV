// Observatório de Dados GEDIV na Cloudflare (D-47, 02/12/2026).
//
// Um único programa, gratuito (plano Free, sem cartão), que:
//   - mostra a tela de login a quem não entrou;
//   - confere usuário e senha AQUI, no servidor (senha nunca vai em texto ao armazenamento);
//   - depois do login, entrega o painel guardado no armazenamento KV (enviado pelo PC após cada coleta).
// Não há SSO, recuperação de senha nem cadastro pela página: as contas são criadas no PowerShell
// (python -m observatorio.nuvem usuario criar ...). Nenhum dado vem embutido neste arquivo.
//
// Armazenamento (KV, ligação GEDIV):
//   usuario:<login>      {"nome","sal","iteracoes","hash","ativo"}  (hash = PBKDF2-SHA256 de HMAC(pimenta, senha))
//   pagina:login.html    tela de login (com a logomarca original, sem alteração)
//   painel:index.html    painel aprovado com os dados confirmados (só os 2 eixos)
//   painel:estado.json   estado da publicação
//   staging:index.html   versão de TESTE do painel (só no endereço staging.<projeto>.pages.dev, mesmo login)
//   staging:estado.json  estado da versão de teste
// Segredos (variáveis cifradas do projeto): SEGREDO_SESSAO (assina o cookie) e PIMENTA_SENHA.

const COOKIE = "gediv_sessao";
const DURACAO_S = 12 * 3600;
const LOGIN_RE = /^[a-z0-9._-]{3,40}$/;
const enc = new TextEncoder();

const CABECALHOS = {
  "Cache-Control": "no-store",
  "X-Frame-Options": "DENY",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Robots-Tag": "noindex, nofollow",
  "Strict-Transport-Security": "max-age=31536000",
};

function resposta(corpo, status = 200, tipo = "text/html; charset=utf-8", extra = {}) {
  return new Response(corpo, { status, headers: { ...CABECALHOS, "Content-Type": tipo, ...extra } });
}

function b64url(bytes) {
  let s = "";
  for (const b of new Uint8Array(bytes)) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function deB64(s) {
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function iguais(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

async function hmac(chave, texto) {
  const k = await crypto.subtle.importKey("raw", enc.encode(chave), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(texto)));
}

async function hashSenha(env, senha, salB64, iteracoes) {
  const material = await hmac(env.PIMENTA_SENHA, senha);
  const k = await crypto.subtle.importKey("raw", material, "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: deB64(salB64), iterations: iteracoes }, k, 256);
  return btoa(String.fromCharCode(...new Uint8Array(bits)));
}

async function lerUsuario(env, login) {
  if (!LOGIN_RE.test(login)) return null;
  const u = await env.GEDIV.get("usuario:" + login, "json");
  return u && u.ativo !== false ? u : null;
}

async function assinatura(env, login, exp, marca) {
  return b64url(await hmac(env.SEGREDO_SESSAO, `${login}|${exp}|${marca}`));
}

function lerCookie(request) {
  const c = request.headers.get("Cookie") || "";
  for (const parte of c.split(";")) {
    const [k, ...v] = parte.trim().split("=");
    if (k === COOKIE) return v.join("=");
  }
  return "";
}

// Sessão válida = assinatura certa, dentro do prazo, conta ainda ativa e com a mesma senha.
async function sessao(request, env) {
  const bruto = lerCookie(request);
  const partes = bruto.split("~");
  if (partes.length !== 3) return null;
  const [login, expTxt, sig] = partes;
  const exp = Number(expTxt);
  if (!Number.isFinite(exp) || exp < Date.now() / 1000) return null;
  const u = await lerUsuario(env, login);
  if (!u) return null;
  const esperado = await assinatura(env, login, exp, u.hash.slice(0, 16));
  return iguais(sig, esperado) ? { login, nome: u.nome } : null;
}

function escapar(t) {
  return String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const LOGIN_RESERVA = `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Observatório de Dados da GEDIV</title></head><body style="font-family:system-ui,sans-serif;max-width:360px;margin:12vh auto;padding:0 16px"><h1 style="font-size:20px">Observatório de Dados da GEDIV</h1><form method="post" action="/login"><p><label>Usuário<br><input name="usuario" autocomplete="username" required style="width:100%"></label></p><p><label>Senha<br><input name="senha" type="password" autocomplete="current-password" required style="width:100%"></label></p>{{ERRO}}<p><button type="submit">Entrar</button></p></form></body></html>`;

async function paginaLogin(env, erro = "", status = 200) {
  const modelo = (await env.GEDIV.get("pagina:login.html")) || LOGIN_RESERVA;
  const aviso = erro ? `<p class="erro" role="alert">${escapar(erro)}</p>` : "";
  return resposta(modelo.replace("{{ERRO}}", aviso), status);
}

// Só aceita o formulário enviado pelo próprio site. O Chrome manda "Origin: null" quando a tela de login tem
// "Referrer-Policy: no-referrer" (03/12/2026: o login no endereço próprio respondia "origem recusada"); nesse
// caso vale o "Sec-Fetch-Site", que o navegador preenche e nenhuma página consegue mudar.
function doProprioSite(request) {
  const site = request.headers.get("Sec-Fetch-Site");
  if (site && site !== "same-origin" && site !== "none") return false;
  const origem = request.headers.get("Origin");
  return !origem || origem === "null" || origem === new URL(request.url).origin;
}

async function entrar(request, env) {
  if (!doProprioSite(request)) return resposta("origem recusada", 403, "text/plain; charset=utf-8");
  let form;
  try { form = await request.formData(); } catch { return paginaLogin(env, "Preencha usuário e senha.", 400); }
  const login = String(form.get("usuario") || "").trim().toLowerCase();
  const senha = String(form.get("senha") || "");
  const u = senha ? await lerUsuario(env, login) : null;
  // Mesmo trabalho com usuário inexistente, para não revelar quem existe.
  const sal = u ? u.sal : "AAAAAAAAAAAAAAAAAAAAAA==";
  const iteracoes = u ? u.iteracoes : 20000;
  const calculado = await hashSenha(env, senha || "-", sal, iteracoes);
  if (!u || !iguais(calculado, u.hash)) {
    await new Promise((r) => setTimeout(r, 1000)); // freia tentativas repetidas (não conta tempo de CPU)
    return paginaLogin(env, "Usuário ou senha incorretos.", 401);
  }
  const exp = Math.floor(Date.now() / 1000) + DURACAO_S;
  const valor = `${login}~${exp}~${await assinatura(env, login, exp, u.hash.slice(0, 16))}`;
  return new Response(null, {
    status: 303,
    headers: { ...CABECALHOS, Location: "/", "Set-Cookie": `${COOKIE}=${valor}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${DURACAO_S}` },
  });
}

function sair() {
  return new Response(null, {
    status: 303,
    headers: { ...CABECALHOS, Location: "/login", "Set-Cookie": `${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0` },
  });
}

// Endereço oficial: painel:*. Endereço de teste (staging.<projeto>.pages.dev, deploy com --branch staging): staging:*.
const OFICIAL = {
  painel: "painel:index.html",
  estado: "painel:estado.json",
  ausente: "<p>Painel ainda não enviado pelo computador da GEDIV.</p><p><a href=\"/sair\">Sair</a></p>",
};
const TESTE = {
  painel: "staging:index.html",
  estado: "staging:estado.json",
  ausente: "<p>Versão de teste ainda não enviada.</p><p><a href=\"/sair\">Sair</a></p>",
};

function ehTeste(url) {
  return url.hostname.startsWith("staging.");
}

// Respostas do endereço de teste: sempre fora de buscadores (também nos redirecionamentos).
function semIndexar(r) {
  const h = new Headers(r.headers);
  h.set("X-Robots-Tag", "noindex, nofollow");
  return new Response(r.body, { status: r.status, statusText: r.statusText, headers: h });
}

async function atender(request, env, chaves) {
  if (!env.GEDIV || !env.SEGREDO_SESSAO || !env.PIMENTA_SENHA) {
    return resposta("Observatório em configuração.", 503, "text/plain; charset=utf-8");
  }
  const url = new URL(request.url);
  const rota = url.pathname;
  if ((rota === "/login" || rota === "/entrar") && request.method === "POST") return entrar(request, env);
  if (rota === "/entrar") return Response.redirect(url.origin + "/login", 303);
  if (rota === "/sair") return sair();
  if (rota === "/favicon.ico") return new Response(null, { status: 204, headers: CABECALHOS });
  const quem = await sessao(request, env);
  if (!quem) {
    if (rota === "/login") return paginaLogin(env);
    return Response.redirect(url.origin + "/login", 303);   // sem sessão, tudo leva ao /login
  }
  if (rota === "/login") return Response.redirect(url.origin + "/", 303);
  if (rota === "/" || rota === "/index.html") {
    const painel = await env.GEDIV.get(chaves.painel);
    if (!painel) return resposta(chaves.ausente, 503);
    // nome de quem entrou no lugar do botão "Acesso gerencial" (texto JSON; "<" escapado para não fechar o script)
    const nome = JSON.stringify(String(quem.nome || quem.login)).replace(/</g, "\\u003c");
    return resposta(painel.replace('"__GEDIV_USUARIO_NOME__"', nome));
  }
  if (rota === "/estado-publicacao.json") {
    const estado = await env.GEDIV.get(chaves.estado);
    return resposta(estado || "{}", estado ? 200 : 404, "application/json; charset=utf-8");
  }
  return resposta("Página não encontrada.", 404, "text/plain; charset=utf-8");
}

export default {
  async fetch(request, env) {
    if (ehTeste(new URL(request.url))) return semIndexar(await atender(request, env, TESTE));
    return atender(request, env, OFICIAL);
  },
};
