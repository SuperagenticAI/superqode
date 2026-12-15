"""Offline-first CodeGem setup and durable Gemini job controls."""

from pathlib import Path
import asyncio
import json

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Footer, Select, Static, Switch

from superqode.codegem.api.config import resolve, set_enabled
from superqode.codegem.api.runner import API


class CodeGemAPIScreen(Screen[bool | None]):
    BINDINGS = [Binding("escape", "close", "Back")]
    CSS = """
    CodeGemAPIScreen VerticalScroll { padding: 1 2; }
    CodeGemAPIScreen Static { height: auto; margin-bottom: 1; }
    CodeGemAPIScreen Horizontal { height: auto; }
    CodeGemAPIScreen Button { margin-right: 1; }
    CodeGemAPIScreen Footer { dock: bottom; }
    """

    def __init__(self, cwd=None):
        super().__init__()
        self.cwd = Path(cwd or Path.cwd()).resolve()
        self.api = API(self.cwd)

    def compose(self) -> ComposeResult:
        status = self.api.doctor()
        with VerticalScroll():
            yield Static("CodeGem · Gemini API tools")
            yield Static(
                "Create images, speech, music and video, analyze documents, and research while coding. "
                "The latest CLI downloads only when an enabled API task first needs it. Remote API usage is separate from coding."
            )
            yield Static("Enable Gemini API tools")
            yield Switch(value=status["enabled"], id="api-enabled")
            yield Static(
                f"{status['status']} · {status.get('version') or 'No CLI installed'}",
                id="api-state",
            )
            yield Static(
                "Save applies to this project. Turning off blocks new submissions and preserves existing jobs and files."
            )
            with Horizontal():
                yield Button("Save and continue", id="api-save", variant="primary")
                yield Button("Refresh", id="api-refresh")
                yield Button("Back", id="api-back")
            jobs = status["jobs"]
            yield Select(
                [(f"{j['operation']} · {j['status']} · {j['job_id']}", j["job_id"]) for j in jobs],
                prompt="Choose a job",
                id="api-job",
            )
            with Horizontal():
                yield Button("Status", id="api-status")
                yield Button("Collect", id="api-collect")
                yield Button("Cancel job", id="api-cancel")
            yield Static(json.dumps(jobs, indent=2), id="api-results", markup=False)
        yield Footer()

    @on(Button.Pressed)
    async def pressed(self, event: Button.Pressed):
        action = (event.button.id or "").removeprefix("api-")
        try:
            if action == "save":
                enabled = self.query_one("#api-enabled", Switch).value
                set_enabled(self.cwd, enabled, scope="project")
                self.dismiss(enabled)
            elif action == "back":
                self.dismiss(None)
            elif action == "refresh":
                status = self.api.doctor()
                self.query_one("#api-state", Static).update(
                    f"{status['status']} · {status.get('version') or 'No CLI installed'}"
                )
                self.query_one("#api-job", Select).set_options(
                    [
                        (f"{j['operation']} · {j['status']} · {j['job_id']}", j["job_id"])
                        for j in status["jobs"]
                    ]
                )
                self.query_one("#api-results", Static).update(json.dumps(status, indent=2))
            else:
                selected = self.query_one("#api-job", Select).value
                if selected is Select.BLANK:
                    return
                result = await asyncio.to_thread(self.api.job, action, str(selected))
                self.query_one("#api-results", Static).update(json.dumps(result, indent=2))
        except Exception as exc:
            self.query_one("#api-state", Static).update(str(exc))

    def action_close(self):
        self.dismiss(None)
