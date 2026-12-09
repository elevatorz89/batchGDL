import os

from .config import config, save_config, entry_extra_flags, job_section, with_extra_flags
from .constants import APPEND_LISTS_DIR, JOB_LOG_DIRS
from .lists import append_list_name, slug_list_name, ensure_or_rename_list_txt, lists_txt_path


class ListFileConflict(Exception):
    # raised when renaming a list file would collide with a file that already exists.
    pass


class JobLogInUse(Exception):
    # raised when the job's log can't be renamed, usually because a download already has it open.
    pass

LIST_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("Display name", "display-name", "Display name..."),
    ("List filename", "list-file", "Defaults to display name"),
    ("Destination folder", "dest-folder", "Defaults to list filename"),
    ("Extra flags", "extra-flags", 'Optional, e.g. --write-metadata --filter "score > 10"'),
)

SUBSCRIPTION_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("Display name", "display-name", "My Subscription"),
    ("List filename", "list-file", "Defaults to display name"),
    ("Destination folder", "dest-folder", "Defaults to list filename"),
    ("Archive filename", "archive-file", "Defaults to list filename"),
    ("Extra flags", "extra-flags", 'Optional, e.g. --write-metadata --filter "score > 10"'),
)


def list_initial_values(original_name: str | None) -> dict[str, str]:
    if not original_name:
        return {}
    entry = job_section("single").get(original_name)
    if not entry or len(entry) < 2:
        return {"display-name": original_name}
    return {
        "display-name": original_name,
        "list-file": entry[0],
        "dest-folder": entry[1],
        "extra-flags": entry_extra_flags(entry, 2),
    }


def subscription_initial_values(original_name: str | None) -> dict[str, str]:
    if not original_name:
        return {}
    entry = job_section("subscription").get(original_name)
    if not entry or len(entry) < 2:
        return {"display-name": original_name}
    return {
        "display-name": original_name,
        "dest-folder": entry[0],
        "list-file": entry[1],
        "archive-file": entry[2] if len(entry) > 2 else "",
        "extra-flags": entry_extra_flags(entry, 3),
    }


def build_list_entry(values: dict[str, str]) -> list[str]:
    display_name = values["display-name"]
    list_file = slug_list_name(values.get("list-file", "") or display_name)
    dest_folder = slug_list_name(values.get("dest-folder", "") or list_file)
    return with_extra_flags([list_file, dest_folder], values.get("extra-flags", ""))


def build_subscription_entry(values: dict[str, str]) -> list[str]:
    display_name = values["display-name"]
    list_file = slug_list_name(values.get("list-file", "") or display_name)
    dest_folder = slug_list_name(values.get("dest-folder", "") or list_file)
    archive_file = slug_list_name(values.get("archive-file", "") or list_file)
    return with_extra_flags(
        [dest_folder, list_file, archive_file],
        values.get("extra-flags", ""),
    )


def list_file_from_values(values: dict[str, str]) -> str | None:
    display_name = values.get("display-name", "")
    list_file = values.get("list-file", "")
    if not (display_name or list_file):
        return None
    return slug_list_name(list_file or display_name)


def list_file_from_entry(section: str, entry: list) -> str | None:
    index_by_section = {"single": 0, "subscription": 1}
    index = index_by_section.get(section)
    if index is None:
        return None
    return entry[index] if len(entry) > index else None


def _rename_conflicts(old_name: str, new_name: str, lists_dir: str) -> bool:
    if old_name == new_name:
        return False
    old_path = lists_txt_path(old_name, lists_dir)
    new_path = lists_txt_path(new_name, lists_dir)
    if not (os.path.isfile(old_path) and os.path.isfile(new_path)):
        return False
    return not os.path.samefile(old_path, new_path)


def save_job_entry(
    *,
    section: str,
    lists_dir: str,
    original_name: str | None,
    values: dict[str, str],
    entry: list[str],
) -> str:
    # returns saved display name. raises ListFileConflict without changing anything
    # if the new list filename (or its append list or log) already exists.
    display_name = values["display-name"]
    section_data = job_section(section)

    old_list_file = None
    if original_name and original_name in section_data:
        old_list_file = list_file_from_entry(section, section_data[original_name])

    new_list_file = list_file_from_values(values)
    if old_list_file and new_list_file:
        if _rename_conflicts(old_list_file, new_list_file, lists_dir):
            raise ListFileConflict(f'A list file named "{new_list_file}" already exists.')
        if section == "subscription" and _rename_conflicts(
            append_list_name(old_list_file), append_list_name(new_list_file), APPEND_LISTS_DIR
        ):
            raise ListFileConflict(
                f'An append list named "{append_list_name(new_list_file)}" already exists.'
            )
        if _rename_conflicts(old_list_file, new_list_file, JOB_LOG_DIRS[section]):
            raise ListFileConflict(
                f'A log named "{new_list_file}" already exists in {JOB_LOG_DIRS[section]}.'
            )

    if new_list_file:
        if old_list_file:
            # if a job is currently running, the below fails.
            try:
                ensure_or_rename_list_txt(
                    old_list_file, new_list_file, JOB_LOG_DIRS[section], create_if_missing=False
                )
            except OSError as e:
                raise JobLogInUse("Update failed as log file is open. (Is this job currently running?)") from e
        ensure_or_rename_list_txt(old_list_file, new_list_file, lists_dir)
        if section == "subscription" and old_list_file:
            # Keep the subscription's append list (if it has one) matched to its list file.
            ensure_or_rename_list_txt(
                append_list_name(old_list_file),
                append_list_name(new_list_file),
                APPEND_LISTS_DIR,
                create_if_missing=False,
            )

    if original_name and original_name != display_name and original_name in section_data:
        renamed = {
            (display_name if name == original_name else name): value
            for name, value in section_data.items()
            if name != display_name
        }
        renamed[display_name] = entry
        section_data.clear()
        section_data.update(renamed)
    else:
        section_data[display_name] = entry
    save_config()
    return display_name


def global_flags_value(config_key: str) -> str:
    flags = config.get(config_key) or []
    if isinstance(flags, str):
        return flags
    return " ".join(str(flag) for flag in flags)


def save_global_flags(config_key: str, value: str) -> None:
    value = value.strip().replace('"', "'")
    config[config_key] = [value] if value else []
    save_config()
