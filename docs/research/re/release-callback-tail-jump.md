# The second release invoker's tail jump, `FUN_00469370`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x469370 0x4693aa` on 2026-12-21.  The oracle is
`tools/emu/release_callback_tail_jump.py`; it runs game.exe's own code with no
files and no MPQs:

```sh
cd tools/emu && .venv/bin/python release_callback_tail_jump.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00469370` | `release_callback_tail_jump` | No arguments.  Reads `DAT_007a6f8c`, the release-side handler `FUN_004694a0` installs for control key `0x102`; null returns, a stored pointer goes to `IsBadCodePtr` and, when that fails, reports line `0x375` and exits `-1`; good code is tail-jumped into | not ported |

## `FUN_00469370` (`release_callback_tail_jump`)

58 bytes:

```
00469370  MOV  EAX,[0x007a6f8c]         ; the release-side handler slot
00469375  TEST EAX,EAX
00469377  JZ   0x004693a9               ; nothing installed: return
00469379  PUSH EAX
0046937a  CALL dword ptr [0x006cc34c]   ; IsBadCodePtr through the import
00469380  TEST EAX,EAX
00469382  JZ   0x004693a3               ; good code: jump
00469384  PUSH 0x375
00469389  CALL 0x00408090               ; gives back a site dword
0046938e  PUSH EAX
0046938f  PUSH 0x6cc837                 ; the name, a byte that is NUL
00469394  CALL 0x00408a60               ; the fatal report
00469399  ADD  ESP,0xc
0046939c  PUSH -0x1
0046939e  CALL 0x00681e09               ; does not return
004693a3  JMP  dword ptr [0x007a6f8c]   ; into the handler
004693a9  RET
```

The function has no frame and no argument of its own: the constant `0x375` is what
this site carries into the reporter, and `ADD ESP,0xc` at `0x469399` clears the
three words the report path pushed, which puts `ESP` back where the call entered.
The last two instructions are the point of the function — the handler is entered
with the stack the invoker itself was entered with, so whatever the dispatcher's
caller arranged arrives at the handler, and the handler's answer comes back in
`EAX` to that caller.

[release-callback-dispatch.md](release-callback-dispatch.md) documents the pair
this function belongs to.  `FUN_0044c520` (`release_callback_dispatch`) selects
between two no-argument invokers on the unsigned word at the record's `+0xa`: 1
reaches `FUN_004692f0` (`release_callback_invoker`, pointer `DAT_007a6b14`,
constant `0x35d`), 2 reaches this one, and anything else reaches neither.
`FUN_004694a0` fills both slots from the 114-record table at `0x7a6f90` that
[controls.md](controls.md) describes as `{i32 function, u16 key, i32 slot}`: for
the row whose key is `0x102` it stores the release field of the triple at
`0x712698` into `DAT_007a6f8c`.

Callers (XrefsTo, measured 2026-12-21): one site, `FUN_0044c520` at `0x44c547`,
an unconditional call.

## The oracle

`tools/emu/release_callback_tail_jump.py` scripts three callback slots per case —
`DAT_007a6f8c`, the word-1 release pointer `DAT_007a6b14` and the press pointer
`DAT_007a7410` — so a slot mix-up has a value to collide with.  `IsBadCodePtr` is
scripted through its import slot at `0x6cc34c`, the three report callees
(`0x408090`, `0x408a60`, `0x681e09`) are replaced by recording stand-ins, and each
of the three marker addresses gets a stub-slot handler, since jumping into the
STUB region lands in emu's own return machinery.  The site
helper reads one word and the reporter two, and neither stand-in pops any: the
site helper's word stays under the reporter's two until the caller's
`ADD ESP,0xc` drops all three, so the report path balances to the entry `ESP` on
its own.

Each case checks the event log — the pointer handed to `IsBadCodePtr`, the line
the site helper receives, the name and the site dword of the report, the exit
code, and for a jumped-into handler the marker and the word at the top of the
stack, which is the dispatcher's return sentinel on the real tail jump — plus
`EAX`, the `ESP` the call leaves and the incoming `EBX`, `EDX`, `ESI` and `EDI`.
The body the oracle reads is compared byte for byte against the exe before any
case runs, so a patched exe claims nothing.

The seven fixed cases hold the null slot with each of its two neighbours filled,
the null slot with both neighbours empty, a good pointer in each of two slots and
a bad one in each of two.  The random cases draw the three slots and a random
check answer.  Ten mutants are planted in the model: `null_check_dropped`,
`jumps_before_the_check`, `reads_the_sibling_slot`, `reads_the_press_slot`,
`bad_answer_ignored`, `sibling_constant`, `report_text_wrong`,
`site_dword_dropped`, `report_without_the_exit` and `the_jump_is_a_call`.  The
run prints `ok: 32 cases for FUN_00469370 release_callback_tail_jump`, one
`caught FUN_00469370.<claim>` line per mutant and `mutants ok`; `--count 1` gives
the seven fixed cases with the same ten mutants.