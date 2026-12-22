# Packet 0x47 check-equipment handler (`FUN_0045e2a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045e2a0` (48 bytes; cited in `docs/research/re/net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045e2a0` | `pkt47_check_equipment_handler` | 48 bytes (`0x0045e2a0..0x0045e2cf`), `__fastcall` (`ECX` = packet pointer), plain `RET`, one callee (`FUN_004c1bc0`). Copies 11 bytes (`[ECX+0..10]`) into a stack buffer (`[EBP-0x0c..EBP-0x02]`), calls `FUN_004c1bc0(ECX=&copy, EDX=1)`, and returns `EAX`. Verified by `tools/emu/pkt47_check_equipment_handler.py --mutation-check` | not ported |

## `FUN_0045e2a0` (`pkt47_check_equipment_handler`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045e2a0..0x0045e2ba` | `sub esp, 0xc`; load dword `+0`, dword `+4`, word `+8`, byte `+0xa` into `[ebp-0xc..ebp-2]` | copy 11-byte packet to stack |
| `0x0045e2bb..0x0045e2cf` | `mov edx, 1`; `lea ecx, [ebp-0xc]`; `call 0x4c1bc0`; epilogue `ret` | forward copy to `FUN_004c1bc0` with `EDX=1` |

## Verification

```sh
cd tools/emu
.venv/bin/python pkt47_check_equipment_handler.py --exe /path/to/game.exe --mutation-check
```
