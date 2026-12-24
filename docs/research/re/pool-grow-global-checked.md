# FOG: Checked global-pool realloc wrapper (`FUN_0040b3f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0040b3f0` (58 bytes; cited in
`docs/research/re/exceptions.md` and `docs/research/re/pool-grow-block.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040b3f0` | `pool_grow_global_checked` | 58 bytes (`0x0040b3f0..0x0040b429`), `__fastcall void*(ECX=ptr, EDX=size, file, line, unused)`, `RET 0xc`, two callees (`pool_grow_block` at `0x0040a1f0`, `error_class_report` at `0x00408900`). Calls `pool_grow_block(ECX=0, EDX=ptr, size, file, line)`. If null is returned, calls `error_class_report(2, file, line, 0x006cc837)` (cdecl). Returns the `pool_grow_block` pointer. Verified by `tools/emu/pool_grow_global_checked.py --mutation-check` | not ported |

## `FUN_0040b3f0` (`pool_grow_global_checked`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0040b3f0..0x0040b40e` | `pool_grow_block(ECX=0, EDX=ptr, size, file, line)`; test null | grow block in default global pool |
| `0x0040b410..0x0040b429` | on null: `error_class_report(2, file, line, 0x6cc837)`; return result | report allocation failure and return pointer |

## Verification

```sh
cd tools/emu
.venv/bin/python pool_grow_global_checked.py --exe /path/to/game.exe --mutation-check
```
