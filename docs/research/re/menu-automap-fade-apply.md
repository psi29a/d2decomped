# UI: AutoMapFade menu option apply callback (`FUN_0047d3f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047d3f0` (59 bytes; cited in
`docs/research/re/ui-module-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d3f0` | `menu_automap_fade_apply` | 59 bytes (`0x0047d3f0..0x0047d42a`), `__thiscall void(ECX=widget)`, `RET`, two callees (`automap_fade_value_set`, `FUN_004150e0`). Resets `dword [widget+0x124]` to `0` when unsigned `> 4`, calls `automap_fade_value_set([widget+0x124])`, and stores the value via `FUN_004150e0("Diablo II", "AutoMapFade", 0, [widget+0x124])`. Verified by `tools/emu/menu_automap_fade_apply.py --mutation-check` | not ported |

## `FUN_0047d3f0` (`menu_automap_fade_apply`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047d3f0..0x0047d405` | `cmp [esi+0x124], 4; jbe; mov [esi+0x124], 0` | unsigned clamp: values `> 4` reset to `0` |
| `0x0047d406..0x0047d410` | `automap_fade_value_set([esi+0x124])` | apply automap fade value |
| `0x0047d411..0x0047d42a` | `FUN_004150e0(0x6cc8b8, 0x6d66a0, 0, [esi+0x124])` | persist `"AutoMapFade"` under `"Diablo II"` |

## Verification

```sh
cd tools/emu
.venv/bin/python menu_automap_fade_apply.py --exe /path/to/game.exe --mutation-check
```
