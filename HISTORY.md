# Provider account history

This fork starts at upstream `2.11.2` (`6691ebbcabdc413fbf8d34ccc45007a7f5794fc2`).
The `codex/provider-history` branch adds account history without changing the MA
playlog, library database schema, playback, or provider authentication.

## API

Both commands require `LIBRARY_READ` and use the caller-filtered provider list.
Account IDs are exact provider instances, never ambiguous provider domains.

- `music/history/sources`: account name, provider domain, instance ID,
  availability, and supported feeds.
- `music/history/provider`: `provider_instance`, `feed` (default `tracks`),
  `limit` (1–50, default 25), optional `cursor` from the previous page.

A page contains `provider_instance`, `provider_domain`, `feed`, `order`,
`entries`, and `next_cursor`. Each entry contains a normal MA `item` dictionary,
nullable ISO `played_at`, and optional playback `context`. Track items retain
nested artists and albums. Spotify context initially contains an identity and
URI; clients can resolve it with `music/item_by_uri`.

Spotify's `tracks` feed preserves repeated plays and timestamps. Its cursor is
an opaque before-position. Apple offers `tracks` and `resources` (albums,
playlists, supported stations); Apple requests cap at 10 records. Apple history
has no playback timestamp: modification/release dates are never substituted.
Unsupported resource types and live stations are skipped, but the provider's
continuation offset is preserved even for empty filtered pages. Next-page
links are parsed for a bounded offset, never followed as arbitrary URLs.

Requests use the providers' existing throttling and token refresh. Each account,
feed, limit, and cursor is cached for 60 seconds with MA's single-flight cache.
No audio URLs or authentication material are added to the response.

## Build and validate

`Dockerfile.history` layers only the seven changed runtime files over a pinned
upstream image digest. All dependencies, native binaries, and the database
schema remain those of the upstream release. `Dockerfile.history-test` is a
separate development image and must not be deployed.

```sh
docker build -f Dockerfile.history --build-arg FORK_REVISION="$(git rev-parse HEAD)" -t square-hub/ma-history:candidate .
docker build -f Dockerfile.history-test -t square-hub/ma-history:test .
docker run --rm -v "$PWD:/src" square-hub/ma-history:test python -m pytest --confcutdir=tests/controllers/music tests/controllers/music/test_provider_history.py -q -o addopts=
docker run --rm -v "$PWD:/src" square-hub/ma-history:test sh -c 'git config --global --add safe.directory /src && pre-commit run --all-files'
```

`scripts/check-history.sh` runs these same checks. It does not publish an image
or deploy anything. Tag release images explicitly (for example
`mkel09/music-assistant:2.11.2-history.1`); do not deploy a moving `latest` tag.

## Updating from upstream

Keep feature code and build configuration in separate commits. To try a new
upstream release without changing the deployed branch:

```sh
git remote add upstream https://github.com/music-assistant/server.git # first checkout only
git fetch upstream --tags
git switch -c codex/history-next-release codex/provider-history
git rebase --onto NEW_UPSTREAM_TAG 2.11.2
```

Resolve any provider/controller conflicts. Update the upstream tag and digest
in `Dockerfile.history`, and update its Python site-packages directory if the
upstream Python version changes. Update the base version above and the
`io.square-hub.upstream-version` image label. Run unit tests, full pre-commit,
and live first/next-page checks for both providers before publishing a new
immutable release tag. Keep the previous image/container for rollback.

The only existing runtime files touched are MusicController's mixin/import,
the MusicProvider history interface, and the two provider wrappers. Parsing,
pagination, and endpoint logic live in three new files to reduce merge conflicts.
