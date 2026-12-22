# Chat: create UI control slot (`FUN_0043e9d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043e9d0` (80 bytes; cited in
`docs/research/re/chatdlg.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043e9d0` | `chat_create_control_slot` | 80 bytes (`0x0043e9d0..0x0043ea1f`), custom `void(EAX=desc_idx)`. Checks `DAT_0077bbe8 < 0x20` (else logs error `0x1475` and calls `exit(-1)`). Passes `0x70ce50 + desc_idx * 0x30` to `FUN_004f93c0`, stores the handle in `DAT_0077ada8[DAT_0077bbe8]`, and increments `DAT_0077bbe8`. Verified by `tools/emu/chat_create_control_slot.py --mutation-check` | not ported |

## `FUN_0043e9d0` (`chat_create_control_slot`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043e9d0..0x0043e9f7` | `cmp [0x77bbe8], 0x20; jl ok` else log `0x1475` & `exit(-1)` | fatal error when the 32 slots reach capacity |
| `0x0043e9f8..0x0043ea08` | `eax = 0x70ce50 + eax * 0x30; push eax; call 0x4f93c0` | create control from descriptor table |
| `0x0043ea09..0x0043ea1f` | store at `[0x77ada8 + ecx*4]`, increment `[0x77bbe8]`, `ret` | append control handle |

## Verification

```sh
cd tools/emu
.venv/bin/python chat_create_control_slot.py --exe /path/to/game.exe --mutation-check
```
