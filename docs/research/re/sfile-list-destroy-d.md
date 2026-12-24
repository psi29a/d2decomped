# STORM: Storm TSList destructor (`FUN_00418d40`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418d40` (60 bytes; cited in
`docs/research/re/storm-file.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418d40` | `sfile_list_destroy_d` | 60 bytes (`0x00418d40..0x00418d7b`), `__thiscall void(ECX=list)`, `RET`, one callee (`FUN_004189c0`). Calls `FUN_004189c0(list)` to empty the list, then unlinks the embedded `TSLink` at `list+4`: if `[list+4] != 0`, updates the predecessor pointer (`~prev` when `s32(prev) < 0`, else `prev + (&link - [next+4])`) to `next`, sets `[next+4] = prev`, and zeroes `[list+4]` and `[list+8]`. Verified by `tools/emu/sfile_list_destroy_d.py --mutation-check` | not ported |

## `FUN_00418d40` (`sfile_list_destroy_d`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418d40..0x00418d47` | `call FUN_004189c0` | empty list elements |
| `0x00418d48..0x00418d62` | `lea eax, [esi+4]; test [eax]; not edx / add edx, eax-[esi+4]` | compute predecessor slot (sentinel vs node link) |
| `0x00418d63..0x00418d7b` | `[edx]=next; [next+4]=prev; [eax]=0; [eax+4]=0` | unlink head and clear link fields |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_list_destroy_d.py --exe /path/to/game.exe --mutation-check
```
