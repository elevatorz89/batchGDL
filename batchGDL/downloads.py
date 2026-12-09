import os
import subprocess
import sys
import tempfile
from datetime import datetime

from .config import (
    config,
    config_file_path,
    entry_extra_flags,
    global_flags_string,
    parse_extra_flags,
    reload_config,
)
from .constants import SUBSCRIPTION_LISTS_DIR
from .lists import job_log_path, lists_txt_path


def log_download_job(job_name: str, log_path: str) -> None:
    # also creates the log folder, which gallery-dl needs to exist before it can open the log.
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f'\n-----[Download job "{job_name}" at {stamp}]-----\n'
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(entry)


def clear_log(log_path: str) -> bool:
    # truncates the log so a running job can continue writing to it
    if not os.path.isfile(log_path):
        return False
    with open(log_path, "w", encoding="utf-8"):
        pass
    return True


def build_command(
    *,
    dest_folder: str,
    input_file: str,
    path_key: str,
    archive: str | None = None,
    lists_dir: str = SUBSCRIPTION_LISTS_DIR,
    global_flags: str | None = None,
    extra_flags: str | None = None,
    log_path: str | None = None,
) -> list[str]:
    command = [
        "gallery-dl",
        "--config",
        config_file_path(),
        "--destination",
        f"{config['dl_folder']}/{path_key}_dl/{dest_folder}/",
        "--input-file",
        lists_txt_path(input_file, lists_dir),
    ]
    if archive:
        command.extend(["--download-archive", f"archive/{archive}.sqlite3"])
    if log_path:
        # overrides the log path, keeping any format rules from the config.
        # since gallery-dl defaults to overwriting the log file, append mode is selected here.
        command.extend([
            "-o", f"output.logfile.path={os.path.abspath(log_path)}",
            "-o", "output.logfile.mode=a",
        ])
    command.extend(parse_extra_flags(global_flags))
    command.extend(parse_extra_flags(extra_flags))
    return command


def _download_all_jobs(subs: dict[str, list]) -> list[tuple[str, list[str], str]]:
    global_flags = global_flags_string("global-flags-subscriptions")
    jobs: list[tuple[str, list[str], str]] = []
    for name, tup in subs.items():
        if len(tup) < 3:
            continue
        dest_folder, list_file, archive = tup[0], tup[1], tup[2]
        log_path = job_log_path("subscription", list_file)
        jobs.append(
            (
                name,
                build_command(
                    dest_folder=dest_folder,
                    input_file=list_file,
                    path_key="sub",
                    archive=archive,
                    lists_dir=SUBSCRIPTION_LISTS_DIR,
                    global_flags=global_flags,
                    extra_flags=entry_extra_flags(tup, 3),
                    log_path=log_path,
                ),
                log_path,
            )
        )
    return jobs


def pause(message: str = "Press Enter to close...") -> None:
    try:
        input(message)
    except (EOFError, KeyboardInterrupt):
        pass


def _ensure_work_dir(work_dir: str) -> None:
    try:
        os.chdir(work_dir)
    except OSError:
        print(f"Failed to cd to {work_dir}")
        raise SystemExit(1)


def _build_python_launch_command(
    *,
    prefix: str,
    import_fn: str,
    call_expr: str,
    title: str,
) -> list[str]:
    package_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=".py")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(
            "import sys\n"
            f"sys.path.insert(0, {package_root!r})\n"
            "from batchGDL.system import set_console_title\n"
            f"set_console_title({title!r})\n"
            f"from batchGDL.downloads import pause, {import_fn}\n"
            "try:\n"
            f"    {call_expr}\n"
            "except KeyboardInterrupt:\n"
            '    print("\\nInterrupted by user.")\n'
            "finally:\n"
            "    pause()\n"
        )
    return [sys.executable, path]


def run_gallery_dl(command: list[str], work_dir: str) -> None:
    _ensure_work_dir(work_dir)
    result = subprocess.run(command)
    if result.returncode != 0:
        print(f"Download finished with errors. (Code {result.returncode}.)")


def build_download_job_command(
    command: list[str],
    *,
    work_dir: str | None = None,
    title: str | None = None,
) -> list[str]:
    work_dir = os.path.abspath(work_dir or os.getcwd())
    return _build_python_launch_command(
        prefix="batchGDL_download_job_",
        import_fn="run_gallery_dl",
        call_expr=f"run_gallery_dl({command!r}, {work_dir!r})",
        title=title or "batchGDL — Download",
    )


def run_download_all(jobs: list[tuple[str, list[str], str]], work_dir: str) -> None:
    reload_config()
    _ensure_work_dir(work_dir)

    print(f"Download All: {len(jobs)} subscription(s)")
    print()
    try:
        for index, (name, command, log_path) in enumerate(jobs, start=1):
            print(f"[{index}/{len(jobs)}] {name}")
            try:
                log_download_job(name, log_path)
            except OSError as e:
                print(f"Could not write log header: {e}")
            try:
                result = subprocess.run(command)
            except KeyboardInterrupt:
                print("\nInterrupted by user.")
                break
            if result.returncode != 0:
                print("Job completed with errors. Continuing.")
            print()
        else:
            print(f"Finished downloading ({len(jobs)} subscription(s)).")
    except KeyboardInterrupt:
        print("\nInterrupted by user.")


def build_download_all_command(subs: dict[str, list], *, work_dir: str | None = None) -> list[str]:
    work_dir = os.path.abspath(work_dir or os.getcwd())
    jobs = _download_all_jobs(subs)
    return _build_python_launch_command(
        prefix="batchGDL_download_all_",
        import_fn="run_download_all",
        call_expr=f"run_download_all({jobs!r}, {work_dir!r})",
        title="batchGDL — Download All Subscriptions",
    )


def run_oauth_reset(sites: list[str], gdl_config: str) -> None:
    # Disables writing to a log file
    no_log = ["-o", "output.logfile=null"]
    print(f"OAuth reset: {len(sites)} site(s)")
    print()
    try:
        for index, site in enumerate(sites, start=1):
            print(f"[{index}/{len(sites)}] {site}")
            clear = subprocess.run(
                ["gallery-dl", "--clear-cache", site, "--config", gdl_config, *no_log],
            )
            if clear.returncode != 0:
                print(f"Cache clear for {site} exited with code {clear.returncode}.")
            try:
                result = subprocess.run(
                    ["gallery-dl", f"oauth:{site}", "--config", gdl_config, *no_log],
                )
            except KeyboardInterrupt:
                print("\nInterrupted by user.")
                break
            if result.returncode != 0:
                print(f"OAuth for {site} exited with code {result.returncode}.")
            print()
            if index < len(sites):
                pause("Press Enter to continue to the next site...")
        else:
            print(f"Finished OAuth reset ({len(sites)} site(s)).")
    except KeyboardInterrupt:
        print("\nInterrupted by user.")


def build_oauth_reset_command(sites: list[str], *, gdl_config: str | None = None) -> list[str]:
    gdl_config = gdl_config or config_file_path()
    return _build_python_launch_command(
        prefix="batchGDL_oauth_reset_",
        import_fn="run_oauth_reset",
        call_expr=f"run_oauth_reset({sites!r}, {gdl_config!r})",
        title="batchGDL — OAuth Reset",
    )
