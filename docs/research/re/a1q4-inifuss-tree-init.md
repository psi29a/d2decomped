# QUESTS: Act 1 Quest 4 Inifuss tree InitFn 9 — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00593fc0` (83 bytes, `QUESTS/QUESTS/?`; cited in
`preset-specials.md` and `quests-act1.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00593fc0` | `a1q4_inifuss_tree_init` | 83 bytes (`0x00593fc0..0x00594012`), fastcall (`ECX=init_ctx`), plain `RET`, two callees (`FUN_00543640`, `FUN_00624690`). Queries `quest = FUN_00543640([ctx+0], 4)`. When `quest` is non-null, sets `byte [qdata+0x47] = 1` (`qdata = [quest+0x18]`), sets `dword [qdata+0x58] = 1` when `byte [quest+9] == 0` or `byte [qdata+0x50] != 0`, and calls `FUN_00624690([ctx+4], [qdata+0x58])`. When `quest` is null, calls `FUN_00624690([ctx+4], 2)` unless `[ctx+4]` is non-null and `dword [obj+0x10] == 2`. Verified by `tools/emu/a1q4_inifuss_tree_init.py --mutation-check` | not ported |

## `FUN_00593fc0` (`a1q4_inifuss_tree_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00593fc0..0x00593fd2` | `MOV ECX,[ESI]` / `MOV EDX,4` / `CALL 0x543640` / `JE 0x593ffc` | look up Act 1 Quest 4 record |
| `0x00593fd3..0x00593ffb` | `MOV [ECX+0x47],1` / check `[EAX+9]` and `[ECX+0x50]` / `MOV [ECX+0x58],1` / `CALL 0x624690(obj, [ECX+0x58])` | mark tree known and apply quest-stored mode |
| `0x00593ffc..0x00594012` | `MOV EAX,[ESI+4]` / `TEST EAX,EAX` / `CMP [EAX+0x10],2` / `CALL 0x624690(obj, 2)` | set mode 2 when quest absent unless already mode 2 |

## Verification

```sh
cd tools/emu
.venv/bin/python a1q4_inifuss_tree_init.py --exe /path/to/game.exe --mutation-check
```
