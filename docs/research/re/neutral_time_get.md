# FUN_004cab90 — `neutral_time_get`

The unit comes in EAX and a plain `RET` pops nothing. Measured 2026-12-16 over
`0x4cab90..0x4cabb9` (42 bytes): a null unit is fatal on message id `0xcd1`,
otherwise the dword at unit `+0x80` comes back in EAX, which structs.tsv:345
names `neutral_time` ("its last Neutral"). collision.md:2562 reads this cluster
of unit sound-timer accessors — the getters take EAX as the implicit unit
pointer — and `FUN_004cabc0` (`neutral_time_set`) is the setter of the same
word.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4cab90..0x4cab92 | `TEST EAX,EAX` / `JNZ 0x004cabb3` | the null-unit check on EAX |
| 0x4cab94..0x4caba8 | `PUSH 0xcd1` / `CALL 0x00408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL 0x00408a60` / `ADD ESP,0xc` / `PUSH -0x1` / `CALL 0x00681e09` | the internal-error path: `FUN_00408090` answers `[ESP]`, the return address `0x4cab9e`, so the diagnostic reads (text `0x6cc837`, site `0x4cab9e`, line `0xcd1`) and the process exits -1 |
| 0x4cabb3..0x4cabb9 | `MOV EAX,[EAX + 0x80]` / `RET` | `neutral_time` into EAX, plain return |

## The callers

| Caller | Call site |
|---|---|
| `FUN_004cb460` (the ambient-sound sequencer, collision.md:2549) | `0x4cb48e` and `0x4cb630`; collision.md reads the sequencer's `iVar4 = FUN_004cab90(), iVar4 == 0` |
| `FUN_004cc380` | `0x4cc3b5` |

`XrefsTo 0x4cab90` on 2026-12-16 lists those three sites in the two callers.

## The oracle

`tools/emu/neutral_time_get.py` hands the entry a unit block of a word pattern
and runs the real diagnostic and exit behind hooks. It checks the returned
dword, that the block keeps its pattern, the EAX the plain `RET` leaves and the
ESP it settles on; the null case checks the diagnostic's text, site and line and
the exit code. The mutants `null_check_dropped`, `line_wrong`, `site_wrong`,
`exit_code_zero`, `field_offset_wrong` and `value_dropped` are caught at the
default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python neutral_time_get.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cab90` | `neutral_time_get` | The unit in EAX, plain `RET`: a null unit is fatal on message id `0xcd1` with site `0x4cab9e`, otherwise the dword at unit `+0x80` (`neutral_time`) comes back in EAX. Three call sites in `FUN_004cb460` and `FUN_004cc380` | not compared: d2d tracks the mark in its own object-sound state |
