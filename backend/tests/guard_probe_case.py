"""Run only by tests/test_test_guard.py, in a child pytest.

The file name keeps it out of normal collection. It swallows a refusal on purpose,
to prove that the session still fails.
"""

import socket


def test_a_swallowed_refusal():
    try:
        socket.getaddrinfo("guard-test.invalid", 443)
    except ConnectionError:
        pass
