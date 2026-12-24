"""Project-owned resources are anchored here, never to the shell working directory."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
RAG_ROOT = PROJECT_ROOT / "rag_qa"
MODEL_DIR = RAG_ROOT / "models"
DATA_DIR = RAG_ROOT / "data"
CORE_DIR = RAG_ROOT / "core"
CONFIG_FILE = PROJECT_ROOT / "config.ini"


def project_path(path):
    """Resolve relative project paths; preserve explicitly supplied absolute paths."""
    path = Path(path).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path
