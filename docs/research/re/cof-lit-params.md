# cof_lit_params — FUN_004dbb80 (game.exe 1.14d)

`FUN_004dbb80` (0x4dbb80..0x4dbcef, RET 0x10 with four stack arguments,
plus inputs in EAX, EDX and ESI) fills the "lit " part of a cel request
from a record table and returns 1, or 0 when the record holds no entry
for the type byte. gfx.md:136 lists it among the pieces of the cel
request build (`cof_build_params` FUN_004db7b0, GfxUtil.cpp); the sole
caller FUN_004dbcf0 passes the output block in ESI and the type byte
lives at out+5. Arguments: A1 a small index, A3 a buffer whose first
word is sign-extended into out+0xc, A2 a struct whose +0x10 goes to
out+0x18, A4 a small index.

```asm
EAX == 0    assert chain (FUN_00408090 with line 0x3e2, FUN_00408a60
            with the string at 0x6cc837, FUN_00681e09 with -1), then
            falls through into the body; the EDX == 0 variant (0x3e3)
            would loop, and the fixtures keep EDX non-null
head        out+0xc = (short)[A3] sign-extended; out+0x10 = A1;
            out+0x8 = 1; out+0x1c = 0x7c8920[out+5]; out+0x20 = "lit ";
            out+0x18 = [A2+0x10]; out+0x28 = EAX
record      record = [EDX+0x14]; count = the byte at record+0; entries
            at record+0x1c with a 9-byte stride; an entry byte of 0x10
            or more runs the assert (0x3fb, avoided); the first entry
            equal to out+5 is the match. No match (or count 0): return 0
            with the fields written so far
match       out+0x24 = 0x7c8980[A1]; the data byte at
            [A3 + A4*16 + out+5 + 4] is saved; A1 of 0 or 0xc takes the
            default path: query FUN_004638a0 with out+0xc, and when it
            answers 0 the param call is skipped and out+0x20 keeps
            "lit "; otherwise the saved byte is the value. Else the
            saved byte is the value; then FUN_00664930(out+0xc, out+5,
            value) answers into out+0x20
tail        token_pad FUN_004da720 copies from the match +5 into a stack
            slot whose dword lands in out+0x28; out+0x1c, out+0x18 and
            the token must be non-null (asserts 0x425/0x426/0x427,
            avoided); out+0x20 or out+0x24 of 0 become "xxx "; return 1.
```

The return value is meaningful: 1 with the match filled in, 0 on the
no-match path with the head fields written. The default path is the
"lit " case the caller names the function for: the query gates whether
FUN_00664930 runs, and a 0 answer leaves out+0x20 on "lit ".

## Oracle

`tools/emu/cof_lit_params.py` runs the function with the four stack
arguments and the EAX, EDX, ESI registers. Fixtures per case: the output
block (the type byte at +5, a decoy at +4), the holder and record (the
count byte plus the entries), the A3 buffer (a byte pattern with the
scripted word overlaid at +0), the A2 struct, and the two table slots at
0x7c8920/0x7c8980 seeded per case (zero-initialized .data at load). The
six callees are hooked as recorders; the token hook writes its scripted
dword to its out pointer. The observables are the logged calls, the
eight output fields (+0x8..+0x28) and the return value. 14 fixed cases;
16 planted model defects, each caught by `--mutation-check` at the
default count and at `--count 1`. Trace 2026-12-16.
