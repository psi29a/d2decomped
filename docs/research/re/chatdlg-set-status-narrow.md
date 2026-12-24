# ChatDlg: Widen narrow text and set chat status box (`FUN_00446b30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00446b30` (62 bytes; cited in
`docs/research/re/chatdlg.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00446b30` | `chatdlg_set_status_narrow` | 62 bytes (`0x00446b30..0x00446b6d`), custom `EDX=narrow_str`, `RET`, two callees (`narrow_to_wide`, `FUN_0043e630`). Zeroes a 0x480-byte (`0x240` UTF-16 code units) stack buffer at `[ebp-0x480]`, converts `EDX` into it via `narrow_to_wide(ECX=&buf, EDX=narrow_str, 0x240)`, passes `&buf` to `FUN_0043e630`, and returns `1`. Verified by `tools/emu/chatdlg_set_status_narrow.py --mutation-check` | not ported |

## `FUN_00446b30` (`chatdlg_set_status_narrow`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00446b30..0x00446b48` | `sub esp, 0x480; rep stosd (0x120 dwords)` | zero 0x480-byte wide-string stack buffer |
| `0x00446b49..0x00446b58` | `narrow_to_wide(ECX=&buf, EDX=src, 0x240)` | widen narrow string into stack buffer |
| `0x00446b59..0x00446b6d` | `FUN_0043e630(ECX=&buf); mov eax, 1; ret` | update chat box and return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python chatdlg_set_status_narrow.py --exe /path/to/game.exe --mutation-check
```
