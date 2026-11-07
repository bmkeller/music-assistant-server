"""Account listening history, separate from the local MA playlog."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from music_assistant_models.auth import Scope
from music_assistant_models.enums import ProviderType
from music_assistant_models.errors import InvalidDataError, ProviderUnavailableError

from music_assistant.helpers.api import api_command
from music_assistant.models.music_provider import MusicProvider

if TYPE_CHECKING:
    from music_assistant import MusicAssistant


class ProviderHistoryMixin:
    """Expose history only for providers visible to the authenticated caller."""

    mass: MusicAssistant

    @api_command("music/history/sources", required_scope=Scope.LIBRARY_READ)
    def history_sources(self) -> list[dict[str, Any]]:
        """List account history feeds, including temporarily unavailable accounts."""
        return [
            {
                "provider_instance": provider.instance_id,
                "provider_domain": provider.domain,
                "name": provider.name,
                "available": provider.available,
                "feeds": list(provider.history_feeds),
            }
            for provider in self.mass.get_providers(ProviderType.MUSIC)
            if isinstance(provider, MusicProvider) and provider.history_feeds
        ]

    @api_command("music/history/provider", required_scope=Scope.LIBRARY_READ)
    async def provider_history(
        self,
        provider_instance: str,
        feed: str = "tracks",
        limit: int = 25,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """
        Return one provider-ordered history page with nullable playback timestamps.

        :param provider_instance: Exact account instance from history_sources.
        :param feed: Advertised feed name (tracks or resources).
        :param limit: Maximum records per request, between 1 and 50.
        :param cursor: Opaque continuation cursor returned by the preceding page.
        """
        if not 1 <= limit <= 50:
            raise InvalidDataError("History limit must be between 1 and 50")
        if cursor is not None and (
            not cursor.isascii() or not cursor.isdigit() or len(cursor) > 16
        ):
            raise InvalidDataError("Invalid history cursor")
        provider = next(
            (
                p
                for p in self.mass.get_providers(ProviderType.MUSIC)
                if p.instance_id == provider_instance and isinstance(p, MusicProvider)
            ),
            None,
        )
        if provider is None or not provider.available:
            raise ProviderUnavailableError("History account is unavailable")
        if feed not in provider.history_feeds:
            raise InvalidDataError("History feed is not supported by this account")
        return {
            **await provider.get_history(feed, limit, cursor),
            "provider_instance": provider.instance_id,
            "provider_domain": provider.domain,
            "feed": feed,
        }
