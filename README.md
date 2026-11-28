# E-GMD label timing corrections

Version 1.0.0, 2026-11-28.

Per-recording offsets between the MIDI labels and the audio of the Expanded Groove MIDI Dataset
(E-GMD v1.0.0), for all 45,537 recordings, with the tool that measures and applies them.

They accompany the paper "Bassin: Drum Transcription with Velocity for Isolated and Accompanied
Recordings, and an Audit of Label Timing in E-GMD" (Caio Della Libera, 2026), whose Section 6 describes
the audit. The files can be used without the paper and without any other code.

## What is wrong with the published labels

The dataset is documented as aligned to within 2 ms. For most recordings that holds (the median offset
is -1.6 ms). For a minority the labels lead or lag the audio by tens of milliseconds:

| Split | Recordings | Beyond 10 ms | Beyond 25 ms | Beyond 50 ms | Largest |
|---|---:|---:|---:|---:|---:|
| Train | 35,217 | 15.2% | 8.1% | 2.5% | 117 ms |
| Validation | 5,031 | 23.2% | 10.2% | 1.3% | 88 ms |
| Test | 5,289 | 29.8% | 13.8% | 7.8% | 78 ms |

Onset scores are usually computed with a 50 ms tolerance, so every hit of a recording beyond 50 ms
counts as two errors however good the transcription is, and recordings between 25 and 50 ms lose the
hits that the transcriber places a few frames early or late.

Properties of the offsets (measured on the full test split and on samples of the other splits):

* constant within a recording: no drift (median slope 0.6 ms per minute);
* the same for every drum kit of one recording batch for the same performance: kits 1-44 form one
  batch, kits 51-58 (808 Simple, 909 Simple, Unplugged, Nu RNB, Ele-Drum, Custom1-3) another. Within a
  batch, 99.3% of recordings are within 3 ms of their group's offset. The two batches differ by more
  than 10 ms for 14% of performances;
* not in the labels themselves: the E-GMD MIDI files have the same note times as the original Groove
  MIDI Dataset (checked for the 123 test performances).

The offset therefore belongs to the audio of a performance in a recording batch, not to the kit or the
sound module. This is consistent with an offset fixed when the audio of a performance was cut from the
recording of its batch, but the mechanism is not known.

## Files

* `egmd-label-offsets.csv`: one row per official recording.

  | Column | Meaning |
  |---|---|
  | `split`, `audio_filename`, `midi_filename`, `kit_name` | as in `e-gmd-v1.0.0.csv` |
  | `performance` | the `id` column of the official metadata |
  | `kit_batch` | `kits 1-44` or `kits 51-58` |
  | `offset_ms` | audio time minus label time. **Add it to the published note times.** |
  | `source` | `recording`: measured on this recording. `group`: measured on this recording but too short or ambiguous alone, value pooled over the kits of its batch. `inferred`: audio not measured, value of its performance and batch measured on other kits. `none` / `unmeasured`: no reliable evidence, offset 0 |
  | `own_estimate_ms`, `own_sharpness`, `labels` | this recording's own estimate, its correlation peak z-score and its number of labels (blank when the audio was not measured) |
  | `group_offset_ms`, `group_sharpness`, `group_measured` | pooled estimate of the performance and batch, and how many of its recordings were measured |

  Coverage: every test recording was measured. For train and validation, 12,944 and 1,113 recordings
  were measured (at least 3 kits per performance and batch, 8 for short fills) and the rest inherit their
  group's value. 119 train recordings (0.3%) have no reliable estimate and keep offset 0: the renditions
  of four fills of 2 to 3.5 seconds (`drummer1/session1/9`, `drummer7/session2/132`,
  `drummer7/session3/15` in kits 51-58, `drummer7/session3/25`).

* `egmd-label-offsets.summary.json`: the statistics of the table by split (shares beyond 10, 25 and
  50 ms, percentiles, agreement within and between the recording batches).

* `egmd_timing.py`: standalone tool (numpy, librosa, soundfile, pretty_midi).

  ```
  python egmd_timing.py apply /path/to/e-gmd-v1.0.0 egmd-label-offsets.csv /path/to/corrected-midi
  python egmd_timing.py estimate /path/to/e-gmd-v1.0.0 my-offsets.csv --split test
  ```

  or, in Python, `corrected = note_times(midi) + read_offsets(csv)[audio_filename]`.

  `apply` writes MIDI files, so its times are rounded to the MIDI tick of each file (1.9 ms in the
  example below), and notes that would start before the audio begins are placed at time zero. The Python
  line above gives exact times.

## An example to check by ear or by eye

The test performance `drummer5/eval_session/8` (rock groove, 65 beats per minute) exists in 43
renditions that share one MIDI file. In `8_rock-groove8_65_beat_4-4_1.wav` (Acoustic Kit, kits 1-44)
every hit sounds 62 ms before its label (`offset_ms` = -61.97). In `8_rock-groove8_65_beat_4-4_53.wav`
(Unplugged, kits 51-58) labels and audio agree (`offset_ms` = -3.18). Run on these two files alone,
`egmd_timing.py estimate` returns -61.98 and -3.27, and after `apply` it returns -0.06 and 0.75.

## Method

A spectral-flux onset envelope of the audio is cross-correlated with an impulse train of the label
times over lags of ±150 ms; the peak is the offset. No transcription model is involved. The curves of
all kit renditions of one performance within one batch are summed, which also measures fills too
short to measure alone. A recording keeps its own estimate when it is reliable (at least 16 labels,
peak z-score of at least 4) and within 15 ms of its group's.

## Validation

* Known shifts: labels of six datasets were moved by -80 to +80 ms and the shift recovered. Median
  error 0.2 to 1.0 ms, 99th percentile at most 3.1 ms, no error beyond 25 ms in 25,150 accepted trials,
  including 5-second excerpts. With 10% of the labels removed and 5 ms of jitter added, 0.16% of the
  E-GMD trials and none of the others were wrong by more than 25 ms.
* Short fills: for test fills with fewer than 16 labels, pooling 3 kits recovers a known shift within
  5 ms in 99.1% of trials, pooling 8 kits in 100%.
* Independent models: the offset implied by stock ADTOF's detections (never trained on E-GMD) agrees
  with the model-free offset (r = 0.986); it confirms 94% of the recordings flagged beyond 25 ms to
  within 10 ms and the sign of 99.5%. Onsets and Frames Drums confirms 99%.
* Scoring: with corrected labels, the onset F1 of a transcriber barely depends on the tolerance (94.0%
  at 20 ms, 94.7% at 50 ms for Bassin on the test split); with published labels it falls from 90.2%
  at 50 ms to 72.9% at 20 ms.

## Licence

E-GMD is released under CC BY 4.0 by Google LLC. The offsets are derived from it and are released
under CC BY 4.0; `egmd_timing.py` is released under the MIT licence (see `LICENSE.md`). Please cite the
E-GMD paper (Callender, Hawthorne and Engel, 2020) together with this work when you use them.

## Integrity

SHA-256 of `egmd-label-offsets.csv`: `b24f17de0b3331f719e8a77b21c7a0a2e1f7c41c0f0429ea73b3fb72a3393228`
