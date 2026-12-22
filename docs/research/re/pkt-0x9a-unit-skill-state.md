# NET: S->C packet 0x9a handler (`FUN_0045dec0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045dec0` (52 bytes; cited in `docs/research/re/net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045dec0` | `pkt_0x9a_unit_skill_state` | 52 bytes (`0x0045dec0..0x0045def3`), `__thiscall void(ECX=pkt)`, `RET`. Calls `unit = client_unit_find(u32 [pkt+2], u8 [pkt+1])`; if non-null, calls `FUN_004ca230(ECX=unit, EDX=u16 [pkt+6], u8 [pkt+0xa], u16 [pkt+0xb], u16 [pkt+0xd], u16 [pkt+0xf])` (`RET 0x10`). Verified by `tools/emu/pkt_0x9a_unit_skill_state.py --mutation-check` | not ported |

## `FUN_0045dec0` (`pkt_0x9a_unit_skill_state`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045dec0..0x0045ded2` | `client_unit_find(u32 [pkt+2], u8 [pkt+1])`; return if null | resolve unit by packet type and id |
| `0x0045ded3..0x0045def3` | `FUN_004ca230(unit, u16 [pkt+6], u8 [pkt+0xa], u16 [pkt+0xb], u16 [pkt+0xd], u16 [pkt+0xf])` | forward unpacked fields to `FUN_004ca230` |

## Verification

```sh
cd tools/emu
.venv/bin/python pkt_0x9a_unit_skill_state.py --exe /path/to/game.exe --mutation-check
```
