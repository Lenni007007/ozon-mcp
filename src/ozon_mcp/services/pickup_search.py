"""Pickup points near an address: Ozon's own map, read without a browser.

Why this exists: Ozon has no public "points near X" endpoint, and the checkout's
address book only lists points the account already saved. Finding a point in
another city therefore meant dragging a map by hand. The delivery page does
accept coordinates and answers with every nearby point in its map widget, so the
search is: geocode the address, ask the map for a bundle, measure, sort.

Distance is measured here rather than trusted from Ozon, because the page states
no distances at all — it positions pins and leaves the measuring to the viewer.
"""

from __future__ import annotations

import json
import math
import operator
import re
import urllib.parse
import urllib.request
from typing import Any

from ozon_mcp.dependencies import get_session
from ozon_mcp.errors import OzonError
from ozon_mcp.models.catalog import NearbyPoint
from ozon_mcp.parsing.checkout.page import widget

_NOMINATIM = "https://nominatim.openstreetmap.org/search"
_UA = "ozon-mcp/1.0 (pickup point search)"
# Ozon's own filter ids for pickup points; the page rejects a request without it.
_PPFLTR = "1038,983,24,109,103,996,1,53,57,1003,56,1581,1780,104,126,536,1742,959,1587"
_DETAIL_WIDGET = "PickUpDetailShort"


def _geocode(address: str) -> tuple[float, float, str]:
    """Address → (lat, lon, the name OSM matched). Refuses rather than guessing.

    OSM happily answers «Железнодорожная 41» with a house of that name in a
    different town of the same region, which is how a parcel ends up two hundred
    kilometres away. The first hit is therefore accepted only when it names every
    word of the query that looks like a place; otherwise the next hit is tried
    and, failing all of them, the search refuses instead of picking one.
    """
    query = urllib.parse.urlencode({"q": address, "format": "json", "limit": 5, "addressdetails": 1})
    request = urllib.request.Request(f"{_NOMINATIM}?{query}", headers={"User-Agent": _UA})
    with urllib.request.urlopen(request, timeout=20) as response:
        hits = json.load(response)
    if not hits:
        msg = f"адрес не найден: {address!r}. Уточни город и улицу."
        raise OzonError(msg)
    wanted = _place_words(address)
    for hit in hits:
        name = (hit.get("display_name") or "").lower()
        if all(word in _name_words(name) for word in wanted):
            return float(hit["lat"]), float(hit["lon"]), hit.get("display_name") or address
    # Nothing matched the town: say what was found, so the caller can pick.
    found = "; ".join((hit.get("display_name") or "")[:80] for hit in hits[:3])
    msg = f"по адресу {address!r} нашлось только это, и город не совпал: {found}"
    raise OzonError(msg)


def _name_words(name: str) -> set[str]:
    """Split a place name into whole words, so «Киров» does not match «Кировская»."""
    return set(re.split(r"[\s,.]+", name.lower()))


def _place_words(address: str) -> list[str]:
    """The words of the query that name a place: the town and anything before it.

    «Киров, Железнодорожная 41» → ['киров']; «Киров Прилуки, Колхозная 14кА» →
    ['киров', 'прилуки']. House numbers and street types are dropped: OSM spells
    them differently («ул.» against «улица»), and requiring them rejects the very
    house that was asked for.
    """
    head = address.split(",", maxsplit=1)[0].lower()
    return [word for word in re.split(r"[\s,.]+", head) if len(word) > 2 and not word.isdigit()]


def _haversine(one: tuple[float, float], two: tuple[float, float]) -> int:
    """Distance in metres between two coordinates."""
    radius = 6_371_000
    lat1, lat2 = math.radians(one[0]), math.radians(two[0])
    delta_lat = lat2 - lat1
    delta_lon = math.radians(two[1] - one[1])
    h = math.sin(delta_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    return round(2 * radius * math.asin(math.sqrt(h)))


def _map_link(lat: float, lon: float) -> str:
    filters = urllib.parse.quote(_PPFLTR, safe="")
    return (
        "/gocheckout/delivery?addrbookid=0&azimuth=0.000000000000&bdm=f&haad=t&init=t"
        f"&lat={lat:.7f}&long={lon:.7f}&map_reason=add_address&nfr=t&pid=3"
        f"&ppfltr={filters}&prevpid=1&prv=address-book-checkout&tab=pp"
    )


def _clusters(state: dict) -> list[tuple[float, float, str]]:
    """(lat, lon, expand link) for every cluster the map collapsed points into.

    Ozon draws at most four individual pins and groups the rest: those four are
    not the nearest points, they are whichever the map chose to show. The real
    points are inside the clusters, one request each.
    """
    bundle = state.get("markerBundle") or {}
    objects = (bundle.get("mapObjectCollection") or {}).get("mapObjects") or []
    clusters: list[tuple[float, float, str]] = []
    for entry in objects:
        if entry.get("type") != "CLUSTER":
            continue
        coordinates = entry.get("coordinates") or {}
        link = entry.get("actionLink") or ""
        if not link or not coordinates.get("latitude"):
            continue
        clusters.append((coordinates["latitude"], coordinates["longitude"], link))
    return clusters


def _pins(state: dict) -> list[tuple[str, float, float, str]]:
    """(point id, lat, lon, its own link) for every pin on the map.

    The link is kept rather than rebuilt: it carries an ``msid`` that the page
    issues per view, and a hand-made link without it comes back with no card at
    all, which reads as "this point has no address".
    """
    bundle = state.get("markerBundle") or {}
    objects = (bundle.get("mapObjectCollection") or {}).get("mapObjects") or []
    pins: list[tuple[str, float, float, str]] = []
    for entry in objects:
        link = entry.get("actionLink") or ""
        coordinates = entry.get("coordinates") or {}
        if "pp=" not in link or not coordinates.get("latitude"):
            continue
        point_id = link.split("pp=")[1].split("&")[0]
        pins.append((point_id, coordinates["latitude"], coordinates["longitude"], link))
    return pins


def _texts(node: object) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        text = node.get("text")
        if isinstance(text, str) and text:
            found.append(text)
        for value in node.values():
            found.extend(_texts(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_texts(value))
    return list(dict.fromkeys(found))


def _detail(link: str) -> dict[str, Any]:
    """One point's card: address, rating, number, delivery line."""
    data = get_session().fetch(link, backend="entrypoint")
    states = data.get("widgetStates") or {}
    key = next((k for k in states if _DETAIL_WIDGET in k), None)
    if key is None:
        return {}
    card = json.loads(states[key])
    texts = _texts(card)
    rating = None
    for value in texts:
        try:
            candidate = float(value.replace(",", "."))
        except ValueError:
            continue
        if 0 < candidate <= 5:
            rating = candidate
            break
    number = ((card.get("numberPVZ") or {}).get("number") or {}).get("text")
    # The address is not a text node: it sits in the copy action's own field,
    # which is the one place Ozon states it whole («Вологодский р-н, Рубцово, 8а»).
    address = _copied_address(card)
    return {"address": address, "rating": rating, "number": number, "texts": texts}


def _copied_address(node: object) -> str | None:
    """The address Ozon puts on the clipboard when the copy button is pressed."""
    if isinstance(node, dict):
        params = (node.get("params") or {}) if isinstance(node.get("params"), dict) else {}
        copied = params.get("addressForCopy")
        if isinstance(copied, str) and copied:
            return copied
        for value in node.values():
            found = _copied_address(value)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _copied_address(value)
            if found:
                return found
    return None


def _point_card(link: str, point_id: str) -> dict[str, Any]:
    """One point's identity, wherever Ozon happens to state it.

    Four shapes come back for the same point, and which one appears depends on
    how the point was reached, not on the point itself: a ``pvzList`` cell, a
    carousel card, the detail card behind an opened pin, and a grouping card that
    lists a postamat and the point at one address as separate options. States are
    therefore searched by content («Пункт Ozon»), and each layout is read.
    """
    data = get_session().fetch(link, backend="entrypoint")
    states = data.get("widgetStates") or {}
    for raw in states.values():
        if "Пункт Ozon" not in raw:
            continue
        card = json.loads(raw)
        read = _group_card(card, point_id) or _titled_block(card) or _detail_card(card)
        if read:
            return read
    return {}


def _group_card(card: dict[str, Any], point_id: str) -> dict[str, Any] | None:
    """A card that lists several options at one address; pick the requested one.

    This is the shape behind a pin with both a postamat and a staffed point: the
    address is the card's own title, while the number and the storage term belong
    to the option whose link carries this ``pp``.
    """
    address = (card.get("title") or "").strip() or None
    for group in card.get("optionGroups") or []:
        for option in group.get("options") or []:
            link = ((option.get("button") or {}).get("action") or {}).get("link") or ""
            if f"pp={point_id}" not in link:
                continue
            number = ((option.get("numberPVZ") or {}).get("number") or {}).get("text")
            labels = [label.get("text") for label in _labels(option) if label.get("text")]
            badges = [b.get("text") for b in option.get("badges") or [] if b.get("text")]
            return {
                "address": address,
                "number": number.split("№")[-1].strip() if number else None,
                "rating": next((float(b.replace(",", ".")) for b in badges if _is_rating(b)), None),
                "badges": labels + [t for t in badges if not _is_rating(t)],
                "kind": (option.get("title") or {}).get("text"),
            }
    return None


def _labels(option: dict[str, Any]) -> list[dict[str, Any]]:
    """The marketing labels under an option: storage term, fitting rooms."""
    found: list[dict[str, Any]] = []
    for info in option.get("marketingInfo") or []:
        labels = info.get("labels") or {}
        found.extend(labels.get("list") or [])
    return found


def _detail_card(card: dict[str, Any]) -> dict[str, Any] | None:
    """The opened-pin card: number in ``numberPVZ``, address in the copy action."""
    number = ((card.get("numberPVZ") or {}).get("number") or {}).get("text")
    address = _copied_address(card)
    if not number and not address:
        return None
    texts = _texts(card)
    return {
        "address": address,
        "number": number.split("№")[-1].strip() if number else None,
        "rating": next((float(t.replace(",", ".")) for t in texts if _is_rating(t)), None),
        # The delivery line is the one text naming a day Ozon promises.
        "badges": [t for t in texts if "Доставка" in t or "примерочн" in t.lower()],
    }


def _titled_block(node: object) -> dict[str, Any] | None:
    """The first block whose title names a point, read into address/number/rating."""
    if isinstance(node, dict):
        title = (node.get("title") or {}).get("text") if isinstance(node.get("title"), dict) else None
        if isinstance(title, str) and "№" in title:
            subtitle = (node.get("subtitle") or {}).get("text") if isinstance(node.get("subtitle"), dict) else None
            badges = [b.get("text") for b in node.get("badgeList") or [] if b.get("text")]
            return {
                "address": subtitle or None,
                "number": title.split("№")[-1].strip(),
                "rating": next((float(b.replace(",", ".")) for b in badges if _is_rating(b)), None),
                "badges": badges,
            }
        for value in node.values():
            found = _titled_block(value)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _titled_block(value)
            if found:
                return found
    return None


def _is_postamat(badges: list[str]) -> bool:
    """A postamat is told apart by its short storage term.

    «Срок хранения: 2 дня» against a staffed point's fourteen: the term is the
    only field that separates them when the card states no explicit kind.
    """
    for badge in badges:
        if "Срок хранения" not in badge:
            continue
        digits = "".join(ch for ch in badge if ch.isdigit())
        if digits and int(digits) <= 3:
            return True
    return False


def _is_rating(text: str) -> bool:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        return False
    return 0 < value <= 5


def _expand(link: str) -> list[tuple[str, float, float, str]]:
    """Open one cluster and read the points inside it."""
    data = get_session().fetch(link, backend="entrypoint")
    state = widget(data, "addressEditMap")
    return _pins(state if isinstance(state, dict) else {})


def _all_pins(lat: float, lon: float, max_clusters: int) -> list[tuple[str, float, float, str]]:
    """Every point the map knows near these coordinates, clusters opened.

    The top-level map states only four pins and buries the rest in clusters, so
    reading it alone answers "which four points Ozon felt like drawing". Clusters
    are opened nearest-first and bounded by ``max_clusters``: each opening is a
    request, and a whole region holds hundreds of points.
    """
    data = get_session().fetch(_map_link(lat, lon), backend="entrypoint")
    state = widget(data, "addressEditMap")
    state = state if isinstance(state, dict) else {}
    pins = _pins(state)
    clusters = _clusters(state)
    clusters.sort(key=lambda row: _haversine((lat, lon), (row[0], row[1])))
    for _, _, link in clusters[:max_clusters]:
        pins.extend(_expand(link))
    # The same point can come back from a pin and from a cluster it belongs to.
    unique: dict[str, tuple[str, float, float, str]] = {pin[0]: pin for pin in pins}
    return list(unique.values())


def nearby(address: str, limit: int = 5, max_clusters: int = 3) -> list[NearbyPoint]:
    """Pickup points nearest to an address, closest first.

    ``limit`` is how many points to describe in full (one request each);
    ``max_clusters`` bounds how many clusters to open looking for them. Three is
    enough for a town district and keeps a single search to a handful of fetches.
    """
    lat, lon, matched = _geocode(address)
    pins = _all_pins(lat, lon, max_clusters)
    if not pins:
        msg = f"Ozon не показал ни одного пункта рядом с {matched!r}"
        raise OzonError(msg)
    measured = sorted(
        ((_haversine((lat, lon), (plat, plon)), point_id, plat, plon, link) for point_id, plat, plon, link in pins),
        key=operator.itemgetter(0),
    )
    points: list[NearbyPoint] = []
    for distance, point_id, plat, plon, link in measured[:limit]:
        card = _point_card(link, point_id)
        badges = card.get("badges") or []
        points.append(
            NearbyPoint(
                id=point_id,
                address=card.get("address"),
                number=card.get("number"),
                rating=card.get("rating"),
                distance_m=distance,
                delivery=next((b for b in badges if "Доставка" in b), None),
                kind=card.get("kind") or ("Постамат" if _is_postamat(badges) else "Пункт Ozon"),
                storage=next((b for b in badges if "Срок хранения" in b), None),
                fitting=next((b for b in badges if "примерочн" in b.lower()), None),
                query=matched,
                latitude=plat,
                longitude=plon,
            )
        )
    return points


def describe(points: list[NearbyPoint]) -> str:
    """Human-readable list; distances as «840 м» / «2,1 км»."""
    lines: list[str] = []
    for point in points:
        distance = f"{point.distance_m} м" if point.distance_m < 1000 else f"{point.distance_m / 1000:.1f} км"
        bits = [
            distance,
            point.number or f"id {point.id}",
            point.address or "адрес не указан",
            point.kind or "",
            f"{point.rating}" if point.rating else "",
            (point.storage or "").replace("Срок хранения: ", "хранение "),
            point.fitting or "",
            point.delivery or "",
        ]
        lines.append(" | ".join(bit for bit in bits if bit))
    return "\n".join(lines)
