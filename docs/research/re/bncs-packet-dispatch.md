# Battle.net: BNCS packet dispatch (`FUN_00521b00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00521b00` (56 bytes; cited in
`docs/design/battlenet.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00521b00` | `bncs_packet_dispatch` | 56 bytes (`0x00521b00..0x00521b37`), fastcall (`CL` packet id, `EDX` data pointer, stack `length`), `RET 4`, indirect handler call via `0x0072ffb0`. Rejects `CL >= 0x5e` (returning `0`). Otherwise looks up `handler = [0x72ffb0 + CL*4]`, invokes `handler(ECX=data, EDX=length)` if non-null, sets `[0x882128 + CL*4] = 1`, and returns `handler`'s `EAX` (or `0` when null). Verified by `tools/emu/bncs_packet_dispatch.py --mutation-check` | not ported |

## `FUN_00521b00` (`bncs_packet_dispatch`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00521b00..0x00521b0c` | `xor eax, eax; cmp cl, 0x5e; jae 0x521b33` | unsigned range guard (`id < 0x5e`) |
| `0x00521b0d..0x00521b26` | `edi = [0x72ffb0 + cl*4]`; if non-null `call edi(data, len)` | invoke registered BNCS packet handler |
| `0x00521b27..0x00521b37` | `mov dword ptr [0x882128 + cl*4], 1; ret 4` | record packet id as seen and return `EAX` |

## Verification

```sh
cd tools/emu
.venv/bin/python bncs_packet_dispatch.py --exe /path/to/game.exe --mutation-check
```
