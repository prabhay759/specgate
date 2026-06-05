"""Runtime configuration loaded from environment variables."""
import os

# Model for ticket→criteria derivation (frontier model)
DERIVE_MODEL = os.environ.get("SPECGATE_DERIVE_MODEL", "claude-opus-4-8")

# Model for rubric judging (cheaper, faster)
JUDGE_MODEL = os.environ.get("SPECGATE_JUDGE_MODEL", "claude-haiku-4-5-20251001")

ANTHROPIC_API_BASE = os.environ.get("ANTHROPIC_API_BASE", "https://api.anthropic.com")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_API_VERSION = "2023-06-01"

DEFAULT_CORPUS_PATH = os.environ.get("SPECGATE_CORPUS", "corpus.jsonl")

LLM_MAX_RETRIES = 3
LLM_TIMEOUT = 120  # seconds

RUBRIC_DEFAULT_SCALE = 5
RUBRIC_DEFAULT_THRESHOLD = 3
