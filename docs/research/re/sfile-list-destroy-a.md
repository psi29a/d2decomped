# STORM: Storm TSList destructor (`FUN_00418c60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418c60` (60 bytes; cited in
`docs/research/re/storm-file.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418c60` | `sfile_list_destroy_a` | 60 bytes (`0x00418c60..0x00418c9b`), `__thiscall void(ECX=list)`, `RET`, one callee (`FUN_00418900`). Calls `FUN_00418900(list)` to empty the list, then unlinks the embedded `TSLink` at `list+4`: if `[list+4] != 0`, updates the predecessor pointer (`~prev` when `s32(prev) < 0`, else `prev + (&link - [next+4])`) to `next`, sets `[next+4] = prev`, and zeroes `[list+4]` and `[list+8]`. Verified by `tools/emu/sfile_list_destroy_a.py --mutation-check` | not ported |

## `FUN_00418c60` (`sfile_list_destroy_a`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418c60..0x00418c67` | `call FUN_00418900` | empty list elements |
| `0x00418c68..0x00418c82` | `lea eax, [esi+4]; mov esi, [eax]; test esi; ... not edx / add edx, eax-[esi+4]` (after the load ESI is next, so `[esi+4]` is `[next+4]`) | compute predecessor slot (sentinel vs node link) |
| `0x00418c83..0x00418c9b` | `[edx]=next; [next+4]=prev; [eax]=0; [eax+4]=0` | unlink head and clear link fields |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_list_destroy_a.py --exe /path/to/game.exe --mutation-check
```
