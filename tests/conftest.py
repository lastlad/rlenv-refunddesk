import pytest

from evals.exam import start_local_server


@pytest.fixture(scope="session")
def server_url():
    """One environment server for all tests.

    All servers in one program share the same app. When one server stops, the
    app closes all sessions, also the sessions of the other servers. For this
    reason, the tests use one server and do not stop it.
    """
    return start_local_server()
