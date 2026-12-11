import os

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, ItemGrid, Vertical
from textual.widgets import Button, Label, Log, Markdown, Static, Switch, TabbedContent, TabPane

from ..config import (
    flags_without_option, global_flags_string, job_section,
    single_list_entry, subscription_entry,
)
from ..constants import APPEND_LISTS_DIR, SINGLE_LISTS_DIR, SUBSCRIPTION_LISTS_DIR
from ..downloads import build_command, build_download_all_command, build_download_job_command, log_download_job
from ..lists import append_list_name, ensure_list_txt, job_log_path, list_file_is_empty, lists_txt_path
from ..modals import ClearLogModal
from ..system import spawn_new_console
from .common import DOWNLOAD_ALL_LABEL, open_editor_path

_LOG_VIEW_MAX_BYTES = 512 * 1024


class SelectionCard(Vertical):
    # bordered card showing a name, a type subtitle, and aligned label/value rows.

    def __init__(self, title: str, *, id: str | None = None) -> None:
        super().__init__(id=id, classes="selection-card -empty")
        self.border_title = title

    def compose(self) -> ComposeResult:
        yield Label("", classes="selection-card-name")
        yield Static("", classes="selection-card-details")

    def show(
        self,
        name: str | None,
        subtitle: str | None = None,
        rows: list[tuple[str, str | None]] | None = None,
        *,
        hint: str = "",
    ) -> None:
        title = self.query_one(".selection-card-name", Label)
        details = self.query_one(".selection-card-details", Static)
        self.set_class(not name, "-empty")
        self.border_subtitle = subtitle if name else None
        if not name:
            title.update("Nothing selected")
            details.display = bool(hint)
            details.update(Text(hint, style="italic"))
            return

        title.update(Text(name, style="bold"))
        rows = [(label, value) for label, value in rows or [] if value]
        details.display = bool(rows)
        if not rows:
            return
        width = max(len(label) for label, _ in rows)
        text = Text()
        for i, (label, value) in enumerate(rows):
            if i:
                text.append("\n")
            text.append(f"{label:<{width}}  ", style="dim")
            text.append(str(value))
        details.update(text)


class DownloadPane(Vertical):

    def __init__(self) -> None:
        super().__init__(id="download-pane")
        self._kind: str | None = None
        self._name: str | None = None

    def compose(self) -> ComposeResult:
        with TabbedContent(id="download-tabs"):
            with TabPane("Downloader", id="download-main-tab"):
                yield SelectionCard("Selected List", id="download-selection-card")
                yield ItemGrid(
                    Button("Download", id="download-button", variant="primary", disabled=True),
                    classes="list-actions",
                    min_column_width=14,
                )
            with TabPane("Append", id="download-append-tab"):
                yield Markdown(
                    "Downloads from this tab will only include links in the below append list and ignore date filters. "
                    "If you wish to download absolutely everything even if it's been downloaded before, toggle the ignore switch below."
                )
                yield SelectionCard("Append List", id="append-selection-card")
                yield Horizontal(
                    Static("Ignore archive: ", classes="ignore-archive-label"),
                    Switch(id="ignore-archive"),
                    classes="subs-horizontal",
                )
                yield ItemGrid(
                    Button("Edit Append List", id="edit-append-list-button"),
                    classes="subs-actions",
                    min_column_width=16,
                )
                yield ItemGrid(
                    Button("Download (Append)", id="download-append-button", variant="primary"),
                    classes="subs-actions",
                    min_column_width=16,
                )
            with TabPane("Logs", id="download-logs-tab"):
                yield Static("", id="job-log-status")
                yield Log(id="job-log", highlight=False)
                yield ItemGrid(
                    Button("Refresh", id="refresh-log-button"),
                    Button("Open in Editor", id="open-log-button"),
                    Button("Clear Log", id="clear-log-button", variant="error"),
                    classes="subs-actions",
                    min_column_width=14,
                )
    ############################ Selection ############################

    def reload_from_config(self) -> None:
        self.set_selection(self._kind, self._name, reset_options=False)

    def set_selection(self, kind: str | None, name: str | None, *, reset_options: bool = True) -> None:
        self._kind = kind
        self._name = name
        self.query_one("#download-button", Button).disabled = not (kind and name)
        self._update_selection_card(kind, name)
        self._update_append_card()

        # forces ignore archive to be toggled off when picking a different entry
        if reset_options:
            self.query_one("#ignore-archive", Switch).value = False

        # locks append and logs tabs on the download all screen, and the append tab for single lists
        tabs = self.query_one("#download-tabs", TabbedContent)
        download_all = kind == "subscription" and name == DOWNLOAD_ALL_LABEL
        if kind == "single" or download_all:
            if tabs.active == "download-append-tab" or download_all:
                tabs.active = "download-main-tab"
            tabs.disable_tab("download-append-tab")
        else:
            tabs.enable_tab("download-append-tab")
        if download_all:
            tabs.disable_tab("download-logs-tab")
        else:
            tabs.enable_tab("download-logs-tab")
        if tabs.active == "download-logs-tab":
            self._reload_log()

    def _update_selection_card(self, kind: str | None, name: str | None) -> None:
        card = self.query_one("#download-selection-card", SelectionCard)
        if not (kind and name):
            card.show(None, hint="Pick a list or subscription from the sidebar.")
            return

        if kind == "single":
            entry = single_list_entry(name)
            card.show(name, "Single list", [("Extra flags", entry[2] if entry else None)])
        elif name == DOWNLOAD_ALL_LABEL:
            subs = job_section("subscription")
            card.show(name, "All subscriptions", [("Subscriptions", str(len(subs)))])
        else:
            entry = subscription_entry(name)
            card.show(name, "Subscription", [("Extra flags", entry[3] if entry else None)])

    def _update_append_card(self) -> None:
        card = self.query_one("#append-selection-card", SelectionCard)
        name = self._name
        if self._kind != "subscription" or not name or name == DOWNLOAD_ALL_LABEL:
            card.show(None, hint="Select a single subscription first.")
            return
        card.show(name)

    ############################ Logs ############################

    def _selected_log_path(self) -> str | None:
        name = self._name
        if not name or name == DOWNLOAD_ALL_LABEL:
            return None
        if self._kind == "single":
            entry = single_list_entry(name)
            return job_log_path("single", entry[0]) if entry else None
        if self._kind == "subscription":
            entry = subscription_entry(name)
            return job_log_path("subscription", entry[1]) if entry else None
        return None

    def _set_log_status(self, message: str) -> None:
        status = self.query_one("#job-log-status", Static)
        status.display = bool(message)
        status.update(Text(message, style="italic"))

    def _reload_log(self) -> None:
        log = self.query_one("#job-log", Log)
        log.clear()
        path = self._selected_log_path()
        if not path:
            self._set_log_status("Select a list to view its log.")
            return
        if not os.path.isfile(path):
            self._set_log_status("")
            return
        try:
            with open(path, "rb") as fh:
                size = fh.seek(0, os.SEEK_END)
                truncated = size > _LOG_VIEW_MAX_BYTES
                fh.seek(size - _LOG_VIEW_MAX_BYTES if truncated else 0)
                if truncated:
                    fh.readline()
                data = fh.read()
        except OSError as e:
            self._set_log_status(f"Could not read log: {e}")
            return
        if truncated:
            self._set_log_status("Showing the end of a large log. Use \"Open in Editor\" to see all of it.")
        else:
            self._set_log_status("")
        log.write_lines(data.decode("utf-8", errors="replace").splitlines())

    @on(TabbedContent.TabActivated, "#download-tabs", pane="#download-logs-tab")
    def on_logs_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        self._reload_log()

    @on(Button.Pressed, "#refresh-log-button")
    def on_refresh_log_pressed(self, event: Button.Pressed) -> None:
        self._reload_log()

    @on(Button.Pressed, "#open-log-button")
    def on_open_log_pressed(self, event: Button.Pressed) -> None:
        path = self._selected_log_path()
        if not path:
            self.notify("Select a list or subscription first.", severity="warning")
            return
        open_editor_path(self, path)

    @on(Button.Pressed, "#clear-log-button")
    def on_clear_log_pressed(self, event: Button.Pressed) -> None:
        path = self._selected_log_path()
        if not path or not self._name:
            self.notify("Select a list or subscription first.", severity="warning")
            return
        if not os.path.isfile(path):
            self.notify("There's no log to clear.", severity="information")
            return

        def on_dismiss(cleared: bool | None) -> None:
            if cleared:
                self._reload_log()

        self.app.push_screen(ClearLogModal(self._name, path), on_dismiss)

    ############################ Append ############################

    def _append_target(self) -> tuple[str, tuple[str, str, str | None, str]] | None:
        # gets (name, subscription entry) for the selected subscription, or posts a warning if None.
        name = self._name
        if self._kind != "subscription" or not name or name == DOWNLOAD_ALL_LABEL:
            self.notify("Select a single subscription first.", severity="warning")
            return None
        subscription = subscription_entry(name)
        if not subscription:
            self.notify("Unknown subscription.", severity="warning")
            return None
        return name, subscription

    @on(Button.Pressed, "#edit-append-list-button")
    def on_edit_append_list_pressed(self, event: Button.Pressed) -> None:
        target = self._append_target()
        if not target:
            return
        _, (_, list_file, _, _) = target
        append_file = append_list_name(list_file)
        ensure_list_txt(append_file, APPEND_LISTS_DIR)
        open_editor_path(self, lists_txt_path(append_file, APPEND_LISTS_DIR))

    @on(Button.Pressed, "#download-append-button")
    def on_download_append_pressed(self, event: Button.Pressed) -> None:
        target = self._append_target()
        if not target:
            return
        name, (dest_folder, list_file, archive, extra_flags) = target
        append_file = append_list_name(list_file)
        if list_file_is_empty(append_file, APPEND_LISTS_DIR):
            self.notify(
                f'The append list for "{name}" is empty. Use "Edit Append List" to add links.',
                severity="warning",
            )
            return

        # Append downloads must not skip media, so drop the subscription's --filter.
        global_flags = flags_without_option(
            global_flags_string("global-flags-subscriptions"), "--filter"
        )
        use_archive = None if self.query_one("#ignore-archive", Switch).value else archive

        self._run_download(
            dest_folder=dest_folder,
            input_file=append_file,
            path_key="sub",
            archive=use_archive,
            lists_dir=APPEND_LISTS_DIR,
            global_flags=global_flags,
            extra_flags=extra_flags,
            log_path=job_log_path("subscription", list_file),
            job_name=f"{name} (append)",
            notify_message=f"Starting append download for {name}.",
        )

    ############################ Download ############################

    @on(Button.Pressed, "#download-button")
    def on_download_pressed(self, event: Button.Pressed) -> None:
        name = self._name
        if not self._kind or not name:
            self.notify("Select a list or subscription first.", severity="warning")
            return
        if self._kind == "single":
            self._download_single(name)
        else:
            self._download_subscription(name)

    def _require_nonempty_list(self, list_file: str, *, lists_dir: str, label: str) -> bool:
        if list_file_is_empty(list_file, lists_dir):
            self.notify(f"{label} is empty. There's nothing to download.", severity="warning")
            return False
        return True

    def _download_single(self, name: str) -> None:
        entry = single_list_entry(name)
        if not entry:
            self.notify(f"No list configured for: {name}", severity="warning")
            return
        list_file, dest_folder, extra_flags = entry
        if not self._require_nonempty_list(list_file, lists_dir=SINGLE_LISTS_DIR, label=f'List "{name}"'):
            return
        self._run_download(
            dest_folder=dest_folder,
            input_file=list_file,
            path_key="list",
            lists_dir=SINGLE_LISTS_DIR,
            global_flags=global_flags_string("global-flags-single"),
            extra_flags=extra_flags,
            log_path=job_log_path("single", list_file),
            job_name=name,
            notify_message=f"Starting download for {name} in a new terminal window.",
        )

    def _download_subscription(self, name: str) -> None:
        if name == DOWNLOAD_ALL_LABEL:
            self._download_all_subscriptions()
            return

        subscription = subscription_entry(name)
        if not subscription:
            self.notify("Unknown subscription.", severity="warning")
            return

        dest_folder, list_file, archive, extra_flags = subscription
        if not self._require_nonempty_list(
            list_file, lists_dir=SUBSCRIPTION_LISTS_DIR, label=f'Subscription "{name}"'
        ):
            return

        self._run_download(
            dest_folder=dest_folder,
            input_file=list_file,
            path_key="sub",
            archive=archive,
            global_flags=global_flags_string("global-flags-subscriptions"),
            extra_flags=extra_flags,
            log_path=job_log_path("subscription", list_file),
            job_name=name,
            notify_message=f"Starting download for {name}.",
        )

    def _download_all_subscriptions(self) -> None:
        subs = job_section("subscription")
        if not subs:
            self.notify("No subscriptions in config.", severity="warning")
            return
        nonempty = {
            sub_name: tup
            for sub_name, tup in subs.items()
            if len(tup) >= 3 and not list_file_is_empty(tup[1], SUBSCRIPTION_LISTS_DIR)
        }
        if not nonempty:
            self.notify("All subscription lists are empty - nothing to download.", severity="warning")
            return
        skipped = len(subs) - len(nonempty)
        if skipped:
            self.notify(f"Skipping {skipped} empty subscription list(s).", severity="warning")
        self.notify("Downloading from all lists in a new terminal…", severity="information")
        spawn_new_console(build_download_all_command(nonempty, work_dir=os.getcwd()), cwd=os.getcwd())

    def _run_download(
        self,
        *,
        dest_folder: str,
        input_file: str,
        path_key: str,
        archive: str | None = None,
        lists_dir: str = SUBSCRIPTION_LISTS_DIR,
        global_flags: str | None = None,
        extra_flags: str | None = None,
        log_path: str,
        job_name: str,
        notify_message: str | None = None,
    ) -> None:
        try:
            log_download_job(job_name, log_path)
        except OSError as e:
            self.notify(f"Could not write log header: {e}", severity="warning")
        if notify_message:
            self.notify(notify_message)
        spawn_new_console(
            build_download_job_command(
                build_command(
                    dest_folder=dest_folder,
                    input_file=input_file,
                    path_key=path_key,
                    archive=archive,
                    lists_dir=lists_dir,
                    global_flags=global_flags,
                    extra_flags=extra_flags,
                    log_path=log_path,
                ),
                work_dir=os.getcwd(),
                title=f"batchGDL — {job_name}",
            )
        )
