"""Measure and correct label-to-audio timing offsets in the Expanded Groove MIDI Dataset (E-GMD).

About one E-GMD recording in eleven, and one in seven of the test split, has MIDI labels that lead or
lag the audio by more than 25 ms. The offset is constant within a recording and shared by every drum kit of one recording batch
(kits 1-44, or kits 51-58) for the same performance. This file estimates it without any
transcription model and applies it.

    python egmd_timing.py estimate /path/to/e-gmd-v1.0.0 offsets.csv        # measure (hours for all 444 h)
    python egmd_timing.py apply /path/to/e-gmd-v1.0.0 egmd-label-offsets.csv /path/to/corrected-midi

``estimate`` reads ``e-gmd-v1.0.0.csv`` in the dataset folder. ``--split test`` limits it to one split
and ``--per-group N`` measures only N kit renditions per performance and batch (3 is enough for all
but very short fills; the rest inherit their group's offset).

Sign convention: ``offset_ms`` is audio time minus label time. Add it to the published note times.

``apply`` writes MIDI files, so the corrected times are rounded to the MIDI tick of each file (1.9 ms
at 480 ticks per beat and 65 beats per minute), and notes that would start before the beginning of the
audio are placed at time zero. For exact times use ``corrected_note_times`` in Python.

Method. A spectral-flux onset envelope of the audio (64 mel bands, 300 frames per second) is
cross-correlated with an impulse train of the MIDI note times over lags of ±150 ms; the peak, refined
by parabolic interpolation, is the offset. Curves of all renditions of one performance within one
batch are summed, so short fills are measured from pooled evidence. A recording keeps its own
estimate when it is reliable (at least 16 notes, peak z-score of at least 4) and within 15 ms of its
group's; otherwise it takes the group's.

Requires numpy, librosa, soundfile and pretty_midi.
"""
from __future__ import annotations

import argparse
import csv
import random
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

SR = 44100
HOP = 147                      # 300 envelope frames per second
RATE = SR / HOP
MAX_LAG = .15
MIN_NOTES, MIN_SHARPNESS, AGREEMENT_MS = 16, 4., 15.
SECOND_BATCH = {"51", "52", "53", "54", "55", "56", "57", "58"}


def batch(audio_filename):
    """Recording batch of an E-GMD file name ``.../<performance>_<kit number>.wav``."""
    number = Path(audio_filename).stem.rsplit("_", 1)[-1]
    return "kits 51-58" if number in SECOND_BATCH else "kits 1-44"


def load_audio(path):
    import librosa
    import soundfile as sf
    audio, rate = sf.read(str(path), dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    return audio if rate == SR else librosa.resample(audio, orig_sr=rate, target_sr=SR)


def note_times(midi_path):
    import pretty_midi
    midi = pretty_midi.PrettyMIDI(str(midi_path))
    return np.unique(np.round([note.start for track in midi.instruments for note in track.notes], 5))


def onset_envelope(audio):
    import librosa
    spec = np.abs(librosa.stft(audio, n_fft=1024, hop_length=HOP, window="hann", center=True))
    mel = librosa.feature.melspectrogram(S=spec ** 2, sr=SR, n_mels=64, fmin=30, fmax=16000)
    logmel = np.log1p(1000 * mel)
    flux = np.maximum(0, np.diff(logmel, axis=1, prepend=logmel[:, :1])).sum(axis=0)
    return flux - flux.mean()


def correlation(audio, times):
    """z-scored cross-correlation of the onset envelope with the note impulse train, or None."""
    if len(times) < 2:
        return None
    envelope = onset_envelope(audio)
    train = np.zeros(len(envelope))
    index = np.round(np.asarray(times) * RATE).astype(int)
    index = index[(index >= 0) & (index < len(train))]
    if len(index) < 2:
        return None
    np.add.at(train, index, 1.)
    train = np.convolve(train, np.hanning(5), mode="same")
    lags = np.arange(-int(MAX_LAG * RATE), int(MAX_LAG * RATE) + 1)
    n = len(envelope)
    full = np.fft.irfft(np.fft.rfft(envelope, 2 * n) * np.conj(np.fft.rfft(train, 2 * n)), 2 * n)
    curve = full[lags]
    return ((curve - np.median(curve)) / (curve.std() + 1e-9)).astype(np.float32)


def offset_from_curve(curve):
    """(offset in ms, peak z-score) of one curve or a sum of curves."""
    lags = np.arange(-int(MAX_LAG * RATE), int(MAX_LAG * RATE) + 1)
    best = int(np.argmax(curve))
    shift = 0.
    if 0 < best < len(curve) - 1:
        a, b, c = curve[best - 1], curve[best], curve[best + 1]
        if a - 2 * b + c != 0:
            shift = .5 * (a - c) / (a - 2 * b + c)
    sharpness = float((curve[best] - np.median(curve)) / (curve.std() + 1e-9))
    return float((lags[best] + shift) / RATE * 1000), sharpness


def measure(job):
    audio_path, midi_path = job
    times = note_times(midi_path)
    return len(times), correlation(load_audio(audio_path), times)


def solve(names, groups, counts, curves):
    """Per-recording offsets from single and pooled curves. Returns {name: (offset_ms, source)} and
    {group: (offset_ms, sharpness)} for the groups with reliable pooled evidence."""
    pooled = {}
    for name in names:
        if curves[name] is not None:
            total, notes = pooled.get(groups[name], (0., 0))
            pooled[groups[name]] = (total + curves[name] * min(counts[name], 200), notes + counts[name])
    shared = {}
    for group, (curve, notes) in pooled.items():
        offset, sharpness = offset_from_curve(curve)
        if notes >= MIN_NOTES and sharpness >= MIN_SHARPNESS:
            shared[group] = (offset, sharpness)
    result = {}
    for name in names:
        own = None
        if curves[name] is not None and counts[name] >= MIN_NOTES:
            offset, sharpness = offset_from_curve(curves[name])
            if sharpness >= MIN_SHARPNESS:
                own = offset
        group = shared.get(groups[name])
        if group is not None:
            result[name] = (own, "recording") if own is not None and abs(own - group[0]) <= AGREEMENT_MS else (group[0], "group")
        else:
            result[name] = (own, "recording") if own is not None else (0., "none")
    return result, shared


def estimate(args):
    root = Path(args.dataset)
    with open(root / "e-gmd-v1.0.0.csv", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if not args.split or row["split"] in args.split]
    groups = {row["audio_filename"]: (row["id"], batch(row["audio_filename"])) for row in rows}
    chosen = rows
    if args.per_group:
        members = defaultdict(list)
        for row in rows:
            members[groups[row["audio_filename"]]].append(row)
        rng = random.Random(0)
        chosen = [row for group in sorted(members) for row in rng.sample(members[group], min(args.per_group, len(members[group])))]
    chosen = [row for row in chosen if (root / row["audio_filename"]).exists() and (root / row["midi_filename"]).exists()]
    jobs = [(root / row["audio_filename"], root / row["midi_filename"]) for row in chosen]
    counts, curves = {}, {}
    with ProcessPoolExecutor(args.workers) as pool:
        for done, (row, (count, curve)) in enumerate(zip(chosen, pool.map(measure, jobs, chunksize=4)), 1):
            counts[row["audio_filename"]], curves[row["audio_filename"]] = count, curve
            if done % 500 == 0:
                print(f"{done}/{len(jobs)} recordings", flush=True)
    names = [row["audio_filename"] for row in chosen]
    result, shared = solve(names, groups, counts, curves)
    with open(args.output, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("split", "audio_filename", "midi_filename", "performance", "kit_name", "kit_batch", "offset_ms", "source"))
        for row in rows:
            name = row["audio_filename"]
            if name in result:
                offset, source = result[name]
            elif groups[name] in shared:
                offset, source = shared[groups[name]][0], "inferred"
            else:
                offset, source = 0., "unmeasured"
            writer.writerow((row["split"], name, row["midi_filename"], row["id"], row["kit_name"], groups[name][1], round(offset, 2), source))
    values = np.array([offset for offset, source in result.values() if source != "none"])
    print(f"{len(rows)} recordings written; of {len(values)} measured, {np.mean(np.abs(values) > 25):.1%} are beyond 25 ms "
          f"and {np.mean(np.abs(values) > 50):.1%} beyond 50 ms")


def read_offsets(path):
    """{audio_filename: offset in seconds} from an offsets CSV."""
    with open(path, newline="") as handle:
        return {row["audio_filename"]: float(row["offset_ms"]) / 1000 for row in csv.DictReader(handle)}


def corrected_note_times(midi_path, offset_seconds):
    """Note start times of a MIDI file moved onto the audio."""
    return np.maximum(0., note_times(midi_path) + offset_seconds)


def apply(args):
    import pretty_midi
    root, output = Path(args.dataset), Path(args.output)
    with open(args.offsets, newline="") as handle:
        rows = list(csv.DictReader(handle))
    written = 0
    for row in rows:
        source = root / row["midi_filename"]
        if not source.exists():
            continue
        offset = float(row["offset_ms"]) / 1000
        midi = pretty_midi.PrettyMIDI(str(source))
        for track in midi.instruments:
            for note in track.notes:
                note.start = max(0., note.start + offset)
                note.end = max(note.start + 1e-3, note.end + offset)
        target = output / row["midi_filename"]
        target.parent.mkdir(parents=True, exist_ok=True)
        midi.write(str(target))
        written += 1
    print(f"{written} corrected MIDI files written to {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("estimate", help="measure offsets from audio and MIDI")
    one.add_argument("dataset", help="folder of e-gmd-v1.0.0 (contains e-gmd-v1.0.0.csv)")
    one.add_argument("output", help="CSV to write")
    one.add_argument("--split", nargs="*", help="train, validation and/or test (default: all)")
    one.add_argument("--per-group", type=int, default=0, help="kit renditions to measure per performance and batch (0 = all)")
    one.add_argument("--workers", type=int, default=4)
    two = sub.add_parser("apply", help="write MIDI files with corrected note times")
    two.add_argument("dataset")
    two.add_argument("offsets", help="offsets CSV (egmd-label-offsets.csv)")
    two.add_argument("output", help="folder for the corrected MIDI files (same relative paths)")
    args = parser.parse_args()
    (estimate if args.command == "estimate" else apply)(args)


if __name__ == "__main__":
    main()
