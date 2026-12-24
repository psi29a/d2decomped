# UI: AutoMapMode menu option apply callback (`FUN_0047d370`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047d370` (59 bytes; cited in
`docs/research/re/ui-module-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d370` | `menu_automap_mode_apply` | 59 bytes (`0x0047d370..0x0047d3aa`), `__thiscall void(ECX=widget)`, `RET`, two callees (`automap_size_option`, `FUN_004150e0`). Resets `dword [widget+0x124]` to `0` when unsigned `> 2`, calls `automap_size_option([widget+0x124])`, and stores the value via `FUN_004150e0("Diablo II", "AutoMapMode", 0, [widget+0x124])`. Verified by `tools/emu/menu_automap_mode_apply.py --mutation-check` | not ported |

## `FUN_0047d370` (`menu_automap_mode_apply`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047d370..0x0047d385` | `cmp [esi+0x124], 2; jbe; mov [esi+0x124], 0` | unsigned clamp: values `> 2` reset to `0` |
| `0x0047d386..0x0047d390` | `automap_size_option([esi+0x124])` | apply automap size option |
| `0x0047d391..0x0047d3aa` | `FUN_004150e0(0x6cc8b8, 0x6d73e8, 0, [esi+0x124])` | persist `"AutoMapMode"` under `"Diablo II"` |

## Verification

```sh
cd tools/emu
.venv/bin/python menu_automap_mode_apply.py --exe /path/to/game.exe --mutation-check
```
