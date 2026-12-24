# UNIT: missile progress-to-frame mapper — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004cc950` (72 bytes, one ported caller per the gaps
row; already traced in `collision.md` batch 9 for `andycontrol0`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cc950` | `missile_progress_frame` | 72 bytes (`0x004cc950..0x004cc997`), plain `RET`, no calls. Takes signed progress in `EAX` and a record pointer in `ECX` (only read when `EAX >= 0x55`, as signed 16-bit `lim = *(int16_t*)(ECX + 0x96)`). Returns `1` for `EAX < 30`, `trunc_div(EAX - 15, 4)` for `30 <= EAX < 85`, `12` for `85 <= EAX < lim - 50`, `12 - trunc_div(EAX - (lim - 50), 4)` for `lim - 50 <= EAX < lim`, and `1` for `EAX >= lim`. Verified by `tools/emu/missile_progress_frame.py --mutation-check` | not ported |

## `FUN_004cc950` (`missile_progress_frame`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004cc950..0x004cc953` | `CMP EAX,0x1e` / `JL 0x4cc992` | progress below 30 returns 1 |
| `0x004cc955..0x004cc966` | `CMP EAX,0x55` / `JGE 0x4cc967` / `ADD EAX,-0xf` / `CDQ` / `AND EDX,3` / `ADD EAX,EDX` / `SAR EAX,2` / `RET` | ramp up: `trunc_div(EAX - 15, 4)` |
| `0x004cc967..0x004cc97a` | `MOVSX ECX,WORD PTR [ECX+0x96]` / `LEA EDX,[ECX-0x32]` / `CMP EAX,EDX` / `JGE 0x4cc97b` / `MOV EAX,0xc` / `RET` | plateau: returns 12 while below `lim - 50` |
| `0x004cc97b..0x004cc991` | `CMP EAX,ECX` / `JGE 0x4cc992` / `SUB EAX,EDX` / `CDQ` / `AND EDX,3` / `ADD EDX,EAX` / `SAR EDX,2` / `MOV EAX,0xc` / `SUB EAX,EDX` / `RET` | ramp down: `12 - trunc_div(EAX - (lim - 50), 4)` |
| `0x004cc992..0x004cc997` | `MOV EAX,1` / `RET` | floor return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python missile_progress_frame.py --exe /path/to/game.exe --mutation-check
```
