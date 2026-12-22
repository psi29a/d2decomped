# Battle.net MCP: Send CHARUPGRADE (0x18) (`FUN_0044a810`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0044a810` (83 bytes; cited in docs/design/battlenet.md, docs/research/re/names.tsv).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044a810` | `bnet_char_upgrade_send` | 83 bytes (0x0044a810..0x0044a862), fastcall ECX char_name, plain RET: calls publish_arg_79929c(0), writes opcode 0x18 at buf[0], copies char_name into buf[1] (max 0x400) via FUN_004135d0, measures length via FUN_00413750, and sends len+2 bytes over [0x798fb4] via FUN_006bc8a0. Verified by `tools/emu/bnet_char_upgrade_send.py --mutation-check` | not ported |

## `FUN_0044a810` (`bnet_char_upgrade_send`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044a810..0x0044a822` | `sub esp, 0x404; call publish_arg_79929c(0)` | allocate packet buffer and clear arg |
| `0x0044a823..0x0044a83b` | `buf[0]=0x18; call 0x4135d0(&buf[1], name, 0x400)` | write CHARUPGRADE opcode and name |
| `0x0044a83c..0x0044a862` | `len=0x413750(&buf[1]); call 0x6bc8a0([0x798fb4], buf, len+2)` | send MCP packet |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_char_upgrade_send.py --exe /path/to/game.exe --mutation-check
```
