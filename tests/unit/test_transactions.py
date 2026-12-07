import pytest

from core.unit_of_work import transactional

pytestmark = pytest.mark.asyncio


async def test_transaction_opens_and_closes_a_session_transaction(uow, session):
    transaction = session.begin.return_value
    async with uow.transaction():
        transaction.__aenter__.assert_awaited_once()
        transaction.__aexit__.assert_not_awaited()

    session.begin.assert_called_once_with()
    transaction.__aexit__.assert_awaited_once_with(None, None, None)


async def test_transaction_reuses_the_session_transaction(uow, session):
    session.in_transaction.return_value = True
    async with uow.transaction():
        session.begin.assert_not_called()
    session.begin.assert_not_called()


async def test_transactional_decorator_passes_arguments_and_propagates_errors(uow, session):
    class Service:
        def __init__(self):
            self._uow = uow

        @transactional
        async def change(self, value, *, fail=False):
            session.begin.return_value.__aenter__.assert_awaited()
            if fail:
                raise ValueError(value)
            return value

    service = Service()
    assert await service.change("ok") == "ok"

    with pytest.raises(ValueError, match="rejected") as caught:
        await service.change("rejected", fail=True)
    error_type, error, traceback = session.begin.return_value.__aexit__.await_args.args
    assert error_type is ValueError
    assert error is caught.value
    assert traceback is not None
