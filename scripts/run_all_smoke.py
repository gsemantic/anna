"""Прогнать все smoke-скрипты и собрать итог."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def main() -> int:
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    files = sorted(p for p in SCRIPTS.glob("smoke_*.py"))
    failed: list[str] = []
    for path in files:
        try:
            out = subprocess.run(
                [sys.executable, str(path)],
                capture_output=True,
                text=True,
                timeout=120,
                env=env,
                cwd=str(ROOT),
            )
        except subprocess.TimeoutExpired:
            print(f"{path.name:40s} ТАЙМАУТ")
            failed.append(path.name)
            continue
        text = out.stdout + out.stderr
        # Провал — это результат проверки, а не слово False в значении поля.
        markers = ("-> False", "Всё работает: False", "в порядке: False", "Traceback")
        bad = out.returncode != 0 or any(m in text for m in markers)
        mark = "OK" if not bad else "FAIL"
        print(f"{path.name:40s} {mark} (exit={out.returncode})")
        if bad:
            failed.append(path.name)
            for line in text.splitlines():
                if any(m in line for m in markers) or "Error" in line:
                    print(f"    {line.strip()}")
    print()
    print(f"Всего: {len(files)}, провалено: {len(failed)}")
    if failed:
        print("Провалены:", ", ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
