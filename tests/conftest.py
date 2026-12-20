import pytest

from evals.exam import start_local_server


@pytest.fixture(scope="session")
def server_url():
    """One v1 environment server for all tests.

    All servers of one app in one program share the app. When one server
    stops, the app closes all sessions, also the sessions of the other
    servers. For this reason, the tests use one server for each app and do
    not stop it.
    """
    return start_local_server("refund_desk_v1_env.server.app:app")


@pytest.fixture(scope="session")
def server_url_v2():
    """One v2 environment server for all tests. It is a different app from v1."""
    return start_local_server("refund_desk_v2_env.server.app:app")
