import pytest

from apps.orders.services.phone import InvalidPhone, normalize_mobile


@pytest.mark.parametrize(
    "raw",
    [
        "24988887777",
        "(24) 98888-7777",
        "24 9 8888 7777",
        "024 98888-7777",
        "+55 24 98888-7777",
        "+55 (024) 98888-7777",
        "0055 24 98888 7777",
        "5524988887777",
        "  24.98888.7777  ",
    ],
)
def test_every_common_way_to_write_the_number_gives_the_same_result(raw):
    assert normalize_mobile(raw) == "5524988887777"


def test_area_code_55_is_not_taken_for_the_country_code():
    assert normalize_mobile("55 98888-7777") == "5555988887777"
    assert normalize_mobile("+55 55 98888-7777") == "5555988887777"


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "abc",
        "98888-7777",
        "24 8888-7777",
        "24 3333-4444",
        "20 98888-7777",
        "24 98888-77778",
        "+1 415 555 2671",
        "٢٤٩٨٨٨٨٧٧٧٧",
    ],
)
def test_a_number_that_can_not_receive_whatsapp_is_refused(raw):
    with pytest.raises(InvalidPhone):
        normalize_mobile(raw)
