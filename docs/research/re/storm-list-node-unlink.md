# Storm intrusive list node unlink (`FUN_00417e90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00417e90` (66 bytes; cited in `docs/research/re/storm-file.md` and `docs/research/re/celcmp.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00417e90` | `storm_list_node_unlink` | 66 bytes (`0x00417e90..0x00417ecf`), thiscall `ECX=owner` + stack `node_ptr`, `RET 4`. Pure leaf Storm `TSLink` unlink helper: defaults to `ECX+4` when `node_ptr == 0`; if `[node] != 0` updates successor's `m_prevlink` (handling inverted `< 0` sentinel) and predecessor's `m_next`, then zeroes `[node]` and `[node+4]`. Verified by `tools/emu/storm_list_node_unlink.py --mutation-check` | not ported |

## `FUN_00417e90` (`storm_list_node_unlink`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00417e90..0x00417ea3` | default `eax = ecx + 4` if `[ebp+8] == 0`; guard `[eax] != 0` | resolve `TSLink` and skip if already unlinked |
| `0x00417ea4..0x00417ebf` | handle `m_next < 0` via `not` else `m_next + (node - pred->m_next)`; relink | splice node out of Storm intrusive list |
| `0x00417ec0..0x00417ecf` | zero `[eax]` and `[eax+4]`; `ret 4` | mark node unlinked |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_list_node_unlink.py --exe /path/to/game.exe --mutation-check
```
