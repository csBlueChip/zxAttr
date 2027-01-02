"""zxattr - draw ZX Spectrum pictures using attributes, and a little text.

Run:  python zxattr.py      (Python 3.8+, standard library only)

Attribute byte: FLASH(7) BRIGHT(6) PAPER(5-3) INK(2-0). FLASH is always set.
"""
import base64
import functools
import itertools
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

VERSION = "0.7.19"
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
    """Returns a picture: (attrs, border, text, name, version)."""
    with open(path, "rb") as f:
        data = f.read(SIZE + 1)
    if len(data) != SIZE:
        raise ValueError("Not an attribute file: it must be exactly 768 bytes.")
    named = split_name(path)[1]
    if named is None:
        return shown(data), *revealed(data, flagged=True), *signature(data)
    old = revealed(data, flagged=False)              # if it doesn't match the name, it isn't old
    text = (old if old[0] == named else revealed(data, flagged=True))[1]
    return shown(data), named, text, "", ""


# ---------------------------------------------------------------- text

# A picture's text is 768 numbers, one for each square. 0 is nothing, 32-127 a character, and
# 128-143 a block graphic. 32 is a space that comes with a keyword, which looks the same as
# nothing on a Spectrum, but not here. Any other space is nothing. Characters printed over each
# other with OVER 1 share a square: one in the lowest byte, one in the next, and so on.
NO_TEXT = (0,) * SIZE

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


SPACE_MARK = 1                       # not a character: how the editor shows a space


def stack(square):
    """The codes of the characters in a square."""
    return list(square.to_bytes(square.bit_length() + 7 >> 3, "little"))


def printed_over(square, code):
    """What a square holds after printing a code in it with OVER 1. The same again takes it away,
    and two block graphics make another. The order never shows, so it is always the same one:
    letters, then the rest."""
    codes = [c for c in stack(square) if c != 32]
    if code in codes:
        codes.remove(code)
    elif code >= 128:
        blocks = sum(c & 15 for c in codes if c >= 128) ^ code & 15
        codes = [c for c in codes if c < 128] + [128 + blocks] * (blocks > 0)
    elif code > 32:
        codes.append(code)
    codes.sort(key=lambda c: (c >= 128, not chr(c).isalpha(), c))
    return int.from_bytes(bytes(codes), "little")


def glyph(code):
    """The eight bytes of pixels for one of the codes above, or for a whole square."""
    if code > 255:
        return bytes(functools.reduce(operator.xor, rows) for rows in zip(*map(glyph, stack(code))))
    if 128 <= code < 144:            # bits 0-3: top right, top left, bottom right, bottom left
        top, bottom = (15 * (code >> n & 1) | 240 * (code >> n + 1 & 1) for n in (0, 2))
        return bytes([top] * 4 + [bottom] * 4)
    if code == SPACE_MARK:
        return b"\0\0\0\x18\x18\0\0\0"
    return FONT[code * 8 - 256:][:8]


def spoken(token, spaced):
    """What the ROM prints for a keyword. spaced: the last thing printed was a space."""
    word = KEYWORDS.split()[token - 165].replace("_", " ")
    before = " " if token >= 197 and word[0].isalpha() and not spaced else ""
    after = " " if token >= 168 and (word[-1].isalpha() or word[-1] == "$") else ""
    return before + word + after


@functools.lru_cache(maxsize=None)
def keyword_table():
    """{spaced: {first code: [(token, codes, ends with a space)]}}, with 0 for a space"""
    table = {}
    for spaced in (0, 1):
        found = table[spaced] = {}
        for token in TOKENS.values():
            words = spoken(token, spaced)
            codes = words.encode("ascii").replace(b" ", b"\0")
            found.setdefault(codes[0], []).append((token, codes, words[-1] == " "))
    return table


def cost(way):
    return len(way[1]), way[0]


LOWEST = (ROWS - 1) * COLS - 1       # the last square that AT can reach


def along(text, extras, starts):
    """Every short way to PRINT some text, as (at, spaced, over, (TABs, string)). If two are the
    same length, the one with fewer TABs is better, so AT wins a tie.

    Works along the screen, keeping the shortest way to reach each position in each state:
    whether the last thing printed was a space (the ROM then leaves out the space before a
    keyword), and whether it is still at the end of the row above. starts is a list of ways to
    begin. extras holds the codes to go back and print over a square, straight after it."""
    last = max(i for i, c in enumerate(text) if c)
    following, n = [0] * SIZE, SIZE                  # the next square with something in it
    for i in range(SIZE - 1, -1, -1):
        n = i if text[i] else n
        following[i] = n
    ways = [{} for _ in range(SIZE + 1)]

    def reach(at, state, way):
        if at not in range(SIZE + 1):
            return
        old = ways[at].get(state)
        if old is None or cost(way) < cost(old):
            ways[at][state] = way

    for at, spaced, over, way in starts:
        reach(at, (spaced, over), way)
    for at in range(last + 1):
        code, n, column = text[at], following[at], at % COLS
        for (spaced, over), (tabs, way) in ways[at].items():
            def step(to, extra, spaced=spaced, over=None, tab=0):
                over = to % COLS == 0 if over is None else over
                reach(to, (int(spaced), int(over)), (tabs + tab, way + bytes(extra)))
            if at in extras:
                more = [b for c in extras[at] for b in (8, c)]
                step(at + 1, [code] + more, spaced and min([code] + extras[at]) >= 128)
                continue
            if not code or code >= 128:
                step(at + 1, [code or 128])          # 128 is a block graphic with no dots
            if code < 128:
                step(at + 1, [code or 32], spaced=not code)
            for token, codes, ends in keyword_table()[spaced].get(code, ()):
                end = at + len(codes)
                if extras and any(i in extras for i in range(at, end)):
                    continue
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
            comma = at - column + 16 if column < 16 else row_end
            if comma <= n:
                step(comma, [6], spaced=1)
            for to in (n - 1, n, min(n, LOWEST)):
                if to > at:
                    if to - at < COLS:
                        step(to, [23, to % COLS, 0], spaced=1, tab=1)        # TAB
                    if to <= LOWEST:
                        step(to, [22, to // COLS, to % COLS], over=0)     # AT
    return [(at, *state, way) for at in range(last + 1, SIZE + 1) for state, way in ways[at].items()]


def print_passes(passes):
    """PRINT one lot of text after another: [(text, extras)]. All but the first go over what is
    there. The first replaces it, so a tape can print the whole string again."""
    ways = [(0, 1, 0, (0, b""))]
    for n, (text, extras) in enumerate(passes):
        if n == 1:
            ways = [(*state, (tabs, way + b"\x15\x01")) for *state, (tabs, way) in ways]
        if n:
            first, starts = next(i for i, c in enumerate(text) if c), []
            for at, spaced, ended, (tabs, way) in ways:
                if at <= first:
                    starts.append((at, spaced, ended, (tabs, way)))
                elif at - first <= 3 and (at - 1) // COLS == first // COLS:
                    starts.append((first, spaced, 0, (tabs, way + b"\x08" * (at - first))))
                for to in (first - 1, first):
                    to = min(to, LOWEST)
                    if to >= 0:
                        starts.append((to, spaced, 0, (
                            tabs, way + bytes([22, to // COLS, to % COLS]))))
            ways = starts
        ways = along(text, extras, ways)
    return min((way for *_, way in ways), key=cost)[1]


def keyword_first(stacks):
    """Where squares hold more than one character, put any that spell a keyword at the front."""
    done = set()
    for at in [i for i, codes in enumerate(stacks) if len(codes) > 1]:
        found = []
        for codes in {codes.strip(b"\0") for _, codes, _ in sum(keyword_table()[1].values(), [])}:
            for start in range(max(0, at - len(codes) + 1), at + 1):
                if start + len(codes) <= SIZE and not done & set(range(start, start + len(codes))) and all(
                        c in there if c else not there for c, there in zip(codes, stacks[start:])):
                    found.append((len(codes), start, codes))
        if found:
            size, start, codes = max(found)
            done |= set(range(start, start + size))
            for c, there in zip(codes, stacks[start:]):
                if c:
                    there.remove(c)
                    there.insert(0, c)


@functools.lru_cache(maxsize=64)
def pack(text):
    """A string that PRINTs this text, starting from the top left. It is the shortest there is,
    unless there are characters over others. Those come after everything else. If there are two
    or more to go over a square, each run of them is either printed in one go, moving back each
    time, or takes another trip down the screen. This looks for the best mixture, but doesn't
    try them all."""
    stacks = [[c for c in stack(square) if c != 32] for square in text]
    if not any(stacks):
        return b""
    keyword_first(stacks)
    first = bytes(codes.pop(0) if codes else 0 for codes in stacks), {}
    if not any(stacks):
        return print_passes([first])
    keyword_first(stacks)
    runs = []
    for i in [i for i, codes in enumerate(stacks) if len(codes) > 1]:
        if runs and runs[-1][-1] == i - 1:
            runs[-1].append(i)
        else:
            runs.append([i])

    def attempt(now):
        """now: whether to print each run in one go."""
        extras = {i: stacks[i][1:] for run, at_once in zip(runs, now) if at_once for i in run}
        passes = [first, (bytes(codes[0] if codes else 0 for codes in stacks), extras)]
        later = [i for run, at_once in zip(runs, now) if not at_once for i in run]
        for depth in range(1, max(map(len, stacks))):
            layer = bytearray(SIZE)
            for i in later:
                layer[i] = stacks[i][depth] if depth < len(stacks[i]) else 0
            if any(layer):
                passes.append((bytes(layer), {}))
        return print_passes(passes)

    best = [len(run) < 4 for run in runs]
    string = attempt(best)
    others = [[True] * len(runs), [False] * len(runs)] if runs else []
    for other in others:
        found = attempt(other)
        if len(found) < len(string):
            best, string = other, found
    for n in range(len(runs) if len(runs) <= 8 else 0):
        other = [now != (n == i) for i, now in enumerate(best)]
        found = attempt(other)
        if len(found) < len(string):
            best, string = other, found
    return string


def unpack(data, makers=None):
    """The text that a PRINT string makes, or None if it holds something we never use. makers can
    be a list of SIZE empty lists: each gets where in the string the bytes that print on that
    square are."""
    text, at, over, spaced, both, total = [0] * SIZE, 0, False, True, 0, len(data)
    data, start = iter(data), 0

    def made(printed=True):
        if makers is not None:
            makers[at] = makers[at] * both + [start] * printed

    def put(words, space=32):
        nonlocal at, over, spaced
        for c in words:
            if c != " ":
                text[at] = printed_over(text[at] * both, ord(c))
                made()
            elif not both or not text[at]:
                text[at] = space
                made(b not in (6, 23))       # the comma and TAB skip squares
            at, spaced = at + 1, c == " "
            over = at % COLS == 0
    try:
        for b in data:
            start, column = total - operator.length_hint(data) - 1, at % COLS
            if 32 <= b < 128:
                put(chr(b), 0)
            elif 128 <= b < 144:
                text[at] = printed_over(text[at] * both, b)
                made()
                at += 1
                over = at % COLS == 0
            elif b >= 165:
                put(spoken(b, spaced))
            elif b == 6:
                put(" " * (16 - column % 16), 0)
            elif b == 8 and at:
                at, over = at - 1, False
            elif b == 13:
                at, over = at if over else at - column + COLS, False
            elif b == 20:                # INVERSE, from 0.6: read past it
                next(data)
            elif b == 21:
                both = next(data)
                assert both < 2
            elif b == 22:
                row, column = next(data), next(data)
                assert row < ROWS - 1 and column < COLS
                at, over = row * COLS + column, False
            elif b == 23:
                put(" " * ((next(data) - column) % COLS), 0)
                next(data)
                spaced = True
            else:
                return None
    except (StopIteration, IndexError, AssertionError):
        return None
    return tuple(text)


@functools.lru_cache(maxsize=64)
def respaced(text):
    """The same text, with a 32 in each square where a keyword in its PRINT string will print a
    space, and in no others."""
    return unpack(pack(text))


# ---------------------------------------------------------------- hidden in FLASH

# Where a square's ink and paper are the same, nobody can see whether FLASH is on, so it is
# a spare bit. FLASH off is a 1. In order: the flag, a 1 then a 0, to say that there is
# something here; three bits of border; eight for the length of the text; then the text as a
# PRINT string. After that, if there is room, four bits for the length of the picture's name,
# seven for each letter of it, and thirteen for the version that saved it. A picture with FLASH
# on everywhere has no flag, and nor does one with none.
# The idea is BlueChip's, flag and all.
SPARE = 5                            # squares needed before any text
NAME_LIMIT = 15                      # letters
OLD_SPARE = 3                        # with no flag and no text, as in 0.5 and on fast tapes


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


def counter(used, attrs):
    """used/available+spare: bytes of text, then squares left over. Less than nothing spare
    is how many more squares it needs."""
    solid = len(solid_squares(attrs)) - SPARE
    return "%d/%d%+d" % (used, room(attrs), solid if solid < 0 else solid % 8)


def trimmed(attrs, text):
    """As much of the text as there is room for, losing characters from the end."""
    space, low, high = room(attrs), 0, SIZE
    if len(pack(tuple(text))) <= space:
        return tuple(text)
    while low < high:                # the longest part that fits
        middle = (low + high + 1) // 2
        if len(pack((*text[:middle], *NO_TEXT[middle:]))) <= space:
            low = middle
        else:
            high = middle - 1
    while len(pack((*text[:low], *NO_TEXT[low:]))) > space:
        low -= 1
    return (*text[:low], *NO_TEXT[low:])


def clean_name(name):
    """What can be used of a name: 15 letters at most, that a file could have in its name."""
    return "".join(c for c in name if " " <= c < "\x7f" and c not in '\\/:*?"<>|')[:NAME_LIMIT].strip()


def signs(attrs, used, name):
    """Is there room for the name, and for the version? used is the bytes of text. If the
    name doesn't fit then its length is 0, and the version can still go in."""
    left = len(solid_squares(attrs)) - SPARE - 8 - 8 * used
    named = left >= 4 + 7 * len(name)
    return named, left >= 4 + 7 * len(name) * named + 13


def plots(attrs, used, name):
    """How many squares are plotted, which is to say not solid, and two limits: the most there
    can be without losing whatever still fits after the text, and the most if neither the name
    nor the version matters."""
    named, signed = signs(attrs, used, name)
    tail = 4 + 7 * len(name) * named + 13 * signed if signed or named and name else 0
    spare = SIZE - SPARE - 8 - 8 * used
    most = max(0, spare if used else SIZE - SPARE)       # with no text, the length can go too
    return SIZE - len(solid_squares(attrs)), max(0, spare - tail) if tail else most, most


def badge(version):
    """'0.7.02' -> 'v0702'"""
    return "v" + version.replace(".", "") if version else ""


def signature(data):
    """The (name, version) after the text in a picture with the flag, or "" for either."""
    bits = [int(not data[i] & FLASH) for i in solid_squares(data)][SPARE:]

    def take(count):
        value = int("".join(map(str, bits[:count])) or "0", 2) if len(bits) >= count else 0
        del bits[:count]
        return value
    if [int(not data[i] & FLASH) for i in solid_squares(data)[:2]] != [1, 0]:
        return "", ""
    del bits[:8 * take(8)]
    length = take(4)
    if len(bits) < 7 * length:
        return "", ""
    name = "".join(chr(take(7)) for _ in range(length))
    a, b, c = take(2), take(4), take(7)
    version = "%d.%d.%02d" % (a, b, c) if a + b + c and b < 10 and c < 100 else ""
    return name if name == clean_name(name) else "", version


def need_solid(attrs, wanted):
    have = len(solid_squares(attrs))
    if have < wanted:
        raise NoRoom(
            "This picture needs %d more solid squares, with ink and paper the same colour. It "
            "has %d, and %d are needed to hide the border colour in." % (
                wanted - have, have, wanted))


def hide(attrs, border, text=NO_TEXT, name="", version=""):
    """A copy of a picture with its border and text hidden in it, and its name and version if
    they fit."""
    out, squares, packed = shown(attrs), solid_squares(attrs), pack(tuple(text))
    if len(packed) > room(attrs):
        over = len(packed) - room(attrs)
        raise NoRoom(
            "The text doesn't fit. It takes %d bytes and this picture has room for %d. Cut %d "
            "byte%s, or make more squares solid: ink and paper the same colour." % (
                len(packed), room(attrs), over, "s"[:over > 1]))
    need_solid(attrs, SPARE)
    bits = [1, 0] + [border >> n & 1 for n in (2, 1, 0)]
    named, signed = signs(attrs, len(packed), name)
    name, version = name if named else "", version if signed else ""
    values = [(b, 8) for b in bytes([len(packed)]) + packed]
    values += [(len(name), 4)] + [(ord(c), 7) for c in name]
    values += list(zip(map(int, version.split(".")), (2, 4, 7))) if version else []
    if packed or name or version:
        bits += [value >> n & 1 for value, size in values for n in range(size - 1, -1, -1)]
    for square, bit in zip(squares, bits):
        if bit:
            out[square] &= ~FLASH
    return bytes(out)


def hide_border(attrs, border):
    """As hide, but the way 0.5 did it: the border in the first three solid squares, with
    no flag and no text."""
    need_solid(attrs, OLD_SPARE)
    out = shown(attrs)
    for square, worth in zip(solid_squares(attrs), (4, 2, 1)):
        if border & worth:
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


def steg(data, flagged=None):
    """What is hidden in any 768 bytes: (border, text, name, version, summary). flagged is what the tape
    says about its pictures: see flagged_by. 0.5 had no flag, but every square except its
    three had FLASH on, which is just as unlikely by chance."""
    solid = solid_squares(data)
    bits = [int(not data[i] & FLASH) for i in solid]
    if flagged is not False and len(bits) >= SPARE and bits[:2] == [1, 0]:
        border, text = revealed(data, True)
        used = sum(b << 7 - n for n, b in enumerate(bits[5:13])) if len(bits) >= 13 else 0
        if used <= room(data) and (text is not NO_TEXT or not used):
            name, version = signature(data)
            return border, text, name, version, "%sb%d, %s" % (
                name and name + ", ", border, counter(used, data))
    if len(bits) >= OLD_SPARE and all(
            b & FLASH for i, b in enumerate(data) if i not in solid[:OLD_SPARE]):
        border = bits[0] * 4 + bits[1] * 2 + bits[2]
        return border, NO_TEXT, "", "", "b%d" % border
    if flagged is False:                             # 0.6.00 and 0.6.01 had text but no flag
        border, text = revealed(data, False)
        if text is not NO_TEXT:
            return border, text, "", "", "b%d" % border
    return 0, NO_TEXT, "", "", "no steg"


def peek(attrs, border, text, name, version):
    """What hide would put in a picture, in parts: a string, the same in hex if it is text or a
    whole byte, or in binary if not, and which of PEEK_COLOURS it is. The last two can be None."""
    squares, packed = len(solid_squares(attrs)), pack(tuple(text))
    if squares < SPARE:
        return [("This picture needs %d more solid squares" % (SPARE - squares), None, None)]
    named, signed = signs(attrs, len(packed), name)
    name, version = name if named else "", version if signed else ""
    parts, used, count = [], 0, 0

    def add(words, bits, same, string=()):
        """string is the parts of it, if it is one: then words is what goes at each end."""
        nonlocal used, count
        if parts:
            parts.append((", ", None, None))
        parts.append((words, same, None if string else "bits%d" % (count % 2)))
        letters = itertools.count()
        for inside, code, kind in string:
            kind = kind or "text%d" % (next(letters) % 2)
            parts.append((inside, code.hex(" ").upper(), kind))
        parts.append((words * bool(string) + ":%d" % bits, None, None))
        used, count = used + bits, count + (not string)

    add("[1,0]", 2, "{1 0}")
    add("[%d]" % border, 3, "{%s}" % format(border, "03b"))
    if packed or name or version:
        add("[%d]" % len(packed), 8, "[%02X]" % len(packed))
    if packed:
        add('"', 8 * len(packed), None, [
            (words, packed[start:end],
             "keyword" if packed[start] >= 165 else "control" if packed[start] < 32 else None)
            for words, start, end in spelled(packed)])
    if name or version:
        add("[%d]" % len(name), 4, "{%s}" % format(len(name), "04b"))
    if name:
        add('"', 7 * len(name), None, [(c, c.encode(), None) for c in name])
    if version:
        a, b, c = map(int, version.split("."))
        c = format(c, "07b")
        add("[%s]" % version, 13, "[%s %s %s'%s]" % (
            format(a, "02b"), format(b, "04b"), c[:3], c[3:]))
    return parts + [(" == %d/%d bits" % (used, squares), None, None)]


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
    A fast tape has already set MASK P, and never needs anything putting back."""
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

# the demo program's jump table: BASIC calls USR t, USR (t+2) and so on, in this order
CALLS = ("save", "on", "off", "swap", "find", "screen", "zero", "raw", "mark", "plain")


def library():
    """The demo program's other routines. Nothing here holds its own address, so the block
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
    a.label("mark").add("LD DE", 17).label("edge").add("flag+border, 5", 128, 5)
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

# The loading screen on demos and slideshows: Reelmouth the cassette, by Claude. The loader's name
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


# The first program on a demo or slideshow. 23613 is ERR SP, where the ROM looks for somewhere to
# go after an error, BREAK included. 15616 is eight zeros, the SPACE character, so it goes
# to 0: a reset. 23739 is where PRINT goes: 111 sends it nowhere, so that LOAD can't write
# "Program:" on the picture.
BOOT = """\
0 POKE 23614,61: POKE 23613,0: PRINT AT 1,0;"        ": BORDER 0: \
RANDOMIZE USR 23779: RANDOMIZE USR 23792
0 POKE 23739,111: LOAD ""
"""

# A slideshow is the same program with the lines for loading more pictures.
DEMO = """\
10 REM --- Set Up ---
20 POKE 23739,244: REM LOAD "" was silent: PRINT again
30 INK 0: PAPER 0: BORDER 0
40 LET e=0: LET a={base}: LET t=a+{table}: LET h=a+{header}
100 REM --- Load Picture ---
110 RANDOMIZE a: RANDOMIZE USR {decoder}: REM hex DATA to a
120 POKE 23694,255: PRINT AT 0,9;"              ": POKE 23694,0: RANDOMIZE USR a
130 LET n=USR (a+13): IF n<8 THEN LET e=n: BORDER e
140 RANDOMIZE USR (a+{text}): REM print the hidden text
{message}200 REM --- BBC Model B Beeps ---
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
{tidy}440 IF k$>="0" AND k$<="7" THEN LET e=CODE k$-48: BORDER e
450 IF k$="f" OR k$="F" THEN LET n=0: GO TO 510
460 IF k$="p" OR k$="P" THEN LET n=1: GO TO 510
470 IF k$="i" OR k$="I" THEN LET n=2: GO TO 510
480 IF k$="s" OR k$="S" THEN LET u=t: GO TO 610
485 IF k$=CHR$ 195 THEN LET u=a+{savecode}: GO TO 610: REM Sym S
{keys}496 IF k$="k" OR k$="K" THEN GO TO 910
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
{load}800 REM --- BREAK: Next Or Not ---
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
NO_LOAD = """\
490 IF k$="l" OR k$="L" OR k$="j" OR k$="J" OR k$="=" OR k$="-" THEN BEEP .256,-13.2: GO TO 670
"""
LOAD_KEYS = """\
490 IF k$="l" OR k$="L" OR k$="j" OR k$="J" THEN LET w=0: POKE 23312,188: GO TO 710
495 IF k$="=" OR k$="-" THEN LET w=1: GO TO 730: REM Sym L or J
"""
LOAD = """\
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
"""
# Over the first picture, in the colours of Reelmouth's bar (222). A key puts the squares back.
MESSAGE = " INPUT L TO LOAD NEXT "
SHOW_MESSAGE = """\
150 DIM m({width}): FOR i=1 TO {width}: LET m(i)=PEEK ({where}+i): POKE {where}+i,222: NEXT i
160 POKE 23694,255: PRINT AT 0,{column};"{message}": POKE 23694,0: LET m=1
"""
HIDE_MESSAGE = """\
435 IF m THEN LET m=0: POKE 23694,255: PRINT AT 0,{column};"{blank}": POKE 23694,0: \
FOR i=1 TO {width}: POKE {where}+i,m(i): NEXT i: RANDOMIZE USR (a+{text})
"""

FAST = """\
0 POKE VAL "23614",VAL "61": POKE VAL "23613",NOT PI: PRINT AT SGN PI,NOT PI;"        ": \
BORDER VAL "{border}": RANDOMIZE USR VAL "23779": \
POKE VAL "23694",VAL "255": PRINT AT VAL "21",VAL "10";"            ": \
{words}{beeps}
3 GO TO PI
"""
FAST_WORDS = 'RANDOMIZE USR VAL "23792": '     # print the hidden text, if there is any

# loader names, exactly 10 bytes each: control codes, letters and keyword tokens
MAIN_NAME = b"zxattr 700"          # never seen. zxattr can tell from it what is on the tape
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


def demo_program(loading=False, more=False):
    return (basic_line(1, bytes([TOKENS["REM"]]) + teletext())
            + tokenise(demo_listing(loading, more)))


def demo_listing(loading=False, more=False):
    """The program with the keys. loading is for a slideshow: L works, and if there are more
    pictures to come it says so."""
    load, scan, text, rest = loader_stub(), scan_stub(), text_stub(), library()
    first = load.size + scan.size + text.size
    assert load.size == 13                   # line 130 calls scan at a+13
    at = {name: first + where for name, where in rest.labels.items()}
    message = dict(message=MESSAGE, blank=" " * len(MESSAGE), width=len(MESSAGE),
                   column=(COLS - len(MESSAGE)) // 2, text=load.size + scan.size)
    message["where"] = 22527 + message["column"]     # the square before it
    source = DEMO.replace("{message}", SHOW_MESSAGE.format(**message) if more else "")
    source = source.replace("{tidy}", HIDE_MESSAGE.format(**message) if more else "")
    source = source.replace("{keys}", LOAD_KEYS if loading else NO_LOAD)
    source = source.replace("{load}", LOAD if loading else "")
    lines = source.format(base=60000, beeps=BEEPS, decoder=DECODER, table=at["table"],
                         header=at["tape header"], wanted=at["wanted"], edge=at["edge"],
                         savecode=at["savecode"], errors=at["errors"],
                         text=load.size + scan.size)
    # up to five rows of a Spectrum's screen to a line, or three if it has two labels: any
    # longer, and K would stop to ask "scroll?"
    packed = []
    for code, text in load.lines() + scan.lines() + text.lines() + rest.lines():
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


def fast_code(words):
    return loader_stub().code() + (text_stub(False).code() if words else b"")


def fast_source(border, words):
    return FAST.format(border=border, beeps=FAST_BEEPS, words=FAST_WORDS if words else "")


def fast_listing(border, words):
    return "%s\n%s" % (as_text(fast_code(words)), fast_source(border, words))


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


def fast_basic(border, words):
    return with_code(fast_code(words), fast_source(border, words))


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


def demo_tap(pictures, loading=False):
    """The loader, then any number of pictures: [(attrs, border, text...)]. loading makes it a
    slideshow, where L works."""
    return b"".join([
        program(with_code(boot_code(), BOOT), INPUT_NAME, 0),
        tap_block(PICTURE_ID, LOADING_SCREEN),
        program(demo_program(loading, loading and len(pictures) > 1), MAIN_NAME, 10),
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


def fast_tap(attrs, border, text=NO_TEXT, name="", version="", loader="auto"):
    """The picture, as quickly as possible. loader is "steg" to print the text, "attr" to leave
    that out of the program, as 0.5 did, and "auto" to see if there is any. The picture is the
    same whichever it is, except that one without room for the flag is done the way 0.5 did it."""
    words = loader == "steg" or loader == "auto" and bool(pack(tuple(text)))
    old = len(solid_squares(attrs)) < SPARE and not words
    hidden = hide_border(attrs, border) if old else hide(attrs, border, text, name, version)
    return program(fast_basic(border, words), FAST_NAME, 0) + tap_block(PICTURE_ID, hidden)


# Goes out with every demo and slideshow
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
# Seconds of tone before a block. The ROM normally gets 5 before a header and 2 before data,
# and needs about 1.33. A demo or slideshow starts with the full 5.
PILOT, LEAST_PILOT, MOST_PILOT, FULL_PILOT = 1.6, 1.4, 5.0, 5.0
SHORT_PAUSE = 50
# Milliseconds after each picture in a slideshow, so that there is time to press L
PICTURE_PAUSE = 3000
# A Spectrum Next's Pi often fails to play a file under 16K, so those can have padding
BIG_ENOUGH, PADDING = 16384, 20000


def make_tzx(tap, title, pilot=PILOT, first=None, pauses=(), pad=True):
    """The same bytes as a .tap, with shorter pilot tones and gaps. first is the seconds of
    tone at the start, if that is different."""
    text = title.encode("ascii", "replace")[:200]
    info = b"\x01\x00" + bytes([len(text)]) + text
    out = TZX_HEADER + b"\x01\x14\x32" + struct.pack("<H", len(info)) + info
    at, pauses = 0, iter(pauses)
    while at < len(tap):
        size = tap[at] | tap[at + 1] << 8
        tone = round((pilot if at or first is None else first) * 3500000 / 2168)
        # a "turbo" block, but with the ROM's own bit timings
        out += b"\x11" + struct.pack("<6HBH", 2168, 667, 735, 855, 1710, tone, 8,
                                     next(pauses, SHORT_PAUSE)) + struct.pack("<I", size)[:3]
        out += tap[at + 2:at + 2 + size]
        at += 2 + size
    if pad and len(out) < BIG_ENOUGH:                # players skip "custom information"
        out += b"\x35" + b"zxattr padding  " + struct.pack("<I", PADDING) + bytes(PADDING)
    return out


def demo_tzx(tap, title, pictures=1, pilot=PILOT, pad=True):
    return make_tzx(tap, title, pilot, FULL_PILOT,
                    (SHORT_PAUSE,) * 5 + (PICTURE_PAUSE,) * (pictures - 1), pad)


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


def flagged_by(blocks):
    """For each block, whether the program before it flags its pictures: True from 0.6.02 on,
    False before that, and None if it isn't one of ours. Fast tapes that don't print text had no
    flag before 0.7.11, but the program says what the border is. If the flag is there and the
    border after it is right, then it is a flag."""
    out, header, flagged, edge = [], None, None, None
    for flag, data, state in blocks:
        out.append(flagged if edge is None or len(data) != SIZE else
                   [data[i] & FLASH for i in solid_squares(data)[:2]] == [0, FLASH]
                   and revealed(data, True)[0] == edge)
        ours = header and flag == 255 and header[0] == 0 and header[11] | header[12] << 8 == len(data)
        if ours and state == "yes":
            edge = None
            version = re.match(rb"zxattr (\d{3}|   )$", header[1:11])
            if version:                              # before 0.6.02 it didn't give a number
                flagged = version.group(1) >= b"602"
            elif hex_decoder().code() in data:       # the first of two programs: no idea yet
                flagged = None
            elif loader_stub().code() in data:
                flagged = text_stub(False).code() in data
                edge = None if flagged else basic_border(data)
        header = data if flag == 0 and len(data) == 17 and state == "yes" else None
    return out


def find_picture(blocks):
    """The likeliest picture on a tape. Returns a picture, and how many there are."""
    found, border, header, damaged = [], 0, None, False
    for (flag, data, state), flagged in zip(blocks, flagged_by(blocks)):
        good = state == "yes"
        damaged = damaged or state == "cut off"
        # a header only counts if its length matches the block that follows it
        owner = header if header and header[1] == len(data) else None
        header = None
        if flag == 0 and len(data) == 17 and good:
            header = (data[0], data[11] | data[12] << 8, data[13] | data[14] << 8,
                      data[15] & 7 if data[16] == BORDER_MARK else 0, data[16] == CODE_MARK)
        elif flag == PICTURE_ID and len(data) == SIZE and good:
            # the loading screen only counts if there is nothing else
            found.append((0 if shown(data) == shown(LOADING_SCREEN) else 4,
                          (shown(data), *revealed(data, flagged),
                           *(("", "") if flagged is False else signature(data)))))
        elif flag in (255, PICTURE_ID):
            if owner and owner[0] == 0 and good:
                border = basic_border(data)
            if len(data) not in (SIZE, 9 * SIZE) or owner and owner[0] in (0, 1, 2):
                continue
            if not good:
                damaged = True
                continue
            start = 22528 if len(data) == SIZE else 16384
            likely = 2 if not owner else 3 if owner[0] == 3 and owner[2] == start else 1
            edge, text, signed = 0, NO_TEXT, ("", "")
            if len(data) == SIZE:                    # older tapes had it in the BASIC or header
                ours = bool(owner and owner[4])
                edge, text = revealed(data, flagged if ours or flagged is False else True)
                edge, text = edge or (owner[3] if owner else border), text if ours else NO_TEXT
                signed = signature(data) if ours and flagged is not False else signed
            found.append((likely, (shown(data[-SIZE:]), edge, text, *signed)))
    if not found or damaged and not any(f[0] for f in found):
        raise NoPicture("The picture on this tape is damaged." if damaged
                        else "There is no picture on this tape.")
    picture = max(found, key=lambda f: f[0])[1]                 # the first of the best
    return picture, sum(1 for f in found if f[0]) or 1


def read_tape(path):
    with open(path, "rb") as f:
        raw = f.read()
    blocks = tzx_blocks(raw) if raw.startswith(TZX_HEADER) else tap_blocks(raw)
    if not blocks:
        raise ValueError("This is not a tape file, or there is no data on it.")
    return blocks


def tap_name(raw):
    """The name in a tape's first header, if it is one."""
    blocks = tzx_blocks(raw) if raw.startswith(TZX_HEADER) else tap_blocks(raw[:64])
    flag, data, _ = blocks[0] if blocks else (None, b"", None)
    return bytes(data[1:11]) if flag == 0 and len(data) == 17 else None


def is_tape(path):
    return path.lower().endswith((".tap", ".tzx"))


def picture_name(path):
    name = os.path.basename(path)
    if is_tape(path):
        return re.sub(r"(\.(demo|fast|input|fchr|full))?\.(tap|tzx)$", "", name, flags=re.I)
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


def make_gif(attrs, border, text=NO_TEXT, _name="", _version="", scale=2):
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


def ellipse_cells(x0, y0, x1, y1, filled):
    """The ellipse that fits in a box. A square box makes a circle."""
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    w, h = x1 - x0 + 1, y1 - y0 + 1

    def within(i, j):
        """How far a square is from the middle, as a part of the way to the edge."""
        x, y = abs(i + 0.5 - w / 2), abs(j + 0.5 - h / 2)
        # the middle of each side always counts, or a thin one wouldn't reach its box
        return 0 <= i < w and 0 <= j < h and (
            (x / (w / 2)) ** 2 + (y / (h / 2)) ** 2 <= 1 or x <= 0.5 and j in (0, h - 1)
            or y <= 0.5 and i in (0, w - 1))
    return [(x0 + i, y0 + j) for j in range(h) for i in range(w) if within(i, j) and (
        filled or not (within(i - 1, j) and within(i + 1, j) and within(i, j - 1)
                       and within(i, j + 1)))]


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
    """Copied cells, of any shape. layer is "paper", "ink" or "both". text is None if it was
    left behind, and border the border of the picture it came from."""

    def __init__(self, screen, cells, layer, words):
        attrs, text, self.border = screen.attrs, screen.text, screen.border
        x0, y0 = min(x for x, _ in cells), min(y for _, y in cells)
        self.w = max(x for x, _ in cells) - x0 + 1
        self.h = max(y for _, y in cells) - y0 + 1
        self.layer = layer
        self.cells = {(x - x0, y - y0): attrs[y * COLS + x] for x, y in cells}
        self.text = {(x - x0, y - y0): text[y * COLS + x] for x, y in cells} if words else None


class Piece:
    """A clip that is being placed. It came from the clipboard, or was lifted from cells by
    the arrow keys. Its colours and its text can be in different places."""

    def __init__(self, clip, screen, x, y, cells=None):
        self.clip, self.screen, self.lifted = clip, screen, cells
        self.home = self.at = self.words_at = x, y
        self.last = "at"                             # the part that moved last
        self.see_through = False
        self.mouse = None                            # the last square that the mouse was over

    def moved(self):
        """Where each part of it is, leaving out any part that hasn't moved."""
        parts = [self.at] + [self.words_at] * (self.clip.text is not None)
        return [at for at in parts if not self.lifted or at != self.home]

    def outline(self):
        return frozenset((x + i, y + j) for x, y in self.moved() or [self.home]
                         for i, j in self.clip.cells)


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


def pasted(attrs, clip, left, top, layer, nothing=None, keep_bright=False):
    """A copy of attrs with clip placed on it. layer is where a one-layer clip goes. nothing
    is a colour to leave out."""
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
            if colour == nothing:
                continue
            if colour and not keep_bright:
                bright = bool(source & BRIGHT)
            attr = set_layer(attr, dst, colour)
        out[y * COLS + x] = attr | BRIGHT if bright and attr & 0x3F else attr & ~BRIGHT
    return out


def pasted_text(text, clip, left, top, see_through=False):
    out = list(text)
    for (i, j), code in clip.text.items():
        x, y = left + i, top + j
        if 0 <= x < COLS and 0 <= y < ROWS and (code or not see_through):
            out[y * COLS + x] = code
    return out


def emptied(attrs, cells, layers, colour):
    """A copy of attrs with some cells filled in. With both layers gone, so is BRIGHT."""
    out = bytearray(attrs)
    for x, y in cells:
        attr = out[y * COLS + x]
        for layer in layers:
            attr = set_layer(attr, layer, colour)
        out[y * COLS + x] = attr & ~BRIGHT if len(layers) == 2 else attr
    return out


def wiped(text, cells):
    out = list(text)
    for x, y in cells:
        out[y * COLS + x] = 0
    return out


# ---------------------------------------------------------------- UI

TOOLS = (("Pencil", "n", "pencil"), ("Select", "s", "select"),
         ("Line", "l", "line"), ("Eraser", "e", "erase"),
         ("Rectangle", "r", "rectangle"), ("Circle", "c", "circle"),
         ("Fill", "f", "fill"), ("Replace", "x", "replace"),
         ("Text", "t", "text"))
BRIGHTER = "Ctrl", "the other brightness"
TOOL_KEYS = {                        # what each tool is for, and what the keys do with it
    "Pencil": ("Draw Freehand", BRIGHTER),
    "Select": ("Select", ("Shift", "a patch of one colour"), ("Ctrl", "add, or take away"),
               ("Ctrl+Shift", "add a patch"), ("Shift+double-click", "join diagonals too")),
    "Line": ("Draw Line", BRIGHTER),
    "Eraser": ("Erase", ("Double-click", "erase the whole selection")),
    "Rectangle": ("Draw Rectangle", ("Shift", "fill it"), BRIGHTER, ("Ctrl+Shift", "both")),
    "Circle": ("Draw Circle", ("Shift", "fill it"), BRIGHTER, ("Ctrl+Shift", "both")),
    "Fill": ("Fill", BRIGHTER),
    "Replace": ("Replace Colour", ("Right button", "swap the colours round"), BRIGHTER),
    "Text": ("Type Text", ("Alt", "print over (OVER 1)"), ("Right button", "remove a character"))}
BG, FG, GRID = "#26262b", "#e8e8ea", "#3a3a40"
RGB = {colour: bytes(int(colour[i:i + 2], 16) for i in (1, 3, 5)) for colour in (*HEX, GRID)}
BUTTON, BLUE, GREEN, RED, ACCENT = "#3a3a42", "#2f6fd0", "#238a43", "#c02020", "#ff9d2e"
WARN, DARK, GREY, YELLOW = "#ff5a4d", "#18181b", "#9a9aa2", HEX[14]
LOST = "Some text will be lost"
PEEK_COLOURS = {"bits0": HEX[10], "bits1": HEX[3], "control": HEX[13], "keyword": HEX[11],
                "text0": HEX[12], "text1": HEX[14]}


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
    "circle": [("+", disc(12, 12, 10, 40)), ("-", disc(12, 12, 7.6, 40))],
    "fill": [("+", [(2, 12), (10.5, 3.5), (19, 12), (10.5, 20.5)]),
             ("-", [(5.2, 11.4), (10.5, 6.1), (15.8, 11.4)]), ("+", bar(5.5, 1, 11, 7, 1.8)),
             ("+", disc(20.6, 18.6, 2.6)), ("+", [(20.6, 12.4), (18.3, 17.6), (22.9, 17.6)])],
    "replace": [("+", rect(1, 1, 10.5, 10.5)), ("-", rect(3, 3, 8.5, 8.5)),
                ("+", rect(13.5, 13.5, 23, 23)), ("+", rect(13, 4.6, 19.4, 6.8)),
                ("+", rect(17.2, 4.6, 19.4, 9)), ("+", [(14.8, 8), (21.8, 8), (18.3, 12.2)])],
    "erase": [("+", bar(5.4, 14.6, 16.6, 3.4, 9.6)), ("-", bar(4.6, 8, 13.2, 16.6, 1.4)),
              ("+", rect(3, 20.6, 21.5, 22.6))],
    "select": [("+", rect(x, y, x + 4, y + 2.2)) for x in (2, 7.35, 12.65, 18) for y in (3, 18.8)]
    + [("+", rect(x, y, x + 2.2, y + 3.6)) for x in (2, 19.8) for y in (3, 7.5, 12.9, 17.4)],
    "flash": [("+", [(14.5, 1), (4.5, 13.6), (11, 13.6), (8.5, 23), (19.5, 9.4), (13, 9.4)])],
    "stop": [("+", rect(4, 4, 20, 20))],
    "grid": [("+", rect(*at)) for at in ((7, 2, 9.2, 22), (14.8, 2, 17, 22), (2, 7, 22, 9.2),
                                         (2, 14.8, 22, 17))],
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
    "clear": [("+", rect(9, 1, 15, 3.4)), ("+", rect(2.5, 3.4, 21.5, 6)),
              ("+", [(4.4, 7.8), (19.6, 7.8), (18.2, 23), (5.8, 23)]),
              ("-", rect(8.2, 10.6, 9.8, 20.4)), ("-", rect(11.2, 10.6, 12.8, 20.4)),
              ("-", rect(14.2, 10.6, 15.8, 20.4))],
    "load": [("+", [(1, 4), (9, 4), (11.4, 6.8), (22, 6.8), (22, 21), (1, 21)]),
             ("-", rect(1, 9.4, 22, 10.8))],
    "left": [("+", [(1, 12), (12, 2), (12, 22)]), ("+", rect(11, 8.6, 23, 15.4))],
    "right": [("+", [(23, 12), (12, 2), (12, 22)]), ("+", rect(1, 8.6, 13, 15.4))],
    "swap": [("+", [(0, 12), (8.4, 3), (8.4, 21)]), ("+", [(24, 12), (15.6, 3), (15.6, 21)]),
             ("+", rect(7, 9, 17, 15))],
    "remove": [("+", bar(4, 4, 20, 20, 5.4)), ("+", bar(20, 4, 4, 20, 5.4))],
}


def crossings(shape, y):
    """Where a level line crosses the edges of a polygon, left to right. It is inside between
    the first and second, the third and fourth, and so on."""
    return sorted((x1 - x0) * (y - y0) / (y1 - y0) + x0
                  for (x0, y0), (x1, y1) in zip(shape, shape[1:] + shape[:1]) if (y0 > y) != (y1 > y))


def first_past(x, step):
    """The first dot with its middle at x or past it. Dividing can be out by a hair."""
    dot = max(0, int(x / step) - 1)
    while (dot + 0.5) * step < x:
        dot += 1
    return dot


@functools.lru_cache(maxsize=None)
def icon_dots(name, size, fine=4):
    """How solid each pixel of an icon is, 0 to 255, with a smooth edge."""
    n, step = size * fine, 24 / (size * fine)
    spots = [bytearray(n) for _ in range(n)]
    for sign, shape in ICONS[name]:
        ys, filled = [y for _, y in shape], bytes([sign == "+"])
        for j in range(max(0, int(min(ys) / step)), min(n, int(max(ys) / step) + 1)):
            cuts = crossings(shape, (j + 0.5) * step)
            for start, end in zip(cuts[::2], cuts[1::2]):        # dots from start, up to end
                a, b = first_past(start, step), first_past(end, step)
                spots[j][a:b] = filled * (b - a)
    return [bytes(255 * sum(sum(r[x * fine:(x + 1) * fine]) for r in spots[y * fine:(y + 1) * fine])
                  // fine ** 2 for x in range(size)) for y in range(size)]


def white_png(rows):
    """Rows of how solid each pixel is, as a white PNG."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    pixels = b"".join(b"\x00" + b"".join(b"\xff\xff\xff" + bytes([a]) for a in row) for row in rows)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


@functools.lru_cache(maxsize=None)
def icon_png(name, size):
    return white_png(icon_dots(name, size))


@functools.lru_cache(maxsize=None)
def label_png(words, scale, icon=None, size=0):
    """Words in the Spectrum's font, after an icon if there is one, with nothing blank either side."""
    rows = [b"".join(bytes([255 * (glyph(ord(c))[y] >> n & 1)]) * scale
                     for c in words for n in range(7, -1, -1)) for y in range(8) for _ in range(scale)]
    lit = [x for x, column in enumerate(zip(*rows)) if any(column)]
    rows = [row[lit[0]:lit[-1] + 1] for row in rows]
    if not icon:
        return white_png(rows)
    high, gap = max(size, len(rows)) + 6 * scale, bytes(max(4, size // 3))      # with some space

    def middle(part):
        above = (high - len(part)) // 2
        blank = bytes(len(part[0]))
        return [blank] * above + part + [blank] * (high - len(part) - above)
    return white_png([a + gap + b for a, b in zip(middle(icon_dots(icon, size)), middle(rows))])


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


class LabelSet:
    """The same for labels in the Spectrum's font: (words, icon or None)."""

    def __init__(self, root):
        self.root, self.images, self.size = root, {}, (1, 15)

    def resize(self, scale, icons=0):
        if (scale, icons) != self.size:
            self.size = scale, icons
            for (words, icon), image in self.images.items():
                image.configure(data=label_png(words, scale, icon, icons), format="png")

    def get(self, words, icon=None):
        if (words, icon) not in self.images:
            self.images[words, icon] = tk.PhotoImage(
                master=self.root, data=label_png(words, self.size[0], icon, self.size[1]), format="png")
        return self.images[words, icon]

    def named(self, name):
        return next(image for image in self.images.values() if str(image) == str(name))


# ---------------------------------------------------------------- characters on screen

@functools.lru_cache(maxsize=None)
def shares(size):
    """For each pixel of a square this size, how much of it is in each eighth of the square."""
    return [[max(0, min(x + 1, (n + 1) * size / 8) - max(x, n * size / 8)) for n in range(8)]
            for x in range(size)]


@functools.lru_cache(maxsize=None)
def shaded(bits, size):
    """One row of a character at any width: how much of each pixel is lit."""
    return [sum(share for n, share in enumerate(part) if bits >> 7 - n & 1) for part in shares(size)]


@functools.lru_cache(maxsize=256)
def coverage(code, size):
    """A character at any size: how much of each pixel is lit, row by row."""
    shape, rows, done = glyph(code), [], {}
    for part in shares(size):
        mix = tuple((share, bits) for share, bits in zip(part, shape) if share)
        if mix not in done:
            lines = [(share, shaded(bits, size)) for share, bits in mix]
            done[mix] = [min(1, sum(share * line[x] for share, line in lines)) for x in range(size)]
        rows.append(done[mix])
    return rows


def glyph_rows(code, size, fore, back):
    """A character in colour, as rows of RGB, with the edges smoothed when it isn't a multiple
    of 8 pixels."""
    tones, out, last = {}, [], None
    for row in coverage(code, size):
        if row is not last:
            for lit in row:
                if lit not in tones:
                    tones[lit] = bytes(round(b + (f - b) * lit) for f, b in zip(fore, back))
            last, line = row, b"".join([tones[lit] for lit in row])
        out.append(line)
    return out


def glyph_ppm(code, size, fore, back):
    return b"P6 %d %d 255\n" % (size, size) + b"".join(glyph_rows(code, size, fore, back))


def tile(look, size):
    """A square of the picture as rows of RGB. look is from Screen.draw: its colour, the colour
    of the grid on its top and left, the dot from the other layer, and its text."""
    main, edge, dot, letter = (RGB.get(part, part) for part in look)
    inset = main != edge
    if letter:
        inside = glyph_rows(*letter)
    else:
        wide = size - inset
        plain = main * wide
        inside = [plain] * wide
        if dot:
            gap = round(size * 0.35)
            first, count = gap - inset, size - 2 * gap + 1
            line = main * first + dot * count + main * (wide - first - count)
            inside[first:first + count] = [line] * count
    return [edge * size] + [edge + line for line in inside] if inset else inside


def speccy(root, words, across, down, back=BG):
    """A line in the Spectrum's font and its BRIGHT red, as a Tk image. across and down are how
    big to make each dot."""
    colours = [bytes(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (back, HEX[10])]
    out = b""
    for y in range(8):
        row = b"".join(colours[glyph(ord(c))[y] >> n & 1] * across for c in words
                       for n in range(7, -1, -1))
        out += row * down
    return tk.PhotoImage(master=root, data=b"P6 %d %d 255\n" % (
        len(words) * 8 * across, 8 * down) + out)


class Glyphs:
    """Characters as Tk images."""

    def __init__(self, root):
        self.root, self.images = root, {}

    def get(self, code, size, fore, back):
        key = code, size, fore, back
        if key not in self.images:
            self.images[key] = tk.PhotoImage(master=self.root, data=glyph_ppm(*key))
        return self.images[key]


def alt_down(event):
    """8 is Alt under X11, but Num Lock on Windows."""
    return bool(event.state & (0x20000 if sys.platform == "win32" else 0x20008))


class Palette(tk.Toplevel):
    """Every character and keyword that can go in a picture's text."""
    CELL = 24
    BLOCKS = (139, 131, 135, 138, 143, 133, 142, 140, 141, 132, 140, 136, 137, 128, 134, 129, 131, 130)

    def __init__(self, app):
        super().__init__(app.root, bg=BG, padx=10, pady=8)
        self.app, self.over = app, None
        self.title("Text")
        self.resizable(False, False)
        self.transient(app.root)
        self.hint = tk.StringVar()
        # the keypad, a gap, and the block graphics
        self.codes = {(n % 16, n // 16): 32 + n for n in range(96)}
        self.codes.update({(17 + n % 3, n // 3): code for n, code in enumerate(self.BLOCKS)})
        size = self.CELL
        self.canvas = tk.Canvas(self, width=20 * size, height=6 * size, bg="black",
                                highlightthickness=0)
        self.canvas.pack(anchor="w")
        self.canvas.create_rectangle(16 * size, 0, 17 * size, 6 * size, fill=BG, width=0)
        for (x, y), code in self.codes.items():
            self.canvas.create_image(x * size + size // 2, y * size + size // 2, image=(
                app.palette_glyphs.get(code, 16, (232, 232, 234), (38, 38, 43))))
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
            b.bind("<Button-1>", lambda e, w=word: app.type_keyword(w, alt_down(e)))
            b.bind("<Enter>", lambda _e, w=word: self.describe(w, TOKENS[w]))
            b.bind("<Leave>", lambda _e: self.hint.set(""))
        for column in range(7):
            words.columnconfigure(column, weight=1, uniform="words")
        tk.Label(self, text="Keywords only cost 1 CHR$", bg=BG, fg=FG,
                 font=app.palette_font).pack(side="left")
        tk.Label(self, textvariable=self.hint, bg=BG, fg=YELLOW, font=app.palette_font).pack(side="right")
        self.bind("<Key>", app.on_key)
        self.protocol("WM_DELETE_WINDOW", self.withdraw)
        self.update_idletasks()
        # over the clipboards, and past the edge of the window if there is room on the screen
        root = app.root
        x = root.winfo_rootx() + app.area.winfo_x() + app.side.winfo_x() + app.clips[0].canvas.winfo_x()
        x = min(x, root.winfo_screenwidth() - self.winfo_reqwidth() - 20)
        y = root.winfo_rooty() + root.winfo_height() - self.winfo_reqheight() - 60
        self.geometry("+%d+%d" % (max(0, x), max(0, y)))

    def at(self, event):
        at = event.x // self.CELL, event.y // self.CELL
        return at if at in self.codes else None

    def describe(self, words, code):
        self.hint.set("%s : CHR$ %d (0x%02X)" % (words, code, code))

    def hover(self, event):
        at = self.at(event)
        if not at:
            self.leave()
            return
        (x, y), code = at, self.codes[at]
        self.canvas.coords(self.box, *(n * self.CELL for n in at),
                           (x + 1) * self.CELL - 1, (y + 1) * self.CELL - 1)
        self.canvas.itemconfig(self.box, state="normal")
        self.describe("SPACE" if code in (32, 128) else spell(bytes([code])), code)

    def leave(self):
        self.canvas.itemconfig(self.box, state="hidden")
        self.hint.set("")

    def pick(self, event):
        at = self.at(event)
        if at:
            code = self.codes[at]
            self.app.type_codes([0 if code in (32, 128) else code], alt_down(event))


# ---------------------------------------------------------------- tape browser

SCREEN = 6144                        # bytes of pixels before a SCREEN$'s attributes
HEADERS = {0: "Program", 1: "Numbers", 2: "Characters", 3: "Code"}


def view_buttons(parent, app, view, ghost, words, command, hint):
    """I, P and F, G if ghost is given, and T, as icons that explain themselves in hint."""
    look = dict(indicatoron=False, takefocus=0, bg=BUTTON, selectcolor=BLUE, bd=0,
                width=app.icons.size + 14, height=app.icons.size + 8,
                activebackground="#4a4a54", command=command)
    made = [tk.Radiobutton(parent, image=app.icons[icon], value=value, variable=view, **look)
            for icon, value in (("ink", "ink"), ("paper", "paper"), ("flash", "flash"))]
    tips = ["Show the ink layer", "Show the paper layer", "Show both layers, flashing"]
    for icon, on, tip in (("ghost", ghost, "Ghost: show dots of the other layer"),
                          ("text", words, "Text: show what is written in the picture")):
        if on:
            made.append(tk.Checkbutton(parent, image=app.icons[icon], variable=on, **look))
            tips.append(tip)
    for b, tip in zip(made, tips):
        b.pack(side="left", padx=(0, 3))
        b.bind("<Enter>", lambda _e, t=tip: hint.set(t))
        b.bind("<Leave>", lambda _e: hint.set(""))
    return made


# CHR$ 128 to 143: the 2x2 block graphics
QUARTERS = " \u259d\u2598\u2580\u2597\u2590\u259a\u259c\u2596\u259e\u258c\u259b\u2584\u259f\u2599\u2588"
CONTROLS = {6: "{,}", 8: "{<}", 9: "{>}", 13: "{ENTER}"}


def spelled(data):
    """What the ROM prints, in parts: (string, where it starts in data, where it ends). Control
    codes are in braces, and there is a dot for each space that comes with a keyword."""
    parts, spaced, at = [], True, 0
    while at < len(data):
        b, start = data[at], at
        at += 1
        if b >= 165:
            word = spoken(b, spaced)
            spaced = word[-1] == " "
            words = "\u00b7" * word.startswith(" ") + word.strip(" ") + "\u00b7" * spaced
        elif 32 <= b < 165:
            spaced = b == 32
            words = ("{UDG %s}" % chr(b - 79) if b >= 144 else QUARTERS[b - 128] if b >= 128
                     else {94: "\u2191", 96: "\u00a3", 127: "\u00a9"}.get(b, chr(b)))
        elif 16 <= b < 24:
            args = list(data[at:at + (2 if b >= 22 else 1)])
            at += len(args)
            if b == 23 and args[1:] == [0]:          # TAB's second byte never matters
                args.pop()
            words = "{%s %s}" % (("INK PAPER FLASH BRIGHT INVERSE OVER AT TAB".split())[b - 16],
                                 ",".join(map(str, args)))
        else:
            words = CONTROLS.get(b, "{%d}" % b)
        parts.append((words, start, at))
    return parts


def printing(packed):
    """Which parts of spelled(packed) print on which squares: [(first part, one past the last,
    squares)]. Control codes go with the character after them."""
    makers, squares, parts, groups, first = [[] for _ in range(SIZE)], {}, spelled(packed), [], 0
    unpack(packed, makers)
    for i, starts in enumerate(makers):
        for start in starts:
            squares.setdefault(start, set()).add((i % COLS, i // COLS))
    for n, (_words, start, _end) in enumerate(parts, 1):
        if packed[start] >= 32 or n == len(parts):
            groups.append((first, n, squares.get(start, set())))
            first = n
    return groups


def spell(name):
    return "".join(words for words, _, _ in spelled(name.rstrip(b" ")))


def describe_block(flag, data, state, flagged=None):
    """A block's row in the browser's table: type, name, length, start, state. Our pictures
    have no names, so it says what is hidden in them."""
    if flag == 0 and len(data) == 17:
        name = spell(data[1:11])
        start = data[13] | data[14] << 8
        if data[0] == 0 and start >= 32768:
            start = "-"              # a program that doesn't start by itself
        return (HEADERS.get(data[0], "Type %d" % data[0]), name, data[11] | data[12] << 8,
                start if data[0] in (0, 3) else "-", state)
    kind = flag if isinstance(flag, str) else {255: "data", PICTURE_ID: "picture"}.get(
        flag, "flag %d" % flag)
    ours = flag == PICTURE_ID and len(data) == SIZE and state == "yes"
    return kind, steg(data, flagged)[-1] if ours else "-", len(data), "-", state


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
    result holds the picture and a description of where it was, or None."""

    def __init__(self, app, title, blocks, message):
        super().__init__(app.root, bg=BG, padx=12, pady=10)
        self.title(title)
        self.resizable(False, False)
        self.transient(app.root)
        self.blocks, self.result, self.phase, self.timer = blocks, None, "paper", None
        self.pos = tk.IntVar(value=0)
        self.hex = tk.StringVar(value="0000")
        self.view = tk.StringVar(value="paper")
        self.words = tk.BooleanVar(value=True)
        self.full = tk.BooleanVar(value=False)
        self.flagged = flagged_by(blocks)
        text = {"bg": BG, "fg": FG, "font": app.font}

        tk.Label(self, text=message, anchor="w", **text).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        left = tk.Frame(self, bg=BG)
        left.grid(row=1, column=0, sticky="ns", padx=(0, 12))
        # fixed sizes, so the rows fit their text on a scaled display too
        table_font, style = app.font.copy(), ttk.Style(self)
        table_font.config(size=-13)
        style.configure("Tape.Treeview", font=table_font, rowheight=20)
        style.configure("Tape.Treeview.Heading", font=table_font)
        rows = [describe_block(*block, flag) for block, flag in zip(blocks, self.flagged)]
        widest = max(table_font.measure(row[1]) for row in rows) + 16
        columns = (("#", 36), ("Type", 90), ("Name", min(max(widest, 110), 340)), ("Length", 64),
                   ("Start", 60), ("OK", 72))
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
        for i, row in enumerate(rows):
            self.table.insert("", "end", iid=str(i), values=(i + 1,) + row)

        right = tk.Frame(self, bg=BG)
        right.grid(row=1, column=1)
        self.edge = tk.Frame(right, bg=BG)           # shows the hidden border
        self.edge.pack()
        self.canvas = tk.Canvas(self.edge, width=512, height=384, highlightthickness=0, bg="black")
        self.canvas.pack(padx=12, pady=12)
        self.picture = self.canvas.create_image(0, 0, anchor="nw")
        for i in range(0, 513, 16):
            self.canvas.create_line(i, 0, i, 384, fill=GRID, tags="grid")
            self.canvas.create_line(0, i, 512, i, fill=GRID, tags="grid")
        views = tk.Frame(right, bg=BG)
        views.pack(fill="x", pady=(6, 0))
        self.hint = tk.StringVar()
        self.view_buttons = view_buttons(views, app, self.view, None, self.words, self.show, self.hint)
        tk.Label(views, textvariable=self.hint, **{**text, "fg": YELLOW}).pack(side="left", padx=6)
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

    def hidden(self):
        """The border, text, name and version hidden in the attributes in view, or None if
        there are none or T is off."""
        if self.full.get() or not self.words.get():
            return None
        *found, summary = steg(self.window(), self.flagged[int(self.table.selection()[0])])
        return None if summary == "no steg" else found

    def show(self):
        full, data, hidden = self.full.get(), self.window(), self.hidden()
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
            if hidden and any(hidden[1]):
                image = tk.PhotoImage(master=self, data=render_small(
                    data, layer, False, hidden[1])).zoom(2)
            else:
                image = tk.PhotoImage(master=self, data=render_attrs(data, layer)).zoom(16)
        self.edge.config(bg=HEX[hidden[0]] if hidden else BG)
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
        self.result = (shown(self.window()[-SIZE:]), *(self.hidden() or (0, NO_TEXT, "", "")),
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


class Preview(tk.Frame):
    """A small picture with view buttons under it. source returns its (attrs, text), or None."""

    def __init__(self, parent, app, source):
        super().__init__(parent, bg=BG)
        self.source, self.phase, self.timer = source, "paper", None
        self.view = tk.StringVar(value="paper")
        self.ghost, self.words = tk.BooleanVar(value=False), tk.BooleanVar(value=True)
        self.canvas = tk.Canvas(self, width=COLS * 8, height=ROWS * 8, highlightthickness=0,
                                bg="black")
        self.canvas.pack()
        self.picture = self.canvas.create_image(0, 0, anchor="nw")
        views = tk.Frame(self, bg=BG)
        views.pack(anchor="w", pady=(6, 0))
        self.hint = tk.StringVar()
        view_buttons(views, app, self.view, self.ghost, self.words, self.show, self.hint)
        tk.Label(self, textvariable=self.hint, bg=BG, fg=YELLOW, font=app.font, anchor="nw",
                 justify="left", wraplength=COLS * 8, height=3).pack(anchor="w", pady=6)
        self.bind("<Destroy>", self.stop_flash)

    def show(self):
        found, flashing = self.source(), self.view.get() == "flash"
        if flashing and not self.timer:
            self.timer = self.after(round(FLASH_SECONDS * 1000), self.flash)
        elif self.timer and not flashing:
            self.stop_flash()
        if not found:
            self.canvas.itemconfig(self.picture, image="")
            return
        attrs, text = found
        self.image = tk.PhotoImage(master=self, data=render_small(
            attrs, self.phase if flashing else self.view.get(), self.ghost.get(),
            text if self.words.get() else NO_TEXT))
        self.canvas.itemconfig(self.picture, image=self.image)

    def flash(self):
        self.timer = None
        self.phase = "ink" if self.phase == "paper" else "paper"
        self.show()

    def stop_flash(self, _event=None):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer, self.phase = None, "paper"


class MergeWindow(tk.Toplevel):
    """Collect .bin files, put them in order, and write them all to one tape."""

    def __init__(self, app):
        super().__init__(app.root, bg=BG, padx=12, pady=10)
        self.title("Merge pictures into a slideshow")
        self.resizable(False, False)
        self.transient(app.root)
        self.app, self.pictures = app, {}            # by table row
        self.dragged = None
        self.summary = tk.StringVar()
        self.table_font, style = app.font.copy(), ttk.Style(self)
        self.table_font.config(size=-13)
        style.configure("Tape.Treeview", font=self.table_font, rowheight=20)
        style.configure("Tape.Treeview.Heading", font=self.table_font)

        left = tk.Frame(self, bg=BG)
        left.grid(row=0, column=0, sticky="ns")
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

        self.preview = Preview(self, app, self.chosen)
        self.preview.grid(row=0, column=1, sticky="n", padx=(12, 0))

        tk.Label(self, textvariable=self.summary, bg=BG, fg=FG, font=app.font, anchor="w").grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=8)
        buttons = tk.Frame(self, bg=BG)
        buttons.grid(row=2, column=0, columnspan=2, sticky="ew")
        for text, command, colour, side in (
                ("Add files...", self.add, BUTTON, "left"), ("Remove", self.remove, BUTTON, "left"),
                ("Close", self.destroy, BUTTON, "right"), ("Create", self.create, BLUE, "right")):
            tk.Button(buttons, text=text, command=command, takefocus=0, width=11, pady=4, bg=colour,
                      fg="white", bd=0, font=app.font).pack(side=side, padx=3)

        self.table.bind("<<TreeviewSelect>>", lambda _e: self.preview.show())
        self.table.bind("<Button-1>", self.grab)
        self.table.bind("<B1-Motion>", self.drag)
        self.table.bind("<ButtonRelease-1>", self.drop)
        self.table.bind("<Delete>", lambda _e: self.remove())
        self.bind("<Escape>", lambda _e: self.destroy())
        for name, data in (("reelfull", REELFULL), ("chris", CHRIS)):
            self.insert(name, shown(data), *revealed(data), name, VERSION)
        self.table.selection_set(self.rows()[0])
        self.update_table()
        self.preview.show()
        self.grab_set()

    def insert(self, label, *picture):
        row = self.table.insert("", "end", values=(
            "", label, "%d %s" % (picture[1], NAMES[picture[1]])))
        self.pictures[row] = picture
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
        return demo_tap([self.pictures[row] for row in self.rows()], True)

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
        self.preview.show()

    def grab(self, event):
        self.dragged = self.table.identify_row(event.y) or None

    def drag(self, event):
        over = self.table.identify_row(event.y)
        if self.dragged and over and over != self.dragged:
            self.table.move(self.dragged, "", self.table.index(over))
            self.update_table()

    def drop(self, _event):
        self.dragged = None

    def chosen(self):
        row = self.table.selection()
        return (self.pictures[row[0]][0], self.pictures[row[0]][2]) if row else None

    def create(self):
        if not self.rows():
            return
        typed = filedialog.asksaveasfilename(
            parent=self, initialdir=self.app.folder, initialfile="slideshow",
            filetypes=[("Tapes", "*.tap *.tzx")])
        if not typed:
            return
        base = re.sub(ENDINGS, "", typed, flags=re.I)
        tape = self.tape()
        files = {base + ".tap": tape,
                 base + ".tzx": demo_tzx(tape, os.path.basename(base), len(self.rows()))}
        if self.app.write_set(files, self, asked=typed):
            self.summary.set(self.app.status.get())


# ---------------------------------------------------------------- export

ENDINGS = r"((\.b[0-7])?\.bin|\.gif|(\.(demo|fast|input|fchr|full))?\.(tap|tzx))$"


class ExportWindow(tk.Toplevel):
    """Choose what to make from the picture. The list shows each file's name, and a
    double-click changes it."""
    LAST = {"bin": False, "gif": True, "tap": False, "tzx": True, "demo": True, "fast": True,
            "loader": "auto", "pad": True, "pilot": "%.1f" % PILOT}

    def __init__(self, app):
        super().__init__(app.root, bg=BG, padx=14, pady=10)
        self.title("Export")
        self.resizable(False, False)
        self.transient(app.root)
        self.app, self.renamed, self.editor = app, {}, None
        self.overflows = app.main.overflows()
        self.text = text = {"bg": BG, "fg": FG, "font": app.font}
        self.folder = tk.StringVar(value=app.folder or os.getcwd())
        self.base = tk.StringVar(value=app.main.name or "untitled")
        self.on = {key: (tk.BooleanVar if isinstance(value, bool) else tk.StringVar)(value=value)
                   for key, value in app.export_choices.items()}

        self.preview = Preview(self, app, self.contents)
        self.preview.pack(side="right", anchor="n", padx=(14, 0))
        left = tk.Frame(self, bg=BG)
        left.pack(side="left", anchor="n")
        top = tk.Frame(left, bg=BG)
        top.pack(fill="x", pady=(0, 8))
        entry = dict(bg="#18181b", fg=FG, insertbackground=FG, relief="flat", font=app.font)
        for row, (label, var) in enumerate((("Out dir", self.folder), ("Base name", self.base))):
            tk.Label(top, text=label, anchor="w", **text).grid(row=row, column=0, sticky="w", pady=3)
            box = tk.Entry(top, textvariable=var, width=52, **entry)
            box.grid(row=row, column=1, sticky="ew", padx=8, ipady=3)
        self.name_box = box
        tk.Button(top, image=app.icons["load"], command=self.browse, takefocus=0, bg=BUTTON, bd=0,
                  width=app.icons.size + 14, height=app.icons.size + 8).grid(row=0, column=2)
        top.columnconfigure(1, weight=1)

        groups = tk.Frame(left, bg=BG)
        groups.pack(fill="x")
        image, tape, code = (self.group(groups, title, n) for n, title in enumerate(
            ("Image", "Tape", "Wrapper")))
        self.tick(image, "bin", ".bin", "Raw data (768)")
        self.tick(image, "gif", ".gif", "Animated GIF")
        self.tick(tape, "tap", ".tap", "")
        self.tick(tape, "tzx", ".tzx", "")
        row = tk.Frame(tape, bg=BG)
        row.pack(anchor="w", padx=(22, 0))
        self.spin = tk.Spinbox(
            row, from_=LEAST_PILOT, to=MOST_PILOT, increment=0.1, format="%.1f", width=4,
            textvariable=self.on["pilot"], buttonbackground=BUTTON, disabledbackground=BG,
            disabledforeground="#77777f", highlightthickness=0, **entry)
        self.spin.pack(side="left")
        tk.Label(row, text="pilot, seconds", **text).pack(side="left", padx=4)
        tk.Label(tape, text="Shorter Pilot Tones (faster LOAD)", bg=BG, fg=GREY,
                 font=app.font).pack(anchor="w", padx=(44, 0))
        self.pad = self.tick(tape, "pad", "NextPi0 pad (if <16K)", "", 22)
        self.tick(code, "fast", "Fast load", "Just the picture")
        row = tk.Frame(code, bg=BG)
        row.pack(anchor="w", padx=(22, 0))
        tk.Label(row, text="Fast loader:", **text).pack(side="left")
        active = "steg" if app.main.used() else "attr"
        self.loaders = [tk.Radiobutton(
            row, text=words, value=value, variable=self.on["loader"], command=self.pick_loader,
            takefocus=0, selectcolor=BG, activebackground=BG, activeforeground=FG,
            disabledforeground="#77777f", **text) for words, value in (
                ("auto (%s)" % active, "auto"), ("attr", "attr"), ("steg", "steg"))]
        for b in self.loaders:
            b.pack(side="left")
        self.tick(code, "demo", "Demo wrap", "Reelmouth, keys, & LISTing")

        self.heading = tk.Label(left, text="Files - double-click a name to change it", anchor="w",
                                **text)
        self.heading.pack(fill="x", pady=(10, 3))
        self.files = tk.Frame(left, bg="#18181b", padx=8, pady=6)
        self.files.pack(fill="x")
        buttons = tk.Frame(left, bg=BG)
        buttons.pack(fill="x", pady=(10, 0))
        self.make = tk.Button(buttons, text="Create", command=self.create, bg=BLUE)
        cancel = tk.Button(buttons, text="Cancel", command=self.destroy, bg=BUTTON)
        for b in (cancel, self.make):
            b.config(takefocus=0, width=11, pady=4, fg="white", bd=0, font=app.font,
                     disabledforeground="#77777f")
            b.pack(side="right", padx=(8, 0))
        self.warning = speccy(self, LOST, 2, 2)
        self.warned = tk.Label(buttons, bg=BG, bd=0)
        self.warned.pack(side="left")
        self.base.trace_add("write", lambda *_: self.show())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Return>", self.enter)
        self.pick_loader()
        self.name_box.focus_set()
        self.name_box.select_range(0, "end")
        self.grab_set()

    def group(self, parent, title, column):
        box = tk.LabelFrame(parent, text=title, padx=8, pady=6, bd=1, relief="solid", **self.text)
        box.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 0))
        parent.columnconfigure(column, weight=1)
        return box

    def tick(self, parent, key, label, note, indent=0):
        b = tk.Checkbutton(parent, text=label, variable=self.on[key], command=self.show, takefocus=0,
                           selectcolor=BG, activebackground=BG, activeforeground=FG,
                           disabledforeground="#77777f", anchor="w", **self.text)
        b.pack(anchor="w", padx=(indent, 0))
        if note:
            tk.Label(parent, text=note, bg=BG, fg="#9a9aa2", font=self.app.font).pack(
                anchor="w", padx=(22 + indent, 0))
        return b

    def pick_loader(self):
        """The preview's text shows whether this loader would print it."""
        self.preview.words.set(self.on["loader"].get() != "attr")
        self.show()

    def contents(self):
        """What the preview shows: the picture, without any text that won't fit."""
        attrs, _border, text, _name = self.app.picture()
        return attrs, trimmed(attrs, text) if self.loses() else text

    def loses(self):
        return self.overflows and any(end != ".gif" for end in self.wanted())

    def browse(self):
        folder = filedialog.askdirectory(parent=self, initialdir=self.folder.get())
        if folder:
            self.folder.set(folder)

    def wanted(self):
        """The ending of every file that is ticked, in order."""
        on = {key: var.get() for key, var in self.on.items()}
        return ([end for end in (".bin", ".gif") if on[end[1:]]]
                + [".%s.%s" % (code, tape) for code in ("fast", "demo") for tape in ("tap", "tzx")
                   if on[code] and on[tape]])

    def name_of(self, end):
        return self.renamed.get(end, self.base.get().strip() + end)

    def show(self):
        state = "normal" if self.on["tzx"].get() else "disabled"
        self.spin.config(state=state)
        self.pad.config(state=state)
        for b in self.loaders:
            b.config(state="normal" if self.on["fast"].get() else "disabled")
        for child in self.files.winfo_children():
            child.destroy()
        self.editor, look = None, dict(bg="#18181b", fg=FG, font=self.app.font, anchor="w")
        for end in self.wanted():
            row = tk.Label(self.files, text=self.name_of(end), **look)
            row.pack(fill="x")
            row.bind("<Double-Button-1>", lambda _e, r=row, e=end: self.edit(r, e))
        if any(end.startswith(".demo") for end in self.wanted()):
            tk.Label(self.files, text="INPUT.txt", **{**look, "fg": "#77777f"}).pack(fill="x")
        if not self.wanted():
            tk.Label(self.files, text="Nothing ticked", **{**look, "fg": "#77777f"}).pack(fill="x")
        loses = self.loses()
        self.make.config(state="normal" if self.wanted() else "disabled",
                         bg=RED if loses else BLUE)
        self.warned.config(image=self.warning if loses else "")
        self.preview.show()

    def edit(self, row, end):
        """Change one name, with the part before the ending highlighted."""
        self.finish()
        if not row.winfo_exists():                   # finishing the last one redrew the list
            row = self.files.winfo_children()[self.wanted().index(end)]
        name = self.name_of(end)
        box = tk.Entry(self.files, font=self.app.font, bg=BUTTON, fg=FG, insertbackground=FG,
                       relief="flat")
        box.insert(0, name)
        box.pack(fill="x", before=row)
        row.pack_forget()
        box.focus_set()
        box.select_range(0, len(name) - len(end) if name.endswith(end) else name.rindex("."))
        box.icursor("end")
        self.editor = box, end
        box.bind("<FocusOut>", lambda _e: self.finish())
        box.bind("<Escape>", lambda _e: self.finish(False) or "break")
        box.bind("<Return>", lambda _e: self.finish() or "break")

    def finish(self, keep=True):
        if not self.editor:
            return
        (box, end), self.editor = self.editor, None
        name, kind = box.get().strip(), end[end.rindex("."):]
        if keep and name:
            if not name.lower().endswith(kind):
                name += kind
            self.renamed.pop(end, None)
            if name != self.name_of(end):
                self.renamed[end] = name
        self.show()

    def enter(self, _event):
        if self.wanted():
            self.create()

    def pilot(self):
        try:
            seconds = float(self.on["pilot"].get().replace(",", "."))
        except ValueError:
            seconds = PILOT
        seconds = round(min(max(seconds, LEAST_PILOT), MOST_PILOT), 1)
        self.on["pilot"].set("%.1f" % seconds)
        return seconds

    def create(self):
        self.finish()
        app, ends, folder = self.app, self.wanted(), self.folder.get().strip()
        names = {end: self.name_of(end) for end in ends}
        bad = [n for n in names.values() if os.path.basename(n) != n or re.search(r'[\\/:*?"<>|]', n)
               or n.startswith(".")]
        if bad:
            return messagebox.showerror("zxattr", "This name won't work: %s" % bad[0], parent=self)
        if len({n.lower() for n in names.values()}) < len(names):
            return messagebox.showerror("zxattr", "Two of the files have the same name.", parent=self)
        if not os.path.isdir(folder):
            return messagebox.showerror("zxattr", "There is no folder called %s" % folder, parent=self)
        pilot, pad = self.pilot(), self.on["pad"].get()
        attrs, border, text, name = app.picture()
        name = name or clean_name(self.base.get())
        picture = attrs, border, text, name, VERSION
        fits = attrs, border, trimmed(attrs, text), name, VERSION
        try:
            made = {end: self.build(end, os.path.splitext(names[end])[0],
                                   picture if end == ".gif" else fits, pilot, pad,
                                   self.on["loader"].get())
                    for end in ends}
        except NoRoom as e:
            return messagebox.showerror("zxattr", "%s\n\nA .gif still works." % e, parent=self)
        files = {os.path.join(folder, names[end]): data for end, data in made.items()}
        if not app.write_set(files, self):
            return None
        app.export_choices = {key: var.get() for key, var in self.on.items()}
        if ".bin" in names:                          # so this counts as saving
            app.main.name, app.main.version = name, VERSION
            app.main.document.path = os.path.join(folder, names[".bin"])
            app.main.document.saved = bytes(attrs), border, fits[2], name
        self.destroy()
        app.refresh()

    @staticmethod
    def build(end, title, picture, pilot, pad, loader="auto"):
        """What goes in one file."""
        if end == ".bin":
            return hide(*picture)
        if end == ".gif":
            return make_gif(*picture)
        demo = end.startswith(".demo")
        title = re.sub(r"\.(demo|fast)$", "", title)
        tape = demo_tap([picture]) if demo else fast_tap(*picture, loader)
        if end.endswith(".tap"):
            return tape
        return demo_tzx(tape, title, 1, pilot, pad) if demo else make_tzx(tape, title, pilot, pad=pad)


# ---------------------------------------------------------------- LIST and PEEK

# The first part of KEYS.txt
HELP = """\
THE BUTTONS ALONG THE TOP

  NEW                          new picture
  OPEN #                       open a .bin, .tap or .tzx
  CAT                          browse a tape
  SAVE                         save to the same file. Shift-click or
                               right-click: choose a file
  SCREEN$                      export
  MERGE                        make a slideshow
  LIST                         this page
  PEEK                         what is in the steg

THE PROGRAM (zxattr.py)

Mouse, on the picture
  Left / right drag            draw with the L / R colour
  Ctrl + either                the same, with the other BRIGHT level
                               (with Keep on, toggles each square's own)
  Replace tool, left drag      R colour becomes L colour
  Replace tool, right drag     L colour becomes R colour
  Rectangle, Circle            drag out a box. Hold Shift to fill it, at any
                               time before you let go
  ... and Line                 what you drew is selected when you let go
  Fill tool                    fill a patch of one colour. If there is a
                               selection, click in it to fill all of it
  Eraser tool, drag            both layers to the border colour, and no text.
                               If there is a selection, only inside it
  ... double-click             erase the whole selection
  Text tool, left-click        put the caret there, then type
  Text tool, right-click       remove a character; drag for more
  Select tool, drag            select every square touched
  Select tool, click           select one square
  Select tool, Shift + click   select the connected patch of one colour
  ... Shift + double-click     the same, joining diagonally too
  ... Ctrl + any of those      add to the selection. Dragging from a square
                               that is already selected takes away instead

Mouse, elsewhere
  Point at a button            what it does, in yellow in the bottom line
  Rest on a tool               what Ctrl, Shift and so on do with it
  Name box                     the picture's name. Enter or Esc when done
  Left / right-click a colour  set the L / R colour and its brightness
  Left-click a border colour   set the border
  CLS                          empty the picture, after asking
  Drag on a clipboard          select, whichever tool is active. Ctrl and
                               Shift work there too
  Clipboard buttons, left      left       copy it to the main picture
                               both ways  swap it with the main picture
                               right      copy the main picture to it
                               X          empty it
  Clipboard buttons, right     pen nib    ink
                               page       paper
                               ghost      dots of the other layer
                               T          text on/off
                               #          grid on/off
                               lightning  flash
                               disk       save (.bin). Red: not saved yet
                               folder     load (.bin, .tap, .tzx)

Moving a selection, or something being pasted
  Arrow keys                   move it. While the ink layer is showing, that
                               is the ink and its text
  Ctrl + arrow keys            move the colours without the text
  Shift + arrow keys           move the text without the colours
  Click or Return              put it down
  With Shift                   put it down, leaving out the border colour and
                               squares with no text
  Right-click or Esc           cancel. What was lifted goes back

Drawing keys
  P / I                        paper / ink layer
  0 to 7                       L colour; again to swap bright and dim
  Shift + 0 to 7               R colour; again to swap bright and dim
  B                            Keep on/off (leave each square's own BRIGHT).
                               L and R then mark both bright and dim
  H                            ghost on/off (RUN FLASH has its own)
  Ctrl + T                     text on/off
  Ctrl + 0 to 7                border colour
  N  L  R  C  F  T             pencil, line, rectangle, circle, fill, text
  S  E  X                      select, eraser, replace

Typing, once the Text tool has a caret
  Letters, numbers and so on   type there. The drawing keys are off
  Alt + any of those           OVER 1: print over what is there. Alt + click
                               does the same in the Text window
  Arrow keys                   move the caret
  Home / End                   first / last column
  PgUp / PgDn                  top / bottom row
  Enter                        next row, under where you clicked
  Backspace / Del              clear the square before / this square. Ctrl + Z
                               takes off just the last character
  Esc                          stop typing, so that the drawing keys work

Editing and files
  Ctrl + A                     select everything
  Ctrl + C / X                 copy / cut the active layer
                               (both layers while it flashes)
  Ctrl + Shift + C / X         copy / cut both layers. Text goes with the ink
  Ctrl + V                     paste
  Del                          clear the selection to the border colour
  W                            swap ink and paper in the selection
  Ctrl + D                     copy the selection's colours to the other
                               layer, and show it
  PgUp                         move the selected paper up to the ink
  PgDn                         move the selected ink down to the paper
  Ctrl + Z / Y                 undo / redo
  Ctrl + N / O / S             new / open / save. If you have changed the
                               picture's name, save asks for a file
  Ctrl + Shift + S             save as
  Ctrl + E                     export

Display
  V                            RUN FLASH on/off
  F1                           this page
  F11                          full screen on/off; with V, picture only
  Esc                          cancel a paste or selection,
                               otherwise stop the flashing, then full screen

THE MERGE WINDOW

  Click a row                  show that picture
  Drag a row                   change the order
  Up / Down                    choose a row
  Del                          remove it
  Buttons by the picture       ink, paper, both flashing, ghost, text
  Esc                          close

THE EXPORT WINDOW

  Double-click a name          change it. Enter keeps it, Esc does not
  Enter                        create the files
  Buttons by the picture       ink, paper, both flashing, ghost, text
  Esc                          cancel

THE PEEK WINDOW

  Click, or arrow keys         mark the same place in the other box. With the
                               Text tool, the caret goes where it prints.
                               With the Select tool, those squares are
                               selected. The caret, or a selection, marks it
                               here
  Ctrl + A / C                 select everything / copy
  Esc                          close

THE TAPE BROWSER

  Up / Down                    choose a block
  Left / Right                 move one byte
  Page Up / Page Down          move back / forward 32 bytes
  Hex box, then Enter          go to that position
  Up and down buttons          one byte forward / back; hold to repeat
  Buttons by the picture       ink, paper, both flashing, and hidden text
  Esc                          cancel
"""


MOVES = ("Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next")


def read_only(box):
    """Let the cursor move, and things be selected and copied, but nothing changed."""
    def key(event):
        if event.keysym not in MOVES and not (
                event.state & 4 and event.keysym.lower() in ("a", "c", "insert")):
            return "break"
        if event.state & 4 and event.keysym.lower() == "a":
            box.tag_add("sel", "1.0", "end-1c")
            return "break"
        return None
    box.bind("<Key>", key)
    for change in ("<<Paste>>", "<<Cut>>", "<<PasteSelection>>", "<<Clear>>"):
        box.bind(change, lambda _e: "break")


class HelpWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root, bg=BG, padx=12, pady=10)
        self.title("Keys")
        self.fixed = font.nametofont("TkFixedFont").copy()
        self.fixed.config(size=-max(12, min(16, -app.font.cget("size") + 1)))
        box = tk.Text(self, width=80, height=36, font=self.fixed, bg=DARK, fg=FG, relief="flat",
                      padx=10, pady=8, wrap="none", insertwidth=0)
        bar = ttk.Scrollbar(self, command=box.yview)
        box.config(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        box.pack(side="left", fill="both", expand=True)
        box.tag_config("title", foreground=ACCENT)
        box.tag_config("heading", foreground="#7fb0ff")
        for line in HELP.splitlines(True):
            box.insert("end", line, () if line[:1] in " \n" else (
                "title" if line[:5].isupper() else "heading"))
        read_only(box)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<F1>", lambda _e: self.destroy())
        box.mark_set("insert", "1.0")
        box.focus_set()


class PeekWindow(tk.Toplevel):
    """What would go in the steg if the picture were saved now, and the same again in hex and
    binary. Choosing part of it in either box marks it in both."""

    def __init__(self, app):
        super().__init__(app.root, bg=BG, padx=12, pady=10)
        self.title("PEEK")
        self.resizable(False, False)
        self.app, self.shown, self.followed, self.selection, self.picking = app, None, None, None, False
        self.fixed = font.nametofont("TkFixedFont").copy()
        self.fixed.config(size=-max(13, -app.font.cget("size") + 2), weight="bold")
        # the longest string fits with a little to spare: rows of RANDOMIZEs, with a name and version
        look = dict(width=80, font=self.fixed, bg=DARK, fg=FG, relief="flat", padx=8, pady=6,
                    wrap="word", insertbackground=ACCENT, insertwidth=2)
        self.warning = speccy(self, LOST, 2, 2)
        self.lost = tk.Label(self, bg=BG, bd=0)
        self.words, self.hexes = tk.Text(self, height=14, **look), tk.Text(self, height=6, **look)
        for title, box in (("The steg: what, and how many bits", self.words),
                           ("The same in hex and binary", self.hexes)):
            tk.Label(self, text=title, bg=BG, fg=GREY, font=app.font).pack(anchor="w", pady=(4, 2))
            box.pack(fill="both", expand=True)
            for kind, colour in PEEK_COLOURS.items():
                box.tag_config(kind, foreground=colour)
            box.tag_config("same", background=ACCENT, foreground="black")
            box.tag_raise("sel")
            read_only(box)
            for event in ("<KeyRelease>", "<ButtonRelease-1>", "<B1-Motion>", "<Button-1>"):
                box.bind(event, lambda e, b=box: self.moved(e, b), add=True)
        self.lost.pack(anchor="w", pady=(8, 0))
        self.bind("<Escape>", lambda _e: self.destroy())
        self.follow()
        self.words.focus_set()

    def show(self):
        """Fill the boxes, if the picture has changed since last time."""
        attrs, border, text, name = picture = self.app.picture()
        if picture == self.shown:
            return
        self.shown = picture
        for box in (self.words, self.hexes):
            box.delete("1.0", "end")
        self.places, at, across = [], 0, 0          # each part: from, to, and the same in hexes
        for words, same, kind in peek(attrs, border, trimmed(attrs, text), name, VERSION):
            self.words.insert("end", words, kind or ())
            if same:
                self.hexes.insert("end", " " * bool(across) + same, kind)
                across += bool(across)
                self.places.append((at, at + len(words), across, across + len(same)))
                across += len(same)
            at += len(words)
        # each group of parts that prints something: their numbers in places, and the squares.
        # The flag, the border and the length come before the text
        self.groups = [(range(first + 3, last + 3), squares) for first, last, squares in printing(
            pack(trimmed(attrs, text)))] if len(self.places) > 3 else []
        for box in (self.words, self.hexes):
            box.mark_set("insert", "1.0")
        self.lost.config(image=self.warning if self.app.main.overflows() else "")

    def moved(self, event, box):
        # letting go of Alt, say, has not chosen anything
        if event.type != tk.EventType.KeyRelease or event.keysym in MOVES or event.keysym in "aA":
            self.after_idle(self.mark, box)

    def mark(self, box):
        """Find what is chosen in one box, and mark it in both. With the Text and Select tools,
        mark the squares that it prints on too, and the rest of what it takes to print there."""
        def offset(index):
            return len(box.get("1.0", index))
        chosen = box.tag_ranges("sel")
        first, last = map(offset, chosen) if chosen else (offset("insert"),) * 2
        found = set()
        for n, place in enumerate(self.places):
            # the space after a part in hex counts as the part
            start, end = (place[2], place[3] + 1) if box is self.hexes else place[:2]
            if start <= first < end or first < end and start < last:
                found.add(n)
        if self.app.typing() or self.app.selecting():
            groups = [(parts, squares) for parts, squares in self.groups if found & set(parts)]
            found.update(*(parts for parts, _ in groups))
            self.picking = True
            self.app.show_printed(set().union(*(squares for _, squares in groups)))
            self.picking = False
        self.light(found)

    def follow(self):
        """Keep up with the picture, and with the caret or the selection: mark what prints there."""
        self.show()
        squares = self.app.pointed()
        now, before = (self.shown, squares, self.app.printed), self.followed
        again = now == before and self.app.selection is self.selection
        self.followed, self.selection = now, self.app.selection
        if again or self.picking or not squares and not (before and before[1]):
            return
        for box in (self.words, self.hexes):
            box.tag_remove("sel", "1.0", "end")
        self.light(set().union(*(parts for parts, prints in self.groups if squares & prints)))

    def light(self, found):
        for box in (self.words, self.hexes):
            box.tag_remove("same", "1.0", "end")
        places = [self.places[n] for n in sorted(found)]
        for start, end, low, high in places:
            self.words.tag_add("same", "1.0+%dc" % start, "1.0+%dc" % end)
            self.hexes.tag_add("same", "1.0+%dc" % low, "1.0+%dc" % high)
        if places:
            self.words.see("1.0+%dc" % places[0][0])
            self.hexes.see("1.0+%dc" % places[0][2])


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


class Document:
    """Where a picture came from: its .bin, if there is one, and how it was when it was last
    the same as that. It goes with the picture when a clipboard is swapped."""

    def __init__(self, saved, path=None):
        self.saved, self.path = saved, path


class Screen:
    """A 32x24 picture on its own canvas: the main one, or a clipboard."""

    def __init__(self, parent, app, grid):
        self.app, self.grid = app, grid
        self.attrs, self.text = bytearray([FLASH]) * SIZE, list(NO_TEXT)
        self.border, self.name, self.version = 0, "", ""     # version is what last saved it
        self.document = Document(self.picture())
        self.shows = tk.StringVar(value="paper")     # "paper", "ink" or "flash"
        self.ghost = tk.BooleanVar(value=grid)
        self.words = tk.BooleanVar(value=True)       # show the text, and work on it
        # the main picture has a separate setting for View, so that starts out clean
        self.flash_ghost = tk.BooleanVar(value=False) if grid else self.ghost
        self.cell = self.left = self.top = 0
        self.drawn, self.looks = None, {}
        c = self.canvas = tk.Canvas(parent, highlightthickness=0, cursor="crosshair", bg="black")
        self.shown = c.create_image(0, 0, anchor="nw")       # every square, as one image
        self.image = None
        self.cross_at = None
        self.squared = tk.BooleanVar(value=False)    # a clipboard's grid
        self.lines = [c.create_line(0, 0, 0, 0, state="hidden", fill=GRID)
                      for _ in range(0 if grid else COLS + ROWS + 2)]
        self.cross = [c.create_line(0, 0, 0, 0, state="hidden", capstyle="projecting")
                      for _ in range(2 * (COLS + ROWS))]
        self.far = 0, 0              # the last pixel
        self.closing = None          # the colour of the line that closes the grid
        self.rubber = c.create_rectangle(0, 0, 0, 0, outline="white", state="hidden")
        self.outlined = None
        for button in (1, 3):
            c.bind("<Button-%d>" % button, lambda e: app.press(self, e))
            c.bind("<B%d-Motion>" % button, lambda e: app.move(self, e))
            c.bind("<ButtonRelease-%d>" % button, app.release)
        c.bind("<Double-Button-1>", lambda e: app.press(self, e, double=True))
        c.bind("<Shift-Double-Button-1>", lambda e: app.press(self, e, diagonal=True))
        c.bind("<Motion>", lambda e: app.hover(self, e))
        c.bind("<Leave>", lambda _e: self.show_cross(None))

    def picture(self):
        """What there is to save."""
        return bytes(self.attrs), self.border, tuple(self.text), self.name

    def unsaved(self):
        return self.picture() != self.document.saved

    def state(self):
        return (*self.picture(), self.version, self.document)

    def copy(self):
        """The same, but saving one of them won't make the other count as saved."""
        return (*self.picture(), self.version, Document(self.document.saved, self.document.path))

    def put(self, attrs, border, text, name, version="", document=None):
        """Undo puts the same document back, so it still knows where it was last saved."""
        self.attrs, self.border, self.text = bytearray(attrs), border, list(respaced(tuple(text)))
        self.name, self.version = name, version
        self.document = document or Document(self.picture())

    def used(self):
        """How many bytes the text takes."""
        return len(pack(tuple(self.text)))

    def overflows(self):
        return self.used() > room(self.attrs)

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
        self.cell, self.left, self.top, self.far = cell, left, top, (w - 1, h - 1)
        self.canvas.coords(self.shown, left, top)
        ends = [(x, 0, x, ROWS) for x in range(COLS + 1)] + [(0, y, COLS, y) for y in range(ROWS + 1)]
        for item, (x0, y0, x1, y1) in zip(self.lines, ends):
            self.canvas.coords(item, left + min(x0 * cell, w - 1), top + min(y0 * cell, h - 1),
                               left + x1 * cell, top + y1 * cell)
        self.looks.clear()
        self.drawn = self.image = None
        self.show_cross(None)

    def draw(self, attrs, text, phase):
        flashing = self.shows.get() == "flash"
        layer = phase if flashing else self.shows.get()
        ghost = (self.flash_ghost if flashing else self.ghost).get()
        if not self.words.get():
            text = NO_TEXT
        text = respaced(tuple(text))
        # the grid needs one more line on the right and at the bottom. It can't be left out of the
        # image while it flashes, so it hides in the border
        closing = HEX[self.border] if flashing else GRID
        wanted = (bytes(attrs), text, layer, ghost, flashing, closing)
        if wanted == self.drawn:
            return
        self.drawn = wanted
        other, changed, seen = "ink" if layer == "paper" else "paper", [], {}
        for i, (attr, code) in enumerate(zip(attrs, text)):
            look = seen.get((attr, code))
            if look is None:
                main = HEX[layer_colour(attr, layer)]
                edge = GRID if self.grid and not flashing else main
                dot = HEX[layer_colour(attr, other)] if ghost else ""
                if dot == main or code:
                    dot = ""
                letter = self.letter(attr, code, layer, other, edge != main) if code else None
                look = seen[attr, code] = main, edge, dot, letter
            if self.looks.get(i) != look:
                self.looks[i] = look
                changed.append(i)
        if self.grid and closing != self.closing:
            changed = range(SIZE)
        self.closing = closing
        if changed:
            self.render(changed)

    def render(self, changed):
        """Bring the image up to date: only a box round the squares that have changed."""
        size, tiles = self.cell, self.app.tiles
        across, down = [i % COLS for i in changed], [i // COLS for i in changed]
        x0, x1, y0, y1 = (0, COLS - 1, 0, ROWS - 1) if not self.image else (
            min(across), max(across), min(down), max(down))
        last_x, last_y = self.grid and x1 == COLS - 1, self.grid and y1 == ROWS - 1      # the grid's
        rows = []
        for y in range(y0, y1 + 1):
            squares = []
            for x in range(x0, x1 + 1):
                key = self.looks[y * COLS + x], size
                square = tiles.get(key)
                if square is None:
                    square = tiles[key] = tile(*key)
                squares.append(square)
            if last_x:
                squares.append([RGB[self.closing]] * size)
            rows += map(b"".join, zip(*squares))
        if last_y:
            rows.append(RGB[self.closing] * (len(rows[0]) // 3))
        data = b"P6 %d %d 255\n" % (len(rows[0]) // 3, len(rows)) + b"".join(rows)
        if self.image:
            self.canvas.tk.call(self.image, "put", data, "-format", "ppm", "-to", x0 * size, y0 * size)
        else:
            self.image = tk.PhotoImage(master=self.canvas, data=data)
            self.canvas.itemconfig(self.shown, image=self.image)
        if len(tiles) > 4000:
            tiles.clear()

    def letter(self, attr, code, layer, other, inset):
        """What Glyphs needs for a square's character, or None if it can't be seen."""
        back, fore = (tuple(rgb(layer_colour(attr, which))) for which in (layer, other))
        if attr & 7 == attr >> 3 & 7 or code == 32:  # solid, or a keyword's space: grey
            if self.shows.get() == "flash":
                return None
            fore = (112, 112, 120) if sum(back) < 300 else (150, 150, 158)
            code = SPACE_MARK if code == 32 else code
        return code, max(1, self.cell - inset), fore, back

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
        if not (self.shows.get() != "flash" and at and 0 <= at[0] < COLS and 0 <= at[1] < ROWS):
            at = None
        if at is None and self.cross_at is None:
            return
        self.cross_at = at
        if at is None:
            for item in self.cross:
                self.canvas.itemconfig(item, state="hidden")
            return
        (far_x, far_y), outside, c = self.far, HEX[self.border], self.cell

        def seen(x, y):
            inside = 0 <= x < COLS and 0 <= y < ROWS
            return self.looks[y * COLS + x][0] if inside else outside
        pieces = [(x, y, x, y + 1, seen(x - 1, y), seen(x, y))
                  for x in (at[0], at[0] + 1) for y in range(ROWS)]
        pieces += [(x, y, x + 1, y, seen(x, y - 1), seen(x, y))
                   for y in (at[1], at[1] + 1) for x in range(COLS)]
        for item, (x0, y0, x1, y1, a, b) in zip(self.cross, pieces):
            colour, thickness = cross_look(a, b)
            self.canvas.coords(item, min(self.left + x0 * c, far_x), min(self.top + y0 * c, far_y),
                               min(self.left + x1 * c, far_x), min(self.top + y1 * c, far_y))
            # a clipboard's squares are too small for thick ones
            self.canvas.itemconfig(item, fill=colour, state="normal", width=1 if (
                thickness == 1 or not self.grid) else max(thickness, c * thickness // 20))


class Popup:
    """A small window that appears beside the mouse when it rests on a widget."""
    WAIT = 500

    def __init__(self, widget, title, lines, face):
        self.widget, self.title, self.lines, self.face = widget, title, lines, face
        self.job = self.window = None
        widget.bind("<Enter>", self.wait, add=True)
        for event in ("<Leave>", "<ButtonPress>", "<Destroy>"):
            widget.bind(event, self.hide, add=True)

    def wait(self, _event):
        self.hide()
        self.job = self.widget.after(self.WAIT, self.show)

    def hide(self, _event=None):
        if self.job:
            self.widget.after_cancel(self.job)
        if self.window:
            self.window.destroy()
        self.job = self.window = None

    def show(self):
        self.job = None
        window = self.window = tk.Toplevel(self.widget, bg=GREY)
        window.withdraw()
        window.overrideredirect(True)
        inside = tk.Frame(window, bg=DARK, padx=8, pady=5)
        inside.pack(padx=1, pady=1)
        look = dict(bg=DARK, font=self.face, anchor="w", padx=0, pady=0, bd=0)
        tk.Label(inside, text=self.title, fg=YELLOW, **look).pack(anchor="w")
        for line in self.lines:
            tk.Label(inside, text=" - ".join(line), fg=FG, **look).pack(anchor="w")
        window.update_idletasks()
        x, y = window.winfo_pointerxy()
        below = y + 20 + window.winfo_reqheight() <= window.winfo_screenheight()
        window.geometry("+%d+%d" % (x + 14, y + 20 if below else y - 10 - window.winfo_reqheight()))
        window.deiconify()
        window.lift()


def choose(root, question, answers):
    """Ask something in a small window. Returns which answer was picked, or 0 if it is closed.
    The first is the default."""
    window, picked = tk.Toplevel(root, bg=BG, padx=24, pady=16), [0]
    window.title("zxattr")
    window.resizable(False, False)
    window.transient(root)
    look = font.nametofont("TkDefaultFont")

    def pick(n):
        picked[0] = n
        window.destroy()
    tk.Label(window, text=question, bg=BG, fg=FG, font=look).pack(pady=(4, 16))
    row = tk.Frame(window, bg=BG)
    row.pack()
    buttons = [tk.Button(row, text=words, command=lambda n=n: pick(n), width=11, pady=4, fg="white",
                         bg=BUTTON if n else BLUE, font=look, bd=0, activebackground="#4a4a54",
                         highlightbackground=BG,
                         activeforeground="white", default="normal" if n else "active")
               for n, words in enumerate(answers)]
    for n, b in enumerate(buttons):
        b.pack(side="left", padx=6)
        b.bind("<Return>", lambda _e, n=n: pick(n))
        for key, step in (("Left", -1), ("Right", 1)):
            b.bind("<%s>" % key, lambda _e, to=(n + step) % len(buttons): buttons[to].focus_set())
    window.bind("<Escape>", lambda _e: pick(0))
    window.update_idletasks()
    window.geometry("+%d+%d" % (root.winfo_rootx() + (root.winfo_width() - window.winfo_reqwidth()) // 2,
                                root.winfo_rooty() + (root.winfo_height() - window.winfo_reqheight()) // 3))
    buttons[0].focus_set()
    window.grab_set()
    root.wait_window(window)
    return picked[0]


class App:
    BASE_W, BASE_H = 1240, 730      # starting window at 96 dpi
    MIN_FONT, MAX_FONT = 7, 40      # panel text height in pixels
    MIN_CELL = 10

    def __init__(self, root):
        self.root = root
        self.folder = None
        self.undo_stack, self.redo_stack = [], []
        self.drag = None             # a drawing stroke in progress, see press()
        self.clicked = None          # how things were before the last one
        self.phase, self.timer = "paper", None
        self.band = None             # a selection drag in progress, see press()
        self.selection = None        # screen, frozenset of cells
        self.clip = None
        self.floating = None         # the Piece being placed
        self.export_choices = dict(ExportWindow.LAST)

        self.layer = tk.StringVar(value="paper")
        self.colours = {1: 7, 3: 0}  # mouse button: palette index, 8-15 are BRIGHT
        self.keep = tk.BooleanVar(value=False)       # leave each cell's own BRIGHT alone
        self.caret, self.margin = None, 0            # where typing goes, and ENTER's column
        self.palette_glyphs, self.palette = Glyphs(root), None
        self.tiles = {}              # squares already drawn: see Screen.render()
        self.tool = tk.StringVar(value="Pencil")
        self.status, self.title = tk.StringVar(), tk.StringVar()     # title: the name box
        self.renaming = None         # how things were before the name box was used
        self.printed = None          # caret, picture, and the squares that PEEK has chosen
        self.shape = self.drawn = None               # the squares of a line, rectangle or circle
        self.border_area = 0, 0      # the size of the main canvas
        self.flashes = None

        self.font = font.Font(family=font.nametofont("TkDefaultFont").actual("family"), size=-12)
        self.palette_font = self.font.copy()
        self.icons, self.small_icons = IconSet(root), IconSet(root)
        self.icons.resize(15)
        self.labels, self.top_labels = LabelSet(root), LabelSet(root)
        self.fullscreen, self.resize_job = False, None
        self.stale = False           # did a resize draw the pictures and nothing else?
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.build_screens()
        self.build_menu()
        self.build_top()
        self.build_panel()
        self.panel.pack(side="left", fill="y", before=self.side)
        self.top.pack(side="top", fill="x", before=self.panel)
        self.fit_window()
        root.bind("<Key>", self.on_key)
        for key in ("Shift_L", "Shift_R"):
            root.bind("<KeyPress-%s>" % key, lambda _e: self.shift_changed(1))
            root.bind("<KeyRelease-%s>" % key, lambda _e: self.shift_changed(0))
        root.bind("<Configure>", self.on_resize)
        self.refresh()

    @property
    def border(self):
        return self.main.border

    @border.setter
    def border(self, colour):
        self.main.border = colour

    # ---- building the window

    def build_menu(self):
        bar = tk.Menu(self.root)
        file = tk.Menu(bar, tearoff=0)
        file.add_command(label="New", accelerator="Ctrl+N", command=self.new)
        file.add_command(label="Open .bin, .tap or .tzx...", accelerator="Ctrl+O", command=self.open)
        file.add_command(label="Browse tape...", command=lambda: self.open(True))
        file.add_separator()
        file.add_command(label="Save", accelerator="Ctrl+S", command=self.save)
        file.add_command(label="Save as...", accelerator="Ctrl+Shift+S",
                         command=lambda: self.save(True))
        file.add_command(label="Export...", accelerator="Ctrl+E", command=self.export)
        file.add_separator()
        file.add_command(label="Exit", command=self.quit)
        edit = tk.Menu(bar, tearoff=0)
        edit.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo)
        edit.add_command(label="Redo", accelerator="Ctrl+Y", command=self.redo)
        edit.add_separator()
        edit.add_command(label="Cut", accelerator="Ctrl+X", command=self.cut)
        edit.add_command(label="Copy", accelerator="Ctrl+C", command=self.copy)
        edit.add_command(label="Cut everything", accelerator="Ctrl+Shift+X",
                         command=lambda: self.cut(True))
        edit.add_command(label="Copy everything", accelerator="Ctrl+Shift+C",
                         command=lambda: self.copy(True))
        edit.add_command(label="Paste", accelerator="Ctrl+V", command=self.paste)
        edit.add_command(label="Delete", accelerator="Del", command=self.delete)
        edit.add_separator()
        edit.add_command(label="Select all", accelerator="Ctrl+A", command=self.select_all)
        edit.add_command(label="Swap ink and paper", accelerator="W", command=self.swap)
        edit.add_command(label="Duplicate to the other layer", accelerator="Ctrl+D",
                         command=self.duplicate)
        edit.add_command(label="Move paper up to ink", accelerator="PgUp",
                         command=lambda: self.promote("paper", "ink"))
        edit.add_command(label="Move ink down to paper", accelerator="PgDn",
                         command=lambda: self.promote("ink", "paper"))
        edit.add_separator()
        edit.add_command(label="Clear picture...", command=self.clear)
        bar.add_cascade(label="File", menu=file)
        bar.add_cascade(label="Edit", menu=edit)
        tools = tk.Menu(bar, tearoff=0)
        tools.add_command(label="Merge...", command=self.merge)
        tools.add_command(label="Peek at the steg...", command=self.peek)
        bar.add_cascade(label="Tools", menu=tools)
        helps = tk.Menu(bar, tearoff=0)
        helps.add_command(label="Keys...", accelerator="F1", command=self.help)
        bar.add_cascade(label="Help", menu=helps)
        self.menu = bar
        self.root.config(menu=bar)

    def build_top(self):
        """The row of buttons over the tools and the main screen."""
        self.shifted = False         # was Shift down for a click on SAVE?
        self.top = tk.Frame(self.root, bg=BG)
        self.row = tk.Frame(self.top, bg=BG)
        for item in (
                ("NEW", self.new, "New picture"), ("OPEN #", self.open, "Open a .bin, .tap or .tzx"),
                ("CAT", lambda: self.open(True), "Browse a tape"), None,
                ("SAVE", lambda: self.save(self.shifted), "Save. Shift-click or right-click: save as"),
                ("SCREEN$", self.export, "Export"),
                ("MERGE", self.merge, "Merge pictures into a slideshow"), None,
                ("LIST", self.help, "The keys (F1)"), ("PEEK", self.peek, "What is in the steg")):
            if not item:
                tk.Frame(self.row, bg="#55555e")
                continue
            words, command, tip = item
            b = tk.Button(self.row, image=self.top_labels.get(words), command=command, takefocus=0,
                          bg=BUTTON, bd=0, padx=0, pady=0, highlightthickness=1,
                          activebackground="#4a4a54")
            self.explain(b, tip)
            if words == "SAVE":
                b.bind("<ButtonPress-1>", lambda e: setattr(self, "shifted", bool(e.state & 1)))
                b.bind("<ButtonRelease-3>", lambda _e: self.save(True))

    def place_top(self, room):
        """[ NEW ] [ OPEN # ] [ CAT ] | [ SAVE ] ... with every space as wide as a character."""
        for scale in range(self.top_scale, 0, -1):
            self.top_labels.resize(scale)
            space, high, x, places = 8 * scale, 22 * scale + 2, 0, []
            for child in self.row.winfo_children():
                label = child.winfo_class() == "Button" and self.top_labels.named(child.cget("image"))
                wide = label.width() + 2 * space + 2 if label else 2 * scale
                places.append((child, x, wide))
                x += wide + space
            if x - space <= room:
                break
        for child, at, wide in places:
            child.place(x=at, y=0, width=wide, height=high)
        self.row.place(x=12, y=(self.top_height - high) // 2, width=x - space, height=high)

    def build_panel(self):
        panel = self.panel = tk.Frame(self.root, bg=BG, padx=12, pady=8)

        def heading(text):
            row = tk.Frame(panel, bg=BG)
            row.pack(fill="x", pady=(8, 2))
            tk.Label(row, text=text, bg=BG, fg="#9a9aa2", font=self.font).pack(side="left")
            return row

        def radios(var, options, command, look):
            """Two columns. look(words, icon) gives what is different about each button."""
            box, made = tk.Frame(panel, bg=BG), []
            box.pack(fill="x")
            for n, (words, value, icon) in enumerate(options):
                made.append(tk.Radiobutton(
                    box, value=value, variable=var, command=command, indicatoron=False, takefocus=0,
                    bg=BUTTON, fg=FG, selectcolor=BLUE, activebackground="#4a4a54",
                    activeforeground=FG, bd=0, padx=8, pady=4, **look(words, icon)))
                made[n].grid(row=n // 2, column=n % 2, sticky="nsew", padx=1, pady=1)
            for column in (0, 1):
                box.columnconfigure(column, weight=1, uniform="buttons")
            return made

        def tick(text, var, tip, icon=None, parent=panel):
            b = tk.Checkbutton(parent, text=text, variable=var, command=self.refresh, takefocus=0,
                               bg=BG, fg=FG, selectcolor=BG, font=self.font, activebackground=BG,
                               activeforeground=FG, anchor="w")
            if icon:
                b.config(image=self.icons[icon], compound="left", text=" " + text)
            self.explain(b, tip)
            return b

        def box(parent, index, row, column, height=1):
            b = tk.Label(parent, width=5, height=height, bg=HEX[index], font=self.font,
                         fg="white" if index & 7 < 4 else "black",
                         highlightthickness=3, highlightbackground=BG)
            b.grid(row=row, column=column)
            return b

        heading("LAYER")
        for b, tip in zip(radios(
                self.layer, (("PAPER", "paper", "paper"), ("INK", "ink", "ink")), self.show_layer,
                lambda words, icon: dict(image=self.labels.get(words, icon))), (
                "Draw on the paper layer (P)", "Draw on the ink layer (I)")):
            self.explain(b, tip)
        row = tk.Frame(panel, bg=BG)
        row.pack(fill="x")
        tick("Ghost layer (H)", self.main.ghost, "Show Hidden: dots of the other layer (H)", "ghost",
             row).pack(side="left")
        tick("Text (Ctrl+T)", self.main.words, "Show Text, and work on it (Ctrl+T)", "text",
             row).pack(side="right")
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
                self.explain(b, "%s%s: left-click for L, right-click for R" % (
                    "Bright " * (index > 7), NAMES[i] if index > 7 else NAMES[i].capitalize()))
                b.bind("<Button-1>", lambda _e, c=index: self.pick_colour(1, c))
                b.bind("<Button-3>", lambda _e, c=index: self.pick_colour(3, c))
        tick("Keep each cell's own BRIGHT (B)", self.keep,
             "Drawing doesn't change how bright a square is, except with Ctrl (B)").pack(fill="x")
        heading("TOOL")
        made = radios(self.tool, [("%s (%s)" % (t, k.upper()), t, icon) for t, k, icon in TOOLS],
                      self.tool_changed, lambda words, icon: dict(
                          text=" " + words, image=self.icons[icon], compound="left", anchor="w",
                          font=self.font))
        for b, (tool, key, _icon) in zip(made, TOOLS):
            name, *lines = TOOL_KEYS[tool]
            self.explain(b, "%s (%s)" % (name, key.upper()))
            Popup(b, name, lines, self.font)
        cls = self.cls_button = tk.Button(heading("BORDER / CLS"), image=self.labels.get("CLS", "clear"),
                        command=self.clear, takefocus=0, bg=BUTTON, bd=0, padx=6,
                        activebackground="#4a4a54")
        cls.pack(side="right")
        self.explain(cls, "Empty the picture, after asking")
        grid = tk.Frame(panel, bg=BG)
        grid.pack()
        self.border_boxes = []
        for i in range(8):
            b = box(grid, i, i // 4, i % 4)
            b.config(text=str(i))
            b.bind("<Button-1>", lambda _e, c=i: self.pick_border(c))
            self.explain(b, "%s border (Ctrl+%d)" % (NAMES[i].capitalize(), i))
            self.border_boxes.append(b)
        row = tk.Frame(panel, bg=BG)
        row.pack(fill="x", pady=(14, 0))
        # with no picture, its width would be in letters when fit_window() measures it
        self.view_button = tk.Button(row, command=self.toggle_view, takefocus=0, bg=BLUE, bd=0,
                                     image=self.labels.get("RUN FLASH", "flash"))
        self.view_button.pack(side="left", fill="x", expand=True)
        self.explain(self.view_button, "See it flash, as it will on a Spectrum (V)")
        tick("Ghost", self.main.flash_ghost, "Show Hidden while it flashes too (H)", "ghost", row).pack(
            side="left", padx=(8, 0))

    def build_screens(self):
        self.side = tk.Frame(self.root, bg=BG)
        self.side.pack(side="left", fill="both", expand=True)
        self.status_bar = tk.Frame(self.side, bg=BG)
        self.status_bar.pack(side="bottom", fill="x")
        look = dict(bg=BG, fg=FG, anchor="w", pady=4, font=self.font)
        self.status_label = tk.Label(self.status_bar, textvariable=self.status, padx=8, **look)
        self.status_label.pack(side="left")
        # where the mouse is goes over the top of that, in columns so that it stays still
        self.where = tk.Frame(self.status_bar, bg=BG)
        self.places = [tk.Label(self.where, padx=0, **look) for _ in range(6)]
        for n, label in enumerate(self.places):
            label.grid(row=0, column=n, sticky="w", padx=(8 if n == 0 else 0, 0))
        self.kind, self.was = "message", ""          # of what is in the status bar, and before it
        self.status.trace_add("write", self.show_status)
        self.area = tk.Frame(self.side, bg=BG)       # arrange() positions what's in here
        self.area.pack(fill="both", expand=True)
        self.area.bind("<Configure>", self.area_changed)
        self.edges = [tk.Frame(self.area) for _ in range(3)]         # behind the clipboards
        self.main = Screen(self.area, self, grid=True)
        self.clips = [Screen(self.area, self, grid=False) for _ in range(3)]
        self.clip_buttons = [self.build_clip_buttons(n, s) for n, s in enumerate(self.clips, 1)]
        self.clip_moves = [self.build_clip_moves(n, s) for n, s in enumerate(self.clips, 1)]
        self.clip_font = self.font.copy()
        self.clip_lines = [self.build_clip_line(n, s) for n, s in enumerate(self.clips, 1)]
        self.build_strip()

    def explain(self, widget, words):
        """Show some words in the status bar while the mouse is over a widget, in yellow. Then put
        back what was there, unless something else has been said since."""
        def enter(_event):
            if self.kind != "tip":
                self.was = self.status.get() if self.kind == "message" else ""
            self.say(words, "tip")

        def leave(_event):
            if self.kind == "tip":
                self.status.set(self.was)
        widget.bind("<Enter>", enter)
        widget.bind("<Leave>", leave)

    def say(self, words, kind):
        self.next_kind = kind
        self.status.set(words)
        self.next_kind = "message"

    next_kind = "message"            # anything that just sets the status is a message

    def show_status(self, *_):
        self.kind = self.next_kind
        self.status_label.config(fg=YELLOW if self.kind == "tip" else FG)
        if self.kind == "place":
            self.where.place(x=0, y=0, relwidth=1, relheight=1)
        else:
            self.where.place_forget()

    def show_place(self, x, y, attr):
        """Which square the mouse is on, and what is there."""
        ink, paper, bright = NAMES[attr & 7], NAMES[attr >> 3 & 7], bool(attr & BRIGHT)
        for label, words in zip(self.places, (
                "row %d" % y, "col %d" % x, "ink " + ink, "paper " + paper, "bright %d" % bright,
                "attr %d" % attr)):
            label.config(text=words)
        self.say("row %d, col %d   ink %s   paper %s   bright %d   attr %d" % (
            y, x, ink, paper, bright, attr), "place")

    def build_strip(self):
        """Over the border: the picture's name at the top left, a warning beside it, how many
        squares are plotted at the bottom left, and how full the steg is at the bottom right."""
        self.strip = tk.Frame(self.area, bg=BG, padx=6, pady=3)
        self.plots = tk.Frame(self.area, bg=BG, padx=6, pady=3)
        self.full = tk.Frame(self.area, bg=BG, padx=6, pady=3)
        look = dict(bg=BG, fg=FG, font=self.font)

        def label(words, parent=self.full, **more):
            made = tk.Label(parent, text=words, **{**look, "padx": 0, "pady": 0, "bd": 0, **more})
            made.pack(side="left", padx=(0, 5))
            return made
        label("Name:", self.strip)
        self.name_box = tk.Entry(
            self.strip, textvariable=self.title, width=NAME_LIMIT, bg=DARK, fg=FG, font=self.font,
            insertbackground=FG, relief="flat", highlightthickness=0, bd=2, validate="key",
            validatecommand=(self.root.register(
                lambda new: new.lstrip() == new and clean_name(new) == new.rstrip()
                and len(new) <= NAME_LIMIT), "%P"))
        self.name_box.pack(side="left", padx=(0, 5))
        self.name_box.bind("<FocusIn>", lambda _e: self.start_name())
        self.name_box.bind("<FocusOut>", lambda _e: self.finish_name())
        self.title.trace_add("write", lambda *_: self.typed_name())
        self.explain(self.name_box, "The name to steg, and the default file name. "
                                    "Red: there is no room to steg it")
        self.signed = label("[+ver]", self.strip)
        self.explain(self.signed, "zxattr's version goes in the steg too. Red: there is no room for it")
        self.lost = [speccy(self.root, LOST, across, 2) for across in (1, 2)]
        self.lost_label = tk.Label(self.area, bg=BG, bd=0)

        def pair(parent):
            """A box with two numbers in it."""
            both = tk.Frame(parent, bg=DARK)
            both.pack(side="left", padx=(0, 5))
            first = label("", both, bg=DARK, padx=4)
            label("|", both, bg=DARK, fg=GREY)
            return first, label("", both, bg=DARK, padx=4)
        label("Steg: Used")
        self.used_label = label("", bg=DARK, padx=4)
        label("Available")
        self.signed_label, self.free_label = pair(self.full)
        label("Slack")
        self.slack_label = label("", bg=DARK, padx=4)
        label("Plotted", self.plots)
        self.plotted_label = label("", self.plots, bg=DARK, padx=4)
        label("Available", self.plots)
        self.safe_label, self.most_label = pair(self.plots)
        self.explain(self.used_label, "How many bytes the text takes")
        self.explain(self.signed_label, "Room for text, if the name and version are to go in the steg too")
        self.explain(self.free_label, "The most text there is room for, without the name and version")
        self.explain(self.slack_label, "Solid squares left over, too few to hold another byte")
        self.explain(self.plotted_label, "How many squares have different ink and paper")
        self.explain(self.safe_label, "The most you can plot without losing the name or version, "
                                      "if they still fit")
        self.explain(self.most_label, "The most you can plot without losing any text, if the name "
                                      "and version can go")

    def build_clip_line(self, number, screen):
        """What goes under a clipboard: its name and version, and its steg."""
        line = tk.Frame(self.area, bg=BG)
        look = dict(bg=BG, fg=FG, font=self.clip_font, bd=0, padx=0, pady=0)
        count = tk.Label(line, **look)
        count.pack(side="right")
        self.explain(count, "Clipboard %d: bytes of text used / free + spare squares" % number)
        name = tk.Label(line, **look)
        name.pack(side="left", fill="x", expand=True)
        return line, name, count

    def clip_button(self, number, icon, command, tip):
        b = tk.Label(self.area, image=self.small_icons[icon], bg=BUTTON)
        b.bind("<Button-1>", lambda _e: command())
        self.explain(b, "Clipboard %d: %s" % (number, tip))
        return b

    def build_clip_moves(self, number, screen):
        """The buttons on its left, between it and the main picture."""
        return [self.clip_button(number, *button) for button in (
            ("left", lambda: self.take(number, screen), "COPY TO MAIN"),
            ("swap", lambda: self.trade(screen), "SWAP WITH MAIN"),
            ("right", lambda: self.give(number, screen), "COPY FROM MAIN"),
            ("remove", lambda: self.empty(number, screen), "EMPTY"))]

    def build_clip_buttons(self, number, screen):
        def show(mode):
            self.settle()
            screen.shows.set(mode)
            self.run_flash()
            self.refresh()

        def flip(setting):
            self.settle()
            setting.set(not setting.get())
            self.refresh()

        buttons = {}
        for key, icon, command, tip in (
                ("I", "ink", lambda: show("ink"), "Show Ink, and work on it"),
                ("P", "paper", lambda: show("paper"), "Show Paper, and work on it"),
                ("G", "ghost", lambda: flip(screen.ghost), "Show Hidden: dots of the other layer"),
                ("T", "text", lambda: flip(screen.words), "Show Text, and work on it"),
                ("#", "grid", lambda: flip(screen.squared), "Show Grid"),
                ("F", "flash", lambda: show("flash"), "FLASH, and work on both layers"),
                ("S", "save", lambda: self.save_clip(number, screen), "SAVE as .bin"),
                ("L", "load", lambda: self.load_clip(number, screen), "LOAD a .bin, .tap or .tzx")):
            buttons[key] = self.clip_button(number, icon, command, tip)
        return buttons

    # ---- sizing

    def fit_window(self):
        """Measure the panel at two text sizes, so any size can be predicted."""
        for label, widest in ((self.used_label, 888), (self.signed_label, 88), (self.free_label, 88),
                              (self.slack_label, 8), (self.plotted_label, 888), (self.safe_label, 888),
                              (self.most_label, 888)):
            label.config(text=widest)

        def measure(size):
            self.set_text_size(size)
            self.root.update_idletasks()
            return (self.panel.winfo_reqwidth(), self.panel.winfo_reqheight() + self.top_height,
                    self.plots.winfo_reqwidth() + self.full.winfo_reqwidth() + 20)
        small, large = measure(10), measure(20)
        self.panel_fit = [((b - a) / 10, a - (b - a)) for a, b in zip(small, large)]
        dpi = self.root.winfo_fpixels("1i") / 96 if sys.platform == "win32" else 1
        w = min(self.BASE_W * dpi, self.root.winfo_screenwidth() * 0.9)
        h = min(self.BASE_H * dpi, self.root.winfo_screenheight() * 0.85)
        # an explicit size stops the window chasing the panel as its text changes
        self.root.geometry("%dx%d" % (w, h))
        need_w, need_h, lines = (slope * self.MIN_FONT + base for slope, base in self.panel_fit)
        c = self.MIN_CELL
        self.root.minsize(round(need_w + max((COLS + 2) * c, lines) + self.clip_sizes(c)[-1]),
                          round(need_h + 8))
        self.scale_panel(w, h)

    def scale_panel(self, w, h):
        """Largest text that fits the height and keeps the panel under a quarter of the width."""
        (sw, bw), (sh, bh), _ = self.panel_fit
        size = int(min((w * 0.24 - bw) / sw, (h - bh - 4) / sh))
        size = min(max(size, self.MIN_FONT), self.MAX_FONT)
        if self.font.cget("size") == -size:
            return
        self.set_text_size(size)
        self.root.update_idletasks()                 # the prediction can be a little out
        while self.panel.winfo_reqheight() + self.top_height > h and size > self.MIN_FONT:
            size -= 1
            self.set_text_size(size)
            self.root.update_idletasks()

    def set_text_size(self, size):
        self.font.config(size=-size)
        self.strip_height = self.font.metrics("linespace") + 14
        names = ["%s " + name for name in NAMES]
        for n, widest in enumerate((["row 88"], ["col 88"], [w % "ink" for w in names],
                                    [w % "paper" for w in names], ["bright 8"], ["attr 888"])):
            self.where.columnconfigure(n, minsize=max(map(self.font.measure, widest)) + size + (n == 0) * 8)
        self.icons.resize(round(size * 1.2))
        self.top_scale = scale = max(1, round(size / 12))
        self.labels.resize(scale, self.icons.size)
        # as wide as its longer label, so the window doesn't shift when it changes
        self.view_button.config(width=self.labels.get("RUN FLASH", "flash").width() + 12)
        self.cls_button.config(width=self.labels.get("CLS", "clear").width() + 16 * scale)
        self.top_height = 22 * scale + 12
        self.top.config(height=self.top_height)

    def on_resize(self, event):
        size = event.width, event.height
        if event.widget is self.root and size != self.last_size:
            self.last_size = size
            self.resize_soon()

    last_size = None

    def area_changed(self, event):
        """While the window is being dragged, only the pictures keep up with it. Everything else
        waits until it stops, as changing fonts and icons is slow."""
        self.arrange(event.width, event.height, moving=bool(self.main.cell))
        self.resize_soon()

    def resize_soon(self):
        if self.resize_job:
            self.root.after_cancel(self.resize_job)
        self.resize_job = self.root.after(40, self.resized)

    def resized(self):
        self.resize_job = None
        self.scale_panel(self.root.winfo_width(), self.root.winfo_height())
        self.arrange(self.area.winfo_width(), self.area.winfo_height())

    @staticmethod
    def clip_sizes(cell):
        """For a main cell size: clipboard cell, button size, spacing, column width."""
        small = max(2, (cell - 1) // 3)              # always under a third
        button = max(13, ROWS * small // 8)
        pad = max(4, cell // 3)
        return small, button, pad, COLS * small + 2 * button + 4 * pad

    def picture_only(self):
        return self.fullscreen and self.viewing

    def arrange(self, w, h, moving=False):
        """Whole-pixel square cells, with at least one cell of border round the picture."""
        hide = self.picture_only()
        c = max(4, min(w // (COLS + 2), h // (ROWS + 2)))
        if not hide:
            c = max(4, min(c, (h - 2 * self.strip_height) // ROWS))
        while not hide and c > 4 and (COLS + 2) * c + self.clip_sizes(c)[-1] > w:
            c -= 1
        small, button, pad, column = self.clip_sizes(c)
        if hide:
            column = 0
        self.main.place(0, 0, w - column, h, c)
        self.border_area = w - column, h
        if not hide and not moving:
            self.small_icons.resize(round(button * 0.72))
            size = -max(7, min(-self.font.cget("size"), round(small * 1.8)))
            if self.clip_font.cget("size") != size:
                # Tk rebuilds everything after this, even if nothing changed. On Windows the menus
                # flash, and we are told that the window has been resized
                self.clip_font.config(size=size)
        line = self.clip_font.metrics("linespace") + 6
        slot = max(ROWS * small, 8 * button) + line
        gap = max(4, (ROWS * c - 3 * slot) // 2)     # line up with the picture
        top = max(0, (h - 3 * slot - 2 * gap) // 2)
        for n, (screen, buttons) in enumerate(zip(self.clips, self.clip_buttons)):
            x, y = w - column + button + 2 * pad, top + n * (slot + gap)
            wide, high = COLS * small, ROWS * small
            under, edge = self.clip_lines[n][0], self.edges[n]
            if hide:
                for item in (screen.canvas, under, edge):
                    item.place_forget()
            else:
                screen.place(x, y, wide, high, small)
                edge.place(x=x - 2, y=y - 2, width=wide + 4, height=high + 4)
                under.place(x=x - 2, y=y + high + 3, width=wide + 4, height=line - 3)
            for left, column_of in ((x - pad - button, self.clip_moves[n]),
                                    (x + COLS * small + pad, buttons.values())):
                for i, b in enumerate(column_of):
                    if hide:
                        b.place_forget()
                    else:
                        b.place(x=left, y=y + i * button, width=button, height=button - 1)
        if moving and self.main.drawn is None:       # the squares have changed size
            self.draw_screens()
            self.stale = True
        elif self.main.drawn is None or self.stale and not moving:
            self.refresh()
            self.tiles = {key: made for key, made in self.tiles.items() if key[1] in (c, small)}
        self.place_strips()
        if not hide:                                 # over the tools and the main screen
            self.place_top(self.panel.winfo_reqwidth() + self.border_area[0] - 12)
        self.draw_outlines()

    def place_strips(self):
        if self.picture_only():
            for item in (self.strip, self.plots, self.full, self.lost_label):
                item.place_forget()
            return
        self.strip.place(x=6, y=4)
        right, bottom = self.border_area
        self.plots.place(x=6, y=bottom - 4, anchor="sw")
        self.full.place(x=right - 6, y=bottom - 4, anchor="se")
        if not self.main.overflows():
            self.lost_label.place_forget()
            return
        # the warning is as big as there is room for, in the middle of what's left of the top line
        left = 6 + self.strip.winfo_reqwidth()
        self.lost_label.config(image=self.lost[self.lost[1].width() + 28 <= right - left])
        self.lost_label.place(x=(left + right) // 2, y=4, anchor="n",
                              width=self.lost_label.winfo_reqwidth() + 16,
                              height=self.strip.winfo_reqheight())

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
            self.top.pack_forget()
            self.panel.pack_forget()
            self.status_bar.pack_forget()
            self.root.config(menu="")
        else:
            self.root.config(menu=self.menu)
            self.panel.pack(side="left", fill="y", before=self.side)
            self.top.pack(side="top", fill="x", before=self.panel)
            self.status_bar.pack(side="bottom", fill="x", before=self.area)
        self.root.update_idletasks()
        self.arrange(self.area.winfo_width(), self.area.winfo_height())

    # ---- display

    @property
    def viewing(self):
        return self.main.shows.get() == "flash"

    def draw_screens(self):
        for screen in (self.main, *self.clips):
            screen.draw(*self.with_floating(screen), self.phase)
        self.main.canvas.config(bg=HEX[self.border])
        for screen in (self.main, *self.clips):
            screen.show_cross(screen.cross_at)
        self.draw_outlines()

    def refresh(self):
        self.stale = False
        if not self.viewing:
            self.main.shows.set(self.layer.get())
        self.draw_screens()
        for index, b in self.colour_boxes.items():
            # with Keep on, brightness is ignored, so a button marks both of its boxes
            marks = "|".join(m for m, n in (("L", 1), ("R", 3)) if self.colours[n] == index
                             or self.keep.get() and self.colours[n] & 7 == index & 7)
            b.config(text=marks, highlightbackground=ACCENT if marks else BG)
        for i, b in enumerate(self.border_boxes):
            b.config(highlightbackground=ACCENT if i == self.border else BG)
        for screen, buttons in zip(self.clips, self.clip_buttons):
            for key, on in (("I", screen.shows.get() == "ink"), ("P", screen.shows.get() == "paper"),
                            ("F", screen.shows.get() == "flash"), ("G", screen.ghost.get()),
                            ("T", screen.words.get()), ("#", screen.squared.get())):
                buttons[key].config(bg=BLUE if on else BUTTON)
            buttons["S"].config(bg=RED if screen.unsaved() else BUTTON)
            for item in screen.lines:
                screen.canvas.itemconfig(item, state="normal" if screen.squared.get() else "hidden")
        self.view_button.config(
            image=self.labels.get(*(("STOP", "stop") if self.viewing else ("RUN FLASH", "flash"))),
            bg=GREEN if self.viewing else BLUE)
        self.show_steg()
        for screen, edge, (line, name, count) in zip(self.clips, self.edges, self.clip_lines):
            edge.config(bg=HEX[screen.border])
            used, free = screen.used(), room(screen.attrs)
            count.config(text=counter(used, screen.attrs),
                         fg=HEX[10] if used > free else WARN if used == free else FG)
            words = "%s (%s)" % (screen.name, badge(screen.version)) if (
                screen.name and screen.version) else screen.name
            space = line.winfo_width() - 8 - self.clip_font.measure(count.cget("text"))
            while len(words) > 1 and space > 0 and self.clip_font.measure(words) > space:
                words = words[:-2] + "\u2026"
            name.config(text=words, fg=HEX[10] if used > free else FG)
        title = "%s%s - zxattr %s" % (
            "*" if self.main.unsaved() else "", self.main.name or "untitled", VERSION)
        if title != self.root.title():               # Windows redraws the frame each time
            self.root.title(title)

    def show_steg(self):
        """The lines over the border: see build_strip()."""
        if self.title.get().rstrip() != self.main.name:
            self.title.set(self.main.name)
        used, free = self.main.used(), room(self.main.attrs)
        solid = len(solid_squares(self.main.attrs))
        named, signed = signs(self.main.attrs, used, self.main.name)
        self.name_box.config(bg=DARK if named or not self.main.name else "#b02020")
        self.signed.config(fg=FG if signed else WARN)
        # with fewer than five solid squares there is no room for the border, let alone text
        most = free if solid >= SPARE else solid - SPARE
        least = max(0, (solid - SPARE - 8 - 4 - 7 * len(self.main.name) - 13) // 8)
        self.signed_label.config(text=min(least, most), fg=FG if signed and (
            named or not self.main.name) else WARN)
        self.free_label.config(text=most, fg=WARN if used > free or solid < SPARE else FG)
        self.used_label.config(text=used, fg=WARN if used >= free else FG)
        self.slack_label.config(text=max(0, solid - SPARE) % 8)
        plotted, safe, limit = plots(self.main.attrs, used, self.main.name)
        self.plotted_label.config(text=plotted, fg=WARN if plotted >= limit else FG)
        self.safe_label.config(text=safe, fg=self.signed_label.cget("fg"))
        self.most_label.config(text=limit, fg=WARN if plotted > limit else FG)
        self.place_strips()

    def flash_used(self, times=4):
        """Flash the number twice: there was no room for that."""
        if self.flashes:
            self.root.after_cancel(self.flashes)
            self.flashes = None
        self.used_label.config(bg=DARK if times % 2 else WARN if times else DARK,
                               fg=WARN if times % 2 or not times else DARK)
        if times:
            self.flashes = self.root.after(90, self.flash_used, times - 1)
        else:
            self.refresh()

    def draw_outlines(self):
        """Mark the selection, or the piece being pasted, on whichever screen has it. In Text
        mode, mark the caret, or whatever PEEK has chosen."""
        if self.printed and self.printed[:2] != (self.caret, self.picture()):
            self.printed = None
        where, cells = self.selection or (None, None)
        if self.floating:
            where, cells = self.floating.screen, self.floating.outline()
        elif self.caret and not self.viewing:
            where, cells = self.main, self.printed[2] if self.printed else frozenset([self.caret])
        for screen in (self.main, *self.clips):
            screen.draw_outline(cells if screen is where else None)
        for window in self.root.winfo_children():
            if isinstance(window, PeekWindow):
                window.follow()

    def show_layer(self):
        self.settle()
        self.refresh()

    def toggle_view(self):
        if self.drag or self.band:
            return
        self.settle()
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
        return self.main.picture()

    def state(self):
        return tuple(screen.state() for screen in (self.main, *self.clips))

    def restore(self, state):
        for screen, was in zip((self.main, *self.clips), state):
            screen.put(*was)
        self.refresh()

    def commit(self, before):
        for screen in (self.main, *self.clips):
            screen.text = list(respaced(tuple(screen.text)))
        if before != self.state():
            self.undo_stack.append(before)
            del self.undo_stack[:-500]
            self.redo_stack.clear()
        self.refresh()

    def undo(self):
        self.finish_name()
        self.settle()
        self.step(self.undo_stack, self.redo_stack)

    def redo(self):
        self.step(self.redo_stack, self.undo_stack)

    def step(self, source, target):
        self.floating = None
        if source and not self.drag:
            target.append(self.state())
            state = source.pop()
            if self.drawn and self.drawn[0] is state and self.drawn[1] is self.selection:
                self.selection = None                # the shape has gone, so this goes with it
            self.restore(state)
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

    # ---- the name

    def start_name(self):
        self.settle()
        self.caret = None
        self.renaming = self.state()
        self.refresh()

    def typed_name(self):
        if self.title.get().rstrip() != self.main.name:
            self.main.name = self.title.get().rstrip()
            self.refresh()

    def finish_name(self):
        """One step to undo, however many letters were typed."""
        before, self.renaming = self.renaming, None
        if before:
            self.commit(before)

    def replace(self, screen, *picture):
        before = self.state()
        self.selection = self.floating = self.caret = None
        screen.put(*picture)
        self.commit(before)

    def take(self, number, screen):
        """Copy a clipboard to the main picture: everything, steg included."""
        self.finish_name()
        self.settle()
        if self.safe_to_discard():
            self.replace(self.main, *screen.copy())
            self.status.set("Copied clipboard %d to the main picture" % number)

    def give(self, number, screen):
        """Copy the main picture to a clipboard."""
        self.finish_name()
        self.settle()
        if self.safe_to_discard(number, screen):
            self.replace(screen, *self.main.copy())
            self.status.set("Copied the main picture to clipboard %d" % number)

    def empty(self, number, screen):
        self.finish_name()
        self.settle()
        if self.safe_to_discard(number, screen):
            self.replace(screen, bytearray([FLASH]) * SIZE, 0, NO_TEXT, "")
            self.status.set("Emptied clipboard %d" % number)

    def trade(self, screen):
        """Swap a clipboard with the main picture: everything, steg included."""
        self.finish_name()
        self.settle()
        before = self.state()
        self.selection = self.floating = self.caret = None
        ours, theirs = self.main.state(), screen.state()
        self.main.put(*theirs)
        screen.put(*ours)
        self.commit(before)

    # ---- text

    def typing(self):
        return self.tool.get() == "Text" and not self.viewing

    def selecting(self):
        return self.tool.get() == "Select" and not self.floating

    def pointed(self):
        """The squares that PEEK should mark: the caret's, or the ones selected on the picture."""
        if self.floating:
            return frozenset()
        if self.caret and self.typing():
            return self.printed[2] if self.printed else frozenset([self.caret])
        return self.selected_here() or frozenset()

    def show_printed(self, squares):
        """Mark the squares that what was chosen in PEEK prints on. In Text mode, put the caret
        on the first of them. Otherwise, select them."""
        self.printed = None
        if squares and not self.typing():
            self.select(self.main, squares)
            return
        if squares:
            self.selection = self.floating = None
            self.caret = min(squares, key=lambda at: at[::-1])
            self.margin = self.caret[0]
            self.printed = self.caret, self.picture(), frozenset(squares)
        self.draw_outlines()

    def tool_changed(self):
        self.settle()
        tool, self.caret, self.floating = self.tool.get(), None, None
        if tool not in ("Select", "Fill", "Eraser"):  # these work on the selection
            self.selection = None
        self.refresh()
        if self.selection and tool != "Select":
            self.status.set("Click inside the selection to fill it all. Esc removes it" if tool == "Fill"
                            else "Drag to erase inside the selection, or double-click to erase "
                            "all of it. Esc removes it")
        if tool == "Text":
            if self.palette is None:
                self.palette = Palette(self)
            self.palette.deiconify()
            self.status.set("Click a square, then type, or pick from the Text window. "
                            "Hold Alt to print over what is there")
        elif self.palette:
            self.palette.withdraw()

    def type_codes(self, codes, over=False):
        """Put some characters at the caret and move it along. 0 leaves a square empty. over
        prints them over what is there, as OVER 1 does."""
        if not self.caret or self.viewing:
            self.status.set("Click a square on the picture first")
            return
        self.main.words.set(True)
        before, at = self.state(), self.caret[1] * COLS + self.caret[0]
        for code in codes:
            self.main.text[at] = printed_over(self.main.text[at] if over else 0, code)
            at = min(at + 1, SIZE - 1)
        self.caret = at % COLS, at // COLS
        self.commit(before)
        if any(codes) and self.main.overflows():
            self.flash_used()

    def type_keyword(self, word, over=False):
        """A keyword with the spaces that the ROM will print round it."""
        x, y = self.caret or (0, 0)
        spaced = not x or self.main.text[y * COLS + x - 1] in (0, 32)
        self.type_codes(spoken(TOKENS[word], spaced).encode("ascii"), over)

    def type_key(self, event, key):
        """A key pressed while there is a caret. False if it isn't for typing."""
        x, y = self.caret
        moves = self.ARROWS
        char = {"\u00a3": "`", "\u00a9": "\x7f", "`": ""}.get(event.char, event.char)
        if key == "escape":
            self.caret = None
        elif key in moves:
            at = (x + moves[key][0] + (y + moves[key][1]) * COLS) % SIZE
            self.caret = at % COLS, at // COLS
        elif key in ("home", "end"):
            self.caret = 0 if key == "home" else COLS - 1, y
        elif key in ("prior", "next"):
            self.caret = x, 0 if key == "prior" else ROWS - 1
        elif key in ("return", "kp_enter"):
            self.caret = self.margin, min(y + 1, ROWS - 1)
        elif key in ("backspace", "delete"):
            at = max(0, y * COLS + x - (key == "backspace"))
            before, self.caret = self.state(), (at % COLS, at // COLS)
            self.main.text[at] = 0
            self.commit(before)
        elif len(char) == 1 and 32 <= ord(char) < 128 and (char != "\x7f" or event.char != char):
            self.type_codes([0 if char == " " else ord(char)], alt_down(event))
        else:
            return False
        self.refresh()
        return True

    # ---- cut and paste

    def deselect(self):
        self.selection = self.floating = None
        self.refresh()

    def cancel(self):
        """Esc. A piece that was lifted goes back, and is still selected."""
        lifted = self.floating and self.floating.lifted
        self.floating = None
        if not lifted:
            self.selection = None
        self.status.set("")
        self.refresh()

    def chosen(self):
        """The selection, after putting down anything lifted from it. None if there isn't one."""
        self.settle()
        if not self.selection:
            self.status.set("Nothing selected - drag a box with the Select tool (S)")
        return self.selection

    def working_on(self, screen, everything=False):
        """The layers to copy, cut or move, and whether the text goes too. Text is part of
        the ink. If it isn't showing, it is left alone."""
        layers = ("paper", "ink") if everything else screen.layers()
        return layers, "ink" in layers and screen.words.get()

    def copy(self, everything=False):
        if not self.chosen():
            return False
        screen, cells = self.selection
        layers, words = self.working_on(screen, everything)
        self.clip = Clip(screen, cells, "both" if len(layers) == 2 else layers[0], words)
        self.status.set("Copied %s: %s" % (
            self.describe(cells), " and ".join([*layers] + ["text"] * words)))
        return True

    def cut(self, everything=False):
        if self.copy(everything):
            self.delete(everything)

    def delete(self, everything=False):
        """Leave the border colour, and no text."""
        if not self.chosen():
            return
        before = self.state()
        screen, cells = self.selection
        layers, words = self.working_on(screen, everything)
        screen.attrs = emptied(screen.attrs, cells, layers, screen.border)
        if words:
            screen.text = wiped(screen.text, cells)
        self.commit(before)

    def selected_here(self):
        """The selected squares, if they are on the main screen, or None."""
        return self.selection[1] if self.selection and self.selection[0] is self.main else None

    def erase(self, cells):
        """Both layers to the border colour, and no text, inside the selection if there is one."""
        inside = self.selected_here()
        cells = [(x, y) for x, y in cells if 0 <= x < COLS and 0 <= y < ROWS
                 and (inside is None or (x, y) in inside)]
        self.main.attrs = emptied(self.main.attrs, cells, ("paper", "ink"), self.border)
        self.main.text = wiped(self.main.text, cells)

    def swap(self):
        """Exchange ink and paper."""
        if not self.chosen():
            return
        before = self.state()
        screen, cells = self.selection
        for x, y in cells:
            attr = screen.attrs[y * COLS + x]
            screen.attrs[y * COLS + x] = attr & 0xC0 | (attr & 7) << 3 | attr >> 3 & 7
        self.commit(before)

    def promote(self, source, target):
        """Move colours from the layer on show to the other one, and show that. The border
        colour is left behind. Text stays on the ink."""
        if not self.chosen():
            return
        screen, cells = self.selection
        if screen.shows.get() != source:
            self.status.set("That moves %s, so show the %s layer first" % (source, source))
            return
        before = self.state()
        for x, y in cells:
            attr = screen.attrs[y * COLS + x]
            bright, colour = bool(attr & BRIGHT), layer_colour(attr, source) & 7
            attr = set_layer(attr, source, screen.border)
            screen.attrs[y * COLS + x] = set_layer(attr, target, colour, bright)
        if screen is self.main:
            self.layer.set(target)
        else:
            screen.shows.set(target)
        self.commit(before)

    def duplicate(self):
        """Copy the selection's colours to the other layer too, and show that. Text stays on the
        ink, and squares keep their BRIGHT."""
        if not self.chosen():
            return
        screen, cells = self.selection
        source = screen.shows.get()
        if source == "flash":
            self.status.set("Show the ink or the paper first. This copies it to the other one")
            return
        before, target = self.state(), "ink" if source == "paper" else "paper"
        for x, y in cells:
            i = y * COLS + x
            screen.attrs[i] = set_layer(screen.attrs[i], target, layer_colour(screen.attrs[i], source) & 7)
        (self.layer if screen is self.main else screen.shows).set(target)
        self.commit(before)
        self.status.set("Copied the %s to the %s: %s" % (source, target, self.describe(cells)))

    def clear(self):
        self.settle()
        if not messagebox.askyesno("zxattr", "Clear the whole picture? Are you sure?",
                                   icon="warning", default="no"):
            return
        before, everywhere = self.state(), rect_cells(0, 0, COLS - 1, ROWS - 1, True)
        self.main.attrs = emptied(self.main.attrs, everywhere, ("paper", "ink"), self.border)
        self.main.text = list(NO_TEXT)
        self.selection = self.caret = None
        self.commit(before)

    def under_mouse(self):
        """The screen under the mouse, or the main one, and where the mouse is on it."""
        x, y = self.root.winfo_pointerxy()
        under = self.root.winfo_containing(x, y)
        screen = next((s for s in self.clips if s.canvas is under), self.main)
        return screen, x - screen.canvas.winfo_rootx(), y - screen.canvas.winfo_rooty()

    def paste(self):
        self.settle()
        if not self.clip:
            self.status.set("Nothing to paste yet")
            return
        self.selection = self.caret = None
        screen, x, y = self.under_mouse()
        self.floating = Piece(self.clip, screen, 0, 0)
        self.follow(screen, x, y, False)
        self.status.set("Click or Return to place it. With Shift, leave out the border colour. "
                        "Arrows move it, Esc cancels")

    def follow(self, screen, px, py, see_through):
        """Centre the piece on the mouse, keeping part of it on the screen. Only when the
        mouse reaches another square, so that it doesn't undo what the arrow keys did."""
        piece = self.floating
        at = (min(max((px - screen.left) // screen.cell, 0), COLS - 1) - piece.clip.w // 2,
              min(max((py - screen.top) // screen.cell, 0), ROWS - 1) - piece.clip.h // 2)
        mouse = screen, at
        if mouse == piece.mouse and see_through == piece.see_through:
            return
        if mouse != piece.mouse:
            apart = [w - a for w, a in zip(piece.words_at, piece.at)]
            piece.screen, piece.at, piece.mouse = screen, at, mouse
            piece.words_at = at[0] + apart[0], at[1] + apart[1]
        piece.see_through = see_through
        self.refresh()

    def nudge(self, dx, dy, part):
        """An arrow key: move what is selected, or being pasted. part is "all", "colours" or
        "text"."""
        piece = self.floating
        if not piece:
            screen, cells = self.selection
            layers, words = self.working_on(screen)
            clip = Clip(screen, cells, "both" if len(layers) == 2 else layers[0], words)
        else:
            clip = piece.clip
        if part != "all" and clip.layer == "paper" or part == "text" and clip.text is None:
            self.status.set("There is no text here to move" if part == "text"
                            else "Ctrl is for moving ink without its text")
            return
        if not piece:
            piece = self.floating = Piece(clip, screen, min(x for x, _ in cells),
                                          min(y for _, y in cells), cells)
            self.status.set("Return places it. With Shift, leave out the border colour. "
                            "Esc puts it back")

        def moved(at):
            return (min(max(at[0] + dx, 1 - clip.w), COLS - 1),
                    min(max(at[1] + dy, 1 - clip.h), ROWS - 1))
        piece.last = "words_at" if part == "text" else "at"
        if part != "text":
            piece.at = moved(piece.at)
        if part != "colours":
            piece.words_at = moved(piece.words_at)
        self.refresh()

    def with_floating(self, screen):
        """A screen's squares and text, including any piece still being placed on it."""
        piece, attrs, text = self.floating, screen.attrs, screen.text
        if not piece or piece.screen is not screen:
            return attrs, text
        clip, mode = piece.clip, screen.shows.get()
        nothing = clip.border if piece.see_through else None
        if not piece.lifted or piece.at != piece.home:
            if piece.lifted:
                attrs = emptied(attrs, piece.lifted, ("paper", "ink") if clip.layer == "both"
                                else (clip.layer,), screen.border)
            attrs = pasted(attrs, clip, *piece.at, clip.layer if mode == "flash" else mode,
                           nothing, self.keep.get())
        if clip.text is not None and not (piece.lifted and piece.words_at == piece.home):
            if piece.lifted:
                text = wiped(text, piece.lifted)
            text = pasted_text(text, clip, *piece.words_at, piece.see_through)
        return attrs, text

    def place(self, see_through=False, select=True):
        """Put down the piece, and select it where it lands. If its colours and text went
        different ways, that means whichever moved last."""
        piece = self.floating
        piece.see_through = see_through
        before, screen = self.state(), piece.screen
        attrs, text = self.with_floating(screen)
        screen.attrs, screen.text = bytearray(attrs), list(text)
        if piece.clip.text and any(piece.clip.text.values()):
            screen.words.set(True)
        self.floating = None
        left, top = getattr(piece, piece.last)
        cells = [(left + i, top + j) for i, j in piece.clip.cells
                 if 0 <= left + i < COLS and 0 <= top + j < ROWS]
        self.selection = (screen, frozenset(cells)) if select and cells else None
        self.status.set("")
        self.commit(before)

    def settle(self):
        """Put down anything lifted by the arrow keys, before doing something else."""
        if self.floating and self.floating.lifted:
            self.place()

    def stretch(self, event):
        screen, x, y, already, remove = self.band
        screen.canvas.coords(screen.rubber, x, y, event.x, event.y)
        box = cells_touched(x, y, event.x, event.y, screen.left, screen.top, screen.cell)
        cells = frozenset(rect_cells(*box, True) if box else ())
        self.select(screen, already - cells if remove else already | cells)

    def wand(self, screen, event, diagonal, already=frozenset()):
        """Select the patch of colour under the mouse."""
        x, y = screen.cell_at(event)
        inside = 0 <= x < COLS and 0 <= y < ROWS
        self.select(screen, already | connected(screen.attrs, screen.layers(), x, y, diagonal)
                    if inside else already)

    def select(self, screen, cells):
        self.selection = (screen, frozenset(cells)) if cells else None
        if cells:
            self.caret = None                        # the arrow keys are for this now
        self.draw_outlines()
        self.status.set("Selected " + self.describe(cells) if cells else "")

    def select_all(self):
        self.settle()
        screen = self.selection[0] if self.selection else self.under_mouse()[0]
        self.floating = None
        self.select(screen, rect_cells(0, 0, COLS - 1, ROWS - 1, True))

    @staticmethod
    def describe(cells):
        w, h = (max(c[i] for c in cells) - min(c[i] for c in cells) + 1 for i in (0, 1))
        if len(cells) == w * h:
            return "%d x %d" % (w, h)
        return "%d squares" % len(cells)

    # ---- mouse

    def press(self, screen, event, diagonal=False, double=False):
        if self.drag or self.band:
            return
        self.finish_name()
        self.root.focus_set()                        # from the name box or the Text window
        if self.floating:
            shift = bool(event.state & 1)
            if event.num == 3:
                self.cancel()
            elif self.floating.lifted:
                self.place(shift)
            else:
                self.follow(screen, event.x, event.y, shift)
                self.place(shift, False)
            return
        # clipboards can't be drawn on, so dragging there always selects
        if self.tool.get() == "Select" or screen is not self.main:
            # with Ctrl, add to what is selected, or start on part of it to take some away
            adding = event.state & 4 and self.selection and self.selection[0] is screen
            already = self.selection[1] if adding else frozenset()
            if event.num == 1 and event.state & 1:
                self.wand(screen, event, diagonal, already)
            elif event.num == 1:
                self.band = (screen, event.x, event.y, already, screen.cell_at(event) in already)
                screen.canvas.itemconfig(screen.rubber, state="normal")
                self.stretch(event)
            return
        x, y = screen.cell_at(event)
        if self.viewing or not (0 <= x < COLS and 0 <= y < ROWS):
            return
        before, flip, tool = self.state(), bool(event.state & 4), self.tool.get()
        inside = self.selected_here()
        if tool == "Fill":
            if inside is None or (x, y) in inside:
                self.paint(inside or connected(screen.attrs, screen.layers(), x, y), event.num, flip,
                           before[0][0])
                self.commit(before)
            return
        if tool == "Eraser" and double and inside and (x, y) in inside:
            # the first click has erased a square: make it all one step to undo
            if self.undo_stack and self.undo_stack[-1] is self.clicked:
                before = self.undo_stack.pop()
            self.erase(inside)
            self.commit(before)
            return
        if tool != "Eraser":
            self.selection = None
        self.drag = ((x, y), (x, y), before, event.num, flip)
        self.move(screen, event)

    def move(self, screen, event):
        if self.band:
            self.stretch(event)
        if self.band or not self.drag:
            screen.show_cross(screen.cell_at(event))
            return
        self.dragged = screen, event
        start, last, before, button, flip = self.drag
        here, tool = screen.cell_at(event), self.tool.get()
        if tool == "Text":
            here = (min(max(here[0], 0), COLS - 1), min(max(here[1], 0), ROWS - 1))
            if button == 1:
                self.caret, self.margin, self.printed = here, here[0], None
            else:
                for x, y in line_cells(*last, *here):
                    screen.text[y * COLS + x] = 0
            self.drag = (start, here, before, button, flip)
            self.refresh()
            return
        if tool == "Eraser":
            self.erase(line_cells(*last, *here))
            self.drag = (start, here, before, button, flip)
            self.refresh()
            return
        if tool in ("Pencil", "Replace"):
            cells = line_cells(*last, *here)
        else:                        # rubber-band shapes: redraw from scratch
            screen.attrs = bytearray(before[0][0])
            here = (min(max(here[0], 0), COLS - 1), min(max(here[1], 0), ROWS - 1))
            if tool == "Line":
                cells = line_cells(*start, *here)
            else:
                draw = rect_cells if tool == "Rectangle" else ellipse_cells
                cells = draw(*start, *here, bool(event.state & 1))
            self.shape = cells
        self.paint(cells, button, flip, before[0][0])
        self.drag = (start, here, before, button, flip)
        self.refresh()
        self.hover(screen, event)

    def shift_changed(self, down):
        """Shift can fill or empty a shape without moving the mouse."""
        if self.drag and self.tool.get() in ("Rectangle", "Circle"):
            screen, event = self.dragged
            event.state = int(event.state) & ~1 | down
            self.move(screen, event)

    def release(self, event):
        if self.band and event.num == 1:
            screen, self.band = self.band[0], None
            screen.canvas.itemconfig(screen.rubber, state="hidden")
        if self.drag and event.num == self.drag[3]:
            self.clicked, self.drag = self.drag[2], None
            self.commit(self.clicked)
            if self.shape:
                self.select(self.main, self.shape)
                self.drawn, self.shape = (self.clicked, self.selection), None

    def hover(self, screen, event):
        x, y = screen.cell_at(event)
        screen.show_cross((x, y))
        if self.floating:
            if not self.floating.lifted:
                self.follow(screen, event.x, event.y, bool(event.state & 1))
        elif screen.shows.get() == "flash":
            return
        elif 0 <= x < COLS and 0 <= y < ROWS:
            self.show_place(x, y, screen.attrs[y * COLS + x])
        else:
            self.status.set("")

    # ---- keyboard

    ARROWS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}

    def toggle_text(self):
        self.main.words.set(not self.main.words.get())
        self.refresh()

    def on_key(self, event):
        key = event.keysym.lower()
        if self.drag or self.band or key.startswith(("shift", "control", "alt", "caps_lock")):
            return
        shift = bool(event.state & 1)
        if getattr(event, "widget", None) is self.name_box:
            if event.state & 4 and key in ("n", "o", "s", "e") or key in (
                    "return", "kp_enter", "escape", "f11"):
                self.finish_name()
                self.root.focus_set()
            if not event.state & 4 or key not in ("n", "o", "s", "e"):
                return
        if key in self.ARROWS and (self.floating or self.selection):
            self.nudge(*self.ARROWS[key], "colours" if event.state & 4 else "text" if shift else "all")
            return
        if key in ("return", "kp_enter") and self.floating:
            self.place(shift)
            return
        if key == "escape" and (self.floating or self.selection):
            self.cancel()
            return
        self.settle()
        if event.state & 4:          # Ctrl
            action = {"n": self.new, "o": self.open, "e": self.export, "s": lambda: self.save(shift),
                      "a": self.select_all, "t": self.toggle_text,
                      "z": self.undo, "y": self.redo, "v": self.paste, "d": self.duplicate,
                      "x": lambda: self.cut(shift), "c": lambda: self.copy(shift)}.get(key)
            digit = int(key) if key in list("01234567") else self.digit_key(event)
            if action:
                action()
            elif digit in range(8):
                self.pick_border(digit)
            return
        if self.caret and not self.viewing and self.type_key(event, key):
            return "break" if alt_down(event) else None          # or Alt+F opens the File menu
        if key == "f1":
            self.help()
        elif key == "delete":
            self.delete()
        elif key == "w":
            self.swap()
        elif key in ("prior", "next"):
            self.promote(*(("paper", "ink") if key == "prior" else ("ink", "paper")))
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

    def safe_to_discard(self, number=0, screen=None):
        """Offer to save a clipboard, or the main picture, if it needs it. False to leave it."""
        if not (screen or self.main).unsaved():
            return True
        name = (screen or self.main).name or "untitled"
        answer = messagebox.askyesnocancel("zxattr", "Save changes to %s?" % (
            "clipboard %d (%s)" % (number, name) if screen else name))
        if answer:
            return self.save_clip(number, screen) if screen else self.save()
        return answer is False

    def load_picture(self, attrs, border, text, name, version="", document=None):
        """Replace the picture. The clipboards are left alone."""
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.selection = self.floating = self.caret = None
        self.renaming = None
        self.main.put(attrs, border, text, name, version, document)
        self.refresh()

    def new(self):
        if self.safe_to_discard():
            self.load_picture(bytearray([FLASH]) * SIZE, 0, NO_TEXT, "")

    def ask_picture(self, browse=False):
        """Choose and read a .bin, .tap or .tzx. Returns a picture and a message, or None.
        A tape with no obvious picture opens the browser, and browse always does."""
        kinds = [("Tapes", "*.tap *.tzx")] if browse else [
            ("Pictures", "*.bin *.tap *.tzx"), ("All files", "*.*")]
        path = filedialog.askopenfilename(initialdir=self.folder, filetypes=kinds)
        if not path:
            return None
        shown = os.path.basename(path)
        try:
            if not (browse or is_tape(path)):
                return self.opened(path, read_bin(path), "Opened " + shown)
            blocks, why = read_tape(path), "Pick a block, then move the slider to find a picture."
            try:
                picture, count = find_picture(blocks)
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
            *picture, where = window.result
            return self.opened(path, picture, "Loaded %s, %s" % (shown, where))
        message = "Opened " + shown
        if count > 1:
            message += " - it holds %d pictures, this is the best match" % count
        return self.opened(path, picture, message)

    def opened(self, path, picture, message):
        """The name in the steg comes first, then the file's."""
        self.folder = os.path.dirname(path)
        attrs, border, text, name, version = picture
        picture = bytes(attrs), border, respaced(tuple(text)), name or clean_name(picture_name(path))
        ours = path.lower().endswith(".bin") and split_name(path)[1] is None
        return (*picture, version, Document(picture, path if ours else None)), message

    def open(self, browse=False):
        if self.safe_to_discard():
            found = self.ask_picture(browse)
            if found:
                self.load_picture(*found[0])
                self.status.set(found[1])

    def load_clip(self, number, screen):
        self.settle()
        found = self.safe_to_discard(number, screen) and self.ask_picture()
        if found:
            before = self.state()
            self.selection = self.floating = None
            screen.put(*found[0])
            self.commit(before)
            self.status.set(found[1])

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

    def write_bin(self, screen, name=None):
        """Save a screen to its own file, or ask for one if name is given: that is what to call
        it if it has no name of its own. Returns whether it did."""
        text, path = tuple(screen.text), screen.document.path
        if screen.overflows():
            if not messagebox.askokcancel("zxattr", "Steg overflow. %s." % LOST, icon="warning"):
                return False
            text = trimmed(screen.attrs, text)
        try:
            need_solid(screen.attrs, SPARE)
        except NoRoom as e:
            messagebox.showerror("zxattr", "%s\n\nExporting a .gif still works." % e)
            return False
        if name is not None:
            typed = filedialog.asksaveasfilename(
                initialdir=self.folder, initialfile=(screen.name or name) + ".bin",
                filetypes=[("Attribute files", "*.bin")])
            if not typed:
                return False
            path = split_name(typed)[0] + ".bin"     # always that, whatever ending was typed
            # the dialog only asked about overwriting the name as typed
            if path != typed and os.path.exists(path) and not messagebox.askyesno(
                    "zxattr", "%s already exists. Replace it?" % os.path.basename(path)):
                return False
        name = screen.name or clean_name(os.path.basename(path)[:-4])
        if not self.write(path, hide(screen.attrs, screen.border, text, name, VERSION)):
            return False
        screen.name, screen.version = name, VERSION
        # not the same as the screen, if some text was lost
        screen.document.path = path
        screen.document.saved = bytes(screen.attrs), screen.border, text, name
        return True

    def save(self, ask=False):
        """Back to the same file. The first time, or if ask, or if the picture has another name
        now, choose one."""
        self.finish_name()
        self.settle()
        home = self.main.document
        ask = ask or not home.path or self.main.name != home.saved[3]
        done = self.write_bin(self.main, "untitled" if ask else None)
        self.refresh()
        return done

    def save_clip(self, number, screen):
        self.settle()
        done = self.write_bin(screen, "clip%d" % number)
        self.refresh()
        return done

    def export(self):
        self.finish_name()
        self.settle()
        ExportWindow(self)

    def write_set(self, files, parent, asked=None):
        """Write {path: contents}, after asking about any that exist. asked is one that the
        save dialog has already asked about."""
        there = [os.path.basename(p) for p in files if os.path.exists(p) and p != asked]
        if there and not messagebox.askyesno("zxattr", "Replace these?\n\n" + "\n".join(there),
                                             parent=parent):
            return False
        if not all(self.write(p, data) for p, data in files.items()):
            return False
        # a demo's own name tells people to read this, so it goes with the tape
        note = os.path.join(os.path.dirname(next(iter(files))), "INPUT.txt")
        needs = any(tap_name(data) == INPUT_NAME for data in files.values())
        if needs and not os.path.exists(note):
            self.write(note, INPUT_TEXT.replace("\n", "\r\n").encode("ascii"))
        self.status.set("Saved " + ", ".join(os.path.basename(p) for p in files))
        return True

    def merge(self):
        MergeWindow(self)

    def window(self, kind):
        """The window of this kind, opened if it isn't already, and brought to the front."""
        found = next((w for w in self.root.winfo_children() if isinstance(w, kind)), None) or kind(self)
        found.deiconify()
        found.lift()
        return found

    def help(self):
        self.window(HelpWindow)

    def peek(self):
        self.finish_name()
        self.settle()
        self.window(PeekWindow)

    def quit(self):
        if self.safe_to_discard() and (not any(screen.unsaved() for screen in self.clips) or choose(
                self.root, "Unsaved Data in Clipboards", ("Stay", "Exit")) == 1):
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
