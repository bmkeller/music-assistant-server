"""Spotify account play events and their playback context."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .parsers import parse_track

if TYPE_CHECKING:
    from .provider import SpotifyProvider


async def get_history(
    provider: SpotifyProvider,
    limit: int,
    cursor: str | None,
) -> dict[str, Any]:
    """Fetch a bounded page through the provider's throttled, authenticated client."""
    params: dict[str, Any] = {"limit": limit, "use_global_session": True}
    if cursor is not None:
        params["before"] = int(cursor)
    response = await provider._get_data("me/player/recently-played", **params)
    entries = []
    for event in response.get("items", []):
        raw = event.get("track")
        if not raw or not raw.get("id") or raw.get("is_local"):
            continue
        track = parse_track(raw, provider)
        item = track.to_dict()
        item.get("metadata", {}).pop("preview", None)
        context = None
        raw_context = event.get("context") or {}
        parts = (raw_context.get("uri") or "").split(":")
        if (
            len(parts) == 3
            and parts[0] == "spotify"
            and parts[1]
            in (
                "playlist",
                "album",
                "artist",
            )
        ):
            context = {
                "item_id": parts[2],
                "media_type": parts[1],
                "provider": provider.instance_id,
                "uri": f"{provider.instance_id}://{parts[1]}/{parts[2]}",
                "name": None,
            }
        entries.append(
            {
                "item": item,
                "played_at": event.get("played_at"),
                "context": context,
            }
        )
    before = (response.get("cursors") or {}).get("before")
    next_cursor = str(before) if response.get("next") and before is not None else None
    if next_cursor == cursor:
        next_cursor = None
    return {"entries": entries, "next_cursor": next_cursor, "order": "played_at_desc"}
