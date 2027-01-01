"""zxattr 0.6.04 - draw ZX Spectrum pictures using attributes, and a little text.

Run:  python zxattr.py      (Python 3.8+, standard library only)

Attribute byte: FLASH(7) BRIGHT(6) PAPER(5-3) INK(2-0). FLASH is always set.
"""
import base64
import functools
import math
import operator
import os
import re
import struct
import sys
import time
import tkinter as tk
import zlib
from tkinter import filedialog, font, messagebox, ttk

VERSION = "0.6.04"
COLS, ROWS = 32, 24
SIZE = COLS * ROWS
FLASH, BRIGHT = 0x80, 0x40
FLASH_SECONDS = 16 / 50          # the ULA swaps every 16 frames at 50Hz
NAMES = ("black", "blue", "red", "magenta", "green", "cyan", "yellow", "white")
SHORT = ("Blk", "Blu", "Red", "Mag", "Grn", "Cyn", "Yel", "Wht")


def rgb(index):
    """Colour 0-7, or 8-15 for the BRIGHT versions."""
    v = 255 if index & 8 else 215
    return (v if index & 2 else 0, v if index & 4 else 0, v if index & 1 else 0)


HEX = ["#%02x%02x%02x" % rgb(i) for i in range(16)]


def layer_colour(attr, layer):
    """Palette index (0-15) of one layer of an attribute byte."""
    colour = attr & 7 if layer == "ink" else attr >> 3 & 7
    return colour | (8 if attr & BRIGHT else 0)


def set_layer(attr, layer, colour, bright=None):
    """Recolour one layer. bright: True, False, or None to leave it alone."""
    if layer == "ink":
        attr = attr & ~7 | colour
    else:
        attr = attr & ~0x38 | colour << 3
    if bright is not None:
        attr = attr | BRIGHT if bright else attr & ~BRIGHT
    if not attr & 0x3F:          # black on black: BRIGHT is meaningless
        attr &= ~BRIGHT
    return attr | FLASH


# ---------------------------------------------------------------- .bin

def split_name(path):
    """'dir/pic.bin' -> ('dir/pic', None). Before 0.6.02 the border was in the name too:
    'dir/pic.b3.bin' -> ('dir/pic', 3)."""
    base = re.sub(r"\.bin$", "", path, flags=re.I)
    m = re.search(r"\.b([0-7])$", base, flags=re.I)
    return (base[:m.start()], int(m.group(1))) if m else (base, None)


def read_bin(path):
    """Returns (attrs, border, text)."""
    with open(path, "rb") as f:
        data = f.read(SIZE + 1)
    if len(data) != SIZE:
        raise ValueError("Not an attribute file: it must be exactly 768 bytes.")
    named = split_name(path)[1]
    if named is None:
        return shown(data), *revealed(data, flagged=True)
    old = revealed(data, flagged=False)              # if it doesn't match the name, it isn't old
    return shown(data), named, (old if old[0] == named else revealed(data, flagged=True))[1]


# ---------------------------------------------------------------- text

# A picture's text is 768 bytes, one for each square. 0 is nothing, 32-127 a character,
# 128-143 a block graphic, and 160-255 a character in INVERSE.
NO_TEXT = bytes(SIZE)

# The shapes of characters 32-127: the Spectrum's own, (C) Amstrad, now part of Sky
FONT = zlib.decompress(base64.b64decode(
    "eNo1UrFq40AQHYQ4lsOELVyocLEYcSypXIqwiGUZjHFxhTFXpEhhQrjSpQqhIn+RMj96l/dmlUHsMLNv3syblchqHiZe"
    "pO9r3C89PhE3xvHn6OT26vyvI3DRP+oT8r7iWgdrRQIJAhJbN7otvIN3FeMqePzu1XU4mtYRn47nyy0hF8EDRCpNygv9"
    "pinIuy6eFvAsebY45bnQL6z3xCWLcY5NMiX2mWMDwDgf29sAiJzVtU7Am85/XnKtX0oRmQv4Z8Y5k3fSUnSy/plzmc92"
    "/5v3Voa60dX5m6axefR0PynymYa68vZsuHK7nI/F+hmO3SpfuZzXmHUpJ9P7z9vLSFnxdH1X/TPeB0HXA/+u0XAL14p+"
    "D5znAXpzMP130twhf7gartp/2e2nQLwMbVLwh5D2e+5xF0LYYX1IMy+DTtzTxne1nul2gL5JVbnug/cD8KhoMWCIh0Ps"
    "63/lN8D/vcKECzU8+FSHGk+2APL9qH35Hw15aCfOu9brileNkf0VdJE++qj1nvPIDP0z9R9MvzOj/o3p30YTnsrH5+dH"
    "SV8TJWaI"))

KEYWORDS = (
    "RND INKEY$ PI FN POINT SCREEN$ ATTR AT TAB VAL$ CODE VAL LEN SIN COS TAN ASN ACS ATN LN "
    "EXP INT SQR SGN ABS PEEK IN USR STR$ CHR$ NOT BIN OR AND <= >= <> LINE THEN TO STEP "
    "DEF_FN CAT FORMAT MOVE ERASE OPEN_# CLOSE_# MERGE VERIFY BEEP CIRCLE INK PAPER FLASH BRIGHT "
    "INVERSE OVER OUT LPRINT LLIST STOP READ DATA RESTORE NEW BORDER CONTINUE DIM REM FOR "
    "GO_TO GO_SUB INPUT LOAD LIST LET PAUSE NEXT POKE PRINT PLOT RUN SAVE RANDOMIZE IF CLS "
    "DRAW CLEAR RETURN COPY")
TOKENS = {word.replace("_", " "): 165 + i for i, word in enumerate(KEYWORDS.split())}


def glyph(code):
    """The eight bytes of pixels for one of the codes above."""
    if 128 <= code < 144:            # bits 0-3: top right, top left, bottom right, bottom left
        top, bottom = (15 * (code >> n & 1) | 240 * (code >> n + 1 & 1) for n in (0, 2))
        return bytes([top] * 4 + [bottom] * 4)
    shape = FONT[(code & 127) * 8 - 256:][:8]
    return bytes(b ^ 255 for b in shape) if code >= 160 else shape


def spoken(token, spaced):
    """What the ROM prints for a keyword. spaced: the last thing printed was a space."""
    word = KEYWORDS.split()[token - 165].replace("_", " ")
    before = " " if token >= 197 and word[0].isalpha() and not spaced else ""
    after = " " if token >= 168 and (word[-1].isalpha() or word[-1] == "$") else ""
    return before + word + after


def as_codes(words, inverse):
    """A string as codes for a picture's text."""
    return bytes((143 if inverse else 0) if c == " " else ord(c) + 128 * inverse for c in words)


@functools.lru_cache(maxsize=None)
def keyword_table():
    """{(inverse, spaced): {first code: [(token, codes, ends with a space)]}}"""
    table = {}
    for inverse in (0, 1):
        for spaced in (0, 1):
            found = table[inverse, spaced] = {}
            for token in TOKENS.values():
                words = spoken(token, spaced)
                codes = as_codes(words, inverse)
                found.setdefault(codes[0], []).append((token, codes, words[-1] == " "))
    return table


@functools.lru_cache(maxsize=64)
def pack(text):
    """The shortest string that PRINTs this text, starting from the top left.

    Works along the screen, keeping the shortest way to reach each position in each state:
    INVERSE on or off, whether the last thing printed was a space (the ROM then leaves out
    the space before a keyword), and whether it is still at the end of the row above."""
    if not any(text):
        return b""
    last = max(i for i, c in enumerate(text) if c)
    following, n = [0] * SIZE, SIZE                  # the next square with something in it
    for i in range(SIZE - 1, -1, -1):
        n = i if text[i] else n
        following[i] = n
    ways = [{} for _ in range(SIZE + 1)]
    ways[0][0, 1, 0] = b""

    def reach(at, state, way):
        if at not in range(SIZE + 1):
            return
        old = ways[at].get(state)
        if old is None or len(way) < len(old):
            ways[at][state] = way

    for at in range(last + 1):
        for (inverse, spaced, over), way in list(ways[at].items()):
            reach(at, (1 - inverse, spaced, over), way + bytes([20, 1 - inverse]))
        code, n, column = text[at], following[at], at % COLS
        for (inverse, spaced, over), way in ways[at].items():
            def step(to, extra, spaced=spaced, over=None):
                over = to % COLS == 0 if over is None else over
                reach(to, (inverse, int(spaced), int(over)), way + bytes(extra))
            block = code or 128
            if 128 <= block < 144:                   # INVERSE turns a block inside out
                step(at + 1, [271 - block if inverse else block])
            if code == (143 if inverse else 0):
                step(at + 1, [32], spaced=1)
            elif code and code not in range(128, 160) and (code >= 160) == inverse:
                step(at + 1, [code & 127], spaced=0)
            for token, codes, ends in keyword_table()[inverse, spaced].get(code, ()):
                end = at + len(codes)
                if text.startswith(codes, at):
                    step(end, [token], spaced=ends)
                elif (ends and end % COLS and end <= SIZE and text[end - 1]
                      and text.startswith(codes[:-1], at)):
                    step(end - 1, [token, 8], spaced=1, over=0)      # back over the space
            if code:
                continue
            row_end = at - column + COLS
            if not over and row_end <= n:
                step(row_end, [13], over=0)                          # ENTER
            if not inverse:
                comma = at - column + 16 if column < 16 else row_end
                if comma <= n:
                    step(comma, [6], spaced=1)
            for to in (n - 1, n):
                if to > at:
                    if not inverse and to - at < COLS:
                        step(to, [23, to % COLS, 0], spaced=1)       # TAB
                    if to // COLS < ROWS - 1:
                        step(to, [22, to // COLS, to % COLS], over=0)     # AT
    return min((w for states in ways[last + 1:] for w in states.values()), key=len)


def unpack(data):
    """The text that a PRINT string makes, or None if it holds something we never use."""
    text, at, over, inverse, spaced = bytearray(SIZE), 0, False, 0, True
    data = iter(data)

    def put(words):
        nonlocal at, over, spaced
        for c in words:
            text[at] = as_codes(c, inverse)[0]
            at, spaced = at + 1, c == " "
            over = at % COLS == 0
    try:
        for b in data:
            column = at % COLS
            if 32 <= b < 128:
                put(chr(b))
            elif 128 <= b < 144:
                text[at] = 271 - b if inverse else b
                at += 1
                over = at % COLS == 0
            elif b >= 165:
                put(spoken(b, spaced))
            elif b == 6:
                put(" " * (16 - column % 16))
            elif b == 8 and at and not over:
                at -= 1
            elif b == 13:
                at, over = at if over else at - column + COLS, False
            elif b == 20:
                inverse = next(data)
                assert inverse < 2
            elif b == 22:
                row, column = next(data), next(data)
                assert row < ROWS - 1 and column < COLS
                at, over = row * COLS + column, False
            elif b == 23:
                put(" " * ((next(data) - column) % COLS))
                next(data)
                spaced = True
            else:
                return None
    except (StopIteration, IndexError, AssertionError):
        return None
    return bytes(0 if c == 128 else c for c in text)


# ---------------------------------------------------------------- hidden in FLASH

# Where a square's ink and paper are the same, nobody can see whether FLASH is on, so it is
# a spare bit. FLASH off is a 1. In order: the flag, a 1 then a 0, to say that there is
# something here; three bits of border; eight for the length of the text; then the text as a
# PRINT string. A picture with FLASH on everywhere has no flag, and nor does one with none.
# The idea is BlueChip's, flag and all.
SPARE = 5                            # squares needed before any text

class NoRoom(ValueError):
    pass


def shown(data):
    """A picture with FLASH back on everywhere."""
    return bytearray(b | FLASH for b in data)


def solid_squares(attrs):
    return [i for i, a in enumerate(attrs) if a & 7 == a >> 3 & 7]


def room(attrs):
    """How many bytes of text a picture can hide."""
    return min(max(0, (len(solid_squares(attrs)) - SPARE) // 8 - 1), 255)


def hide(attrs, border, text=NO_TEXT):
    """A copy of a picture with its border and text hidden in it."""
    out, squares, packed = shown(attrs), solid_squares(attrs), pack(bytes(text))
    if len(packed) > room(attrs):
        over = len(packed) - room(attrs)
        raise NoRoom(
            "The text doesn't fit. It takes %d bytes and this picture has room for %d. Cut %d "
            "byte%s, or make more squares solid: ink and paper the same colour." % (
                len(packed), room(attrs), over, "s"[:over > 1]))
    if len(squares) < SPARE:
        raise NoRoom(
            "This picture needs %d more solid squares, with ink and paper the same colour. It "
            "has %d, and %d are needed to hide the border colour in." % (
                SPARE - len(squares), len(squares), SPARE))
    bits = [1, 0] + [border >> n & 1 for n in (2, 1, 0)]
    if packed:
        bits += [b >> n & 1 for b in bytes([len(packed)]) + packed for n in range(7, -1, -1)]
    for square, bit in zip(squares, bits):
        if bit:
            out[square] &= ~FLASH
    return bytes(out)


def revealed(data, flagged=None):
    """The (border, text) hidden in a picture, or (0, NO_TEXT).
    Pictures from 0.5.13 to 0.6.01 had no flag. flagged says whether to expect one, and None
    is to look for one first and then try without."""
    bits = [int(not data[i] & FLASH) for i in solid_squares(data)]
    if flagged is not False and len(bits) >= SPARE and bits[:2] == [1, 0]:
        bits = bits[2:]
    elif flagged or len(bits) < 3 or not any(b & FLASH for b in data):
        return 0, NO_TEXT
    border, bits = bits[0] * 4 + bits[1] * 2 + bits[2], bits[3:]
    found = [sum(b << 7 - n for n, b in enumerate(bits[i:i + 8]))
             for i in range(0, len(bits) - 7, 8)]
    if not found or found[0] >= len(found):
        return border, NO_TEXT
    return border, unpack(found[1:found[0] + 1]) or NO_TEXT


# ---------------------------------------------------------------- .tap

class Asm:
    """Just enough assembler for the stubs: raw bytes, labels and JR."""

    def __init__(self):
        self.items, self.labels, self.size = [], {}, 0

    def label(self, name):
        self.labels[name] = self.size
        return self

    def add(self, text, *code, to=None):
        """One instruction. to names the label a relative jump goes to."""
        self.items.append((self.size, list(code), text, to))
        self.size += len(code) + (to is not None)
        return self

    def lines(self):
        """[(bytes, comment)], with the jumps filled in."""
        starts, out = {}, []
        for name, at in self.labels.items():
            starts.setdefault(at, name)
        for at, code, text, to in self.items:
            if to is not None:
                jump = self.labels[to] - (at + len(code) + 1)
                assert -128 <= jump <= 127
                code = code + [jump & 255]
            out.append((code, starts[at] + ": " + text if at in starts else text))
        return out

    def code(self):
        return b"".join(bytes(code) for code, _ in self.lines())


# Tape blocks start with an ID. The ROM only uses 0 for headers and 255 for data, and lets
# any other go past. Our pictures have $BC, for BlueChip, whose idea it was.
PICTURE_ID = 188


def loader_stub():
    """Load one of our pictures over the attributes (13 bytes)."""
    return (Asm().label("load")
            .add("LD IX,22528", 221, 33, 0, 88).add("LD DE,768", 17, 0, 3)
            .add("LD A,188", 62, PICTURE_ID).add("SCF", 55).add("JP 2050", 195, 2, 8))


def each_attribute(a, name):
    """The top of a loop through the picture. next_attribute is the bottom."""
    return a.add("LD HL,22528", 33, 0, 88).label(name + " loop")


def next_attribute(a, name):
    return (a.label(name + " next").add("INC HL", 35).add("LD A,H", 124).add("CP 91", 254, 91)
            .add("JR NZ,loop", 32, to=name + " loop"))


def if_solid(a):
    """Set Z if this square's ink and paper are the same."""
    return (a.add("LD A,(HL)", 126).add("RRCA x3", 15, 15, 15).add("XOR (HL)", 174)
            .add("AND 7", 230, 7))


def scan_stub():
    """Find the hidden border. USR gives its colour, or 8 if there isn't one.
    E starts as 1 and has five bits pushed into it: 1, 0 and the border. So it ends up as
    48 to 55, or anything else if the flag isn't there."""
    a = Asm().label("scan").add("LD E,1", 30, 1)
    if_solid(each_attribute(a, "scan")).add("JR NZ,next", 32, to="scan next")
    a.add("LD A,(HL)", 126).add("CPL", 47).add("RLCA", 7).add("RL E", 203, 19)
    a.add("BIT 5,E", 203, 107).add("JR NZ,done", 32, to="scan done")
    next_attribute(a, "scan").label("scan done").add("LD A,E", 123).add("SUB 48", 214, 48)
    a.add("LD BC,8", 1, 8, 0).add("CP C", 185).add("RET NC", 208).add("LD C,A", 79)
    return a.add("RET", 201)


def text_stub(whole=True):
    """PRINT the hidden text as it is found, in the colours already on the screen.
    E collects bits, and starts with a 1 that drops out when it is full: after 5 bits for
    the flag and border, then every 8. C counts down to the length, which goes in B.
    The fast tape has already set MASK P, and never needs anything putting back."""
    a = Asm().label("text")
    if whole:
        a.add("LD A,255", 62, 255).add("LD (23694),A MASK P", 50, 142, 92)
    a.add("LD A,2", 62, 2).add("CALL 5633", 205, 1, 22)              # the main screen
    a.add("XOR A", 175).add("LD (23659),A DF SZ", 50, 107, 92)       # all 24 rows of it
    a.add("SET 0,(IY+1)", 253, 203, 1, 198).add("LD BC,6177", 1, 33, 24)
    a.add("CALL 3545 (AT 0,0)", 205, 217, 13).add("LD E,8", 30, 8).add("LD C,2", 14, 2)
    if_solid(each_attribute(a, "text")).add("JR NZ,next", 32, to="text next")
    a.add("LD A,(HL)", 126).add("CPL", 47).add("RLCA", 7).add("RL E", 203, 19)
    a.add("JR NC,next", 48, to="text next").add("LD A,E", 123).add("LD E,1", 30, 1)
    a.add("DEC C", 13).add("JR Z,length", 40, to="length").add("BIT 7,C", 203, 121)
    a.add("JR NZ,print", 32, to="print").add("AND 24", 230, 24).add("CP 16", 254, 16)
    a.add("JR Z,next", 40, to="text next").add("JR done", 24, to="text done")
    a.label("print").add("RST 16", 215).add("DJNZ next", 16, to="text next")
    a.add("JR done", 24, to="text done")
    a.label("length").add("LD B,A", 71).add("OR A", 183).add("JR Z,done", 40, to="text done")
    next_attribute(a, "text").label("text done")
    if whole:
        a.add("LD A,2", 62, 2).add("LD (23659),A", 50, 107, 92)
        a.add("XOR A", 175).add("LD (23694),A", 50, 142, 92)
    return a.add("RET", 201)


# Our own CODE files end their header with this. LOAD ignores it.
CODE_MARK = PICTURE_ID
# Older tapes kept the border in a CODE header's last two bytes, which LOAD ignores: the
# colour, then this.
BORDER_MARK = 66

# the input tape's jump table: BASIC calls USR t, USR (t+2) and so on, in this order
CALLS = ("save", "on", "off", "swap", "find", "screen", "zero", "raw", "mark", "plain")


def library():
    """The input tape's other routines. Nothing here holds its own address, so the block
    runs anywhere. The table is in the middle, as JR reaches 127 bytes either way."""
    a = Asm()

    each_attribute(a.label("swap"), "swap").add("LD A,(HL)", 126).add("AND 192", 230, 192)
    a.add("LD E,A", 95)
    a.add("LD A,(HL)", 126).add("AND 7", 230, 7).add("RLCA x3", 7, 7, 7).add("OR E", 179)
    a.add("LD E,A", 95).add("LD A,(HL)", 126).add("RRCA x3", 15, 15, 15).add("AND 7", 230, 7)
    a.add("OR E", 179).add("LD (HL),A", 119)
    next_attribute(a, "swap").add("RET", 201)

    # read headers until one is for a CODE file of the right length
    a.label("find").add("CALL 8020 (BREAK?)", 205, 84, 31).add("JP NC,1362", 210, 82, 5)
    a.add("LD IX,23296", 221, 33, 0, 91).add("LD DE,17", 17, 17, 0).add("XOR A", 175)
    a.add("SCF", 55).add("CALL 1366", 205, 86, 5).add("JR NC,find", 48, to="find")
    a.add("LD A,(23296)", 58, 0, 91).add("CP 3 (CODE)", 254, 3).add("JR NZ,find", 32, to="find")
    a.add("LD HL,(23307)", 42, 11, 91).add("LD A,L", 125).add("OR A", 183)
    a.add("JR NZ,find", 32, to="find").add("LD A,H", 124).add("CP", 254)
    a.label("wanted").add("3 or 27: length/256", 3).add("JR NZ,find", 32, to="find").add("RET", 201)

    # hide the flag and the border, which BASIC POKEs in here as 128 + 8 x border
    a.label("mark").add("LD DE", 17).label("edge").add("flag and border, 5", 128, 5)
    if_solid(each_attribute(a, "mark")).add("JR NZ,next", 32, to="mark next")
    a.add("SET 7,(HL)", 203, 254).add("SLA E", 203, 35).add("JR NC,on", 48, to="mark on")
    a.add("RES 7,(HL)", 203, 190).label("mark on").add("DEC D", 21).add("RET Z", 200)
    next_attribute(a, "mark").add("RET", 201)

    # FLASH on everywhere, to clear what isn't ours
    each_attribute(a.label("plain"), "plain").add("SET 7,(HL)", 203, 254)
    next_attribute(a, "plain").add("RET", 201)

    a.label("table")
    for name in CALLS:
        a.add("JR " + name, 24, to=name)

    a.label("save").add("LD IX,22528", 221, 33, 0, 88).add("LD DE,768", 17, 0, 3)
    a.add("LD A,188", 62, PICTURE_ID).add("JP 1218", 195, 194, 4)
    a.label("on").add("LD D,128", 22, 128).add("JR flag", 24, to="flag")
    a.label("off").add("LD D,0", 22, 0)
    # leave solid squares alone: FLASH doesn't show, and there may be something hidden there
    if_solid(each_attribute(a.label("flag"), "flag")).add("JR Z,next", 40, to="flag next")
    a.add("LD A,(HL)", 126).add("AND 127", 230, 127).add("OR D", 178).add("LD (HL),A", 119)
    next_attribute(a, "flag").add("RET", 201)
    a.label("screen").add("LD IX,16384", 221, 33, 0, 64).add("LD DE,6912", 17, 0, 27)
    a.add("LD A,255", 62, 255).add("SCF", 55).add("JP 2050", 195, 2, 8)
    a.label("zero").add("LD HL,16384", 33, 0, 64).add("LD DE,16385", 17, 1, 64)
    a.add("LD BC,6143", 1, 255, 23).add("LD (HL),L", 117).add("LDIR", 237, 176).add("RET", 201)

    # load the next of our pictures. Nothing has been stored if the ID was wrong, and DE
    # is unchanged, so try again
    a.label("raw").add("CALL 8020 (BREAK?)", 205, 84, 31).add("JP NC,1362", 210, 82, 5)
    a.add("LD IX,22528", 221, 33, 0, 88).add("LD DE,768", 17, 0, 3)
    a.add("LD A,188", 62, PICTURE_ID).add("SCF", 55).add("CALL 1366", 205, 86, 5)
    a.add("RET C", 216).add("LD A,D", 122).add("CP 3", 254, 3).add("JR Z,raw", 40, to="raw")
    a.add("LD (23312),A (not 188)", 50, 16, 91).add("JP 2054", 195, 6, 8)

    # USR leaves the address it called in BC, and the tape header is 14 bytes on from there
    a.label("savecode").add("LD HL,14", 33, 14, 0).add("ADD HL,BC", 9)
    a.add("PUSH HL", 229).add("POP IX", 221, 225).add("LD HL,22528", 33, 0, 88)
    a.add("PUSH HL", 229).add("JP 2436", 195, 132, 9)
    a.label("tape header").add("CODE", 3).add("name", 219, *b" " * 9)
    a.add("768 bytes, 22528", 0, 3, 0, 88, 0, CODE_MARK)

    # where BREAK goes, or any other error: on to the next statement. The LD puts the stack
    # back where it was, so the address of this is never below it. An interrupt could write
    # over it there, and once in a while that is what used to happen
    a.label("errors").add("LD SP,(23613)", 237, 123, 61, 92).add("JP 7037", 195, 125, 27)
    return a


BEEPS = "BEEP .256,-13.2: BEEP .283,12"   # BASIC's own arithmetic makes the 15ms gap
# VAL is slow, but the first BEEP's numbers are worked out before there is any sound
FAST_BEEPS = 'BEEP VAL ".256",VAL "-13.2": BEEP .283,12'

# The input tapes' loading screen: Reelmouth the cassette, by Claude. The loader's name
# stays on row 0, over a magenta and yellow bar. It is hidden in him too, for L to show.
LOADING_SCREEN = zlib.decompress(base64.b64decode(
    "eNqNkkFuwyAQRTlML5Otz8A9/A/DReLY0GyiKFIlr7pi4e5QNvWikvsZBseOqqgfYzM8hmE8GAzI+nwSYNggH2MjZeUp"
    "spZDgsmYZGAPdslq9d22HNnDW94gpQSubm5U0zQ3GWTF6CRwAuLfIg+yhGPZuQI1ir/wZV4Cu2I1yD1wEr7MYaaPrK6G"
    "g/de/UNACOTjCatR/PHCXxRexMc/zx/75+T7PY/46bcN5f/MK+8XHuTR+1j9R+Wc/k6lMb0Hz/5ncu75oQKNGM8rh3Mu"
    "8y9V5pwiGLDTRbWb9Kh17Lq7iFcilyWXHrUGI4ahxr9ey81Iqfozz+Oxhp8mzTttogzvNfjFa1n2Sumu6rrN9C9TZSgL"))

# The merge window starts with these two: Reelmouth after dinner, and Chris, who talks
REELFULL = zlib.decompress(base64.b64decode(
    "eNqNUtFqwzAM7KfrY/Ijzep4gVFCoVDoqx62N1EI6CGQnqQ4adJ22xmLWKeTz3Z29B5N+eAtqsJ64HELLyCRULenLbhF"
    "gWiWV82nLRqQv/HevyH+CnDx2gbCAtbDMBwwmY6388/RzGpWt9iYfdaDQZmMvoHPmXL2I6jrFXqF3ujzWh/9ldT6T/uN"
    "OmbMeX8zAHpB3BB4vx6+XpnXh8QKyerx8kd6GPMTTHxrmq7rsKjr2gVx/Mvr11vJDdUTPP1B/wG2TQD1IgkDmd7SydxM"
    "JcmDkPFCMvPlLzO58xZk0ZeiWU9Lf6JPj3v6Dl565FNvTqxf5P50fweoAhxT"))
CHRIS = zlib.decompress(base64.b64decode(
    "eNpdUjuSwyAM1c10B1rO4JYWpcqhttBsk24nM7ScgdmO2VSsnsCO42fAIOnpByQA2SCsNol20cISTwm1DQa+vk1q9M8Q"
    "27b13lqLhx+SQ2n/rWHbWo1vBzHG3YGtcdrWwz0O90bSmFmZmyVxh8meAqxJciZWA2PnMtf23mHLvz+vYUpzYLusCJh6"
    "F+qPhID6/P7Lxrdhu6HgpEcCP1VHzur+VUf2TGMH3/qFkwbTlqI+7RCRk8Pzq7WEUEKZCAFVxtWeWW84tVOC96qCTcQI"
    "S/I6gWapXv/MScbzhCyKTrE5+AJM/8GXpTexq1npgz9Ed5r/+MonyBgZLP41Ps9mmaE31TK5xPerYr8fQ7rGn9KEQH5r"
    "VuiQTIOG2Jz1u7isbz1PWqNIIIhxmI8XN0HTxM83xz9tCbt4"))


def hex_decoder():
    """Turn the main program's hex DATA into bytes. RANDOMIZE a, just before calling this,
    has left the address to put them in SEED. Runs at DECODER, so it uses nothing above."""
    a = Asm().add("LD HL,(23635) PROG", 42, 83, 92).add("LD DE,(23670) SEED", 237, 91, 118, 92)
    a.label("line").add("LD A,(HL)", 126).add("CP 64 (line over 16383?)", 254, 64).add("RET NC", 208)
    a.add("INC HL x2", 35, 35).add("LD C,(HL)", 78).add("INC HL", 35).add("LD B,(HL)", 70)
    a.add("INC HL", 35).add("PUSH HL", 229).add("ADD HL,BC", 9).add("EX (SP),HL", 227)
    a.add("LD A,(HL)", 126).add("CP 228 (DATA)", 254, 228).add("JR NZ,next", 32, to="next")
    a.add("INC HL", 35)
    a.label("byte").add("LD C,1", 14, 1)
    a.label("digit").add("INC HL", 35).add("LD A,(HL)", 126).add("SUB 48", 214, 48)
    a.add("JR C,next (a quote)", 56, to="next").add("CP 10", 254, 10)
    a.add("JR C,number", 56, to="number").add("SUB 7", 214, 7)
    a.label("number").add("SLA C x3", *(203, 33) * 3).add("SLA C", 203, 33)
    a.add("RL B", 203, 16).add("OR C", 177).add("LD C,A", 79).add("BIT 0,B", 203, 64)
    a.add("JR Z,digit", 40, to="digit").add("LD (DE),A", 18).add("INC DE", 19)
    a.add("JR byte", 24, to="byte")
    a.label("next").add("POP HL", 225).add("JR line", 24, to="line")
    return a


# The loaders' first line is a REM. LIST backs up over its "0 REM" and prints this instead.
# Then ENTER sends LIST to a new line, where the machine code starts with 221. That looks
# like a line number over 16383, which the ROM takes for the end of the program.
NICE_TRY = b"\x08" * 9 + b"NICE TRY \r"
CODE_AT = 23760 + len(NICE_TRY)              # 23760 is the first byte after "0 REM"
DECODER = 59900                              # just below the main program's routines


def boot_code():
    """The first program's machine code: load a picture, then move the decoder out of the
    way of the main program. BASIC calls each of them."""
    load, decoder = loader_stub().code(), hex_decoder().code()
    move = Asm()
    start = CODE_AT + len(load) + 12
    move.add("LD HL,%d" % start, 33, start & 255, start >> 8)
    move.add("LD DE,%d" % DECODER, 17, DECODER & 255, DECODER >> 8)
    move.add("LD BC,%d" % len(decoder), 1, len(decoder), 0).add("LDIR", 237, 176).add("RET", 201)
    assert move.size == 12 and DECODER + len(decoder) <= 60000
    return load + move.code() + decoder


# The first program on an input tape. 23613 is ERR SP, where the ROM looks for somewhere to
# go after an error, BREAK included. 15616 is eight zeros, the SPACE character, so it goes
# to 0: a reset. 23739 is where PRINT goes: 111 sends it nowhere, so that LOAD can't write
# "Program:" on the picture.
BOOT = """\
0 POKE 23614,61: POKE 23613,0: PRINT AT 1,0;"        ": BORDER 0: \
RANDOMIZE USR 23779: RANDOMIZE USR 23792
0 POKE 23739,111: LOAD ""
"""

INPUT = """\
10 REM --- Set Up ---
20 POKE 23739,244: REM LOAD "" was silent: PRINT again
30 INK 0: PAPER 0: LET e=0: BORDER e
40 LET a={base}: LET t=a+{table}: LET h=a+{header}
100 REM --- Load Picture ---
110 RANDOMIZE a: RANDOMIZE USR {decoder}: REM hex DATA to a
120 POKE 23694,255: PRINT AT 0,9;"              ": POKE 23694,0: RANDOMIZE USR a
130 LET n=USR (a+13): IF n<8 THEN LET e=n: BORDER e
140 RANDOMIZE USR (a+{text}): REM print the hidden text
200 REM --- BBC Model B Beeps ---
210 {beeps}
300 REM --- Get Ready ---
320 LET v=0: REM view 0=flash 1=paper 2=ink
330 LET r=PEEK 23730+256*PEEK 23731-3: RANDOMIZE a+{errors}
335 POKE r,PEEK 23670: POKE r+1,PEEK 23671: RANDOMIZE r
340 POKE 23613,PEEK 23670: POKE 23614,PEEK 23671: REM ignore BREAK
400 REM --- Key Loop ---
410 LET c=IN 65278: LET s=IN 32766
420 IF c=2*INT (c/2) AND s=2*INT (s/2) THEN GO TO 810
430 LET k$=INKEY$: IF k$="" THEN GO TO 410
440 IF k$>="0" AND k$<="7" THEN LET e=CODE k$-48: BORDER e
450 IF k$="f" OR k$="F" THEN LET n=0: GO TO 510
460 IF k$="p" OR k$="P" THEN LET n=1: GO TO 510
470 IF k$="i" OR k$="I" THEN LET n=2: GO TO 510
480 IF k$="s" OR k$="S" THEN LET u=t: GO TO 610
485 IF k$=CHR$ 195 THEN LET u=a+{savecode}: GO TO 610: REM Sym S
490 IF k$="l" OR k$="L" OR k$="j" OR k$="J" THEN LET w=0: POKE 23312,188: GO TO 710
495 IF k$="=" OR k$="-" THEN LET w=1: GO TO 730: REM Symbol Shift L or J
496 IF k$="k" OR k$="K" THEN GO TO 910
499 GO TO 410
500 REM --- Views ---
510 IF n=v THEN GO TO 410
520 IF n=2 OR v=2 THEN RANDOMIZE USR (t+6): REM swap
530 IF n THEN RANDOMIZE USR (t+4): REM FLASH off
540 IF NOT n THEN RANDOMIZE USR (t+2): REM FLASH on
550 LET v=n: GO TO 410
600 REM --- Save ---
610 IF INKEY$<>"" THEN GO TO 610
620 LET x=PEEK 22528: PAUSE 1: REM forget that key
630 FOR i=5 TO 1 STEP -1: PRINT AT 0,0; INK 7; BRIGHT 1;i: PAUSE 50: NEXT i
640 PRINT AT 0,0;" ": POKE 22528,x: RANDOMIZE USR (a+{text})
650 POKE h+1,219-(v=1)-2*(v=2)
655 POKE a+{edge},128+8*e: RANDOMIZE USR (t+16): REM hide border
660 RANDOMIZE USR u
670 LET x=IN 254: IF x<>191 AND x<>255 THEN GO TO 670
680 GO TO 410
700 REM --- Load ---
710 LET c=IN 65278: IF c=2*INT (c/2) THEN LET w=2: REM Caps
730 LET x=IN 254: IF x<>191 AND x<>255 THEN GO TO 730
740 IF v=2 THEN RANDOMIZE USR (t+6): REM swap back
750 LET v=0: RANDOMIZE USR (t+2): RANDOMIZE USR (t+12): POKE 23610,255
760 IF w THEN POKE a+{wanted},3+24*(w=2): RANDOMIZE USR (t+8): REM find its header
770 LET u=t+14: IF w=1 THEN POKE a+8,255: LET u=a: REM block ID
775 IF w=2 THEN LET u=t+10: REM SCREEN$
780 LET y=PEEK 23610=255: IF y THEN RANDOMIZE USR u
785 LET x=PEEK 23610: IF w=2 THEN RANDOMIZE USR (t+12): REM zero pixels
786 LET n=NOT y OR (NOT w OR w=1 AND x=255) AND PEEK 23312=188: REM ours?
787 IF x=255 AND w<2 THEN LET b=USR (a+13): LET n=n AND b<8: IF b<8 THEN LET e=b: BORDER e
788 IF NOT n THEN RANDOMIZE USR (t+18): REM nothing hidden in it
789 IF n THEN RANDOMIZE USR (a+{text})
790 RANDOMIZE USR (t+2): BEEP .256,-13.2
795 IF x=255 THEN BEEP .283,12
799 GO TO 670
800 REM --- BREAK: Next Or Not ---
810 OUT 9275,0: LET m=IN 9531: REM machine ID
820 IF m=10 OR m=8 THEN OUT 9275,2: OUT 9531,1: REM soft reset
830 NEW
900 REM --- List ---
910 POKE r,3: POKE r+1,19: REM restore BREAK
920 BORDER 0: POKE 23624,4: INK 4: PAPER 0: CLS
930 POKE 23692,255: LIST PI: REM no scroll?
940 STOP
1000 REM --- Data ---
"""

FAST = """\
0 POKE VAL "23614",VAL "61": POKE VAL "23613",NOT PI: PRINT AT SGN PI,NOT PI;"        ": \
BORDER VAL "{border}": RANDOMIZE USR VAL "23779": \
POKE VAL "23694",VAL "255": PRINT AT VAL "21",VAL "10";"            ": \
RANDOMIZE USR VAL "23792": \
{beeps}
3 GO TO PI
"""

# loader names, exactly 10 bytes each: control codes, letters and keyword tokens
MAIN_NAME = b"zxattr 602"          # never seen. zxattr can tell from it what is on the tape
INPUT_NAME = bytes([22, 0, 9, 227, 238, 8]) + b".txt"          # READ INPUT.txt
FAST_NAME = bytes([22, 21, 10, 20, 1, 18, 1, 32, 219, 239])     # FLASH LOAD

LEXER = re.compile(
    r'(?P<rem>REM ?(?P<text>.*))|(?P<str>"[^"]*")|(?P<num>\d*\.\d+|\d+)'
    r'|(?P<key>%s)|(?P<sp> +)|(?P<chr>.)'
    % "|".join(re.escape(k) for k in sorted(TOKENS, key=len, reverse=True)))


def teletext():
    """What LIST draws instead of the main program: K has to LIST PI to get past it. It is in
    a REM, which can hold any control code but 13 and 14. As in NICE_TRY, 13 then stops it."""
    def ink(n):
        return bytes([16, n])

    def at(row, column):
        return bytes([22, row, column])
    letters = {"R": "##.#.###.#.#", "E": "#####.#..###", "L": "#..#..#..###",
               "F": "#####.#..#..", "A": ".#.#.#####.#", "X": "#.#.#..#.#.#"}
    title = b""
    for half in (0, 6):                              # two rows of 2x2 blocks, two dots to each
        dots = ["".join(letters[c][half + n:half + n + 3] + "." for c in "REELFAX") for n in (0, 3)]
        title += at(2 + half // 6, 0) + b" " * 18 + bytes(
            128 + sum(1 << bit for bit, (row, side) in enumerate(((0, 1), (0, 0), (1, 1), (1, 0)))
                      if dots[row][x + side] == "#") for x in range(0, 28, 2))
    return b"".join([
        at(0, 0), b"\x11\0\x13\1", ink(7), b"\6" * 44,                  # clear the screen
        at(0, 0), b"P100 ", ink(4), b"REELFAX 100 ", ink(7), b"Mon 01 Oct ", ink(6), b"1:61",
        b"\x11\1", title, b"\x11\0",
        at(6, 2), ink(7), b"Since playing Dark Star", at(7, 2), b'"Everyone\'s a nervous wreck"',
        at(10, 2), ink(2), b"\x12\1TRANSMISSION ERROR\x12\0",
        at(12, 2), ink(5), b"...You're 30 years too late", b"\r\xff"])


def input_program():
    return basic_line(1, bytes([TOKENS["REM"]]) + teletext()) + tokenise(input_listing())


def input_listing():
    """The input tape's main program, the same for every picture."""
    load, scan, text, more = loader_stub(), scan_stub(), text_stub(), library()
    first = load.size + scan.size + text.size
    assert load.size == 13                   # line 130 calls scan at a+13
    at = {name: first + where for name, where in more.labels.items()}
    lines = INPUT.format(base=60000, beeps=BEEPS, decoder=DECODER, table=at["table"],
                         header=at["tape header"], wanted=at["wanted"], edge=at["edge"],
                         savecode=at["savecode"], errors=at["errors"],
                         text=load.size + scan.size)
    # up to five rows of a Spectrum's screen to a line, or three if it has two labels: any
    # longer, and K would stop to ask "scroll?"
    packed = []
    for code, text in load.lines() + scan.lines() + text.lines() + more.lines():
        if packed and "RET" not in packed[-1][1].split("; "):
            both = packed[-1][0] + code, packed[-1][1] + "; " + text
            rows = 3 if ": " in text else 5
            if len('1010 DATA "%s": REM %s' % (bytes(both[0]).hex(), both[1])) <= rows * COLS:
                packed[-1] = both
                continue
        packed.append((code, text))
    for i, (code, text) in enumerate(packed):
        lines += '%d DATA "%s": REM %s\n' % (1010 + i * 10, bytes(code).hex().upper(), text)
    return lines


def as_text(code):
    """A first line as printed text, with {n} for each byte that isn't a letter."""
    return "0 REM %sNICE TRY {13}%s" % ("{8}" * 9, "".join("{%d}" % b for b in code))


def boot_listing():
    return "%s\n%s" % (as_text(boot_code()), BOOT)


def fast_code():
    return loader_stub().code() + text_stub(False).code()


def fast_listing(border):
    return "%s\n%s" % (as_text(fast_code()), FAST.format(border=border, beeps=FAST_BEEPS))


def number(text):
    """The hidden 5-byte form that follows every number in a BASIC line."""
    value = float(text)
    if value == int(value) and value < 65536:
        return b"\x0e\x00\x00" + struct.pack("<H", int(value)) + b"\x00"
    mantissa, exponent = math.frexp(value)
    bits = round(mantissa * 2 ** 32) & 0x7FFFFFFF
    return b"\x0e" + bytes([exponent + 128]) + struct.pack(">I", bits)


def basic_line(line_number, body):
    return struct.pack(">H", line_number) + struct.pack("<H", len(body) + 1) + body + b"\r"


def tokenise(source):
    program = b""
    for line in source.splitlines():
        line_number, text = line.split(" ", 1)
        out = bytearray()
        for m in LEXER.finditer(text):
            kind, found = m.lastgroup, m.group()
            if m.group("rem"):
                out.append(TOKENS["REM"])
                out += m.group("text").encode("ascii")
            elif kind == "num":
                out += found.encode("ascii") + number(found)
            elif kind == "key":
                out.append(TOKENS[found])
            elif kind != "sp":
                out += found.encode("ascii")
        program += basic_line(int(line_number), bytes(out))
    return program


def with_code(code, source):
    """A program whose first line is a REM full of machine code."""
    return basic_line(0, bytes([TOKENS["REM"]]) + NICE_TRY + code) + tokenise(source)


def fast_basic(border):
    return with_code(fast_code(), FAST.format(border=border, beeps=FAST_BEEPS))


def tap_block(flag, data):
    body = bytes([flag]) + bytes(data)
    check = 0
    for b in body:
        check ^= b
    return struct.pack("<H", len(body) + 1) + body + bytes([check])


def program(basic, name, start):
    """A BASIC program that runs itself, as two tape blocks. MERGE can't cope with the extra
    line at the end. LOAD can, as nothing ever runs it."""
    basic += basic_line(65535, bytes([TOKENS["REM"]]))
    header = b"\x00" + name + struct.pack("<HHH", len(basic), start, len(basic))
    return tap_block(0, header) + tap_block(255, basic)


def picture_block(*picture):
    return tap_block(PICTURE_ID, hide(*picture))


def input_tap(pictures):
    """The loader, then any number of pictures: [(attrs, border, text)]."""
    return b"".join([
        program(with_code(boot_code(), BOOT), INPUT_NAME, 0),
        tap_block(PICTURE_ID, LOADING_SCREEN),
        program(input_program(), MAIN_NAME, 10),
        *(picture_block(*picture) for picture in pictures)])


def tape_seconds(tap):
    """How long a .tap takes to load, with a second between blocks."""
    total, at = 0, 0
    while at < len(tap):
        size = tap[at] | tap[at + 1] << 8
        ones = sum(bin(b).count("1") for b in tap[at + 2:at + 2 + size])
        pilot = 3223 if tap[at + 2] >= 128 else 8063
        total += pilot * 2168 + 1402 + (size * 8 + ones) * 1710
        at += 2 + size
        total += 3500000 if at < len(tap) else 0
    return total / 3500000


def fast_tap(attrs, border, text=NO_TEXT):
    return (program(fast_basic(border), FAST_NAME, 0)
            + tap_block(PICTURE_ID, hide(attrs, border, text)))


# Goes out with every input tape
INPUT_TEXT = r"""
  .------------------------.
  | ====================== |
  |  .----.  .--.  .----.  |
  | | \  / | |[]| | \  / | |
  | |  ><  | '--' |  ><  | |
  | | /  \ |      | /  \ | |
  |  '----'        '----'  |
  |  \/\/\/\/\/\/\/\/\/\/  |
  '--.  ==============  .--'
     '--==============--'
        ==============
       ==============
         ==============
_________==============_________

  #  #   #  ####   #   #  #####
  #  ##  #  #   #  #   #    #
  #  # # #  ####   #   #    #
  #  #  ##  #      #   #    #
  #  #   #  #       ###     #

  ...is what this tape takes.

  It is ready when it goes
  boop-bip.
________________________________

Keys:

View  : [P]aper, [I]nk, [F]lash
Border: [0] .. [7]

Load  : [L]/[J] headerless attrs
      : [Sym+L] CODE 22528,768
      : [Cap+L] SCREEN$
boop-bip => OK  ; boop => Fail

Save  : [S]     headerless attrs
        [Sym+S] CODE 22528,768
You save what you see: P, I or F
Hit Record before 5-4-3-2-1 ends

Stop  : [BREAK] load/save: stop
      :         view mode: reset
List  : [K]     list the program
________________________________

Reelmouth, the tape-eating
cassette, is by Claude.

This tape was made with zxattr.
48K Spectrum, UK ROM.
________________________________
[EOF]
"""[1:]


# ---------------------------------------------------------------- .tzx

TZX_HEADER = b"ZXTape!\x1a"
# The ROM wants about 1.3s of pilot tone, but normally gets 5s before a header and 2s
# before data. This many pulses last 1.7s, which leaves some to spare.
SHORT_PILOT, SHORT_PAUSE = 2744, 50
# Milliseconds after each picture on an input tape, so that there is time to press L
PICTURE_PAUSE = 3000


def make_tzx(tap, title, pauses=()):
    """The same bytes as a .tap, with shorter pilot tones and gaps.
    A Spectrum Next's Pi often fails to play small files, so there is padding at the end."""
    text = title.encode("ascii", "replace")[:200]
    info = b"\x01\x00" + bytes([len(text)]) + text
    out = TZX_HEADER + b"\x01\x14\x32" + struct.pack("<H", len(info)) + info
    at, pauses = 0, iter(pauses)
    while at < len(tap):
        size = tap[at] | tap[at + 1] << 8
        # a "turbo" block, but with the ROM's own bit timings
        out += b"\x11" + struct.pack("<6HBH", 2168, 667, 735, 855, 1710, SHORT_PILOT, 8,
                                     next(pauses, SHORT_PAUSE)) + struct.pack("<I", size)[:3]
        out += tap[at + 2:at + 2 + size]
        at += 2 + size
    # players skip this "custom information" block
    return out + b"\x35" + b"zxattr padding  " + struct.pack("<I", 20000) + bytes(20000)


def input_tzx(tap, title, pictures=1):
    return make_tzx(tap, title, (SHORT_PAUSE,) * 5 + (PICTURE_PAUSE,) * (pictures - 1))


def read_block(block, size):
    """(flag, data, state), where state is "yes", "bad" (checksum) or "cut off"."""
    if len(block) < size:
        return block[0], block[1:], "cut off"
    good = functools.reduce(operator.xor, block) == 0
    return block[0], block[1:-1], "yes" if good else "bad"


def tap_blocks(raw):
    blocks, at = [], 0
    while at + 2 <= len(raw):
        size = raw[at] | raw[at + 1] << 8
        block = raw[at + 2:at + 2 + size]
        if block and size >= 2:
            blocks.append(read_block(block, size))
        at += 2 + size
    return blocks


# How to step over the TZX blocks that hold no data we can use:
# ID: (fixed bytes, where in them a count starts, bytes in the count, size of each item)
TZX_SKIP = {
    0x12: (4,), 0x13: (1, 0, 1, 2), 0x15: (8, 5, 3, 1), 0x16: (0, 0, 4, 1), 0x17: (0, 0, 4, 1),
    0x20: (2,), 0x21: (1, 0, 1, 1), 0x22: (0,), 0x23: (2,), 0x24: (2,), 0x25: (0,),
    0x26: (2, 0, 2, 2), 0x27: (0,), 0x28: (2, 0, 2, 1), 0x30: (1, 0, 1, 1), 0x31: (2, 1, 1, 1),
    0x32: (2, 0, 2, 1), 0x33: (1, 0, 1, 3), 0x34: (8,), 0x35: (20, 16, 4, 1), 0x40: (4, 1, 3, 1),
    0x5A: (9,)}
TZX_UNREADABLE = {0x15: "recording", 0x18: "recording", 0x19: "encoded"}


def tzx_blocks(raw):
    """As tap_blocks. Blocks without a flag byte have a description in its place."""
    def count(where, size):
        return int.from_bytes(raw[where:where + size], "little")
    blocks, at = [], 10
    while at < len(raw):
        kind, at = raw[at], at + 1
        if kind in (0x10, 0x11, 0x14):
            start, size = {0x10: (4, count(at + 2, 2)), 0x11: (18, count(at + 15, 3)),
                           0x14: (10, count(at + 7, 3))}[kind]
            at += start + size
            block = raw[at - size:at]
            if block and kind == 0x14:
                blocks.append(("pure data", block, "-" if len(block) == size else "cut off"))
            elif block and size >= 2:
                blocks.append(read_block(block, size))
            continue
        if kind in TZX_UNREADABLE:
            blocks.append((TZX_UNREADABLE[kind], b"", "can't read"))
        # anything not listed starts with its length in 4 bytes: a rule of the format
        fixed, *rest = TZX_SKIP.get(kind, (4, 0, 4, 1))
        at += fixed + (count(at + rest[0], rest[1]) * rest[2] if rest else 0)
    return blocks


def basic_border(program):
    """The colour in a program's first BORDER: a digit, VAL "digit", or our LET e=digit."""
    m = re.search(rb'(?:\xe7|\xf1e=)(?:([0-7])\x0e|\xb0"([0-7])")', program)
    return int(m.group(1) or m.group(2)) if m else 0


class NoPicture(ValueError):
    pass


def find_picture(blocks):
    """The likeliest picture on a tape. Returns (attrs, border, text, pictures found)."""
    found, border, header, damaged = [], 0, None, False
    flagged = None                   # does this tape's program put the flag in its pictures?
    for flag, data, state in blocks:
        good = state == "yes"
        damaged = damaged or state == "cut off"
        # a header only counts if its length matches the block that follows it
        owner = header if header and header[1] == len(data) else None
        header = None
        if flag == 0 and len(data) == 17 and good:
            header = (data[0], data[11] | data[12] << 8, data[13] | data[14] << 8,
                      data[15] & 7 if data[16] == BORDER_MARK else 0, data[16] == CODE_MARK,
                      data[1:11])
        elif flag == PICTURE_ID and len(data) == SIZE and good:
            # the loading screen only counts if there is nothing else
            found.append((0 if shown(data) == shown(LOADING_SCREEN) else 4,
                          shown(data), *revealed(data, flagged)))
        elif flag in (255, PICTURE_ID):
            if owner and owner[0] == 0 and good:
                border = basic_border(data)
                if loader_stub().code() in data or owner[5].startswith(b"zxattr "):
                    flagged = (re.match(rb"zxattr \d{3}", owner[5]) and owner[5] >= MAIN_NAME
                               or text_stub(False).code() in data)
            if len(data) not in (SIZE, 9 * SIZE) or owner and owner[0] in (0, 1, 2):
                continue
            if not good:
                damaged = True
                continue
            start = 22528 if len(data) == SIZE else 16384
            likely = 2 if not owner else 3 if owner[0] == 3 and owner[2] == start else 1
            edge, text = 0, NO_TEXT
            if len(data) == SIZE:                    # older tapes had it in the BASIC or header
                ours = bool(owner and owner[4])
                edge, text = revealed(data, flagged if ours or flagged is False else True)
                edge, text = edge or (owner[3] if owner else border), text if ours else NO_TEXT
            found.append((likely, shown(data[-SIZE:]), edge, text))
    if not found or damaged and not any(f[0] for f in found):
        raise NoPicture("The picture on this tape is damaged." if damaged
                        else "There is no picture on this tape.")
    _, attrs, border, text = max(found, key=lambda f: f[0])     # the first of the best
    return attrs, border, text, sum(1 for f in found if f[0]) or 1


def read_tape(path):
    with open(path, "rb") as f:
        raw = f.read()
    blocks = tzx_blocks(raw) if raw.startswith(TZX_HEADER) else tap_blocks(raw)
    if not blocks:
        raise ValueError("This is not a tape file, or there is no data on it.")
    return blocks


def is_tape(path):
    return path.lower().endswith((".tap", ".tzx"))


def picture_name(path):
    name = os.path.basename(path)
    if is_tape(path):
        return re.sub(r"(\.(input|fchr|full|fast))?\.(tap|tzx)$", "", name, flags=re.I)
    return split_name(name)[0]


# ---------------------------------------------------------------- .gif

def lzw(pixels, bits):
    """GIF-flavoured LZW, packed into sub-blocks."""
    clear, end = 1 << bits, (1 << bits) + 1
    out, acc, held = bytearray(), 0, 0

    def emit(code):
        nonlocal acc, held
        acc |= code << held
        held += width
        while held >= 8:
            out.append(acc & 255)
            acc >>= 8
            held -= 8

    table, width, nxt = {}, bits + 1, end + 1
    emit(clear)
    prefix = pixels[0]
    for p in pixels[1:]:
        code = table.get((prefix, p))
        if code is not None:
            prefix = code
            continue
        emit(prefix)
        if nxt < 4096:
            table[prefix, p] = nxt
            if nxt == 1 << width:
                width += 1
            nxt += 1
        else:
            emit(clear)
            table, width, nxt = {}, bits + 1, end + 1
        prefix = p
    emit(prefix)
    # the decoder adds one more entry after that code, so may widen here
    if nxt == 1 << width and width < 12:
        width += 1
    emit(end)
    if held:
        out.append(acc & 255)
    packed = bytearray()
    for i in range(0, len(out), 255):
        chunk = out[i:i + 255]
        packed += bytes([len(chunk)]) + chunk
    return bytes(packed) + b"\x00"


def pixel_rows(attrs, layer, text):
    """The picture as 192 lines of 256 palette indexes, for one half of the flash."""
    other = "ink" if layer == "paper" else "paper"
    for r in range(0, SIZE, COLS):
        squares = [(layer_colour(a, layer), layer_colour(a, other), glyph(c) if c else bytes(8))
                   for a, c in zip(attrs[r:r + COLS], text[r:r + COLS])]
        for y in range(8):
            yield bytes(fore if shape[y] >> n & 1 else back
                        for back, fore, shape in squares for n in range(7, -1, -1))


def make_gif(attrs, border, text=NO_TEXT, scale=2):
    bx, by = 32 * scale, 24 * scale
    w, h = COLS * 8 * scale + 2 * bx, ROWS * 8 * scale + 2 * by
    gif = bytearray(b"GIF89a" + struct.pack("<HHBBB", w, h, 0xF3, border, 0))
    for i in range(16):
        gif += bytes(rgb(i))
    gif += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
    side, edge = bytes([border]) * bx, bytes([border]) * (w * by)
    for layer in ("paper", "ink"):
        pixels = bytearray(edge)
        for row in pixel_rows(attrs, layer, text):
            wide = b"".join(bytes([c]) * scale for c in row)
            pixels += (side + wide + side) * scale
        pixels += edge
        gif += b"\x21\xf9\x04\x04" + struct.pack("<H", round(FLASH_SECONDS * 100)) + b"\x00\x00"
        gif += b"\x2c" + struct.pack("<HHHHB", 0, 0, w, h, 0)
        gif += b"\x04" + lzw(bytes(pixels), 4)
    return bytes(gif) + b"\x3b"


# ---------------------------------------------------------------- drawing

def line_cells(x0, y0, x1, y1):
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err, cells = dx + dy, []
    while True:
        cells.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return cells
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def rect_cells(x0, y0, x1, y1, filled):
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    return [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)
            if filled or x in (x0, x1) or y in (y0, y1)]


def connected(attrs, layers, x, y, diagonal=False):
    """The patch of matching colour around a cell. Every layer given must match."""
    def seen(cx, cy):            # what the eye sees: bright black is black
        colours = (layer_colour(attrs[cy * COLS + cx], layer) for layer in layers)
        return [c if c & 7 else 0 for c in colours]
    steps = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    if diagonal:
        steps += [(1, 1), (1, -1), (-1, 1), (-1, -1)]
    target, found, stack = seen(x, y), {(x, y)}, [(x, y)]
    while stack:
        cx, cy = stack.pop()
        for dx, dy in steps:
            n = cx + dx, cy + dy
            if (0 <= n[0] < COLS and 0 <= n[1] < ROWS
                    and n not in found and seen(*n) == target):
                found.add(n)
                stack.append(n)
    return found


# ---------------------------------------------------------------- cut and paste

class Clip:
    """Copied cells, of any shape. layer is "paper", "ink" or "both".
    Text belongs to the ink."""

    def __init__(self, attrs, text, cells, layer):
        x0, y0 = min(x for x, _ in cells), min(y for _, y in cells)
        self.w = max(x for x, _ in cells) - x0 + 1
        self.h = max(y for _, y in cells) - y0 + 1
        self.layer = layer
        self.cells = {(x - x0, y - y0): attrs[y * COLS + x] for x, y in cells}
        self.text = {(x - x0, y - y0): text[y * COLS + x] for x, y in cells
                     if layer != "paper"}


def outline_of(cells):
    """The edges of a shape as straight lines (x0, y0, x1, y1), in cell units."""
    across, down = set(), set()  # unit edges, starting at a cell corner
    for x, y in cells:
        across ^= {(x, y), (x, y + 1)}               # shared edges cancel out
        down ^= {(x, y), (x + 1, y)}
    lines = []
    for x, y in across:
        if (x - 1, y) not in across:
            end = x + 1
            while (end, y) in across:
                end += 1
            lines.append((x, y, end, y))
    for x, y in down:
        if (x, y - 1) not in down:
            end = y + 1
            while (x, end) in down:
                end += 1
            lines.append((x, y, x, end))
    return lines


def cells_touched(x0, y0, x1, y1, left, top, cell):
    """Every cell a pixel box touches, as (x0, y0, x1, y1), or None if it misses."""
    x0, x1 = sorted(((x0 - left) // cell, (x1 - left) // cell))
    y0, y1 = sorted(((y0 - top) // cell, (y1 - top) // cell))
    if x1 < 0 or y1 < 0 or x0 >= COLS or y0 >= ROWS:
        return None
    return max(x0, 0), max(y0, 0), min(x1, COLS - 1), min(y1, ROWS - 1)


def pasted(attrs, clip, left, top, layer, see_through=False, keep_bright=False):
    """A copy of attrs with clip placed on it. layer is where a one-layer clip goes."""
    out = bytearray(attrs)
    pairs = ([("paper", "paper"), ("ink", "ink")] if clip.layer == "both"
             else [(clip.layer, layer)])
    for (i, j), source in clip.cells.items():
        x, y = left + i, top + j
        if not (0 <= x < COLS and 0 <= y < ROWS):
            continue
        attr = out[y * COLS + x]
        bright = bool(attr & BRIGHT)
        for src, dst in pairs:
            colour = layer_colour(source, src) & 7
            if colour and not keep_bright:
                bright = bool(source & BRIGHT)
            if colour or not see_through:
                attr = set_layer(attr, dst, colour)
        out[y * COLS + x] = attr | BRIGHT if bright and attr & 0x3F else attr & ~BRIGHT
    return out


def pasted_text(text, clip, left, top, layer, see_through=False):
    out = bytearray(text)
    if layer == "ink" or clip.layer == "both":
        for (i, j), code in clip.text.items():
            x, y = left + i, top + j
            if 0 <= x < COLS and 0 <= y < ROWS and (code or not see_through):
                out[y * COLS + x] = code
    return out


# ---------------------------------------------------------------- UI

TOOLS = (("Pencil", "d", "pencil"), ("Line", "l", "line"), ("Rectangle", "r", "rectangle"),
         ("Filled rectangle", "g", "box"), ("Fill", "f", "fill"), ("Replace", "x", "replace"),
         ("Select", "s", "select"), ("Text", "t", "text"))
BG, FG, GRID = "#26262b", "#e8e8ea", "#3a3a40"
BUTTON, BLUE, GREEN, ACCENT = "#3a3a42", "#2f6fd0", "#238a43", "#ff9d2e"


# ---------------------------------------------------------------- icons

def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def disc(x, y, r, steps=20):
    return [(x + r * math.cos(math.tau * i / steps), y + r * math.sin(math.tau * i / steps))
            for i in range(steps)]


def bar(x0, y0, x1, y1, width):
    """A straight line of some thickness, with square ends."""
    length = math.hypot(x1 - x0, y1 - y0)
    dx, dy = (y1 - y0) / length * width / 2, (x0 - x1) / length * width / 2
    return [(x0 + dx, y0 + dy), (x1 + dx, y1 + dy), (x1 - dx, y1 - dy), (x0 - dx, y0 - dy)]


# Drawn on a 24 x 24 grid: "+" adds a shape, "-" cuts it out of what is there so far.
ICONS = {
    "paper": [("+", [(4, 1), (14, 1), (20, 7), (20, 23), (4, 23)]),
              ("-", bar(13.6, 1, 13.6, 8.1, 1.4)), ("-", bar(13, 7.6, 20, 7.6, 1.4)),
              ("-", rect(7, 11, 17, 12.5)), ("-", rect(7, 14.7, 17, 16.2)),
              ("-", rect(7, 18.4, 13, 19.9))],
    "ink": [("+", [(12, 23), (5, 11), (8.6, 4.6), (15.4, 4.6), (19, 11)]),
            ("+", rect(8, 1, 16, 3.4)), ("-", bar(12, 23, 12, 12, 1.5)), ("-", disc(12, 11, 2.1))],
    "pencil": [("+", bar(6.6, 17.4, 20, 4, 6)), ("+", [(2, 22), (4.4, 15.2), (8.8, 19.6)]),
               ("-", bar(4.1, 14.9, 9.1, 19.9, 1.1)), ("-", bar(14, 5.6, 18.4, 10, 1.3))],
    "line": [("+", bar(3.5, 20.5, 20.5, 3.5, 2.8))],
    "rectangle": [("+", rect(2, 4, 22, 20)), ("-", rect(4.4, 6.4, 19.6, 17.6))],
    "box": [("+", rect(2, 4, 22, 20))],
    "fill": [("+", [(2, 12), (10.5, 3.5), (19, 12), (10.5, 20.5)]),
             ("-", [(5.2, 11.4), (10.5, 6.1), (15.8, 11.4)]), ("+", bar(5.5, 1, 11, 7, 1.8)),
             ("+", disc(20.6, 18.6, 2.6)), ("+", [(20.6, 12.4), (18.3, 17.6), (22.9, 17.6)])],
    "replace": [("+", rect(1, 1, 10.5, 10.5)), ("-", rect(3, 3, 8.5, 8.5)),
                ("+", rect(13.5, 13.5, 23, 23)), ("+", rect(13, 4.6, 19.4, 6.8)),
                ("+", rect(17.2, 4.6, 19.4, 9)), ("+", [(14.8, 8), (21.8, 8), (18.3, 12.2)])],
    "select": [("+", rect(x, y, x + 4, y + 2.2)) for x in (2, 7.35, 12.65, 18) for y in (3, 18.8)]
    + [("+", rect(x, y, x + 2.2, y + 3.6)) for x in (2, 19.8) for y in (3, 7.5, 12.9, 17.4)],
    "flash": [("+", [(14.5, 1), (4.5, 13.6), (11, 13.6), (8.5, 23), (19.5, 9.4), (13, 9.4)])],
    "stop": [("+", rect(4, 4, 20, 20))],
    "text": [("+", rect(3, 2.5, 21, 6.5)), ("+", rect(3, 2.5, 5.6, 9.5)),
             ("+", rect(18.4, 2.5, 21, 9.5)), ("+", rect(10, 2.5, 14, 21.5)),
             ("+", rect(7.6, 19, 16.4, 21.5))],
    # a ghost of our own: arms up, saying boo
    "ghost": [("+", disc(12, 9.5, 7.6, 32)), ("+", rect(4.4, 9.5, 19.6, 19.6)),
              ("+", disc(6.95, 19.6, 2.55)), ("+", disc(12, 19.6, 2.55)),
              ("+", disc(17.05, 19.6, 2.55)), ("+", bar(5, 14.6, 1.6, 10.6, 2.8)),
              ("+", bar(19, 14.6, 22.4, 10.6, 2.8)), ("-", disc(9.2, 8.6, 1.5)),
              ("-", disc(14.8, 8.6, 1.5)), ("-", disc(12, 13.4, 2))],
    "save": [("+", [(2, 2), (17.6, 2), (22, 6.4), (22, 22), (2, 22)]), ("-", rect(6.4, 2, 16, 8.6)),
             ("+", rect(12, 3, 14.4, 7.4)), ("-", rect(5.6, 12, 18.4, 22)),
             ("+", rect(7.4, 14.2, 16.6, 15.6)), ("+", rect(7.4, 17.4, 16.6, 18.8))],
    "load": [("+", [(1, 4), (9, 4), (11.4, 6.8), (22, 6.8), (22, 21), (1, 21)]),
             ("-", rect(1, 9.4, 22, 10.8))],
}


def inside(shape, x, y):
    """Is a point inside a polygon? Counts the edges to one side of it."""
    hit = False
    for (x0, y0), (x1, y1) in zip(shape, shape[1:] + shape[:1]):
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            hit = not hit
    return hit


@functools.lru_cache(maxsize=None)
def icon_png(name, size, fine=4):
    """An icon as a white PNG with a smooth, transparent edge."""
    n, step = size * fine, 24 / (size * fine)
    spots = [bytearray(n) for _ in range(n)]
    for sign, shape in ICONS[name]:
        xs, ys = zip(*shape)
        for j in range(max(0, int(min(ys) / step)), min(n, int(max(ys) / step) + 1)):
            for i in range(max(0, int(min(xs) / step)), min(n, int(max(xs) / step) + 1)):
                if inside(shape, (i + 0.5) * step, (j + 0.5) * step):
                    spots[j][i] = sign == "+"
    rows = b""
    for y in range(size):
        block = spots[y * fine:(y + 1) * fine]
        rows += b"\x00" + b"".join(
            b"\xff\xff\xff" + bytes([255 * sum(sum(r[x * fine:(x + 1) * fine]) for r in block)
                                     // fine ** 2]) for x in range(size))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class IconSet:
    """Every icon at one size. Changing the size changes them wherever they are shown."""

    def __init__(self, root):
        self.size = 0
        self.images = {name: tk.PhotoImage(master=root) for name in ICONS}

    def resize(self, size):
        if size != self.size:
            self.size = size
            for name, image in self.images.items():
                image.configure(data=icon_png(name, size), format="png")

    def __getitem__(self, name):
        return self.images[name]


# ---------------------------------------------------------------- characters on screen

@functools.lru_cache(maxsize=None)
def shares(size):
    """For each pixel of a square this size, how much of it is in each eighth of the square."""
    return [[max(0, min(x + 1, (n + 1) * size / 8) - max(x, n * size / 8)) for n in range(8)]
            for x in range(size)]


def glyph_ppm(code, size, fore, back):
    """A character at any size, with the edges smoothed when it isn't a multiple of 8."""
    lines = [[sum(share for n, share in enumerate(part) if row >> 7 - n & 1)
              for part in shares(size)] for row in glyph(code)]
    out = bytearray()
    for part in shares(size):
        for x in range(size):
            lit = min(1, sum(share * line[x] for share, line in zip(part, lines) if share))
            out += bytes(round(b + (f - b) * lit) for f, b in zip(fore, back))
    return b"P6 %d %d 255\n" % (size, size) + bytes(out)


class Glyphs:
    """Characters as Tk images, kept for as long as they are the size in use."""

    def __init__(self, root):
        self.root, self.images = root, {}

    def get(self, code, size, fore, back):
        key = code, size, fore, back
        if key not in self.images:
            self.images[key] = tk.PhotoImage(master=self.root, data=glyph_ppm(*key))
        return self.images[key]

    def keep(self, sizes):
        self.images = {key: image for key, image in self.images.items() if key[1] in sizes}


class Palette(tk.Toplevel):
    """Every character and keyword that can go in a picture's text."""
    CELL = 24

    def __init__(self, app):
        super().__init__(app.root, bg=BG, padx=10, pady=8)
        self.app, self.over = app, None
        self.title("Text")
        self.resizable(False, False)
        self.transient(app.root)
        self.hint = tk.StringVar()
        self.codes = [*range(32, 128), *range(128, 144)]
        self.canvas = tk.Canvas(self, width=16 * self.CELL, height=7 * self.CELL, bg="black",
                                highlightthickness=0)
        self.canvas.pack()
        self.items = [self.canvas.create_image(
            n % 16 * self.CELL + self.CELL // 2, n // 16 * self.CELL + self.CELL // 2)
            for n in range(len(self.codes))]
        self.box = self.canvas.create_rectangle(0, 0, 0, 0, outline=ACCENT, state="hidden")
        self.canvas.bind("<Button-1>", self.pick)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Leave>", lambda _e: self.leave())
        words = tk.Frame(self, bg=BG)
        words.pack(fill="x", pady=8)
        look = dict(bg=BUTTON, fg=FG, font=app.palette_font, pady=1)
        for n, word in enumerate(sorted(TOKENS)):
            b = tk.Label(words, text=word, **look)
            b.grid(row=n // 7, column=n % 7, sticky="ew", padx=1, pady=1)
            b.bind("<Button-1>", lambda _e, w=word: app.type_word(w))
            b.bind("<Enter>", lambda _e, w=word: self.hint.set(
                w + ": a keyword, so one byte however long it is"))
            b.bind("<Leave>", lambda _e: self.hint.set(""))
        for column in range(7):
            words.columnconfigure(column, weight=1, uniform="words")
        tk.Checkbutton(self, text="INVERSE (Ctrl+I)", variable=app.inverse, command=self.draw,
                       takefocus=0, bg=BG, fg=FG, selectcolor=BG, activebackground=BG,
                       activeforeground=FG, font=app.palette_font).pack(side="left")
        tk.Label(self, textvariable=self.hint, bg=BG, fg=FG, font=app.palette_font).pack(side="right")
        self.bind("<Key>", app.on_key)
        self.protocol("WM_DELETE_WINDOW", self.withdraw)
        self.draw()
        self.update_idletasks()
        # over the clipboards, and past the edge of the window if there is room on the screen
        root = app.root
        x = root.winfo_rootx() + app.area.winfo_x() + app.side.winfo_x() + app.clips[0].canvas.winfo_x()
        x = min(x, root.winfo_screenwidth() - self.winfo_reqwidth() - 20)
        y = root.winfo_rooty() + root.winfo_height() - self.winfo_reqheight() - 60
        self.geometry("+%d+%d" % (max(0, x), max(0, y)))

    def code(self, n):
        """What the nth character is, with INVERSE as it is set."""
        code = self.codes[n]
        if self.app.inverse.get():
            code = 271 - code if code >= 128 else 143 if code == 32 else code + 128
        return code

    def draw(self):
        for n, item in enumerate(self.items):
            self.canvas.itemconfig(item, image=self.app.palette_glyphs.get(
                self.code(n), 16, (232, 232, 234), (38, 38, 43)))

    def at(self, event):
        x, y = event.x // self.CELL, event.y // self.CELL
        return y * 16 + x if 0 <= x < 16 and 0 <= y < 7 else None

    def hover(self, event):
        n = self.at(event)
        if n is None:
            return
        x, y = n % 16 * self.CELL, n // 16 * self.CELL
        self.canvas.coords(self.box, x, y, x + self.CELL - 1, y + self.CELL - 1)
        self.canvas.itemconfig(self.box, state="normal")
        self.hint.set("CHR$ %d" % self.codes[n])

    def leave(self):
        self.canvas.itemconfig(self.box, state="hidden")
        self.hint.set("")

    def pick(self, event):
        n = self.at(event)
        if n is not None:
            code = self.code(n)
            self.app.type_codes([0 if code in (32, 128) else code])


# ---------------------------------------------------------------- tape browser

SCREEN = 6144                        # bytes of pixels before a SCREEN$'s attributes
HEADERS = {0: "Program", 1: "Numbers", 2: "Characters", 3: "Code"}


def view_buttons(parent, app, view, ghost, command, hint):
    """I, P and F, and G if ghost is given, as icons that explain themselves in hint."""
    look = dict(indicatoron=False, takefocus=0, bg=BUTTON, selectcolor=BLUE, bd=0,
                width=app.icons.size + 14, height=app.icons.size + 8,
                activebackground="#4a4a54", command=command)
    made = [tk.Radiobutton(parent, image=app.icons[icon], value=value, variable=view, **look)
            for icon, value in (("ink", "ink"), ("paper", "paper"), ("flash", "flash"))]
    tips = ["Show the ink layer", "Show the paper layer", "Show both layers, flashing"]
    if ghost:
        made.append(tk.Checkbutton(parent, image=app.icons["ghost"], variable=ghost, **look))
        tips.append("Ghost: show dots of the other layer")
    for b, tip in zip(made, tips):
        b.pack(side="left", padx=(0, 3))
        b.bind("<Enter>", lambda _e, t=tip: hint.set(t))
        b.bind("<Leave>", lambda _e: hint.set(""))
    return made


def describe_block(flag, data, state):
    """A block's row in the browser's table: type, name, length, start, state."""
    if flag == 0 and len(data) == 17:
        name = "".join(chr(b) if 32 <= b < 127 else "." for b in data[1:11]).rstrip()
        start = data[13] | data[14] << 8
        if data[0] == 0 and start >= 32768:
            start = "-"              # a program that doesn't start by itself
        return (HEADERS.get(data[0], "Type %d" % data[0]), name, data[11] | data[12] << 8,
                start if data[0] in (0, 3) else "-", state)
    kind = flag if isinstance(flag, str) else {255: "data", PICTURE_ID: "picture"}.get(
        flag, "flag %d" % flag)
    return kind, "-", len(data), "-", state


@functools.lru_cache(maxsize=None)
def pixel_run(byte, attr, swapped):
    """Eight pixels as RGB bytes."""
    ink, paper = (bytes(rgb(layer_colour(attr, layer))) for layer in ("ink", "paper"))
    if swapped and attr & FLASH:
        ink, paper = paper, ink
    return b"".join(ink if byte & 128 >> i else paper for i in range(8))


def render_screen(data, swapped):
    """A 6912-byte SCREEN$ as a 256x192 PPM."""
    out = []
    for y in range(192):
        line = (y & 0xC0) << 5 | (y & 7) << 8 | (y & 0x38) << 2
        attrs = SCREEN + (y >> 3) * COLS
        out += [pixel_run(data[line + x], data[attrs + x], swapped) for x in range(COLS)]
    return b"P6 256 192 255\n" + b"".join(out)


def render_attrs(data, layer):
    """768 attributes as a 32x24 PPM."""
    return b"P6 32 24 255\n" + b"".join(bytes(rgb(layer_colour(a, layer))) for a in data)


class TapeBrowser(tk.Toplevel):
    """Pick a block and slide along it, looking for a picture. After wait_window(),
    result holds the 768 bytes and a description of where they were, or None."""

    def __init__(self, app, title, blocks, message):
        super().__init__(app.root, bg=BG, padx=12, pady=10)
        self.title(title)
        self.resizable(False, False)
        self.transient(app.root)
        self.blocks, self.result, self.phase, self.timer = blocks, None, "paper", None
        self.pos = tk.IntVar(value=0)
        self.hex = tk.StringVar(value="0000")
        self.view = tk.StringVar(value="paper")
        self.full = tk.BooleanVar(value=False)
        text = {"bg": BG, "fg": FG, "font": app.font}

        tk.Label(self, text=message, anchor="w", **text).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        left = tk.Frame(self, bg=BG)
        left.grid(row=1, column=0, sticky="ns", padx=(0, 12))
        columns = (("#", 36), ("Type", 90), ("Name", 110), ("Length", 64), ("Start", 60), ("OK", 72))
        # fixed sizes, so the rows fit their text on a scaled display too
        table_font, style = app.font.copy(), ttk.Style(self)
        table_font.config(size=-13)
        style.configure("Tape.Treeview", font=table_font, rowheight=20)
        style.configure("Tape.Treeview.Heading", font=table_font)
        self.table = ttk.Treeview(left, show="headings", selectmode="browse", style="Tape.Treeview",
                                  columns=[c for c, _ in columns], height=17)
        for name, width in columns:
            self.table.heading(name, text=name)
            self.table.column(name, width=width, stretch=False,
                              anchor="w" if name in ("Type", "Name") else "e")
        self.table_font = table_font     # Tk forgets fonts that Python lets go of
        bar = ttk.Scrollbar(left, command=self.table.yview)
        self.table.config(yscrollcommand=bar.set)
        self.table.pack(side="left", fill="y")
        bar.pack(side="left", fill="y")
        for i, block in enumerate(blocks):
            self.table.insert("", "end", iid=str(i), values=(i + 1,) + describe_block(*block))

        right = tk.Frame(self, bg=BG)
        right.grid(row=1, column=1)
        self.canvas = tk.Canvas(right, width=512, height=384, highlightthickness=0, bg="black")
        self.canvas.pack()
        self.picture = self.canvas.create_image(0, 0, anchor="nw")
        for i in range(0, 513, 16):
            self.canvas.create_line(i, 0, i, 384, fill=GRID, tags="grid")
            self.canvas.create_line(0, i, 512, i, fill=GRID, tags="grid")
        views = tk.Frame(right, bg=BG)
        views.pack(fill="x", pady=(6, 0))
        self.hint = tk.StringVar()
        self.view_buttons = view_buttons(views, app, self.view, None, self.show, self.hint)
        tk.Label(views, textvariable=self.hint, **text).pack(side="left", padx=6)
        tk.Checkbutton(
            views, text="Render full SCREEN$", variable=self.full, command=self.change_mode,
            takefocus=0, selectcolor=BG, activebackground=BG, activeforeground=FG,
            **text).pack(side="right")

        slide = tk.Frame(self, bg=BG)
        slide.grid(row=2, column=0, columnspan=2, sticky="ew", pady=10)
        self.scale = tk.Scale(slide, variable=self.pos, orient="horizontal", showvalue=False,
                              takefocus=0, command=lambda _v: self.show(), bg=BUTTON,
                              troughcolor="#18181b", highlightthickness=0, bd=0, width=18)
        self.scale.pack(side="left", fill="x", expand=True)
        self.entry = tk.Entry(slide, textvariable=self.hex, width=6, justify="center", font=app.font)
        self.entry.pack(side="left", padx=8)
        for label, step in (("\u25b2", 1), ("\u25bc", -1)):
            tk.Button(slide, text=label, command=lambda s=step: self.step(s), takefocus=0, width=3,
                      bg=BUTTON, fg=FG, bd=0, font=app.font, repeatdelay=300,
                      repeatinterval=30).pack(side="left", padx=1)

        buttons = tk.Frame(self, bg=BG)
        buttons.grid(row=3, column=0, columnspan=2, sticky="e")
        for label, command, colour in (("Load", self.load, BLUE), ("Cancel", self.destroy, BUTTON)):
            tk.Button(buttons, text=label, command=command, takefocus=0, width=10, pady=4,
                      bg=colour, fg="white", bd=0, font=app.font).pack(side="left", padx=(8, 0))

        self.table.bind("<<TreeviewSelect>>", lambda _e: self.pick())
        self.entry.bind("<Return>", self.typed)
        self.entry.bind("<FocusOut>", self.typed)
        for key, step in (("Left", -1), ("Right", 1), ("Prior", -COLS), ("Next", COLS)):
            for widget in (self, self.table):        # the table has uses of its own for these
                widget.bind("<%s>" % key, lambda e, s=step: self.key_step(e, s))
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Destroy>", self.stop_flash)
        # the longest block is the likeliest place to look
        start = str(max(range(len(blocks)), key=lambda i: len(blocks[i][1])))
        self.table.selection_set(start)
        self.table.focus(start)
        self.table.see(start)
        self.table.focus_set()
        self.pick()
        self.grab_set()

    def data(self):
        return self.blocks[int(self.table.selection()[0])][1]

    def go(self, pos):
        """Move the pointer, keeping the whole picture inside the block if it fits."""
        window = SCREEN + SIZE if self.full.get() else SIZE
        last = max(0, len(self.data()) - window)
        self.scale.config(to=last, state="normal" if last else "disabled")
        self.pos.set(min(max(pos, 0), last))
        self.show()

    def pick(self):
        self.go(0)

    def step(self, amount):
        self.go(self.pos.get() + amount)

    def key_step(self, event, amount):
        if event.widget is self.entry:
            return None              # let the cursor move in the hex box
        self.step(amount)
        return "break"

    def typed(self, _event):
        try:
            self.go(int(self.hex.get().strip().lstrip("$#"), 16))
        except ValueError:
            self.show()              # not hex: put the old position back

    def change_mode(self):
        """Keep the same attributes in view."""
        self.go(self.pos.get() + (-SCREEN if self.full.get() else SCREEN))

    def window(self):
        """The bytes in view, with black for any that the block doesn't have."""
        size = SCREEN + SIZE if self.full.get() else SIZE
        return bytes(self.data()[self.pos.get():self.pos.get() + size]).ljust(size, b"\x00")

    def show(self):
        full, data = self.full.get(), self.window()
        self.hex.set("%04X" % self.pos.get())
        for b in self.view_buttons:
            b.config(state="disabled" if full else "normal")
        flashing = any(a & FLASH for a in data[-SIZE:]) if full else self.view.get() == "flash"
        if flashing and not self.timer:
            self.timer = self.after(round(FLASH_SECONDS * 1000), self.flash)
        elif self.timer and not flashing:
            self.stop_flash()
        if full:
            image = tk.PhotoImage(master=self, data=render_screen(data, self.phase == "ink")).zoom(2)
        else:
            layer = self.phase if flashing else self.view.get()
            image = tk.PhotoImage(master=self, data=render_attrs(data, layer)).zoom(16)
        self.canvas.itemconfig(self.picture, image=image)
        self.canvas.itemconfig("grid", state="hidden" if full else "normal")
        self.image = image           # Tk forgets pictures that Python lets go of

    def flash(self):
        self.timer = None
        self.phase = "ink" if self.phase == "paper" else "paper"
        self.show()

    def stop_flash(self, _event=None):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer, self.phase = None, "paper"

    def load(self):
        block = int(self.table.selection()[0]) + 1
        data = self.window()[-SIZE:]
        whole = len(self.data()) == SIZE             # then it may be one of our pictures
        self.result = (shown(data), *(revealed(data) if whole
                                      else (0, NO_TEXT)),
                       "block %d at %04X" % (block, self.pos.get()))
        self.destroy()


# ---------------------------------------------------------------- merge

def render_small(attrs, layer, ghost, text):
    """A picture as a 256 x 192 PPM, with dots of the other layer if ghost."""
    other, colours, out = "ink" if layer == "paper" else "paper", [bytes(rgb(i)) for i in range(16)], []
    for y, row in enumerate(pixel_rows(attrs, layer, text)):
        line = bytearray().join(colours[c] for c in row)
        if ghost and 3 <= y % 8 < 5:
            at = y // 8 * COLS
            for x in range(COLS):
                if not text[at + x]:
                    line[x * 24 + 9:x * 24 + 15] = colours[layer_colour(attrs[at + x], other)] * 2
        out.append(bytes(line))
    return b"P6 256 192 255\n" + b"".join(out)


class MergeWindow(tk.Toplevel):
    """Collect .bin files, put them in order, and write them all to one tape."""

    def __init__(self, app):
        super().__init__(app.root, bg=BG, padx=12, pady=10)
        self.title("Merge pictures onto one tape")
        self.resizable(False, False)
        self.transient(app.root)
        self.app, self.pictures = app, {}            # table row: (attrs, border, text)
        self.dragged, self.phase, self.timer = None, "paper", None
        self.view = tk.StringVar(value="paper")
        self.ghost = tk.BooleanVar(value=False)
        self.summary = tk.StringVar()
        self.table_font, style = app.font.copy(), ttk.Style(self)
        self.table_font.config(size=-13)
        style.configure("Tape.Treeview", font=self.table_font, rowheight=20)
        style.configure("Tape.Treeview.Heading", font=self.table_font)

        left = tk.Frame(self, bg=BG)
        left.grid(row=0, column=0, rowspan=2, sticky="ns")
        columns = (("#", 36), ("File", 230), ("Border", 90))
        self.table = ttk.Treeview(left, show="headings", selectmode="browse", height=12,
                                  style="Tape.Treeview", columns=[c for c, _ in columns])
        for name, width in columns:
            self.table.heading(name, text=name)
            self.table.column(name, width=width, stretch=False, anchor="e" if name == "#" else "w")
        bar = ttk.Scrollbar(left, command=self.table.yview)
        self.table.config(yscrollcommand=bar.set)
        self.table.pack(side="left", fill="y")
        bar.pack(side="left", fill="y")

        self.canvas = tk.Canvas(self, width=COLS * 8, height=ROWS * 8, highlightthickness=0,
                                bg="black")
        self.canvas.grid(row=0, column=1, sticky="n", padx=(12, 0))
        self.picture = self.canvas.create_image(0, 0, anchor="nw")
        beside = tk.Frame(self, bg=BG)
        beside.grid(row=1, column=1, sticky="nw", padx=(12, 0), pady=6)
        views = tk.Frame(beside, bg=BG)
        views.pack(anchor="w")
        self.hint = tk.StringVar()
        view_buttons(views, app, self.view, self.ghost, self.show, self.hint)
        tk.Label(beside, textvariable=self.hint, bg=BG, fg=FG, font=app.font, anchor="nw",
                 justify="left", wraplength=COLS * 8, height=3).pack(anchor="w", pady=6)

        tk.Label(self, textvariable=self.summary, bg=BG, fg=FG, font=app.font, anchor="w").grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=8)
        buttons = tk.Frame(self, bg=BG)
        buttons.grid(row=3, column=0, columnspan=2, sticky="ew")
        for text, command, colour, side in (
                ("Add files...", self.add, BUTTON, "left"), ("Remove", self.remove, BUTTON, "left"),
                ("Close", self.destroy, BUTTON, "right"), ("MERGE", self.merge, BLUE, "right")):
            tk.Button(buttons, text=text, command=command, takefocus=0, width=11, pady=4, bg=colour,
                      fg="white", bd=0, font=app.font).pack(side=side, padx=3)

        self.table.bind("<<TreeviewSelect>>", lambda _e: self.show())
        self.table.bind("<Button-1>", self.grab)
        self.table.bind("<B1-Motion>", self.drag)
        self.table.bind("<ButtonRelease-1>", self.drop)
        self.table.bind("<Delete>", lambda _e: self.remove())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Destroy>", self.stop_flash)
        for name, data in (("reelfull", REELFULL), ("chris", CHRIS)):
            self.insert(name, shown(data), *revealed(data))
        self.table.selection_set(self.rows()[0])
        self.update_table()
        self.show()
        self.grab_set()

    def insert(self, name, attrs, border, text):
        row = self.table.insert("", "end", values=("", name, "%d %s" % (border, NAMES[border])))
        self.pictures[row] = attrs, border, text
        return row

    def rows(self):
        return self.table.get_children()

    def update_table(self):
        """Number the rows and add up the tape."""
        for i, row in enumerate(self.rows(), 1):
            self.table.set(row, "#", i)
        if self.rows():
            seconds = round(tape_seconds(self.tape()))
            self.summary.set("Pictures: %d.  Tape length: %d:%02d.  Drag the rows to reorder them." % (
                len(self.rows()), seconds // 60, seconds % 60))
        else:
            self.summary.set("Add some .bin files to begin.")

    def tape(self):
        return input_tap([self.pictures[row] for row in self.rows()])

    def add(self):
        paths = filedialog.askopenfilenames(
            parent=self, initialdir=self.app.folder, filetypes=[("Attribute files", "*.bin")])
        failed, row = [], None
        for path in paths:
            try:
                picture = read_bin(path)
                hide(*picture)                       # can it go on a tape?
            except (OSError, ValueError) as e:
                failed.append("%s: %s" % (os.path.basename(path), e))
                continue
            self.app.folder = os.path.dirname(path)
            row = self.insert(os.path.basename(path), *picture)
        if row:
            self.table.selection_set(row)
            self.table.see(row)
        self.update_table()
        if failed:
            messagebox.showerror("zxattr", "\n".join(failed), parent=self)

    def remove(self):
        for row in self.table.selection():
            near = self.table.next(row) or self.table.prev(row)
            self.table.delete(row)
            del self.pictures[row]
            if near:
                self.table.selection_set(near)
        self.update_table()
        self.show()

    def grab(self, event):
        self.dragged = self.table.identify_row(event.y) or None

    def drag(self, event):
        over = self.table.identify_row(event.y)
        if self.dragged and over and over != self.dragged:
            self.table.move(self.dragged, "", self.table.index(over))
            self.update_table()

    def drop(self, _event):
        self.dragged = None

    def show(self):
        chosen, flashing = self.table.selection(), self.view.get() == "flash"
        if flashing and not self.timer:
            self.timer = self.after(round(FLASH_SECONDS * 1000), self.flash)
        elif self.timer and not flashing:
            self.stop_flash()
        if not chosen:
            self.canvas.itemconfig(self.picture, image="")
            return
        layer = self.phase if flashing else self.view.get()
        attrs, _border, text = self.pictures[chosen[0]]
        self.image = tk.PhotoImage(master=self, data=render_small(
            attrs, layer, self.ghost.get(), text))
        self.canvas.itemconfig(self.picture, image=self.image)

    def flash(self):
        self.timer = None
        self.phase = "ink" if self.phase == "paper" else "paper"
        self.show()

    def stop_flash(self, _event=None):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer, self.phase = None, "paper"

    def merge(self):
        if not self.rows():
            return
        typed = filedialog.asksaveasfilename(
            parent=self, initialdir=self.app.folder, initialfile="merged",
            filetypes=[("Tapes", "*.tap *.tzx")])
        tape = self.tape()
        if self.app.write_set(typed, lambda name: {
                ".input.tap": tape, ".input.tzx": input_tzx(tape, name, len(self.rows()))}):
            self.summary.set(self.app.status.get())


# ---------------------------------------------------------------- screens

def luminance(colour):
    """Perceived brightness of a "#rrggbb" colour, 0 to 1 (the WCAG formula)."""
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@functools.lru_cache(maxsize=None)
def cross_look(a, b):
    """Crosshair (colour, thickness 1-3) for the line between two cells of these colours."""
    dark, light = sorted((luminance(a), luminance(b)))
    if light == 0:
        return "#7c7c84", 1          # black: a little brighter than the grid
    if light < 0.4:
        return "#c8c8c8", 2          # blue, red and magenta
    if dark == 0:
        return "#707070", 2          # has to show against both sides
    return "#000000", 3              # green to white: thicker, as the grid is dark too


class Screen:
    """A 32x24 picture on its own canvas: the main one, or a clipboard."""

    def __init__(self, parent, app, grid):
        self.app, self.grid = app, grid
        self.attrs, self.text = bytearray([FLASH]) * SIZE, bytearray(SIZE)
        self.shows = tk.StringVar(value="paper")     # "paper", "ink" or "flash"
        self.ghost = tk.BooleanVar(value=grid)
        # the main picture has a separate setting for View, so that starts out clean
        self.flash_ghost = tk.BooleanVar(value=False) if grid else self.ghost
        self.cell = self.left = self.top = 0
        self.drawn, self.looks = None, {}
        c = self.canvas = tk.Canvas(parent, highlightthickness=0, cursor="crosshair", bg="black")
        self.cells = [c.create_rectangle(0, 0, 1, 1, width=int(grid)) for _ in range(SIZE)]
        self.dots = [c.create_rectangle(0, 0, 1, 1, width=0) for _ in range(SIZE)]
        self.letters = {}                            # images of text, by square
        self.above = c.create_line(0, 0, 0, 0, state="hidden")       # they go under this
        self.cross_at = None
        self.cross = [c.create_line(0, 0, 0, 0, state="hidden", capstyle="projecting")
                      for _ in range(2 * (COLS + ROWS) if grid else 0)]
        self.rubber = c.create_rectangle(0, 0, 0, 0, outline="white", state="hidden")
        self.outlined = None
        for button in (1, 3):
            c.bind("<Button-%d>" % button, lambda e: app.press(self, e))
            c.bind("<B%d-Motion>" % button, lambda e: app.move(self, e))
            c.bind("<ButtonRelease-%d>" % button, app.release)
        c.bind("<Shift-Double-Button-1>", lambda e: app.press(self, e, diagonal=True))
        c.bind("<Motion>", lambda e: app.hover(self, e))
        c.bind("<Leave>", lambda _e: self.show_cross(None))

    def layers(self):
        """The layers that editing here works on."""
        return ("paper", "ink") if self.shows.get() == "flash" else (self.shows.get(),)

    def cell_at(self, event):
        return (event.x - self.left) // self.cell, (event.y - self.top) // self.cell

    def place(self, x, y, w, h, cell):
        self.canvas.place(x=x, y=y, width=w, height=h)
        left, top = (w - COLS * cell) // 2, (h - ROWS * cell) // 2
        if (cell, left, top) == (self.cell, self.left, self.top):
            return
        self.cell, self.left, self.top = cell, left, top
        gap = round(cell * 0.35)
        for i in range(SIZE):
            x, y = left + i % COLS * cell, top + i // COLS * cell
            self.canvas.coords(self.cells[i], x, y, x + cell, y + cell)
            self.canvas.coords(self.dots[i], x + gap, y + gap,
                               x + cell - gap + 1, y + cell - gap + 1)
        self.looks.clear()
        self.drawn = None
        self.show_cross(None)

    def draw(self, attrs, text, phase):
        flashing = self.shows.get() == "flash"
        layer = phase if flashing else self.shows.get()
        ghost = (self.flash_ghost if flashing else self.ghost).get()
        if not self.app.show_text.get():
            text = NO_TEXT
        wanted = (bytes(attrs), bytes(text), layer, ghost, flashing)
        if wanted == self.drawn:
            return
        self.drawn = wanted
        other = "ink" if layer == "paper" else "paper"
        for i, attr in enumerate(attrs):
            main = HEX[layer_colour(attr, layer)]
            edge = GRID if self.grid and not flashing else main
            dot = HEX[layer_colour(attr, other)] if ghost else ""
            if dot == main or text[i]:
                dot = ""
            letter = self.letter(attr, text[i], layer, other, edge != main) if text[i] else None
            look = (main, edge, dot, letter)
            if self.looks.get(i) != look:
                self.looks[i] = look
                self.canvas.itemconfig(self.cells[i], fill=main, outline=edge)
                self.canvas.itemconfig(self.dots[i], fill=dot)
                self.draw_letter(i, letter, edge != main)

    def letter(self, attr, code, layer, other, inset):
        """What Glyphs needs for a square's character, or None if it can't be seen."""
        back, fore = (tuple(rgb(layer_colour(attr, which))) for which in (layer, other))
        if attr & 7 == attr >> 3 & 7:                # solid, so show it in grey while editing
            if self.shows.get() == "flash":
                return None
            fore = (112, 112, 120) if sum(back) < 300 else (150, 150, 158)
        return code, max(1, self.cell - inset), fore, back

    def draw_letter(self, i, letter, inset):
        item = self.letters.get(i)
        if not letter:
            if item:
                self.canvas.itemconfig(item, state="hidden", image="")
            return
        if not item:
            item = self.letters[i] = self.canvas.create_image(0, 0, anchor="nw")
            self.canvas.tag_lower(item, self.above)
        self.canvas.coords(item, self.left + i % COLS * self.cell + inset,
                           self.top + i // COLS * self.cell + inset)
        self.canvas.itemconfig(item, image=self.app.glyphs.get(*letter), state="normal")

    def draw_outline(self, cells):
        """Dashed line round some cells, or none."""
        wanted = (cells, self.cell, self.left, self.top)
        if wanted == self.outlined:
            return
        self.outlined = wanted
        self.canvas.delete("outline")
        lines = [(self.left + x0 * self.cell, self.top + y0 * self.cell,
                  self.left + x1 * self.cell, self.top + y1 * self.cell)
                 for x0, y0, x1, y1 in outline_of(cells or ())]
        for look in ({"fill": "black", "width": 4 if self.grid else 3, "capstyle": "projecting"},
                     {"fill": "white", "width": 2 if self.grid else 1, "dash": (4, 4)}):
            for line in lines:
                self.canvas.create_line(*line, tags="outline", **look)

    def show_cross(self, at):
        """Light the grid lines either side of one cell's column and row, in pieces
        one cell long so that each can suit the colours next to it."""
        if not (self.grid and self.shows.get() != "flash" and at
                and 0 <= at[0] < COLS and 0 <= at[1] < ROWS):
            at = None
        if at is None and self.cross_at is None:
            return
        self.cross_at = at
        if at is None:
            for item in self.cross:
                self.canvas.itemconfig(item, state="hidden")
            return
        outside, c = HEX[self.app.border], self.cell

        def seen(x, y):
            inside = 0 <= x < COLS and 0 <= y < ROWS
            return self.looks[y * COLS + x][0] if inside else outside
        pieces = [(x, y, x, y + 1, seen(x - 1, y), seen(x, y))
                  for x in (at[0], at[0] + 1) for y in range(ROWS)]
        pieces += [(x, y, x + 1, y, seen(x, y - 1), seen(x, y))
                   for y in (at[1], at[1] + 1) for x in range(COLS)]
        for item, (x0, y0, x1, y1, a, b) in zip(self.cross, pieces):
            colour, thickness = cross_look(a, b)
            self.canvas.coords(item, self.left + x0 * c, self.top + y0 * c,
                               self.left + x1 * c, self.top + y1 * c)
            self.canvas.itemconfig(item, fill=colour, state="normal",
                                   width=1 if thickness == 1 else max(thickness, c * thickness // 20))


class App:
    BASE_W, BASE_H = 1240, 730      # starting window at 96 dpi
    MIN_FONT, MAX_FONT = 7, 40      # panel text height in pixels
    MIN_CELL = 10

    def __init__(self, root):
        self.root = root
        self.border = 0
        self.name = "untitled"
        self.folder = None
        self.undo_stack, self.redo_stack = [], []
        self.drag = None             # a drawing stroke in progress, see press()
        self.phase, self.timer = "paper", None
        self.band = None             # screen and pixel corner where a selection drag began
        self.selection = None        # screen, frozenset of cells
        self.clip = None
        self.floating = None         # clip being placed: screen, left, top, see_through

        self.layer = tk.StringVar(value="paper")
        self.colours = {1: 7, 3: 0}  # mouse button: palette index, 8-15 are BRIGHT
        self.keep = tk.BooleanVar(value=False)       # leave each cell's own BRIGHT alone
        self.show_text = tk.BooleanVar(value=True)
        self.inverse = tk.BooleanVar(value=False)
        self.caret, self.margin = None, 0            # where typing goes, and ENTER's column
        self.glyphs, self.palette_glyphs, self.palette = Glyphs(root), Glyphs(root), None
        self.tool = tk.StringVar(value="Pencil")
        self.status, self.counts = tk.StringVar(), tk.StringVar()

        self.font = font.Font(family=font.nametofont("TkDefaultFont").actual("family"), size=-12)
        self.palette_font = self.font.copy()
        self.icons, self.small_icons = IconSet(root), IconSet(root)
        self.icons.resize(15)
        self.fullscreen, self.resize_job = False, None
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.build_screens()
        self.saved = self.picture()
        self.build_menu()
        self.build_panel()
        self.panel.pack(side="left", fill="y", before=self.side)
        self.fit_window()
        root.bind("<Key>", self.on_key)
        root.bind("<Configure>", self.on_resize)
        self.refresh()

    # ---- building the window

    def build_menu(self):
        bar = tk.Menu(self.root)
        file = tk.Menu(bar, tearoff=0)
        file.add_command(label="New", accelerator="Ctrl+N", command=self.new)
        file.add_command(label="Open .bin, .tap or .tzx...", accelerator="Ctrl+O", command=self.open)
        file.add_command(label="Browse tape...", command=lambda: self.open(True))
        file.add_command(label="Save .bin...", accelerator="Ctrl+S", command=self.save)
        file.add_command(label="Save all...", accelerator="Ctrl+Shift+S", command=self.save_all)
        file.add_separator()
        file.add_command(label="Export .input.tap and .fchr.tap...", command=self.export_tap)
        file.add_command(label="Export .input.tzx and .fchr.tzx...",
                         command=lambda: self.export_tap(".tzx"))
        file.add_command(label="Export animated .gif...", command=self.export_gif)
        file.add_command(label="Export all...", accelerator="Ctrl+E", command=self.export_all)
        file.add_separator()
        file.add_command(label="Exit", command=self.quit)
        edit = tk.Menu(bar, tearoff=0)
        edit.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo)
        edit.add_command(label="Redo", accelerator="Ctrl+Y", command=self.redo)
        edit.add_separator()
        edit.add_command(label="Cut", accelerator="Ctrl+X", command=self.cut)
        edit.add_command(label="Copy", accelerator="Ctrl+C", command=self.copy)
        edit.add_command(label="Cut both layers", accelerator="Ctrl+Shift+X",
                         command=lambda: self.cut(True))
        edit.add_command(label="Copy both layers", accelerator="Ctrl+Shift+C",
                         command=lambda: self.copy(True))
        edit.add_command(label="Paste", accelerator="Ctrl+V", command=self.paste)
        edit.add_command(label="Delete", accelerator="Del", command=self.delete)
        bar.add_cascade(label="File", menu=file)
        bar.add_cascade(label="Edit", menu=edit)
        tools = tk.Menu(bar, tearoff=0)
        tools.add_command(label="Merge...", command=self.merge)
        bar.add_cascade(label="Tools", menu=tools)
        self.menu = bar
        self.root.config(menu=bar)

    def build_panel(self):
        panel = self.panel = tk.Frame(self.root, bg=BG, padx=12, pady=8)

        def heading(text):
            tk.Label(panel, text=text, bg=BG, fg="#9a9aa2", anchor="w", font=self.font).pack(
                fill="x", pady=(8, 2))

        def radios(var, options, command=None, across=True):
            box = tk.Frame(panel, bg=BG)
            box.pack(fill="x")
            for text, value, icon in options:
                tk.Radiobutton(
                    box, text=" " + text, value=value, variable=var, command=command, font=self.font,
                    image=self.icons[icon], compound="left", anchor="center" if across else "w",
                    indicatoron=False, takefocus=0, bg=BUTTON, fg=FG,
                    selectcolor=BLUE, activebackground="#4a4a54",
                    activeforeground=FG, bd=0, padx=8, pady=4,
                ).pack(side="left" if across else "top", fill="x", expand=True, padx=1, pady=1)

        def tick(text, var, icon=None, parent=panel):
            b = tk.Checkbutton(parent, text=text, variable=var, command=self.refresh, takefocus=0,
                               bg=BG, fg=FG, selectcolor=BG, font=self.font, activebackground=BG,
                               activeforeground=FG, anchor="w")
            if icon:
                b.config(image=self.icons[icon], compound="left", text=" " + text)
            return b

        def box(parent, index, row, column, height=1):
            b = tk.Label(parent, width=5, height=height, bg=HEX[index], font=self.font,
                         fg="white" if index & 7 < 4 else "black",
                         highlightthickness=3, highlightbackground=BG)
            b.grid(row=row, column=column)
            return b

        heading("LAYER")
        radios(self.layer, (("Paper (P)", "paper", "paper"), ("Ink (I)", "ink", "ink")), self.refresh)
        row = tk.Frame(panel, bg=BG)
        row.pack(fill="x")
        tick("Ghost layer (H)", self.main.ghost, "ghost", row).pack(side="left")
        tick("Text", self.show_text, "text", row).pack(side="right")
        heading("COLOUR - left / right mouse button")
        grid = tk.Frame(panel, bg=BG)
        grid.pack()
        self.colour_boxes = {}       # by palette index: bright above dim
        for i in range(8):
            row, column = i // 4 * 3, i % 4
            tk.Label(grid, text="%d=%s" % (i, SHORT[i]), bg=BG, fg=FG, font=self.font).grid(
                row=0 if i < 4 else 5, column=column)
            for index, at in ((i + 8, row + 1 - i // 4), (i, row + 2 - i // 4)):
                b = self.colour_boxes[index] = box(grid, index, at, column)
                if index == i < 4:
                    b.grid(pady=(0, 8))              # a gap between 0-3 and 4-7
                b.bind("<Button-1>", lambda _e, c=index: self.pick_colour(1, c))
                b.bind("<Button-3>", lambda _e, c=index: self.pick_colour(3, c))
        tick("Keep each cell's own BRIGHT (B)", self.keep).pack(fill="x")
        heading("TOOL")
        radios(self.tool, [("%s (%s)" % (t, k.upper()), t, icon) for t, k, icon in TOOLS],
               self.tool_changed, across=False)
        heading("BORDER")
        grid = tk.Frame(panel, bg=BG)
        grid.pack()
        self.border_boxes = []
        for i in range(8):
            b = box(grid, i, i // 4, i % 4)
            b.config(text=str(i))
            b.bind("<Button-1>", lambda _e, c=i: self.pick_border(c))
            self.border_boxes.append(b)
        row = tk.Frame(panel, bg=BG)
        row.pack(fill="x", pady=(14, 0))
        self.view_button = tk.Button(
            row, command=self.toggle_view, takefocus=0, pady=6, bg=BLUE, fg="white", bd=0,
            font=self.font, image=self.icons["flash"], compound="left")
        self.view_button.pack(side="left", fill="x", expand=True)
        tick("Ghost", self.main.flash_ghost, "ghost", row).pack(side="left", padx=(8, 0))

    def build_screens(self):
        self.side = tk.Frame(self.root, bg=BG)
        self.side.pack(side="left", fill="both", expand=True)
        self.status_bar = tk.Frame(self.side, bg=BG)
        self.status_bar.pack(side="bottom", fill="x")
        self.count_label = tk.Label(self.status_bar, textvariable=self.counts, bg=BG, fg=FG, padx=8,
                                    pady=4, font=self.font)
        self.count_label.pack(side="right")
        tk.Label(self.status_bar, textvariable=self.status, bg=BG, fg=FG, anchor="w", padx=8, pady=4,
                 font=self.font).pack(side="left")
        self.area = tk.Frame(self.side, bg=BG)       # arrange() positions what's in here
        self.area.pack(fill="both", expand=True)
        self.area.bind("<Configure>", lambda e: self.arrange(e.width, e.height))
        self.main = Screen(self.area, self, grid=True)
        self.clips = [Screen(self.area, self, grid=False) for _ in range(3)]
        self.clip_buttons = [self.build_clip_buttons(n, s) for n, s in enumerate(self.clips, 1)]

    def build_clip_buttons(self, number, screen):
        def show(mode):
            screen.shows.set(mode)
            self.run_flash()
            self.refresh()

        def ghost():
            screen.ghost.set(not screen.ghost.get())
            self.refresh()

        buttons = {}
        for key, icon, command, tip in (
                ("I", "ink", lambda: show("ink"), "show and work on ink"),
                ("P", "paper", lambda: show("paper"), "show and work on paper"),
                ("G", "ghost", ghost, "ghost: dots of the other layer"),
                ("F", "flash", lambda: show("flash"), "flash, and work on both layers"),
                ("S", "save", lambda: self.save_clip(number, screen), "save as .bin"),
                ("L", "load", lambda: self.load_clip(screen), "load a .bin, .tap or .tzx")):
            b = buttons[key] = tk.Label(self.area, image=self.small_icons[icon], bg=BUTTON)
            b.bind("<Button-1>", lambda _e, c=command: c())
            b.bind("<Enter>", lambda _e, t=tip: self.status.set("Clipboard %d: %s" % (number, t)))
            b.bind("<Leave>", lambda _e: self.status.set(""))
        return buttons

    # ---- sizing

    def fit_window(self):
        """Measure the panel at two text sizes, so any size can be predicted."""
        def measure(size):
            self.set_text_size(size)
            self.root.update_idletasks()
            return self.panel.winfo_reqwidth(), self.panel.winfo_reqheight()
        small, large = measure(10), measure(20)
        self.panel_fit = [((b - a) / 10, a - (b - a)) for a, b in zip(small, large)]
        dpi = self.root.winfo_fpixels("1i") / 96 if sys.platform == "win32" else 1
        w = min(self.BASE_W * dpi, self.root.winfo_screenwidth() * 0.9)
        h = min(self.BASE_H * dpi, self.root.winfo_screenheight() * 0.85)
        # an explicit size stops the window chasing the panel as its text changes
        self.root.geometry("%dx%d" % (w, h))
        need_w, need_h = (slope * self.MIN_FONT + base for slope, base in self.panel_fit)
        c = self.MIN_CELL
        self.root.minsize(round(need_w + (COLS + 2) * c + self.clip_sizes(c)[-1]),
                          round(need_h + 8))
        self.scale_panel(w, h)

    def scale_panel(self, w, h):
        """Largest text that fits the height and keeps the panel under 30% of the width."""
        (sw, bw), (sh, bh) = self.panel_fit
        size = int(min((w * 0.3 - bw) / sw, (h - bh - 4) / sh))
        size = min(max(size, self.MIN_FONT), self.MAX_FONT)
        if self.font.cget("size") == -size:
            return
        self.set_text_size(size)
        self.root.update_idletasks()                 # the prediction can be a little out
        while self.panel.winfo_reqheight() > h and size > self.MIN_FONT:
            size -= 1
            self.set_text_size(size)
            self.root.update_idletasks()

    def set_text_size(self, size):
        self.font.config(size=-size)
        self.icons.resize(round(size * 1.2))
        # wide enough for its longer label, so the window doesn't shift when it changes
        self.view_button.config(
            width=self.font.measure(" View with FLASH (V)  ") + self.icons.size)

    def on_resize(self, event):
        if event.widget is self.root:
            if self.resize_job:
                self.root.after_cancel(self.resize_job)
            self.resize_job = self.root.after(40, self.resized)

    def resized(self):
        self.resize_job = None
        self.scale_panel(self.root.winfo_width(), self.root.winfo_height())

    @staticmethod
    def clip_sizes(cell):
        """For a main cell size: clipboard cell, button size, spacing, column width."""
        small = max(2, (cell - 1) // 3)              # always under a third
        button = max(13, ROWS * small // 6)
        pad = max(4, cell // 3)
        return small, button, pad, COLS * small + button + 3 * pad

    def picture_only(self):
        return self.fullscreen and self.viewing

    def arrange(self, w, h):
        """Whole-pixel square cells, with at least one cell of border round the picture."""
        hide = self.picture_only()
        c = max(4, min(w // (COLS + 2), h // (ROWS + 2)))
        while not hide and c > 4 and (COLS + 2) * c + self.clip_sizes(c)[-1] > w:
            c -= 1
        small, button, pad, column = self.clip_sizes(c)
        if hide:
            column = 0
        self.main.place(0, 0, w - column, h, c)
        if not hide:
            self.small_icons.resize(round(button * 0.72))
        slot = max(ROWS * small, 6 * button)
        gap = max(4, (ROWS * c - 3 * slot) // 2)     # line up with the picture
        top = max(0, (h - 3 * slot - 2 * gap) // 2)
        for n, (screen, buttons) in enumerate(zip(self.clips, self.clip_buttons)):
            x, y = w - column + pad, top + n * (slot + gap)
            if hide:
                screen.canvas.place_forget()
            else:
                screen.place(x, y, COLS * small, ROWS * small, small)
            for i, b in enumerate(buttons.values()):
                if hide:
                    b.place_forget()
                else:
                    b.place(x=x + COLS * small + pad, y=y + i * button,
                            width=button, height=button - 1)
        if self.main.drawn is None:                  # the squares have changed size
            self.refresh()
            self.glyphs.keep({c, c - 1, small})
        self.draw_outlines()

    def toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        self.root.attributes("-fullscreen", self.fullscreen)
        self.show_controls()

    def show_controls(self):
        """Full screen + View shows only the picture and its border."""
        hide = self.picture_only()
        if hide == (not self.panel.winfo_manager()):
            return
        if hide:
            self.panel.pack_forget()
            self.status_bar.pack_forget()
            self.root.config(menu="")
        else:
            self.root.config(menu=self.menu)
            self.panel.pack(side="left", fill="y", before=self.side)
            self.status_bar.pack(side="bottom", fill="x", before=self.area)
        self.root.update_idletasks()
        self.arrange(self.area.winfo_width(), self.area.winfo_height())

    # ---- display

    @property
    def viewing(self):
        return self.main.shows.get() == "flash"

    def refresh(self):
        if not self.viewing:
            self.main.shows.set(self.layer.get())
        for screen in (self.main, *self.clips):
            screen.draw(*self.with_floating(screen), self.phase)
        self.main.canvas.config(bg=HEX[self.border])
        self.main.show_cross(self.main.cross_at)
        self.draw_outlines()
        for index, b in self.colour_boxes.items():
            # with Keep on, brightness is ignored, so a button marks both of its boxes
            marks = "|".join(m for m, n in (("L", 1), ("R", 3)) if self.colours[n] == index
                             or self.keep.get() and self.colours[n] & 7 == index & 7)
            b.config(text=marks, highlightbackground=ACCENT if marks else BG)
        for i, b in enumerate(self.border_boxes):
            b.config(highlightbackground=ACCENT if i == self.border else BG)
        for screen, buttons in zip(self.clips, self.clip_buttons):
            for key, on in (("I", screen.shows.get() == "ink"), ("P", screen.shows.get() == "paper"),
                            ("F", screen.shows.get() == "flash"), ("G", screen.ghost.get())):
                buttons[key].config(bg=BLUE if on else BUTTON)
        self.view_button.config(
            text=" Stop (V)" if self.viewing else " View with FLASH (V)",
            image=self.icons["stop" if self.viewing else "flash"],
            bg=GREEN if self.viewing else BLUE)
        available, used = room(self.main.attrs), len(pack(bytes(self.main.text)))
        self.counts.set("Text bytes:  %d available   %d used   %d left" % (
            available, used, available - used))
        self.count_label.config(fg=FG if used <= available else "#ff5a4d")
        self.root.title("%s%s - zxattr %s" % (
            "*" if self.picture() != self.saved else "", self.name, VERSION))

    def draw_outlines(self):
        """Mark the selection, or the piece being pasted, on whichever screen has it."""
        where, cells = self.selection or (None, None)
        if self.floating:
            where, x, y, _ = self.floating
            cells = frozenset((x + i, y + j) for i, j in self.clip.cells)
        elif self.caret and not self.viewing:
            where, cells = self.main, frozenset([self.caret])
        for screen in (self.main, *self.clips):
            screen.draw_outline(cells if screen is where else None)

    def toggle_view(self):
        if self.drag or self.band:
            return
        self.main.shows.set(self.layer.get() if self.viewing else "flash")
        self.main.show_cross(None)
        self.status.set("Viewing - V or Esc to go back" if self.viewing else "")
        self.run_flash()
        self.show_controls()
        self.refresh()

    def run_flash(self):
        """One clock for every flashing screen, stopped when there are none."""
        needed = any(s.shows.get() == "flash" for s in (self.main, *self.clips))
        if needed and not self.timer:
            self.due = time.perf_counter() + FLASH_SECONDS
            self.timer = self.root.after(round(FLASH_SECONDS * 1000), self.flash)
        elif self.timer and not needed:
            self.root.after_cancel(self.timer)
            self.timer, self.phase = None, "paper"

    def flash(self):
        self.phase = "ink" if self.phase == "paper" else "paper"
        self.refresh()
        now = time.perf_counter()
        self.due = max(self.due + FLASH_SECONDS, now)    # no drift, no catch-up burst
        self.timer = self.root.after(max(1, round((self.due - now) * 1000)), self.flash)

    # ---- editing

    def picture(self):
        return bytes(self.main.attrs), self.border, bytes(self.main.text)

    def state(self):
        return self.picture() + tuple((bytes(s.attrs), bytes(s.text)) for s in self.clips)

    def restore(self, state):
        self.main.attrs, self.border = bytearray(state[0]), state[1]
        self.main.text = bytearray(state[2])
        for screen, (attrs, text) in zip(self.clips, state[3:]):
            screen.attrs, screen.text = bytearray(attrs), bytearray(text)
        self.refresh()

    def commit(self, before):
        if before != self.state():
            self.undo_stack.append(before)
            del self.undo_stack[:-500]
            self.redo_stack.clear()
        self.refresh()

    def undo(self):
        self.step(self.undo_stack, self.redo_stack)

    def redo(self):
        self.step(self.redo_stack, self.undo_stack)

    def step(self, source, target):
        self.floating = None
        if source and not self.drag:
            target.append(self.state())
            self.restore(source.pop())
        else:
            self.refresh()

    def pick_colour(self, button, colour):
        self.colours[button] = colour
        self.refresh()

    def key_colour(self, button, colour):
        """Number keys keep the button's brightness; repeating the number swaps it."""
        now = self.colours[button]
        self.pick_colour(button, now ^ 8 if now & 7 == colour else now & 8 | colour)

    def pick_border(self, colour):
        before = self.state()
        self.border = colour
        self.commit(before)

    def paint(self, cells, button, flip, original):
        """Paint with this button's colour. Black leaves BRIGHT alone: it looks the
        same either way, and changing it would alter the other layer.
        flip (Ctrl) uses the opposite BRIGHT; with Keep on it toggles each cell from
        how it was in original, so going over a cell twice changes nothing."""
        attrs, layer, keep = self.main.attrs, self.layer.get(), self.keep.get()
        colour, lit = self.colours[button] & 7, bool(self.colours[button] & 8)
        only = self.colours[4 - button] if self.tool.get() == "Replace" else None
        for x, y in cells:
            if not (0 <= x < COLS and 0 <= y < ROWS):
                continue
            i = y * COLS + x
            if only is not None:
                here = layer_colour(attrs[i], layer)
                if here & 7 != only & 7 or not keep and only & 7 and here != only:
                    continue
            bright = None
            if colour and not keep:
                bright = lit != flip
            elif colour and flip:
                bright = not original[i] & BRIGHT
            attrs[i] = set_layer(attrs[i], layer, colour, bright)

    # ---- text

    def tool_changed(self):
        self.caret = None
        self.deselect()
        if self.tool.get() == "Text":
            if self.palette is None:
                self.palette = Palette(self)
            self.palette.deiconify()
            self.status.set("Click a square, then type, or pick from the Text window")
        elif self.palette:
            self.palette.withdraw()

    def type_codes(self, codes):
        """Put some characters at the caret and move it along. 0 is a space."""
        if not self.caret or self.viewing:
            self.status.set("Click a square on the picture first")
            return
        self.show_text.set(True)
        before, at = self.state(), self.caret[1] * COLS + self.caret[0]
        for code in codes:
            self.main.text[at] = code
            at = min(at + 1, SIZE - 1)
        self.caret = at % COLS, at // COLS
        self.commit(before)

    def type_word(self, words):
        self.type_codes(as_codes(words, int(self.inverse.get())) + b"\0")

    def type_key(self, event, key):
        """A key pressed while there is a caret. False if it isn't for typing."""
        x, y = self.caret
        moves = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
        char = {"\u00a3": "`", "\u00a9": "\x7f", "`": ""}.get(event.char, event.char)
        if key == "escape":
            self.caret = None
        elif key in moves:
            at = (x + moves[key][0] + (y + moves[key][1]) * COLS) % SIZE
            self.caret = at % COLS, at // COLS
        elif key in ("return", "kp_enter"):
            self.caret = self.margin, min(y + 1, ROWS - 1)
        elif key in ("backspace", "delete"):
            at = max(0, y * COLS + x - (key == "backspace"))
            before, self.caret = self.state(), (at % COLS, at // COLS)
            self.main.text[at] = 0
            self.commit(before)
        elif len(char) == 1 and 32 <= ord(char) < 128 and (char != "\x7f" or event.char != char):
            self.type_codes(as_codes(char, int(self.inverse.get())))
        else:
            return False
        self.refresh()
        return True

    # ---- cut and paste

    def deselect(self):
        self.selection = self.floating = None
        self.refresh()

    def copy(self, both=False):
        if not self.selection:
            self.status.set("Nothing selected - drag a box with the Select tool (S)")
            return False
        screen, cells = self.selection
        layers = ("paper", "ink") if both else screen.layers()
        self.clip = Clip(screen.attrs, screen.text, cells, "both" if len(layers) == 2 else layers[0])
        self.status.set("Copied %s, %s" % (
            self.describe(cells),
            "both layers" if len(layers) == 2 else self.clip.layer + " layer"))
        return True

    def cut(self, both=False):
        if self.copy(both):
            self.delete(both)

    def delete(self, both=False):
        if not self.selection:
            return
        before = self.state()
        screen, cells = self.selection
        for layer in ("paper", "ink") if both else screen.layers():
            for x, y in cells:
                i = y * COLS + x
                screen.attrs[i] = set_layer(screen.attrs[i], layer, 0)
                if layer == "ink":
                    screen.text[i] = 0
        self.commit(before)

    def paste(self):
        if not self.clip:
            self.status.set("Nothing to paste yet")
            return
        self.selection = None
        x, y = self.root.winfo_pointerxy()
        under = self.root.winfo_containing(x, y)
        screen = next((s for s in self.clips if s.canvas is under), self.main)
        self.float_to(screen, x - screen.canvas.winfo_rootx(), y - screen.canvas.winfo_rooty(), False)
        self.status.set("Click to place, Shift+click to leave out black, Esc to cancel")

    def float_to(self, screen, px, py, see_through):
        """Centre the piece on the mouse, keeping part of it on the screen."""
        x = min(max((px - screen.left) // screen.cell, 0), COLS - 1) - self.clip.w // 2
        y = min(max((py - screen.top) // screen.cell, 0), ROWS - 1) - self.clip.h // 2
        if self.floating != (screen, x, y, see_through):
            self.floating = (screen, x, y, see_through)
            self.refresh()

    def with_floating(self, screen):
        """A screen's squares and text, including any piece still being placed on it."""
        if not self.floating or self.floating[0] is not screen:
            return screen.attrs, screen.text
        _, x, y, see_through = self.floating
        mode = screen.shows.get()
        layer = self.clip.layer if mode == "flash" else mode
        return (pasted(screen.attrs, self.clip, x, y, layer, see_through, self.keep.get()),
                pasted_text(screen.text, self.clip, x, y, layer, see_through))

    def drop(self, screen, event):
        self.float_to(screen, event.x, event.y, bool(event.state & 1))
        before = self.state()
        (screen.attrs, screen.text), self.floating = self.with_floating(screen), None
        self.status.set("")
        self.commit(before)

    def stretch(self, event):
        screen, x, y = self.band
        screen.canvas.coords(screen.rubber, x, y, event.x, event.y)
        box = cells_touched(x, y, event.x, event.y, screen.left, screen.top, screen.cell)
        self.select(screen, rect_cells(*box, True) if box else ())

    def wand(self, screen, event, diagonal):
        """Select the patch of colour under the mouse."""
        x, y = screen.cell_at(event)
        inside = 0 <= x < COLS and 0 <= y < ROWS
        self.select(screen, connected(screen.attrs, screen.layers(), x, y, diagonal)
                    if inside else ())

    def select(self, screen, cells):
        self.selection = (screen, frozenset(cells)) if cells else None
        self.draw_outlines()
        self.status.set("Selected " + self.describe(cells) if cells else "")

    @staticmethod
    def describe(cells):
        w, h = (max(c[i] for c in cells) - min(c[i] for c in cells) + 1 for i in (0, 1))
        if len(cells) == w * h:
            return "%d x %d" % (w, h)
        return "%d squares" % len(cells)

    # ---- mouse

    def press(self, screen, event, diagonal=False):
        if self.drag or self.band:
            return
        if self.floating:
            if event.num == 1:
                self.drop(screen, event)
            else:
                self.deselect()
            return
        # clipboards can't be drawn on, so dragging there always selects
        if self.tool.get() == "Select" or screen is not self.main:
            if event.num == 1 and event.state & 1:
                self.wand(screen, event, diagonal)
            elif event.num == 1:
                self.band = (screen, event.x, event.y)
                screen.canvas.itemconfig(screen.rubber, state="normal")
                self.stretch(event)
            return
        x, y = screen.cell_at(event)
        if self.viewing or not (0 <= x < COLS and 0 <= y < ROWS):
            return
        self.selection = None
        self.root.focus_set()                        # take typing back from the Text window
        before, flip = self.state(), bool(event.state & 4)
        if self.tool.get() == "Fill":
            found = connected(screen.attrs, screen.layers(), x, y)
            self.paint(found, event.num, flip, before[0])
            self.commit(before)
            return
        self.drag = ((x, y), (x, y), before, event.num, flip)
        self.move(screen, event)

    def move(self, screen, event):
        if self.band:
            self.stretch(event)
        if self.band or not self.drag:
            screen.show_cross(screen.cell_at(event))
            return
        start, last, before, button, flip = self.drag
        here, tool = screen.cell_at(event), self.tool.get()
        if tool == "Text":
            here = (min(max(here[0], 0), COLS - 1), min(max(here[1], 0), ROWS - 1))
            if button == 1:
                self.caret, self.margin = here, here[0]
            else:
                for x, y in line_cells(*last, *here):
                    screen.text[y * COLS + x] = 0
            self.drag = (start, here, before, button, flip)
            self.refresh()
            return
        if tool in ("Pencil", "Replace"):
            cells = line_cells(*last, *here)
        else:                        # rubber-band shapes: redraw from scratch
            screen.attrs = bytearray(before[0])
            here = (min(max(here[0], 0), COLS - 1), min(max(here[1], 0), ROWS - 1))
            if tool == "Line":
                cells = line_cells(*start, *here)
            else:
                cells = rect_cells(*start, *here, tool == "Filled rectangle")
        self.paint(cells, button, flip, before[0])
        self.drag = (start, here, before, button, flip)
        self.refresh()
        self.hover(screen, event)

    def release(self, event):
        if self.band and event.num == 1:
            screen, self.band = self.band[0], None
            screen.canvas.itemconfig(screen.rubber, state="hidden")
        if self.drag and event.num == self.drag[3]:
            before, self.drag = self.drag[2], None
            self.commit(before)

    def hover(self, screen, event):
        x, y = screen.cell_at(event)
        screen.show_cross((x, y))
        if self.floating:
            self.float_to(screen, event.x, event.y, bool(event.state & 1))
        elif screen.shows.get() == "flash":
            return
        elif 0 <= x < COLS and 0 <= y < ROWS:
            a = screen.attrs[y * COLS + x]
            self.status.set("row %d, col %d   ink %s   paper %s   bright %d   attr %d" % (
                y, x, NAMES[a & 7], NAMES[a >> 3 & 7], bool(a & BRIGHT), a))
        else:
            self.status.set("")

    # ---- keyboard

    def toggle_inverse(self):
        self.inverse.set(not self.inverse.get())
        if self.palette:
            self.palette.draw()

    def on_key(self, event):
        key = event.keysym.lower()
        if self.drag or self.band:
            return
        if event.state & 4:          # Ctrl
            shift = bool(event.state & 1)
            action = {"i": self.toggle_inverse, "n": self.new, "o": self.open, "e": self.export_all,
                      "s": self.save_all if shift else self.save,
                      "z": self.undo, "y": self.redo, "v": self.paste,
                      "x": lambda: self.cut(shift), "c": lambda: self.copy(shift)}.get(key)
            if action:
                action()
            return
        if self.caret and not self.viewing and self.type_key(event, key):
            return
        if key == "escape" and (self.floating or self.selection):
            self.deselect()
        elif key == "delete":
            self.delete()
        elif key == "f11" or key == "escape" and self.fullscreen and not self.viewing:
            self.toggle_fullscreen()
        elif key == "v" or key == "escape" and self.viewing:
            self.toggle_view()
        elif event.char and event.char in "01234567":
            self.key_colour(1, int(event.char))
        elif event.state & 1 and self.digit_key(event) in range(8):
            self.key_colour(3, self.digit_key(event))
        elif key in ("p", "i"):
            self.layer.set("paper" if key == "p" else "ink")
        elif key == "b":
            self.keep.set(not self.keep.get())
        elif key == "h":
            ghost = self.main.flash_ghost if self.viewing else self.main.ghost
            ghost.set(not ghost.get())
        else:
            for tool, shortcut, _icon in TOOLS:
                if key == shortcut:
                    self.tool.set(tool)
                    self.tool_changed()
        self.refresh()

    @staticmethod
    def digit_key(event):
        """Which number-row key was pressed, whatever Shift turned it into."""
        code = event.keycode
        if sys.platform == "win32":
            return code - 48 if 48 <= code <= 57 else None
        return (code - 9) % 10 if 10 <= code <= 19 else None     # X11

    # ---- files

    def safe_to_discard(self):
        if self.picture() == self.saved:
            return True
        answer = messagebox.askyesnocancel("zxattr", "Save changes to %s?" % self.name)
        return self.save() if answer else answer is False

    def load_picture(self, attrs, border, text, name):
        """Replace the picture. The clipboards are left alone."""
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.selection = self.floating = self.caret = None
        self.main.attrs, self.border, self.name = bytearray(attrs), border, name
        self.main.text = bytearray(text)
        self.saved = self.picture()
        self.refresh()

    def new(self):
        if self.safe_to_discard():
            self.load_picture(bytearray([FLASH]) * SIZE, 0, NO_TEXT, "untitled")

    def ask_picture(self, browse=False):
        """Choose and read a .bin, .tap or .tzx. Returns (attrs, border, text, name, message)
        or None.
        A tape with no obvious picture opens the browser, and browse always does."""
        kinds = [("Tapes", "*.tap *.tzx")] if browse else [
            ("Pictures", "*.bin *.tap *.tzx"), ("All files", "*.*")]
        path = filedialog.askopenfilename(initialdir=self.folder, filetypes=kinds)
        if not path:
            return None
        shown = os.path.basename(path)
        try:
            if not (browse or is_tape(path)):
                return self.opened(path, *read_bin(path), "Opened " + shown)
            blocks, why = read_tape(path), "Pick a block, then move the slider to find a picture."
            try:
                attrs, border, text, count = find_picture(blocks)
            except NoPicture as e:
                browse, why = True, "%s %s" % (e, why)
        except (OSError, ValueError) as e:
            messagebox.showerror("zxattr", str(e))
            return None
        if browse:
            window = TapeBrowser(self, shown, blocks, why)
            self.root.wait_window(window)
            if not window.result:
                return None
            attrs, border, text, where = window.result
            return self.opened(path, attrs, border, text, "Loaded %s, %s" % (shown, where))
        message = "Opened " + shown
        if count > 1:
            message += " - it holds %d pictures, this is the best match" % count
        return self.opened(path, attrs, border, text, message)

    def opened(self, path, attrs, border, text, message):
        self.folder = os.path.dirname(path)
        return attrs, border, text, picture_name(path), message

    def open(self, browse=False):
        if self.safe_to_discard():
            found = self.ask_picture(browse)
            if found:
                self.load_picture(*found[:4])
                self.status.set(found[4])

    def load_clip(self, screen):
        found = self.ask_picture()
        if found:
            before = self.state()
            self.selection = self.floating = None
            screen.attrs, screen.text = bytearray(found[0]), bytearray(found[2])
            self.commit(before)
            self.status.set(found[4])

    def write(self, path, data):
        try:
            with open(path, "wb") as f:
                f.write(data)
        except OSError as e:
            messagebox.showerror("zxattr", str(e))
            return False
        self.folder = os.path.dirname(path)
        self.status.set("Saved " + os.path.basename(path))
        return True

    def write_bin(self, name, *picture):
        """Always writes <name>.bin, whatever ending was typed. Returns the name used, or None."""
        data = self.try_hiding(*picture)
        if not data:
            return None
        typed = filedialog.asksaveasfilename(
            initialdir=self.folder, initialfile=name + ".bin",
            filetypes=[("Attribute files", "*.bin")])
        if not typed:
            return None
        base = split_name(typed)[0]
        path = base + ".bin"
        # the dialog only asked about overwriting the name as typed
        if path != typed and os.path.exists(path) and not messagebox.askyesno(
                "zxattr", "%s already exists. Replace it?" % os.path.basename(path)):
            return None
        return os.path.basename(base) if self.write(path, data) else None

    def save(self):
        name = self.write_bin(self.name, *self.picture())
        if name is None:
            return False
        self.name, self.saved = name, self.picture()
        self.refresh()
        return True

    def save_clip(self, number, screen):
        self.write_bin("clip%d" % number, screen.attrs, 0, screen.text)

    def make_tapes(self, ext, name):
        """The picture's two tapes, as {ending: contents}."""
        tape, fast = input_tap([self.picture()]), fast_tap(*self.picture())
        if ext == ".tzx":
            tape, fast = input_tzx(tape, name), make_tzx(fast, name)
        return {".input" + ext: tape, ".fchr" + ext: fast}

    @staticmethod
    def try_hiding(*picture):
        """The picture with its border and text hidden in it. If they don't fit, says so."""
        try:
            return hide(*picture)
        except NoRoom as e:
            messagebox.showerror("zxattr", "%s\n\nExport animated .gif still works." % e)
            return None

    def fits_tape(self):
        return self.try_hiding(*self.picture()) is not None

    def export_tap(self, ext=".tap"):
        if self.fits_tape():
            self.write_set(self.ask_name("Export .input%s and .fchr%s as" % (ext, ext)),
                           lambda name: self.make_tapes(ext, name))

    def make_exports(self, name):
        """Every format but the .bin, as {ending: contents}."""
        return {**self.make_tapes(".tap", name), **self.make_tapes(".tzx", name),
                ".gif": make_gif(*self.picture())}

    def ask_name(self, title):
        return filedialog.asksaveasfilename(
            title=title, initialdir=self.folder, initialfile=self.name)

    def export_all(self):
        if not self.fits_tape():
            return
        name = self.write_set(self.ask_name("Export all formats as"), self.make_exports)
        if name:
            self.status.set("Exported %s as .tap, .tzx and .gif" % name)

    def save_all(self):
        """Every export and the .bin, so this one counts as saving."""
        if not self.fits_tape():
            return
        name = self.write_set(self.ask_name("Save all formats as"), lambda name: {
            ".bin": hide(*self.picture()), **self.make_exports(name)})
        if name:
            self.name, self.saved = name, self.picture()
            self.refresh()
            self.status.set("Saved %s in every format" % name)

    def write_set(self, typed, make):
        """make(name) returns {ending: contents}. Returns the name used, or None."""
        if not typed:
            return None
        endings = r"((\.b[0-7])?\.bin|\.gif|(\.(input|fchr|full|fast))?\.(tap|tzx))$"
        base = re.sub(endings, "", typed, flags=re.I)
        name = os.path.basename(base)
        files = {base + end: data for end, data in make(name).items()}
        # the dialog only asked about replacing the name as typed
        there = [os.path.basename(p) for p in files if os.path.exists(p) and p != typed]
        if there and not messagebox.askyesno("zxattr", "Replace these?\n\n" + "\n".join(there)):
            return None
        if not all(self.write(p, data) for p, data in files.items()):
            return None
        # the input tape's name tells people to read this, so it goes with the tape
        note = os.path.join(os.path.dirname(base), "INPUT.txt")
        if any(".input." in p for p in files) and not os.path.exists(note):
            self.write(note, INPUT_TEXT.replace("\n", "\r\n").encode("ascii"))
        self.status.set("Saved " + " and ".join(os.path.basename(p) for p in files))
        return name

    def merge(self):
        MergeWindow(self)

    def export_gif(self):
        path = filedialog.asksaveasfilename(
            initialdir=self.folder, initialfile=self.name + ".gif", defaultextension=".gif",
            filetypes=[("GIF files", "*.gif")])
        if path:
            self.write(path, make_gif(*self.picture()))

    def quit(self):
        if self.safe_to_discard():
            self.root.destroy()


def main():
    if sys.platform == "win32":      # crisp pixels on scaled displays
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
