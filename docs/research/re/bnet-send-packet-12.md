# BNET: the one-byte MCP 0x12 send (`FUN_0044aa50`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited`: `0044aa50` (37 bytes; caller
`FUN_00441b70`, the same chat-dialog flow as [chatdlg.md](chatdlg.md), whose line 107 reads MCP 0x12 as the
realm's message of the day). The sibling sender `FUN_0044aa10` is in
[bnet-send-request-ladder-data.md](bnet-send-request-ladder-data.md); both use `publish_arg_79929c` and
`FUN_006bc8a0` (the MCP send, [mcp-connect.md](mcp-connect.md)'s realm connection at `DAT_00798fb4`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044aa50` | `bnet_send_packet_12` | 37 bytes (`0x0044aa50..0x0044aa76`), plain `RET`; the incoming ECX is pushed once and no instruction reads it. `publish_arg_79929c` takes the top pushed word (the 0): `[0x79929c] = 0`, its `RET 4` leaves the first pushed ECX as filler below, which nothing reads because the epilogue is `MOV ESP, EBP`. Then a stack byte holds `0x12` and `FUN_006bc8a0([0x798fb4], &byte, 1)` sends the one-byte MCP packet; its status is not read here and passes back in `EAX`. Verified by `tools/emu/bnet_send_packet_12.py --mutation-check` | not ported: d2d has no Battle.net client (out of scope for now) |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_send_packet_12.py --exe /path/to/game.exe --mutation-check
```