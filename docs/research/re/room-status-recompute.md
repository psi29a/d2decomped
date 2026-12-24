# DRLG: Recompute room depth status (`FUN_0061b4f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0061b4f0` (53 bytes; cited in
`docs/research/re/drlg.md`, `docs/research/re/names.tsv`, and `docs/design/net-host.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0061b4f0` | `room_status_recompute` | 61 bytes (`0x0061b4f0..0x0061b52c`, listed as 53 bytes in `functions.tsv`), custom `(EAX=room)`, bare `RET`. Reads `cl = byte [room+0x44]`; if `cl < 4` and `word [room+cl*2+0xc] != 0`, returns immediately. Otherwise scans `bl = 0..3` for the first non-zero counter word at `+0xc..+0x12` (defaulting to `4`), calls `FUN_0061b210` with `EAX=room` and `BL=new_status`, and stores `byte [room+0x44] = bl`. Verified by `tools/emu/room_status_recompute.py --mutation-check` | not ported |

## `FUN_0061b4f0` (`room_status_recompute`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0061b4f0..0x0061b502` | if `byte [eax+0x44] < 4` and `word [eax+cl*2+0xc] != 0`: return | fast exit when current status still active |
| `0x0061b503..0x0061b522` | loop `bl = 0..3` until `word [eax+bl*2+0xc] != 0` | find shallowest non-zero refcount |
| `0x0061b523..0x0061b52c` | `call 0x61b210; mov byte [eax+0x44], bl; pop ebx; ret` | notify status transition and store byte |

## Verification

```sh
cd tools/emu
.venv/bin/python room_status_recompute.py --exe /path/to/game.exe --mutation-check
```
