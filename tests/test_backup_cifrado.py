"""Backup cifrado (AES-256-GCM) e restauração verificada em pasta nova. Base de DEMONSTRAÇÃO com PDFs sintéticos."""
import hashlib
import shutil
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from observatorio.operacao import backup, demonstracao
from observatorio.web.contas import Contas

FRASE = "frase-senha-de-teste-bem-longa-2026"


def contar(caminho, tabela):
    with closing(sqlite3.connect(caminho)) as con:
        return con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


class TesteBackupCifrado(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.raiz = Path(cls._tmp.name)
        cls.dados = cls.raiz / "dados"
        demonstracao.criar(cls.dados)
        contas = Contas(cls.dados / "contas.sqlite3")
        contas.criar("ger.backup", "Gerente Backup", "SenhaForte#Backup2026", papel="gerencia")
        cls.sessao = contas.entrar("ger.backup", "SenhaForte#Backup2026")
        cls.r = backup.gerar(cls.dados, cls.raiz / "backups", FRASE)
        cls.arquivo = Path(cls.r["arquivo"])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def destino(self):
        d = Path(tempfile.mkdtemp(dir=self.raiz)) / "restaurado"
        return d

    def test_backup_nao_contem_texto_em_claro(self):
        bruto = self.arquivo.read_bytes()
        self.assertNotIn(b"SQLite format 3", bruto)
        self.assertNotIn(b"%PDF", bruto)
        self.assertNotIn(b"PESSOA", bruto)
        self.assertEqual(hashlib.sha256(bruto).hexdigest(), self.r["sha256"])
        self.assertGreater(self.r["pdfs_registrados"], 0)
        self.assertEqual(self.r["pdfs_ausentes_no_acervo"], 0)

    def test_ida_e_volta_preserva_tudo_e_exige_novo_login(self):
        destino = self.destino()
        r = backup.restaurar(self.arquivo, destino, FRASE)
        self.assertEqual(r["resultado"], "RESTAURADO")
        for tabela in ("arquivo", "publicacao", "ato", "decisao", "auditoria"):
            self.assertEqual(contar(destino / "observatorio.sqlite3", tabela),
                             contar(self.dados / "observatorio.sqlite3", tabela), tabela)
        with closing(sqlite3.connect(destino / "observatorio.sqlite3")) as con:
            hashes = [h for (h,) in con.execute("SELECT sha256 FROM arquivo")]
        for sha in hashes:
            pdf = destino / "acervo" / sha[:2] / f"{sha}.pdf"
            self.assertEqual(hashlib.sha256(pdf.read_bytes()).hexdigest(), sha)
        contas = Contas(destino / "contas.sqlite3")
        self.assertIsNone(contas.sessao(self.sessao["token"]))           # sessão antiga não vale na cópia
        self.assertTrue(contas.entrar("ger.backup", "SenhaForte#Backup2026")["token"])
        self.assertGreaterEqual(r["sessoes_encerradas"], 1)

    def test_frase_senha_errada_falha_sem_gravar(self):
        destino = self.destino()
        with self.assertRaises(backup.ErroBackup):
            backup.restaurar(self.arquivo, destino, "outra-frase-senha-qualquer-2026")
        self.assertFalse(destino.exists())

    def test_adulteracao_e_truncamento_sao_detectados(self):
        bruto = bytearray(self.arquivo.read_bytes())
        adulterado = self.raiz / "adulterado.gedivbak"
        bruto[len(bruto) // 2] ^= 0x01
        adulterado.write_bytes(bytes(bruto))
        truncado = self.raiz / "truncado.gedivbak"
        truncado.write_bytes(self.arquivo.read_bytes()[:-100])
        for caso in (adulterado, truncado):
            with self.subTest(caso=caso.name), self.assertRaises(backup.ErroBackup):
                backup.restaurar(caso, self.destino(), FRASE)

    def test_destino_existente_nunca_e_sobrescrito(self):
        destino = self.destino()
        destino.mkdir(parents=True)
        (destino / "algo.txt").write_text("existente", encoding="utf-8")
        with self.assertRaises(backup.ErroBackup):
            backup.restaurar(self.arquivo, destino, FRASE)
        self.assertEqual((destino / "algo.txt").read_text(encoding="utf-8"), "existente")

    def test_frase_curta_ou_ausente_e_recusada(self):
        with self.assertRaises(backup.ErroBackup):
            backup.gerar(self.dados, self.raiz / "x", "curta")


class TesteBackupAmpliadoRetencaoEVerificacao(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.raiz = Path(self._tmp.name)
        self.dados = self.raiz / "dados"
        demonstracao.criar(self.dados)
        from observatorio.painel.exportacao import xlsx
        from observatorio.processos import planilha as PP
        rep = PP.Processos(self.dados / PP.ARQUIVO_BANCO)
        rep.importar(
            xlsx({"Processos": [["Processo", "Servidor"], ["SAD-PSE-2099/90001", "PESSOA FICTICIA UM"]]}),
            "dia.xlsx",
            "admin.ficticia",
        )
        (self.dados / "treino").mkdir(exist_ok=True)
        (self.dados / "treino" / "ficha-01.txt").write_text("grifo ficticio 1", encoding="utf-8")
        (self.dados / "revisao").mkdir(exist_ok=True)
        (self.dados / "revisao" / "revisao-pendente.xlsx").write_bytes(b"conteudo-ficticio-rev")
        (self.dados / "exportacao").mkdir(exist_ok=True)
        (self.dados / "exportacao" / "duvidas-do-dia.xlsx").write_bytes(b"conteudo-ficticio-exp")

    def test_diario_leve_inclui_processos_e_pastas_mas_omite_acervo(self):
        est = backup.estimar_tamanhos(self.dados)
        self.assertGreater(est["completo_com_acervo_bytes"], est["diario_leve_bytes"])
        self.assertGreater(est["detalhe_bytes"]["acervo/"], 0)

        r = backup.gerar(self.dados, self.raiz / "bak-leve", FRASE, incluir_acervo=False)
        self.assertEqual((r["tipo"], r["pdfs_registrados"]), ("diario", 0))
        self.assertEqual(r["pastas_extras"], {"treino": 1, "revisao": 1, "exportacao": 1})

        dest = self.raiz / "rest-leve"
        rr = backup.restaurar(r["arquivo"], dest, FRASE)
        self.assertEqual(rr["contagens"]["processos_planilha"], 1)
        self.assertEqual((dest / "treino" / "ficha-01.txt").read_text(encoding="utf-8"), "grifo ficticio 1")
        self.assertTrue((dest / "revisao" / "revisao-pendente.xlsx").is_file())
        self.assertTrue((dest / "exportacao" / "duvidas-do-dia.xlsx").is_file())
        self.assertFalse((dest / "acervo").exists())

    def test_verificar_backup_e_copia_para_drive(self):
        pasta_bak = self.raiz / "bak"
        drive = self.raiz / "drive"
        r = backup.gerar(self.dados, pasta_bak, FRASE, incluir_acervo=False)
        cd = backup.copiar_para_drive(r["arquivo"], drive)
        self.assertEqual(cd["resultado"], "COPIADO_PARA_DRIVE")
        self.assertTrue(Path(cd["destino"]).is_file())
        self.assertTrue(Path(cd["destino"]).with_suffix(".gedivbak.sha256").is_file())

        ver = backup.verificar(drive, FRASE)
        self.assertEqual(ver["resultado"], "VERIFICADO_OK")
        self.assertTrue(ver["sha256_sidecar_ok"])
        self.assertEqual(ver["contagens"]["processos_planilha"], 1)

    def test_retencao_14_diarios_4_semanais_simulacao_e_trava_se_ultimo_falhar(self):
        from datetime import datetime, timedelta, timezone
        pasta = self.raiz / "ret"
        pasta.mkdir()
        # Arquivo fora do padrão nunca pode ser tocado
        alheio = pasta / "relatorio-manual.txt"
        alheio.write_text("nao apagar", encoding="utf-8")

        # Gera 1 backup real (o mais recente) e 25 backups antigos simulados em dias distintos
        real = backup.gerar(self.dados, pasta, FRASE, incluir_acervo=False)
        arq_real = Path(real["arquivo"])
        base_dt = datetime(2026, 11, 1, 12, 0, 0, tzinfo=timezone.utc)
        for i in range(1, 26):
            dt = base_dt - timedelta(days=i)
            nome = f"gediv-diario-{dt.strftime('%Y%m%dT%H%M%SZ')}.gedivbak"
            (pasta / nome).write_bytes(b"antigo")
            (pasta / (nome + ".sha256")).write_text("0" * 64 + f"  {nome}\n", encoding="utf-8")

        # 1. Simulação mostra o que seria apagado sem apagar nada
        sim = backup.aplicar_retencao(pasta, diarios=14, semanais=4, simular=True, frase=FRASE, verificar_ultimo=True)
        self.assertEqual(sim["situacao"], "SIMULACAO")
        self.assertEqual(sim["apagados"], [])
        self.assertGreater(len(sim["apagaria"]), 0)
        self.assertIn(arq_real.name, sim["manter"])
        self.assertTrue(alheio.is_file())

        # 2. Aplicação real preserva 14 diários + 4 semanais + mais recente + arquivo alheio
        apl = backup.aplicar_retencao(pasta, diarios=14, semanais=4, simular=False, frase=FRASE, verificar_ultimo=True)
        self.assertEqual(apl["situacao"], "RETENCAO_APLICADA")
        self.assertEqual(apl["apagados"], sim["apagaria"])
        self.assertTrue(arq_real.is_file())
        self.assertTrue(alheio.is_file())

        # 3. Se o último backup estiver corrompido, a retenção ABORTA e não apaga nada
        arq_real.write_bytes(b"corrompido")
        antes = sorted(p.name for p in pasta.iterdir())
        ab = backup.aplicar_retencao(pasta, diarios=1, semanais=0, simular=False, frase=FRASE, verificar_ultimo=True)
        self.assertEqual(ab["situacao"], "ABORTADO_VERIFICACAO_FALHOU")
        self.assertEqual(ab["apagados"], [])
        self.assertEqual(sorted(p.name for p in pasta.iterdir()), antes)


if __name__ == "__main__":
    unittest.main()
