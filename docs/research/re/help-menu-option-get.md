# UI: Help Menu option lazy loader (`FUN_004942d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004942d0` (48 bytes; cited in
`docs/research/re/help-menu-button-release.md`, `docs/research/re/names.tsv`,
and `docs/research/re/ui-module-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004942d0` | `help_menu_option_get` | 48 bytes (`0x004942d0..0x004942ff`), no-arg plain `RET`: reads `DAT_00722310`; when it equals `-1` (`0xFFFFFFFF`), zeros `DAT_00722310`, calls `FUN_00414f10("Diablo II", "Help Menu", 1, &DAT_00722310)` (`0x006cc8b8`, `0x006d6b98`), and re-reads `DAT_00722310`. Verified by `tools/emu/help_menu_option_get.py --mutation-check` | not ported |

## `FUN_004942d0` (`help_menu_option_get`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004942d0..0x004942d8` | `mov eax, [0x722310]; cmp eax, -1; jne 0x4942ff` | fast path when cached |
| `0x004942da..0x004942f9` | `push 0x722310; push 1; push 0x6d6b98; push 0x6cc8b8; mov [0x722310], 0; call 0x414f10` | default to 0, then query registry `"Diablo II" / "Help Menu"` |
| `0x004942fa..0x004942ff` | `mov eax, [0x722310]; ret` | return loaded (or default 0) value |

## Verification

```sh
cd tools/emu
.venv/bin/python help_menu_option_get.py --exe /path/to/game.exe --mutation-check
```
