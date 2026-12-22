# D2NET: Checked local send (`FUN_0052adc0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052adc0` (53 bytes; cited in
`docs/research/re/net-join.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052adc0` | `d2net_local_send_checked` | 53 bytes (`0x0052adc0..0x0052adf4`), custom `(DX=len, stack0=buf)`, `RET 4`. Unsigned-compares `DX` against `0x204`; when `DX > 0x204`, calls `FUN_00408090(0x1c6)`, `FUN_00408a60(0x6cc837, eax, 0x1c6)` (cdecl), and `FUN_00681e09(-1)`. Otherwise loads `ECX = [ebp+8]` and calls `FUN_0052b690`, returning its `EAX`. Verified by `tools/emu/d2net_local_send_checked.py --mutation-check` | not ported (orphan) |

## `FUN_0052adc0` (`d2net_local_send_checked`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052adc0..0x0052adc9` | `cmp dx, 0x204; jbe 0x52ade9` | unsigned 16-bit length bound check |
| `0x0052adca..0x0052ade8` | `FUN_00408090(0x1c6)`, `FUN_00408a60(0x6cc837, eax)`, `FUN_00681e09(-1)` | fatal diagnostic on oversized packet |
| `0x0052ade9..0x0052adf4` | `mov ecx, [ebp+8]; call 0x52b690; ret 4` | forward buffer to local send |

## Verification

```sh
cd tools/emu
.venv/bin/python d2net_local_send_checked.py --exe /path/to/game.exe --mutation-check
```
