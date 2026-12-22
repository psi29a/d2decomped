# Storm SCmd seen flag lookup by id (`FUN_006c4ca0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006c4ca0` (64 bytes in gaps table, measured body 70 bytes `0x006c4ca0..0x006c4ce5`; cited in `docs/research/re/storm-cmd.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c4ca0` | `scmd_get_seen_by_id` | 70 bytes (`0x006c4ca0..0x006c4ce5`), `__stdcall` `(id)` (`ret 4`). Walks the two Storm SCmd linked lists rooted at `[0x0074c48c + 8]` (pass 0) and `[0x0074c498 + 8]` (pass 1) while `signed(node) > 0`, advancing via `[node + 4]`; on `[node + 0xc] == id`, returns `[node + 0x38]` (seen flag), else returns `0`. Verified by `tools/emu/scmd_get_seen_by_id.py --mutation-check` | not ported |

## `FUN_006c4ca0` (`scmd_get_seen_by_id`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c4ca0..0x006c4cc0` | `ecx = 0..1`; select `0x74c48c` then `0x74c498`; `eax = [eax+8]` | load head of each SCmd parameter list |
| `0x006c4cc1..0x006c4cd0` | while `eax > 0`: `cmp [eax+0xc], edx; je found; eax = [eax+4]` | scan list for matching parameter id |
| `0x006c4cd1..0x006c4ce5` | return `0` if absent, else `mov eax, [eax+0x38]; ret 4` | return seen flag or 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_get_seen_by_id.py --exe /path/to/game.exe --mutation-check
```
