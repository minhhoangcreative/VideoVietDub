import os

RATE = 24000
MIN_TEMPO = 0.75
MAX_TEMPO = 2.0
MAX_LEADING_PAUSE = 0.45
WHISPER_MODEL = (
    "Systran/faster-whisper-small",
    "536b0662742c02347bc0e980a01041f333bce120",
    ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"),
)
WHISPER_BASE_MODEL = ("Systran/faster-whisper-base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", WHISPER_MODEL[2])
TRANSLATION_MODEL = (
    "gn64/M2M100_418M_CTranslate2",
    "18e406c615ef2991fa74d53734bf66b0a6b10cb4",
    ("config.json", "model.bin", "shared_vocabulary.json", "sentencepiece.bpe.model"),
)
LANGUAGE_ALIASES = {"jw": "jv", "yue": "zh"}
THREADS = min(os.cpu_count() or 4, 8)
