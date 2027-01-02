"""Resolving a contest locks its row.

``POST /contest/{id}/resolve`` reads the status and then writes it. Without a row
lock two concurrent resolutions both see ``pending``, both succeed and both are
audited. No database here: the test checks the query the route sends.
"""

from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql

import cats.api.routes.evaluate as route


class _Session:
    """Captures the statements the route executes; finds no contest."""

    def __init__(self):
        self.statements: list = []

    async def execute(self, statement):
        self.statements.append(statement)
        return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: None))


async def test_resolve_selects_the_contest_for_update():
    db = _Session()
    body = route.ContestResolveRequest(status="upheld", response="A human decision on the appeal.")
    with pytest.raises(route.HTTPException):
        await route.resolve_contest(1, body, SimpleNamespace(state=SimpleNamespace()), db)
    sql = str(db.statements[0].compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in sql
