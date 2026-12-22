# str_token — FUN_00413b80 (game.exe 1.14d)

`FUN_00413b80` (0x413b80..0x413cdb, stdcall RET 0x14 with five stack
arguments) splits a string at separator characters, keeps a quoted span
whole when the separator string contains a quote character, and advances
the cursor. It is the `str_token` row in names.tsv:91; storm-cmd.md:87
runs it with the chat separator set `" ,;\"\t\n\r\x1a` from 0x6fcc4c.
Arguments: A0 the cursor slot (a `char**`), A1 the output buffer, A2 the
buffer size, A3 the separator string, A4 an optional quoted-flag out.

```asm
entry mask     needs A0, *A0 and A3 non-null, and A1 != 0 or A2 == 0;
               a missing bit calls the error reporter FUN_0041c340(0x57)
               and returns without writing (0x413b8b..0x413bb7)
quote mode     f = str_find_char(A3, '"') non-null (FUN_00413490,
               stdcall RET 8, runs as game.exe's own code)
leading scan   while *cursor is a separator, step (0x413be3..); in quote
               mode a '"' sets S = Q = 1, steps past the quote and
               breaks into the main loop
main loop      per character c (0x413c1d..):
                 quote mode and c == '"': with the copied count C
                   non-zero and S zero, stop (cursor stays on the
                   quote); else toggle S, set Q = 1, step past the
                   quote, stop when S becomes 0
                 S zero and c a separator (str_find_char(A3, c)):
                   step past it and stop (0x413cb2)
                 copy: when (buffer offset + 1) >= A2 the character is
                   dropped with C unchanged (0x413c8e bounds check);
                   else buffer[offset] = c, offset += 1, C += 1
end            when C < A2: buffer[C] = 0; *A0 = the final cursor
               (past the separator or quote the token stopped on);
               A4 non-null: *A4 = Q. EAX on return is A4, not a result
```

In quote mode (S set) separators are copied like any other character, so
a quoted span survives intact; the toggle at 0x413c57 ends the token on
the closing quote. A quote reached while characters were already copied
and S is zero ends the token with the cursor on the quote. The A1/A2
pair matters: A1 null with A2 non-zero fails the entry mask, while A1
null with A2 zero passes and drops each character at the bounds check
without writing the buffer.

## Oracle

`tools/emu/str_token.py` runs the function with the five stack arguments.
Fixtures per case: the cursor slot (or a null string pointer), the
separator string, an output buffer seeded with 0x5a decoy bytes, and an
optional out slot seeded with a decoy. The error reporter FUN_0041c340
is hooked as a recorder; str_find_char runs natively. The observables are
the logged calls, the cursor slot, the buffer bytes and the out slot.
17 fixed cases; 15 planted model defects, each caught by
`--mutation-check` at the default count and at `--count 1`.
Trace 2026-12-16.