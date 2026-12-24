# NET: Read stored MCP realm strings and flag (`FUN_00449cd0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00449cd0` (59 bytes; cited in
`docs/research/re/mcp-connect.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00449cd0` | `mcp_realm_strings_get` | 59 bytes (`0x00449cd0..0x00449d0a`), `__stdcall u32(dst1, dst2)`, `RET 8`, leaf function. Copies NUL-terminated C strings from `0x00799294` into `dst1` and from `0x00798f60` into `dst2` (counterpart of `FUN_00449d10`), then returns `DAT_00798f58`. Verified by `tools/emu/mcp_realm_strings_get.py --mutation-check` | not ported |

## `FUN_00449cd0` (`mcp_realm_strings_get`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00449cd0..0x00449ceb` | byte copy loop `0x00799294` -> `[ebp+8]` until NUL | copy first realm string into `dst1` |
| `0x00449cec..0x00449d01` | byte copy loop `0x00798f60` -> `[ebp+0xc]` until NUL | copy second realm string into `dst2` |
| `0x00449d02..0x00449d0a` | `mov eax, [0x798f58]; pop ebp; ret 8` | return stored MCP flag |

## Verification

```sh
cd tools/emu
.venv/bin/python mcp_realm_strings_get.py --exe /path/to/game.exe --mutation-check
```
