import os

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll, ItemGrid
from textual.screen import ModalScreen
from textual.widgets import Button, Label, Input

from .config import save_config, job_section
from .constants import APPEND_LISTS_DIR, JOB_LOG_DIRS, SINGLE_LISTS_DIR, SUBSCRIPTION_LISTS_DIR
from .downloads import clear_log
from .jobs import (
    LIST_FIELDS, SUBSCRIPTION_FIELDS, build_list_entry, build_subscription_entry, save_job_entry,
)
from .lists import append_list_name, job_log_path, lists_txt_path
from .system import move_to_trash, clear_list_trash

_MODAL_SCROLL = "list-modal list-modal-scroll"

def compose_entry_fields(
    fields: tuple[tuple[str, str, str], ...],
    *,
    values: dict[str, str] | None = None,
    id_prefix: str = "",
) -> ComposeResult:
    values = values or {}
    for label, input_id, placeholder in fields:
        yield Label(label)
        yield Input(
            value=values.get(input_id, ""),
            id=f"{id_prefix}{input_id}" if id_prefix else input_id,
            placeholder=placeholder,
        )


def compose_entry_form(title: str, fields: tuple[tuple[str, str, str], ...]) -> ComposeResult:
    with VerticalScroll(classes=_MODAL_SCROLL):
        yield Label(title, classes="list-modal-title")
        yield from compose_entry_fields(fields)
        yield Label("", id="entry-error", classes="list-modal-error")
        with ItemGrid(classes="list-modal-actions", min_column_width=14):
            yield Button("Add", id="entry-confirm", variant="primary")
            yield Button("Cancel", id="entry-cancel")


class EntryModal(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    _FIELDS: tuple[tuple[str, str, str], ...] = ()
    _TITLE = "Add"
    _CONFIG_SECTION = ""
    _LISTS_DIR = SUBSCRIPTION_LISTS_DIR

    def build_entry(self, values: dict[str, str], error: Label) -> list[str] | None:
        raise NotImplementedError

    def compose(self) -> ComposeResult:
        yield from compose_entry_form(self._TITLE, self._FIELDS)

    def on_mount(self) -> None:
        self.query_one("#display-name", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def _field_values(self) -> dict[str, str]:
        return {
            input_id: self.query_one(f"#{input_id}", Input).value.strip()
            for _, input_id, _ in self._FIELDS
        }

    @on(Button.Pressed, "#entry-cancel")
    def on_cancel_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(False)

    @on(Input.Submitted)
    @on(Button.Pressed, "#entry-confirm")
    def on_submit(self, event: object) -> None:
        self._submit()

    def _submit(self) -> None:
        error = self.query_one("#entry-error", Label)
        values = self._field_values()
        display_name = values.get("display-name", "")
        if not display_name:
            error.update("Display name is required.")
            return

        section = job_section(self._CONFIG_SECTION)
        if display_name in section:
            kind = "subscription" if self._CONFIG_SECTION == "subscription" else "list"
            error.update(f"A {kind} with that display name already exists.")
            return

        entry = self.build_entry(values, error)
        if entry is None:
            return

        save_job_entry(
            section=self._CONFIG_SECTION,
            lists_dir=self._LISTS_DIR,
            original_name=None,
            values=values,
            entry=entry,
        )
        self.dismiss(True)


class ListModal(EntryModal):
    _FIELDS = LIST_FIELDS
    _TITLE = "Add List"
    _CONFIG_SECTION = "single"
    _LISTS_DIR = SINGLE_LISTS_DIR

    def build_entry(self, values: dict[str, str], error: Label) -> list[str] | None:
        return build_list_entry(values)


class SubscriptionModal(EntryModal):
    _FIELDS = SUBSCRIPTION_FIELDS
    _TITLE = "Add Subscription"
    _CONFIG_SECTION = "subscription"
    _LISTS_DIR = SUBSCRIPTION_LISTS_DIR

    def build_entry(self, values: dict[str, str], error: Label) -> list[str] | None:
        return build_subscription_entry(values)


class DeleteEntryModal(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(
        self,
        title: str,
        item_name: str,
        config_section: str,
        *,
        note: str = "The list file on disk is kept.",
        list_file: str | None = None,
        trash_list_file: bool = False,
        lists_dir: str = SUBSCRIPTION_LISTS_DIR,
    ) -> None:
        super().__init__()
        self.title_text = title
        self.item_name = item_name
        self.config_section = config_section
        self.note = note
        self.list_file = list_file
        self.trash_list_file = trash_list_file
        self.lists_dir = lists_dir

    def compose(self) -> ComposeResult:
        with Vertical(classes="list-modal"):
            yield Label(self.title_text, classes="list-modal-title")
            yield Label(f'Delete "{self.item_name}" from the app?')
            yield Label(self.note, classes="list-modal-note")
            with ItemGrid(classes="list-modal-actions", min_column_width=14):
                yield Button("Delete", id="delete-entry-confirm", variant="error")
                yield Button("Cancel", id="delete-entry-cancel")

    def action_cancel(self) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#delete-entry-cancel")
    def on_cancel_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#delete-entry-confirm")
    def on_confirm_pressed(self, event: Button.Pressed) -> None:
        # if the log is open, the below fails.
        if self.list_file and self.config_section in JOB_LOG_DIRS:
            log_path = job_log_path(self.config_section, self.list_file)
            if os.path.isfile(log_path):
                stem, extension = os.path.splitext(os.path.basename(log_path))
                try:
                    move_to_trash(log_path, f"{stem}_log{extension}")
                except OSError:
                    self.app.notify(
                        "Delete failed as log file is open. (Is this job currently running?)",
                        severity="error",
                    )
                    return

        if self.trash_list_file and self.list_file:
            path = lists_txt_path(self.list_file, self.lists_dir)
            if os.path.isfile(path):
                try:
                    move_to_trash(path)
                except OSError as e:
                    self.app.notify(f"Could not move list file to trash: {e}", severity="error")
                    return
            if self.config_section == "subscription":
                # If the append list could not be moved to the trash, notify the user.
                append_path = lists_txt_path(append_list_name(self.list_file), APPEND_LISTS_DIR)
                if os.path.isfile(append_path):
                    try:
                        move_to_trash(append_path)
                    except OSError as e:
                        self.app.notify(
                            f"Could not move append list to trash ({e}). It was left in {APPEND_LISTS_DIR}.",
                            severity="warning",
                        )

        job_section(self.config_section).pop(self.item_name, None)
        save_config()
        self.dismiss(True)


class ClearTrashModal(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="list-modal"):
            yield Label("Empty Trash", classes="list-modal-title")
            yield Label("Empty the trash?")
            yield Label("This cannot be undone.", classes="list-modal-note")
            with ItemGrid(classes="list-modal-actions", min_column_width=14):
                yield Button("Delete", id="clear-trash-confirm", variant="error")
                yield Button("Cancel", id="clear-trash-cancel")

    def action_cancel(self) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#clear-trash-cancel")
    def on_cancel_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#clear-trash-confirm")
    def on_confirm_pressed(self, event: Button.Pressed) -> None:
        try:
            removed = clear_list_trash()
        except OSError as e:
            self.app.notify(f"Could not empty the trash: {e}", severity="error")
            return
        if removed:
            self.app.notify(f"Deleted {removed} file(s) from the trash.", severity="information")
        else:
            self.app.notify("The trash is already empty.", severity="information")
        self.dismiss(True)


class ClearLogModal(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, job_name: str, log_path: str) -> None:
        super().__init__()
        self.job_name = job_name
        self.log_path = log_path

    def compose(self) -> ComposeResult:
        with Vertical(classes="list-modal"):
            yield Label("Clear Log", classes="list-modal-title")
            yield Label(f'Clear the log for "{self.job_name}"?')
            yield Label("This cannot be undone.", classes="list-modal-note")
            with ItemGrid(classes="list-modal-actions", min_column_width=14):
                yield Button("Clear", id="clear-log-confirm", variant="error")
                yield Button("Cancel", id="clear-log-cancel")

    def action_cancel(self) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#clear-log-cancel")
    def on_cancel_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#clear-log-confirm")
    def on_confirm_pressed(self, event: Button.Pressed) -> None:
        try:
            cleared = clear_log(self.log_path)
        except OSError as e:
            self.app.notify(f"Could not clear log: {e}", severity="error")
            return
        if cleared:
            self.app.notify(f'Cleared the log for "{self.job_name}".', severity="information")
        else:
            self.app.notify("There's no log to clear.", severity="information")
        self.dismiss(True)