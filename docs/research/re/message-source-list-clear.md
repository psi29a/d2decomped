# STORM: Drain and free TMESSAGESOURCE list (`FUN_005176f8`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005176f8` (50 bytes; cited in
`docs/research/re/frontier-ring.md` and `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005176f8` | `message_source_list_clear` | 50 bytes (`0x005176f8..0x00517729`), thiscall `ECX` container, plain `RET`: loops while signed `[ecx+8] > 0`, taking `node = [ecx+8]`, calling `node_release` (`FUN_005176b4(ecx=node, 0)`), and freeing `node` via `FUN_00412650(node, ".?AUTMESSAGESOURCE@@", -2, 0)`. Verified by `tools/emu/message_source_list_clear.py --mutation-check` | not ported |

## `FUN_005176f8` (`message_source_list_clear`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005176f8..0x0051770c` | `mov eax, [edi+8]; test eax, eax; jle zero; ...; test esi, esi; je done` | terminate when head is null or negative sentinel |
| `0x0051770d..0x00517726` | `call 0x5176b4(ecx=esi, 0); call 0x412650(esi, 0x72f9fc, -2, 0); jmp loop` | release/unlink head node and free via `SMemFree` |
| `0x00517727..0x00517729` | `pop edi; pop esi; ret` | return |

## Verification

```sh
cd tools/emu
.venv/bin/python message_source_list_clear.py --exe /path/to/game.exe --mutation-check
```
