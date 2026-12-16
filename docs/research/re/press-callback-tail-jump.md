# The second press invoker's tail jump, `FUN_00469330`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x469330 0x46936a` on 2026-12-14.  The oracle is
`tools/emu/press_callback_tail_jump.py`; it runs game.exe's own code with no files
and no MPQs:

```sh
cd tools/emu && .venv/bin/python press_callback_tail_jump.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00469330` | `press_callback_tail_jump` | No arguments.  Reads `DAT_007a7410`, the press-side handler `FUN_004694a0` installs for control key `0x102`; null returns, a stored pointer goes to `IsBadCodePtr` and, when that fails, reports line `0x369` and exits `-1`; good code is tail-jumped into | not ported |

## `FUN_00469330` (`press_callback_tail_jump`)

58 bytes:

```
00469330  MOV  EAX,[0x007a7410]         ; the press-side handler slot
00469335  TEST EAX,EAX
00469337  JZ   0x00469369               ; nothing installed: return
00469339  PUSH EAX
0046933a  CALL dword ptr [0x006cc34c]   ; IsBadCodePtr through the import
00469340  TEST EAX,EAX
00469342  JZ   0x00469363               ; good code: jump
00469344  PUSH 0x369
00469349  CALL 0x00408090               ; assert_caller_address: gives back a site dword
0046934e  PUSH EAX
0046934f  PUSH 0x6cc837                 ; the name, a byte that is NUL
00469354  CALL 0x00408a60               ; the fatal report
00469359  ADD  ESP,0xc
0046935c  PUSH -0x1
0046935e  CALL 0x00681e09               ; does not return
00469363  JMP  dword ptr [0x007a7410]   ; into the handler
00469369  RET
```

The function has no frame and no argument of its own: the constant `0x369` is what
this site carries into the reporter, and `ADD ESP,0xc` at `0x469359` clears the
three words the report path pushed, which puts `ESP` back where the call entered.
The last two instructions are the point of the function — the handler is entered
with the stack the invoker itself was entered with, so whatever the dispatcher's
caller arranged arrives at the handler, and the handler's answer comes back in
`EAX` to that caller.

[press-callback-dispatch.md](press-callback-dispatch.md) documents the pair this
function belongs to.  `FUN_0044c4d0` (`press_callback_dispatch`) selects between
two no-argument invokers on the unsigned word at the record's `+0xa`: 1 reaches
`FUN_004692b0` (`press_callback_invoker`, pointer `DAT_007a7414`, constant
`0x350`), 2 reaches this one, and anything else reaches neither.  `FUN_004694a0`
fills both slots from the 114-record table at `0x7a6f90` that
[controls.md](controls.md) describes as `{i32 function, u16 key, i32 slot}`: for
the row whose key is `0x102` it stores the press field of the triple at
`0x712698` into `DAT_007a7410` and the release field into `DAT_007a6f8c`.

Callers (XrefsTo, measured 2026-12-14): one site, `FUN_0044c4d0` at `0x44c4f7`,
an unconditional call.

## The oracle

`tools/emu/press_callback_tail_jump.py` scripts three callback slots per case —
`DAT_007a7410`, the word-1 pointer `DAT_007a7414` and the release pointer
`DAT_007a6f8c` — so a slot mix-up has a value to collide with.  `IsBadCodePtr` is
scripted through its import slot at `0x6cc34c`, the three report callees
(`0x408090`, `0x408a60`, `0x681e09`) are replaced by recording stand-ins, and each
of the three marker addresses gets a stub-slot handler, since jumping into the
STUB region lands in emu's own return machinery.  A stand-in reports with the
argument count the `ADD ESP,0xc` implies: two words for the reporter and none for
`assert_caller_address`, so the report path balances to the entry `ESP` on its own.

Each case checks the event log — the pointer handed to `IsBadCodePtr`, the line
the formatter receives, the name and the site dword of the report, the exit code,
and for a jumped-into handler the marker and the word at the top of the stack,
which is the dispatcher's return sentinel on the real tail jump — plus `EAX`, the
`ESP` the call leaves and the incoming `EBX`, `EDX`, `ESI` and `EDI`.

The seven fixed cases hold the null slot with each of its two neighbours filled,
the null slot with both neighbours empty, a good pointer in each of two slots and
a bad one in each of two.  The random cases draw the three slots and a random
check answer.  Ten mutants are planted in the model: `null_check_dropped`,
`jumps_before_the_check`, `reads_the_sibling_slot`, `reads_the_release_slot`,
`bad_answer_ignored`, `sibling_constant`, `report_text_wrong`,
`site_dword_dropped`, `report_without_the_exit` and `the_jump_is_a_call`.  The
run prints `ok: 32 cases for FUN_00469330 press_callback_tail_jump`, one
`caught FUN_00469330.<claim>` line per mutant and `mutants ok`; `--count 1` gives
the seven fixed cases with the same ten mutants.