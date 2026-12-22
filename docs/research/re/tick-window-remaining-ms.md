# Tick-window remaining milliseconds (`FUN_0044dfb0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044dfb0` (49 bytes; cited in `docs/research/re/net-join.md`, `docs/research/re/net-join-deadline-expired.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044dfb0` | `tick_window_remaining_ms` | 49 bytes (`0x0044dfb0..0x0044dfe0`), `__fastcall` (`ECX` = `{+0 base, +4 length}` pair), plain `RET`. Calls `GetTickCount` (`IAT 0x006cc260`) and compares unsigned `now < base + length`: if expired (`now >= base + length`), zeroes both dwords and returns `0`; otherwise leaves the pair untouched and returns `(base + length - now) & 0xFFFFFFFF`. Verified by `tools/emu/tick_window_remaining_ms.py --mutation-check` | not ported |

## `FUN_0044dfb0` (`tick_window_remaining_ms`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044dfb0..0x0044dfc7` | `GetTickCount()`; `edi = base + length`; `cmp now, edi; jb active` | unsigned deadline check |
| `0x0044dfc8..0x0044dfd9` | `[esi] = 0; [esi+4] = 0; return 0` | expired: clear window and return 0 |
| `0x0044dfda..0x0044dfe0` | `return base - now + length` | active: remaining milliseconds |

## Verification

```sh
cd tools/emu
.venv/bin/python tick_window_remaining_ms.py --exe /path/to/game.exe --mutation-check
```
