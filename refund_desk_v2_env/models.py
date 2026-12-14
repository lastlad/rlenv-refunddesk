"""What the v2 refund desk sends to the agent, in addition to OpenEnv's MCP types."""
from openenv.core.env_server.types import Observation, State
from pydantic import Field


class RefundDeskV2Observation(Observation):
    """The start of a ticket. Inherits done, reward and metadata from OpenEnv."""

    ticket: dict = Field(default_factory=dict, description="customer id and message")
    rulebook: str = Field(default="", description="the refund policy and the date of today, as text")
    steps_left: int = Field(default=0)


class RefundDeskV2State(State):
    """Records of the episode on the server. Inherits episode_id and step_count."""

    task_id: str = ""
    level: int = 1
