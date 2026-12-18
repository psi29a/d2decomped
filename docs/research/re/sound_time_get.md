# FUN_004cab30 — `sound_time_get`

The unit comes in EAX and the body is a plain `RET` with no stack argument.
Measured 2026-12-16 over `0x4cab30..0x4cab56` (39 bytes): a null unit is fatal
on message id `0xcbb`, otherwise the dword at unit `+0x7c` comes back in EAX,
which structs.tsv:352 names `sound_time` ("its last sound"). collision.md:2562
reads this cluster of unit sound-timer accessors — the getters take EAX as the
implicit unit pointer — `FUN_004cab60` is the setter of the same `+0x7c` word
and `FUN_004cab90` the getter of `+0x80` (`neutral_time`).

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4cab30..0x4cab32 | `TEST EAX,EAX` / `JNZ 0x004cab53` | the null-unit check on EAX |
| 0x4cab34..0x4cab4e | `PUSH 0xcbb` / `CALL 0x00408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL 0x00408a60` / `ADD ESP,0xc` / `PUSH -0x1` / `CALL 0x00681e09` | the internal-error path: `FUN_00408090` answers `[ESP]`, the return address `0x4cab3e`, so the diagnostic reads (text `0x6cc837`, site `0x4cab3e`, line `0xcbb`) and the process exits -1 (runtime-support.md, "The internal-error path") |
| 0x4cab53..0x4cab56 | `MOV EAX,dword ptr [EAX + 0x7c]` / `RET` | the `sound_time` dword in EAX |

## The caller

| Caller | Call site |
|---|---|
| `FUN_004cb460` (the ambient-sound sequencer, the Neutral loop of unit-sounds.md:497) | `0x4cb621` |

At the call site the sequencer has passed the unit's playing-sounds check
(`FUN_004ca900` answered 0) and the tick window (`tick − [0x7c88b8] ≥
[0x7c88c0]`); it then requires `tick − sound_time ≥ [record + 0x6c]` before
the sound goes, and repeats the same cooldown shape against `neutral_time`
from `FUN_004cab90` at 0x4cb630. `XrefsTo 0x4cab30` on 2026-12-16 lists the
one site above.

## The oracle

`tools/emu/sound_time_get.py` hands the entry a unit block of a word pattern
with the case's word written over `+0x7c` and runs the real diagnostic and
exit behind hooks. It checks the returned dword, that the block keeps its
pattern (the getter writes nothing), the EAX and the ESP the plain `RET`
settles on; the null case checks the diagnostic's text, site and line and the
exit code. The mutants `null_check_dropped`, `line_wrong`, `site_wrong`,
`exit_code_zero`, `field_offset_wrong` and `value_dropped` are caught at the
default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python sound_time_get.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cab30` | `sound_time_get` | The unit in EAX, plain `RET`: a null unit is fatal on message id `0xcbb` with site `0x4cab3e`, otherwise the dword at unit `+0x7c` (`sound_time`) comes back in EAX. One call site, `FUN_004cb460` at 0x4cb621 | not compared: d2d keeps the field on its own unit object (units.hpp:225) |