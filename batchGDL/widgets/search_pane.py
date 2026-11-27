from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.markup import escape
from textual.widgets import Input, Label, ListItem, ListView, Markdown

from ..search import search
from .common import open_editor_path


class SearchResult(Label):
    # the file:line prefix is a link that opens the result's list file.

    def __init__(self, hit: dict) -> None:
        location = escape(f"{hit['file']}:{hit['line_number']}")
        super().__init__(f"[bold underline @click=open_file]{location}[/]  {escape(hit['line'])}")
        self.path = hit["path"]

    def action_open_file(self) -> None:
        open_editor_path(self, self.path)


class SearchPane(Vertical):
    def __init__(self) -> None:
        super().__init__(id="content-search")

    def compose(self) -> ComposeResult:
        yield Markdown("Type in a search term and hit the ENTER key to find results in your list files.")
        yield Markdown("Click on the file name of a result to open the corresponding file.")
        yield Horizontal(Input(id="search-input", select_on_focus=True, placeholder="Search term…"))
        yield Label("", id="search-status")
        yield ListView(id="search-results")

    @on(Input.Submitted, "#search-input")
    def on_search_submitted(self, event: Input.Submitted) -> None:
        self.run_search()

    def run_search(self) -> None:
        term = self.query_one("#search-input", Input).value.strip()
        results_view = self.query_one("#search-results", ListView)
        status = self.query_one("#search-status", Label)

        results_view.clear()

        if not term:
            status.update("")
            return
        if len(term) < 2:
            status.update("Minimum search length is 2 characters.")
            return

        hits = search(term)
        if not hits:
            status.update("No results.")
            return

        status.update(f"{len(hits)} result(s) for '{term}'")
        for hit in hits:
            results_view.append(ListItem(SearchResult(hit)))
