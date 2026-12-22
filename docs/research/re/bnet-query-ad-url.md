# BNET: `SID_QUERYADURL` (0x41) request helper (`FUN_0051abb0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0051abb0` (59 bytes; cited in
`docs/design/battlenet.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051abb0` | `bnet_query_ad_url` | 59 bytes (`0x0051abb0..0x0051abea`), `__fastcall uint32(ECX=ad_id)`, `RET`, three callees (`FUN_00520c00`, `FUN_0051c5c0`, `FUN_00520b70`). Begins packet `0x41`, sends the 4-byte `ad_id` payload via `FUN_0051c5c0(CL=0x41, EDX=&ad_id, 4)`. Returns `0` when the send result is `< 0` (signed). Otherwise finishes packet `0x41` via `FUN_00520b70`, reads `p = DAT_008818dc`, and returns `0` if `p == 0` else `p + 4`. Verified by `tools/emu/bnet_query_ad_url.py --mutation-check` | not ported |

## `FUN_0051abb0` (`bnet_query_ad_url`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0051abb0..0x0051abc9` | `FUN_00520c00(0x41)`, `FUN_0051c5c0(0x41, &ad_id, 4)` | begin and send 4-byte `SID_QUERYADURL` request |
| `0x0051abca..0x0051abd3` | `test eax, eax; jge; xor eax, eax; ret` | fail with `0` on negative send result |
| `0x0051abd4..0x0051abea` | `FUN_00520b70(0x41)`, `eax = [0x8818dc]`, `eax ? eax + 4 : 0` | complete wait and return response payload pointer |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_query_ad_url.py --exe /path/to/game.exe --mutation-check
```
