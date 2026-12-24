# Win32: query module base and size (`FUN_00402a90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00402a90` (70 bytes; cited in `docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00402a90` | `module_get_base_and_size` | 70 bytes (0x00402a90..0x00402ad5), __stdcall bool(out_base, out_size), RET 8. Returns 0 if DAT_0098a680==0; otherwise calls GetModuleInformation(GetCurrentProcess(), DAT_0098a680, &mi, 0xc); if it returns 0, returns 0 leaving both outputs unchanged, otherwise stores lpBaseOfDll and SizeOfImage and returns 1. Verified by tools/emu/module_get_base_and_size.py --mutation-check | not ported |

## `FUN_00402a90` (`module_get_base_and_size`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00402a90..0x00402aa6` | `eax = [0x98a680]; test eax, eax; jz return 0` | bail out when cached HMODULE is null |
| `0x00402aa7..0x00402abd` | `GetModuleInformation(GetCurrentProcess(), eax, &mi, 0xc)` | query 12-byte MODULEINFO |
| `0x00402abe..0x00402ad5` | if `GetModuleInformation` returned 0 return 0 (outputs unchanged); else `*out_base = mi.lpBaseOfDll; *out_size = mi.SizeOfImage; return 1` | write base and size only on success |

## Verification

```sh
cd tools/emu
.venv/bin/python module_get_base_and_size.py --exe /path/to/game.exe --mutation-check
```
