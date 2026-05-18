#!/usr/bin/env python
"""Quick smoke test: run Gemini extraction on a local image path."""
from __future__ import annotations

import sys
from pathlib import Path

from app.config import get_settings
from app.services.gemini_service import extract_with_gemini


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/test_extraction.py path/to/image.png")
        sys.exit(1)
    path = Path(sys.argv[1])
    if not path.is_file():
        print("File not found:", path)
        sys.exit(1)
    settings = get_settings()
    if not settings.gemini_api_key:
        print("Set GEMINI_API_KEY in .env")
        sys.exit(1)
    result = extract_with_gemini(settings.gemini_api_key, settings.gemini_model, path, "image/png")
    import json

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
