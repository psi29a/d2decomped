# Screen state release and control clear `FUN_0043a650`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x43a650..0x43a72e` with `objdump -d`, 2026-12-09. `XrefsTo 0x43a650` found one
call site, `0x43b4ea` inside the unnamed FUN_0043b4c0 (measured 2026-12-09), which builds a
character list through FUN_0043adb0 first — [char-select.md](char-select.md) documents that
neighbour. The name below is the one the tracing agent chose; `control_set_hidden` (`FUN_004f9740`)
is already named in names.tsv, and the other four callees are cited by address because names.tsv
has no row for them.

```sh
cd tools/emu
.venv/bin/python screen_state_teardown.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043a650` | `screen_state_teardown` | no frame, no RET of its own (two tail jumps): when `DAT_00779dc0` is non-zero it releases the handle stored at `+0x338` through `FUN_005041b0` while the word at `+0x334` reads zero, reports code `0x2a1` with EDX = `0x6d4dbc`, then zeroes that global; afterwards it empties three text-box globals and clears five control flags in a fixed order, hides one control, and picks a tail from the word FUN_00408f20 returns. XrefsTo: 1 site (measured 2026-12-09) | no counterpart found in the tree |

## The disassembly

```text
0043a650 MOV ECX,DS:[0x779dc0]     ; the screen object; the only global this function writes
0043a656 TEST ECX,ECX / 0043a658 JE 0043a692   ; nothing held -> straight to the clears
0043a65a CMP DWORD [ECX+0x334],0 / 0043a661 JNE 0043a677   ; a zero word means "still open"
0043a663 MOV EAX,[ECX+0x338]      ; the handle stored in the object
0043a669 PUSH 1 / 0043a66b PUSH EAX
0043a66c CALL 0x5041b0            ; release(handle, 1), ECX still the object; RET 8
0043a677 PUSH 0 / 0043a679 PUSH 0x2a1
0043a67e MOV EDX,0x6d4dbc         ; a string in .rdata travels in EDX
0043a683 CALL 0x40b3c0            ; diagnostic (code 0x2a1, second stack word 0); RET 8
0043a688 MOV DS:[0x779dc0],0      ; the release is one-shot
0043a692 MOV ECX,DS:[0x779b60] / CALL 0x4fb6a0   ; three boxes emptied (chatdlg.md uses this callee)
0043a69d ... 0x7799f0 ...         ; same helper
0043a6a8 ... 0x779c70 ...         ; same helper
0043a6b3 MOV ECX,DS:[0x7799f4] / XOR EDX,EDX / CALL 0x4f96f0   ; five control flags cleared with EDX = 0
0043a6c0 ... 0x779c68 ...         ; same callee: char-select.md measures FUN_004f96f0(button, 0)
0043a6cd ... 0x7799f8 ...
0043a6da ... 0x779a1c ...
0043a6e7 ... 0x779b64 ...
0043a6f4 MOV ECX,DS:[0x779d94] / XOR EDX,EDX / CALL 0x4f9740   ; control_set_hidden
0043a701 CALL 0x408f20            ; a word in EAX selects the tail (no argument)
0043a706 XOR EDX,EDX / 0043a708 TEST EAX,EAX / 0043a70a JE 0043a724   ; unsigned-free test on the word
0043a70c MOV ECX,[0x779c80] / CALL 0x4f96f0
0043a717 MOV ECX,[0x779d90] / XOR EDX,EDX / JMP 0x4f96f0        ; tail: second flag clear
0043a724 MOV ECX,[0x779c78] / JMP 0x4f9740                      ; tail: control_set_hidden
```

## What it does

Two halves. The first is a guarded release of the object in `DAT_00779dc0`: its word at `+0x334`
acts as an "already closed" flag, so a zero word releases the handle at `+0x338`, and a diagnostic
carrying code `0x2a1` runs on both readings of that word. The global is then cleared, which makes
the release one-shot — a second visit skips the block entirely.

The second half is unconditional and pure forwarding: three globals go to `FUN_004fb6a0`, five to
`FUN_004f96f0` with EDX zeroed (that callee sets or clears bit 2 of `+8` depending on the flag, per
names.tsv's `control_set_hidden` row for its sibling at `0x4f9740`), one to `control_set_hidden`,
and finally FUN_00408f20 picks between two tails — two more flag clears when it returns a non-zero
word, `control_set_hidden` on `DAT_00779c78` when it returns zero. EDX is zeroed at `0x43a706`, so
every forwarded call in the second half carries 0 as its flag regardless of which tail runs. None
of the control globals is written here; the function only reads them.

Because the function has no RET, its return goes through whichever helper it tail-called, and the
value left in EAX belongs to that helper rather than to this teardown. The oracle therefore checks
EIP against the harness return marker instead of a return value.

## Oracle

`tools/emu/screen_state_teardown.py` replaces the five callees plus the predicate with stand-ins
that record their arguments and change nothing else, so the observations are the wiring: the guard
on both words of the object, the diagnostic code and its string register, the identity and order of
every forwarded global (each one seeded with a distinct pointer-like value, and shown by index in
the trace), and which tail runs. `DAT_00779dc0` is read back from memory after the call rather than
taken from the case. Fixed cases cover the four combinations of object held and closed flag, plus
both predicate tails; random cases draw from those same extremes.

Five planted bugs are checked — releasing while the open word is set, never releasing the handle,
reporting a different code, swapping two consecutive flag clears, dropping the release block along
with its write to the global. Each mutant removes one behaviour its name states, and the fixed
cases catch each of them at `--count 1` as well as on the default run.
