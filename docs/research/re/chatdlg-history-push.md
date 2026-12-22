# ChatDlg: push line into typed history (`FUN_0043f510`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043f510` (73 bytes; cited in `docs/research/re/chatdlg.md` and `tools/emu/chat_send_line.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043f510` | `chatdlg_history_push` | 73 bytes (0x0043f510..0x0043f558), custom regcall void(ESI=line), RET. Shifts 9 history slots (0x900 bytes) from 0x77b1d8 to 0x77b2d8 via memmove (0x683840), copies NUL-terminated string from ESI into 0x77b1d8, and increments [0x77bd50] clamped to max 10 (signed). Verified by tools/emu/chatdlg_history_push.py --mutation-check | not ported |

## `FUN_0043f510` (`chatdlg_history_push`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043f510..0x0043f52b` | `memmove(0x77b2d8, 0x77b1d8, 0x900)` | shift 9x256-byte history entries down one slot |
| `0x0043f52c..0x0043f53b` | `strcpy(0x77b1d8, esi)` | copy new NUL-terminated line into slot 0 |
| `0x0043f53c..0x0043f558` | `cnt = [0x77bd50] + 1; if (cnt >= 10) cnt = 10; [0x77bd50] = cnt` | increment and clamp history count to 10 |

## Verification

```sh
cd tools/emu
.venv/bin/python chatdlg_history_push.py --exe /path/to/game.exe --mutation-check
```
