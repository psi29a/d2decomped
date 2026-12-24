# SRC: ChatDlg join-button enable sync (`FUN_004437e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004437e0` (93 bytes, `SRC/SRC/?`;
cited in `docs/research/re/chatdlg.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004437e0` | `chatdlg_join_button_sync` | 93 bytes (`0x004437e0..0x0044383c`), no arguments, plain `RET`, three callees (`editbox_text`, `FUN_00526f70`, `FUN_004f96f0`). Queries `editbox_text(DAT_00798bd4)`; when non-null, converts into a `0x100`-byte stack buffer via `FUN_00526f70(ECX=buf, EDX=text, 0xff)` and measures its NUL-terminated length, setting `enable = (len >= 1)`. Finally calls `FUN_004f96f0(ECX=DAT_00798bcc, EDX=enable)` and returns its result. Verified by `tools/emu/chatdlg_join_button_sync.py --mutation-check` | not ported |

## `FUN_004437e0` (`chatdlg_join_button_sync`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004437e0..0x004437fa` | `editbox_text(DAT_00798bd4)`, `esi = 0`, if `EAX == 0` jump to `0x44382b` | fetch join-name editbox text; null keeps button disabled |
| `0x004437fb..0x0044382a` | `FUN_00526f70(buf, text, 0xff)`, inline `strlen(buf)`, `esi = (len >= 1)` | convert text to stack buffer and check for at least 1 byte |
| `0x0044382b..0x0044383c` | `FUN_004f96f0(DAT_00798bcc, esi)`, `ret` | update join button enabled state and return helper result |

## Verification

```sh
cd tools/emu
.venv/bin/python chatdlg_join_button_sync.py --exe /path/to/game.exe --mutation-check
```
