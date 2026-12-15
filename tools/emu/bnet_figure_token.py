# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00446d90 (bnet_figure_token) on game.exe 1.14d, against a model read off its disassembly.

    cd tools/emu && .venv/bin/python bnet_figure_token.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00446d90

The function takes EAX a Battle.net text, EDX the user's flags and EDI a 0xb4-byte
user record, and comes back with the figure token in AL (both callers keep AL alone:
`MOV BL,AL` at 0x447fe3 in FUN_00447fd0 and `MOV byte ptr [EBP+0xb],AL` at 0x449126
in FUN_00449050, which is also where the record is built - 0xb4 bytes from
FUN_0040b380, zeroed by FUN_00681ef0, with the user name copied to +4).

The order of the work (disassembly 0x446d90..0x447190 plus the two tables behind it,
Ghidra 2026-12-14):

  - the prologue sets the token to 7 and zeroes the record's word at +0x8a;
  - the flag ladder: bit 1 sends the run to the product switch with the token 0x13,
    and otherwise bit 3 gives 0x14, bit 0 gives 0x12, bit 2 gives 0x17 and
    0x101000 gives 0x15, each of those four leaving at once;
  - a text shorter than 4 characters leaves with the token 7, else the run carries
    the "unflagged" mark EBX = 1 that later gates the class answer;
  - the first dword of the text is stored at +0 and switched on. JSTR, STAR and
    SSHR give 0xd, SEXP 0xe, W2BN 0xf, CHAT 0x16, DRTL, DSHR and DTST 10, W3XP and
    WAR3 0x10, and those tokens land only with the mark. Any other product writes
    UNKN over +0, copies the record's name from +4 to +0x36 and sets the token 7;
  - D2XP, D2DV and D2ST take the parse path. A zero byte at text+4 leaves with the
    token 0x18 when the token is still 7, UNKN over +0 and the name copy. The guard
    `strlen(text) - 4 > 0` at 0x446eb2 stands in front of the fatal assert of line
    0x579 (0x408090, then 0x408a60 with DAT_006cc837, then 0x681e09(-1)); with a
    NUL-terminated text of 4 characters text+4 is that terminator, so the assert
    needs a text whose terminator sits shorter than 4 while text+4 still reads a
    byte. The cases here stay away from it and the assert is documented instead.

The parse then reads the realm up to the first comma into +0x46 and the character
name up to the next one into +0x36, both NUL-terminated, skips a word through
FUN_006bbf20, takes 11 look bytes to +0x66 with the five behind them at 0xff, and
when that first look byte is set the class (the byte at text minus 1, +0x86), 11
tint bytes to +0x76 with their five at 0xff, the level byte as a word at +0x88, the
character flags word at +0x8a with its bits 2, 3, 5 and 6 as dwords at +0xa0, +0xa4,
+0xa8 and +0xac, a word at +0x8c and three bytes at +0x94..+0x96 where 0xff counts
as 0. With the mark, a class answer follows: clear bit 2 or bit 3 gives the class
byte, and with both set classes 0, 1, 6 and 9 give 9 and the rest 8 (the two-entry
jump table at 0x447190 over the byte table at 0x447198).

The tail, reached by each exit but the marked parse run, writes the 16 look bytes as
0 with byte 1 kept at 1 and the 16 tint bytes as 0xff. So a flagged user (bit 1)
keeps the fields it parsed and gives the default look.

FUN_006bbf20 is the two-byte reader: ((second & 0x7f) << 7) | (first & 0x7f), and
the caller steps two bytes whatever the pair holds.

The claims, run against game.exe's own code: the token ladder and each product's
token, the default token, the two length gates, the product stored at +0, the UNKN
store and name copy, the realm and name copies with their terminators, the word
reader's mask, the 11-byte look and tint runs with their 0xff remainders, the
look-zero branch, the class minus one, the level byte, the four flag dwords, the
class answer's three arms and its set {0, 1, 6, 9}, the three trailing bytes with
their 0xff collapse, and the tail's three details.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x446D90
NAME = "bnet_figure_token"
CALL_LIMIT = 200000
GUARD = 0x20                          # bytes behind the record nothing may write

PRODUCT = 0x00
USER_NAME = 0x04
REALM = 0x46
CHAR_NAME = 0x36
LOOK = 0x66
TINT = 0x76
CLASS = 0x86
LEVEL = 0x88
CFLAGS = 0x8A
TRAIL_WORD = 0x8C
THREE = 0x94
BIT2 = 0xA0
BIT3 = 0xA4
BIT5 = 0xA8
BIT6 = 0xAC
RECORD_SIZE = 0xB4

# The doc reads each product immediate as a big-endian word, so the text carries the
# four bytes the other way round: 0x43484154 is CHAT and reads "TAHC" in the text.
UNKN = 0x554E4B4E
D2XP, D2DV, D2ST = 0x44325850, 0x44324456, 0x44325354
CHAT = 0x43484154
TOK_DEFAULT = 7
PRODUCTS = {
    0x4A535452: ("JSTR", 0x0D),
    0x53544152: ("STAR", 0x0D),
    0x53534852: ("SSHR", 0x0D),
    0x53455850: ("SEXP", 0x0E),
    0x5732424E: ("W2BN", 0x0F),
    0x43484154: ("CHAT", 0x16),
    0x4452544C: ("DRTL", 0x0A),
    0x44534852: ("DSHR", 0x0A),
    0x44545354: ("DTST", 0x0A),
    0x57335850: ("W3XP", 0x10),
    0x57415233: ("WAR3", 0x10),
    D2XP: ("D2XP", None),
    D2DV: ("D2DV", None),
    D2ST: ("D2ST", None),
}
PARSE_PRODUCTS = (D2XP, D2DV, D2ST)
NINE_CLASSES = (0, 1, 6, 9)

CLAIMS = (
    "initial_token_six",
    "flag_bit_one_token",
    "flag_bit_three_token",
    "flag_bit_zero_token",
    "flag_bit_two_token",
    "flag_101000_token",
    "short_text_bound",
    "product_not_stored",
    "chat_token",
    "d2_group_token",
    "str_token",
    "sexp_token",
    "w2bn_token",
    "war3_token",
    "unknown_product_stored",
    "unknown_name_copy_dropped",
    "no_character_token",
    "no_character_token_unconditional",
    "realm_unterminated",
    "name_unterminated",
    "word_reader_plain",
    "appearance_count_ten",
    "appearance_fill_zeroed",
    "appearance_zero_ignored",
    "class_raw_byte",
    "level_from_word",
    "flag_bit_two_three_swapped",
    "flag_bit_five_six_moved",
    "class_adjust_when_flagged",
    "class_nine_set_wrong",
    "class_above_nine_nine",
    "trailing_ff_kept",
    "tail_byte_one_zero",
    "tail_tints_zeroed",
    "tail_count_fifteen",
    "tail_runs_when_plain",
)


def word_bytes(value):
    """The pair FUN_006bbf20 reads back as `value`."""
    return bytes((value & 0x7F, (value >> 7) & 0x7F))


def text_len(text):
    """The C length: the bytes up to the first zero."""
    end = text.find(0)
    return len(text) if end < 0 else end


def byte_at(text, index):
    """The text's byte, with the terminator standing in past its end."""
    return text[index] if index < len(text) else 0


def scan(text, start):
    """The first comma at or after `start`; the run has no bound of its own."""
    stop = start
    while byte_at(text, stop) != 0x2C:
        stop += 1
        if stop > len(text):
            raise SystemExit("case text carries no comma for the parse to stop at")
    return stop


def chunk(text, pos, count):
    """`count` bytes from `pos`, zero-filled where the text runs out."""
    return (text[pos:pos + count] + bytes(count))[:count]


def read_word(text, pos, claim=None):
    """FUN_006bbf20: the two bytes' low 7 bits, the second one above."""
    if claim == "word_reader_plain":
        return byte_at(text, pos) | (byte_at(text, pos + 1) << 8)
    return ((byte_at(text, pos + 1) & 0x7F) << 7) | (byte_at(text, pos) & 0x7F)


def d2_text(prod, realm, name, look, cls_byte, tint, level, cflags, last, three):
    """A D2 text: product, realm, name, then the 33 bytes the parse walks."""
    body = b"\x11\x22" + look + bytes((cls_byte,)) + tint + bytes((level,)) \
        + cflags + last + three
    return struct.pack("<I", prod) + realm + b"," + name + b"," + body


def parse_case(prod=D2XP, flags=0, user=b"user*char", realm=b"us", name=b"hero",
               look=bytes((1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)), cls_byte=1,
               tint=bytes((0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99,
                           0xAA, 0xBB)), level=7, cflags=bytes((0x0C, 0x00)),
               last=bytes((0x34, 0x24)), three=b"\x01\x02\x03"):
    text = d2_text(prod, realm, name, look, cls_byte, tint, level, cflags, last, three)
    return (text, flags, user)


def initial_record(user):
    """What FUN_00449050 leaves in the record before the call: zeroed, name at +4."""
    record = bytearray(RECORD_SIZE)
    record[USER_NAME:USER_NAME + len(user)] = user
    return bytes(record)


def model(text, flags, record, claim=None):
    """What the disassembly says: the token in AL, the 0xb4 record bytes and the
    guard behind them."""
    rec = bytearray(record)
    size = text_len(text)
    token = 6 if claim == "initial_token_six" else TOK_DEFAULT
    plain = 0
    rec[CFLAGS:CFLAGS + 2] = b"\x00\x00"          # the prologue's zeroing

    if flags & 0x02:
        token = 0x14 if claim == "flag_bit_one_token" else 0x13
    else:
        for bit, stock, mutant in ((0x08, 0x14, "flag_bit_three_token"),
                                   (0x01, 0x12, "flag_bit_zero_token"),
                                   (0x04, 0x17, "flag_bit_two_token"),
                                   (0x101000, 0x15, "flag_101000_token")):
            if flags & bit:
                return finish(0x13 if mutant == claim else stock, rec, claim)
        if size < 4:
            return finish(TOK_DEFAULT, rec, claim)
        plain = 1
    if size < (3 if claim == "short_text_bound" else 4):
        return finish(token, rec, claim)

    product = int.from_bytes(text[0:4], "little")
    if claim != "product_not_stored":
        rec[PRODUCT:PRODUCT + 4] = product.to_bytes(4, "little")
    entry = PRODUCTS.get(product)
    if entry is None:
        if plain:
            if claim != "unknown_product_stored":
                rec[PRODUCT:PRODUCT + 4] = UNKN.to_bytes(4, "little")
            if claim != "unknown_name_copy_dropped":
                copy_record_name(rec, record)
            token = TOK_DEFAULT
        return finish(token, rec, claim)
    if entry[1] is None:
        return parse(text, rec, token, plain, record, claim)
    if plain:
        token = {0x16: 0x17 if claim == "chat_token" else 0x16,
                 0x0A: 0x0B if claim == "d2_group_token" else 0x0A,
                 0x0D: 0x0E if claim == "str_token" else 0x0D,
                 0x0E: 0x0F if claim == "sexp_token" else 0x0E,
                 0x0F: 0x0E if claim == "w2bn_token" else 0x0F,
                 0x10: 0x11 if claim == "war3_token" else 0x10}[entry[1]]
    return finish(token, rec, claim)


def copy_record_name(rec, record):
    """The record's name at +4 copied to +0x36, terminator included."""
    name = record[USER_NAME:record.index(0, USER_NAME)]
    rec[CHAR_NAME:CHAR_NAME + len(name) + 1] = name + b"\x00"


def finish(token, rec, claim):
    """The tail: 16 look bytes with byte 1 kept at 1, 16 tint bytes at 0xff."""
    for i in range(15 if claim == "tail_count_fifteen" else 16):
        if i == 1:
            rec[LOOK + 1] = 0 if claim == "tail_byte_one_zero" else 1
        else:
            rec[LOOK + i] = 0
        rec[TINT + i] = 0 if claim == "tail_tints_zeroed" else 0xFF
    return token & 0xFF, bytes(rec), b"\xCC" * GUARD


def parse(text, rec, token, plain, record, claim):
    """D2XP, D2DV and D2ST: the character behind the product."""
    if byte_at(text, 4) == 0:
        if token == TOK_DEFAULT or claim == "no_character_token_unconditional":
            token = 0x17 if claim == "no_character_token" else 0x18
        rec[PRODUCT:PRODUCT + 4] = UNKN.to_bytes(4, "little")
        copy_record_name(rec, record)
        return finish(token, rec, claim)

    stop = scan(text, 4)
    realm = text[4:stop]
    rec[REALM:REALM + len(realm) + 1] = realm \
        + (b"\xFF" if claim == "realm_unterminated" else b"\x00")
    start = stop + 1
    stop = scan(text, start)
    name = text[start:stop]
    rec[CHAR_NAME:CHAR_NAME + len(name) + 1] = name \
        + (b"\xFF" if claim == "name_unterminated" else b"\x00")

    pos = stop + 1                                  # the word here is skipped
    look_count = 10 if claim == "appearance_count_ten" else 11
    look = chunk(text, pos + 2, look_count)
    rec[LOOK:LOOK + 11] = look + b"\xFF" * (11 - len(look))
    rec[LOOK + 11:LOOK + 16] = b"\x00" * 5 if claim == "appearance_fill_zeroed" \
        else b"\xFF" * 5
    pos += 2 + 11

    if rec[LOOK] == 0 and claim != "appearance_zero_ignored":
        if plain:
            rec[PRODUCT:PRODUCT + 4] = UNKN.to_bytes(4, "little")
            copy_record_name(rec, record)
            token = TOK_DEFAULT
        return finish(token, rec, claim)

    cls = byte_at(text, pos) if claim == "class_raw_byte" \
        else (byte_at(text, pos) - 1) & 0xFF
    rec[CLASS] = cls
    pos += 1
    tint = chunk(text, pos, 11)
    rec[TINT:TINT + 11] = tint
    rec[TINT + 11:TINT + 16] = b"\xFF" * 5
    pos += 11
    if claim == "level_from_word":
        level = read_word(text, pos, claim)
        pos += 2
    else:
        level = byte_at(text, pos)
        pos += 1
    rec[LEVEL] = level & 0xFF
    rec[LEVEL + 1] = 0

    character_flags = read_word(text, pos, claim)
    pos += 2
    rec[CFLAGS:CFLAGS + 2] = character_flags.to_bytes(2, "little")
    bit2, bit3 = (character_flags >> 2) & 1, (character_flags >> 3) & 1
    bit5, bit6 = (character_flags >> 5) & 1, (character_flags >> 6) & 1
    if claim == "flag_bit_two_three_swapped":
        bit2, bit3 = bit3, bit2
    if claim == "flag_bit_five_six_moved":
        bit5, bit6 = bit6, bit5
    for off, value in ((BIT2, bit2), (BIT3, bit3), (BIT5, bit5), (BIT6, bit6)):
        rec[off:off + 4] = value.to_bytes(4, "little")

    if plain or claim == "class_adjust_when_flagged":
        if not bit2 or not bit3:
            token = cls
        elif cls > 9:
            token = 9 if claim == "class_above_nine_nine" else 8
        else:
            token = 9 if cls in (NINE_CLASSES if claim != "class_nine_set_wrong"
                                 else (0, 1, 6)) else 8

    last = read_word(text, pos, claim)
    rec[TRAIL_WORD:TRAIL_WORD + 2] = last.to_bytes(2, "little")
    pos += 2
    for offset in range(3):
        byte = byte_at(text, pos + offset)
        rec[THREE + offset] = byte if byte != 0xFF or claim == "trailing_ff_kept" else 0
    if plain and claim != "tail_runs_when_plain":
        return token & 0xFF, bytes(rec), b"\xCC" * GUARD
    return finish(token, rec, claim)


def fixed_cases():
    """The flag ladder, both length gates, each product twice (marked and flagged),
    and the parse path over its class answers, its empty parts and its 0xff bytes."""
    cases = []
    for flags in (0x08, 0x01, 0x04, 0x100000, 0x1000, 0x0A, 0x101000):
        cases.append((struct.pack("<I", CHAT) + b",x", flags, b"user*char"))
    for flags in (0x00, 0x02):
        cases.append((b"ab", flags, b"user*char"))          # short of 4
        cases.append((b"abc", flags, b"user*char"))         # three characters
        cases.append((struct.pack("<I", D2XP), flags, b"user*char"))
    for product, entry in PRODUCTS.items():
        if entry[1] is not None:
            cases.append((struct.pack("<I", product) + b",x", 0, b"user*char"))
            cases.append((struct.pack("<I", product) + b",x", 0x02, b"user*char"))
    for flags in (0x00, 0x02):
        cases.append((b"XXXX,x", flags, b"user*char"))
        cases.append((b"XXXX", flags, b"user*char"))
    for product in PARSE_PRODUCTS:
        cases.append(parse_case(product, user=b"ally*hero"))
    for cls_byte in range(0, 13):                           # classes 0..11 and 255
        cases.append(parse_case(cls_byte=cls_byte))
    cases.append(parse_case(look=bytes(11)))                # no appearance: UNKN
    cases.append(parse_case(look=bytes((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0xAA))))
    cases.append(parse_case(realm=b"", name=b""))           # both parts empty
    cases.append(parse_case(realm=b"a" * 12, name=b"b" * 16))
    cases.append(parse_case(cflags=b"\x80\x81"))          # the reader's mask: both input bytes have their high bit set
    cases.append(parse_case(cflags=word_bytes(0x20)))       # bit 5 without bit 6
    cases.append(parse_case(cflags=word_bytes(0x04)))       # bit 2 without bit 3
    cases.append(parse_case(cflags=word_bytes(0x08)))       # bit 3 without bit 2
    cases.append(parse_case(cflags=word_bytes(0x00)))       # neither bit
    cases.append(parse_case(three=b"\xFF\x00\xFF"))
    cases.append(parse_case(three=b"\xFF\xFF\xFF"))
    cases.append(parse_case(level=0xFF))
    cases.append(parse_case(cls_byte=0xFF))
    for flags in (0x02, 0x0A):
        cases.append(parse_case(flags=flags))
    cases.append(parse_case(prod=D2ST, look=b"\x01\x00" + bytes(9)))
    return cases


def random_case(rng):
    """A flagged or unflagged run over a product of the table or a random dword."""
    flags = rng.choice((0, 1, 2, 4, 8, 0x10, 0x100000, 0x10000, 0x101000,
                        rng.getrandbits(24)))
    product = rng.choice(tuple(PRODUCTS) + (rng.getrandbits(32),))
    user = b"user" + bytes(rng.randrange(32, 127) for _ in range(rng.randrange(12)))
    plain_tail = rng.randrange(4) and product not in PARSE_PRODUCTS
    if plain_tail:
        tail = bytes(rng.randrange(32, 127) for _ in range(rng.randrange(8)))
    else:
        realm = bytes(rng.randrange(32, 127) for _ in range(rng.randrange(10)))
        name = bytes(rng.randrange(32, 127) for _ in range(rng.randrange(14)))
        body = bytes(rng.randrange(256) for _ in range(33))
        tail = realm + b"," + name + b"," + body
    return (struct.pack("<I", product) + tail, flags, user)


def run_case(machine, case):
    text, flags, user = case
    text_buf = machine.alloc(len(text) + 1 + GUARD)         # text, the NUL and the guard
    machine.mu.mem_write(text_buf, text + b"\x00" + b"\xCC" * GUARD)
    record = machine.alloc(RECORD_SIZE + GUARD)
    machine.mu.mem_write(record + USER_NAME, user + b"\x00")
    machine.mu.mem_write(record + RECORD_SIZE, b"\xCC" * GUARD)
    answer = machine.call(FUNC, edx=flags, regs={"eax": text_buf, "edi": record},
                          limit=CALL_LIMIT)
    return (answer & 0xFF, bytes(machine.read(record, RECORD_SIZE)),
            bytes(machine.read(record + RECORD_SIZE, GUARD)))


def describe(key, got, want):
    if isinstance(got, bytes):
        for offset in range(min(len(got), len(want))):
            if got[offset] != want[offset]:
                return (f"{key} +0x{offset:x}: got=0x{got[offset]:02x} "
                        f"want=0x{want[offset]:02x}")
        return f"{key} length got={len(got)} want={len(want)}"
    return f"{key} got=0x{got:02x} want=0x{want:02x}"


def check(machine, cases, claim=None):
    """The first case where the run and the model part company, else None."""
    for number, case in enumerate(cases):
        got = run_case(machine, case)
        want = model(case[0], case[1], initial_record(case[2]), claim)
        for key, value, expected in zip(("token", "record", "guard"), got, want, strict=True):
            if value != expected:
                return (f"case {number} FUN_{FUNC:08x} text={case[0]!r} "
                        f"flags=0x{case[1]:x}: {describe(key, value, expected)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(random_case(rng))
    difference = check(machine, cases)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME} ({len(fixed)} of them fixed)")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = check(machine, cases, claim)
            probe = 0
            while caught is None and probe < 400:
                caught = check(machine, [random_case(random.Random(args.seed + 50000
                                                                 + probe))], claim)
                probe += 1
            if caught is None:
                raise SystemExit(f"FAIL mutation {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()