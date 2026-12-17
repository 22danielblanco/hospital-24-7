from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

AGENT_MODE = os.getenv("AGENT_MODE", "auto").lower()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "2048"))
OLLAMA_NUM_PREDICT = int(os.getenv("OLLAMA_NUM_PREDICT", "160"))
HOSPITAL_HOST = os.getenv("HOSPITAL_HOST", "127.0.0.1")
HOSPITAL_PORT = int(os.getenv("HOSPITAL_PORT", "8000"))
MLLP_HOST = os.getenv("MLLP_HOST", "127.0.0.1")
MLLP_PORT = int(os.getenv("MLLP_PORT", "2575"))
SIMULATION_STEP_DELAY = float(os.getenv("SIMULATION_STEP_DELAY", "1.1"))
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", "backend/data/hospital.db"))
if not DATABASE_PATH.is_absolute():
    DATABASE_PATH = ROOT_DIR / DATABASE_PATH
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
