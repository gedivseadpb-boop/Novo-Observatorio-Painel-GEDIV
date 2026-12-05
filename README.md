# Painel Diário Oficial | GEDIV

Observatório autônomo das publicações do **Diário Oficial do Estado da Paraíba (A União)** vinculadas à cadeia **SEAD → DEREH → GEDIV** (Gerência Executiva de Concessão de Direitos e Vantagens).

Cobre exclusivamente **2 eixos**:
1. **Progressão Funcional** (`Progressão Vertical` classes `A–F` e `Progressão Horizontal` níveis `I–X`, nos 16 grupos homologados do PCCR).
2. **Tempo de Serviço/Contribuição** (catálogo fechado de 8 modalidades, incluindo Abono de Permanência).

## Arquitetura em Nuvem (Custo R$ 0,00 · Sem PC Ligado)
```
GitHub Actions (09h04 e 14h04 BRT · nuvem-diaria.yml)
  → Supabase Edge Function em São Paulo (ponte transparente sem armazenamento → A União)
  → Leitura espacial + decodificador vetorial /ToUnicode em memória + OCR localizado em dupla resolução
  → Motor controlado ASD-STE100 + travas de integridade (Nome, Matrícula, Órgão, Duplicata por Matrícula)
  → Base SQLite compactada + Planilha de Conferência e Fila Enxuta de Travados no Google Drive (GCP WIF)
  → Descarte imediato dos PDFs (nenhum Diário guardado no repositório ou Drive)
  → Painel Unificado protegido por login na Cloudflare Pages + KV (layout aprovado e 240 cores preservados)
```

## Situação Atual (05/12/2026)
| Componente | Situação |
|---|---|
| Leitura na nuvem (`nuvem-diaria.yml`, 09h04 e 14h04) | Operando via Supabase SP + GCP WIF (sem chave JSON) |
| Motor Erro 0 (`/ToUnicode` + Espacial + ASD-STE100) | Integrado em `observatorio/leitura/` com suíte de testes aprovada |
| Segurança e LGPD | Sem `.sqlite3`, PDFs, chaves ou links privados no repositório público |
| Painel Unificado (`paineldoepb.centralgestaopublica.com.br`) | **RETIDO** (`PUBLICAR_PAINEL = "0"`) até aprovação expressa da responsável |

## Documentação Operacional
- Protocolo controlado de leitura: `docs/PROTOCOLO_LEITURA_STE100_GEDIV.md`
- Operação e recuperação: `docs/OPERACAO.md` e `docs/RECUPERACAO.md`
