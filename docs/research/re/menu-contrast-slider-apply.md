# UI: Contrast slider apply callback (`FUN_0047d2b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047d2b0` (59 bytes; cited in
`docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047d2b0` | `menu_contrast_slider_apply` | 59 bytes (`0x0047d2b0..0x0047d2ea`), `__thiscall void(ECX=widget)`, `RET`, four callees (`FUN_0047cd00`, `FUN_004150e0`, `renderer_set_option`, `renderer_set_gamma`). Scales the slider via `FUN_0047cd00(EAX=0x64, ECX=0, EDX=widget)`, writes the returned value to settings via `FUN_004150e0("Diablo II", "Contrast", ECX, EAX)`, calls `renderer_set_option(0x0b, [widget+0x124])`, and calls `renderer_set_gamma(0)`. Verified by `tools/emu/menu_contrast_slider_apply.py --mutation-check` | not ported |

## `FUN_0047d2b0` (`menu_contrast_slider_apply`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047d2b0..0x0047d2c0` | `FUN_0047cd00(EAX=0x64, ECX=0, EDX=widget)` | convert slider position over 0..100 |
| `0x0047d2c1..0x0047d2d1` | `FUN_004150e0(0x6cc8b8, 0x6d73dc, ECX, EAX)` | store `"Contrast"` under `"Diablo II"` |
| `0x0047d2d2..0x0047d2ea` | `renderer_set_option(0x0b, [widget+0x124])`, `renderer_set_gamma(0)` | apply option `0x0b` and refresh gamma |

## Verification

```sh
cd tools/emu
.venv/bin/python menu_contrast_slider_apply.py --exe /path/to/game.exe --mutation-check
```
