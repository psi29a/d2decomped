# CHATDLG: Pointer past NUL terminator (`FUN_00442ae0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00442ae0` (52 bytes; cited in
`docs/research/re/chatdlg.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00442ae0` | `cstr_after_nul` | 52 bytes (`0x00442ae0..0x00442b13`), fastcall `ECX` C-string pointer, plain `RET`: aborts with assert line `0xad` if `ecx == 0`, otherwise scans to the NUL terminator and returns `ptr + strlen(ptr) + 1`. Verified by `tools/emu/cstr_after_nul.py --mutation-check` | not ported |

## `FUN_00442ae0` (`cstr_after_nul`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00442ae0..0x00442b02` | `test ecx, ecx; jne ...` else assert line `0xad` and exit `-1` | non-null string check |
| `0x00442b03..0x00442b0f` | byte loop until `[ecx] == 0` | advance to NUL terminator |
| `0x00442b10..0x00442b13` | `lea eax, [ecx+1]; ret` | return address immediately after NUL |

## Verification

```sh
cd tools/emu
.venv/bin/python cstr_after_nul.py --exe /path/to/game.exe --mutation-check
```
