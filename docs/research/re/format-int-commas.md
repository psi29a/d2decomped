# FUN_00525fb0 — `format_int_commas`

One of the four number formatters tbl-strings.md "Number formatting" lists; it is
the signed sibling of `FUN_00525350` (unsigned dwords) and `FUN_00525490` (int64).
The range 0x525fb0..0x5260fd holds 331 bytes with three stack words — an output
buffer in units, a signed value, and a capacity measured in the same units — ending
in two `RET 0xc` exits: the formatted result (0x5260b8) and the fallback star
(0x5260f8). XrefsTo on 2026-12-15 found a single caller, `FUN_0048a990`, which
reaches it at three sites (the direct call at 0x48af6f plus two tail jumps) and
passes the capacity 0x80 at each site; the assert path below is unreachable from callers.

## The capacity gate

    00525fc4  CMP EBX,2            ; signed: above 2 continues
    00525fd3  JG  0x00525ff4       ; ...at or below it the diagnostic pair runs
    00525fd5  PUSH 0x4b9 / CALL FUN_00408090   ; assert with line 0x4b9
    00525fe0  PUSH 0x6cc837 / CALL FUN_00408a60; report the file string and marker
    00525fed  PUSH -0x1 / CALL FUN_00681e09    ; exit(-1)

Stock execution stops at `exit`; under emu the hook returns, the main path reloads
EAX from the stack with the registers intact, and the formatter's output follows.
The oracle records the diagnostic events and models both phases.

## Sign, conversion, budget

A negative value (signed) writes U+002D at unit zero, moves the cursor one unit
(`ADD EDI,2`), drops one from the capacity word (`SUB EBX,1`) and negates the
value; then `FUN_00687605` converts it through the native decimal converter with
radix 10. INT_MIN is the one input where the unsigned magnitude (0x80000000) makes
the converter itself emit "-2147483648", so the output carries a second dash
before the digits — the same quirk tbl-strings.md documents for `FUN_00525490`'s
INT64_MIN path.

The string length n drives the comma count through the 0x55555556 reciprocal
(division by three): q = (n-1)//3 and total = n + q units for the digits plus one
slot each for commas, computed at 0x526033..0x526044. An empty conversion result
(or total below 1) exits to the fallback. The gate then compares total
against the capacity word minus one reserved slot, and minus one more only when
the value is negative (for value=5 and capacity=3 the width is 2 and "5" is
formatted; the same capacity with a negative value falls back):

    0052604b  ADD EBX,-1
    00526050  CMP EAX,EBX / JGE    ; not enough room: the fallback

## The two exits

Fallback: the constant "*" at 0x6d5830 goes through `FUN_00526320` (utf8_to_units)
into a scratch buffer and lands at the cursor position via `FUN_005267e0`
(wide_copy), so a negative value whose digits do not fit can still produce "-*".

Formatted walk: a zero sentinel is stored at unit total, then the rightmost digit
is written one unit lower, each following digit one unit further lower. A comma is
inserted one slot below each group of three digits while more than three digits remain and
a slot is left (0x526078..0x52609e).

## Oracle

`tools/emu/format_int_commas.py` plants a filler pattern over the output window,
hooks the assert pair, the report and the exit, runs one case per call and diffs
the event list and the exact unit window against a Python model. The fixed cases returned by `fixed_cases()` cover "0", "-7", the no-comma length three, both comma counts, INT_MAX,
INT_MIN's unsigned magnitude, capacities on each side of the gate in units, an
assert case with a negative budget, and "-*" from (-5, 2); random cases then draw
dwords against small or large capacities. The nine mutants — a comma after two
digits, a skipped comma slot, a missing sentinel, a dropped sign phase, an
unadjusted signed budget, the converter read as unsigned for negatives, a wrong
fallback marker, an unsigned capacity gate and a left-to-right walk — were each
caught at seed 1 over 300 cases. Measured 2026-12-15 on game.exe sha256
631066c1…adaaf.

d2d: `d2d::tbl::format_int_commas` (`components/tbl/number_text.cpp`), on the
Hireling screen's values as `FUN_0048a990` passes them; `tests/test_number_text.cpp`
holds the oracle's fixed cases.