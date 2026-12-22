# STORM: Storm TSList destructor (`FUN_0041f460`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041f460` (60 bytes; cited in
`docs/research/re/storm-file.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041f460` | `storm_slist_destroy_3` | 60 bytes (`0x0041f460..0x0041f49b`), `__thiscall void(ECX=list)`, `RET`, one callee (`slist_clear_3`). Calls `slist_clear_3(list)` to empty the list, then unlinks the embedded `TSLink` at `list+4`: if `[list+4] != 0`, updates the predecessor pointer (`~prev` when `s32(prev) < 0`, else `prev + (&link - [next+4])`) to `next`, sets `[next+4] = prev`, and zeroes `[list+4]` and `[list+8]`. Verified by `tools/emu/storm_slist_destroy_3.py --mutation-check` | not ported |

## `FUN_0041f460` (`storm_slist_destroy_3`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041f460..0x0041f467` | `call slist_clear_3` | empty list elements |
| `0x0041f468..0x0041f482` | `lea eax, [esi+4]; test [eax]; not edx / add edx, eax-[esi+4]` | compute predecessor slot (sentinel vs node link) |
| `0x0041f483..0x0041f49b` | `[edx]=next; [next+4]=prev; [eax]=0; [eax+4]=0` | unlink head and clear link fields |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_slist_destroy_3.py --exe /path/to/game.exe --mutation-check
```
