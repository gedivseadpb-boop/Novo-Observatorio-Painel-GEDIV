"""CC-01 (23/12/2026): a memória do que foi relido na imagem (`releituras.json`, na raiz da pasta de dados) entra na cópia
de segurança e volta na restauração. Dados FICTÍCIOS."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from observatorio.leitura.releitura_celula import MEMORIA
from observatorio.operacao import backup
from observatorio.operacao import demonstracao

FRASE = "frase-senha-de-teste-bem-longa-2026"


class MemoriaDasReleiturasNaCopia(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.raiz = Path(t.name)
        self.dados = self.raiz / "dados"
        demonstracao.criar(self.dados)

    def _ida_e_volta(self, **k):
        r = backup.gerar(self.dados, self.raiz / "copias", FRASE, **k)
        destino = self.raiz / "restaurado"
        backup.restaurar(r["arquivo"], destino, FRASE)
        return destino

    def test_copia_leve_e_completa_devolvem_o_arquivo_igual(self):
        conteudo = json.dumps({"s1|1|X": {"extras": {}, "campos": {"nivel_atual": {"valor": "IV"}}}}).encode()
        (self.dados / MEMORIA).write_bytes(conteudo)
        for acervo in (False, True):
            with self.subTest(incluir_acervo=acervo):
                self.raiz = Path(tempfile.mkdtemp(dir=self.raiz))
                destino = self._ida_e_volta(incluir_acervo=acervo)
                self.assertTrue((destino / MEMORIA).is_file(), "a restauração perdeu a memória das releituras")
                self.assertEqual(hashlib.sha256((destino / MEMORIA).read_bytes()).digest(), hashlib.sha256(conteudo).digest())

    def test_sem_o_arquivo_a_copia_continua_funcionando(self):
        self.assertFalse((self._ida_e_volta(incluir_acervo=False) / MEMORIA).exists())

    def test_estimativa_de_tamanho_conta_a_memoria(self):
        antes = backup.estimar_tamanhos(self.dados)["diario_leve_bytes"]
        (self.dados / MEMORIA).write_bytes(b"x" * 1000)
        self.assertEqual(backup.estimar_tamanhos(self.dados)["diario_leve_bytes"] - antes, 1000)


if __name__ == "__main__":
    unittest.main()
