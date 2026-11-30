"""
Формирует описание выпуска (release_notes.md) в кодировке UTF-8
на основе сообщения аннотированного Git-тега и стандартной инструкции установки.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def build_release_notes(tag_name: str, out_path: Path) -> Path:
    """Создаёт файл описания выпуска для заданного тега и возвращает путь к нему."""
    tag = str(tag_name or "").strip()
    # actions/checkout может оставить облегчённый локальный тег; дотягиваем аннотацию тега безопасно через Python
    if tag:
        subprocess.run(
            ["git", "fetch", "--force", "origin", f"refs/tags/{tag}:refs/tags/{tag}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    proc = subprocess.run(
        ["git", "for-each-ref", f"refs/tags/{tag}", "--format=%(contents)"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    tag_msg = (proc.stdout or "").strip()

    parts = [f"## Vision {tag} (Windows x64)\n"]
    if tag_msg and tag_msg != tag:
        parts.append(f"\n### Изменения\n{tag_msg}\n")

    parts.append(
        "\n### Способы установки\n"
        "- **Установщик (`Vision_Setup_*.exe`)** — рекомендуемый вариант: "
        "установка в профиль пользователя без прав администратора, ярлык запуска "
        "и поддержка бесшовного автообновления.\n"
        "- **Переносимая сборка (`Vision_*_win64.zip`)** — распакуйте архив "
        "и запускайте `Vision.exe` (также умеет обновляться автоматически).\n\n"
        "Контрольные суммы SHA-256 приведены в файле `SHA256SUMS.txt`.\n"
    )

    out_path.write_text("".join(parts), encoding="utf-8")
    return out_path


def main() -> int:
    tag_name = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("GITHUB_REF_NAME", "")
    out_file = Path(sys.argv[2] if len(sys.argv) > 2 else "release_notes.md")
    build_release_notes(tag_name, out_file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
