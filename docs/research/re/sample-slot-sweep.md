# sample_slot_sweep — FUN_004df890

The sound tick's end-of-sweep over the 16 sample slots. `d2d_sound_start_sound_ticks_due`
ends in it with an unconditional call at `0x482c55`, and it is the second of the two
sweeps over the same array described in `unnamed-frontier.md:184`.

## Shape

102 bytes, no argument, `PUSH ESI`/`PUSH EDI` around a fixed loop from `ESI = 0x7c8a80`
up to (not including) `0x7c8c80` in steps of `0x20`, then a plain `RET`. With the slot
base at `0x7c8a78` the loop variable points at `slot + 8`, so `[ESI-8]` is the slot's
buffer word and `[ESI]` its record word.

| Offset | Word | Meaning |
| --- | --- | --- |
| `+0x00` | buffer | the playing buffer object, null when the slot is free |
| `+0x08` | record | the record describing the playback |

Record fields used here: `+0x04` the sound id, `+0x2c` a counter, `+0x30` a state,
`+0x41` the samples left, `+0x3e` on the sound row a keep flag.

## What one slot goes through

1. `EAX = [ESI]`; a null record ends the slot.
2. `ECX = [EAX+4]`, `CALL 0x481860` (`sound_row`). The row's `+0x3e` byte is read
   without a null test, so an out-of-range sound id faults here. A set byte ends the slot.
3. `ECX = [ESI-8]`, `CALL 0x515710` (`sample_key_get`). A nonzero key ends the slot:
   only slots whose sample has no key continue.
4. `CALL 0x515c30` (`sample_streaming`) on the same buffer. A nonzero answer runs
   `FUN_004df7b0` on the slot address: `stream_samples_left` (`0x5159b0`) writes the
   record's `+0x41`, `sample_stop` (`0x515ee0`) runs on the buffer, then `+0x30` becomes
   2, `+0x2c` becomes 0 and the record word is cleared.
5. The record is read again. When the release cleared it the slot ends; otherwise the
   same `+0x30 = 2` and `+0x2c = 0` are written and the record word is cleared.

So a slot is either left alone (no record, a keep-flagged row, or a keyed sample) or
ended with state 2 and a counter of 0, and streaming slots also stop their buffer.

## Verification

`tools/emu/sample_slot_sweep.py` hooks the four sample helpers and lets `FUN_004df7b0`
run natively, then compares the call sequence, the 16 slot words left behind and the
record fields `+0x2c`, `+0x30` and `+0x41` against a model, with EIP, ESP and EBX, EBP,
ESI and EDI kept. The rig writes the slot region before each case and restores it at
the end. The fixed cases cover the empty world, each skip leg, the release with and
without a buffer, the last slot, a busy world, a streaming answer of 2 and a zero count;
the rest up to `--count` are random. `--mutation-check` plants defects in the model — the
loop bound, the null-record test, three row-flag readings, the key and streaming tests, the
release dropped, three record field writes, the slot clear, the samples-left offset, the
helper order and the release base — and prints one `caught` line per mutant; the run
(`.venv/bin/python -u sample_slot_sweep.py --exe /path/to/game.exe --mutation-check`,
2026-12-15) reports `ok: 32 cases for FUN_004df890 sample_slot_sweep`, then the caught
lines and `mutants ok`.

```
cd tools/emu
(ulimit -v 8000000; timeout 600 .venv/bin/python -u sample_slot_sweep.py \
    --exe /path/to/game.exe --mutation-check)
```

