# FUN_005a5470 — `attack_roll_zero_extra`

A 22-byte wrapper with no stored pointer (`XrefsTo 0x5a5470` finds nothing, so it
is reached only through a computed or table-driven reference this batch did not
chase). Two stack arguments in; the constant 0 goes out as FUN_0057ec10's third;
the roll's answer comes straight back (nothing between call and `ret 0xc` touches
EAX).

## The disassembly (0x5a5470..0x5a5483)

`mov eax,[ebp+0xc]`, `push 0`, `push eax`, `mov eax,[ebp+8]`, `push eax`,
`call FUN_0057ec10`, epilogue. The third argument of the To-hit roll (combat.md's
"caller's third argument is 0") selects the extra derived from attacker kind: 1
for a player, 3 for a monster.

## The oracle

`tools/emu/attack_roll_zero_extra.py` hooks FUN_0057ec10 with a synthetic answer
and checks the forwarded tuple (first, second, 0) plus T257's own return value.
Mutants `third_arg_not_zero`, `args_swapped` and `return_dropped` are each caught
at the default count and at `--count 1`.