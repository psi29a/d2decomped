# FUN_005a43b0 — `event_five_missile_forward`

The gated forwarder of monster event 5 ("it makes a missile", the monsters.md
mode-5 row at monsters.md:484). Its one caller is `FUN_0059fa30`, calling from
0x59feac (XrefsTo, re-run 2026-12-17). It takes ECX and a pointer in EDX plus
one stack word x above the return address; the callee cleans that word (`ret 4`).

## The disassembly (0x5a43b0..0x5a43d2)

| Address  | Instruction                       | Role                                          |
|----------|-----------------------------------|-----------------------------------------------|
| 0x5a43b0 | `push ebp; mov ebp,esp`           | frame                                        |
| 0x5a43b3 | `test edx,edx; jz end`            | a null EDX skips the forward                  |
| 0x5a43b7 | `cmp dword [edx],1; jnz end`      | the first dword of the EDX block must be 1    |
| 0x5a43bc | `mov eax,[ebp+8]; test; jz end`   | a null x skips the forward                    |
| 0x5a43c3 | `push ebx; push 5; push eax`      | saves the incoming EBX, then event 5 and x    |
| 0x5a43c7 | `push ecx; mov ebx,edx`           | ECX as a fourth stack word; the flag-word pointer into EBX for the runner |
| 0x5a43ca | `call FUN_005a4270`               | the monster hook runner at 0x5a4270          |
| 0x5a43cf | `pop ebx; pop ebp; ret 4`         | restores EBX, drops x, answers with EAX       |

The runner pops three words (`ret 0xc`) — as seen from the callee they are ECX's
value, x and 5, in that order — so the saved-EBX word stays under them until the
POP above; monsters.md:468 "run by `FUN_005a4270` ... with the monster's flag 8
passed along" describes this call (the runner has no names.tsv row yet, so it is
cited by address). The unconditional twins sit right below in the same family:
`object_blast_3` at 0x5a4390 pushes the same four words with event 3 and a null
second word, and the twin at 0x5a43a0 does the same with event 4; both end with
a plain `RET`, this one cleans its stack word. EAX carries the runner's answer
out on a forwarded call; on the skipped paths nothing touches EAX.

## The oracle

`tools/emu/event_five_missile_forward.py` hooks FUN_005a4270 with a distinct
random answer per case and compares the three-word call tuple, EAX (the answer
on a forwarded call, 0 on a skipped one), EBX (the saved object must come back),
ESP, EIP at RET_MAGIC and the untouched flag word. Five fixed cases pin each gate
and a second forwarding shape; random words and data words fill out to `--count`.

```
cd tools/emu && .venv/bin/python event_five_missile_forward.py --exe /path/to/game.exe --mutation-check
```

The eight mutants (`null_edx_test_dropped`, `word_one_test_dropped`,
`x_null_test_dropped`, `event_wrong`, `first_arg_swapped`, `second_arg_wrong`,
`ebx_save_dropped`, `ret_word_wrong`) are each caught at the default count and
at `--count 1` (run of 2026-12-17).