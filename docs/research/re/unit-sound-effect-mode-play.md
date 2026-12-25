# SOUND: Unit sound-effect with mode dispatcher (`FUN_004ca230`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004ca230` (53 bytes; cited in
`docs/research/re/net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ca230` | `unit_sound_effect_mode_play` | 53 bytes (`0x004ca230..0x004ca264`), fastcall `ECX` unit, `EDX` effect id, 4 stack dwords (`RET 0x10`): returns 0 if `ecx == 0`, `arg1 == 0`, or `arg2 == 0`; otherwise forwards to `FUN_004ca060(ecx, edx, arg0, 0, arg1, arg2, arg3)` and returns its result. Verified by `tools/emu/unit_sound_effect_mode_play.py --mutation-check` | not ported |

## `FUN_004ca230` (`unit_sound_effect_mode_play`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004ca230..0x004ca245` | check `ecx != 0`, `[ebp+0xc] != 0`, `[ebp+0x10] != 0` | guard unit and two required arguments |
| `0x004ca246..0x004ca25d` | push `arg3, arg2, arg1, 0, arg0`; `call 0x4ca060`; `ret 0x10` | forward with zeroed mode-slot argument |
| `0x004ca25e..0x004ca264` | `xor eax, eax; pop esi; pop ebp; ret 0x10` | early-out returning 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_sound_effect_mode_play.py --exe /path/to/game.exe --mutation-check
```

## The sibling without a mode (`FUN_004ca200`)

`FUN_004ca200` (`0x004ca200`, `RET 0xc`) is this dispatcher's pair, the effect without a mode
(net-packets.md line 304). Measured 2026-12-23: it answers zero when `ECX` or the second stack word
is null, otherwise forwards to `FUN_004ca060` with the same `ECX` and `EDX` (both pass straight
through) and the words `(arg0, arg1, 0, 0, arg2)`; the apply's answer becomes its return. Checked by:

```sh
cd tools/emu
.venv/bin/python unit_effect_play.py --exe /path/to/game.exe --mutation-check
```
