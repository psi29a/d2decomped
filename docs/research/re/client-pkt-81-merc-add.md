# CLIENT: S->C packet 0x81 merc-add dispatch (`FUN_0045e890`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045e890` (54 bytes; cited in
`docs/research/re/net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045e890` | `client_pkt_81_merc_add` | 54 bytes (`0x0045e890..0x0045e8c5`), `__thiscall(ECX=pkt)`, bare `RET`. Packs a 12-byte stack struct `{u32 [pkt+0xc], u32 [pkt+0x10], 0}` and calls `FUN_00478bb0` (`RET 0xc`) with `ECX = u32 [pkt+8]`, `EDX = u32 [pkt+4]`, and stack args `(u8 [pkt+1], u16 [pkt+2], &local)`, returning its `EAX`. Verified by `tools/emu/client_pkt_81_merc_add.py --mutation-check` | not ported |

## `FUN_0045e890` (`client_pkt_81_merc_add`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045e890..0x0045e8a9` | copy `[ecx+0xc]`, `[ecx+0x10]` into `[ebp-0xc..-8]` | build stack payload struct |
| `0x0045e8aa..0x0045e8c5` | `FUN_00478bb0(ECX=[pkt+8], EDX=[pkt+4], u8[pkt+1], u16[pkt+2], &local); ret` | zero struct pad and dispatch |

## Verification

```sh
cd tools/emu
.venv/bin/python client_pkt_81_merc_add.py --exe /path/to/game.exe --mutation-check
```
