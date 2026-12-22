# SRC: ComCallback chat message handler type 1 (`FUN_00448540`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00448540` (84 bytes, `SRC/Src/ComCallback.cpp`;
cited in `docs/research/re/comcallback.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00448540` | `comcallback_chat_msg_type1` | 84 bytes (`0x00448540..0x00448593`), `__stdcall int(uint32_t unused, const char *msg)`, `RET 8`, three callees (`FUN_00526e40`, `FUN_00446a90`, `FUN_0043e610`). Allocates and zero-fills a `0x480`-byte (`0x120` dwords) stack buffer, converts `msg` into it via `FUN_00526e40(ECX=buf, EDX=msg, 0x240)`, passes `buf` to `FUN_00446a90(buf)`, then dispatches via `FUN_0043e610(ECX=buf, EDX=1)` and returns `1`. Verified by `tools/emu/comcallback_chat_msg_type1.py --mutation-check` | not ported |

## `FUN_00448540` (`comcallback_chat_msg_type1`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00448540..0x0044855b` | `mov edx, [ebp+0xc]`, `sub esp, 0x480`, `rep stosd` (`0x120` dwords) | read second stack arg and zero-initialize `0x480`-byte stack buffer |
| `0x0044855c..0x00448577` | `FUN_00526e40(ECX=buf, EDX=msg, 0x240)`, `FUN_00446a90(buf)` | convert message string into stack buffer and run post-processing helper |
| `0x00448578..0x00448593` | `FUN_0043e610(ECX=buf, EDX=1)`, `mov eax, 1`, `ret 8` | dispatch formatted message with type `1` and return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python comcallback_chat_msg_type1.py --exe /path/to/game.exe --mutation-check
```
