# STORM: Storm TSList destructor (`FUN_00418da0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418da0` (60 bytes; cited in
`docs/research/re/storm-file.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418da0` | `sfile_list_destroy_e` | 60 bytes (`0x00418da0..0x00418ddb`), `__thiscall void(ECX=list)`, `RET`, one callee (`FUN_00418a00`). Calls `FUN_00418a00(list)` to empty the list, then unlinks the embedded `TSLink` at `list+4`: if `[list+4] != 0`, updates the predecessor pointer (`~prev` when `s32(prev) < 0`, else `prev + (&link - [next+4])`) to `next`, sets `[next+4] = prev`, and zeroes `[list+4]` and `[list+8]`. Verified by `tools/emu/sfile_list_destroy_e.py --mutation-check` | not ported |

## `FUN_00418da0` (`sfile_list_destroy_e`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418da0..0x00418da7` | `call FUN_00418a00` | empty list elements |
| `0x00418da8..0x00418dc2` | `lea eax, [esi+4]; test [eax]; not edx / add edx, eax-[esi+4]` | compute predecessor slot (sentinel vs node link) |
| `0x00418dc3..0x00418ddb` | `[edx]=next; [next+4]=prev; [eax]=0; [eax+4]=0` | unlink head and clear link fields |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_list_destroy_e.py --exe /path/to/game.exe --mutation-check
```
