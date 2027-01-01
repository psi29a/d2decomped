# D2Win: Add table of message handlers (`FUN_00506da0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00506da0` (82 bytes; cited in docs/research/re/d2win-messages.md, docs/research/re/net-join.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00506da0` | `d2win_msg_handlers_add` | 82 bytes (0x00506da0..0x00506df1), fastcall ECX owner, EDX table, stack count (RET 4): asserts line 0x4d when owner==0; loops count times over 12-byte entries calling FUN_00506c40 (`d2win_msg_handler_add`, d2win-msg-handler-add.md) with ecx=owner, edx=entry[0], entry[1], entry[2]. Verified by `tools/emu/d2win_msg_handlers_add.py --mutation-check` | not ported |

## `FUN_00506da0` (`d2win_msg_handlers_add`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00506da0..0x00506dc6` | `test ebx, ebx; jne ...; assert(0x4d); exit(-1)` | assert non-null owner |
| `0x00506dc7..0x00506deb` | `loop count times: call 0x506c40(owner, e[0], e[1], e[2])` | register each handler |
| `0x00506dec..0x00506df1` | `pop ...; ret 4` | return |

## Verification

```sh
cd tools/emu
.venv/bin/python d2win_msg_handlers_add.py --exe /path/to/game.exe --mutation-check
```
