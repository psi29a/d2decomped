# UI: Split UTF-16 string at first newline (`FUN_004a7660`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004a7660` (84 bytes; cited in
`tools/emu/_hire_probe.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004a7660` | `wide_split_first_line` | 84 bytes (`0x004a7660..0x004a76b3`), fastcall `ECX` UTF-16 string, `EDX` `out_next`: clears `*out_next = 0`, calls `wide_length` (`FUN_00526800`), scans for `0x000a` (`\n`) before NUL; if found, replaces it with `0`, and if `index < wide_length`, stores `str + (index + 1) * 2` in `*out_next` and returns 1, else 0. Verified by `tools/emu/wide_split_first_line.py --mutation-check` | not ported |

## `FUN_004a7660` (`wide_split_first_line`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004a7660..0x004a7673` | `mov [ebx], 0; call 0x526800` | clear out-pointer and get length |
| `0x004a7674..0x004a769b` | scan UTF-16 units for `0x000a` or NUL | return 0 if no LF found |
| `0x004a769c..0x004a76b3` | zero `[edi+edx*2]`; if `edx < eax`, `*ebx = esi + 2`, return 1 | split in place and return remainder |

## Verification

```sh
cd tools/emu
.venv/bin/python wide_split_first_line.py --exe /path/to/game.exe --mutation-check
```
