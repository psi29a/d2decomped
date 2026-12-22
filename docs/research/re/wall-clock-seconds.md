# wall_clock_seconds: the cached epoch/tick clock of game.exe

The tracing agent chose the name below from what the body does (names.tsv);
the two atomic qword helpers it builds on are in [src-atomic-qword.md](src-atomic-qword.md). The oracle:

```sh
cd tools/emu && .venv/bin/python wall_clock_seconds.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00410a80` | `wall_clock_seconds` | No arguments, a plain `RET`: `GetTickCount` (import slot `0x6cc260`) gives `now`; `qword_atomic_load_into` (0x4107d0) loads the qword at `DAT_0x75e878` into the frame — its low half a cached epoch seconds base, its high half the tick when the pair was baselined. While `now - hi` is at most 30000 (unsigned) the answer is `floor((now - hi) * 0x10624DD3 / 2^38) + lo`. Past that a refresh runs: `GetCurrentThread` (`0x6cc24c`) and its handle into `GetThreadPriority` (`0x6cc268`); a priority of `0x7fffffff` skips the setter, otherwise `GetCurrentThread` again and `SetThreadPriority` (`0x6cc264`) with that handle and priority; then the time wrapper `FUN_006850e6` (pushed 0, the frame cleans the word) and a second `GetTickCount`, and `qword_atomic_store_from` (0x4107b0) baselines `DAT_0x75e878` to {that time, that tick} — while the answer still comes from the pair as it stood at entry. Ten call sites (below) | not compared: d2d owns its clock through std::chrono |

## Callers

XrefsTo measured 2026-12-21 found ten `UNCONDITIONAL_CALL` sites: `qsnt_send`
at 0x6c2c8d, `qs_remove_client` at 0x6bfdd9, `FUN_0054d750` at 0x54d7c9,
`FUN_0046c060` at 0x46c06a, `countdown_start` (`FUN_0046bfd0`) at 0x46bfe0,
`qsnt_pump` at 0x6c2f2a, `FUN_00530930` at 0x530b92, `FUN_00530bf0` at
0x530e24, `FUN_005645e0` at 0x564611 and `qs_add_client` at 0x6bfbee. The
countdown stores this answer plus a caller value into `DAT_0x7a7464`
(unnamed-frontier.md:90), and [qserver.md](qserver.md) reads the client
record's `+0x98..+0xa4` as times taken from this call.

## Notes

- XrefsTo on `0x75e878` (2026-12-21) lists three references: the two in this
  function plus the initializer `FUN_004109d0`, which calls through
  `0x6cc210` (`InitializeCriticalSection`) on `0x75e880` and then stores
  `{time(NULL), GetTickCount}` into the pair with `qword_atomic_store_from`.
  So the low half is an epoch-seconds base and the high half its tick, and
  the refresh re-baselines both to keep the interpolation honest.
- The priority re-assertion asks `GetCurrentThread` twice — once for the read,
  once for the set — and a priority answer of `0x7fffffff` skips the set.
- The entry load leaves the pair in frame locals, so even a refreshed call
  answers from the stale halves; the oracle's `result_from_new_pair` mutant
  exists to keep that quirk pinned.

## The disassembly

The body spans `0x410a80`..`0x410b03`: prologue and the cached-pair read at
`0x410a80`..`0x410a9f`, the 30000-tick gate at `0x410aa0`..`0x410aa9`, the
refresh block at `0x410aab`..`0x410ae6`, and the answer plus epilogue at
`0x410aec`..`0x410b03`. Re-check: disassemble `0x410a80`..`0x410b04`.

## The oracle

`tools/emu/wall_clock_seconds.py` overwrites the four import slots
(`0x6cc260`, `0x6cc24c`, `0x6cc268`, `0x6cc264`) with hooked scratch stubs
answering scripted per-case values and hooks `FUN_006850e6` with 0 stack
words, while the two atomic helpers run game.exe's own code. It presets the
cached qword and checks, against a model transcribed from the disassembly,
the call trace with arguments, the returned EAX, the final contents of the
cache qword and the preserved EBX/ESI/EDI on both paths — 5 fixed cases (one
fresh, one at the boundary tick, two stale, one across the tick wrap) plus
1000 random ones. `--mutation-check` plants seven model defects and requires
each to be caught: `stale_threshold_off`, `result_from_new_pair`,
`prio_error_sets_too`, `base_dropped`, `half_swap`, `store_skipped`,
`refresh_tick_dropped`.