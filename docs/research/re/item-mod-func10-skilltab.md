# COMMON: item property func 10 (skilltab param encoding) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0065f3f0` (116 bytes; cited in `drops.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0065f3f0` | `item_mod_func10_skilltab` | 116 bytes (`0x0065f3f0..0x0065f463`), fastcall (`EDX=arg_edx`, 9 stack words, `RET 0x24`), two callees (`FUN_0065e9e0`, `FUN_0065ea50`). Returns `0` when `mod` is null. Takes `val = first` (`[ebp+0x1c]`) when nonzero, or draws `FUN_0065e9e0(ECX=a0, EDX=[mod+8], [mod+0xc])` and returns `0` early when the draw yields `0`. Encodes signed `p = i32 [mod+4]` via `IDIV 3` as `(p % 3) + (p / 3) * 8` and forwards to `FUN_0065ea50(ECX=a0, EDX=a7, arg_edx, mod, a2, a3, encoded, val, a6)`. Verified by `tools/emu/item_mod_func10_skilltab.py --mutation-check` | not ported |

## `FUN_0065f3f0` (`item_mod_func10_skilltab`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0065f3f0..0x0065f407` | `MOV ESI,[EBP+0xc]` / `TEST ESI,ESI` / `XOR EAX,EAX` / `RET 0x24` | return `0` on null `mod` |
| `0x0065f408..0x0065f42e` | check `first` / `CALL 0x65e9e0` / `TEST ECX,ECX` / `JE` | draw value when `first == 0`; bail out returning `0` if draw is `0` |
| `0x0065f42f..0x0065f463` | `MOV EAX,[ESI+4]` / `CDQ` / `IDIV 3` / `LEA EAX,[EDX+EAX*8]` / `CALL 0x65ea50` | encode skilltab parameter and store stat |

## Verification

```sh
cd tools/emu
.venv/bin/python item_mod_func10_skilltab.py --exe /path/to/game.exe --mutation-check
```
