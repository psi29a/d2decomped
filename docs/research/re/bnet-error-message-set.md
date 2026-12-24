# Battle.net error message recorder (`FUN_005204d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005204d0` (67 bytes; cited in `docs/design/battlenet.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005204d0` | `bnet_error_message_set` | 67 bytes (`0x005204d0..0x00520512`), `__fastcall` (`ECX` = error code, `EDX` = message string), plain `RET`. Acquires `CRITICAL_SECTION` `DAT_00882004`; if `DAT_0088201c == 0`, stores `ECX` in `DAT_0088201c` and calls `FUN_004135d0(0x00881f80, EDX, 0x80)`. For a non-null message that helper writes at most `0x7f` message bytes and appends a NUL terminator; for a null message it copies nothing, reports error `87` (`pool-system-create.md:16-18`) and leaves the message buffer unchanged, while the error code is still stored. Releases the lock and returns `1`. The oracle `tools/emu/bnet_error_message_set.py --mutation-check` hooks `EnterCriticalSection`, `LeaveCriticalSection` and `FUN_004135d0`; it verifies the call order, arguments, stored error code and return value, but does not check the copied message bytes or terminator. | not ported |

## `FUN_005204d0` (`bnet_error_message_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005204d0..0x005204e0` | `push 0x882004`; `call [EnterCriticalSection]` | acquire Battle.net error lock |
| `0x005204e1..0x005204ff` | if `[0x88201c] == 0`: `[0x88201c] = edi`; `call 0x4135d0(0x881f80, esi, 0x80)` | record first error code and call the message copy helper; a null `esi` leaves the buffer unchanged and reports error `87` |
| `0x00520500..0x00520512` | `push 0x882004`; `call [LeaveCriticalSection]`; `mov eax, 1`; `ret` | release lock and return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_error_message_set.py --exe /path/to/game.exe --mutation-check
```
