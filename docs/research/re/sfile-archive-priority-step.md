# Storm SFile: Step archive priority (`FUN_00415f10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00415f10` (82 bytes; cited in docs/research/re/storm-file.md, docs/research/re/stubs.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00415f10` | `sfile_archive_priority_step` | 82 bytes (0x00415f10..0x00415f61), stdcall (archive, flag) (RET 8): enters CS 0x779068, resolves archive via FUN_00415930; on failure leaves CS and returns 0; else adds +1 (flag==0) or -1 (flag!=0) to [resolved+0x258], leaves CS, returns 1. Verified by `tools/emu/sfile_archive_priority_step.py --mutation-check` | not ported |

## `FUN_00415f10` (`sfile_archive_priority_step`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00415f10..0x00415f3c` | `EnterCriticalSection(0x779068); call 0x415930` | resolve archive under lock |
| `0x00415f3e..0x00415f52` | `sete cl; lea ecx, [ecx+ecx-1]; add [eax+0x258], ecx` | step +0x258 by +1 or -1 |
| `0x00415f53..0x00415f61` | `LeaveCriticalSection(0x779068); mov eax, 1; ret 8` | unlock and return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_archive_priority_step.py --exe /path/to/game.exe --mutation-check
```
