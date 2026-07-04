"""
CLI for the Spotify pitch bot. See README.md for full usage examples.
"""
import argparse
import json
import sys

from audio_features import analyze_track
from spotify_client import SpotifyClient, summarize_playlist
from curator_db import add_curator, list_curators, log_outreach
from match import rank_curators
from outreach import build_pitch_email, send_pitch
from track_db import save_track, get_track, list_tracks, get_track_genres, get_track_mood_tags


def cmd_analyze(args):
    features = analyze_track(args.file)
    print(json.dumps(features, indent=2))

    if args.save:
        from pathlib import Path
        name = args.name or Path(args.file).stem
        genres = [g.strip() for g in args.genres.split(",")] if args.genres else None
        save_track(name, file_path=args.file, genres=genres, features=features)
        print(f"\nSaved as track '{name}'"
              + (f" with genres {genres}" if genres else " (no genres set -- use tag-track to add them)"))


def cmd_tag_track(args):
    genres = [g.strip() for g in args.genres.split(",")]
    save_track(args.name, genres=genres)
    print(f"Tagged '{args.name}' with genres: {genres}")


def cmd_list_tracks(args):
    tracks = list_tracks()
    if not tracks:
        print("No tracks saved yet. Use 'analyze --save' or 'tag-track' to add one.")
        return
    for t in tracks:
        print(f"[{t['id']}] {t['name']} -- genres: {t['genres'] or '(none)'}, "
              f"tempo: {t['tempo_bpm']}, key: {t['key']}, mood: {t['mood_tags'] or '(none)'}")


def cmd_find_playlists(args):
    client = SpotifyClient()
    playlists = client.search_playlists(args.query, limit=args.limit)
    for rank, p in enumerate(playlists, start=1):
        summary = summarize_playlist(p)
        print(f"- #{rank}  {summary['name']} (owner: {summary['owner']}, "
              f"tracks: {summary['track_count']})")
        print(f"    {summary['description']}")
        print(f"    {summary['url']}  [id: {summary['id']}]")


def cmd_import_playlists(args):
    """
    Search Spotify for playlists matching a query, show each one, and let
    you approve/skip adding it to the curator DB. Pre-fills genre (from the
    query itself), Spotify playlist id, and follower count. You still need
    to fill in a real contact method afterward (Spotify's API doesn't expose
    curator contact info) -- use `add-curator`'s edit-by-recreating, or track
    it in --notes for now and update manually.
    """
    client = SpotifyClient()
    playlists = client.search_playlists(args.query, limit=args.limit)
    if not playlists:
        print("No playlists found for that query.")
        return

    added = 0
    for rank, p in enumerate(playlists, start=1):
        summary = summarize_playlist(p)
        print(f"\n#{rank}  {summary['name']}  (owner: {summary['owner']}, "
              f"tracks: {summary['track_count']})")
        print(f"  {summary['description'] or '(no description)'}")
        print(f"  {summary['url']}")

        if args.auto_yes:
            choice = "y"
        else:
            choice = input("  Add to curator DB? [y/N/q to stop]: ").strip().lower()

        if choice == "q":
            break
        if choice != "y":
            continue

        curator_id = add_curator(
            name=summary["name"],
            platform="playlist",
            genres=[args.query],
            contact=None,
            method=None,
            spotify_playlist_id=summary["id"],
            follower_count=summary["follower_count"],
            track_count=summary["track_count"],
            search_rank=rank,
            accepts_cold_pitches=True,
            notes=f"Imported via search '{args.query}'. {summary['description'] or ''}".strip(),
        )
        print(f"  -> added as curator #{curator_id} (fill in --contact/--method later)")
        added += 1

    print(f"\nDone. Added {added} curator(s) out of {len(playlists)} found. "
          f"Remember: Spotify's API doesn't give contact info -- you'll need "
          f"to find each curator's submission method yourself before pitching.")


def cmd_add_curator(args):
    curator_id = add_curator(
        name=args.name,
        platform=args.platform,
        genres=[g.strip() for g in args.genres.split(",")],
        contact=args.contact,
        method=args.method,
        spotify_playlist_id=args.spotify_playlist_id,
        follower_count=args.followers,
        accepts_cold_pitches=not args.no_cold_pitches,
        notes=args.notes,
    )
    print(f"Added curator #{curator_id}: {args.name}")


def cmd_list_curators(args):
    curators = list_curators(genre_filter=args.genre)
    for c in curators:
        proxy = []
        if c.get("track_count") is not None:
            proxy.append(f"tracks: {c['track_count']}")
        if c.get("search_rank") is not None:
            proxy.append(f"found at rank #{c['search_rank']}")
        proxy_str = f" [{', '.join(proxy)}]" if proxy else ""
        print(f"[{c['id']}] {c['name']} ({c['platform']}) -- genres: {c['genres']}{proxy_str}")


def cmd_match(args):
    from pathlib import Path

    if args.file:
        features = analyze_track(args.file)
        name = args.name or Path(args.file).stem
        genres = [g.strip() for g in args.genres.split(",")] if args.genres else get_track_genres(name)
        # cache the fresh analysis (and genres, if newly provided) for next time
        save_track(name, file_path=args.file,
                   genres=[g.strip() for g in args.genres.split(",")] if args.genres else None,
                   features=features)
        mood_tags = features["mood_tags"]
    elif args.name:
        track = get_track(args.name)
        if not track:
            print(f"No saved track named '{args.name}'. Run 'analyze --save --name {args.name} <file>' first.")
            return
        genres = [g.strip() for g in args.genres.split(",")] if args.genres else get_track_genres(args.name)
        mood_tags = get_track_mood_tags(args.name)
    else:
        print("Provide either a file path to analyze or --name of a previously saved track.")
        return

    if not genres:
        print("No genre tags found for this track -- pass --genres or run 'tag-track' first.")
        return

    ranked = rank_curators(genres, mood_tags, skip_recently_pitched=not args.include_recent)
    print(f"Track genres: {genres}  |  mood tags: {mood_tags}\n")
    for c in ranked:
        print(f"[{c['id']}] score={c['match_score']}  {c['name']} "
              f"({c['platform']}, {c['method']}) -- {c['genres']}")


def cmd_log_outreach(args):
    log_outreach(args.curator_id, args.status, track_name=args.track, notes=args.notes)
    print(f"Logged '{args.status}' for curator #{args.curator_id}")


def cmd_draft_pitch(args):
    email = build_pitch_email(
        curator_name=args.curator_name,
        playlist_name=args.playlist_name,
        artist_name=args.artist_name,
        track_name=args.track_name,
        track_url=args.track_url,
        why_it_fits=args.why,
    )
    print(email)
    if args.send_to:
        subject_line, _, body = email.partition("\n\n")
        send_pitch(args.send_to, subject_line.replace("Subject: ", ""), body,
                    dry_run=(True if args.dry_run else None))


def main():
    parser = argparse.ArgumentParser(description="Spotify playlist/curator pitch bot")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("analyze", help="Analyze a local audio file")
    p.add_argument("file")
    p.add_argument("--save", action="store_true", help="cache the result for use in 'match' by name")
    p.add_argument("--name", help="name to save under (default: filename without extension)")
    p.add_argument("--genres", help="comma-separated genre tags to save alongside the analysis")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("tag-track", help="Assign genre tags to a previously saved track")
    p.add_argument("--name", required=True, help="the track name it was saved under")
    p.add_argument("--genres", required=True, help="comma-separated genre tags")
    p.set_defaults(func=cmd_tag_track)

    p = sub.add_parser("list-tracks", help="List your saved tracks and their cached analysis")
    p.set_defaults(func=cmd_list_tracks)

    p = sub.add_parser("find-playlists", help="Search Spotify for playlists")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(func=cmd_find_playlists)

    p = sub.add_parser("import-playlists",
                        help="Search Spotify for playlists and interactively add them as curators")
    p.add_argument("query", help="genre/mood search term, e.g. 'lofi hip hop'")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--auto-yes", action="store_true",
                    help="Add every result without prompting (use with a narrow query)")
    p.set_defaults(func=cmd_import_playlists)

    p = sub.add_parser("add-curator", help="Add a curator to your database")
    p.add_argument("--name", required=True)
    p.add_argument("--platform", required=True, choices=["playlist", "blog", "youtube", "other"])
    p.add_argument("--genres", required=True, help="comma-separated")
    p.add_argument("--contact")
    p.add_argument("--method", choices=["email", "submithub", "groover", "form"])
    p.add_argument("--spotify-playlist-id")
    p.add_argument("--followers", type=int)
    p.add_argument("--no-cold-pitches", action="store_true",
                    help="Set if this curator has said no unsolicited pitches")
    p.add_argument("--notes")
    p.set_defaults(func=cmd_add_curator)

    p = sub.add_parser("list-curators", help="List curators in your database")
    p.add_argument("--genre", help="filter by genre substring")
    p.set_defaults(func=cmd_list_curators)

    p = sub.add_parser("match", help="Rank curators against a track")
    p.add_argument("file", nargs="?", help="path to your audio file (omit if using --name on a saved track)")
    p.add_argument("--name", help="name of a previously saved track (see 'analyze --save' / 'tag-track')")
    p.add_argument("--genres", help="comma-separated genre tags (falls back to saved tags if omitted)")
    p.add_argument("--include-recent", action="store_true",
                    help="include curators pitched in the last 30 days")
    p.set_defaults(func=cmd_match)

    p = sub.add_parser("log-outreach", help="Log an outreach event for a curator")
    p.add_argument("--curator-id", type=int, required=True)
    p.add_argument("--status", required=True, choices=["pitched", "replied", "added", "declined"])
    p.add_argument("--track")
    p.add_argument("--notes")
    p.set_defaults(func=cmd_log_outreach)

    p = sub.add_parser("draft-pitch", help="Draft (and optionally send) a pitch email")
    p.add_argument("--curator-name", required=True)
    p.add_argument("--playlist-name", required=True)
    p.add_argument("--artist-name", required=True)
    p.add_argument("--track-name", required=True)
    p.add_argument("--track-url", required=True)
    p.add_argument("--why", required=True, help="short reason it fits their playlist")
    p.add_argument("--send-to", help="email address; sends for real if SendGrid is configured")
    p.add_argument("--dry-run", action="store_true",
                    help="force a preview even if SendGrid is configured (safety override)")
    p.set_defaults(func=cmd_draft_pitch)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
