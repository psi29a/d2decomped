# Chat: convert UTF-8 string and post with default colour (`FUN_00448150`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00448150` (81 bytes; cited in
`docs/research/re/stubs.md` and `docs/research/re/tbl-strings.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00448150` | `chat_format_tbl_and_post_default` | 81 bytes (`0x00448150..0x004481a0`), `int __stdcall(uint32_t unused, const char *utf8_ptr)`, `RET 8`. Zero-initializes a `0x480`-byte stack wide-string buffer, converts the NUL-terminated UTF-8 string at `utf8_ptr` (stack arg 1, `[ebp+0xc]`) to 16-bit units via `FUN_00526e40(buf, utf8_ptr, 0x240)`, formats via `FUN_00446a90(buf)`, posts to chat with colour `0` via `FUN_0043e610(buf, 0)`, and returns `1`. Verified by `tools/emu/chat_format_tbl_and_post_default.py --mutation-check` | not ported |

## `FUN_00448150` (`chat_format_tbl_and_post_default`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00448150..0x0044816b` | load `edx = [ebp+0xc]` (`utf8_ptr`); zero `0x480`-byte stack buffer | prepare stack buffer and text pointer |
| `0x0044816c..0x00448187` | `call 0x526e40(buf, edx, 0x240); call 0x446a90(buf)` | convert UTF-8 to 16-bit units and format |
| `0x00448188..0x004481a0` | `xor edx, edx; call 0x43e610(buf, 0); mov eax, 1; ret 8` | post with colour 0 and return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python chat_format_tbl_and_post_default.py --exe /path/to/game.exe --mutation-check
```
