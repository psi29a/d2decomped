# UI: Clear UI text list (`FUN_0049e300`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0049e300` (50 bytes; cited in
`docs/research/re/ui-text-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0049e300` | `ui_text_list_clear` | 50 bytes (`0x0049e300..0x0049e331`), no-arg plain `RET`: when `DAT_007bf1a8` is non-null, calls `FUN_0049d370(eax=[ptr])`, frees `ptr` via `FUN_0040b3c0(ecx=ptr, edx=".\UI\text.cpp", 0x68e, 0)`, and clears `DAT_007bf1a8 = 0`. Verified by `tools/emu/ui_text_list_clear.py --mutation-check` | not ported |

## `FUN_0049e300` (`ui_text_list_clear`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0049e300..0x0049e308` | `mov eax, [0x7bf1a8]; test eax, eax; je 0x49e331` | no-op when list head is null |
| `0x0049e309..0x0049e312` | `push esi; mov esi, eax; mov eax, [eax]; call 0x49d370` | free inner text nodes |
| `0x0049e313..0x0049e331` | `push 0; push 0x68e; mov edx, 0x6da13c; mov ecx, esi; call 0x40b3c0; mov [0x7bf1a8], 0; pop esi; ret` | free header block and zero global |

## Verification

```sh
cd tools/emu
.venv/bin/python ui_text_list_clear.py --exe /path/to/game.exe --mutation-check
```
