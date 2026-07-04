"""
Minimal Spotify Web API client using the Client Credentials flow.

Only wraps endpoints that are still available for Development Mode apps as
of the Feb 2026 restrictions. Two rounds of cuts matter here:

  Nov 2024: audio-features, recommendations, related-artists, artist
  top-tracks, and popularity fields were removed for new apps.

  Feb 2026: Development Mode apps (which is what you get by default) are
  now further restricted:
    - Search `limit` max dropped from 50 to 10 (default 5) -- paginate with
      `offset` if you need more results.
    - Playlist track listings (`/playlists/{id}/items`, formerly `/tracks`)
      are ONLY returned for playlists the authenticated user owns or
      collaborates on. Since Client Credentials has no logged-in user, this
      means we can read a playlist's *metadata* (name, description, owner,
      URL) but not its track list. That's fine for our purposes -- we only
      need metadata to populate the curator database.
    - The app owner's Spotify account must have an active Premium
      subscription for Development Mode to work at all.

This client focuses on what still works: searching for playlists/tracks/
artists and reading playlist metadata, to help build a curator database.

Docs: https://developer.spotify.com/documentation/web-api
Migration guide: https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide
"""
import os
import time
import requests


TOKEN_URL = "https://accounts.spotify.com/api/token"
API_BASE = "https://api.spotify.com/v1"
MAX_SEARCH_LIMIT = 10  # Spotify's Feb 2026 cap for Development Mode apps


class SpotifyAuthError(RuntimeError):
    pass


class SpotifyClient:
    def __init__(self, client_id: str = None, client_secret: str = None):
        self.client_id = client_id or os.environ.get("SPOTIFY_CLIENT_ID")
        self.client_secret = client_secret or os.environ.get("SPOTIFY_CLIENT_SECRET")
        if not self.client_id or not self.client_secret:
            raise SpotifyAuthError(
                "Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET env vars "
                "(create an app at https://developer.spotify.com/dashboard)."
            )
        self._token = None
        self._token_expires_at = 0

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_expires_at - 30:
            return self._token

        resp = requests.post(
            TOKEN_URL,
            data={"grant_type": "client_credentials"},
            auth=(self.client_id, self.client_secret),
            timeout=10,
        )
        if resp.status_code != 200:
            raise SpotifyAuthError(f"Token request failed: {resp.status_code} {resp.text}")

        payload = resp.json()
        self._token = payload["access_token"]
        self._token_expires_at = time.time() + payload.get("expires_in", 3600)
        return self._token

    def _get(self, path: str, params: dict = None) -> dict:
        headers = {"Authorization": f"Bearer {self._get_token()}"}
        resp = requests.get(f"{API_BASE}{path}", headers=headers, params=params, timeout=10)
        if resp.status_code == 401:
            # token may have just expired server-side; force refresh once
            self._token = None
            headers = {"Authorization": f"Bearer {self._get_token()}"}
            resp = requests.get(f"{API_BASE}{path}", headers=headers, params=params, timeout=10)
        if resp.status_code != 200:
            raise RuntimeError(f"Spotify API error {resp.status_code}: {resp.text}")
        return resp.json()

    # ---- Search ----------------------------------------------------

    def _search_paginated(self, query: str, search_type: str, total: int) -> list:
        """
        Spotify caps `limit` at 10 per request now, so fetch in pages of 10
        via `offset` until we have `total` results or run out.
        """
        results = []
        offset = 0
        while len(results) < total:
            page_size = min(MAX_SEARCH_LIMIT, total - len(results))
            data = self._get("/search", {
                "q": query, "type": search_type, "limit": page_size, "offset": offset,
            })
            key = {"playlist": "playlists", "track": "tracks", "artist": "artists"}[search_type]
            items = data.get(key, {}).get("items", [])
            items = [i for i in items if i]  # API sometimes returns nulls in the list
            if not items:
                break
            results.extend(items)
            offset += len(items)
            if len(items) < page_size:
                break  # fewer results than asked for -- we've hit the end
        return results[:total]

    def search_playlists(self, query: str, limit: int = 20) -> list:
        """Search for playlists matching a query (e.g. a genre or mood).
        Transparently paginates past Spotify's per-request cap of 10."""
        return self._search_paginated(query, "playlist", limit)

    def search_tracks(self, query: str, limit: int = 20) -> list:
        return self._search_paginated(query, "track", limit)

    def search_artists(self, query: str, limit: int = 20) -> list:
        return self._search_paginated(query, "artist", limit)

    # ---- Playlists ---------------------------------------------------

    def get_playlist(self, playlist_id: str) -> dict:
        """Returns playlist metadata (name, description, owner, url).
        Note: the `items`/track-listing field will be absent for playlists
        you don't own or collaborate on -- see module docstring."""
        return self._get(f"/playlists/{playlist_id}")

    def get_playlist_tracks(self, playlist_id: str, limit: int = 100) -> list:
        """
        Attempts to read a playlist's track listing via `/items`. Under
        Client Credentials this will return an empty list for any playlist
        you don't own, per Spotify's Feb 2026 restrictions -- that's
        expected, not a bug. Kept mainly for playlists you own yourself.
        """
        data = self._get(f"/playlists/{playlist_id}/items", {"limit": limit})
        return data.get("items", [])

    # ---- Tracks / Artists ---------------------------------------------

    def get_track(self, track_id: str) -> dict:
        return self._get(f"/tracks/{track_id}")

    def get_artist(self, artist_id: str) -> dict:
        return self._get(f"/artists/{artist_id}")


def summarize_playlist(playlist: dict) -> dict:
    """
    Pull the fields useful for a curator DB entry out of a raw playlist
    object. Note: `follower_count` is included for completeness but Spotify's
    Web API has returned null for playlist follower counts since at least
    2017 (a long-standing, never-fixed limitation, not specific to any app
    mode) -- don't expect a real number here. `track_count` and search rank
    position are rough free proxies for a playlist's size/activity when you
    don't have a paid tool like Chartmetric to get real follower data.
    """
    owner = playlist.get("owner", {}) or {}
    return {
        "name": playlist.get("name"),
        "description": playlist.get("description"),
        "owner": owner.get("display_name") or owner.get("id"),
        "follower_count": (playlist.get("followers") or {}).get("total"),
        "track_count": (playlist.get("tracks") or {}).get("total"),
        "url": (playlist.get("external_urls") or {}).get("spotify"),
        "id": playlist.get("id"),
    }
