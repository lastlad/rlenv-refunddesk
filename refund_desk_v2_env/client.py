"""The agent side of the v2 refund desk: a client that connects to the server."""
from typing import Any, Dict

from openenv.core.mcp_client import MCPToolClient

from .models import RefundDeskV2State


class RefundDeskV2Env(MCPToolClient):
    def _parse_state(self, payload: Dict[str, Any]) -> RefundDeskV2State:
        return RefundDeskV2State(**payload)
