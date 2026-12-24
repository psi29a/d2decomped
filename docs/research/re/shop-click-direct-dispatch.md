# UI: Direct shop-click dispatch wrapper (`FUN_00487ba0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00487ba0` (57 bytes; cited in
`docs/research/re/npc-menu.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00487ba0` | `shop_click_direct_dispatch` | 57 bytes (`0x00487ba0..0x00487bd8`), custom register convention (`EDX`, `EAX`, `ECX`, `ESI` + 3 stack args), `RET 0xc`, two callees (`shop_click` at `0x004b3870`, `FUN_00468070`). Returns immediately when `EDX == 0`. Otherwise calls `shop_click(ECX=a0, EDX=edx, a1, a2, ecx, eax, esi, 0)`. If `shop_click` returns non-zero, writes `5` to `DAT_007bcbf0` when `ESI == 0`, then calls `FUN_00468070(ECX=0)`. Verified by `tools/emu/shop_click_direct_dispatch.py --mutation-check` | not ported |

## `FUN_00487ba0` (`shop_click_direct_dispatch`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00487ba0..0x00487ba6` | `test edx, edx`; `je 0x487bd5` | early return on zero `EDX` |
| `0x00487ba7..0x00487bbf` | push `0, esi, eax, ecx, a2, a1`; `ecx = a0`; `call 0x4b3870` | forward to `shop_click` with `repair_all = 0` |
| `0x00487bc0..0x00487bd8` | if `esi == 0` set `DAT_007bcbf0 = 5`; `FUN_00468070(0)`; `ret 0xc` | update panel mode and reset cursor on success |

## Verification

```sh
cd tools/emu
.venv/bin/python shop_click_direct_dispatch.py --exe /path/to/game.exe --mutation-check
```
