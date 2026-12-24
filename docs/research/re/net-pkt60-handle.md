# Net packets: S->C packet `0x60` handler (`FUN_0045e610`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045e610` (77 bytes; cited in
`docs/research/re/net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045e610` | `net_pkt60_handle` | 77 bytes (`0x0045e610..0x0045e65c`), `__thiscall(ECX=pkt)`, `RET`. Copies 7 bytes (`dword`, `word`, `byte`) from `pkt` into a stack buffer, calls `FUN_00463de0()` to verify a player exists (fatal line `0xd21` and `exit(-1)` if zero), and dispatches `FUN_004bdf30(&local_pkt)`. Verified by `tools/emu/net_pkt60_handle.py --mutation-check` | not ported |

## `FUN_0045e610` (`net_pkt60_handle`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045e610..0x0045e628` | copy `pkt[0..6]` to `[ebp-8..ebp-2]` | stage 7-byte packet locally |
| `0x0045e629..0x0045e650` | `if !FUN_00463de0(): fatal(0xd21); exit(-1)` | assert active player exists |
| `0x0045e651..0x0045e65c` | `FUN_004bdf30(ECX=&local_pkt); ret` | dispatch staged packet |

## Verification

```sh
cd tools/emu
.venv/bin/python net_pkt60_handle.py --exe /path/to/game.exe --mutation-check
```
