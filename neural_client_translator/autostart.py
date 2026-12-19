"""Windows shortcuts (.lnk) via PowerShell + WScript.Shell: desktop shortcut and autostart."""

from __future__ import annotations

from .i18n import _T

import base64
import ctypes
import subprocess
import sys
from pathlib import Path

from .errors import VTError

PROJECT_DIR: Path = Path(__file__).resolve().parent.parent
LNK_NAME = "Translator for the Neural Client.lnk"
CREATE_NO_WINDOW = 0x08000000
CSIDL_DESKTOPDIRECTORY = 0x0010
CSIDL_STARTUP = 0x0007


def pythonw_path(project_dir: Path = PROJECT_DIR) -> Path:
    return Path(project_dir) / ".venv" / "Scripts" / "pythonw.exe"


def is_frozen() -> bool:
    """True inside the installed NeuralClientTranslator.exe (PyInstaller build)."""
    return bool(getattr(sys, "frozen", False))


def launch_command(project_dir: Path = PROJECT_DIR) -> tuple[Path, str, Path]:
    """(target, arguments, working folder) that starts the program."""
    if is_frozen():
        exe = Path(sys.executable)
        return exe, "", exe.parent
    return pythonw_path(project_dir), "-m neural_client_translator", Path(project_dir)


def _special_folder(csidl: int) -> Path:
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) != 0:
        raise VTError(_T("Не удалось найти системную папку Windows"))
    return Path(buf.value)


def desktop_dir() -> Path:
    return _special_folder(CSIDL_DESKTOPDIRECTORY)


def startup_dir() -> Path:
    return _special_folder(CSIDL_STARTUP)


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def create_shortcut(lnk: Path, project_dir: Path = PROJECT_DIR, icon: Path | None = None,
                    runner=subprocess.run) -> None:
    target, arguments, workdir = launch_command(project_dir)
    if icon is None and is_frozen():
        icon = target
    lines = [
        "$ErrorActionPreference = 'Stop'",
        "$ws = New-Object -ComObject WScript.Shell",
        f"$s = $ws.CreateShortcut({_ps_quote(lnk)})",
        f"$s.TargetPath = {_ps_quote(target)}",
        f"$s.Arguments = {_ps_quote(arguments)}",
        f"$s.WorkingDirectory = {_ps_quote(workdir)}",
        f"$s.Description = {_ps_quote('Translator for the Neural Client')}",
    ]
    if icon is not None:
        lines.append(f"$s.IconLocation = {_ps_quote(str(icon) + ',0')}")
    lines.append("$s.Save()")
    encoded = base64.b64encode("\n".join(lines).encode("utf-16-le")).decode("ascii")
    cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-EncodedCommand", encoded]
    try:
        proc = runner(cmd, capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    except OSError:
        raise VTError(_T("Не удалось создать ярлык: PowerShell недоступен")) from None
    if proc.returncode != 0:
        raise VTError(_T("Не удалось создать ярлык {name}", name=Path(lnk).name))


def is_autostart_enabled(folder: Path | None = None) -> bool:
    return ((folder or startup_dir()) / LNK_NAME).exists()


def set_autostart(enabled: bool, folder: Path | None = None, icon: Path | None = None,
                  runner=subprocess.run) -> None:
    lnk = (folder or startup_dir()) / LNK_NAME
    if enabled:
        create_shortcut(lnk, icon=icon, runner=runner)
    else:
        try:
            lnk.unlink(missing_ok=True)
        except OSError:
            raise VTError(_T("Не удалось убрать программу из автозагрузки")) from None


# ---------------------------------------------------------------- macOS: a LaunchAgent instead of a shortcut

if sys.platform == "darwin":
    import plistlib

    AGENT_LABEL = "org.neuralclient.translator"

    def _agent_path(folder: Path | None = None) -> Path:
        return (folder or Path.home() / "Library" / "LaunchAgents") / f"{AGENT_LABEL}.plist"

    def launch_command(project_dir: Path = PROJECT_DIR) -> tuple[Path, str, Path]:     # noqa: F811
        if is_frozen():
            exe = Path(sys.executable)
            return exe, "", exe.parent
        return Path(project_dir) / ".venv" / "bin" / "python", "-m neural_client_translator", Path(project_dir)

    def is_autostart_enabled(folder: Path | None = None) -> bool:                       # noqa: F811
        return _agent_path(folder).exists()

    def set_autostart(enabled: bool, folder: Path | None = None, icon: Path | None = None,   # noqa: F811
                      runner=subprocess.run) -> None:
        path = _agent_path(folder)
        try:
            if not enabled:
                path.unlink(missing_ok=True)
                return
            target, args, cwd = launch_command()
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "wb") as f:
                plistlib.dump({"Label": AGENT_LABEL, "ProgramArguments": [str(target)] + args.split(),
                               "WorkingDirectory": str(cwd), "RunAtLoad": True, "ProcessType": "Interactive"}, f)
        except OSError:
            raise VTError(_T("Не удалось убрать программу из автозагрузки") if not enabled
                          else _T("Не удалось добавить программу в автозагрузку")) from None

    def desktop_dir() -> Path:                                                          # noqa: F811
        return Path.home() / "Desktop"
