# STORM: Unlink and free TMESSAGESOURCE node (`FUN_0051772a`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0051772a` (48 bytes; cited in
`docs/research/re/frontier-ring.md`, `docs/research/re/names.tsv`, and
`docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051772a` | `message_source_unlink_free` | 48 bytes (`0x0051772a..0x00517759`), thiscall `ECX` container, 1 stack arg `node` (`RET 4`): calls `FUN_005175cb(ecx=container, node)` saving its return value, calls `node_release` (`FUN_005176b4(ecx=node, 0)`), frees `node` via `FUN_00412650(node, ".?AUTMESSAGESOURCE@@", -2, 0)`, and returns the saved `FUN_005175cb` result. Verified by `tools/emu/message_source_unlink_free.py --mutation-check` | not ported |

## `FUN_0051772a` (`message_source_unlink_free`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0051772a..0x00517735` | `push ebp; mov ebp, esp; push esi; push [ebp+8]; call 0x5175cb` | unlink node from container |
| `0x00517736..0x00517741` | `mov ecx, [ebp+8]; push 0; mov esi, eax; call 0x5176b4` | save return value and release node internals |
| `0x00517742..0x00517759` | `push 0; push -2; push 0x72f9fc; push [ebp+8]; call 0x412650; mov eax, esi; pop esi; pop ebp; ret 4` | free node with `SMemFree` and return saved value |

## Verification

```sh
cd tools/emu
.venv/bin/python message_source_unlink_free.py --exe /path/to/game.exe --mutation-check
```
