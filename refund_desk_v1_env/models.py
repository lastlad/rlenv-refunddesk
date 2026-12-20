"""What the refund desk sends to the agent, in addition to OpenEnv's MCP types.

The actions are OpenEnv's MCP actions: `CallToolAction` calls one tool, and
`ListToolsAction` lists the tools. Each tool result comes back as a
`CallToolObservation`. Only the first observation, from `reset()`, is specific
to this environment.
"""
from openenv.core.env_server.types import Observation, State
from pydantic import Field


class RefundDeskV1Observation(Observation):
    """The start of a ticket. Inherits done, reward and metadata from OpenEnv."""

    ticket: dict = Field(default_factory=dict, description="customer id and message")
    rulebook: str = Field(default="", description="the refund policy, as text")
    steps_left: int = Field(default=0)


class RefundDeskV1State(State):
    """Records of the episode on the server. Inherits episode_id and step_count."""

    task_id: str = ""
    rules: str = "normal"
