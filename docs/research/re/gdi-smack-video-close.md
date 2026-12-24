# GDI Smacker video close (`FUN_00513330`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00513330` (67 bytes; cited in `docs/research/re/gdi-driver.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00513330` | `gdi_smack_video_close` | 67 bytes (`0x00513330..0x00513372`), `__fastcall` (`ECX` = video record), plain `RET`. Frees `DAT_008816b0` via `FUN_0040b3c0` (line `0xf0`) and clears it when non-null; then if `byte [ECX+4] == 's'` (`0x73`) and `dword [ECX] != 0`, calls `_SmackClose@4([ECX])` and zeroes `[ECX]` without clearing the kind byte. Verified by `tools/emu/gdi_smack_video_close.py --mutation-check` | replaced (renderer) |

## `FUN_00513330` (`gdi_smack_video_close`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00513330..0x00513357` | if `[0x8816b0] != 0`: `FUN_0040b3c0(buf, 0x6de20c, 0xf0, 0)`; `[0x8816b0] = 0` | free GDI frame buffer if allocated |
| `0x00513358..0x00513372` | if `[esi+4] == 0x73` and `[esi] != 0`: `_SmackClose@4([esi])`; `[esi] = 0`; `ret` | close Smacker handle and clear pointer |

## Verification

```sh
cd tools/emu
.venv/bin/python gdi_smack_video_close.py --exe /path/to/game.exe --mutation-check
```
