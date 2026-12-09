import os
import sys
import json
import shlex
import shutil
import subprocess

from .constants import TRASH_LISTS_DIR


def open_editor(path: str) -> None:
    path = os.path.abspath(path)
    if sys.platform.startswith("darwin"):
        subprocess.Popen(
            ["open", path],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    elif os.name == "nt":
        # weird workaround to stop output(?) text from appearing in the terminal
        subprocess.Popen(
            ["cmd", "/c", "start", "", path],
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        opener = shutil.which("xdg-open") or shutil.which("gio")
        if not opener:
            raise OSError("No suitable file opener found for this platform")
        subprocess.Popen(
            [opener, path],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def move_to_trash(path: str, filename: str | None = None) -> None:
    path = os.path.abspath(path)
    if not os.path.lexists(path):
        return

    trash_dir = os.path.abspath(TRASH_LISTS_DIR)
    os.makedirs(trash_dir, exist_ok=True)

    filename = filename or os.path.basename(path)
    destination = os.path.join(trash_dir, filename)
    if os.path.lexists(destination):
        stem, extension = os.path.splitext(filename)
        suffix = 1
        while True:
            candidate = os.path.join(trash_dir, f"{stem}_{suffix}{extension}")
            if not os.path.lexists(candidate):
                destination = candidate
                break
            suffix += 1

    try:
        shutil.move(path, destination)
    except OSError:
        # falls back to copy then delete
        if os.path.lexists(path) and os.path.lexists(destination):
            os.remove(destination)
        raise


def clear_list_trash() -> int:
    trash_dir = os.path.abspath(TRASH_LISTS_DIR)
    if not os.path.isdir(trash_dir):
        return 0

    removed = 0
    with os.scandir(trash_dir) as entries:
        for entry in entries:
            if not entry.is_file(follow_symlinks=False) and not entry.is_symlink():
                continue
            os.unlink(entry.path)
            removed += 1
    return removed


# there HAS to be a better way to do this.
# but this works, so it'll probably be a 0.3 change
def _unix_console_command(command: list[str], cwd: str) -> list[str] | None:
    shell_line = f"cd {shlex.quote(cwd)} && exec {shlex.join(command)}"
    if sys.platform.startswith("darwin"):
        return [
            "osascript",
            "-e",
            f'tell application "Terminal" to do script {json.dumps(shell_line)}',
        ]
    for launcher in (
        ["xdg-terminal-exec", "bash", "-lc", shell_line],
        ["x-terminal-emulator", "-e", "bash", "-lc", shell_line],
        ["gnome-terminal", "--", "bash", "-lc", shell_line],
        ["konsole", "-e", "bash", "-lc", shell_line],
        ["xfce4-terminal", "-e", f"bash -lc {shlex.quote(shell_line)}"],
        ["xterm", "-e", "bash", "-lc", shell_line],
    ):
        if shutil.which(launcher[0]):
            return launcher
    return None


def _new_console_process(command: list[str], *, cwd: str | None = None) -> subprocess.Popen:
    work_dir = os.path.abspath(cwd or os.getcwd())
    if os.name == "nt":
        return subprocess.Popen(
            command,
            creationflags=subprocess.CREATE_NEW_CONSOLE,
            cwd=work_dir,
        )
    launch = _unix_console_command(command, work_dir) or command
    return subprocess.Popen(
        launch,
        cwd=None if launch is not command else work_dir,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def set_console_title(title: str) -> None:
    safe = "".join(c for c in title if c.isprintable())
    if not safe:
        return
    if os.name == "nt":
        # renames console window on windows
        try:
            import ctypes

            getattr(ctypes.WinDLL("kernel32", use_last_error=True), "SetConsoleTitleW")(safe)
        except (AttributeError, OSError, ValueError, TypeError):
            pass
        return
    if sys.stdout.isatty():
        # uses OSC 0 to rename macOS Terminal, gnome-terminal, xterm, etc.
        sys.stdout.write(f"\033]0;{safe}\007")
        sys.stdout.flush()


def spawn_new_console(command: list[str], *, cwd: str | None = None) -> None:
    _new_console_process(command, cwd=cwd)
