"""
Tool Permission System - Control tool execution.

Provides fine-grained control over which tools can execute and how:
- ALLOW: Execute without confirmation
- DENY: Block execution
- ASK: Prompt user for confirmation

Permissions can be configured:
- Per-tool (e.g., "bash": "ask")
- Per-group (e.g., "write": "allow" covers write_file, edit_file, etc.)
- Globally (e.g., default: "ask")

Configuration via superqode.yaml:
```yaml
superqode:
  permissions:
    default: ask
    groups:
      read: allow
      write: ask
      shell: ask
      network: deny
    tools:
      bash: deny
      diagnostics: allow
```
"""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set
import asyncio


class Permission(Enum):
    """Permission levels for tool execution."""

    ALLOW = "allow"  # Execute without asking
    DENY = "deny"  # Block execution
    ASK = "ask"  # Prompt user for confirmation


class ToolGroup(Enum):
    """Groups of related tools."""

    READ = "read"  # read_file, list_directory, grep, glob
    WRITE = "write"  # write_file, edit_file, insert_text, patch, multi_edit
    SHELL = "shell"  # bash
    NETWORK = "network"  # fetch, download
    DIAGNOSTICS = "diagnostics"  # diagnostics
    SEARCH = "search"  # code_search
    AGENT = "agent"  # sub-agent spawning


# Mapping of tools to their groups
TOOL_GROUPS: Dict[str, ToolGroup] = {
    # Read operations
    "read_file": ToolGroup.READ,
    "read": ToolGroup.READ,
    "read_context_chunk": ToolGroup.READ,
    "list_directory": ToolGroup.READ,
    "grep": ToolGroup.READ,
    "glob": ToolGroup.READ,
    "local_code_search": ToolGroup.SEARCH,
    "repo_search": ToolGroup.SEARCH,
    "search": ToolGroup.READ,  # CodeGem's ripgrep-only discovery tool.
    # Write operations
    "write_file": ToolGroup.WRITE,
    "edit_file": ToolGroup.WRITE,
    "write": ToolGroup.WRITE,
    "edit": ToolGroup.WRITE,
    "insert_text": ToolGroup.WRITE,
    "patch": ToolGroup.WRITE,
    "multi_edit": ToolGroup.WRITE,
    # Shell
    "bash": ToolGroup.SHELL,
    "python": ToolGroup.SHELL,  # CodeGem's host Python subprocess.
    # Network
    "fetch": ToolGroup.NETWORK,
    "download": ToolGroup.NETWORK,
    # Diagnostics
    "diagnostics": ToolGroup.DIAGNOSTICS,
    # Search
    "code_search": ToolGroup.SEARCH,
    "semantic_search": ToolGroup.SEARCH,
    # Agent
    "agent": ToolGroup.AGENT,
    "sub_agent": ToolGroup.AGENT,
}


@dataclass
class PermissionConfig:
    """Configuration for tool permissions."""

    # Default permission for unconfigured tools
    default: Permission = Permission.ASK

    # Group-level permissions
    groups: Dict[ToolGroup, Permission] = field(default_factory=dict)

    # Tool-specific permissions (override groups)
    tools: Dict[str, Permission] = field(default_factory=dict)

    # Patterns to always allow/deny
    allow_patterns: List[str] = field(default_factory=list)
    deny_patterns: List[str] = field(default_factory=list)

    @classmethod
    def from_yaml_dict(cls, data: Dict[str, Any]) -> "PermissionConfig":
        """Create config from YAML dict."""
        config = cls()

        if not data:
            return config

        # Parse default
        default_str = data.get("default", "ask")
        try:
            config.default = Permission(default_str)
        except ValueError:
            pass

        # Parse groups
        groups_data = data.get("groups", {})
        for group_name, perm_str in groups_data.items():
            try:
                group = ToolGroup(group_name)
                perm = Permission(perm_str)
                config.groups[group] = perm
            except ValueError:
                pass

        # Parse tool-specific
        tools_data = data.get("tools", {})
        for tool_name, perm_str in tools_data.items():
            try:
                perm = Permission(perm_str)
                config.tools[tool_name] = perm
            except ValueError:
                pass

        # Parse patterns
        config.allow_patterns = data.get("allow_patterns", [])
        config.deny_patterns = data.get("deny_patterns", [])

        return config

    def get_permission(self, tool_name: str) -> Permission:
        """Get the effective permission for a tool."""
        # Check tool-specific first
        if tool_name in self.tools:
            return self.tools[tool_name]

        # Check group
        group = TOOL_GROUPS.get(tool_name)
        if group and group in self.groups:
            return self.groups[group]

        # Return default
        return self.default


@dataclass
class PermissionRequest:
    """A request for tool execution permission."""

    tool_name: str
    arguments: Dict[str, Any]
    description: str
    risk_level: str = "medium"  # low, medium, high

    def format_for_user(self) -> str:
        """Format the request for display to user."""
        lines = [
            f"Tool: {self.tool_name}",
            f"Risk: {self.risk_level}",
            "",
            "Arguments:",
        ]

        for key, value in self.arguments.items():
            value_str = str(value)
            if len(value_str) > 100:
                value_str = value_str[:100] + "..."
            lines.append(f"  {key}: {value_str}")

        return "\n".join(lines)


class PermissionManager:
    """
    Manages tool execution permissions.

    Usage:
        manager = PermissionManager(config)

        # Check permission
        perm = manager.check_permission("bash", {"command": "rm -rf /"})

        if perm == Permission.DENY:
            return error
        elif perm == Permission.ASK:
            approved = await manager.request_permission(...)
            if not approved:
                return error

        # Execute tool
    """

    def __init__(
        self,
        config: Optional[PermissionConfig] = None,
        on_permission_request: Optional[Callable[["PermissionRequest"], bool]] = None,
    ):
        self.config = config or PermissionConfig()
        self._on_permission_request = on_permission_request

        # Cache of approved commands (for session)
        self._session_approvals: Set[str] = set()

        # Tools granted blanket session permission via the
        # request_permissions escalation flow. Never overrides deny
        # patterns or dangerous-command guards.
        self._session_tool_grants: Set[str] = set()

        # Set when the user explicitly chooses "Allow for this conversation".
        self._conversation_approved_dangerous: bool = False

        # Dangerous / irreversible command patterns that still prompt in
        # interactive Auto mode (and are blocked in Ask/Deny mode).
        self._dangerous_patterns = [
            r"rm\s+(-rf?|--recursive)",
            r"rm\s+-[^-]*r",
            r"sudo\s+",
            r"chmod\s+777",
            r"mkfs\.",
            r"dd\s+if=",
            r":(){ :|:& };:",  # Fork bomb
            r"\bgit\s+push\b",
            r"\bgit\s+reset\s+--hard\b",
            r"\bgit\s+clean\s+-[a-zA-Z]*f",
            r"\b(?:drop\s+(?:table|database|schema)|truncate\s+table)\b",
        ]

    def check_permission(self, tool_name: str, arguments: Dict[str, Any]) -> Permission:
        """
        Check the permission level for a tool call.

        Returns the permission level (ALLOW, DENY, or ASK).
        """
        from superqode.project_commands import command_tool_allowed

        if not command_tool_allowed(tool_name):
            return Permission.DENY
        # Check deny patterns first
        if self._matches_deny_pattern(tool_name, arguments):
            return Permission.DENY

        # Organization/project/session contextual policy can only tighten the
        # normal harness permission. Explicit contextual allow never bypasses
        # dangerous-command checks or an existing harness DENY.
        try:
            from superqode.governance import evaluate_active_policy

            contextual = evaluate_active_policy(
                "tool_call",
                tool=tool_name,
                tool_group=(TOOL_GROUPS[tool_name].value if tool_name in TOOL_GROUPS else ""),
                risk=self.get_risk_level(tool_name, arguments),
                arguments=arguments,
            )
            if contextual.enforced and contextual.action == "deny":
                return Permission.DENY
            if contextual.enforced and contextual.action == "ask":
                return Permission.ASK
        except Exception:
            # Invalid policy is rejected while loading a governed harness. A
            # non-governed interactive session keeps its existing permissions.
            pass

        # Check allow patterns
        if self._matches_allow_pattern(tool_name, arguments):
            return Permission.ALLOW

        # Check for dangerous commands in shell.
        # - Ask and Deny block catastrophic patterns outright.
        # - Interactive Auto/Full mode (with a human approval handler) prompts
        #   ONLY for dangerous commands unless the user explicitly allowed them
        #   for this conversation. Headless/non-interactive Auto stays ALLOW.
        if tool_name == "bash":
            command = arguments.get("command", "")
            if self._is_dangerous_command(command):
                if self.config.get_permission(tool_name) != Permission.ALLOW:
                    return Permission.DENY
                if (
                    self._on_permission_request is not None
                    and not self._conversation_approved_dangerous
                ):
                    return Permission.ASK

            # Auto-allow known read-only commands (ls, cat, grep, git status…)
            # and trusted-registry network commands (pip/npm/git clone github…)
            # when the policy would otherwise prompt, to cut prompt fatigue
            # without weakening safety. Untrusted egress can be hard-denied.
            configured = self.config.get_permission(tool_name)
            try:
                from superqode.agent.command_safety import CommandSafety, classify_command

                level = classify_command(command)
                if level == CommandSafety.NETWORK:
                    from superqode.agent.network_policy import check_network, strict_mode

                    verdict = check_network(command)
                    if verdict.status == "untrusted" and strict_mode():
                        return Permission.DENY
                    if verdict.status == "trusted" and configured == Permission.ASK:
                        return Permission.ALLOW
                elif level == CommandSafety.SAFE and configured == Permission.ASK:
                    return Permission.ALLOW
            except Exception:
                pass
            if tool_name in self._session_tool_grants and configured != Permission.DENY:
                return Permission.ALLOW
            return configured

        # Session grants (request_permissions flow) upgrade ASK to ALLOW but
        # never override an explicit DENY.
        configured = self.config.get_permission(tool_name)
        if tool_name in self._session_tool_grants and configured != Permission.DENY:
            return Permission.ALLOW
        return configured

    def grant_session_permission(self, tool_name: str) -> None:
        """Allow a tool for the rest of the session (user-approved escalation)."""
        self._session_tool_grants.add(tool_name)

    def allow_asks(self) -> None:
        """Turn remaining ASK rules into ALLOW for this process. DENY stays closed."""
        self._conversation_approved_dangerous = True
        if self.config.default == Permission.ASK:
            self.config.default = Permission.ALLOW
        for group, perm in list(self.config.groups.items()):
            if perm == Permission.ASK:
                self.config.groups[group] = Permission.ALLOW
        for name, perm in list(self.config.tools.items()):
            if perm == Permission.ASK:
                self.config.tools[name] = Permission.ALLOW

    def session_grants(self) -> Set[str]:
        return set(self._session_tool_grants)

    def _matches_deny_pattern(self, tool_name: str, arguments: Dict[str, Any]) -> bool:
        """Check if the call matches a deny pattern."""
        import re

        for pattern in self.config.deny_patterns:
            # Pattern can be tool:arg_pattern or just arg_pattern
            if ":" in pattern:
                tool_pat, arg_pat = pattern.split(":", 1)
                if tool_name != tool_pat:
                    continue
                for value in arguments.values():
                    if re.search(arg_pat, str(value)):
                        return True
            else:
                for value in arguments.values():
                    if re.search(pattern, str(value)):
                        return True

        return False

    def _matches_allow_pattern(self, tool_name: str, arguments: Dict[str, Any]) -> bool:
        """Check if the call matches an allow pattern."""
        import re

        for pattern in self.config.allow_patterns:
            if ":" in pattern:
                tool_pat, arg_pat = pattern.split(":", 1)
                if tool_name != tool_pat:
                    continue
                for value in arguments.values():
                    if re.search(arg_pat, str(value)):
                        return True
            else:
                if tool_name == pattern:
                    return True

        return False

    def _is_dangerous_command(self, command: str) -> bool:
        """Check if a shell command is dangerous (destructive)."""
        import re

        for pattern in self._dangerous_patterns:
            if re.search(pattern, command, re.IGNORECASE):
                return True

        # Defer to the richer classifier for destructive detection (rm -rf,
        # mkfs, fork bombs, writes to /dev, etc.) so the deny list stays current.
        try:
            from superqode.agent.command_safety import is_destructive

            if is_destructive(command):
                return True
        except Exception:
            pass

        return False

    def get_risk_level(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """Assess the risk level of a tool call."""
        # Shell commands
        if tool_name == "bash":
            command = arguments.get("command", "")
            if any(kw in command.lower() for kw in ["rm", "delete", "drop", "truncate"]):
                return "high"
            if any(kw in command.lower() for kw in ["mv", "cp", "chmod", "chown"]):
                return "medium"
            return "low"

        # Write operations
        if tool_name in ["write_file", "edit_file", "write", "edit", "patch", "multi_edit"]:
            path = arguments.get("path", "")
            if any(p in path for p in ["/etc", "/usr", "/bin", "/var"]):
                return "high"
            return "medium"

        # Network
        if tool_name in ["fetch", "download"]:
            return "medium"

        # Read operations
        if tool_name in ["read_file", "read", "list_directory", "grep", "glob"]:
            return "low"

        return "medium"

    async def request_permission(
        self, tool_name: str, arguments: Dict[str, Any], description: str = ""
    ) -> bool:
        """
        Request permission from user for a tool call.

        Returns True if approved, False if denied.
        """
        from superqode.project_commands import command_tool_allowed

        if not command_tool_allowed(tool_name):
            return False
        # Check session cache
        cache_key = f"{tool_name}:{hash(str(sorted(arguments.items())))}"
        if cache_key in self._session_approvals:
            return True

        # Create request
        request = PermissionRequest(
            tool_name=tool_name,
            arguments=arguments,
            description=description,
            risk_level=self.get_risk_level(tool_name, arguments),
        )

        # Call handler
        if self._on_permission_request:
            approved = self._on_permission_request(request)
        else:
            # Default: deny if no handler
            approved = False

        # Cache approval
        if approved:
            self._session_approvals.add(cache_key)

        return approved

    def clear_session_approvals(self) -> None:
        """Clear session approval cache (including blanket tool grants)."""
        self._session_approvals.clear()
        self._session_tool_grants.clear()
        self._conversation_approved_dangerous = False


# Singleton instance
_permission_manager: Optional[PermissionManager] = None


def get_permission_manager() -> PermissionManager:
    """Get the global permission manager."""
    global _permission_manager
    if _permission_manager is None:
        _permission_manager = PermissionManager()
    return _permission_manager


def set_permission_manager(manager: PermissionManager) -> None:
    """Set the global permission manager."""
    global _permission_manager
    _permission_manager = manager


def load_permission_config(project_root: Path, *, strict: bool = False) -> PermissionConfig:
    """Load permission config from superqode.yaml."""
    import yaml

    yaml_path = project_root / "superqode.yaml"
    if not yaml_path.exists():
        return PermissionConfig()

    try:
        with open(yaml_path) as f:
            data = yaml.safe_load(f) or {}

        perm_data = data.get("superqode", {}).get("permissions", {})

        return PermissionConfig.from_yaml_dict(perm_data)

    except Exception:
        if strict:
            raise
        return PermissionConfig()
