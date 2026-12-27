# UI: the queued screen messages' draw and retire (`FUN_0049dee0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `oracle` on 2026-12-25
(`python3 tools/gaps.py`): `0049dee0` (398 bytes, `UI/text.cpp`). It had no oracle: the only
tools/emu hit was `tools/emu/ui_text_frontier.py`, which *hooks* `0x49dee0` as a stand-in for the
text controller to call, and that doc's "Port assessment" says its internals are not traced.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0049dee0` | `screen_messages_tick` | 398 bytes (`0x0049dee0..0x0049e06d`), no arguments, plain `RET`, one caller: the text controller `FUN_004a0e70`. Draws each queued screen message's lines and retires the ones whose expiry has passed. Verified by `tools/emu/screen_messages_tick.py --mutation-check` | not ported (ui-text-frontier.md "Port assessment": d2d draws its own owned strings) |

## `FUN_0049dee0` (`screen_messages_tick`)

A node is 0x24 bytes: six line pointers at +0, a kind at +0x1a, its expiry tick at +0x1e and its
next node at +0x22 (ui-text-frontier.md "screen_message_add", `FUN_0049e5c0`, which allocates one,
stores `GetTickCount()+10000` at +0x1e and appends to the queue). `[0x7bf1ea]` is the oldest node
and the word at `[0x7bf1ee]` how many are queued. Rows in address order; `[0x711470]` is the screen
size word both draws add to.

| Range | Instructions | Meaning |
|---|---|---|
| `0x0049dee9..0x0049def0` | `cmp word [0x7bf1ee], 0` / `jz` | a zero queue count returns without calling anything, and neither global moves |
| `0x0049df09..0x0049df16` | `FUN_00502ef0(13)`, its answer kept at `[ebp-0x14]` | that helper notes `timeGetTime() >> 10` for an index in a table striding 25 bytes at `0x841db8`; the value is put back at the end |
| `0x0049df16..0x0049df2b` | `FUN_004538d0(6)`, then `FUN_004538d0(0x11)` when that is zero: either answer non-zero gives `[ebp-0x8] = 0x64`, otherwise `0xf` | the draw's brightness word. `FUN_004538d0(ECX=n)` reads the dword at `n*4 + 0x7a27c0` |
| `0x0049df40..0x0049dfb8` | per node, its six line pointers in turn; a null one is skipped | the draw pass. `row` and `col` both start at 0 and lose 0x19 per node after its six lines (`0x0049dfc5`, `0x0049dfc8`) |
| `0x0049df4b..0x0049df5a` | `EAX = line*25`, sign corrected, `SAR 1`; three words pushed (0x10, 0, 1); `FUN_00526800(line)` | the term subtracted from `row` and `col` is `(line*25)/2` rounding toward zero; the three pushes belong to the draw below. `FUN_00526800` returns the string's length (plain `RET`) |
| `0x0049df5f..0x0049df63` | `FUN_00501730(line, that length)` | the text's width |
| `0x0049df68..0x0049df84` | `FUN_0046efd0(brightness - 5, row - term + [0x711470] - 0x81; RET 0x10: width + 10, 0x10, 0, 1)` | four stack words: the three pushes plus `width + 10` |
| `0x0049df89..0x0049dfa7` | `FUN_00502320(line, brightness; RET 0xc: col - term + [0x711470] - 0x73, node kind at +0x1a, 0)` | the line itself |
| `0x0049dfd6..0x0049dfe3` | `[ebp-0xc] = 0`; `CALL dword ptr [0x6cc260]` | the retire pass starts with a predecessor pointer at 0 and one timeGetTime through the import slot, read once |
| `0x0049dff0..0x0049dff6` | `cmp dword [node+0x1e], tick` / `jae` | a node whose expiry is not below the tick stays queued and becomes the next step's predecessor (`0x0049e055`) |
| `0x0049dff8..0x0049e012` | `ADD word [0x7bf1ee], 0xffff`; when `[0x7bf1ea] == node`, `[0x7bf1ea] = node->next` | an expired node takes one off the queue count (a word, so it wraps at 16 bits) and moves the head on |
| `0x0049e014..0x0049e042` | `FUN_0040b3c0(line, 0x6da13c; RET 8: 0x6b3, 0)` for each live line, then `FUN_0040b3c0(node, 0x6da13c; RET 8: 0x6b6, 0)` | the lines' strings are released with reason word 0x6b3 (1715) and the node itself with 0x6b6 (1718) |
| `0x0049e047..0x0049e04e` | `mov [prev+0x22], next` | with a predecessor, the freed node is unlinked from it |
| `0x0049e05f..0x0049e062` | `FUN_00502ef0(the first call's answer)` | the value kept at the start is put back |

## Verification

```sh
cd tools/emu
.venv/bin/python screen_messages_tick.py --exe /path/to/game.exe --mutation-check
```

The seven callees are hooked at their entry and recorded with the registers each call sets on
purpose and its stack words, in call order. The index note's return value and the two UI state
dwords come from the case; string lengths follow a rule of the call ordinal and the width is ten
times the length, so both sides work out the drawn coordinates from the same node layout. Nodes are
real 0x24-byte blocks in emulated memory holding the case's line pointers, kinds and expiries,
linked as it says, and timeGetTime reads a dword through a two-instruction stub written into the
import slot.

Checked after each run: the call log, the queue count word, the head word, and the chain of +0x22
links left from the head against the nodes the model says survive — which is what shows a retired
node left linked behind its predecessor. Seven fixed cases cover one message drawn, two nodes so
the per-node row step shows, a null head under a non-zero count, an expiry exactly at the tick, a
tail node expiring behind a surviving first one, all of them expired, and a zero count with nodes;
random cases re-roll the rest. Eight mutants plant a dropped queue gate, a brightness that never
rises, a missing per-node row step, a missing `(line*25)/2` term, an expiry comparison flipped to
`<=`, a head left pointing at a retired node, skipped line frees and a freed node left linked; each
one was caught at 200 cases and at `--count 1` on seeds 1, 777 and 4242.