# Quests (a2q4->a2q5): Inlined sequence filter (`FUN_0059b4a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0059b4a0` (81 bytes; cited in docs/research/re/quests-act2.md, docs/research/re/quests.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0059b4a0` | `q12_sequence_filter_inlined` | 81 bytes (0x0059b4a0..0x0059b4f0), custom EDI quest context, plain RET: calls FUN_00543640(ecx=[edi+4], edx=[edi+0x10]); returns al=0 if null; checks IsBadCodePtr([edi+0xf0]) and asserts line 0x34e if nonzero; tail-jumps to [esi+0xf0] with ecx=esi. Verified by `tools/emu/q12_sequence_filter_inlined.py --mutation-check` | not ported |

## `FUN_0059b4a0` (`q12_sequence_filter_inlined`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0059b4a0..0x0059b4b0` | `call 0x543640([edi+4], [edi+0x10]); test esi, esi` | look up next quest node |
| `0x0059b4b2..0x0059b4e1` | `IsBadCodePtr([edi+0xf0]) -> assert(0x34e), exit(-1)` | validate callback pointer |
| `0x0059b4e2..0x0059b4f0` | `mov edx, [esi+0xf0]; mov ecx, esi; jmp edx` | tail-call target filter |

## Verification

```sh
cd tools/emu
.venv/bin/python q12_sequence_filter_inlined.py --exe /path/to/game.exe --mutation-check
```
