# UI: Automap mode registry loader (`FUN_0047d3b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047d3b0` (62 bytes;
cited in `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d3b0` | `automap_mode_load_reg` | 62 bytes (`0x0047d3b0..0x0047d3ed`), `__fastcall uint32_t(void *ctx)`, plain `RET`, three callees (`FUN_00414f10`, `automap_size_option`, `automap_size_option_get`). Reads `AutoMapMode` (`0x6d73e8`) under `Diablo II` (`0x6cc8b8`, flags `0`) via `FUN_00414f10`, clamps values above `2` (unsigned) to `0`, calls `automap_size_option(val)` then `automap_size_option_get()`, and stores the returned value at `[ctx+0x124]`. Verified by `tools/emu/automap_mode_load_reg.py --mutation-check` | not ported |

## `FUN_0047d3b0` (`automap_mode_load_reg`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047d3b0..0x0047d3cb` | `FUN_00414f10("Diablo II", "AutoMapMode", 0, &val)` | load registry setting |
| `0x0047d3cc..0x0047d3dd` | clamp unsigned `val > 2` to `0`, call `automap_size_option(val)` | apply clamped mode |
| `0x0047d3de..0x0047d3ed` | `EAX = automap_size_option_get()`, store at `[ctx+0x124]`, `RET` | cache current option |

## Verification

```sh
cd tools/emu
.venv/bin/python automap_mode_load_reg.py --exe /path/to/game.exe --mutation-check
```
