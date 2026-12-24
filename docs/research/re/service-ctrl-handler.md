# Win32 Service: Control handler (`FUN_00406410`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00406410` (84 bytes; cited in
`docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00406410` | `service_ctrl_handler` | 84 bytes (`0x00406410..0x00406463`), stdcall `(ctrl_code)` (`RET 4`): on `SERVICE_CONTROL_STOP` (1) or `SERVICE_CONTROL_SHUTDOWN` (5), sets `DAT_00706600 = 3` (`SERVICE_STOP_PENDING`), calls `ADVAPI32!SetServiceStatus(DAT_0074c714, &DAT_007065fc)`, and sets `DAT_007065c0 = 1`; on `SERVICE_CONTROL_INTERROGATE` (4), calls `SetServiceStatus` without mutating state; ignores other codes. Verified by `tools/emu/service_ctrl_handler.py --mutation-check` | not ported |

## `FUN_00406410` (`service_ctrl_handler`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00406410..0x00406424` | `sub eax, 1 / 3 / 1` dispatch | switch on `ctrl_code` (1, 4, 5) |
| `0x00406425..0x0040644e` | `mov [0x706600], 3; SetServiceStatus; mov [0x7065c0], 1; ret 4` | STOP / SHUTDOWN path |
| `0x0040644f..0x00406463` | `SetServiceStatus([0x74c714], 0x7065fc); ret 4` | INTERROGATE path |

## Verification

```sh
cd tools/emu
.venv/bin/python service_ctrl_handler.py --exe /path/to/game.exe --mutation-check
```
