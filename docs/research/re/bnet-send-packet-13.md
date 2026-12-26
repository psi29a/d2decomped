# BNET: the one-byte MCP 0x13 send (`FUN_0044aa80`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited`: `0044aa80` (37 bytes; callers `FUN_0043f850`, the
CANCEL path [chatdlg.md](chatdlg.md) line 288 reads, and `FUN_00441b70`). It is the body-for-body sibling of
[the 0x12 send](bnet-send-packet-12.md) with opcode 0x13 — CANCELGAMECREATE per
[docs/design/battlenet.md](../../design/battlenet.md)'s table.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044aa80` | `bnet_send_packet_13` | 37 bytes (`0x0044aa80..0x0044aaa6`), plain `RET`; the incoming ECX is pushed once and no instruction reads it. `publish_arg_79929c` takes the top pushed word (the 0): `[0x79929c] = 0`, its `RET 4` leaves the first pushed ECX as filler below, which nothing reads because the epilogue is `MOV ESP, EBP`. Then a stack byte holds `0x13` and `FUN_006bc8a0([0x798fb4], &byte, 1)` sends the one-byte MCP packet; its status is not read here and passes back in `EAX`. Verified by `tools/emu/bnet_send_packet_13.py --mutation-check` | not ported: d2d has no Battle.net client (out of scope for now) |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_send_packet_13.py --exe /path/to/game.exe --mutation-check
```