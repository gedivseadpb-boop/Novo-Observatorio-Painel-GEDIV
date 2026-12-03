// Porta no Brasil do Observatório GEDIV.
//
// O site do Diário Oficial (auniao.pb.gov.br) aceita acesso "somente a partir do Brasil
// ou da rede interna". Esta função roda no Supabase em São Paulo e repassa ao GitHub
// Actions o que o site devolve, sem guardar nada: nenhum arquivo, banco ou registro do
// conteúdo. Ela se identifica com o mesmo agente do robô e só acessa esse único site.
//
// Quem pode usar: só execuções do GitHub Actions do repositório do Observatório. Cada
// chamada traz o token de identidade (OIDC) que o próprio GitHub emite para a execução,
// e a função confere emissor, público e repositório antes de buscar qualquer coisa.
import { createRemoteJWKSet, jwtVerify } from "npm:jose@5.9.6";

const EMISSOR = "https://token.actions.githubusercontent.com";
const PUBLICO = "observatorio-gediv-porta";
const REPOSITORIO = "gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV";
const SERVIDOR = "auniao.pb.gov.br";
const AGENTE =
  "ObservatorioGEDIV/0.2 (+https://github.com/gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV)";
const MAX_REDIRECIONAMENTOS = 5;
const TEMPO_LIMITE_MS = 120_000;

const chaves = createRemoteJWKSet(new URL(`${EMISSOR}/.well-known/jwks`));

function resposta(status: number, motivo: string): Response {
  return new Response(JSON.stringify({ ok: false, motivo }), {
    status,
    headers: { "content-type": "application/json", "x-porta-regiao": Deno.env.get("SB_REGION") ?? "" },
  });
}

async function identidadeValida(req: Request): Promise<boolean> {
  const cabecalho = req.headers.get("authorization") ?? "";
  const token = cabecalho.startsWith("Bearer ") ? cabecalho.slice(7) : "";
  if (!token) return false;
  try {
    const { payload } = await jwtVerify(token, chaves, { issuer: EMISSOR, audience: PUBLICO });
    return payload.repository === REPOSITORIO;
  } catch {
    return false;
  }
}

function enderecoPermitido(texto: string): URL | null {
  try {
    const url = new URL(texto);
    if (url.protocol !== "https:" || url.hostname !== SERVIDOR || url.username || url.password) return null;
    if (url.port && url.port !== "443") return null;
    return url;
  } catch {
    return null;
  }
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return resposta(405, "use POST");
  if (!(await identidadeValida(req))) return resposta(401, "identidade do GitHub ausente ou inválida");

  let pedido: { url?: string; transparente?: boolean };
  try {
    pedido = await req.json();
  } catch {
    return resposta(400, "corpo inválido");
  }
  let alvo = enderecoPermitido(pedido.url ?? "");
  if (!alvo) return resposta(400, "endereço fora do Diário Oficial");

  const controle = new AbortController();
  const relogio = setTimeout(() => controle.abort(), TEMPO_LIMITE_MS);
  try {
    if (pedido.transparente === true) {
      // Modo usado pelo robô de leitura: um único acesso, devolvido com o código e os cabeçalhos do próprio site
      // (inclusive redirecionamentos e recusas). Assim o robô aplica as mesmas regras de sempre: robots.txt em
      // cada salto, limite de redirecionamentos, conferência de tamanho e recusa sem insistir.
      const r = await fetch(alvo, {
        headers: { "User-Agent": AGENTE, Accept: "*/*" },
        redirect: "manual",
        signal: controle.signal,
      });
      const cabecalhos = new Headers();
      for (const nome of ["content-type", "last-modified", "etag", "location", "retry-after", "content-range"]) {
        const valor = r.headers.get(nome);
        if (valor) cabecalhos.set(nome, valor);
      }
      const tamanho = r.headers.get("content-length");
      if (tamanho) cabecalhos.set("x-porta-content-length", tamanho);
      cabecalhos.set("x-porta-status-origem", String(r.status));
      cabecalhos.set("x-porta-regiao", Deno.env.get("SB_REGION") ?? "");
      return new Response(r.status === 204 || r.status === 304 ? null : r.body, { status: r.status, headers: cabecalhos });
    }
    for (let saltos = 0; saltos <= MAX_REDIRECIONAMENTOS; saltos++) {
      const r = await fetch(alvo, {
        headers: { "User-Agent": AGENTE, Accept: "*/*" },
        redirect: "manual",
        signal: controle.signal,
      });
      if (r.status >= 300 && r.status < 400 && r.headers.get("location")) {
        await r.body?.cancel();
        const proximo = enderecoPermitido(new URL(r.headers.get("location")!, alvo).toString());
        if (!proximo) return resposta(502, "o site redirecionou para fora do Diário Oficial");
        alvo = proximo;
        continue;
      }
      const cabecalhos = new Headers();
      for (const nome of ["content-type", "content-length", "last-modified", "etag"]) {
        const valor = r.headers.get(nome);
        if (valor) cabecalhos.set(nome, valor);
      }
      cabecalhos.set("x-porta-status-origem", String(r.status));
      cabecalhos.set("x-porta-url-final", alvo.toString());
      cabecalhos.set("x-porta-regiao", Deno.env.get("SB_REGION") ?? "");
      return new Response(r.body, { status: r.ok ? 200 : 502, headers: cabecalhos });
    }
    return resposta(502, "redirecionamentos demais");
  } catch (erro) {
    const nome = erro instanceof Error ? erro.name : "erro";
    return resposta(504, `falha ao acessar o Diário Oficial (${nome})`);
  } finally {
    clearTimeout(relogio);
  }
});
