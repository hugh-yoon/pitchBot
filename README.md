# Spotify Pitch Bot

A tool to help you pitch your own tracks to Spotify playlist curators and music
blogs, without spamming or scraping in ways that get you blacklisted.

## What it does

1. **Analyze your track** (`audio_features.py`) — extracts tempo, key, energy,
   danceability-proxy, and mood descriptors directly from your audio file using
   `librosa`. We do this locally instead of via Spotify's API, because Spotify
   deprecated the `audio-features` endpoint for all apps created after
   November 2024.

2. **Build a curator database** (`curator_db.py`) — a local SQLite database of
   playlist curators / blogs, their genres, submission method, and outreach
   history. You populate this manually or semi-automatically using
   `spotify_client.py` to inspect real playlists (name, description, genre
   signals) — Spotify's playlist search/lookup endpoints are still available.

3. **Match your track to curators** (`match.py`) — scores each curator against
   your track's features/genre tags so you pitch the ~10-20 people who are an
   actual fit, instead of blasting everyone.

4. **Track outreach** — status per curator (pitched / replied / added /
   declined), stored in the same database, so you never re-pitch someone who
   already said no.

Sending the actual emails is intentionally left as a manual step you wire in
yourself (see `outreach.py` stub) — plug in SendGrid/Mailgun once you're ready,
and keep volume low (a handful a day) to protect deliverability and curator
goodwill.

## Setup

```bash
pip install -r requirements.txt
```

Create a Spotify app at https://developer.spotify.com/dashboard (Client
Credentials flow is enough — no user login needed for playlist search/lookup).

**Note:** as of Feb 2026, new ("Development Mode") Spotify apps require the
app owner's account to have an active Premium subscription, are capped at
10 search results per request (this tool paginates automatically), and can
only read a playlist's *metadata* (name/description/followers), not its
track listing, unless the app owner made the playlist themselves. None of
this affects what this tool does — we only ever needed playlist metadata —
but it's worth knowing if you extend it.

Then set:

```bash
export SPOTIFY_CLIENT_ID=your_client_id
export SPOTIFY_CLIENT_SECRET=your_client_secret
```

## Quickstart

```bash
# 1. Analyze a track you own (mp3/wav/etc.) and cache it with genre tags,
#    so you don't have to retype genres or re-run analysis every time
python3 main.py analyze path/to/your_track.mp3 --save --name "my_track" --genres "lofi,chillhop"

# 2. Search Spotify for playlists in your genre, and interactively approve
#    which ones to add to your curator database
python3 main.py import-playlists "lofi hip hop" --limit 10

#    (or search without importing, and add curators manually)
python3 main.py find-playlists "lofi hip hop"
python3 main.py add-curator --name "Chill Vibes Weekly" --platform playlist \
  --genres "lofi,chillhop" --contact "submissions@example.com" --method email

# 3. See which curators best match your saved track
python3 main.py match --name "my_track"

# 4. Draft a pitch (prints a preview; sends for real only if SendGrid is configured)
python3 main.py draft-pitch --curator-name "Chill Vibes Weekly" \
  --playlist-name "Chill Vibes Weekly" --artist-name "Jane Doe" \
  --track-name "Slow Fade" --track-url "https://open.spotify.com/track/..." \
  --why "it's a mellow, warm lofi track that matches the playlist's vibe" \
  --send-to submissions@example.com

# 5. Log outreach so you never re-pitch the same curator within 30 days
python3 main.py log-outreach --curator-id 1 --status pitched --track "Slow Fade"
```

### Sending real emails (optional)

By default, `draft-pitch --send-to ...` only prints a preview. To actually
send:

```bash
pip install sendgrid   # already in requirements.txt
export SENDGRID_API_KEY=your_key
export FROM_EMAIL=you@yourdomain.com   # must be a verified sender in SendGrid
```

Once both are set, `--send-to` sends for real. Pass `--dry-run` any time to
force a preview instead, even with SendGrid configured.

### Tagging genres

Spotify's API no longer exposes per-track genre data, so genre tags for your
own tracks are something you assign yourself, once, via `--genres` on
`analyze --save` or later via `tag-track --name X --genres a,b`. Run
`list-tracks` to see everything you've cached.

## Important notes

- **Do not use this to inflate streams or pay for playlist placement.**
  Manipulating streams or paying for adds violates Spotify's platform rules
  and can get your catalog taken down.
- **Respect "no unsolicited pitches" notices.** Many curators explicitly
  refuse cold email — route those through SubmitHub/Groover instead, or skip
  them.
- **Keep volume low.** A handful of well-matched, personalized pitches beats
  hundreds of generic ones — both for response rate and for your email
  domain's deliverability reputation.
