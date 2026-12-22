# sample_free: the D2SoundSmp sample teardown

The tracing agent chose the name below, beside the `sample_release` row for
its first step (names.tsv) and the `samples_free_all` row that calls it;
src-frontier.md documents the sound SMP family. The oracle:

```sh
cd tools/emu && .venv/bin/python sample_free.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005160d0` | `sample_free` | thiscall ECX the sample. A null one raises the unrecoverable internal error: `FUN_00408090` with line 0x211 gives a site word, `FUN_00408a60` takes it and the empty text at 0x6cc837, then exit(-1) — the caller's three pushes are cleaned by one `ADD ESP,0xc`. A live sample runs under the lock at 0x88174c (`Enter/LeaveCriticalSection` through the import slots): `sample_release` (0x516070) on it, the list unlink `FUN_00516980` with ECX = DAT_0x881808 and EDX = the sample, then the debug free `FUN_0040b3c0` (sample, the ".\Src\D2SoundSmp.cpp" string at 0x6deaec, line 0x21d, tag 0). Returns whatever the free left in EAX | no counterpart found in the tree: d2d owns its audio side and drops samples with it |

## Callers

XrefsTo measured 2026-12-21 found three sites: `FUN_005147b0` at 0x5147ba,
`ui_sounds_shutdown` (`FUN_00515070`) at 0x5150a2 — which drains the eight UI
slots through it — and `samples_free_all` (`FUN_004dfa60`, names.tsv) at
0x4dfa76, whose sixteen-slot loop calls it per live sample.

## Notes

- The two CriticalSection imports keep their stock stubs in the oracle; they
  only take the lock word and return, so nothing observable rides on them.
- The unlink helper `FUN_00516980` removes the first node whose head word
  equals EDX from the list headed at [ECX]; `sound_slot_free` (names.tsv
  004b94e0) uses the same helper on a unit's sound list, and unit-sounds.md
  describes it there.

## The disassembly

The body spans `0x5160d0`..`0x516131`: prologue and the null gate at
0x5160d0..0x5160d5, the error trio at 0x5160d7..0x5160f1, the locked
release/unlink at 0x5160f6..0x516117, the debug free at 0x51611d..0x51612b,
and `POP ESI / RET` at 0x516130. Re-check: disassemble `0x5160d0`..`0x516132`.

## The oracle

`tools/emu/sample_free.py` hooks the six callees with scripted per-case values
(4 fixed cases — three live samples and one null — plus 1000 random ones) and
checks the call trace: which callee, its stack arguments and, for the
unlink, ECX and EDX; the returned EAX is the free's own answer. The null case
stops at the exit hook (FatalAbort), matching the process the real code ends.
`--mutation-check` plants seven model defects and requires each to be caught:
`release_skipped`, `unlink_missing`, `free_line_wrong`, `unlink_head_wrong`,
`free_ret_dropped`, `site_not_propagated`, `teardown_runs_on_null`.