"""Smoke test: checks that the project can be imported.

It keeps the CI green from day one and will be replaced by real tests.
"""


def test_app_can_be_imported():
    import app

    assert app is not None
