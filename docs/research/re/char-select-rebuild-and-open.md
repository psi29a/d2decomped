# Char select: Rebuild list and open (`FUN_0043b4c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0043b4c0` (82 bytes; cited in docs/research/re/char-select.md, docs/research/re/screen-state-teardown.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043b4c0` | `char_select_rebuild_and_open` | 82 bytes (0x0043b4c0..0x0043b511), stdcall (arg) (RET 4): fetches selected line from [0x7799e8] via FUN_004fbb30, encodes it to UTF-8 into 0x779c88 via FUN_005263e0 with a 0x100-byte capacity, calls FUN_0043adb0(0x779c88), screen_state_teardown, and FUN_00431a60(arg); calls FUN_0043a950(arg) when nonzero else returns 1. Verified by `tools/emu/char_select_rebuild_and_open.py --mutation-check` | not ported |

## `FUN_0043b4c0` (`char_select_rebuild_and_open`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043b4c0..0x0043b4df` | `call 0x4fbb30([0x7799e8]); call 0x5263e0(0x779c88, line, 0x100)` | encode selected line as UTF-8 |
| `0x0043b4e0..0x0043b4ee` | `call 0x43adb0(0x779c88); call screen_state_teardown` | rebuild list and tear down screen |
| `0x0043b4ef..0x0043b511` | `call 0x431a60(arg); if nz call 0x43a950(arg) else return 1` | conditionally open target |

## Verification

```sh
cd tools/emu
.venv/bin/python char_select_rebuild_and_open.py --exe /path/to/game.exe --mutation-check
```
