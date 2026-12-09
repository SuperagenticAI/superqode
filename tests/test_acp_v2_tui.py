"""Authoritative ACP message replacements preserve unrelated rendered activity."""

from textual.app import App, ComposeResult

from superqode.app.widgets import ConversationLog
from superqode.app.widgets import ColorfulStatusBar
from superqode.app.mixins.commands_impl import CommandImplMixin
from superqode.app.mixins.model_catalog import ModelCatalogMixin
from superqode.app.mixins.formatting import FormattingMixin


class TerminalApp(CommandImplMixin, App):
    current_agent = "fixture"
    is_busy = False
    _set_acp_status = ModelCatalogMixin._set_acp_status

    def compose(self):
        yield ConversationLog(id="log")
        yield ColorfulStatusBar(id="status-bar")

    def _call_ui(self, callback, *args):
        return self.call_from_thread(callback, *args)


class LogApp(App):
    def compose(self) -> ComposeResult:
        yield ConversationLog(id="log")


async def test_stream_replacement_and_clear_preserve_tool_rows():
    app = LogApp()
    async with app.run_test() as pilot:
        log = app.query_one("#log", ConversationLog)
        await pilot.pause()
        log.reset_response_stream("Fixture")
        log.set_response_snapshot("obsolete answer\n\n")
        log.add_meta("Keep this tool result", "↳")
        log.set_response_snapshot("corrected answer\n\n")
        await pilot.pause()
        text = "\n".join(strip.text for strip in log.lines)
        assert "obsolete answer" not in text
        assert "corrected answer" in text
        assert "Keep this tool result" in text
        log.set_response_snapshot("")
        await pilot.pause()
        text = "\n".join(strip.text for strip in log.lines)
        assert "corrected answer" not in text
        assert "Keep this tool result" in text


async def test_child_message_and_terminal_replacements_are_independent():
    app = LogApp()
    async with app.run_test() as pilot:
        log = app.query_one("#log", ConversationLog)
        await pilot.pause()
        log.set_acp_entity_snapshot(("child", "message", "m"), "old child answer")
        log.set_acp_entity_snapshot(("root", "terminal", "t"), "terminal output")
        log.set_acp_entity_snapshot(("child", "message", "m"), "new child answer")
        text = "\n".join(strip.text for strip in log.lines)
        assert "old child answer" not in text
        assert "new child answer" in text and "terminal output" in text
        log.set_acp_entity_snapshot(("child", "message", "m"), "")
        text = "\n".join(strip.text for strip in log.lines)
        assert "child answer" not in text and "terminal output" in text


async def test_mounted_tui_policy_status_and_background_guard(tmp_path, monkeypatch):
    import asyncio
    from pathlib import Path
    import sys

    from superqode.acp.terminal import effective_policy
    from superqode.acp.terminal_client import TerminalACPClient

    monkeypatch.setenv("SUPERQODE_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    fixture = Path(__file__).parent / "fixtures/acp_v2_agent.py"
    app = TerminalApp()
    async with app.run_test(size=(140, 40)) as pilot:
        log = app.query_one("#log", ConversationLog)
        app._acp_cmd("protocol v2", log)
        await app.workers.wait_for_complete()
        assert effective_policy(tmp_path, "fixture") == "v2"
        loop = app._acp_loop_runner

        async def connect():
            client = TerminalACPClient(
                tmp_path,
                "fixture",
                launch_argv=[sys.executable, str(fixture), str(tmp_path / "agent.sqlite3")],
                protocol_policy=effective_policy(tmp_path, "fixture"),
                startup_timeout=5,
                prompt_timeout=5,
            )
            assert await client.start(), client.last_startup_error
            return client

        client = await asyncio.to_thread(loop.run, connect())
        app._acp_client = client
        try:
            app._acp_cmd("status", log)
            await app.workers.wait_for_complete()
            # Updating the persistent badge runs on the UI thread in the real app.
            app._set_acp_status("fixture/model")
            assert (
                "ACP2"
                in app.query_one("#status-bar", ColorfulStatusBar)._render_for_width(140).plain
            )
            assert await asyncio.to_thread(loop.run, client.send_prompt("background")) == "end_turn"
            app._acp_cmd("protocol v1", log)
            await app.workers.wait_for_complete()
            await pilot.pause()
            rendered = "\n".join(strip.text for strip in log.lines)
            assert "ACP v2" in rendered and "requested 2" in rendered
            assert "background work" in rendered
            assert effective_policy(tmp_path, "fixture") == "v2"
            assert client.negotiated_version == 2
        finally:
            await asyncio.to_thread(loop.run, client.stop())
            loop.close()


def test_tui_doctor_distinguishes_requested_from_negotiated_version():
    result = {
        "short_name": "fixture",
        "name": "Fixture",
        "installed": True,
        "live": {
            "started": True,
            "requested_protocol_version": 2,
            "negotiated_protocol_version": 1,
            "fallback": True,
            "fallback_reason": "Agent selected ACP v1",
        },
    }
    rendered = FormattingMixin._format_acp_doctor_results(None, [result], live=True).plain
    assert "ACP v1" in rendered and "Fallback" in rendered and "requested 2" in rendered
    assert "Agent selected ACP v1" in rendered
