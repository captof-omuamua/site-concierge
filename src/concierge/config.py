from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


def _load_env() -> None:
    load_dotenv(ROOT / ".env", override=False)


@dataclass
class Settings:
    data_dir: Path = ROOT / "data"
    admin_token: str = ""
    public_base_url: str = "http://127.0.0.1:8000"
    backend: str = "extractive"
    embedder: str = "fastembed"  # fastembed | hash (tests)
    embed_model: str = "BAAI/bge-small-en-v1.5"
    reranker: str = "Xenova/ms-marco-MiniLM-L-6-v2"  # "none" disables (tests)
    anthropic_model: str = "claude-sonnet-5-5"
    anthropic_key: str = ""
    llama_url: str = "http://127.0.0.1:8081"
    llama_model_name: str = "local"
    allowed_origins: list[str] = field(default_factory=lambda: ["*"])
    # retrieval / refusal thresholds (calibrated, see README "Refusal logic")
    top_k: int = 5
    dense_hi: float = 0.80
    dense_lo: float = 0.55
    coverage_min: float = 0.395
    rate_limit_per_min: int = 30

    @property
    def db_path(self) -> Path:
        return self.data_dir / "concierge.sqlite"

    @property
    def model_cache(self) -> Path:
        return self.data_dir / "models"

    @classmethod
    def from_env(cls) -> "Settings":
        _load_env()
        e = os.environ
        s = cls()
        s.data_dir = Path(e.get("CONCIERGE_DATA_DIR", str(ROOT / "data")))
        s.admin_token = e.get("ADMIN_TOKEN", "")
        s.public_base_url = e.get("PUBLIC_BASE_URL", s.public_base_url).rstrip("/")
        s.backend = e.get("CONCIERGE_BACKEND", s.backend)
        s.embedder = e.get("CONCIERGE_EMBEDDER", s.embedder)
        s.reranker = e.get("CONCIERGE_RERANKER", s.reranker)
        s.anthropic_key = e.get("ANTHROPIC_API_KEY", "")
        s.anthropic_model = e.get("ANTHROPIC_MODEL", s.anthropic_model)
        s.llama_url = e.get("LLAMA_URL", s.llama_url).rstrip("/")
        s.allowed_origins = [o.strip() for o in e.get("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
        for name, attr in (("DENSE_HI", "dense_hi"), ("DENSE_LO", "dense_lo"), ("COVERAGE_MIN", "coverage_min")):
            if f"CONCIERGE_{name}" in e:
                setattr(s, attr, float(e[f"CONCIERGE_{name}"]))
        return s
