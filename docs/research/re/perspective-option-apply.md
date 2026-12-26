# UI: Perspective option apply (`FUN_0047d130`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047d130` (69 bytes;
cited in `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d130` | `perspective_option_apply` | 69 bytes (`0x0047d130..0x0047d174`), `__fastcall void(void *ctx)`, plain `RET`, three callees (`FUN_004150e0`, `renderer_set_perspective`, `FUN_00476000`). Reads `val = [ctx+0x124]`, saves it under `Diablo II` / `Perspective` (`0x6cc8b8`, `0x6d73c8`, flags `0`) via `FUN_004150e0`, calls `renderer_set_perspective([ctx+0x124])`, and calls `FUN_00476000(ECX=DAT_007a0640, EDX=0, 0, DAT_007a5220, DAT_007a521c)`. Verified by `tools/emu/perspective_option_apply.py --mutation-check` | `GameMenu::changed` and `activate` ("In d2d" below) |

## `FUN_0047d130` (`perspective_option_apply`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047d130..0x0047d14a` | `FUN_004150e0("Diablo II", "Perspective", 0, [ctx+0x124])` | save perspective setting to registry |
| `0x0047d14b..0x0047d156` | `renderer_set_perspective([ctx+0x124])` | update renderer perspective mode |
| `0x0047d157..0x0047d174` | `FUN_00476000(ECX=DAT_007a0640, EDX=0, 0, DAT_007a5220, DAT_007a521c)`; `RET` | refresh viewport with globals |

## Verification

```sh
cd tools/emu
.venv/bin/python perspective_option_apply.py --exe /path/to/game.exe --mutation-check
```

## In d2d

| Functions | What | In d2d |
|---|---|---|
| `FUN_0047d130`, `0x47d180` | the row's write and its value as the menu opens | `GameMenu::changed` and `activate` (panels/gamemenu.cpp), kept as d2d.cfg's `perspective` |
| `FUN_004670a0` | the pointer's correction under perspective (without: the view's corner added) | `rules::flat_cursor`; the row is greyed on the CPU renderer, as under DirectDraw |
