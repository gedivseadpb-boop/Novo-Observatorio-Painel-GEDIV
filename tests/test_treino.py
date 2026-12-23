"""Seleção das edições de treino (D-13). Dados FICTÍCIOS."""
import tempfile, unittest
from pathlib import Path
from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.operacao import treino as T
from tests.test_csv_diario import BLOCO, CAB

class TesteTreino(unittest.TestCase):
    def test_seleciona_e_nao_expoe_dados_pessoais(self):
        with tempfile.TemporaryDirectory() as t:
            banco = Banco(Path(t) / "observatorio.sqlite3")
            sha = "a" * 64
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            blocos = "\n".join(CAB.format(n=n) + "O Diretor DEFERIU os processos de LICENÇA ESPECIAL:\n" + "\n".join(
                f"SEC.EST.SAUDE SAD-PSE-2026/9{n}{i:02d} 9{n}{i:03d} PESSOA FICTICIA NUMERO {i}" for i in range(6)) + "\nPUBLIQUE-SE"
                for n in (301, 302))
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "OCR", "colunas": 2, "texto": blocos,
                                                        "palavras": 90, "qualidade": "OK"}], "18900", "2026-10-09", None)
            PROC.classificar_pendentes(banco); banco.fechar()
            r = T.selecionar(t, 20)
            self.assertEqual(r["situacao"], "GERADO")
            self.assertEqual(len(r["edicoes"]), 1)
            texto = T.tabela(r)
            self.assertIn("2026-10-09", texto)
            self.assertNotIn("FICTICIA", texto)
            self.assertTrue((Path(t) / "treino" / "selecao-treino.json").is_file())
    def test_ficha_completa_traz_nome_e_trecho(self):
        with tempfile.TemporaryDirectory() as t:
            banco = Banco(Path(t) / "observatorio.sqlite3")
            sha = "b" * 64
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            blocos = CAB.format(n=301) + "O Diretor DEFERIU os processos de LICENÇA ESPECIAL:\n" + "\n".join(
                f"SEC.EST.SAUDE SAD-PSE-2026/9{i:04d} 9{i:05d} PESSOA FICTICIA NUMERO {i}" for i in range(6)) + "\nPUBLIQUE-SE"
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "OCR", "colunas": 2, "texto": blocos,
                                                        "palavras": 90, "qualidade": "OK"}], "18900", "2026-10-09", None)
            PROC.classificar_pendentes(banco); banco.fechar()
            T.selecionar(t, 20)
            f = T.ficha(t, 1)
            self.assertIn("PESSOA FICTICIA", f)
            self.assertIn("Trecho lido:", f)
            self.assertTrue((Path(t) / "treino" / "ficha-01.txt").is_file())

    def test_abrir_copia_o_pdf_do_acervo(self):
        from unittest import mock
        from observatorio.nucleo.acervo import Acervo
        with tempfile.TemporaryDirectory() as t:
            banco = Banco(Path(t) / "observatorio.sqlite3")
            sha, _ = Acervo(Path(t) / "acervo").guardar(b"%PDF-1.4 falso")
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            blocos = CAB.format(n=301) + "O Diretor DEFERIU os processos de LICENÇA ESPECIAL:\n" + "\n".join(
                f"SEC.EST.SAUDE SAD-PSE-2026/9{i:04d} 9{i:05d} PESSOA FICTICIA NUMERO {i}" for i in range(6)) + "\nPUBLIQUE-SE"
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "OCR", "colunas": 2, "texto": blocos,
                                                        "palavras": 90, "qualidade": "OK"}], "18900", "2026-10-09", None)
            PROC.classificar_pendentes(banco); banco.fechar()
            T.selecionar(t, 20)
            with mock.patch("webbrowser.open") as web:
                r = T.abrir(t, 1)
            self.assertEqual(r["situacao"], "ABERTO")
            self.assertTrue(Path(r["pdf"]).is_file())
            self.assertIn("#page=", web.call_args[0][0])

    def test_arquivo_aberto_em_outro_programa_usa_nome_alternativo(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            alvo = Path(t) / "ficha-01.txt"
            original = Path.write_bytes
            def bloqueia(self, dados):
                if self == alvo:
                    raise PermissionError(13, "Permission denied")
                return original(self, dados)
            with mock.patch.object(Path, "write_bytes", bloqueia):
                r = T._gravar_seguro(alvo, b"x")
            self.assertNotEqual(r, alvo)
            self.assertTrue(r.is_file())

    def test_sem_banco(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(T.selecionar(t)["situacao"], "SEM_BANCO")

if __name__ == "__main__":
    unittest.main()
