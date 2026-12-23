# NET: Storm TSList destructor (`FUN_0044fa90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044fa90` (60 bytes; cited in
`docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044fa90` | `net_list_destroy_a` | 60 bytes (`0x0044fa90..0x0044facb`), `__thiscall void(ECX=list)`, `RET`, one callee (`FUN_0044f8e0`). Calls `FUN_0044f8e0(list)` to empty the list, then unlinks the embedded `TSLink` at `list+4`: if `[list+4] != 0`, updates the predecessor pointer (`~prev` when `s32(prev) < 0`, else `prev + (&link - [next+4])`) to `next`, sets `[next+4] = prev`, and zeroes `[list+4]` and `[list+8]`. Verified by `tools/emu/net_list_destroy_a.py --mutation-check` | not ported |

## `FUN_0044fa90` (`net_list_destroy_a`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044fa90..0x0044fa97` | `call FUN_0044f8e0` | empty list elements |
| `0x0044fa98..0x0044fab2` | `lea eax, [esi+4]; test [eax]; not edx / add edx, eax-[esi+4]` | compute predecessor slot (sentinel vs node link) |
| `0x0044fab3..0x0044facb` | `[edx]=next; [next+4]=prev; [eax]=0; [eax+4]=0` | unlink head and clear link fields |

## Verification

```sh
cd tools/emu
.venv/bin/python net_list_destroy_a.py --exe /path/to/game.exe --mutation-check
```
