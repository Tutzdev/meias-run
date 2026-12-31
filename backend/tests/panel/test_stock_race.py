from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection

from apps.orders.services import stock
from apps.panel.services.stock import StockEdit, apply_edits
from tests.support.factories import make_variant

START = 20
WORKERS = 10


@pytest.mark.django_db(transaction=True)
def test_sales_and_edits_at_the_same_time_add_up():
    variant = make_variant(stock=START)
    barrier = Barrier(WORKERS)

    def work(number):
        try:
            connection.ensure_connection()
            barrier.wait()

            if number % 2:
                return stock.take([stock.StockMove(variant.id, 1)])

            return apply_edits([StockEdit(variant.id, shown=START, wanted=START + 3)])
        finally:
            connection.close()

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(work, range(WORKERS)))

    variant.refresh_from_db()
    assert variant.stock == START - 5 + 5 * 3
