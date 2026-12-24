# SOURCE: Return 1 when active popup list (type 0xb) has both open flag masks set (`FUN_005085c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005085c0` (70 bytes; cited in docs/research/re/d2win-messages.md:184, tools/emu/popup_row_add.py:73).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005085c0` | `popup_list_is_open` | 70 bytes (0x005085c0..0x00508605), no args (ret). Returns 0 if DAT_0087e974 is null; fatal-asserts line 0x62 if [ctrl] != 0xb; otherwise returns 1 iff [ctrl+8] has both [0x6ce270] and [0x6ce268] bitmasks non-zero. Verified by `tools/emu/popup_list_is_open.py --mutation-check` | not ported |

## Verification

```sh
cd tools/emu
.venv/bin/python popup_list_is_open.py --exe /path/to/game.exe --mutation-check
```
