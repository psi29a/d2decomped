# NET: Storm TSList destructor (`FUN_0044fad0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044fad0` (60 bytes; cited in
`docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044fad0` | `net_list_destroy_b` | 60 bytes (`0x0044fad0..0x0044fb0b`), `__thiscall void(ECX=list)`, `RET`, one callee (`FUN_0044f930`). Calls `FUN_0044f930(list)` to empty the list, then unlinks the embedded `TSLink` at `list+4`: if `[list+4] != 0`, updates the predecessor pointer (`~prev` when `s32(prev) < 0`, else `prev + (&link - [next+4])`) to `next`, sets `[next+4] = prev`, and zeroes `[list+4]` and `[list+8]`. Verified by `tools/emu/net_list_destroy_b.py --mutation-check` | not ported |

## `FUN_0044fad0` (`net_list_destroy_b`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044fad0..0x0044fad7` | `call FUN_0044f930` | empty list elements |
| `0x0044fad8..0x0044faf2` | `lea eax, [esi+4]; test [eax]; not edx / add edx, eax-[esi+4]` | compute predecessor slot (sentinel vs node link) |
| `0x0044faf3..0x0044fb0b` | `[edx]=next; [next+4]=prev; [eax]=0; [eax+4]=0` | unlink head and clear link fields |

## Verification

```sh
cd tools/emu
.venv/bin/python net_list_destroy_b.py --exe /path/to/game.exe --mutation-check
```
