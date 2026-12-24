# GAME: SGAMEDATA growable array append — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00450ed0` (120 bytes, `GAME/GAME/?`; cited in
`net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00450ed0` | `sgamedata_array_append` | 120 bytes (`0x00450ed0..0x00450f47`), thiscall (`ECX=arr`), plain `RET`, two callees (`FUN_00450810`, `FUN_00450d90`). When `[arr+4] + 1 > [arr+0]` (unsigned), fetches step from `[arr+0xc]` (calling `FUN_00450810(arr, need)` when zero), rounds `need` up to a multiple of `step`, and calls `FUN_00450d90(arr, rounded)`. Computes `slot = [arr+8] + [arr+4] * 0x1df4`, zeroes `dwords +4, +8, +0xc, +0x10` when `slot != 0`, increments `[arr+4]`, and returns `slot`. Verified by `tools/emu/sgamedata_array_append.py --mutation-check` | not ported |

## `FUN_00450ed0` (`sgamedata_array_append`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00450ed0..0x00450f06` | `CMP [EDI+4]+1,[EDI]` / `JBE` / step lookup (`0x450810`) / round up / `CALL 0x450d90` | grow capacity rounded up to growth step when count+1 exceeds capacity |
| `0x00450f07..0x00450f30` | `IMUL 0x1df4` / `ADD [EDI+8]` / `JE` / zero `+4..+0x10` | initialize new record's link fields when non-null |
| `0x00450f31..0x00450f47` | recompute slot / `ADD [EDI+4],1` / `RET` | increment count and return new slot pointer |

## Verification

```sh
cd tools/emu
.venv/bin/python sgamedata_array_append.py --exe /path/to/game.exe --mutation-check
```
