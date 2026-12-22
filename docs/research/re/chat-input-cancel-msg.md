# SRC: chat input cancel and message dispatch — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047ad10` (67 bytes; cited in `chat-commands.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047ad10` | `chat_input_cancel_msg` | 67 bytes (`0x0047ad10..0x0047ad52`), stdcall `RET 4`, one callee (`FUN_00420290`). Clears `u16 [0x7bc850]` and `u16 [0x7bb5f8]`, sets `[0x7bb5ec] = -2` (`0xfffffffe`), clears `u8 [0x7bb5e0]` only when `[0x7bb5dc] == 6`, sets `[msg+0x18] = 1` and `[msg+0x1c] = 0`, calls `FUN_00420290(msg)` and returns its `EAX`. Verified by `tools/emu/chat_input_cancel_msg.py --mutation-check` | not ported |

## `FUN_0047ad10` (`chat_input_cancel_msg`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047ad10..0x0047ad3b` | `CMP [0x7bb5dc],6` / `MOV [0x7bc850],CX` / `MOV [0x7bb5f8],CX` / `MOV [0x7bb5ec],-2` / `JNE` / `MOV [0x7bb5e0],CL` | reset chat input globals and clear flag byte when mode is 6 |
| `0x0047ad3c..0x0047ad52` | `MOV [EAX+0x18],1` / `MOV [EAX+0x1c],ECX` / `CALL 0x420290` / `RET 4` | mark message handled with result 0 and forward to `FUN_00420290` |

## Verification

```sh
cd tools/emu
.venv/bin/python chat_input_cancel_msg.py --exe /path/to/game.exe --mutation-check
```
