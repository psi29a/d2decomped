# Act 1 Q4: list membership test (`FUN_005947e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005947e0` (76 bytes; cited in
`docs/research/re/quests-act1.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005947e0` | `a1q4_list_contains` | 76 bytes (`0x005947e0..0x0059482b`), custom `uint32(ECX=list, ESI=val, stack0=flag)`, `RET 4`. When `flag != 0`, linearly scans `u16([list+0x64])` dwords starting at `list+0x34`; when `flag == 0`, scans `u16([list+0x30])` dwords starting at `list+0x00`. Returns `1` if `val` is present, `0` otherwise. Verified by `tools/emu/a1q4_list_contains.py --mutation-check` | not ported |

## `FUN_005947e0` (`a1q4_list_contains`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005947e0..0x00594808` | `flag != 0`: scan `u16([ecx+0x64])` dwords at `ecx+0x34` | search secondary list |
| `0x00594809..0x00594822` | `flag == 0`: scan `u16([ecx+0x30])` dwords at `ecx` | search primary list |
| `0x00594823..0x0059482b` | `mov eax, 1; pop ebp; ret 4` | return `1` on match |

## Verification

```sh
cd tools/emu
.venv/bin/python a1q4_list_contains.py --exe /path/to/game.exe --mutation-check
```
