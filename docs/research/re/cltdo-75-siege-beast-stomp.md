# SKILLS: Siege Beast Stomp cltdo 75 (`FUN_004f0710`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004f0710` (276 bytes; cited in
`docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f0710` | `cltdo_75_siege_beast_stomp` | 276 bytes (`0x004f0710..0x004f0823`), fastcall (`EDX=skill_id`, unused stack arg), `RET 0x4`, one callee (`FUN_00476a80`). Bounds-checks `skill_id` against `DAT_00744304+0xba0` and indexes `Skills.txt` at `+0xb98` (stride `0x23c`), defaulting out-of-range fields to 0. Reads `Param1` (`+0x148`) raw and scales `Param2..Param4` (`+0x14c..+0x154`) by `trunc(val * 1000 / 25)`, calls `FUN_00476a80(ECX=p1, EDX=ms2, stack ms3, ms4)`, and returns 1. Verified by `tools/emu/cltdo_75_siege_beast_stomp.py --mutation-check` | not ported |

## `FUN_004f0710` (`cltdo_75_siege_beast_stomp`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004f0710..0x004f074c` | bounds-check `skill_id`; read `Param1` (`+0x148`) or 0 into `[ebp-4]` | load raw first parameter |
| `0x004f074d..0x004f0809` | read `Param2..Param4` (`+0x14c..+0x154`) or 0; multiply by 1000 and signed-divide by 25 | convert frame counts to milliseconds |
| `0x004f080a..0x004f0823` | `CALL 0x476a80(ECX=p1, EDX=ms2, stack ms3, ms4)`; return 1; `RET 0x4` | dispatch screen-shake helper |

## Verification

```sh
cd tools/emu
.venv/bin/python cltdo_75_siege_beast_stomp.py --exe /path/to/game.exe --mutation-check
```
