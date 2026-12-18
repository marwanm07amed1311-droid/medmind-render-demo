"""Activates the offline guard in child Python processes started by the test suites.

Only on PYTHONPATH during a test session, set by Backend/conftest.py.
"""

import medmind_test_guard

medmind_test_guard.activate()
