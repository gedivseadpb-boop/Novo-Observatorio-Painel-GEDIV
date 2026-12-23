"""Controles geométricos adicionais da evidência processo_impresso (dados fictícios).

Rodar: PYTHONPATH=<codigo> python -P -m unittest <este arquivo>
"""
import hashlib, tempfile, unittest
from pathlib import Path
from observatorio.gerencias.gediv.classificador import classificar

ABERTURA = ("SECRETARIA DE ESTADO DA ADMINISTRAÇÃO RESENHA Nº : 924/2026\n"
            "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS EXPEDIENTE DO DIA : 08-01-2026\n"
            "GERÊNCIA EXECUTIVA DE CONCESSÃO DE DIREITOS E VANTAGENS\n"
            "O Secretário decidiu os Processos de PROGRESSÃO FUNCIONAL HORIZONTAL do Grupo GAJ:\n")
L1 = ("SAD-PSE-2099/90001", "900001-1"); L2 = ("SAD-PSE-2099/90002", "900002-2"); ALVO = ("SAD-PSE-209990005", "900005-5")
TEXTO = (ABERTURA + "DEFERIDOS:\nNº Processo Matricula Nome Cargo Niv. Ant. Atual\n"
         + "\n".join(f"{a} {b} PESSOA FICTICIA POLICIAL PENAL II III" for a, b in (L1, L2, ALVO)) + "\nPUBLIQUE-SE")


def grade(c, x, topo, linhas, larg=150, alt=14, moldura=True):
    """Desenha uma grade de duas colunas com retângulos nativos (como o DOE)."""
    for i, (a, b) in enumerate(linhas):
        c.drawString(x + 2, topo - alt * (i + 1) + 3, a); c.drawString(x + larg / 2 + 2, topo - alt * (i + 1) + 3, b)
    n = len(linhas); base = topo - alt * n
    if moldura:
        c.rect(x, base, larg, alt * n); c.rect(x + larg / 2 - .2, base, .4, alt * n)
        for k in range(1, n): c.rect(x, topo - alt * k - .2, larg, .4)
    else:
        c.line(x, topo, x + larg, topo); c.line(x, base, x + larg, base); c.line(x, base, x, topo)
        c.line(x + larg, base, x + larg, topo); c.line(x + larg / 2, base, x + larg / 2, topo)
        for k in range(1, n): c.line(x, topo - alt * k, x + larg, topo - alt * k)


def evidencias(desenho):
    from reportlab.pdfgen.canvas import Canvas
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "t.pdf"; c = Canvas(str(p), pagesize=(400, 400), invariant=1); c.setFont("Helvetica", 7)
        desenho(c); c.save()
        r = classificar([(1, TEXTO)], hashlib.sha256(p.read_bytes()).hexdigest(), pdf_evidencia=p)
    return (sum("processo_impresso" in d.detalhe for d in r.decisoes), len(r.decisoes),
            sum(bool(d.processo) for d in r.decisoes), [d.id for d in r.decisoes])


CAB = ("Processo", "Matricula")


class Adversarial(unittest.TestCase):
    def test_controle_grade_propria(self):
        self.assertEqual(evidencias(lambda c: grade(c, 20, 380, [CAB, L1, L2, ALVO]))[:3], (1, 3, 2))

    def test_grade_vizinha_na_outra_coluna_nao_atrapalha(self):
        def d(c):
            grade(c, 20, 380, [CAB, L1, L2, ALVO]); grade(c, 220, 380, [CAB, ("SAD-PSE-2099/90009", "900009-9")])
        self.assertEqual(evidencias(d)[:3], (1, 3, 2))

    def test_linha_em_grade_sem_cabecalho_na_coluna_ao_lado(self):
        # Cabeçalho na coluna esquerda; linha alvo numa grade solta à direita: não herda.
        def d(c):
            grade(c, 20, 380, [CAB, L1, L2]); grade(c, 220, 380, [ALVO])
        self.assertEqual(evidencias(d)[0], 0)

    def test_grade_colada_com_cabecalho_documento(self):
        def d(c):
            grade(c, 20, 380, [CAB, L1, L2]); grade(c, 20, 380 - 14 * 3, [("Nº do Documento", "Matricula"), ALVO])
        self.assertEqual(evidencias(d)[0], 0)

    def test_grade_desenhada_com_linhas_sem_retangulo_e_conservadora(self):
        # Sem retângulo nativo não há prova física: nenhuma evidência (falso negativo aceito, nunca falso positivo).
        self.assertEqual(evidencias(lambda c: grade(c, 20, 380, [CAB, L1, L2, ALVO], moldura=False))[0], 0)

    def test_matricula_com_digito_diferente(self):
        self.assertEqual(evidencias(lambda c: grade(c, 20, 380, [CAB, L1, L2, (ALVO[0], "900005-4")]))[0], 0)

    def test_ids_e_processo_operacional_nao_mudam(self):
        from reportlab.pdfgen.canvas import Canvas
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.pdf"; c = Canvas(str(p), pagesize=(400, 400), invariant=1); c.setFont("Helvetica", 7)
            grade(c, 20, 380, [CAB, L1, L2, ALVO]); c.save()
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            sem = classificar([(1, TEXTO)], sha); com = classificar([(1, TEXTO)], sha, pdf_evidencia=p)
        self.assertEqual([(d.id, d.processo, d.matricula) for d in sem.decisoes],
                         [(d.id, d.processo, d.matricula) for d in com.decisoes])
        self.assertEqual(sum("processo_impresso" in d.detalhe for d in com.decisoes), 1)

if __name__ == "__main__":
    unittest.main()
