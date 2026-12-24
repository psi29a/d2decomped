# Storm intrusive list drain (`FUN_0044f8e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0044f8e0` (66 bytes; cited in `docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044f8e0` | `storm_list_drain_44f8e0` | 66 bytes (`0x0044f8e0..0x0044f921`), thiscall `ECX=TSList*`, plain `RET`. Pure leaf Storm `TSList` drain loop: repeatedly unlinks the first item at `[ECX+8]` (using link offset `[ECX]`) and zeroes its `TSLink` until `signed [ECX+8] <= 0`. Verified by `tools/emu/storm_list_drain_44f8e0.py --mutation-check` | not ported |

## `FUN_0044f8e0` (`storm_list_drain_44f8e0`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044f8e0..0x0044f921` | while `s32([ecx+8]) > 0` unlink `[ecx+8] + [ecx]` and zero link | drain the intrusive list nodes |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_list_drain_44f8e0.py --exe /path/to/game.exe --mutation-check
```
