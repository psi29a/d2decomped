# Packet 0x7d handler (`FUN_0045e930`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045e930` (49 bytes; cited in `docs/research/re/net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045e930` | `pkt7d_handler` | 49 bytes (`0x0045e930..0x0045e960`), `__fastcall` (`ECX` = packet pointer), plain `RET`, one callee (`FUN_004c2270`). Copies 18 bytes (`[ECX+0..17]`) into a stack buffer (`[EBP-0x14..EBP-0x03]`), calls `FUN_004c2270(ECX=&copy)`, and returns `EAX`. Verified by `tools/emu/pkt7d_handler.py --mutation-check` | not ported |

## `FUN_0045e930` (`pkt7d_handler`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045e930..0x0045e957` | `sub esp, 0x14`; copy 4 dwords + 1 word from `[ECX+0..17]` to `[ebp-0x14..ebp-3]` | copy 18-byte packet to stack |
| `0x0045e958..0x0045e960` | `call 0x4c2270` with `ECX = &copy`; epilogue `ret` | forward copy to `FUN_004c2270` |

## Verification

```sh
cd tools/emu
.venv/bin/python pkt7d_handler.py --exe /path/to/game.exe --mutation-check
```
