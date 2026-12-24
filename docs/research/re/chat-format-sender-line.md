# Battle.net Chat: Format `<%s> ` sender prefix (`FUN_004481b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004481b0` (55 bytes; cited in
`docs/research/re/comcallback.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004481b0` | `chat_format_sender_line` | 55 bytes (`0x004481b0..0x004481e6`), custom convention (`EAX` sender name, `ESI` text colour passed through, stack `line_ptr` and `name_colour`), `RET 8`, two callees (`FUN_006823fd` cdecl `sprintf`, `FUN_00447b00`). Formats `"<%s> "` (`0x006d5834`) into a 0x100-byte stack buffer, then calls `FUN_00447b00(EDX=buf, ESI=text_colour, line_ptr, name_colour)` and returns its `EAX`. Verified by `tools/emu/chat_format_sender_line.py --mutation-check` | not ported |

## `FUN_004481b0` (`chat_format_sender_line`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004481b0..0x004481b8` | `push ebp; mov ebp, esp; sub esp, 0x100` | allocate 256-byte local prefix buffer `[ebp - 0x100]` |
| `0x004481b9..0x004481d3` | `sprintf(buf, "<%s> ", eax); add esp, 0xc` | format sender name prefix using `0x006d5834` |
| `0x004481d4..0x004481e6` | `FUN_00447b00(edx=buf, esi, [ebp+8], [ebp+0xc]); ret 8` | emit formatted prefix and line; preserve `EAX` return |

## Verification

```sh
cd tools/emu
.venv/bin/python chat_format_sender_line.py --exe /path/to/game.exe --mutation-check
```
