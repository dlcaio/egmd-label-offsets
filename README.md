# E-GMD label timing corrections

Offset table v1.0.0 (2026-11-28). Documentation revised for Bassin v3.2.5 (2026-11-29).

DOI: [10.5281/zenodo.24662153](https://doi.org/10.5281/zenodo.24662153)

The table lists all 45,537 recordings in the Expanded Groove MIDI Dataset (E-GMD v1.0.0) and gives
the estimated offset between the MIDI labels and the audio wherever a reliable estimate is available.
The accompanying tool measures offsets and applies them to the MIDI files.

These files accompany the paper "Bassin: Drum Transcription with Velocity for Isolated and Accompanied
Recordings, and an Audit of Label Timing in E-GMD" (Caio Della Libera, 2026), whose Section 6 describes
the audit. The files can be used without the paper and without any other code.

## What is wrong with the published labels

E-GMD documents alignment to within 2 ms. Across all three splits, the signed median estimated offset
is −1.55 ms. Of the 45,418 recordings with a usable estimate, 22,105 (48.7%) fall within ±2 ms.
In the test split, 38.0% fall within ±2 ms, 58.9% within ±5 ms and 86.2% within ±25 ms.

| Split | All recordings | Usable estimates | Beyond 10 ms | Beyond 25 ms | Beyond 50 ms | Largest absolute offset |
|---|---:|---:|---:|---:|---:|---:|
| Train | 35,217 | 35,098 | 15.2% | 8.1% | 2.5% | 117 ms |
| Validation | 5,031 | 5,031 | 23.2% | 10.2% | 1.3% | 88 ms |
| Test | 5,289 | 5,289 | 29.8% | 13.8% | 7.8% | 78 ms |

The percentages count absolute offsets strictly above each threshold, using the usable estimates in
that split. For 119 training recordings, `source` is `none` or `unmeasured`. Their `offset_ms` is
zero to leave the labels in place. These rows are excluded from the statistics.

In 414 of the 5,289 test recordings, the absolute offset exceeds the usual 50 ms onset-matching
tolerance. A transcriber can place a hit at the audible onset and still miss its published label.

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
  | `offset_ms` | audio time minus label time, in milliseconds. **Add this signed offset to the published note times**, using the same units. |
  | `source` | `recording` uses this recording's own estimate. `group` uses the pooled estimate for a measured recording. `inferred` uses the pooled estimate for an unmeasured recording. `none` and `unmeasured` mark measured and unmeasured recordings, respectively, for which no reliable estimate was available. |
  | `own_estimate_ms`, `own_sharpness`, `labels` | this recording's own estimate, its correlation peak z-score and its number of labels (blank when the audio was not measured) |
  | `group_offset_ms`, `group_sharpness`, `group_measured` | pooled estimate of the performance and batch, and how many of its recordings were measured |

  We measured the audio of every test recording, 12,944 training recordings and 1,113 validation
  recordings, sampling at least three kits per performance and batch and eight for short fills.
  Other renditions inherit their group's estimate when one is available. The 119 training
  recordings without a usable estimate come from four short fills of 2 to 3.5 seconds
  (`drummer1/session1/9`, `drummer7/session2/132`, `drummer7/session3/15` in kits 51-58,
  and `drummer7/session3/25`).

* `egmd-label-offsets.summary.json`: the statistics of the table by split (shares beyond 10, 25 and
  50 ms, percentiles, agreement within and between the recording batches).

* `egmd_timing.py`: standalone tool (numpy, librosa, soundfile, pretty_midi).

  ```
  python egmd_timing.py apply /path/to/e-gmd-v1.0.0 egmd-label-offsets.csv /path/to/corrected-midi
  python egmd_timing.py estimate /path/to/e-gmd-v1.0.0 my-offsets.csv --split test
  ```

  In Python, `corrected_note_times(midi_path, read_offsets(csv_path)[audio_filename])` returns the
  corrected onset times in seconds.

  `apply` writes MIDI files, so its times are rounded to the MIDI tick of each file (1.9 ms in the
  example below), and notes that would start before the audio begins are placed at time zero. The Python
  function above avoids rounding to MIDI ticks.

## An example to check by ear or by eye

The test performance `drummer5/eval_session/8` (rock groove, 65 beats per minute) exists in 43
renditions that share the same MIDI note times. In `8_rock-groove8_65_beat_4-4_1.wav` (Acoustic Kit, kits 1-44)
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

* We shifted labels by known amounts between -80 and +80 ms across six datasets. We compared each
  excerpt's change in estimated offset with the added shift. The median absolute recovery error
  ranged from 0.2 to 1.0 ms, with a 99th percentile of at most 3.1 ms. None of the 25,150 accepted
  trials, including 5-second excerpts, had an error beyond 25 ms. With 10% of the labels removed and
  5 ms of jitter added, 0.16% of the accepted E-GMD trials and none of the accepted trials on the
  other datasets had a recovery error beyond 25 ms.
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

## Citation

Caio Della Libera. Label timing corrections for the Expanded Groove MIDI Dataset (E-GMD), version 1.0.0.
Zenodo, 2026. https://doi.org/10.5281/zenodo.24662153

The audit is described in: Caio Della Libera. Bassin: Drum Transcription with Velocity for Isolated and
Accompanied Recordings, and an Audit of Label Timing in E-GMD. 2026.

## Integrity

SHA-256 of `egmd-label-offsets.csv`: `b24f17de0b3331f719e8a77b21c7a0a2e1f7c41c0f0429ea73b3fb72a3393228`
