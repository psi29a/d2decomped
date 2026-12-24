# Storm: Destroy object and unlink intrusive TSLink (`FUN_0044fbe0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044fbe0` (60 bytes; cited in
`docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044fbe0` | `ts_list_node_destroy_unlink` | 60 bytes (`0x0044fbe0..0x0044fc1b`), thiscall (`ECX` object), plain `RET`, one callee (`FUN_0044f8e0`). Calls `FUN_0044f8e0(this)`, then inspects the intrusive Storm `TSLink` at `[this + 4]`. If `next != 0`, unlinks it (using `~prev` when `prev < 0` or `prev + (link - [next+4])` otherwise), updates `[next + 4] = prev`, and zeros both link words. Verified by `tools/emu/ts_list_node_destroy_unlink.py --mutation-check` | not ported |

## `FUN_0044fbe0` (`ts_list_node_destroy_unlink`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044fbe0..0x0044fbe7` | `mov esi, ecx; call 0x44f8e0` | run object cleanup body |
| `0x0044fbe8..0x0044fbf0` | `eax = esi + 4; esi = [eax]; test esi, esi; je 0x44fc1a` | skip unlink if node is not linked |
| `0x0044fbf1..0x0044fc1b` | unlink `TSLink` (negative sentinel `~prev` vs offset-adjusted `prev`); clear `[eax]` and `[eax+4]` | detach node from doubly-linked Storm list |

## Verification

```sh
cd tools/emu
.venv/bin/python ts_list_node_destroy_unlink.py --exe /path/to/game.exe --mutation-check
```
