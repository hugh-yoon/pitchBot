"""
Score curators against a track's genre tags and audio-derived mood tags,
so you pitch the curators who are an actual fit instead of everyone in
the database.
"""
from curator_db import list_curators, already_pitched_recently


def score_curator(curator: dict, track_genres: list, track_mood_tags: list) -> float:
    """
    Simple overlap score:
      - +2 per matching genre
      - +1 per matching mood tag (mood tags are looked up in curator notes/genres
        as a soft signal, since the DB schema only formally tracks genres)
      - -100 (effectively disqualifying) if curator has said no to cold pitches
        and no non-email submission method is on file
    """
    curator_genres = {g.strip().lower() for g in curator["genres"].split(",") if g.strip()}
    genre_matches = curator_genres.intersection(g.lower() for g in track_genres)

    haystack = f"{curator.get('notes') or ''} {curator['genres']}".lower()
    mood_matches = [m for m in track_mood_tags if m.lower() in haystack]

    score = 2 * len(genre_matches) + 1 * len(mood_matches)

    if not curator.get("accepts_cold_pitches", 1) and curator.get("method") == "email":
        score -= 100

    return score


def rank_curators(track_genres: list, track_mood_tags: list, skip_recently_pitched: bool = True,
                   within_days: int = 30) -> list:
    """
    Return curators sorted best-match-first, each annotated with its score.
    Curators pitched within `within_days` are excluded by default.
    """
    curators = list_curators()
    ranked = []
    for c in curators:
        if skip_recently_pitched and already_pitched_recently(c["id"], within_days):
            continue
        score = score_curator(c, track_genres, track_mood_tags)
        if score <= 0:
            continue  # no meaningful match, don't suggest pitching them
        ranked.append({**c, "match_score": score})

    ranked.sort(key=lambda c: c["match_score"], reverse=True)
    return ranked


if __name__ == "__main__":
    import sys
    import json

    if len(sys.argv) < 2:
        print("Usage: python3 match.py genre1,genre2 [mood_tag1,mood_tag2]")
        sys.exit(1)

    genres = [g.strip() for g in sys.argv[1].split(",")]
    moods = [m.strip() for m in sys.argv[2].split(",")] if len(sys.argv) > 2 else []

    results = rank_curators(genres, moods)
    print(json.dumps(results, indent=2))
