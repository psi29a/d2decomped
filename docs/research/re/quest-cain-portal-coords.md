# FUN_00594360 — `quest_cain_portal_coords`

The Tristram Cain walk (quests-act1.md "Tristram Cain AI") names this function
in its table: "returns the coords while +0x96 and !+0x92". Its only caller is
the Cain NPC think `FUN_005e7130` (call at 0x5e72c2, unconditional); that site
passes a two-dword stack slot and, when the answer is 1, feeds the pair into a
follow-up request through `FUN_005dc5c0`. quests.md records the quest lookup as
`FUN_00543640(game, quest)` — ECX the game context inherited by the caller, EDX
the internal quest number — with the data block at record +0x18. Internal quest
number 4 is the Tristram Cain rescue: `quest_cain_spot.py` already uses the same
record for the spot note and the take, and quests-act1.md's field table maps this
data block's bytes:

| offset | meaning (quests-act1.md)            |
|--------|--------------------------------------|
| +0x92  | Cain done walking                    |
| +0x96  | camp-side Cain portal exists         |
| +0xa8 / +0xac | portal x / y                  |

## The disassembly (0x594360..0x5943ac, one stack argument, `ret 4`)

| Address   | Instruction                            | Reading                                          |
|-----------|----------------------------------------|--------------------------------------------------|
| 0x594360  | `PUSH EBP` / `MOV EBP,ESP`             | frame for the argument at [EBP+8]                 |
| 0x594363  | `MOV EDX,4` / `CALL 0x543640`          | quest record 4; ECX stays the caller's game       |
| 0x59436d  | `TEST EAX,EAX` / `JZ`                  | no record: fail                                  |
| 0x594371  | `CMP byte [EAX+9],0` / `JZ`            | the record's intro byte must be nonzero           |
| 0x594377  | `MOV EAX,[EAX+0x18]`                   | the data block                                    |
| 0x59437a  | `CMP byte [EAX+0x96],0` / `JZ`         | camp-side portal must exist                       |
| 0x594383  | `CMP byte [EAX+0x92],0` / `JNZ`        | done-walking flag must be clear                   |
| 0x59438c  | `MOV EDX,[EAX+0xA8]` ... `[ECX+4],EAX` | portal x/y to [out] and [out+4]                   |
| 0x5943a0  | `MOV EAX,1` / `POP EBP` / `RET 4`      | success; the fail path answers 0                  |

Both exits go through `ret 4`, so the callee cleans up its one stack argument.
The sibling `FUN_005943b0` (portal creation in the same walk) reads the record's
data fields +0x95/+0x98, and `FUN_005945f0` sets the done-walking byte +0x92.

## The oracle

`tools/emu/quest_cain_portal_coords.py` hooks `FUN_00543640` to answer a scripted
record pointer (or 0), scripts the record's intro byte and the data block's two
gate bytes plus its coordinate dwords, pre-fills the out buffer with a sentinel,
and checks the returned EAX, both written dwords, the untouched sentinel on the
fail paths, the getter's ECX/EDX pair `(game, 4)`, the post-call ESP and the
callee-saved registers. Fixed cases cover each gate combination plus random
padding up to `--count` (default 60). Six planted defects — dropped record gate,
intro byte ignored, camp-portal flag inverted, done-walking flag ignored, x/y
swapped and success answering 0 — each diverge on a fixed case.