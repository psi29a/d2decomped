# COMMON: item property func 8 (plain draw or first) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0065f2b0` (81 bytes; cited in `drops.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0065f2b0` | `item_mod_func8_plain` | 81 bytes (`0x0065f2b0..0x0065f300`), fastcall (`EDX=arg_edx`, 9 stack words, `RET 0x24`), two callees (`FUN_0065e9e0`, `FUN_0065ea50`). Returns `0` immediately when `mod` (`[ebp+0xc]`) is null. Otherwise takes `val = first` (`[ebp+0x1c]`) when nonzero, or draws `FUN_0065e9e0(ECX=a0, EDX=[mod+8], [mod+0xc])` when `first == 0`, and forwards to `FUN_0065ea50(ECX=a0, EDX=a7, arg_edx, mod, a2, a3, 0, val, a6)` returning its result. Verified by `tools/emu/item_mod_func8_plain.py --mutation-check` | not ported |

## `FUN_0065f2b0` (`item_mod_func8_plain`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0065f2b0..0x0065f2c5` | `MOV ESI,[EBP+0xc]` / `TEST ESI,ESI` / `JNE` / `XOR EAX,EAX` / `RET 0x24` | return `0` on null `mod` |
| `0x0065f2c6..0x0065f2de` | `MOV EAX,[EBP+0x1c]` / `TEST EAX,EAX` / `JNE` / `CALL 0x65e9e0` | use `first` when nonzero, else draw in `[mod+8]..[mod+0xc]` |
| `0x0065f2df..0x0065f300` | push `a6`, `val`, `0`, `a3`, `a2`, `mod`, `arg_edx` / `MOV EDX,[EBP+0x24]` / `MOV ECX,EDI` / `CALL 0x65ea50` / `RET 0x24` | store stat with param `0` and return result |

## Verification

```sh
cd tools/emu
.venv/bin/python item_mod_func8_plain.py --exe /path/to/game.exe --mutation-check
```
