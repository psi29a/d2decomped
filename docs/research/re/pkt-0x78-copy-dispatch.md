# NET: S->C packet 0x78 copy and dispatch (`FUN_0045e810`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045e810` (53 bytes; cited in `docs/research/re/net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045e810` | `pkt_0x78_copy_dispatch` | 53 bytes (`0x0045e810..0x0045e844`), `__thiscall int(ECX=pkt)`, `RET`. Copies 21 bytes (`5 dwords + 1 byte`) from `pkt` to a stack buffer `[ebp-0x18..ebp-4]`, calls `FUN_004b9010(ECX=stack_buf)`, and returns its `EAX`. Verified by `tools/emu/pkt_0x78_copy_dispatch.py --mutation-check` | not ported |

## `FUN_0045e810` (`pkt_0x78_copy_dispatch`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045e810..0x0045e83b` | copy 5 dwords (`+0..+0x10`) and 1 byte (`+0x14`) into `[ebp-0x18]` | copy 21-byte packet 0x78 to local stack |
| `0x0045e83c..0x0045e844` | `call FUN_004b9010` with `ECX = &local` and return | dispatch stack copy to `FUN_004b9010` |

## Verification

```sh
cd tools/emu
.venv/bin/python pkt_0x78_copy_dispatch.py --exe /path/to/game.exe --mutation-check
```
