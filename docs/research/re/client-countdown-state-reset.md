# CLIENT: Reset countdown and lighting state (`FUN_0046bf90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0046bf90` (54 bytes; cited in
`docs/research/re/lighting.md` and `docs/research/re/src-countdown-unit-id.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0046bf90` | `client_countdown_state_reset` | 54 bytes (`0x0046bf90..0x0046bfc5`), `void()`, bare `RET`. Zeroes `DAT_007a745c`, `DAT_007a7460`, `DAT_007a7464`, and `DAT_007a7468`, sets `DAT_007129cc` and `DAT_007129d4` to `0xffffffff`, and calls `FUN_00681ef0(0x7a742c, 0, 0x2c)` (`memset`, cdecl). Verified by `tools/emu/client_countdown_state_reset.py --mutation-check` | not ported |

## `FUN_0046bf90` (`client_countdown_state_reset`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0046bf90..0x0046bfbc` | zero `0x7a745c/60/64/68`, set `0x7129cc/d4 = -1` | reset scalar client globals |
| `0x0046bfbd..0x0046bfc5` | `FUN_00681ef0(0x7a742c, 0, 0x2c); add esp, 0xc; ret` | zero 0x2c-byte buffer at 0x7a742c |

## Verification

```sh
cd tools/emu
.venv/bin/python client_countdown_state_reset.py --exe /path/to/game.exe --mutation-check
```
