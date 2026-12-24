# SOURCE: Validate character for chat dialog input (alnum, space, ', -, _) (`FUN_00443540`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00443540` (72 bytes; cited in docs/research/re/chatdlg.md:238, docs/research/re/chatdlg.md:359).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00443540` | `chatdlg_char_is_valid` | 72 bytes (0x00443540..0x00443587), stdcall (a, b, ptr_char, ret 0xc). Uses byte table 0x443590 and jump table 0x443588 plus ASCII range checks to return 1 for ' ', apostrophe, '-', '_', '0'..'9', 'A'..'Z', 'a'..'z', and 0 for each of the other byte values. Verified by `tools/emu/chatdlg_char_is_valid.py --mutation-check` | not ported |

## Verification

```sh
cd tools/emu
.venv/bin/python chatdlg_char_is_valid.py --exe /path/to/game.exe --mutation-check
```
