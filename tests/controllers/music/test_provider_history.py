"""Provider history pagination, access filtering and timestamp semantics."""

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
from music_assistant_models.errors import InvalidDataError, ProviderUnavailableError

from music_assistant.controllers.music.history import ProviderHistoryMixin
from music_assistant.models.music_provider import MusicProvider
from music_assistant.providers.apple_music.history import get_history as apple_history
from music_assistant.providers.spotify.history import get_history as spotify_history

if TYPE_CHECKING:
    from music_assistant.providers.apple_music.provider import AppleMusicProvider
    from music_assistant.providers.spotify.provider import SpotifyProvider


@pytest.mark.parametrize("cursor", ["-1", "https://example.com", "", "\uff19", "1" * 17])
async def test_rejects_invalid_cursor(cursor: str) -> None:
    """Cursors cannot be arbitrary URLs, negative offsets or unbounded inputs."""
    controller = ProviderHistoryMixin()
    controller.mass = Mock()
    with pytest.raises(InvalidDataError):
        await controller.provider_history("account", cursor=cursor)
    controller.mass.get_providers.assert_not_called()


async def test_hidden_account_cannot_be_requested() -> None:
    """Use the same caller-filtered provider list for discovery and fetching."""
    controller = ProviderHistoryMixin()
    controller.mass = Mock()
    controller.mass.get_providers.return_value = []
    with pytest.raises(ProviderUnavailableError):
        await controller.provider_history("hidden")


async def test_feed_validation_and_account_identity() -> None:
    """Reject unsupported feeds and keep the exact account identity on each page."""
    provider = Mock(spec=MusicProvider)
    provider.instance_id = "spotify--one"
    provider.domain = "spotify"
    provider.available = True
    provider.history_feeds = ("tracks",)
    provider.get_history = AsyncMock(return_value={"entries": [], "next_cursor": None})
    controller = ProviderHistoryMixin()
    controller.mass = Mock()
    controller.mass.get_providers.return_value = [provider]
    with pytest.raises(InvalidDataError):
        await controller.provider_history(provider.instance_id, feed="resources")
    result = await controller.provider_history(provider.instance_id)
    assert result["provider_instance"] == "spotify--one"
    provider.get_history.assert_awaited_once_with("tracks", 25, None)


async def test_spotify_events_keep_repeats_context_and_cursor() -> None:
    """Do not deduplicate play events or replace provider paging with item counts."""
    event = {
        "track": {"id": "song"},
        "played_at": "2026-11-07T04:00:00Z",
        "context": {"uri": "spotify:playlist:mix"},
    }
    provider = SimpleNamespace(
        instance_id="spotify--one",
        _get_data=AsyncMock(
            return_value={
                "items": [event, event, {"track": None}],
                "next": "https://api.spotify.com/next",
                "cursors": {"before": "100"},
            }
        ),
    )
    with patch("music_assistant.providers.spotify.history.parse_track") as parse:
        parse.return_value.to_dict.return_value = {
            "name": "Song",
            "metadata": {"preview": "https://example.com/preview.mp3"},
        }
        page = await spotify_history(cast("SpotifyProvider", provider), 25, "200")
    assert "preview" not in page["entries"][0]["item"]["metadata"]
    assert len(page["entries"]) == 2
    assert page["entries"][0]["context"]["uri"] == "spotify--one://playlist/mix"
    assert page["entries"][0]["played_at"] == event["played_at"]
    assert page["next_cursor"] == "100"
    provider._get_data.assert_awaited_once_with(
        "me/player/recently-played",
        limit=25,
        before=200,
        use_global_session=True,
    )


@pytest.mark.parametrize(
    ("next_path", "expected"),
    [
        ("/v1/me/recent/played/tracks?offset=10", "10"),
        ("/v1/me/recent/played/tracks?offset=0", None),
        ("/v1/other?offset=10", None),
        ("/v1/me/recent/played/tracks?offset=-1", None),
    ],
)
async def test_apple_cursor_and_missing_timestamps(next_path: str, expected: str | None) -> None:
    """Apple offsets survive filtered pages; modification time is not play time."""
    provider = SimpleNamespace(
        instance_id="apple_music--one",
        api_client=SimpleNamespace(
            get_data=AsyncMock(
                return_value={
                    "next": next_path,
                    "data": [
                        {
                            "id": "123",
                            "type": "songs",
                            "attributes": {
                                "name": "Song",
                                "lastModifiedDate": "2026-11-07T00:00:00Z",
                            },
                        },
                        {"id": "456", "type": "music-videos", "attributes": {"name": "Video"}},
                    ],
                }
            ),
        ),
    )
    with patch("music_assistant.providers.apple_music.history.parse_track") as parse:
        parse.return_value.to_dict.return_value = {
            "item_id": "123",
            "media_type": "track",
            "provider": "apple_music",
        }
        page = await apple_history(cast("AppleMusicProvider", provider), "tracks", 50, None)
    assert len(page["entries"]) == 1
    assert page["entries"][0]["played_at"] is None
    assert page["entries"][0]["item"]["uri"] == "apple_music--one://track/123"
    assert page["next_cursor"] == expected
    provider.api_client.get_data.assert_awaited_once_with(
        "me/recent/played/tracks",
        limit=10,
        offset=0,
        include="artists,albums",
    )


async def test_apple_resources_parse_dynamic_stations_and_skip_live() -> None:
    """Dynamic Apple stations parse as radios while live stations remain skipped."""
    provider = SimpleNamespace(
        instance_id="apple_music--one",
        api_client=SimpleNamespace(
            get_data=AsyncMock(
                return_value={
                    "data": [
                        {
                            "id": "ra.1",
                            "type": "stations",
                            "attributes": {"name": "Discovery Station", "isLive": False},
                        },
                        {
                            "id": "ra.2",
                            "type": "stations",
                            "attributes": {"name": "Apple Music 1", "isLive": True},
                        },
                    ],
                }
            ),
        ),
    )
    with patch("music_assistant.providers.apple_music.history.parse_station") as parse:
        parse.return_value.to_dict.return_value = {
            "item_id": "ra.1",
            "media_type": "radio",
            "provider": "apple_music--one",
        }
        page = await apple_history(cast("AppleMusicProvider", provider), "resources", 10, None)
    assert len(page["entries"]) == 1
    assert page["entries"][0]["item"]["uri"] == "apple_music--one://radio/ra.1"
    parse.assert_called_once()
