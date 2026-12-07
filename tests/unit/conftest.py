from unittest.mock import MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.unit_of_work import UnitOfWork


@pytest.fixture
def session():
    session = MagicMock(spec=AsyncSession)
    session.in_transaction.return_value = False
    return session


@pytest.fixture
def uow(session):
    return UnitOfWork(session)
