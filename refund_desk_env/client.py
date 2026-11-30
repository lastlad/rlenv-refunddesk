"""The agent side of the refund desk: a client that connects to the server.

OpenEnv's `MCPToolClient` already does the work: `reset()`, `list_tools()`,
`call_tool()` and `step()`, over a WebSocket. This class only gives it the
name that OpenEnv expects (`RefundDeskEnv`) and the state type.
"""
from typing import Any, Dict

from openenv.core.mcp_client import MCPToolClient

from .models import RefundDeskState


class RefundDeskEnv(MCPToolClient):
    def _parse_state(self, payload: Dict[str, Any]) -> RefundDeskState:
        return RefundDeskState(**payload)
