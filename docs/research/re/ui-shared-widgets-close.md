# FUN_00453ee0 — `ui_shared_widgets_close`

The panels' shared teardown: ui-widgets.md:147 lists it under "Nothing to port"
as "the panels' shared button and spinner objects destroyed as one shuts", and
npc-talk.md:156 already steps through its order. The function takes no
arguments (plain `RET`, ESI saved around the body) and works entirely on eight
globals in 0x7a279c..0x7a27b4 plus the answer slot at 0x7a2a68. Ten call sites
measured by XrefsTo 2026-12-27: four inside the panel-close dispatcher
`FUN_00455ae0` (menu.md's 0x19/0x1a close, "0x1a without `FUN_00453ee0`"), one
in `FUN_00456d80`, two in `FUN_00454150` and three unnamed.

## The disassembly (0x453ee0..0x453fb1)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x453ee0..0x453ef7 | `CMP dword ptr [0x7a27b4],ESI` → non-zero: `MOV EDX,1` / `MOV ECX,EDX` / `CALL FUN_0046aa20` / clear | the key set flag at 0x7a27b4 releases through `ui_keyset_toggle` (names.tsv's 0046aa20) with both flags 1 — the release direction its row describes — and clears itself |
| 0x453efd..0x453f14 | `[0x7a27a8]` non-zero: `MOV EDX,[EAX]` (vtable) / `MOV EAX,[EDX+0x2c]` / `CALL EAX` with ECX the object / `MOV [0x7a2a68],EAX` / reload `[0x7a27a8]` | the query before any free (npc-talk.md:156's "its vtable slot 0x2c result goes to `[0x7a2a68]`"): the object answers and the answer is stored; the object word is reloaded afterwards because a callee may have changed it |
| 0x453f19..0x453f2d | `[0x7a27a0]` non-zero: `CALL FUN_004b8020` with ECX the box / reload `[0x7a27a8]` / clear | the box close — the same call every NPC-menu row of names.tsv makes (`npc_menus_close`, `hire_list_close`) — then the 0x7a27a8 word is reloaded again |
| 0x453f33..0x453fb1 | for each of `[0x7a27a4]`, `[0x7a27a8]` (the reloaded value), `[0x7a27ac]`, `[0x7a27b0]`: non-zero takes `EAX = [[obj]]` (vtable slot 0) with `PUSH 1` / `CALL EAX` / clear | the four destructors, each with argument 1 on the stack and no caller-side cleanup (`RET 4` callees); the 0x7a27a8 slot is reloaded into EAX after every helper call between (0x453f14, 0x453f28, 0x453f45), so a handler that swaps it changes which object this tail destroys |
| 0x453f94..0x453fb1 | `MOV EAX,[0x7a279c]` / zero → `JMP FUN_004a7a80`; signed `< 1` or `> 4` → plain return; else `JMP FUN_00489880` | the tail selector on 0x7a279c (an untraced word here): zero and the values 1..4 tail-jump to two fixed cleanups, everything else — including a negative signed value — just returns |

There is no SEH frame or security cookie. Every path restores ESI and answers
in EAX only through whatever ran last: on a plain return EAX still carries the
selector word (0x453f94's load is the last write), so the callers that test the
answer after this call (menu.md's close paths) never see it — all ten sites are
bare calls followed by their own work.

## What the oracle covers

`tools/emu/ui_shared_widgets_close.py` (`# gaps-runs: 00453ee0`) plants the
eight globals per case and reuses one set of planted vobjects across cases: an
object word into a vtable whose slot 0 — and, for the queried object, slot
0x2c — holds the address of a trampoline written into the emulator's stub
region, so each virtual call lands in a scripted hook that logs its registers
and stack words. The box-close hook can swap the 0x7a27a8 global mid-run, which
makes the reload after FUN_004b8020 observable: the destroyed object is then
the swapped one. A pure Python model recomputes the event log, the final EAX
(the selector value on a plain return, the tail hooks' planned answer when one
fires), every global's post-run word and the register sentinels. Fixed cases
cover the full chain, the mid-run swap, keyset-only, query-only, box-only, each
selector branch (0, 1..4, 5 and negative) and the empty run. Eleven model-only
mutants — wrong keyset flags, unstored query answer, swapped close/query order,
swapped destructor order, zero destructor argument, in-range selector going
plain, unsigned selector compare, ignored swap, cleared answer slot,
null destructor object, swapped tail targets — each
diverge on a fixed case, so every one is caught at `--mutation-check`'s default
count and at `--count 1` (seeds 777 and 4242).