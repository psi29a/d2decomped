# Storm list: intrusive node scalar deleting destructor (`FUN_00419000`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00419000` (81 bytes; cited in
`docs/research/re/celcmp.md`, `docs/research/re/storm-file.md`, and
`docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00419000` | `storm_list_node_scalar_dtor` | 81 bytes (`0x00419000..0x00419050`), `void *__thiscall(void *node, uint32_t flags)`, `RET 4`. If `next = node->next != 0`, unlinks `node` from its Storm intrusive list (decoding negative `prev` via `~prev` or positive `prev` via `prev + (node - next->prev)`), zeroes `node->next` and `node->prev`. If `flags & 1`, calls `FUN_00412650(node, "delete", -1, 0)`. Returns `node`. Verified by `tools/emu/storm_list_node_scalar_dtor.py --mutation-check` | not ported |

## `FUN_00419000` (`storm_list_node_scalar_dtor`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00419000..0x00419034` | unlink `node` when `[node] != 0` and zero links | unlink from Storm intrusive doubly-linked list |
| `0x00419035..0x00419050` | if `flags & 1` call `0x412650(node, "delete", -1, 0)`; return `node` | conditional delete and return `this` |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_list_node_scalar_dtor.py --exe /path/to/game.exe --mutation-check
```
