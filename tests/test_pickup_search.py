"""Pickup-point search: the two halves that can be wrong without a browser.

Geocoding and distance are pure; the map scraping is not. These tests pin the
parts where a silent mistake would put a parcel in the wrong city.
"""

from __future__ import annotations

import pytest

from ozon_mcp.services.pickup_search import _haversine, _pins


def test_distance_between_a_house_and_a_point_next_door() -> None:
    """128 m between two nearby houses: the figure this whole search ranks on."""
    house = (59.264808, 39.887457)
    point = (59.265900, 39.888100)
    distance = _haversine(house, point)
    assert 100 < distance < 160


def test_distance_is_zero_for_the_same_point() -> None:
    assert _haversine((59.2648, 39.8875), (59.2648, 39.8875)) == 0


def test_distance_is_symmetric() -> None:
    one = (59.2648, 39.8875)
    two = (59.2205, 39.8915)
    assert _haversine(one, two) == _haversine(two, one)


def test_distance_across_town_is_kilometres_not_metres() -> None:
    """A point on the other side of Kirov must not rank as «рядом»."""
    assert _haversine((59.2648, 39.8875), (58.6037, 49.6680)) > 500_000


def test_pins_take_the_point_id_from_the_action_link() -> None:
    """The map states a point's id only inside its link — that id is what selects it."""
    state = {
        "markerBundle": {
            "mapObjectCollection": {
                "mapObjects": [
                    {
                        "coordinates": {"latitude": 59.21, "longitude": 39.78},
                        "actionLink": "/gocheckout/delivery?pp=2595637&ppfltr=1&tab=pp",
                    },
                    {
                        "coordinates": {"latitude": 59.22, "longitude": 39.79},
                        "actionLink": "/gocheckout/delivery?pid=4&tab=pp",
                    },
                ]
            }
        }
    }
    assert _pins(state) == [
        ("2595637", 59.21, 39.78, "/gocheckout/delivery?pp=2595637&ppfltr=1&tab=pp")
    ]


def test_pins_tolerate_a_state_without_a_map() -> None:
    assert _pins({}) == []


def test_geocode_refuses_an_address_it_cannot_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guessing a location would pick a pickup point in the wrong city."""
    from ozon_mcp.errors import OzonError
    from ozon_mcp.services import pickup_search

    class Empty:
        def __enter__(self) -> "Empty":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, *args: object) -> bytes:
            return b"[]"

    monkeypatch.setattr(pickup_search.urllib.request, "urlopen", lambda *a, **k: Empty())
    with pytest.raises(OzonError, match="адрес не найден"):
        pickup_search._geocode("улица которой нет 999")
