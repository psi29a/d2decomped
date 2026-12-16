# FUN_004cac30 — `step_time_set`

The unit comes in EAX, one stack word follows, and `RET 0x4` pops it. Measured
2026-12-16 over `0x4cac30..0x4cac60` (51 bytes): a null unit is fatal on message
id `0xcf2`, otherwise the word lands at unit `+0x84`, the `step_time` word of
collision.md:2567's sound-timer cluster — structs.tsv has no row for it yet, and
no getter of it is named either. collision.md:2562 reads the family: the
getters/setters take EAX as the implicit unit pointer, and the neighbouring
words are `+0x7c` (`sound_time`, setter `FUN_004cab60`) and `+0x80`
(`neutral_time`, setter `FUN_004cabc0`, neutral_time_set.md).

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4cac30..0x4cac35 | `PUSH EBP` / `MOV EBP,ESP` / `TEST EAX,EAX` / `JNZ 0x004cac56` | the frame, then the null-unit check on EAX |
| 0x4cac37..0x4cac51 | `PUSH 0xcf2` / `CALL 0x00408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL 0x00408a60` / `ADD ESP,0xc` / `PUSH -0x1` / `CALL 0x00681e09` | the internal-error path: `FUN_00408090` answers `[ESP]`, the return address `0x4cac41`, so the diagnostic reads (text `0x6cc837`, site `0x4cac41`, line `0xcf2`) and the process exits -1 |
| 0x4cac56..0x4cac59 | `MOV ECX,[EBP + 0x8]` / `MOV dword ptr [EAX + 0x84],ECX` | the stack word into `step_time`; EAX keeps the unit |
| 0x4cac5f..0x4cac60 | `POP EBP` / `RET 0x4` | the caller's argument is popped by the callee |

## The caller

| Caller | Call site |
|---|---|
| `FUN_004caf60` | `0x4cb15e`; collision.md:1532 lists it beside `FUN_004cb460` among the verified sound callers |

`XrefsTo 0x4cac30` on 2026-12-16 lists that one site.

## The oracle

`tools/emu/step_time_set.py` hands the entry a unit block of a word pattern and
runs the real diagnostic and exit behind hooks. It checks the stored word, that the
rest of the block keeps its pattern, the EAX the `RET` leaves and the ESP the
`RET 0x4` settles on; the null case checks the diagnostic's text, site and line and
the exit code. The mutants `null_check_dropped`, `line_wrong`, `site_wrong`,
`exit_code_zero`, `field_offset_wrong` (the `neutral_time` word at `+0x80`) and
`store_dropped` are caught at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python step_time_set.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cac30` | `step_time_set` | The unit in EAX, one stack word, `RET 0x4`: a null unit is fatal on message id `0xcf2` with site `0x4cac41`, otherwise the word goes to unit `+0x84` (`step_time`). One call site in `FUN_004caf60` | not compared: d2d tracks the mark in its own object-sound state |
