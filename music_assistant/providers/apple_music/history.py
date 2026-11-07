"""Apple account history resources and tracks, in service-provided order."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

from .parsers import parse_album, parse_playlist, parse_station_as_playlist, parse_track

if TYPE_CHECKING:
    from collections.abc import Callable

    from music_assistant_models.media_items import ItemMapping, MediaItemType

    from .provider import AppleMusicProvider


async def get_history(
    provider: AppleMusicProvider,
    feed: str,
    limit: int,
    cursor: str | None,
) -> dict[str, Any]:
    """Fetch history without treating resource modification dates as playback times."""
    endpoint = "me/recent/played" + ("/tracks" if feed == "tracks" else "")
    params: dict[str, Any] = {"limit": min(limit, 10), "offset": int(cursor or 0)}
    if feed == "tracks":
        params["include"] = "artists,albums"
    response = await provider.api_client.get_data(endpoint, **params)
    parsers: dict[
        str, Callable[[AppleMusicProvider, dict[str, Any]], MediaItemType | ItemMapping | None]
    ] = {
        "songs": parse_track,
        "albums": parse_album,
        "playlists": parse_playlist,
        "stations": parse_station_as_playlist,
    }
    entries = []
    for raw in response.get("data", []):
        if not raw.get("id") or not raw.get("attributes", {}).get("name"):
            continue
        if raw.get("type") == "stations" and raw["attributes"].get("isLive"):
            continue
        parser = parsers.get(raw.get("type"))
        if parser is None or (item := parser(provider, raw)) is None:
            continue
        data = item.to_dict()
        data["provider"] = provider.instance_id
        data["uri"] = f"{provider.instance_id}://{data['media_type']}/{data['item_id']}"
        entries.append({"item": data, "played_at": None, "context": None})
    # Accept only an offset on the expected endpoint, never a provider-supplied fetch URL.
    next_link = urlsplit(response.get("next") or "")
    offsets = parse_qs(next_link.query).get("offset", [])
    next_cursor = offsets[0] if offsets and next_link.path == f"/v1/{endpoint}" else None
    if next_cursor is not None and (
        not next_cursor.isascii()
        or not next_cursor.isdigit()
        or len(next_cursor) > 16
        or int(next_cursor) <= int(cursor or 0)
    ):
        next_cursor = None
    return {"entries": entries, "next_cursor": next_cursor, "order": "provider"}
