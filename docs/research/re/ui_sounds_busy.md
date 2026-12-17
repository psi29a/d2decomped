# FUN_00514fb0 — `ui_sounds_busy`

No argument, plain `RET`. Measured 2026-12-14 over `0x514fb0..0x514fe1` (49 bytes,
17 instructions): it answers whether one of the front end's UI samples still has a
key. src-frontier.md:184 gives the two globals to `ui_sounds_init` (`FUN_00514db0`),
which fills eight sample pointers at `0x8817dc` and then stores 1 at `DAT_008817fc`;
the loop's bound here is the immediate `0x8817fc`, the address just past the eighth
entry, while the guard at the top reads that same address as a word.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x514fb0..0x514fbb | `CMP dword ptr [0x008817fc],0x0` / `JNZ 0x00514fbc` / `XOR EAX,EAX` / `RET` | the flag clear answers 0 with no call into the list |
| 0x514fbc..0x514fc4 | `PUSH ESI` / `MOV ESI,0x8817dc` / `MOV ECX,[ESI]` / `CALL 0x00515710` | the walk starts at the first slot; `sample_key_get` takes the pointer in ECX and answers `[ECX+0x1c]` (names.tsv, src-frontier.md:191) |
| 0x514fc9..0x514fcb | `TEST EAX,EAX` / `JNZ 0x00514fda` | a nonzero key means that sample is up, and the walk stops on it |
| 0x514fcd..0x514fd6 | `ADD ESI,0x4` / `CMP ESI,0x8817fc` / `JL 0x00514fc2` | the bound is the immediate `0x8817fc` (bytes `81 fe fc 17 88 00`, `DumpBytes` 2026-12-14), eight slots of four bytes past `0x8817dc` |
| 0x514fd8..0x514fd9 | `POP ESI` / `RET` | a walk that reaches the bound leaves the zero of the last `TEST` in EAX |
| 0x514fda..0x514fe0 | `MOV EAX,0x1` / `POP ESI` / `RET` | the busy answer |

`ui_sounds_init` reads the same word before it loads (`CMP dword ptr [0x008817fc],0x0`
at 0x514db9) and writes 1 to it at 0x514dfe after the eight `FUN_00515530` calls, so
the flag is the "UI sounds are up" marker and the entry answers 0 while sound is down.

## The caller

| Caller | Call site |
|---|---|
| `d2d_frontend_screen_run` (`FUN_004359d0`, names.tsv) | `0x435c63` and `0x435c75`, the `Sleep(0)` loop net-join.md:973 reads as the front end waiting on its sounds between `FUN_00515020` and `FUN_00515070` |

## The oracle

`tools/emu/ui_sounds_busy.py` writes eight key blocks of its own and the two globals,
then runs the entry with the real `sample_key_get` behind it. A code hook on the
getter's first instruction records the pointer each pass carries, so the slots the
walk visited are checked alongside the answer; the 36 bytes of globals must come back
as written and ESI must survive the `PUSH`/`POP`. The mutants `flag_gate_dropped`,
`end_from_flag`, `loop_step_8`, `loop_off_by_one`, `key_offset_wrong`,
`idle_always_busy`, `returns_key_word` and `key_signed_test` are caught at the default
count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python ui_sounds_busy.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00514fb0` | `ui_sounds_busy` | No argument: 0 while `DAT_008817fc` is clear, else the first of the eight pointers at `0x8817dc` whose `sample_key_get` key (`+0x1c`) is nonzero answers 1, and a walk to the bound answers 0. Called from `d2d_frontend_screen_run` in the front end's `Sleep(0)` wait | not compared: d2d has no DirectSound UI sample list |
