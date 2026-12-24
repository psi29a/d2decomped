# Client frame: draw scene pipeline (`FUN_00460190`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00460190` (81 bytes; cited in
`docs/research/re/net-join.md` and `docs/research/re/src-frame-draw.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00460190` | `client_frame_draw_scene` | 81 bytes (`0x00460190..0x004601e0`), `void(void)`. Returns early if `FUN_004f6070() != 0` or `FUN_004f60f0(1, 0, 0, 0) == 0`. Otherwise executes the frame draw sequence (`0x4f63b0(0)`, `0x4fb0d0()`, `0x45fbc0(0)`, `0x45ffc0()`, `0x460060([0x7a524c], [0x7a5250])`, `0x4600f0()`, `0x4684c0()`) and tail-jumps to `FUN_004f6190()`. Verified by `tools/emu/client_frame_draw_scene.py --mutation-check` | not ported |

## `FUN_00460190` (`client_frame_draw_scene`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00460190..0x004601a6` | guard on `0x4f6070() == 0` and `0x4f60f0(1, 0, 0, 0) != 0` | begin frame |
| `0x004601a7..0x004601df` | draw stages + `jmp 0x4f6190` | render scene and end frame |

## Verification

```sh
cd tools/emu
.venv/bin/python client_frame_draw_scene.py --exe /path/to/game.exe --mutation-check
```
