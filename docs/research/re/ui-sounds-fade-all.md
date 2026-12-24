# Audio: Fade out active UI sound slots (`FUN_00515020`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00515020` (54 bytes; cited in
`docs/research/re/frontend-mainmenus.md`, `docs/research/re/net-join.md`,
and `docs/research/re/ui-sounds-shutdown.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00515020` | `ui_sounds_stop_busy` | 54 bytes (`0x00515020..0x00515055`), no arguments, plain `RET`, two callees (`sample_key_get` at `0x00515710`, `FUN_00515c60`). Returns immediately when `DAT_008817fc == 0`. Otherwise walks the 8 UI sound slots at `0x008817dc..0x008817f8`, calling `sample_key_get(slot)` and, whenever non-zero, `FUN_00515c60(ECX=slot, EDX=0, 0xc8)` to fade the slot over 200 ms. Verified by `tools/emu/ui_sounds_fade_all.py --mutation-check` | not ported |

## `FUN_00515020` (`ui_sounds_stop_busy`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00515020..0x00515028` | `cmp dword ptr [0x8817fc], 0`; `je 0x515055` | early return when UI sound subsystem flag is 0 |
| `0x00515029..0x00515039` | `esi = 0x8817dc`; `sample_key_get([esi])`; `test eax, eax` | test whether slot `i` has an active sample key |
| `0x0051503b..0x00515055` | `FUN_00515c60([esi], 0, 0xc8)`; loop while `esi < 0x8817fc` | fade active slot to 0 over 200 ms across the 8 slots |

## Verification

```sh
cd tools/emu
.venv/bin/python ui_sounds_fade_all.py --exe /path/to/game.exe --mutation-check
```
