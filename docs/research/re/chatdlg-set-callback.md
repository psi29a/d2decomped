# ChatDlg: Close boxes and install callback (`FUN_0043f930`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043f930` (63 bytes; cited in
`docs/research/re/chatdlg.md`, `docs/research/re/stubs.md`, and `tools/emu/chat_request_id_callback.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043f930` | `chatdlg_set_callback` | 63 bytes (`0x0043f930..0x0043f96e`), `__stdcall int(unused, callback)`, `RET 8`, four callees (`assert_caller_address`, `FUN_00408a60`, `FUN_00681e09`, `chatdlg_close_all`). Rejects a null `callback` with a fatal assert at line `0x559` and `exit(-1)`; otherwise calls `chatdlg_close_all()`, stores `callback` in `DAT_0077bda4`, and returns `1`. Verified by `tools/emu/chatdlg_set_callback.py --mutation-check` | not ported |

## `FUN_0043f930` (`chatdlg_set_callback`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043f930..0x0043f93a` | `mov esi, [ebp+0xc]; test esi, esi; jne +0x1f` | validate non-null callback argument |
| `0x0043f93b..0x0043f959` | `assert_caller_address(); FUN_00408a60(0x6cc837, caller, 0x559); exit(-1)` | fatal assert on null callback |
| `0x0043f95a..0x0043f96e` | `chatdlg_close_all(); [0x77bda4]=esi; mov eax, 1; ret 8` | close chat boxes, store callback, return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python chatdlg_set_callback.py --exe /path/to/game.exe --mutation-check
```
