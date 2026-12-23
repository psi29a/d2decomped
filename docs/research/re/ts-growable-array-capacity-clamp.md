# Storm: Growable array capacity clamp (`FUN_0044df30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044df30` (57 bytes; cited in
`docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044df30` | `ts_growable_array_capacity_clamp` | 57 bytes (`0x0044df30..0x0044df68`), thiscall (`ECX` array, stack `requested`), `RET 4`, leaf function. When `requested >= 0x15` (unsigned), stores `0x15` at `[ECX + 0xc]` and returns `0x15`. Otherwise clears low set bits until the highest power of two `<= requested` remains, clamping `0` up to `1`, and returns it without modifying `[ECX + 0xc]`. Verified by `tools/emu/ts_growable_array_capacity_clamp.py --mutation-check` | not ported |

## `FUN_0044df30` (`ts_growable_array_capacity_clamp`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044df30..0x0044df3a` | `cmp eax, 0x15; jae 0x44df59` | unsigned threshold check at 21 |
| `0x0044df3b..0x0044df58` | `while (x & (x - 1)) x &= x - 1`; clamp `< 1` to `1` | floor to power of two with minimum 1 |
| `0x0044df59..0x0044df68` | `mov dword ptr [ecx + 0xc], 0x15; mov eax, 0x15; ret 4` | cap at `0x15` and store into array `+0xc` |

## Verification

```sh
cd tools/emu
.venv/bin/python ts_growable_array_capacity_clamp.py --exe /path/to/game.exe --mutation-check
```
