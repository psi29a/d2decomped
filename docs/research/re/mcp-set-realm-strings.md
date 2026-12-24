# SRC: MCP 0x0E flag and realm string store — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00449d10` (62 bytes; cited in `mcp-connect.md` as the
0x0E message setter called from `0x44aee3`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00449d10` | `mcp_set_realm_strings` | 62 bytes (`0x00449d10..0x00449d4d`), stdcall `RET 0xc`, no calls. Copies the NUL-terminated string at `[EBP+0xc]` into `0x00799294`, copies the NUL-terminated string at `[EBP+0x10]` into `0x00798f60`, and stores `[EBP+0x8]` into `DAT_00798f58` (leaving that dword in `EAX`). Verified by `tools/emu/mcp_set_realm_strings.py --mutation-check` | not ported |

## `FUN_00449d10` (`mcp_set_realm_strings`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00449d10..0x00449d2b` | `PUSH EBP` / `MOV EBP,ESP` / `MOV EAX,[EBP+0xc]` / `MOV EDX,0x799294` / byte copy loop to NUL | copy first string including NUL into `0x00799294` |
| `0x00449d2c..0x00449d41` | `MOV EAX,[EBP+0x10]` / `MOV EDX,0x798f60` / byte copy loop to NUL | copy second string including NUL into `0x00798f60` |
| `0x00449d42..0x00449d4d` | `MOV EAX,[EBP+0x8]` / `MOV [0x798f58],EAX` / `POP EBP` / `RET 0xc` | store flag dword into `DAT_00798f58`, leave in `EAX`, clean 3 stack words |

## Verification

```sh
cd tools/emu
.venv/bin/python mcp_set_realm_strings.py --exe /path/to/game.exe --mutation-check
```
