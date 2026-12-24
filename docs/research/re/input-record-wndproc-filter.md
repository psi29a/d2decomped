# Input recording: WndProc message filter (`FUN_004514b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004514b0` (79 bytes; cited in
`docs/research/re/frontier-ring.md`, `docs/research/re/names.tsv`, and
`docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004514b0` | `input_record_wndproc_filter` | 79 bytes (`0x004514b0..0x004514fe`), `void __fastcall(uint32_t msg, uint32_t wParam, uint32_t lParam)`, `RET 4`. When `DAT_007a2780 != 0` and `msg` is in `{0x10, 0x100, 0x101, 0x102, 0x111, 0x200, 0x201, 0x202, 0x204, 0x205}` (excluding `0x203`), forwards `(msg, wParam, lParam)` to `input_record_push` (`FUN_00451450`). Verified by `tools/emu/input_record_wndproc_filter.py --mutation-check` | not ported |

## `FUN_004514b0` (`input_record_wndproc_filter`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004514b0..0x004514bb` | `cmp [0x7a2780], 0; je 0x4514fb` | early return when input recording is disabled |
| `0x004514bc..0x004514ef` | jump tables `0x451500`/`0x451508`/`0x4515fc` | match recorded Win32 messages |
| `0x004514f0..0x004514fe` | `push lParam; push wParam; push msg; call 0x451450; ret 4` | forward to `input_record_push` |

## Verification

```sh
cd tools/emu
.venv/bin/python input_record_wndproc_filter.py --exe /path/to/game.exe --mutation-check
```
