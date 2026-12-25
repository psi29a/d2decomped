# UI: the message log's window open (`FUN_004a0050`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `oracle` on 2026-12-25
(`python3 tools/gaps.py`): `004a0050` (334 bytes, `UI/text.cpp`). It had no oracle: the only
tools/emu hit was `tools/emu/ui_state.py`, which *hooks* `0x4a0050` as a stand-in callback.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004a0050` | `message_log_open` | 334 bytes (`0x004a0050..0x004a019d`), no arguments, plain `RET`, one caller: the open handler `FUN_00455720` at `0x4559b0`. Builds the message log's window (label `LAB_004a0030`), adds TBL strings `0xfc3` and `0x1030` as its two lines, allocates a 12-byte record from `.\Src\UI\text.cpp`, makes the log's control on it, then sets it up, shows it and clears its selected line. Verified by `tools/emu/ui_message_log_open.py --mutation-check` | not ported (d2d keeps the log's lines itself; replaced.tsv) |

## `FUN_004a0050` (`message_log_open`)

Inside an SEH frame (`PUSH -1`, `PUSH 0x6ca07b`, the previous `FS:[0]`, restored at `0x4a0190`).
`[0x71146c]` is the screen's width word and `[0x711470]` its height (char-panel.md "Ammunition
alerts"). Rows in address order.

| Range | Instructions | Meaning |
|---|---|---|
| `0x004a0069..0x004a0070` | `cmp dword [0x7bf1b0], 0` / `jnz` | a window handle already at `DAT_007bf1b0` returns without calling anything and leaves both globals alone |
| `0x004a0081..0x004a00a9` | `FUN_004b7eb0(ECX=5, EDX=0x1e; ret 0x24: LAB_004a0030, 0, 0, 0, 0, width-0x14, height-0x82, 0, 0)` | makes the window and answers it |
| `0x004a00b0..0x004a00b5` | `[0x7bf1b0] = eax`; `FUN_004b8370(window, 1)` | the answer becomes the log's window; one setup flag |
| `0x004a00ba..0x004a00d8` | `FUN_00524a30(0xfc3)`, then `FUN_004b85f0(window, text; ret 0x18: 0x15, 0, 4, 1, 0, 0)` | the first line. The six words are pushed before the lookup and popped by `FUN_004b85f0`; `FUN_00524a30` reads only ECX (`push esi / mov esi, ecx / … / pop esi / ret`) |
| `0x004a00dd..0x004a0109` | `FUN_00524a30(0x1030)`, then `FUN_004b85f0(window, text; height-0xa5, 0, 0, 1, LAB_004a0030, 1)` | the second line, selectable (its last word is 1 against the first's 0) and at `height - 0xa5` |
| `0x004a010e..0x004a012a` | `storm_mem_alloc(0xc, ".\Src\UI\text.cpp" at 0x6cc82c, -1, 0)`; a zero answer jumps to `0x004a015a` | the record is asked for either way; its zero takes the null path |
| `0x004a0132..0x004a0165` | `FUN_004bf8f0(ECX=record; ret 0x24: 5, 0x41, width-0x14, height-200, 2, 0, 0xd, 0, 1)`; `[0x7bf1b4] = eax`, and a zero answer jumps to `0x004a0190` | the log's control is made on the record either way, then tested: `DAT_007bf1b4` holds it, cleared by `xor eax,eax` at `0x004a015a` |
| `0x004a016c..0x004a018b` | `FUN_004b7c00(window, control; ret 8: 0x19, 0x1e)`, `FUN_0049e340(window, control)`, `dialog_select_line(window, -1)` | the control is set up and shown, then opened with no line lit (`or edx,-1` at `0x004a0188`; npc-menu.md "The selected line" cites this call site as the message log's) |

## Verification

```sh
cd tools/emu
.venv/bin/python ui_message_log_open.py --exe /path/to/game.exe --mutation-check
```

The nine callees are hooked at their entry and recorded with the registers that call sets on purpose
and its stack words, in call order; the window, both texts, the record and the control come from the
case, so a call that does not happen or happens with the wrong handle shows up. `DAT_007bf1b0` and
`DAT_007bf1b4` are read back after each run. EAX stays out of the claim: the code only moves it
between calls. Six mutants plant a dropped open gate, a missing second line, a null record or a
null control going on anyway, an unlit-line select replaced by the control's value, and the two
height offsets off by eight; each one was caught at 200 cases and at `--count 1` on seeds 777 and
4242.