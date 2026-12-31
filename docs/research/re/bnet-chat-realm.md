# SOURCE: the Battle.net chat realm re-sync — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `004413e0`, cited by
bn-poll.md:83 ("status 0x32 runs `FUN_00443130` then `FUN_004413e0(1)`"),
bn-poll.md:91 (the `0x3a98` timer tail) and chatdlg.md:218. Read from the
disassembly (222 bytes, `RET 4`) and run by `tools/emu/bnet_chat_realm.py`
(`--mutation-check`), which hooks the seven callees, plants the eight globals
per case, fakes the client record and compares the call log with a model of the
branches. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4413e0
0x4414bb`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004413e0` | `bnet_chat_realm` | One stack word, tested against zero to select the arm (`RET 4`). With the word set, `FUN_00449b30` (the realm check) decides: a zero answer resolves string `0x14e7` with `FUN_00524a30` and shows it through `FUN_00440140` with the callback `0x43e6c0`, leaving the state word `DAT_0077bbe4` as it stands; a nonzero answer clears `DAT_0077bbe4`, resolves `0x2b0c` and calls `chatdlg_reopen` (`FUN_0043fb50`) with the callback `0x43daf0`, then un-hides `DAT_0077bc4c` with `control_set_hidden` (`FUN_004f9740`, value 0) when that control is set and returns when it is clear. With the word clear, `chatdlg_close_all` (`FUN_0043f8c0`) runs while `DAT_0077bbe4` is zero and `DAT_0077bd9c` is set; then the client record `DAT_0077bbd8` word `+0x1ef` is read and `FUN_004f96f0` enables `DAT_0077b070` and `DAT_0077b078` with 1 unless bits 0x8 and 0x4 are both set, enables `DAT_0077b07c` with `DAT_0077bd58 == 0`, and hides `DAT_0077bc4c` with 1 when that control is set. Two call sites, both in `bnet_poll` (`FUN_00441500`), XrefsTo measured 2026-12-26: `0x441611` pushes 1 in the MCP status 0x32 arm and `0x441896` is the `0x3a98` timer tail, where the argument is 1 only when the flag pair is not set, the client byte `+0x22d` is set and `FUN_00449b30` answers 0 (bn-poll.md "The tail") | not compared with d2d yet |

## The globals and where they come from

`DAT_0077bbd8` is the frontend record chatdlg.md:212 and
src-frontier.md's `bnclient_attach` describe; its word `+0x1ef` is the flag pair
`frontend_char_enter` (names.tsv row `00434a00`) stores and whose bits 0x8 and 0x4
bn-poll.md:91 reads before it asks. The client byte `+0x22d` is the one
`record_realm_gate` (`FUN_0043dc30`, names.tsv row `0043dc30`) compares, and
`FUN_00449b30` is the realm check chatdlg.md:212 calls "on a realm": the realm
connection `DAT_00798fb4` is up.

`DAT_0077bbe4` is the chat state word bnet_poll switches on, `DAT_0077bd9c` the
pending control `chatdlg_reopen` builds from `0x70d3c0` (names.tsv row
`0043fb50`), `DAT_0077b070`, `DAT_0077b078` and `DAT_0077b07c` three of the
seventeen control slots `chatdlg_panel_build` clears (names.tsv row `0043ddd0`),
`DAT_0077bd58` a busy word compared against zero, and `DAT_0077bc4c` the control
`chatdlg_reopen` hides again. `FUN_004f96f0` is the enable/disable helper
char-select.md:152 and chatdlg.md:314 describe; `FUN_004f9740` is
`control_set_hidden`, which sets or clears bit 2 of `+8` (names.tsv row
`004f9740`). The two callbacks `0x43e6c0` and `0x43daf0` have no names.tsv rows;
chatdlg.md:39 records that `FUN_00440140` and `FUN_004401c0` store the callback
in `DAT_0077bda4`.

## What the oracle pins

Twenty-nine planted model defects, each caught: the argument test inverted, the
realm test inverted, the realm-down string and callback changed and dropped, the
state word cleared on the realm-down arm and kept on the realm-up arm, the
realm-up string and callback changed and the reopen dropped, both un-hide gates
added and both un-hide values wrong, the close's four gate variants, the flag
pair widened to 0xC, narrowed to 0x8, inverted and reordered, the two enables
dropped and the first one's value wrong, the third enable dropped, inverted and
pinned on, the final hide gated, its value wrong and its control wrong, and the
record word carrying the wrong flag bits.

Fixed cases cover the realm down with the state set and clear, the realm up with
the control set and clear, a nonzero argument past 1, the close with the state
clear and set, with the pending control clear and with a dirty state word, the
flag word clear and with bit 0x8 alone, bit 0x4 alone, both bits and the upper
bits `0xFF00`, the busy word set, clear and dirty, the final hide with the
control clear, the record word wrong and the whole zero-argument path at once.
Forty more are random at the default `--count 60`. Each case also pins the eight
planted words as the run leaves them, the flag word against the pair test, the
state word against the arm that wrote it, `ESP` at `emu.STACK + emu.STACK_SIZE -
0x1000` because `RET 4` pops the argument, and `EIP` at `emu.RET_MAGIC`.

No callee body runs. The realm check, the string getter, the message box, the
chat-dialog reopen and close, the enable helper and the hide helper are hooked;
the string getter hands back a planted pointer and the hooks log the id it
resolved, so a wrong string constant shows up in the call log. The client record
is a `0x400`-byte allocation of its own and the flag word is written into its
`+0x1ef`, so a body that read the pair from another offset faults or logs the
wrong enables.