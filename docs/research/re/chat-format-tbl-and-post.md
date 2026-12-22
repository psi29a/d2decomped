# Chat: convert UTF-8 string and post with colour (`FUN_00447ab0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00447ab0` (79 bytes; cited in
`docs/research/re/chatdlg.md`, `docs/research/re/comcallback.md`, and
`docs/research/re/tbl-strings.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00447ab0` | `chat_format_tbl_and_post` | 79 bytes (`0x00447ab0..0x00447afe`), custom `int(EDX=utf8_ptr, stack0=colour)`, `RET 4`. Zero-initializes a `0x480`-byte stack wide-string buffer (`0x120` dwords), converts the NUL-terminated UTF-8 string at `EDX` to 16-bit units via `FUN_00526e40(ECX=buf, EDX=utf8_ptr, stack0=0x240)`, formats via `FUN_00446a90(buf)`, posts to chat via `FUN_0043e610(ECX=buf, EDX=colour)`, and returns `1`. Verified by `tools/emu/chat_format_tbl_and_post.py --mutation-check` | not ported |

## `FUN_00447ab0` (`chat_format_tbl_and_post`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00447ab0..0x00447ac8` | `sub esp, 0x480; xor eax, eax; mov ecx, 0x120; rep stosd` | allocate and zero `0x480`-byte stack buffer |
| `0x00447ac9..0x00447ad8` | `push 0x240; lea ecx, [ebp-0x480]; call 0x526e40` | convert NUL-terminated UTF-8 at `EDX` to 16-bit units in buffer |
| `0x00447ad9..0x00447ae4` | `lea eax, [ebp-0x480]; push eax; call 0x446a90` | format/post-process buffer |
| `0x00447ae5..0x00447afe` | `mov edx, [ebp+8]; lea ecx, [ebp-0x480]; call 0x43e610; mov eax, 1; ret 4` | post to chat with `colour`, return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python chat_format_tbl_and_post.py --exe /path/to/game.exe --mutation-check
```
