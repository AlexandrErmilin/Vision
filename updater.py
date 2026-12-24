"""
Модуль проверки, загрузки и установки обновлений программы Vision через GitHub Releases API.
Поддерживает установщик (Vision_Setup_*.exe), переносимый архив (Vision_*_win64.zip),
проверку контрольной суммы SHA-256 и запуск без консольных окон.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import requests
from packaging.version import InvalidVersion, Version
from PyQt6 import QtCore, QtGui, QtWidgets

from version import (
    APP_NAME,
    APP_VERSION,
    GITHUB_API_LATEST_RELEASE,
    GITHUB_RELEASES_URL,
    get_app_base_dir,
    get_user_data_dir,
    is_frozen_app,
    is_installed_app,
)

_INSTALLER_RE = re.compile(r"^vision_setup_.*\.exe$", re.IGNORECASE)
_PORTABLE_ZIP_RE = re.compile(r"^vision_.*_win64\.zip$", re.IGNORECASE)
_SHA256_LINE_RE = re.compile(r"^\s*([0-9a-fA-F]{64})\s+[* ]?(.+?)\s*$")
_RETIRED_WORKERS: List[QtCore.QThread] = []


def _retire_running_worker(worker: QtCore.QThread) -> None:
    """Отсоединяет незавершённый поток от родителя, чтобы Qt не упал при уничтожении окна."""
    try:
        worker.setParent(None)
    except Exception:
        pass
    if worker not in _RETIRED_WORKERS:
        _RETIRED_WORKERS.append(worker)

    def _cleanup(w=worker):
        try:
            _RETIRED_WORKERS.remove(w)
        except ValueError:
            pass
        try:
            w.deleteLater()
        except Exception:
            pass

    try:
        worker.finished.connect(_cleanup)
    except Exception:
        pass


def _update_cache_path() -> Path:
    return get_user_data_dir() / "update_check_cache.json"


def _load_update_cache() -> Dict[str, object]:
    p = _update_cache_path()
    try:
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _save_update_cache(etag: str, payload: dict) -> None:
    try:
        p = _update_cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"etag": str(etag or ""), "payload": payload}, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(str(tmp), str(p))
    except Exception:
        pass


def _fallback_check_via_web_redirect(
    session: requests.Session,
    headers: Dict[str, str],
    prefer_installer: bool,
    strict_asset_kind: bool,
) -> Optional[ReleaseInfo]:
    """
    Резервная проверка последнего выпуска без лимита GitHub API (60 запр./ч):
    следует по перенаправлению /releases/latest -> /releases/tag/<tag> и строит ссылки на файлы.
    """
    latest_url = f"{GITHUB_RELEASES_URL}/latest"
    resp = session.get(latest_url, headers=headers, timeout=(4, 10), allow_redirects=True)
    if resp.status_code != 200:
        return None
    final_url = str(resp.url or "")
    m = re.search(r"/releases/tag/([^/?#]+)", final_url)
    if not m:
        return None
    tag_name = m.group(1).strip()
    ver_str = normalize_version(tag_name)
    try:
        Version(ver_str)
    except InvalidVersion:
        return None

    base_dl = f"{GITHUB_RELEASES_URL}/download/{tag_name}"
    inst_name = f"Vision_Setup_{ver_str}.exe"
    zip_name = f"Vision_{ver_str}_win64.zip"
    cs_name = "SHA256SUMS.txt"

    assets: List[dict] = []
    for name in (inst_name, zip_name):
        url = f"{base_dl}/{name}"
        size_val = 0
        try:
            hr = session.head(url, headers=headers, timeout=(4, 8), allow_redirects=True)
            if hr.status_code == 200:
                cl = hr.headers.get("Content-Length")
                if cl and str(cl).isdigit():
                    size_val = int(cl)
                assets.append({"name": name, "browser_download_url": url, "size": size_val})
        except requests.RequestException:
            continue

    if not assets:
        return None

    try:
        cs_hr = session.head(f"{base_dl}/{cs_name}", headers=headers, timeout=(4, 8), allow_redirects=True)
        if cs_hr.status_code == 200:
            assets.append({"name": cs_name, "browser_download_url": f"{base_dl}/{cs_name}", "size": 0})
    except requests.RequestException:
        pass

    payload = {
        "tag_name": tag_name,
        "name": f"{APP_NAME} {tag_name}",
        "body": "Получено без GitHub API (из-за ограничения частоты запросов для текущего IP).",
        "html_url": final_url,
        "draft": False,
        "prerelease": False,
        "assets": assets,
    }
    return parse_github_release(
        payload,
        prefer_installer=prefer_installer,
        strict_asset_kind=strict_asset_kind,
    )


@dataclass
class ReleaseInfo:
    """Сведения о доступном обновлении на сервере выпусков."""

    version: str
    tag_name: str
    title: str
    notes: str
    html_url: str
    asset_name: str
    asset_url: str
    asset_size: int
    is_installer: bool
    checksums_url: Optional[str] = None


def normalize_version(ver: str) -> str:
    """Удаляет ведущую букву v/V и лишние пробелы из строки версии."""
    s = str(ver or "").strip()
    if s.lower().startswith("v"):
        s = s[1:].strip()
    return s


def is_newer_version(latest_ver: str, current_ver: str) -> bool:
    """Возвращает True, если latest_ver строго новее current_ver."""
    try:
        v_latest = Version(normalize_version(latest_ver))
        v_current = Version(normalize_version(current_ver))
        return v_latest > v_current
    except InvalidVersion:
        return False


def parse_sha256sums(text: str) -> Dict[str, str]:
    """Разбирает содержимое файла SHA256SUMS.txt в словарь {имя_файла: sha256_в_нижнем_регистре}."""
    result: Dict[str, str] = {}
    for line in str(text or "").splitlines():
        m = _SHA256_LINE_RE.match(line)
        if not m:
            continue
        digest = m.group(1).lower()
        name = Path(m.group(2).strip()).name
        if name:
            result[name] = digest
            result[name.lower()] = digest
    return result


def select_release_asset(
    assets: List[dict], prefer_installer: bool, strict: bool = False
) -> Optional[dict]:
    """Выбирает подходящий файл обновления (установщик .exe или переносимый архив .zip)."""
    installer_asset = None
    zip_asset = None

    for asset in assets or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        if not name or not asset.get("browser_download_url"):
            continue
        if _INSTALLER_RE.match(name) and installer_asset is None:
            installer_asset = asset
        elif _PORTABLE_ZIP_RE.match(name) and zip_asset is None:
            zip_asset = asset

    if strict:
        return installer_asset if prefer_installer else zip_asset
    if prefer_installer:
        return installer_asset or zip_asset
    return zip_asset or installer_asset


def find_checksums_asset(assets: List[dict]) -> Optional[dict]:
    """Находит файл контрольных сумм SHA256SUMS.txt в списке вложений выпуска."""
    for asset in assets or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        if name.upper() == "SHA256SUMS.TXT" and asset.get("browser_download_url"):
            return asset
    return None


def compute_file_sha256(path: Path) -> str:
    """Вычисляет шестнадцатеричную контрольную сумму SHA-256 указанного файла."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def parse_github_release(
    payload: dict, prefer_installer: bool, strict_asset_kind: bool = False
) -> Optional[ReleaseInfo]:
    """Преобразует JSON-ответ GitHub Releases API в структуру ReleaseInfo."""
    if not isinstance(payload, dict):
        return None
    if payload.get("draft") or payload.get("prerelease"):
        return None

    tag_name = str(payload.get("tag_name") or "").strip()
    version_str = normalize_version(tag_name)
    if not version_str:
        return None
    try:
        Version(version_str)
    except InvalidVersion:
        return None

    assets = payload.get("assets") or []
    chosen = select_release_asset(assets, prefer_installer=prefer_installer, strict=strict_asset_kind)
    if chosen is None:
        return None

    asset_name = str(chosen.get("name") or "").strip()
    asset_url = str(chosen.get("browser_download_url") or "").strip()
    if not asset_name or not asset_url:
        return None

    checksums = find_checksums_asset(assets)
    checksums_url = str(checksums.get("browser_download_url") or "").strip() if checksums else None

    return ReleaseInfo(
        version=version_str,
        tag_name=tag_name,
        title=str(payload.get("name") or f"{APP_NAME} {version_str}").strip(),
        notes=str(payload.get("body") or "").strip(),
        html_url=str(payload.get("html_url") or GITHUB_RELEASES_URL).strip(),
        asset_name=asset_name,
        asset_url=asset_url,
        asset_size=int(chosen.get("size") or 0),
        is_installer=bool(_INSTALLER_RE.match(asset_name)),
        checksums_url=checksums_url,
    )


def _format_size_mb(size_bytes: int) -> str:
    if size_bytes <= 0:
        return "неизвестно"
    mb = size_bytes / (1024.0 * 1024.0)
    return f"{mb:.1f} МБ"


def _win_hidden_console_flags() -> int:
    """Флаги запуска скрытой консольной утилиты (без одновременного DETACHED_PROCESS)."""
    flags = 0
    for attr in ("CREATE_NO_WINDOW", "CREATE_NEW_PROCESS_GROUP"):
        flags |= int(getattr(subprocess, attr, 0))
    return flags


def _win_detached_gui_flags() -> int:
    """Флаги запуска независимого графического процесса (установщик .exe)."""
    return int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def launch_installer_update(installer_path: Path) -> bool:
    """Запускает установщик новой версии в тихом режиме с последующим перезапуском программы."""
    installer = Path(installer_path)
    if not installer.exists():
        return False
    cmd = [
        str(installer),
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CLOSEAPPLICATIONS",
        "/LAUNCHAFTER",
    ]
    subprocess.Popen(
        cmd,
        cwd=str(installer.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=_win_detached_gui_flags(),
        close_fds=True,
    )
    return True


def launch_portable_zip_update(
    zip_path: Path,
    app_dir: Path,
    exe_path: Path,
    current_pid: int,
    relaunch: bool = True,
) -> bool:
    """
    Распаковывает переносимое обновление во временную папку и запускает фоновый сценарий,
    который дождётся закрытия программы, обновит файлы и перезапустит Vision.exe.
    """
    zpath = Path(zip_path)
    target_dir = Path(app_dir)
    target_exe = Path(exe_path)
    if not zpath.exists() or not target_dir.exists():
        return False

    work_dir = Path(tempfile.gettempdir()) / "VisionUpdate"
    stage_dir = work_dir / f"stage_{os.getpid()}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zpath, "r") as zf:
        zf.extractall(stage_dir)

    source_root = stage_dir
    if not (source_root / target_exe.name).exists():
        subdirs = [p for p in stage_dir.iterdir() if p.is_dir()]
        if len(subdirs) == 1 and (subdirs[0] / target_exe.name).exists():
            source_root = subdirs[0]

    if not (source_root / target_exe.name).exists():
        return False

    log_file = get_user_data_dir() / "logs" / "update.log"
    ps_script = work_dir / "apply_update.ps1"
    ps_work = str(work_dir).replace("'", "''")
    ps_src = str(source_root).replace("'", "''")
    ps_dst = str(target_dir).replace("'", "''")
    ps_exe = str(target_exe).replace("'", "''")
    ps_stage = str(stage_dir).replace("'", "''")
    ps_zip = str(zpath).replace("'", "''")
    ps_log = str(log_file).replace("'", "''")
    ps_relaunch = "$true" if relaunch else "$false"

    script_body = f"""$ErrorActionPreference = 'Continue'
$workDir = '{ps_work}'
$src = '{ps_src}'
$dst = '{ps_dst}'
$exe = '{ps_exe}'
$stageDir = '{ps_stage}'
$zipFile = '{ps_zip}'
$logFile = '{ps_log}'
$shouldRelaunch = {ps_relaunch}
$pidToWait = {int(current_pid)}

try {{
    $logDir = Split-Path -Parent $logFile
    if (-not (Test-Path -LiteralPath $logDir)) {{ New-Item -ItemType Directory -Path $logDir -Force | Out-Null }}
}} catch {{}}

function Write-UpdateLog([string]$msg) {{
    try {{
        Add-Content -LiteralPath $logFile -Value ("[" + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + "] " + $msg) -Encoding UTF8
    }} catch {{}}
}}

Write-UpdateLog "Start portable update PID=$pidToWait src=$src dst=$dst"

for ($i = 0; $i -lt 240; $i++) {{
    $proc = Get-Process -Id $pidToWait -ErrorAction SilentlyContinue
    if (-not $proc) {{ break }}
    Start-Sleep -Milliseconds 250
}}
Start-Sleep -Milliseconds 350

if (Test-Path -LiteralPath $exe) {{
    for ($k = 0; $k -lt 60; $k++) {{
        try {{
            $fs = [System.IO.File]::Open($exe, 'Open', 'ReadWrite', 'None')
            $fs.Close()
            break
        }} catch {{
            Start-Sleep -Milliseconds 250
        }}
    }}
}}

$rc = 0
$internalSrc = Join-Path $src '_internal'
$internalDst = Join-Path $dst '_internal'
if (Test-Path -LiteralPath $internalSrc) {{
    if (-not (Test-Path -LiteralPath $internalDst)) {{
        New-Item -ItemType Directory -Path $internalDst -Force | Out-Null
    }}
    & robocopy $internalSrc $internalDst /MIR /R:10 /W:1 /NFL /NDL /NJH /NJS /NC /NS | Out-Null
    $rc = $LASTEXITCODE
    Write-UpdateLog "robocopy _internal exit code: $rc"
}}

$copyOk = $true
if ($rc -lt 8) {{
    Get-ChildItem -LiteralPath $src -Force | Where-Object {{ $_.Name -ne '_internal' }} | ForEach-Object {{
        if ($_.Name -eq 'dropdown_choices.json') {{
            $existingJson = Join-Path $dst 'dropdown_choices.json'
            if (Test-Path -LiteralPath $existingJson) {{ return }}
        }}
        $targetItem = Join-Path $dst $_.Name
        $itemCopied = $false
        for ($attempt = 0; $attempt -lt 12; $attempt++) {{
            try {{
                if ($_.PSIsContainer) {{
                    Copy-Item -LiteralPath $_.FullName -Destination $dst -Recurse -Force -ErrorAction Stop
                }} else {{
                    Copy-Item -LiteralPath $_.FullName -Destination $targetItem -Force -ErrorAction Stop
                }}
                $itemCopied = $true
                break
            }} catch {{
                Start-Sleep -Milliseconds 250
            }}
        }}
        if (-not $itemCopied) {{
            $copyOk = $false
            Write-UpdateLog ("Failed to copy item: " + $_.FullName)
        }}
    }}
}}

if (($rc -lt 8) -and $copyOk) {{
    if ($shouldRelaunch -and (Test-Path -LiteralPath $exe)) {{
        Write-UpdateLog "Relaunching $exe"
        Start-Process -FilePath $exe -WorkingDirectory $dst
    }}
    Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $zipFile -Force -ErrorAction SilentlyContinue
    Write-UpdateLog "Update completed successfully"
}} else {{
    Write-UpdateLog "Update failed rc=$rc copyOk=$copyOk"
}}
"""
    ps_script.write_text(script_body, encoding="utf-8-sig")

    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(ps_script),
        ],
        cwd=str(work_dir),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=_win_hidden_console_flags(),
        close_fds=True,
    )
    return True


class UpdateCheckWorker(QtCore.QThread):
    """Фоновый поток проверки наличия новой версии программы на GitHub (с ETag и обходом 403)."""

    update_available = QtCore.pyqtSignal(object)
    up_to_date = QtCore.pyqtSignal(str)
    check_failed = QtCore.pyqtSignal(str)

    def __init__(self, manual: bool = False, parent=None):
        super().__init__(parent)
        self.manual = bool(manual)
        self._cancelled = False
        self._session: Optional[requests.Session] = None

    def cancel(self):
        self._cancelled = True
        sess = self._session
        if sess is not None:
            try:
                sess.close()
            except Exception:
                pass

    def run(self):
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{APP_NAME}/{APP_VERSION}",
        }
        cache = _load_update_cache()
        cached_etag = str(cache.get("etag") or "").strip()
        cached_payload = cache.get("payload") if isinstance(cache.get("payload"), dict) else None
        if cached_etag:
            headers["If-None-Match"] = cached_etag

        prefer_installer = is_installed_app() or not is_frozen_app()
        strict_kind = is_frozen_app()
        session = requests.Session()
        self._session = session
        try:
            resp = session.get(GITHUB_API_LATEST_RELEASE, headers=headers, timeout=(4, 8))
            if self._cancelled:
                return

            if resp.status_code == 304 and cached_payload is not None:
                payload = cached_payload
            elif resp.status_code == 404:
                self.up_to_date.emit(APP_VERSION)
                return
            elif resp.status_code in (403, 429):
                # Лимит запросов GitHub API (60/ч на IP) — пробуем резервный переход /releases/latest
                fallback_info = None
                try:
                    fallback_info = _fallback_check_via_web_redirect(
                        session,
                        {"User-Agent": f"{APP_NAME}/{APP_VERSION}"},
                        prefer_installer=prefer_installer,
                        strict_asset_kind=strict_kind,
                    )
                except requests.RequestException:
                    fallback_info = None
                if self._cancelled:
                    return
                if fallback_info is not None:
                    if is_newer_version(fallback_info.version, APP_VERSION):
                        self.update_available.emit(fallback_info)
                    else:
                        self.up_to_date.emit(APP_VERSION)
                    return

                reset_hint = ""
                reset_hdr = resp.headers.get("X-RateLimit-Reset")
                if reset_hdr and str(reset_hdr).isdigit():
                    reset_ts = time.strftime("%H:%M", time.localtime(int(reset_hdr)))
                    reset_hint = f" (сброс лимита примерно в {reset_ts})"
                self.check_failed.emit(
                    f"Сервер обновлений временно ограничил запросы (код {resp.status_code}){reset_hint}. "
                    "Попробуйте позже или проверьте страницу выпусков."
                )
                return
            elif resp.status_code != 200:
                self.check_failed.emit(
                    f"Сервер обновлений вернул код ответа {resp.status_code}."
                )
                return
            else:
                payload = resp.json()
                new_etag = str(resp.headers.get("ETag") or "").strip()
                if new_etag and isinstance(payload, dict):
                    _save_update_cache(new_etag, payload)

            info = parse_github_release(
                payload,
                prefer_installer=prefer_installer,
                strict_asset_kind=strict_kind,
            )
            if info is None:
                self.up_to_date.emit(APP_VERSION)
                return

            if is_newer_version(info.version, APP_VERSION):
                self.update_available.emit(info)
            else:
                self.up_to_date.emit(APP_VERSION)
        except requests.RequestException:
            if self._cancelled:
                return
            self.check_failed.emit(
                "Не удалось подключиться к серверу обновлений. Проверьте подключение к интернету."
            )
        except Exception as e:
            if self._cancelled:
                return
            self.check_failed.emit(f"Ошибка при проверке обновлений: {e}")
        finally:
            self._session = None
            try:
                session.close()
            except Exception:
                pass


class UpdateDownloadWorker(QtCore.QThread):
    """Фоновый поток загрузки файла обновления и проверки контрольной суммы SHA-256."""

    progress = QtCore.pyqtSignal(int, int)
    finished_ok = QtCore.pyqtSignal(str)
    failed = QtCore.pyqtSignal(str)

    def __init__(self, release_info: ReleaseInfo, dest_dir: Path, parent=None):
        super().__init__(parent)
        self.release_info = release_info
        self.dest_dir = Path(dest_dir)
        self._cancelled = False
        self._active_resp = None
        self._session: Optional[requests.Session] = None

    def cancel(self):
        self._cancelled = True
        resp = getattr(self, "_active_resp", None)
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass
        sess = getattr(self, "_session", None)
        if sess is not None:
            try:
                sess.close()
            except Exception:
                pass

    def run(self):
        headers = {"User-Agent": f"{APP_NAME}/{APP_VERSION}"}
        target_path = self.dest_dir / self.release_info.asset_name
        part_path = self.dest_dir / f"{self.release_info.asset_name}.part"
        session = requests.Session()
        self._session = session
        try:
            self.dest_dir.mkdir(parents=True, exist_ok=True)
            expected_sha256: Optional[str] = None
            if self.release_info.checksums_url:
                try:
                    cs_resp = session.get(
                        self.release_info.checksums_url, headers=headers, timeout=(4, 10)
                    )
                    if self._cancelled:
                        self.failed.emit("Загрузка обновления отменена пользователем.")
                        return
                    if cs_resp.status_code != 200:
                        self.failed.emit(
                            f"Не удалось получить файл контрольных сумм SHA-256 (код {cs_resp.status_code})."
                        )
                        return
                    sums = parse_sha256sums(cs_resp.text)
                    expected_sha256 = (
                        sums.get(self.release_info.asset_name)
                        or sums.get(self.release_info.asset_name.lower())
                    )
                except Exception as cs_exc:
                    if self._cancelled:
                        self.failed.emit("Загрузка обновления отменена пользователем.")
                        return
                    self.failed.emit(
                        f"Не удалось проверить контрольные суммы обновления: {cs_exc}"
                    )
                    return
                if not expected_sha256:
                    self.failed.emit(
                        f"В файле контрольных сумм отсутствует запись для {self.release_info.asset_name}."
                    )
                    return

            if self._cancelled:
                self.failed.emit("Загрузка обновления отменена пользователем.")
                return

            with session.get(
                self.release_info.asset_url, headers=headers, stream=True, timeout=(4, 20)
            ) as resp:
                self._active_resp = resp
                try:
                    if resp.status_code != 200:
                        self.failed.emit(
                            f"Не удалось скачать обновление (код ответа {resp.status_code})."
                        )
                        return

                    content_len_hdr = resp.headers.get("Content-Length")
                    expected_content_len = int(content_len_hdr) if content_len_hdr and str(content_len_hdr).isdigit() else 0
                    total = expected_content_len or int(self.release_info.asset_size or 0)
                    done = 0
                    hasher = hashlib.sha256()

                    with open(part_path, "wb") as f:
                        for chunk in resp.iter_content(chunk_size=65536):
                            if self._cancelled:
                                break
                            if not chunk:
                                continue
                            f.write(chunk)
                            hasher.update(chunk)
                            done += len(chunk)
                            self.progress.emit(done, total)
                finally:
                    self._active_resp = None

            if self._cancelled:
                if part_path.exists():
                    part_path.unlink(missing_ok=True)
                self.failed.emit("Загрузка обновления отменена пользователем.")
                return

            if expected_content_len > 0 and done != expected_content_len:
                if part_path.exists():
                    part_path.unlink(missing_ok=True)
                self.failed.emit(
                    f"Загрузка файла завершилась неполностью ({done} из {expected_content_len} байт)."
                )
                return

            actual_sha256 = hasher.hexdigest().lower()
            if expected_sha256 and actual_sha256 != expected_sha256:
                if part_path.exists():
                    part_path.unlink(missing_ok=True)
                self.failed.emit(
                    "Контрольная сумма загруженного файла не совпала. Установка прервана из соображений безопасности."
                )
                return

            if target_path.exists():
                target_path.unlink(missing_ok=True)
            part_path.replace(target_path)
            self.finished_ok.emit(str(target_path))
        except requests.RequestException:
            if part_path.exists():
                part_path.unlink(missing_ok=True)
            if self._cancelled:
                self.failed.emit("Загрузка обновления отменена пользователем.")
            else:
                self.failed.emit("Связь прервалась во время загрузки обновления.")
        except Exception as e:
            if part_path.exists():
                part_path.unlink(missing_ok=True)
            if self._cancelled:
                self.failed.emit("Загрузка обновления отменена пользователем.")
            else:
                self.failed.emit(f"Ошибка при загрузке обновления: {e}")
        finally:
            self._session = None
            try:
                session.close()
            except Exception:
                pass


class UpdateDialog(QtWidgets.QDialog):
    """Окно уведомления, загрузки и установки новой версии программы."""

    ready_to_restart = QtCore.pyqtSignal()

    def __init__(self, release_info: ReleaseInfo, parent=None, is_dark: bool = True):
        super().__init__(parent)
        self.release_info = release_info
        self.is_dark = bool(is_dark)
        self.download_worker: Optional[UpdateDownloadWorker] = None
        self.skipped_requested = False

        self.setWindowTitle("Доступно обновление программы")
        self.resize(560, 420)
        self._init_ui()
        self._apply_theme()

    def _init_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setSpacing(10)

        lbl_title = QtWidgets.QLabel(
            f"Доступна новая версия программы: {self.release_info.version}"
        )
        font_title = lbl_title.font()
        font_title.setPointSize(12)
        font_title.setBold(True)
        lbl_title.setFont(font_title)
        root.addWidget(lbl_title)

        kind_text = (
            "установщик программы"
            if self.release_info.is_installer
            else "переносимая сборка"
        )
        lbl_meta = QtWidgets.QLabel(
            f"Текущая версия: {APP_VERSION}  →  Новая версия: {self.release_info.version}   "
            f"({kind_text}, {_format_size_mb(self.release_info.asset_size)})"
        )
        lbl_meta.setWordWrap(True)
        root.addWidget(lbl_meta)

        lbl_notes_caption = QtWidgets.QLabel("Что изменилось в выпуске:")
        root.addWidget(lbl_notes_caption)

        self.notes_view = QtWidgets.QPlainTextEdit()
        self.notes_view.setReadOnly(True)
        notes_text = self.release_info.notes or "Описание изменений не указано."
        self.notes_view.setPlainText(notes_text)
        root.addWidget(self.notes_view, 1)

        self.lbl_status = QtWidgets.QLabel("")
        self.lbl_status.setVisible(False)
        self.lbl_status.setWordWrap(True)
        root.addWidget(self.lbl_status)

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setRange(0, 100)
        root.addWidget(self.progress_bar)

        btn_row = QtWidgets.QHBoxLayout()

        self.btn_open_page = QtWidgets.QPushButton("Открыть страницу выпуска")
        self.btn_open_page.clicked.connect(self._open_release_page)
        btn_row.addWidget(self.btn_open_page)

        self.btn_skip = QtWidgets.QPushButton("Пропустить эту версию")
        self.btn_skip.clicked.connect(self._on_skip_clicked)
        btn_row.addWidget(self.btn_skip)

        btn_row.addStretch()

        self.btn_later = QtWidgets.QPushButton("Позже")
        self.btn_later.clicked.connect(self._on_later_or_cancel)
        btn_row.addWidget(self.btn_later)

        self.btn_update = QtWidgets.QPushButton("Обновить сейчас")
        self.btn_update.setDefault(True)
        self.btn_update.clicked.connect(self._on_update_clicked)
        btn_row.addWidget(self.btn_update)

        root.addLayout(btn_row)

    def _apply_theme(self):
        if self.is_dark:
            self.setStyleSheet(
                """
                QDialog { background-color: #16171d; color: #edf2f4; }
                QLabel { color: #edf2f4; }
                QPlainTextEdit {
                    background-color: #1e1f29; color: #edf2f4;
                    border: 1px solid #2d2f3d; border-radius: 6px; padding: 8px;
                }
                QProgressBar {
                    border: 1px solid #2d2f3d; border-radius: 4px;
                    background-color: #1e1f29; color: #edf2f4; text-align: center;
                }
                QProgressBar::chunk { background-color: #2d6a4f; border-radius: 3px; }
                QPushButton {
                    background-color: #262936; color: #edf2f4;
                    border: 1px solid #3a3f52; border-radius: 5px; padding: 6px 12px;
                }
                QPushButton:hover { background-color: #323646; }
                QPushButton:default { background-color: #2d6a4f; border-color: #40916c; font-weight: 600; }
                QPushButton:default:hover { background-color: #357a5b; }
                """
            )
        else:
            self.setStyleSheet(
                """
                QDialog { background-color: #f8f9fa; color: #212529; }
                QLabel { color: #212529; }
                QPlainTextEdit {
                    background-color: #ffffff; color: #212529;
                    border: 1px solid #ced4da; border-radius: 6px; padding: 8px;
                }
                QProgressBar {
                    border: 1px solid #ced4da; border-radius: 4px;
                    background-color: #ffffff; color: #212529; text-align: center;
                }
                QProgressBar::chunk { background-color: #1b4332; border-radius: 3px; }
                QPushButton {
                    background-color: #e9ecef; color: #212529;
                    border: 1px solid #ced4da; border-radius: 5px; padding: 6px 12px;
                }
                QPushButton:hover { background-color: #dee2e6; }
                QPushButton:default { background-color: #1b4332; color: #ffffff; border-color: #1b4332; font-weight: 600; }
                QPushButton:default:hover { background-color: #2d6a4f; }
                """
            )

    def _open_release_page(self):
        url = self.release_info.html_url or GITHUB_RELEASES_URL
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))

    def _on_skip_clicked(self):
        self.skipped_requested = True
        self.reject()

    def _on_later_or_cancel(self):
        if self.download_worker is not None and self.download_worker.isRunning():
            self.btn_later.setEnabled(False)
            self.lbl_status.setText("Отмена загрузки...")
            self.download_worker.cancel()
        else:
            self.reject()

    def _on_update_clicked(self):
        if self.download_worker is not None and self.download_worker.isRunning():
            return

        if is_frozen_app():
            dest_dir = Path(tempfile.gettempdir()) / "VisionUpdate"
        else:
            dest_dir = Path.home() / "Downloads"

        self.btn_update.setEnabled(False)
        self.btn_skip.setEnabled(False)
        self.btn_later.setText("Отменить загрузку")
        self.lbl_status.setVisible(True)
        self.lbl_status.setText("Подготовка к загрузке обновления...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)

        self.download_worker = UpdateDownloadWorker(self.release_info, dest_dir, parent=self)
        self.download_worker.progress.connect(self._on_download_progress)
        self.download_worker.finished_ok.connect(self._on_download_finished)
        self.download_worker.failed.connect(self._on_download_failed)
        self.download_worker.start()

    def _on_download_progress(self, done: int, total: int):
        if total > 0:
            self.progress_bar.setRange(0, 100)
            pct = max(0, min(100, int((done * 100) / total)))
            self.progress_bar.setValue(pct)
            self.lbl_status.setText(
                f"Загрузка: {_format_size_mb(done)} из {_format_size_mb(total)} ({pct}%)"
            )
        else:
            self.progress_bar.setRange(0, 0)
            self.lbl_status.setText(f"Загружено: {_format_size_mb(done)}")

    def _on_download_failed(self, msg: str):
        self.lbl_status.setText(msg)
        self.progress_bar.setVisible(False)
        self.btn_update.setEnabled(True)
        self.btn_skip.setEnabled(True)
        self.btn_later.setEnabled(True)
        self.btn_later.setText("Позже")

    def _on_download_finished(self, file_path_str: str):
        downloaded = Path(file_path_str)
        if not is_frozen_app():
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(100)
            self.lbl_status.setText(f"Файл сохранён: {downloaded}")
            QtWidgets.QMessageBox.information(
                self,
                "Обновление загружено",
                "Программа запущена из исходного кода, поэтому файл обновления сохранён в папку загрузок:\n"
                f"{downloaded}\n\nЗапустите его вручную или обновите репозиторий через git.",
            )
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(downloaded.parent)))
            self.accept()
            return

        self.lbl_status.setText("Проверка несохранённых данных и запуск установки...")
        parent_win = self.parent()
        if parent_win is not None and hasattr(parent_win, "prepare_for_update_restart"):
            if not parent_win.prepare_for_update_restart():
                self.lbl_status.setText("Обновление отложено: отменено сохранение текущего проекта.")
                self.btn_update.setEnabled(True)
                self.btn_skip.setEnabled(True)
                self.btn_later.setEnabled(True)
                self.btn_later.setText("Позже")
                return

        try:
            self.lbl_status.setText("Распаковка и подготовка обновления...")
            QtWidgets.QApplication.processEvents()
            if _INSTALLER_RE.match(downloaded.name):
                ok = launch_installer_update(downloaded)
            else:
                ok = launch_portable_zip_update(
                    downloaded,
                    app_dir=get_app_base_dir(),
                    exe_path=Path(sys.executable).resolve(),
                    current_pid=os.getpid(),
                )
        except Exception as e:
            ok = False
            if parent_win is not None and hasattr(parent_win, "_skip_close_prompt_on_restart"):
                parent_win._skip_close_prompt_on_restart = False
            self._on_download_failed(f"Не удалось запустить установку обновления: {e}")
            return

        if not ok:
            if parent_win is not None and hasattr(parent_win, "_skip_close_prompt_on_restart"):
                parent_win._skip_close_prompt_on_restart = False
            self._on_download_failed("Не удалось запустить установку загруженного обновления.")
            return

        self.ready_to_restart.emit()
        self.accept()

    def reject(self):
        if self.download_worker is not None and self.download_worker.isRunning():
            self._on_later_or_cancel()
            return
        super().reject()

    def closeEvent(self, event: QtGui.QCloseEvent):
        if self.download_worker is not None and self.download_worker.isRunning():
            self.download_worker.cancel()
            if not self.download_worker.wait(3000):
                _retire_running_worker(self.download_worker)
        super().closeEvent(event)
