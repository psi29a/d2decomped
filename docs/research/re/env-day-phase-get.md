# Environment: Get day phase and progress (`FUN_0061c100`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0061c100` (81 bytes; cited in docs/research/re/objects.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0061c100` | `env_day_phase_get` | 81 bytes (0x0061c100..0x0061c150), stdcall (env_arg, out_progress) (RET 8): calls FUN_0061aa60(ecx=env_arg); if null writes 0 to *out (if non-null) and returns 0; else writes s32[env+8]/s32[env+0x28] (or 0 if divisor 0) to *out and returns [env+4]. Verified by `tools/emu/env_day_phase_get.py --mutation-check` | not ported |

## `FUN_0061c100` (`env_day_phase_get`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0061c100..0x0061c120` | `call 0x61aa60; null path zeroes *out and returns 0` | look up environment block |
| `0x0061c122..0x0061c147` | `cdq; idiv [esi+0x28] (or 0) into *out` | compute optional phase progress |
| `0x0061c148..0x0061c150` | `mov eax, [esi+4]; ret 8` | return day phase |

## Verification

```sh
cd tools/emu
.venv/bin/python env_day_phase_get.py --exe /path/to/game.exe --mutation-check
```
