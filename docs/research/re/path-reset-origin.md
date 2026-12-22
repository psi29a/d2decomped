# COMMON: Dynamic path origin reset (`FUN_0064fc20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0064fc20` (64 bytes; cited in
`docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0064fc20` | `path_reset_origin` | 64 bytes (`0x0064fc20..0x0064fc5f`), stdcall (`path`), `RET 0x4`, one callee (`FUN_0064c370`). Copies the 8-byte default pair `DAT_006eb7c8`/`DAT_006eb7cc` into `[path+0x00..0x07]` and `[path+0x08..0x0f]`, and zeroes `[path+0x28]`. When `[path+0x1c]` is nonzero, copies `[path+0x1c]` to `[path+0x20]`, calls `FUN_0064c370([path+0x30])`, and sets bit `0x2` in `[path+0x34]`. Verified by `tools/emu/path_reset_origin.py --mutation-check` | not ported |

## `FUN_0064fc20` (`path_reset_origin`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0064fc20..0x0064fc48` | copy `DAT_006eb7c8`/`DAT_006eb7cc` to `+0x00/+0x04` and `+0x08/+0x0c`; clear `+0x28` | reset origin coordinates and count |
| `0x0064fc49..0x0064fc5f` | if `[path+0x1c] != 0`: copy to `+0x20`, `CALL 0x64c370([path+0x30])`, `or [path+0x34], 2`; `RET 0x4` | sync room pointer and unlink unit |

## Verification

```sh
cd tools/emu
.venv/bin/python path_reset_origin.py --exe /path/to/game.exe --mutation-check
```
