"""The web server for the v2 refund desk. OpenEnv's `create_app` builds all of it.

    uv run --project refund_desk_v2_env server --port 8000     # from the repository root

Endpoints: /reset, /step, /state, /schema, /ws (WebSocket) and /mcp. Set
ENABLE_WEB_INTERFACE=true to work a ticket by hand at /web.
"""
from openenv.core.env_server.http_server import create_app
from openenv.core.env_server.mcp_types import CallToolAction, CallToolObservation

try:
    from .refund_desk_v2_environment import RefundDeskV2Environment
except ImportError:
    from server.refund_desk_v2_environment import RefundDeskV2Environment

app = create_app(
    RefundDeskV2Environment,     # the class, not an instance: one instance per session
    CallToolAction,
    CallToolObservation,
    env_name="refund_desk_v2_env",
    max_concurrent_envs=16,
)


def main():
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
