"""Every card shape Ozon returns for one pickup point, read without a browser.

The same point comes back in four layouts depending on how it was reached. A
parser that knows only one of them reports "адрес не указан" for a perfectly good
point, which is how a wrong point gets chosen.
"""

from __future__ import annotations

from ozon_mcp.services.pickup_search import (
    _clusters,
    _copied_address,
    _detail_card,
    _group_card,
    _is_postamat,
    _labels,
    _titled_block,
)


def test_pvz_list_cell_states_number_and_address() -> None:
    """The list shape: one cell with a «Пункт Ozon № …» title and the address under it."""
    card = {
        "cells": [
            {
                "dsCell": {
                    "centerBlock": {
                        "title": {"text": "Пункт Ozon № 142-40-27"},
                        "subtitle": {"text": "Кисели, Европейская ул., 55"},
                        "badgeList": [{"text": "4.85"}, {"text": "1 примерочная"}],
                    }
                }
            }
        ]
    }
    read = _titled_block(card)
    assert read == {
        "address": "Кисели, Европейская ул., 55",
        "number": "142-40-27",
        "rating": 4.85,
        "badges": ["4.85", "1 примерочная"],
    }


def test_detail_card_takes_the_address_from_the_copy_action() -> None:
    """The opened-pin shape: address is not a text node but a clipboard payload."""
    card = {
        "numberPVZ": {"number": {"text": "№ 259-56-37"}},
        "address": [
            {
                "cell": {
                    "leftBlock": {
                        "common": {
                            "action": {
                                "params": {
                                    "addressForCopy": "Вологодский р-н, Рубцово, 8а",
                                    "notificationMessage": "Адрес скопирован",
                                }
                            }
                        }
                    }
                }
            }
        ],
    }
    assert _copied_address(card) == "Вологодский р-н, Рубцово, 8а"
    read = _detail_card(card)
    assert read and read["number"] == "259-56-37"
    assert read["address"] == "Вологодский р-н, Рубцово, 8а"


def test_group_card_picks_the_option_matching_the_requested_point() -> None:
    """A pin can hold a postamat and a staffed point at one address, as two options."""
    card = {
        "title": "мкр. Юго-Западный, ул. Космонавта Владислава Волкова, 6А ",
        "optionGroups": [
            {
                "options": [
                    {
                        "title": {"text": "Постамат Ozon Box 6757"},
                        "button": {"action": {"link": "/gocheckout/delivery?pp=398480"}},
                        "marketingInfo": [{"labels": {"list": [{"text": "Срок хранения: 2 дня"}]}}],
                        "badges": [],
                    },
                    {
                        "title": {"text": "Пункт Ozon"},
                        "button": {"action": {"link": "/gocheckout/delivery?pp=1249825"}},
                        "numberPVZ": {"number": {"text": "№ 124-98-25"}},
                        "marketingInfo": [
                            {"labels": {"list": [{"text": "Срок хранения: 14 дней"}]}},
                        ],
                        "badges": [{"text": "4.97"}],
                    },
                ]
            }
        ],
    }
    chosen = _group_card(card, "1249825")
    assert chosen is not None
    assert chosen["number"] == "124-98-25"
    assert chosen["kind"] == "Пункт Ozon"
    assert chosen["rating"] == 4.97
    assert chosen["address"].startswith("мкр. Юго-Западный")


def test_group_card_refuses_a_point_that_is_not_in_the_card() -> None:
    """Answering with the wrong option is worse than answering nothing."""
    assert _group_card({"optionGroups": [{"options": []}]}, "1") is None


def test_labels_flatten_the_marketing_blocks() -> None:
    option = {
        "marketingInfo": [
            {"labels": {"list": [{"text": "Срок хранения: 2 дня"}]}},
            {"labels": {"list": [{"text": "Заказ только при оплате онлайн"}]}},
        ]
    }
    assert [label["text"] for label in _labels(option)] == [
        "Срок хранения: 2 дня",
        "Заказ только при оплате онлайн",
    ]


def test_postamat_is_recognised_by_its_short_storage() -> None:
    """A postamat keeps a parcel two days against a point's fourteen."""
    assert _is_postamat(["Срок хранения: 2 дня"])
    assert not _is_postamat(["Срок хранения: 14 дней"])


def test_clusters_are_found_beside_pins() -> None:
    """The map states four pins; everything else is a cluster that has to be opened."""
    state = {
        "markerBundle": {
            "mapObjectCollection": {
                "mapObjects": [
                    {
                        "type": "CLUSTER",
                        "coordinates": {"latitude": 58.59, "longitude": 49.59},
                        "actionLink": "/gocheckout/delivery?lat=58.5900000&long=49.5900000",
                    },
                    {
                        "type": "PIN",
                        "coordinates": {"latitude": 58.60, "longitude": 49.60},
                        "actionLink": "/gocheckout/delivery?pp=1",
                    },
                ]
            }
        }
    }
    assert _clusters(state) == [(58.59, 49.59, "/gocheckout/delivery?lat=58.5900000&long=49.5900000")]
