"""Modelo do segundo leitor (RapidOCR) dentro do pacote (C32): antes ele era baixado de um site de fora na hora de ler o Diário.
Os outros modelos já vêm na instalação do RapidOCR. Origem e licença em ``LICENCA.txt``."""
from pathlib import Path

LATINO = Path(__file__).with_name("latin_PP-OCRv5_rec_mobile.onnx")
LATINO_SHA256 = "b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a"
