# FUN_004df7b0 — `sound_slot_stop_release`

The stop-and-release half of a sound slot. Thiscall with the slot in ECX and a
plain `RET`: the slot keeps its sample at +0 and the sound record it plays at
+8. `XrefsTo 0x4df7b0` lists four call sites in three functions (measured
2026-12-14): the sound tick `FUN_004ba020` twice, `sound_slot_free`
(`FUN_004b94e0`, whose names.tsv row already ties it here "when +0x30 is 1")
and `FUN_004df890`. unit-sounds.md:682 describes the same pair of calls inline
in `sample_slot_pick` (`FUN_004dfb50`) at 0x4dfbdf and 0x4dfbec; this function
is the shared body the tick and the slot free go through.

## The disassembly (0x4df7b0..0x4df7f2)

| Address  | Instruction                             | Role                                                     |
|----------|-----------------------------------------|----------------------------------------------------------|
| 0x4df7b3 | `MOV ECX,[ESI]` / `TEST` / `JZ`         | no sample in the slot: the two calls below are skipped    |
| 0x4df7b9 | `CMP dword [ESI+8],0` / `JZ 0x4df7ca`   | the sound gates the count pair and the count pair only    |
| 0x4df7bf | `CALL FUN_005159b0`                     | `stream_samples_left` of the sample                       |
| 0x4df7c7 | `MOV [ECX+0x41],EAX`                    | that figure lands at +0x41 of the sound record            |
| 0x4df7cc | `CALL FUN_00515ee0`                     | `sample_stop` of the sample, reached with or without a sound record |
| 0x4df7d8 | `MOV dword [EAX+0x30],2`                | the sound record goes to state 2                          |
| 0x4df7e2 | `MOV dword [EDX+0x2c],0`                | its counter goes to 0                                     |
| 0x4df7e9 | `MOV dword [ESI+8],0`                   | the slot drops the sound record                           |

The state at +0x30 and the counter at +0x2c are the ones unit-sounds.md reads
("a record whose state +0x30 isn't 2", line 357). EAX leaves holding the sound
pointer read at 0x4df7d1, before the slot is cleared, so a caller can still use
it after the release.

## The oracle

`tools/emu/sound_slot_stop_release.py` hooks `stream_samples_left` and
`sample_stop` as recorders (thiscall, no stack words) and answers the first from
a per-case value, scripts a 0x10-byte slot, a 0x50-byte sound record with its
three fields and a 0x10-byte sample block, then checks the event order, the
return dword, the three blocks byte for byte, the restored ESI, `ESP` after the
plain `RET` and the stop at `RET_MAGIC`. Run it as
`cd tools/emu && .venv/bin/python sound_slot_stop_release.py --exe <game.exe> --mutation-check`:
`ok: 32 cases for FUN_004df7b0 sound_slot_stop_release` with 13 `caught` lines
and `mutants ok`, and the same 13 at `--count 1` (`ok: 7 cases`) — runs of
2026-12-16. The mutants
`stop_before_the_count`, `samples_left_not_called` and `sample_stop_skipped`
bend the call order, `samples_left_takes_the_sound` and
`sample_stop_takes_the_sound` the callee's argument, `object_gate_ignores` and
`teardown_needs_the_sample` the two gates, `state_not_written`, `state_not_two`,
`counter_not_cleared` and `slot_reference_kept` the release writes,
`samples_left_not_stored` the +0x41 store and `return_value_not_the_object` the
pointer EAX carries out.

Fixed cases cover a sound with its sample, a slot with a sample and no sound, a
slot with a sound and no sample, an empty slot, a zero answer and a record
already at state 2. The two callees stay hooked, so this page claims the
wrapper's wiring and its writes; `stream_samples_left` and `sample_stop` keep
their own rows in src-frontier.md.