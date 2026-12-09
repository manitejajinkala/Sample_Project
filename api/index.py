"""Vercel Python serverless entrypoint for Resolve24 API."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from server import Resolve24Handler  # noqa: E402


class handler(Resolve24Handler):
    """Vercel serverless HTTP handler inheriting Resolve24 API routing."""

    pass
