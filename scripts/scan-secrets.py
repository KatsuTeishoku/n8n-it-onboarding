#!/usr/bin/env python3
"""Scans all git-tracked text files for accidentally committed secrets."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PATTERNS = [
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("Hardcoded Hex Secret in Env", re.compile(r"(?i)(?:API_TOKEN|HMAC_SECRET|PG_PASSWORD|ADMIN_PASSWORD|ENCRYPTION_KEY)\s*=\s*[0-9a-f]{24,}")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("OpenAI/Anthropic Key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{32,}\b")),
]

BINARY_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".mp4", ".pdf", ".pptx", ".zip", ".ico", ".woff2"}


def main() -> None:
    res = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, check=True)
    files = [f for f in res.stdout.splitlines() if f.strip()]
    hits: list[str] = []

    for rel in files:
        p = ROOT / rel
        if not p.is_file() or p.suffix.lower() in BINARY_EXTS:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for label, rx in PATTERNS:
                if rx.search(line):
                    hits.append(f"{rel}:{lineno}: [{label}] {line.strip()[:120]}")

    print(f"Scanned {len(files)} tracked files: {len(hits)} secret hits")
    for h in hits:
        print("  HIT:", h)
    if hits:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
