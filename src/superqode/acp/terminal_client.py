"""Terminal ACP client with the same scoped, approved host MCP tools as Desktop."""

from superqode.desktop_service.acp_worker import DesktopACPClient, DesktopTerminals
from .protocol import capability


class TerminalACPClient(DesktopACPClient):
    def __post_init__(self):
        super().__post_init__()
        self._terminal_host_bridge = None
        self._terminal_host_processes = None
        self._terminal_legacy_processes = DesktopTerminals(
            self.project_root.resolve(), self._host_permission, lambda *_: None
        )
        self.terminal_service = self._terminal_legacy_processes
        self.on_v2_ready = self._prepare_terminal_host

    async def _host_permission(self, options, subject):
        if self.on_permission_request is None:
            return ""
        return await self.on_permission_request(
            options,
            {
                **subject,
                "acp_permission": True,
                "rawInput": subject,
            },
        )

    async def _new_session_v2(self):
        response = await super()._new_session_v2()
        state = self.sessions.get(self.get_session_id())
        # A newly created session can accept its first prompt without a resume
        # snapshot. Never overwrite state already delivered by the agent.
        if not getattr(state, "state_synchronized", False) and state.background is None:
            state.background = []
        return response

    async def _prepare_terminal_host(self, client):
        await self._close_terminal_host()
        if not self.allow_host_tools or not capability(
            self.get_agent_capabilities(), "session", "mcp", "http"
        ):
            return
        from superqode.desktop_service.acp_mcp import HostMcpBridge

        self._terminal_host_processes = DesktopTerminals(
            self.project_root.resolve(), self._host_permission, lambda *_: None
        )
        self._terminal_host_bridge = HostMcpBridge(
            self.project_root.resolve(), self._host_permission, self._terminal_host_processes
        )
        self.host_mcp_servers = [await self._terminal_host_bridge.start()]

    async def _close_terminal_host(self):
        try:
            if self._terminal_host_bridge:
                await self._terminal_host_bridge.close()
        finally:
            self._terminal_host_bridge = None
            try:
                if self._terminal_host_processes:
                    await self._terminal_host_processes.close()
            finally:
                self._terminal_host_processes = None
                self.host_mcp_servers = []

    async def stop(self):
        try:
            await super().stop()
        finally:
            try:
                await self._close_terminal_host()
            finally:
                await self._terminal_legacy_processes.close()
