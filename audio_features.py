"""
Local audio feature extraction, standing in for Spotify's deprecated
audio-features endpoint. We analyze the actual audio file with librosa
since it's your own track and you have the file.

Produces a feature dict roughly comparable to what audio-features used
to return: tempo, estimated key, energy, and simple mood proxies, plus
a few descriptive tags you can use for curator matching.
"""
import numpy as np

# Pitch class names for key estimation (Krumhansl-Schmuckler style, simplified)
_PITCH_CLASSES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Major/minor key profiles (Krumhansl-Kessler)
_MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def _estimate_key(chroma_mean: np.ndarray) -> str:
    """Estimate musical key from average chroma vector via profile correlation."""
    best_score = -np.inf
    best_key = "Unknown"
    for shift in range(12):
        major_corr = np.corrcoef(np.roll(_MAJOR_PROFILE, shift), chroma_mean)[0, 1]
        minor_corr = np.corrcoef(np.roll(_MINOR_PROFILE, shift), chroma_mean)[0, 1]
        if major_corr > best_score:
            best_score = major_corr
            best_key = f"{_PITCH_CLASSES[shift]} major"
        if minor_corr > best_score:
            best_score = minor_corr
            best_key = f"{_PITCH_CLASSES[shift]} minor"
    return best_key


def analyze_track(file_path: str) -> dict:
    """
    Analyze an audio file and return a feature dict:

    - tempo_bpm: estimated tempo
    - key: estimated musical key, e.g. "A minor"
    - energy: 0-1 proxy for intensity (RMS-based)
    - danceability_proxy: 0-1 proxy from beat strength/regularity
    - brightness: 0-1 proxy from spectral centroid (higher = brighter/more treble)
    - duration_sec: track length in seconds
    - mood_tags: list of simple descriptive tags derived from the above
    """
    import librosa  # imported lazily so other commands don't require it installed

    y, sr = librosa.load(file_path, sr=None, mono=True)
    duration_sec = float(librosa.get_duration(y=y, sr=sr))

    # Tempo
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    tempo_bpm = float(tempo) if np.isscalar(tempo) else float(tempo[0])

    # Key
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    key = _estimate_key(chroma.mean(axis=1))

    # Energy proxy: normalized RMS
    rms = librosa.feature.rms(y=y)[0]
    energy = float(np.clip(rms.mean() / (rms.max() + 1e-9), 0, 1))

    # Danceability proxy: regularity of beat intervals (lower variance = more danceable)
    if len(beat_frames) > 2:
        beat_times = librosa.frames_to_time(beat_frames, sr=sr)
        intervals = np.diff(beat_times)
        regularity = 1.0 - np.clip(np.std(intervals) / (np.mean(intervals) + 1e-9), 0, 1)
        danceability_proxy = float(np.clip(regularity, 0, 1))
    else:
        danceability_proxy = 0.5  # not enough beats detected to judge

    # Brightness proxy: normalized spectral centroid
    centroid = librosa.feature.spectral_centroid(y=y, sr=sr)[0]
    nyquist = sr / 2
    brightness = float(np.clip(centroid.mean() / nyquist, 0, 1))

    mood_tags = _derive_mood_tags(tempo_bpm, energy, danceability_proxy, brightness)

    return {
        "tempo_bpm": round(tempo_bpm, 1),
        "key": key,
        "energy": round(energy, 3),
        "danceability_proxy": round(danceability_proxy, 3),
        "brightness": round(brightness, 3),
        "duration_sec": round(duration_sec, 1),
        "mood_tags": mood_tags,
    }


def _derive_mood_tags(tempo_bpm: float, energy: float, danceability: float, brightness: float) -> list:
    tags = []
    if tempo_bpm < 90:
        tags.append("slow")
    elif tempo_bpm > 130:
        tags.append("fast")
    else:
        tags.append("mid-tempo")

    if energy > 0.6:
        tags.append("high-energy")
    elif energy < 0.3:
        tags.append("mellow")

    if danceability > 0.65:
        tags.append("danceable")

    if brightness > 0.5:
        tags.append("bright")
    elif brightness < 0.25:
        tags.append("warm/dark")

    return tags


if __name__ == "__main__":
    import sys
    import json

    if len(sys.argv) != 2:
        print("Usage: python3 audio_features.py <path_to_audio_file>")
        sys.exit(1)

    features = analyze_track(sys.argv[1])
    print(json.dumps(features, indent=2))
