# Credits end appender (`FUN_00430c80`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00430c80` (71 bytes `0x00430c80..0x00430cc6`, manifest size 63; cited in `docs/research/re/frontend-mainmenus.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00430c80` | `credits_append_end` | 71 bytes (`0x00430c80..0x00430cc6`), no args, plain `RET`. Appends 50 empty strings (`""` at `0x6cc837`) and `"The End"` (`0x6d41dc`) to `DAT_00779964` via `textlist_add_narrow` (`FUN_004fcf80`), calls `FUN_004fb950(DAT_00779964)`, and stores `EAX` in `DAT_0077996c`. Verified by `tools/emu/credits_append_end.py --mutation-check` | not ported |

## `FUN_00430c80` (`credits_append_end`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00430c80..0x00430ca4` | `esi = 0x32`; loop `textlist_add_narrow([0x779964], "")` | append 50 blank lines |
| `0x00430ca5..0x00430cb4` | `textlist_add_narrow([0x779964], "The End")` | append closing line |
| `0x00430cb5..0x00430cc6` | `FUN_004fb950([0x779964])`; `mov [0x77996c], eax; ret` | finalize text list and store metric |

## Verification

```sh
cd tools/emu
.venv/bin/python credits_append_end.py --exe /path/to/game.exe --mutation-check
```
