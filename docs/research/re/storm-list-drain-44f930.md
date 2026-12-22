# Storm intrusive list drain (`FUN_0044f930`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0044f930` (66 bytes; cited in `docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044f930` | `storm_list_drain_44f930` | 66 bytes (`0x0044f930..0x0044f971`), thiscall `ECX=TSList*`, plain `RET`. Pure leaf Storm `TSList` drain loop: repeatedly unlinks the first item at `[ECX+8]` (using link offset `[ECX]`) and zeroes its `TSLink` until `signed [ECX+8] <= 0`. Verified by `tools/emu/storm_list_drain_44f930.py --mutation-check` | not ported |

## `FUN_0044f930` (`storm_list_drain_44f930`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044f930..0x0044f971` | while `s32([ecx+8]) > 0` unlink `[ecx+8] + [ecx]` and zero link | drain the intrusive list nodes |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_list_drain_44f930.py --exe /path/to/game.exe --mutation-check
```
