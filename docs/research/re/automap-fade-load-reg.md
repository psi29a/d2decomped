# UI: Automap fade registry loader (`FUN_0047d430`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047d430` (64 bytes;
cited in `docs/research/re/ui-module-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d430` | `automap_fade_load_reg` | 64 bytes (`0x0047d430..0x0047d46f`), `__fastcall uint32_t(void *ctx)`, plain `RET`, three callees (`FUN_00414f10`, `automap_fade_value_set`, `resolve_state_7a51a8`). Loads `AutoMapFade` (`0x6d66a0`) under `Diablo II` (`0x6cc8b8`, flags `0`) via `FUN_00414f10`; when the loaded dword is unsigned `> 4`, calls `automap_fade_value_set(0)`. Then calls `resolve_state_7a51a8()`, stores the returned value at `[ctx+0x124]`, and returns it. Verified by `tools/emu/automap_fade_load_reg.py --mutation-check` | not ported |

## `FUN_0047d430` (`automap_fade_load_reg`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047d430..0x0047d44b` | `FUN_00414f10("Diablo II", "AutoMapFade", 0, &val)` | load registry setting |
| `0x0047d44c..0x0047d45f` | if unsigned `val > 4`: `automap_fade_value_set(0)` | reset out-of-range fade value |
| `0x0047d460..0x0047d46f` | `EAX = resolve_state_7a51a8()`, store at `[ctx+0x124]`, `RET` | cache resolved fade state |

## Verification

```sh
cd tools/emu
.venv/bin/python automap_fade_load_reg.py --exe /path/to/game.exe --mutation-check
```
