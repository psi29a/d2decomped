# FUN_004cabc0 — `neutral_time_set`

The unit comes in EAX, one stack word follows, and `RET 0x4` pops it. Measured
2026-12-14 over `0x4cabc0..0x4cabf3` (51 bytes): a null unit is fatal on message
id `0xcdc`, otherwise the word lands at unit `+0x80`, which structs.tsv:345 names
`neutral_time` ("its last Neutral"). collision.md:2518 reads this cluster of unit
sound-timer accessors — the getters take EAX as the implicit unit pointer — and
`FUN_004cab90` is the getter of the same word.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4cabc0..0x4cabc5 | `PUSH EBP` / `MOV EBP,ESP` / `TEST EAX,EAX` / `JNZ 0x004cabe6` | the frame, then the null-unit check on EAX |
| 0x4cabc7..0x4cabe1 | `PUSH 0xcdc` / `CALL 0x00408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL 0x00408a60` / `ADD ESP,0xc` / `PUSH -0x1` / `CALL 0x00681e09` | the internal-error path: `FUN_00408090` answers `[ESP]`, the return address `0x4cabd1`, so the diagnostic reads (text `0x6cc837`, site `0x4cabd1`, line `0xcdc`) and the process exits -1 |
| 0x4cabe6..0x4cabe9 | `MOV ECX,[EBP + 0x8]` / `MOV dword ptr [EAX + 0x80],ECX` | the stack word into `neutral_time`; EAX keeps the unit |
| 0x4cabef..0x4cabf0 | `POP EBP` / `RET 0x4` | the caller's argument is popped by the callee |

## The callers

| Caller | Call site |
|---|---|
| `FUN_004cb460` (the ambient-sound sequencer, collision.md:2549) | `0x4cb4bf` and `0x4cb680`; unit-sounds.md:528 reads the first as the Gibdet's once-per-visit mark — `+0x80` still 0, the sound plays, then the game frame goes in |
| `FUN_004cc380` | `0x4cc3d3`, after `PUSH EDI` where EDI is `FUN_0044db00`'s frame |

`XrefsTo 0x4cabc0` on 2026-12-14 lists those three sites.

## The oracle

`tools/emu/neutral_time_set.py` hands the entry a unit block of a word pattern and
runs the real diagnostic and exit behind hooks. It checks the stored word, that the
rest of the block keeps its pattern, the EAX the `RET` leaves and the ESP the
`RET 0x4` settles on; the null case checks the diagnostic's text, site and line and
the exit code. The mutants `null_check_dropped`, `line_wrong`, `site_wrong`,
`exit_code_zero`, `field_offset_wrong` and `store_dropped` are caught at the default
count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python neutral_time_set.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cabc0` | `neutral_time_set` | The unit in EAX, one stack word, `RET 0x4`: a null unit is fatal on message id `0xcdc` with site `0x4cabd1`, otherwise the word goes to unit `+0x80` (`neutral_time`). Three call sites in `FUN_004cb460` and `FUN_004cc380` | not compared: d2d tracks the mark in its own object-sound state |
