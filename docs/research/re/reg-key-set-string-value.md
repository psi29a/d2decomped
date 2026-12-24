# ATL/Registry: Write string registry value (`FUN_006b1b20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b1b20` (61 bytes; cited in
`docs/research/re/frontier-ring.md`, `docs/research/re/names.tsv`, and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b1b20` | `reg_key_set_string_value` | 61 bytes (`0x006b1b20..0x006b1b5c`), `__thiscall LONG(ECX=key_obj, value_name, value_str, reg_type)`, `RET 0xc`, one internal callee (`throw_hresult`) and two Win32 IAT calls (`KERNEL32!lstrlenA`, `ADVAPI32!RegSetValueExA`). Throws `E_FAIL` (`0x80004005`) via `throw_hresult` when `value_str` is null; otherwise computes `lstrlenA(value_str) + 1` and calls `RegSetValueExA([key_obj], value_name, 0, reg_type, value_str, len + 1)`, returning its status. Verified by `tools/emu/reg_key_set_string_value.py --mutation-check` | not ported |

## `FUN_006b1b20` (`reg_key_set_string_value`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b1b20..0x006b1b37` | `test esi, esi; jne +0xa; throw_hresult(0x80004005)` | reject null string pointer with E_FAIL |
| `0x006b1b38..0x006b1b46` | `lstrlenA(value_str); add eax, 1` | include trailing NUL in byte count |
| `0x006b1b47..0x006b1b5c` | `RegSetValueExA([edi], value_name, 0, reg_type, value_str, len+1)` | write registry value and return status |

## Verification

```sh
cd tools/emu
.venv/bin/python reg_key_set_string_value.py --exe /path/to/game.exe --mutation-check
```
