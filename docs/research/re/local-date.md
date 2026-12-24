# PLAYER: Read local date (`FUN_005665b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005665b0` (55 bytes; cited in
`docs/research/re/player-frontier.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005665b0` | `local_date` | 55 bytes (`0x005665b0..0x005665e6`), `__stdcall void(u32 out[4])`, `RET 4`. Calls `GetLocalTime(&st)` via IAT `0x6cc1d4` and zero-extends the `SYSTEMTIME` words into `out[0] = wDayOfWeek + 1`, `out[1] = wMonth`, `out[2] = wDay`, and `out[3] = wYear`. Verified by `tools/emu/local_date.py --mutation-check` | not ported (orphan) |

## `FUN_005665b0` (`local_date`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005665b0..0x005665bf` | `GetLocalTime([ebp-0x10])` via IAT `0x6cc1d4` | query Win32 local time |
| `0x005665c0..0x005665e6` | store `dow+1, month, day, year` into `out[0..3]`; `ret 4` | unpack date fields |

## Verification

```sh
cd tools/emu
.venv/bin/python local_date.py --exe /path/to/game.exe --mutation-check
```
