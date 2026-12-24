# Storm heap page commit (`FUN_00411bd0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00411bd0` (69 bytes; cited in `docs/research/re/storm-block-grow.md`, `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00411bd0` | `storm_heap_commit_pages` | 69 bytes (`0x00411bd0..0x00411c14`), custom register (`EAX` = required size, `EDI` = heap arena), plain `RET`. Rounds `need - [EDI+0x2c]` up to `[EDI+0x28]`, clamps so `cur + delta <= [EDI+0x30]`, and calls `VirtualAlloc(EDI + cur, delta, MEM_COMMIT, PAGE_READWRITE)`; on success adds `delta` to `[EDI+0x2c]` and returns `1`, else returns `0`. Verified by `tools/emu/storm_heap_commit_pages.py --mutation-check` | replaced (allocator) |

## `FUN_00411bd0` (`storm_heap_commit_pages`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00411bd0..0x00411be5` | `delta = need - [edi+0x2c]`, round up to `[edi+0x28]` | compute aligned commit delta |
| `0x00411be6..0x00411bf3` | if `cur + delta > [edi+0x30]`: `delta = [edi+0x30] - cur` | clamp commit size to reserved limit |
| `0x00411bf4..0x00411c14` | `VirtualAlloc(edi+cur, delta, 0x1000, 4)`; if non-null `[edi+0x2c] += delta`, return `1` else `0` | commit pages and update committed size |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_heap_commit_pages.py --exe /path/to/game.exe --mutation-check
```
